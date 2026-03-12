from backend.adapters.signed_client import SignedExchangeClient
from backend.core.config import settings
from backend.core.exceptions import ExchangeBusinessFailure

class PositionManagementModule:
    """
    PMM - Position Management Module.
    Fetches strict position truth to enforce the UNCERTAIN state resolution.
    """
    def __init__(self):
        self.signed_client = SignedExchangeClient()

    def get_position_truth(self, symbol: str = None, signal_id: str = None) -> dict:
        """
        Retrieves the exact numerical state of the position.
        This is the only admitted truth for active orders.
        """
        target_symbol = symbol or settings.TRADE_SYMBOL
        
        # positionRisk returns a list of all positions (if symbol omitted) or a single-item list
        data = self.signed_client.get_position_risk(symbol=target_symbol, signal_id=signal_id)
        
        if not data:
            raise ExchangeBusinessFailure(
                f"Position Management Error: Binance returned empty position risk for {target_symbol}",
                status_code=404,
                signal_id=signal_id
            )
            
        # For simplicity in MVP, assume single symbol one-way mode
        pos_data = data[0]
        
        return {
            "symbol": pos_data["symbol"],
            "position_amount": float(pos_data["positionAmt"]),
            "entry_price": float(pos_data["entryPrice"]),
            "mark_price": float(pos_data["markPrice"]),
            "unrealized_pnl": float(pos_data["unRealizedProfit"]),
            "leverage": int(pos_data["leverage"])
        }
        
    def has_open_position(self, symbol: str = None, signal_id: str = None) -> bool:
        """Returns True if size > 0 or < 0."""
        pos = self.get_position_truth(symbol, signal_id=signal_id)
        return pos["position_amount"] != 0.0

    def get_account_balance(self, signal_id: str = None) -> float:
        """Fetches available balance."""
        data = self.signed_client.get_account(signal_id=signal_id)
        # Look for USDT balance
        for asset in data.get("assets", []):
            if asset["asset"] == "USDT":
                return float(asset["availableBalance"])
        return 0.0
