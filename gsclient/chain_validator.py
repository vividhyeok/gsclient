"""체인 검증 및 재생 로직 모듈."""
import json
import threading
from typing import List, Dict
from .crypto import sha256_row, compute_hmac


class ChainState:
    """체인 상태를 관리하는 스레드 안전 클래스."""
    
    def __init__(self):
        self._last_seq = 0
        self._prev_hash = "0" * 64
        self._lock = threading.Lock()
    
    def get_state(self) -> tuple[int, str]:
        """현재 상태를 반환 (스레드 안전)."""
        with self._lock:
            return self._last_seq, self._prev_hash
    
    def update(self, seq: int, prev_hash: str, new_hash: str) -> bool:
        """
        상태 업데이트 시도.
        
        Args:
            seq: 시퀀스 번호
            prev_hash: 이전 행의 해시
            new_hash: 새 행의 해시
            
        Returns:
            업데이트 성공 여부
        """
        with self._lock:
            if seq != self._last_seq + 1:
                return False
            if prev_hash != self._prev_hash:
                return False
            
            self._last_seq = seq
            self._prev_hash = new_hash
            return True
    
    def get_last_seq(self) -> int:
        """마지막 seq 반환 (스레드 안전)."""
        with self._lock:
            return self._last_seq


class ChainValidator:
    """체인 검증 및 재생을 담당하는 클래스."""
    
    def __init__(self, room: str, secret: str, chain_state: ChainState):
        """
        ChainValidator 초기화.
        
        Args:
            room: 게임 룸 이름
            secret: HMAC 비밀 키
            chain_state: 체인 상태 관리자
        """
        self.room = room
        self.secret = secret
        self.chain_state = chain_state
    
    def verify_and_apply(self, row: List[str]) -> bool:
        """
        행을 검증하고 적용.
        
        Args:
            row: [seq, player, move_json, prev_hash, hmac, ts_iso, nonce] 형식의 행
            
        Returns:
            검증 및 적용 성공 여부
        """
        if len(row) < 7:
            return False
        
        try:
            seq = int(row[0])
        except (ValueError, TypeError):
            return False
        
        # HMAC 검증
        player, move_json, prev_hash, mac, nonce = row[1], row[2], row[3], row[4], row[6]
        msg = f"{self.room}|{seq}|{player}|{move_json}|{prev_hash}|{nonce}"
        if compute_hmac(self.secret, msg) != mac:
            return False
        
        # 체인 상태 업데이트
        new_hash = sha256_row(row)
        return self.chain_state.update(seq, prev_hash, new_hash)
    
    def replay_rows(self, rows: List[List[str]]) -> List[Dict]:
        """
        행들을 재생하고 적용된 move_json 리스트 반환.
        
        Args:
            rows: 재생할 행 리스트
            
        Returns:
            적용된 move_json 딕셔너리 리스트
        """
        applied_moves = []
        for r in rows:
            if self.verify_and_apply(r):
                try:
                    move_dict = json.loads(r[2])  # move_json 파싱
                    applied_moves.append(move_dict)
                except (json.JSONDecodeError, ValueError):
                    pass  # 파싱 실패 시 무시
        return applied_moves

