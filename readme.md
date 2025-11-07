# gsclient 🧩
Google Sheets를 백엔드처럼 사용해 턴제 게임을 동기화하는 파이썬 라이브러리.

- Serverless: 별도 서버/DB 없이 동작
- Integrity: seq + prev_hash + HMAC으로 무결성/순서 보장
- Efficient: tail-only 읽기, 적응형 폴링
- Portable: Colab/CLI/GUI/Discord Bot 어디서나 사용 가능

## 설치
```bash
pip install -r requirements.txt
```
또는 패키지로 빌드할 경우 `pyproject.toml`/`setup.py` 사용.

## 빠른 시작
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