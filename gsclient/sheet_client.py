"""Google Sheets API 안전한 래퍼 클래스."""
import time
from typing import List
from googleapiclient.discovery import build
from google.oauth2.service_account import Credentials
from googleapiclient.errors import HttpError


class SheetClient:
    """
    Google Sheets API를 안전하게 사용하기 위한 래퍼 클래스.
    재시도 로직과 예외 처리를 포함.
    """
    
    def __init__(self, sheet_id: str, credentials_path: str):
        """
        SheetClient 초기화.
        
        Args:
            sheet_id: Google Sheets ID
            credentials_path: 서비스 계정 JSON 파일 경로
        """
        self.sheet_id = sheet_id
        self.creds = Credentials.from_service_account_file(credentials_path)
        # cache_discovery=False 권장(로컬 캐시 파일 이슈 회피)
        self.service = build("sheets", "v4", credentials=self.creds, cache_discovery=False)
    
    def get(self, range_name: str, max_retries: int = 3) -> dict:
        """
        시트 범위에서 값을 안전하게 읽기.
        
        Args:
            range_name: 읽을 범위 (예: "moves!A:G")
            max_retries: 최대 재시도 횟수
            
        Returns:
            Google Sheets API 응답 딕셔너리
            
        Raises:
            HttpError: API 호출 실패 시
            Exception: 네트워크 오류 등 기타 예외
        """
        last_error = None
        for i in range(max_retries):
            try:
                return self.service.spreadsheets().values().get(
                    spreadsheetId=self.sheet_id, range=range_name
                ).execute()
            except HttpError as e:
                last_error = e
                # 429 (Rate Limit) 또는 503 (Service Unavailable)인 경우 더 긴 대기
                if e.resp.status in [429, 503]:
                    time.sleep(1.0 * (2 ** i))
                else:
                    time.sleep(0.6 * (2 ** i))
            except Exception as e:
                # 네트워크 오류 등 기타 예외
                last_error = e
                time.sleep(0.6 * (2 ** i))
        
        if last_error:
            raise last_error
        raise RuntimeError("Unexpected error in SheetClient.get")
    
    def append(
        self, 
        range_name: str, 
        rows: List[List[str]], 
        insert: bool = True,
        max_retries: int = 3
    ) -> dict:
        """
        시트 범위에 행을 안전하게 추가.
        
        Args:
            range_name: 추가할 범위 (예: "moves!A:G")
            rows: 추가할 행 데이터 리스트
            insert: True면 INSERT_ROWS, False면 OVERWRITE
            max_retries: 최대 재시도 횟수
            
        Returns:
            Google Sheets API 응답 딕셔너리
            
        Raises:
            HttpError: API 호출 실패 시
            Exception: 네트워크 오류 등 기타 예외
        """
        last_error = None
        for i in range(max_retries):
            try:
                return self.service.spreadsheets().values().append(
                    spreadsheetId=self.sheet_id,
                    range=range_name,
                    valueInputOption="RAW",
                    insertDataOption="INSERT_ROWS" if insert else "OVERWRITE",
                    body={"values": rows},
                ).execute()
            except HttpError as e:
                last_error = e
                # 429 (Rate Limit) 또는 503 (Service Unavailable)인 경우 더 긴 대기
                if e.resp.status in [429, 503]:
                    time.sleep(1.0 * (2 ** i))
                else:
                    time.sleep(0.6 * (2 ** i))
            except Exception as e:
                # 네트워크 오류 등 기타 예외
                last_error = e
                time.sleep(0.6 * (2 ** i))
        
        if last_error:
            raise last_error
        raise RuntimeError("Unexpected error in SheetClient.append")

