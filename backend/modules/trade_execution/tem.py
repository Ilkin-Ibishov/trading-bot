import time
import logging
from datetime import datetime
from backend.core.config import settings
from backend.modules.strategy_state.ssm import StrategyStateModule
from backend.modules.strategy_state.ai_genesis import SignalIntent
from backend.adapters.signed_client import SignedExchangeClient
from backend.modules.position_management.pmm import PositionManagementModule
from backend.core.exceptions import VerificationFailure, RiskGuardFailure

logger = logging.getLogger("TradeExecutionService")

class TradeExecutionService:
    """
    TEM - The SOLE execution authority.
    Orchestrates the lifecycle: IDLE -> SUBMITTING -> VERIFYING -> OPEN -> CLOSING -> CLOSED.
    Handles Position Verification bounded by timeouts.
    """
    def __init__(self):
        self.signed_client = SignedExchangeClient()
        self.pmm = PositionManagementModule()
        self.verification_timeout_sec = 10.0
        self.verification_poll_interval = 2.0

    def execute_intent(self, intent: SignalIntent) -> dict:
        """
        Executes a validated intent.
        ASSUMES Risk Guard and Mutex Locks are already cleared.
        """
        signal_id = intent.signal_id
        
        # 1. Check Kill Switch (Shadow Mode)
        if StrategyStateModule.is_kill_switch_active():
            # In Shadow mode, we log the theoretical delay and abort.
            logger.info(f"[SHADOW MODE] Aborting Execution for {signal_id}. Intent logged.")
            return {
                "signal_id": signal_id,
                "status": "SCREENDOOR_SHADOW_MODE",
                "abort_reason": "kill_switch_active"
            }

        # 2. SUBMITTING
        StrategyStateModule.transition_state("SUBMITTING", signal_id)
        
        logger.info(f"[EXECUTION STARTED] | Signal: {signal_id} | Side: {intent.side} | Qty: {intent.quantity}")
        
        # Place the order via Canonical Signer (inside signed_client)
        # Note: If this fails, the Exception propogates to the caller/TLM.
        order_response = self.signed_client.place_order(
            symbol=intent.symbol,
            side=intent.side,
            order_type=intent.order_type,
            quantity=intent.quantity,
            signal_id=signal_id
        )
        
        logger.info(f"[EXCHANGE RESPONDED] | Signal: {signal_id} | Status: {order_response.get('status')}")

        # 3. VERIFYING
        StrategyStateModule.transition_state("VERIFYING", signal_id)
        
        # We must actively poll the PositionRisk endpoint to verify reality.
        verified_position = self._verify_position_truth_loop(intent)
        
        # 4. OPEN/CLOSED
        if verified_position["position_amount"] == 0:
            final_state = "CLOSED"
        else:
            final_state = "OPEN"
            
        StrategyStateModule.transition_state(final_state, signal_id)
        
        return {
            "signal_id": signal_id,
            "status": "SUCCESS",
            "position": verified_position,
            "raw_response": order_response
        }

    def _verify_position_truth_loop(self, intent: SignalIntent) -> dict:
        """
        Polls PMM up to the timeout.
        If it fails to verify the expected directional size, raises VerificationFailure.
        """
        start_time = time.time()
        
        while (time.time() - start_time) < self.verification_timeout_sec:
            pos = self.pmm.get_position_truth(intent.symbol, signal_id=intent.signal_id)
            amt = pos["position_amount"]
            
            # Simple check based on intended side.
            if intent.side == "BUY" and amt > 0:
                logger.info(f"[VERIFICATION SUCCESS] | Signal: {intent.signal_id} | Amount: {amt}")
                return pos
            elif intent.side == "SELL" and amt < 0:
                logger.info(f"[VERIFICATION SUCCESS] | Signal: {intent.signal_id} | Amount: {amt}")
                return pos
            elif intent.side == "CLOSE": # Placeholder for close intent logic
                if amt == 0:
                     logger.info(f"[VERIFICATION SUCCESS] | Signal: {intent.signal_id} | Amount: {amt}")
                     return pos
                
            time.sleep(self.verification_poll_interval)
            
        # If loop exits without returning, we timed out. State is UNCERTAIN.
        raise VerificationFailure(
            raw_reason=f"Position Verification Timeout ({self.verification_timeout_sec}s exceeded). Expected confirmation of {intent.side}.",
            signal_id=intent.signal_id
        )

    def force_close_position(self, symbol: str, signal_id: str) -> dict:
        """Helper to close out open positions."""
        StrategyStateModule.transition_state("CLOSING", signal_id)
        pos = self.pmm.get_position_truth(symbol, signal_id=signal_id)
        amt = pos["position_amount"]
        
        if amt == 0:
            StrategyStateModule.transition_state("CLOSED", signal_id)
            return {"status": "ALREADY_CLOSED"}
            
        close_side = "SELL" if amt > 0 else "BUY"
        close_qty = abs(amt)
        
        logger.info(f"[CLOSING POSITION] | Signal: {signal_id} | Side: {close_side} | Qty: {close_qty}")
        
        order_response = self.signed_client.place_order(
            symbol=symbol,
            side=close_side,
            order_type="MARKET",
            quantity=close_qty,
            signal_id=signal_id,
            reduceOnly="true" # Enforce closing semantics
        )
        
        StrategyStateModule.transition_state("VERIFYING", signal_id)
        # Mock verification loop for close
        start_time = time.time()
        while (time.time() - start_time) < self.verification_timeout_sec:
             new_pos = self.pmm.get_position_truth(symbol, signal_id=signal_id)
             if new_pos["position_amount"] == 0:
                  StrategyStateModule.transition_state("CLOSED", signal_id)
                  return {"status": "SUCCESS", "raw_response": order_response}
             time.sleep(self.verification_poll_interval)
             
        raise VerificationFailure(
            raw_reason=f"Position Close Verification Timeout ({self.verification_timeout_sec}s exceeded).",
            signal_id=signal_id
        )
