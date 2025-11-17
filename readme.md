# gsclient 🧩
Google Sheets를 백엔드처럼 사용해 턴제 게임을 동기화하는 파이썬 라이브러리.

- Serverless: 별도 서버/DB 없이 동작
- Integrity: seq + prev_hash + HMAC으로 무결성/순서 보장
- Efficient: tail-only 읽기, 적응형 폴링
- Portable: Colab/CLI/GUI/Discord Bot 어디서나 사용 가능

## 준비물
- Google Cloud 서비스 계정 JSON 키 (Sheets API 활성화 후 생성)
- 편집 권한이 부여된 Google Sheet (URL에서 `[SHEET_ID]` 추출)
- 모든 플레이어가 공유하는 `room` 값과 `secret` 값

## 설치
```bash
pip install -r requirements.txt
```
또는 패키지로 빌드할 경우 `pyproject.toml`/`setup.py` 사용.

## 빠른 시작 (20줄 버전)
```python
from gsclient import GameClient

client = GameClient(
    sheet_id="<SHEET_ID>",
    credentials_path="service_account.json",
    room="room1",
    secret="shared-secret",
    moves_range="moves!A:G",
)

# 턴 전송
client.post_move(player="alice", move={"action": "put", "x": 1, "y": 2})

# 폴링 시작
client.start_polling(on_move=lambda m: print("새 이동:", m))
...
client.stop_polling()
```

## 설정 절차
1. **Sheet 준비**: `moves` 시트를 만들거나 빈 Sheet를 그대로 사용합니다. 비어 있으면 `GameClient`가 헤더를 자동으로 추가합니다.
2. **서비스 계정 공유**: `service_account.json`에서 `client_email`을 찾아 Sheet 공유 대상에 `편집자`로 추가합니다.
3. **room/secret 합의**: 같은 게임 참여자가 동일한 `room`/`secret` 값을 사용하도록 공유합니다.
4. **코드 작성**: 위의 빠른 시작 예시처럼 `GameClient`를 만들고 `post_move`/`start_polling`을 연결합니다.

## 사용 패턴

### CLI / pygame / Discord Bot에서 공통 루프
```python
client = GameClient(...)

def on_move(move):
    update_game_state(move)  # 화면 또는 메시지 업데이트

client.start_polling(on_move=on_move)

try:
    while running:
        user_move = read_input()
        client.post_move(player=PLAYER, move=user_move)
finally:
    client.stop_polling()
```

### Colab에서 1대1 가위바위보 예제
`examples/rps_colab.py`를 실행합니다. 노트북 2개를 열어 각각 `PLAYER`/`OPPONENT`를 반대로 설정한 뒤 동일한 Sheet/Room/Secret을 사용하면 됩니다.

## 주요 메서드 요약
- `post_move(player, move: dict) -> int`: 새 턴을 append. 충돌 시 자동 재시도.
- `start_polling(on_move=None)`: 백그라운드 폴링 시작. 새 턴마다 콜백 호출.
- `stop_polling()`: 폴링 종료.
- `sync_once() -> List[dict]`: 즉시 동기화 후 적용된 move 리스트 반환.
- `get_all_moves() -> List[dict]`: 전체 로그를 seq 순서대로 반환 (리플레이/디버그용).
- `get_last_seq() -> int`: 현재까지 적용된 마지막 seq.

## 시트 스키마 (moves!A:G)
A: seq, B: player, C: move_json, D: prev_hash, E: hmac, F: ts_iso, G: nonce

## 예제 (Colab) – 1대1 가위바위보
`examples/rps_colab.py`를 참고하세요. Colab 노트북 2개에서 각각 PlayerA/PlayerB로 설정하고 동일한 Sheet/Room/Secret을 사용하면 됩니다.

## 문서
- 사용자용: `docs/USAGE_PLAYER.md`
- 개발자용: `docs/USAGE_DEVELOPER.md`

## 변경 사항
- 기존 단일 파일 `gsheet_turns.py`는 더 이상 사용하지 않습니다. `from gsclient import GameClient`를 사용하세요.

## 라이선스
MIT