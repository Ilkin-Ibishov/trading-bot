import logging
import math
from backend.modules.market_data.feature_engine import MarketFeatures

logger = logging.getLogger("BaselineEngine")

class BaselineEngine:
    """
    Phase 3/15: Deterministic Baseline Engine.
    EMA Cross generator. Does NOT execute trades. Only produces reference decisions.
    Evaluated parallel to the AI decision based on the exact same canonical MarketFeatures object.
    """
    def __init__(self):
        pass

    def generate_reference_decision(self, signal_id: str, features: MarketFeatures) -> dict:
        """
        Takes the identical canonical MarketFeatures seen by the AI and produces the baseline intent.
        """
        price = features.price
        
        # NaN guard: clamp corrupted RSI to neutral 50.0 to prevent silent decision skipping
        rsi = features.rsi
        if math.isnan(rsi):
            logger.warning(f"[BASELINE] NaN RSI detected for {signal_id}. Clamping to 50.0.")
            rsi = 50.0
        
        # Real Math baseline evaluation
        decision = "HOLD"
        
        # Core Rule: Buy if fast crossed over slow, Sell if fast crossed under slow
        if features.ema_relation == "bullish_cross":
            # Filter: Don't buy if heavily overbought
            if rsi < 75.0:
                decision = "BUY"
                
        elif features.ema_relation == "bearish_cross":
            # Filter: Don't sell if heavily oversold
            if rsi > 25.0:
                decision = "SELL"
                
        # Optional: Force exits/entries in extreme regimes
        if features.regime == "trend_down" and rsi < 20.0:
            decision = "BUY" # Extreme reversion expectation
            
        logger.info(f"[BASELINE _REFERENCE] | Signal: {signal_id} | EMA-Sim Decision: {decision}")
        
        return {
            "signal_id": signal_id,
            "baseline_type": "EMA_CROSS_V2",
            "decision": decision,
            "price_context": price
        }
