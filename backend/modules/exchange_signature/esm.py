import hmac
import hashlib
import time
from backend.core.config import settings

class ExchangeSignatureModule:
    """
    ESM - The ONLY module handling Binance API Keys.
    Implements HMAC SHA256 signing payload generation centrally.
    """
    
    @staticmethod
    def _get_timestamp() -> int:
        return int(time.time() * 1000)

    @classmethod
    def generate_signed_payload(cls, params: dict = None) -> dict:
        """
        Takes raw params, injects timestamp and recvWindow,
        and generates the signature, returning the final dict.
        """
        payload = params.copy() if params else {}
        
        # Attach mandatory fields
        payload['timestamp'] = cls._get_timestamp()
        payload['recvWindow'] = 5000
        
        # Build query string for signature (must be ordered correctly if needed, but Binance accepts any order as long as sig matches)
        query_string = '&'.join([f"{k}={v}" for k, v in payload.items()])
        
        signature = hmac.new(
            settings.BINANCE_API_SECRET.encode('utf-8'),
            query_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        
        payload['signature'] = signature
        return payload
        
    @classmethod
    def get_auth_headers(cls) -> dict:
        return {
            "X-MBX-APIKEY": settings.BINANCE_API_KEY
        }
