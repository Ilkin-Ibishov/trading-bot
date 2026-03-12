import sys
import logging
import json
import asyncio

logging.basicConfig(level=logging.ERROR)

from backend.adapters.public_client import PublicExchangeClient
from backend.modules.market_data.feature_engine import MarketFeatureEngine
from backend.modules.strategy_state.ai_genesis import LiveAIGenerator
from backend.modules.prompt_module.prompt_engine import PromptTemplate

def verify():
    # 1. Fetch 60 candles via public client
    client = PublicExchangeClient()
    klines = client.get_klines("BTCUSDT", "1m", limit=60)
    
    if len(klines) < 60:
        print("Not enough klines. Got", len(klines))
        return
        
    live_price = float(client.get_price("BTCUSDT"))
    
    # 2. Compute Features
    features = MarketFeatureEngine.compute_features(klines, live_price)
    
    print("--- 1. CONCRETE MARKET FEATURES OUTPUT ---")
    print(json.dumps(features.dict(), indent=2))
    print("\n")
    
    # 3. Simulate Prompt Generation
    tpl = PromptTemplate(
        template_id="phase14_behavioral_validation",
        version="prompt_v7",
        template_string="""You are a strict internal AI trading evaluation agent restricted to BTCUSDT.

Your task is to evaluate short-term market state independently and return only one JSON object.

CURRENT MARKET SNAPSHOT:

Price: {price}
1m Change: {change_1m}%
5m Change: {change_5m}%
Market Regime: {regime}
RSI: {rsi}
EMA Fast vs Slow: {ema_relation}
Volume Ratio: {volume_ratio}
ATR %: {atr_pct}
RSI Slope (3m): {rsi_slope}
EMA Distance %: {ema_distance_pct}

REFERENCE ONLY:

Baseline currently suggests: {baseline_decision}

RULES:

* Your decision must target whether price is more likely to be higher, lower, or unchanged exactly 5 minutes from now.
* Baseline is reference only, not authority.
* You may disagree with baseline.
* Prefer HOLD if evidence is weak.
* Confidence must reflect uncertainty honestly.
* Reason must mention at least one concrete market feature.
* Confidence must be an integer percentage like 65, 72, 80 — never decimals like 0.8

REQUIRED OUTPUT:

{{
"decision": "BUY" | "SELL" | "HOLD",
"confidence": number,
"reason": "One short sentence referencing a market feature."
}}

Return JSON only.
No markdown.
No extra text."""
    )
    
    final_prompt = tpl.template_string.format(
        price=features.price,
        change_1m=features.change_1m,
        change_5m=features.change_5m,
        regime=features.regime,
        rsi=features.rsi,
        ema_relation=features.ema_relation,
        volume_ratio=features.volume_ratio,
        atr_pct=features.atr_pct,
        rsi_slope=features.rsi_slope,
        ema_distance_pct=features.ema_distance_pct,
        baseline_decision="HOLD"
    )
    
    with open("c:/Programming/Trading-bot/backend/v7_output_clean.txt", "w", encoding="utf-8") as f:
        f.write("--- 1. CONCRETE MARKET FEATURES OUTPUT ---\n")
        f.write(json.dumps(features.dict(), indent=2))
        f.write("\n\n--- 2. EXACT PROMPT PAYLOAD ---\n")
        f.write(final_prompt)

if __name__ == "__main__":
    verify()
