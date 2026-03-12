import requests
from requests.adapters import HTTPAdapter
from requests.packages.urllib3.util.retry import Retry
from backend.core.config import settings
from backend.core.exceptions import ExchangeTransportFailure, ExchangeBusinessFailure

class PublicExchangeClient:
    """
    Handles public endpoints. 
    Distinct connection pool and isolated lenient retry policy.
    """
    def __init__(self):
        self.session = requests.Session()
        # Lenient retry policy for public endpoints
        # Note: In requests < 2.30, total was used, kwargs changed slightly in urllib3 2.0. We use typical args.
        retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504])
        self.session.mount('https://', HTTPAdapter(max_retries=retries, pool_connections=10, pool_maxsize=10))
        self.base_url = settings.BINANCE_TESTNET_BASE_URL

    def _get(self, endpoint: str, params: dict = None) -> dict:
        url = f"{self.base_url}{endpoint}"
        try:
            response = self.session.get(url, params=params, timeout=5.0)
        except requests.exceptions.RequestException as e:
            # Transport failure
            raise ExchangeTransportFailure(f"Public Client Transport Error: {str(e)}", signal_id="PUBLIC_OP")

        if not response.ok:
            # Try to extract business failure reason
            err_code = None
            try:
                err_data = response.json()
                err_code = err_data.get("code")
                reason = err_data.get("msg", response.text)
            except Exception:
                reason = response.text
                
            raise ExchangeBusinessFailure(
                f"Public Client Business Error: {reason}",
                status_code=response.status_code,
                binance_code=err_code,
                signal_id="PUBLIC_OP"
            )
            
        return response.json()

    def get_price(self, symbol: str) -> float:
        data = self._get("/fapi/v1/ticker/price", {"symbol": symbol})
        return float(data["price"])

    def get_time(self) -> int:
        data = self._get("/fapi/v1/time")
        return data["serverTime"]

    def get_exchange_info(self) -> dict:
        return self._get("/fapi/v1/exchangeInfo")

    def get_klines(
        self,
        symbol: str,
        interval: str = "1m",
        limit: int = 60,
        start_time: int | None = None,
        end_time: int | None = None,
    ) -> list[dict]:
        """
        Fetches historical candlestick data.
        Maps raw binance arrays [open_time, open, high, low, close, vol, close_time, ...] 
        into semantic dictionaries.

        Optional start_time / end_time are millisecond timestamps forwarded as
        Binance startTime / endTime query parameters for historical range queries.
        """
        params: dict = {"symbol": symbol, "interval": interval, "limit": limit}
        if start_time is not None:
            params["startTime"] = start_time
        if end_time is not None:
            params["endTime"] = end_time
        data = self._get("/fapi/v1/klines", params)
        formatted = []
        for k in data:
            formatted.append({
                "open_time": int(k[0]),
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "volume": float(k[5]),
                "close_time": int(k[6]),
                "is_closed": bool(k[11]),
            })
        return formatted
