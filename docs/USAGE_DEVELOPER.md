# gsclient 개발자 통합 가이드 (Developer Guide)

이 문서는 파이썬 기반 턴제 게임 / 퍼즐 / 봇 / 학습용 실험 등에 **Google Sheets를 임시 백엔드로** 활용하여 멀티플레이 동기화를 구현하기 위한 실무 지침입니다.

---

## 🧱 아키텍처 개요

```
Client(N명) ──(Sheets API Append/Get)──▶ Google Sheets (moves 시트)
                      ▲
                      └── 주기적 폴링 + 무결성(HMAC + prev_hash)
```

- 중앙 서버 없이 모든 클라이언트가 동일한 Sheet에 append-only 로그 작성.
- 각 행은 체인 구조(prev_hash) + HMAC 서명으로 위변조 방지.
- 클라이언트는 tail 구간만 읽으면서 새 턴을 빠르게 반영.

---

## 📦 설치

```bash
pip install gsclient
```

또는 개발 모드로 설치:
```bash
git clone <repository-url>
cd gsheet-turns
pip install -e .
```

---

## 🗂️ 시트 스키마 (moves!A:G)

| Col | 이름 | 설명 |
|-----|------|------|
| A | seq | 1부터 증가하는 정수 (헤더 제외) |
| B | player | 플레이어 식별자(문자열) |
| C | move_json | JSON 직렬화된 이동/액션 |
| D | prev_hash | 이전 행 전체(A:G join)의 SHA256 해시 |
| E | hmac | HMAC(secret, room\|seq\|player\|move_json\|prev_hash\|nonce) |
| F | ts_iso | UTC ISO8601 타임스탬프 |
| G | nonce | 16헥사 랜덤 토큰 (재생/리플레이 공격 방지) |

`GameClient`는 시트가 비어 있으면 위 헤더를 자동 생성합니다.

---

## 🔐 무결성 체인

1. 새 행 작성 시 직전 행의 해시(prev_hash) 삽입.
2. HMAC으로 room/seq/player/move_json/prev_hash/nonce 결합.
3. 재동기화 시 체인 불일치 또는 HMAC 실패 행은 무시.

---

## 🚀 기본 사용 예시

```python
import gsclient
from gsclient import GameClient

client = GameClient(
    sheet_id="<SHEET_ID>",
    credentials_path="service_account.json",
    room="room1",
    secret="shared-secret",
    poll_interval=1.0,
    read_tail=200,
)

# 턴 전송
seq = client.post_move(player="alice", move={"action": "put", "x": 1, "y": 2})

# 폴링
def on_move(move_data):
    print("새 이동:", move_data)
    # 게임 상태 업데이트 로직

client.start_polling(on_move=on_move)
...
client.stop_polling()
```

---

## ⚙️ 주요 메서드

| 메서드 | 설명 |
|--------|------|
| `post_move(player, move: dict) -> int` | 새 턴 append (충돌 시 재시도) |
| `start_polling(on_move=None)` | 백그라운드 스레드 폴링 시작 |
| `stop_polling()` | 폴링 중단 |
| `sync_once() -> List[dict]` | 즉시 동기화 (새 행만 적용, 적용된 move 리스트 반환) |
| `get_all_moves() -> List[dict]` | 전체 move_json 반환 (seq 순서대로 정렬) |
| `get_last_seq() -> int` | 마지막 적용된 seq |

`on_move` 콜백은 적용된 모든 move를 순차적으로 전달합니다.

---

## 🔄 충돌 처리 전략

- 두 클라이언트가 거의 동시에 append → 둘 다 seq = N+1 가정.
- 나중에 읽은 쪽이 prev_hash mismatch 발생 → 재동기화 후 seq 갱신 → 다시 시도.
- 구현: 최대 3회 재시도 + 지수적(0.3s, 0.6s, 0.9s) 대기.

---

## ⏱️ 폴링 최적화

- `poll_interval`을 기본 최소 주기(예: 1초)로 사용.
- 연속 idle 횟수(idle >=5) 증가 시 최대 5초까지 완만하게 증폭.
- 이벤트 빈도가 높은 게임은 더 낮게, 느린 PBEM(play by email) 스타일은 더 높게 조정.
- `read_tail` 파라미터로 읽을 행 수 제한 (기본값: 100, 대규모 게임은 조정 권장)

---

## 🎮 게임 통합 예시

### 간단한 틱택토 게임

```python
from gsclient import GameClient

class TicTacToe:
    def __init__(self, sheet_id, credentials_path, room, secret, player_name):
        self.client = GameClient(
            sheet_id=sheet_id,
            credentials_path=credentials_path,
            room=room,
            secret=secret,
        )
        self.player_name = player_name
        self.board = [[' ' for _ in range(3)] for _ in range(3)]
        self.current_player = 'X'
        
        # 과거 턴 재생
        self._replay_moves()
        
        # 폴링 시작
        self.client.start_polling(on_move=self._on_move)
    
    def _replay_moves(self):
        """과거 턴 재생으로 게임 상태 복원"""
        moves = self.client.get_all_moves()
        for move in moves:
            self._apply_move(move)
    
    def _on_move(self, move_data):
        """새 턴이 들어왔을 때 호출"""
        self._apply_move(move_data)
        self._check_turn()
    
    def _apply_move(self, move):
        """move를 게임 상태에 적용"""
        if move.get('action') == 'place':
            row, col = move['position']
            self.board[row][col] = move['player']
            self.current_player = 'O' if self.current_player == 'X' else 'X'
    
    def _check_turn(self):
        """내 차례인지 확인"""
        last_seq = self.client.get_last_seq()
        # 간단한 턴 순서: seq % 2 == 0 이면 'X', 아니면 'O'
        expected_player = 'X' if (last_seq + 1) % 2 == 0 else 'O'
        if expected_player == self.player_name:
            print("내 차례입니다!")
    
    def make_move(self, row, col):
        """내 턴을 전송"""
        if self.board[row][col] != ' ':
            raise ValueError("이미 놓인 칸입니다")
        
        move = {
            'action': 'place',
            'position': (row, col),
            'player': self.player_name
        }
        seq = self.client.post_move(player=self.player_name, move=move)
        print(f"턴 전송 완료: seq={seq}")
```

---

## 🧪 테스트 팁

| 목표 | 방법 |
|------|------|
| 동시 append | 두 프로세스/터미널에서 거의 동시에 `post_move` 호출 |
| 무결성 파괴 탐지 | Sheet에서 임의 셀 편집 → 클라이언트 재동기화 시 행 무시되는지 확인 |
| tail 효율 | 500+ 턴 후 `read_tail` 조정해 API 호출 시간 측정 |
| 네트워크 오류 | 인터넷 연결 끊었다가 다시 연결하여 자동 복구 확인 |

---

## 🔌 모듈 구조

`gsclient`는 다음과 같이 모듈화되어 있습니다:

- `gsclient.game_client` - 메인 `GameClient` 클래스
- `gsclient.sheet_client` - Google Sheets API 래퍼 (`SheetClient`)
- `gsclient.chain_validator` - 체인 검증 로직 (`ChainState`, `ChainValidator`)
- `gsclient.crypto` - 암호화 유틸리티 (`now_iso`, `sha256_row`, `compute_hmac`)

필요시 개별 모듈을 직접 사용할 수 있습니다:

```python
from gsclient.sheet_client import SheetClient
from gsclient.chain_validator import ChainState, ChainValidator
from gsclient.crypto import compute_hmac
```

---

## 🔌 확장 아이디어

| 영역 | 제안 |
|------|------|
| Snapshot 탭 | N턴마다 전체 state 직렬화(snapshots!A:C) (seq,state_json,state_hash) |
| Async I/O | `aiohttp` + 비동기 Sheets wrapper (캐싱) |
| 권한 | 플레이어별 rate limit / 차단 목록 |
| Move Schema | `TypedDict`/`pydantic`로 구조 명세 |
| 게임 상태 머신 | `GameStateMachine` 클래스로 규칙 검증 |

---

## 🔐 보안 고려

- Secret이 유출되면 위변조 탐지가 약화 → .env / secret manager 권장.
- 서비스 계정 키는 배포 패키지 내 포함 금지. (CI에서 주입 or 사용자 직접 배치)
- Public Sheet(읽기 전용) + Private Append는 구조상 불가 → 참가자 신뢰 전제.
- Secret은 환경 변수나 설정 파일로 관리:

```python
import os
from gsclient import GameClient

client = GameClient(
    sheet_id=os.getenv("SHEET_ID"),
    credentials_path=os.getenv("CREDENTIALS_PATH"),
    room=os.getenv("ROOM"),
    secret=os.getenv("SECRET"),  # .env 파일에서 로드
)
```

---

## 🛠️ 디버깅 포인트

| 증상 | 점검 |
|------|------|
| seq 멈춤 | 마지막 행 prev_hash/HMAC 손상 여부 |
| 잦은 충돌 | 여러 플레이어가 동일 secret/room 사용 중 동시에 집중 입력 |
| 느린 반응 | 폴링 주기, read_tail 너무 작거나 커서 과도 호출 여부 |
| 예외 HttpError | API 쿼터 초과 → 폴링 주기 증가/배치 전략 |
| 체인 단절 경고 | 중간에 놓친 턴이 있는지 확인, 필요시 전체 재동기화 |

---

## 🧹 에러 처리

```python
try:
    seq = client.post_move(player="alice", move={"action": "move"})
except RuntimeError as e:
    print(f"턴 전송 실패: {e}")
    # 재시도 로직 또는 사용자에게 알림
```

폴링 루프는 자동으로 예외를 처리하며, 연속 오류가 10회 이상 발생하면 자동으로 중단됩니다.

---

## 📏 고급 사용 예시

### 배치 동기화

```python
# 여러 턴을 한 번에 처리
def sync_and_apply_all():
    moves = client.sync_once()
    for move in moves:
        apply_move_to_game(move)
```

### 수동 동기화 (폴링 없이)

```python
# 폴링 없이 필요할 때만 동기화
while True:
    moves = client.sync_once()
    if moves:
        for move in moves:
            handle_move(move)
    time.sleep(2)  # 2초마다 확인
```

---

## 🙋 Support

이슈/PR 환영. 재현 방법 + 환경정보(Python 버전, OS, 마지막 seq)를 첨부해주세요.

Happy hacking! 🚀
