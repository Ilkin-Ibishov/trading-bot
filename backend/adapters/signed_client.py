import requests
from backend.core.config import settings
from backend.core.exceptions import ExchangeTransportFailure, ExchangeBusinessFailure
from backend.modules.exchange_signature.esm import ExchangeSignatureModule

class SignedExchangeClient:
    """
    Handles /fapi/v2/account, /fapi/v2/positionRisk, /fapi/v1/order.
    Strict, fast-fail failure policy. NO RETRIES.
    """
    def __init__(self):
        self.session = requests.Session()
        # Strict pooling, no inherent retries. If it fails, Abort and Log.
        self.base_url = settings.BINANCE_TESTNET_BASE_URL

    def _request(self, method: str, endpoint: str, params: dict = None, signal_id: str = None) -> dict:
        url = f"{self.base_url}{endpoint}"
        
        # Attach signature via ESM
        signed_payload = ExchangeSignatureModule.generate_signed_payload(params)
        headers = ExchangeSignatureModule.get_auth_headers()
        
        try:
            # Fast fail timeout (e.g., 3.0 seconds) to prevent overlapping locks
            if method.upper() == "GET":
                response = self.session.get(url, params=signed_payload, headers=headers, timeout=3.0)
            elif method.upper() == "POST":
                # Binance Futures accepts payload via query string OR body, query is standard with HMAC
                response = self.session.post(url, params=signed_payload, headers=headers, timeout=3.0)
            elif method.upper() == "DELETE":
                response = self.session.delete(url, params=signed_payload, headers=headers, timeout=3.0)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")
        except requests.exceptions.RequestException as e:
            # If transport drops, execution is UNCERTAIN.
            raise ExchangeTransportFailure(f"Signed Client Transport Error: {str(e)}", signal_id=signal_id)

        if not response.ok:
            err_code = None
            try:
                err_data = response.json()
                err_code = err_data.get("code")
                reason = err_data.get("msg", response.text)
            except Exception:
                reason = response.text
                
            raise ExchangeBusinessFailure(
                f"Signed Client Business Error: {reason}",
                status_code=response.status_code,
                binance_code=err_code,
                signal_id=signal_id
            )
            
        return response.json()

    def get_account(self, signal_id: str = None) -> dict:
        """Fetch account state."""
        return self._request("GET", "/fapi/v2/account", signal_id=signal_id)

    def get_position_risk(self, symbol: str, signal_id: str = None) -> list:
        """Fetch strict position truth."""
        return self._request("GET", "/fapi/v2/positionRisk", {"symbol": symbol}, signal_id=signal_id)

    def place_order(self, symbol: str, side: str, order_type: str, quantity: float, signal_id: str = None, **kwargs) -> dict:
        """Raw order explicitly bound to signal_id."""
        params = {
            "symbol": symbol,
            "side": side,
            "type": order_type,
            "quantity": quantity
        }
        params.update(kwargs)
        # Tie client order id to signal_id for verification/reconciliation
        if signal_id:
            # Binance allows newClientOrderId up to 36 chars
            safe_signal = str(signal_id)[:36]
            params["newClientOrderId"] = safe_signal

        return self._request("POST", "/fapi/v1/order", params=params, signal_id=signal_id)

    def cancel_order(self, symbol: str, order_id: int, signal_id: str = None) -> dict:
        return self._request("DELETE", "/fapi/v1/order", {"symbol": symbol, "orderId": order_id}, signal_id=signal_id)
