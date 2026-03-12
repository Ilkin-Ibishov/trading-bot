from backend.core.config import settings
from backend.core.exceptions import RiskGuardFailure
from backend.modules.strategy_state.ai_genesis import SignalIntent
from backend.modules.position_management.pmm import PositionManagementModule

class RiskGuardModule:
    """
    RGM - Evaluates intent against risk rules (duplicate prevention, MVP limits).
    """
    def __init__(self):
        self.pmm = PositionManagementModule()

    def validate_intent(self, intent: SignalIntent) -> bool:
        """
        Validates signal intent. Raises RiskGuardFailure if blocked.
        """
        if intent.symbol != settings.TRADE_SYMBOL:
            raise RiskGuardFailure(
                f"MVP Violation: Only {settings.TRADE_SYMBOL} is allowed. Received {intent.symbol}.",
                signal_id=intent.signal_id
            )

        if intent.quantity <= 0:
            raise RiskGuardFailure(
                f"Quantity must be greater than 0. Received: {intent.quantity}",
                signal_id=intent.signal_id
            )

        # Check existing position state
        try:
            position = self.pmm.get_position_truth(intent.symbol, signal_id=intent.signal_id)
            current_amt = position["position_amount"]
        except Exception as e:
            # If position check fails, we must abort risk execution safely.
            raise RiskGuardFailure(
                f"Could not verify current position state to ensure safety. Error: {str(e)}",
                signal_id=intent.signal_id
            )

        # Basic same-side duplicate block for Phase 1
        if intent.side == "BUY" and current_amt > 0:
            raise RiskGuardFailure(
                "Duplicate BUY blocked: Position already net LONG.",
                signal_id=intent.signal_id
            )
        
        if intent.side == "SELL" and current_amt < 0:
            raise RiskGuardFailure(
                "Duplicate SELL blocked: Position already net SHORT.",
                signal_id=intent.signal_id
            )
            
        return True
