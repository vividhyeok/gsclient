"""메인 GameClient 클래스 - Google Sheets 기반 턴제 게임 동기화."""
import json
import time
import secrets
import threading
from typing import Callable, List, Optional, Dict

from .sheet_client import SheetClient
from .chain_validator import ChainState, ChainValidator
from .crypto import now_iso, sha256_row, compute_hmac


class GameClient:
    """
    Google Sheets 기반 서버리스 턴 로그 클라이언트.
    
    Sheet 스키마(moves!A:G):
      A:seq  B:player  C:move_json  D:prev_hash  E:hmac  F:ts_iso  G:nonce
    """
    
    def __init__(
        self,
        sheet_id: str,
        credentials_path: str,
        room: str = "default",
        secret: str = "shared-secret",
        moves_range: str = "moves!A:G",
        poll_interval: float = 1.0,
        read_tail: int = 100,
    ):
        """
        GameClient 초기화.
        
        Args:
            sheet_id: Google Sheets ID
            credentials_path: 서비스 계정 JSON 파일 경로
            room: 게임 룸 이름
            secret: HMAC 비밀 키
            moves_range: 이동 기록이 저장될 범위
            poll_interval: 폴링 간격 (초)
            read_tail: 읽을 최대 행 수 (성능 최적화)
        """
        self.sheet_id = sheet_id
        self.room = room
        self.secret = secret
        self.moves_range = moves_range
        self.poll_interval = poll_interval
        self.read_tail = max(1, int(read_tail)) if read_tail else 0
        
        # 컴포넌트 초기화
        self.sheet_client = SheetClient(sheet_id, credentials_path)
        self.chain_state = ChainState()
        self.validator = ChainValidator(room, secret, self.chain_state)
        
        # 폴링 관련
        self._stop = False
        self._poll_thread: Optional[threading.Thread] = None
        
        self._init_sheet_state()
    
    def _init_sheet_state(self):
        """시트 초기화 및 상태 복원."""
        values = self.sheet_client.get(self.moves_range).get("values", [])
        
        if not values:
            # 헤더가 없으면 생성
            header = [["seq", "player", "move_json", "prev_hash", "hmac", "ts_iso", "nonce"]]
            try:
                self.sheet_client.append(self.moves_range, header, insert=True)
            except Exception:
                # 다른 클라이언트가 이미 헤더를 생성했을 수 있음, 재시도
                values = self.sheet_client.get(self.moves_range).get("values", [])
                if not values:
                    raise RuntimeError("Failed to initialize sheet header")
            return
        
        # 전체 체인 검증을 위해 처음부터 읽기 (헤더 제외)
        if len(values) > 1:
            all_rows = values[1:]
            # 체인이 단절되지 않도록 처음부터 순차적으로 재생
            self.validator.replay_rows(all_rows)
    
    def get_last_seq(self) -> int:
        """현재 마지막 seq 반환 (스레드 안전)."""
        return self.chain_state.get_last_seq()
    
    def post_move(self, player: str, move: Dict) -> int:
        """
        새로운 턴 기록. 충돌 시 자동 재시도.
        
        Args:
            player: 플레이어 이름
            move: 이동 데이터 딕셔너리
            
        Returns:
            적용된 seq 번호
            
        Raises:
            RuntimeError: 재시도 후에도 실패 시
        """
        for attempt in range(3):
            # 현재 상태 읽기
            expected_seq, current_prev_hash = self.chain_state.get_state()
            expected_seq += 1
            
            # 행 생성
            move_json = json.dumps(move, separators=(",", ":"))
            nonce = secrets.token_hex(8)
            ts = now_iso()
            msg = f"{self.room}|{expected_seq}|{player}|{move_json}|{current_prev_hash}|{nonce}"
            mac = compute_hmac(self.secret, msg)
            row = [str(expected_seq), player, move_json, current_prev_hash, mac, ts, nonce]
            
            # 낙관적 append
            try:
                self.sheet_client.append(self.moves_range, [row], insert=True)
            except Exception as e:
                # append 실패 시 재시도
                if attempt < 2:
                    time.sleep(0.3 * (attempt + 1))
                    self.sync_once()  # 재동기화
                    continue
                raise
            
            # append 후 다시 tail 읽어 검증/적용
            tail_rng = f"{self.moves_range.split('!')[0]}!A:G"
            values = self.sheet_client.get(tail_rng).get("values", [])
            if not values or len(values) <= 1:
                # 시트가 비어있거나 헤더만 있는 경우
                if attempt < 2:
                    time.sleep(0.3 * (attempt + 1))
                    continue
                raise RuntimeError("Sheet appears to be empty after append")
            
            tail = values[-min(self.read_tail, len(values) - 1):] if len(values) > 1 else []
            applied_moves = self.validator.replay_rows(tail)
            
            # 성공 확인: 내가 보낸 seq가 적용되었는지 확인
            current_seq = self.chain_state.get_last_seq()
            if current_seq >= expected_seq:
                # 내 턴이 적용되었는지 확인 (seq가 정확히 일치하는지)
                if current_seq == expected_seq:
                    return expected_seq
                # 다른 턴이 먼저 들어온 경우 (충돌)
            
            # 충돌 또는 실패: 재동기화 후 재시도
            if attempt < 2:
                time.sleep(0.3 * (attempt + 1))
                self.sync_once()
        
        raise RuntimeError("Failed to post move after retries")
    
    def sync_once(self) -> List[Dict]:
        """
        마지막 seq 이후 새 행만 반영(빠른 동기화). 적용된 move 리스트 반환.
        
        Returns:
            적용된 move_json 딕셔너리 리스트
        """
        values = self.sheet_client.get(self.moves_range).get("values", [])
        if not values or len(values) <= 1:
            return []
        
        # 헤더 제외
        rows = values[1:]

        # tail 제한 적용 (초기화 이후에는 최신 구간만 읽어 성능 최적화)
        if self.read_tail:
            rows = rows[-self.read_tail :]
        current_seq = self.chain_state.get_last_seq()
        
        # 내가 가진 last_seq 이후만 필터
        new_rows = []
        for r in rows:
            try:
                seq = int(r[0])
                if seq > current_seq:
                    new_rows.append(r)
            except (ValueError, TypeError):
                continue
        
        if not new_rows:
            return []
        
        # 체인 단절 감지: 첫 번째 새 행의 seq가 연속적이지 않으면
        first_new_seq = int(new_rows[0][0])
        expected_seq = current_seq + 1
        
        if first_new_seq > expected_seq:
            # 체인이 단절됨 - 중간에 놓친 행이 있을 수 있음
            print(f"Warning: Chain gap detected. Expected seq {expected_seq}, got {first_new_seq}")
        
        return self.validator.replay_rows(new_rows)
    
    def start_polling(self, on_move: Optional[Callable[[Dict], None]] = None):
        """
        백그라운드에서 폴링을 시작한다.
        
        Args:
            on_move: 새 행이 적용될 때마다 move_json(dict)을 콜백으로 전달.
        """
        if self._poll_thread and self._poll_thread.is_alive():
            return
        self._stop = False
        
        def loop():
            idle = 0
            consecutive_errors = 0
            while not self._stop:
                try:
                    applied_moves = self.sync_once()
                    consecutive_errors = 0  # 성공 시 오류 카운터 리셋
                    if applied_moves:
                        idle = 0
                        # 적용된 모든 move를 콜백으로 전달
                        if on_move:
                            for move_dict in applied_moves:
                                try:
                                    on_move(move_dict)
                                except Exception as e:
                                    # 콜백 오류가 전체 폴링을 중단시키지 않도록
                                    print(f"Error in on_move callback: {e}")
                    else:
                        idle += 1
                except Exception as e:
                    consecutive_errors += 1
                    # 연속 오류가 많으면 폴링 중단
                    if consecutive_errors > 10:
                        print(f"Multiple sync errors, stopping polling: {e}")
                        break
                    idle += 1
                    print(f"Error in sync_once: {e}")
                
                # 적응형 폴링
                sleep_s = self.poll_interval if idle < 5 else min(5.0, self.poll_interval * idle)
                time.sleep(sleep_s)
        
        self._poll_thread = threading.Thread(target=loop, daemon=True)
        self._poll_thread.start()
    
    def stop_polling(self):
        """폴링 중지."""
        self._stop = True
        if self._poll_thread:
            self._poll_thread.join(timeout=2.0)
    
    def get_all_moves(self) -> List[Dict]:
        """
        전체 move_json만 반환(디버그/리플레이 용). seq 순서대로 정렬됨.
        
        Returns:
            move_json 딕셔너리 리스트 (seq 순서대로 정렬됨)
        """
        values = self.sheet_client.get(self.moves_range).get("values", [])
        out = []
        for r in values[1:]:
            if len(r) >= 3:
                try:
                    seq = int(r[0])
                    move_dict = json.loads(r[2])
                    out.append((seq, move_dict))
                except (ValueError, TypeError, json.JSONDecodeError):
                    pass
        # seq 순서대로 정렬
        out.sort(key=lambda x: x[0])
        return [move_dict for _, move_dict in out]

