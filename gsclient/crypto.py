"""암호화 및 해시 유틸리티 모듈."""
import hmac
import hashlib
import datetime
from typing import List

ISO = "%Y-%m-%dT%H:%M:%S.%fZ"


def now_iso() -> str:
    """현재 UTC 시간을 ISO8601 형식으로 반환."""
    return datetime.datetime.utcnow().strftime(ISO)


def sha256_row(row: List[str]) -> str:
    """
    행 데이터의 SHA256 해시를 계산.
    
    Args:
        row: 해시할 행 데이터 리스트
        
    Returns:
        SHA256 해시의 16진수 문자열
    """
    m = hashlib.sha256()
    m.update(("|".join(row)).encode("utf-8"))
    return m.hexdigest()


def compute_hmac(secret: str, msg: str) -> str:
    """
    HMAC-SHA256 서명을 계산.
    
    Args:
        secret: 비밀 키
        msg: 서명할 메시지
        
    Returns:
        HMAC의 16진수 문자열
    """
    return hmac.new(secret.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()

