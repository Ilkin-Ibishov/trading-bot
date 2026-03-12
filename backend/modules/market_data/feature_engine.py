import pandas as pd
import numpy as np
import talib
from pydantic import BaseModel

class MarketFeatures(BaseModel):
    price: float
    change_1m: float
    change_5m: float
    rsi: float
    ema_relation: str
    volume_state: str
    regime: str
    is_warmup: bool = False
    atr_pct: float = 0.0
    rsi_slope: float = 0.0
    ema_distance_pct: float = 0.0
    volume_ratio: float = 0.0
    bb_position: float = 0.5        # Bollinger Band %B (0=lower, 0.5=mid, 1=upper)

class MarketFeatureEngine:
    """
    Pure mathematical derivation layer.
    Transforms the tightly-locked 60-candle deque block into canonical features.
    """
    @staticmethod
    def compute_features(klines: list[dict], live_price: float) -> MarketFeatures:
        if len(klines) < 60:
            # Fallback for startup warmup or insufficient history
            return MarketFeatures(
                price=live_price,
                change_1m=0.0,
                change_5m=0.0,
                rsi=50.0,
                ema_relation="flat",
                volume_state="Average",
                regime="sideways",
                is_warmup=True,
                atr_pct=0.0,
                rsi_slope=0.0,
                ema_distance_pct=0.0,
                volume_ratio=0.0,
                bb_position=0.5
            )

        # 1. Build strict DataFrame mapping
        df = pd.DataFrame(klines)
        df['close'] = df['close'].astype(float)
        df['volume'] = df['volume'].astype(float)
        
        # 2. Indicator Math (Candle-bound to avoid intraminute oscillating noise)
        close_array = df['close'].values
        volume_array = df['volume'].values

        # RSI (14)
        rsi_array = talib.RSI(close_array, timeperiod=14)
        current_rsi = float(rsi_array[-1]) if not np.isnan(rsi_array[-1]) else 50.0

        # EMAs (9 vs 21)
        ema9 = talib.EMA(close_array, timeperiod=9)
        ema21 = talib.EMA(close_array, timeperiod=21)
        
        c_ema9 = ema9[-1]
        c_ema21 = ema21[-1]

        # EMA distance % (signed scalar: how far is 9 from 21)
        ema_distance_pct = ((c_ema9 - c_ema21) / c_ema21) * 100
        
        if c_ema9 > c_ema21 * 1.001:
            ema_relation = "bullish_cross"
        elif c_ema9 < c_ema21 * 0.999:
            ema_relation = "bearish_cross"
        else:
            ema_relation = "flat"

        # RSI Slope (3m)
        rsi_slope = float(rsi_array[-1] - rsi_array[-4]) if not np.isnan(rsi_array[-4]) else 0.0

        # ATR (14 period) - Normalized as % of live price
        high_array = df['high'].values
        low_array = df['low'].values
        atr_array = talib.ATR(high_array, low_array, close_array, timeperiod=14)
        c_atr = float(atr_array[-1]) if not np.isnan(atr_array[-1]) else 0.0
        atr_pct = (c_atr / live_price) * 100 if live_price > 0 else 0.0

        # Volume State (Current vs 20-period Average)
        vol_sma20 = talib.SMA(volume_array, timeperiod=20)
        c_vol = volume_array[-1]
        c_vol_sma = vol_sma20[-1]
        
        volume_ratio = float(c_vol / c_vol_sma) if c_vol_sma > 0 else 0.0

        # Bollinger Bands (20-period, 2 std dev) — %B position
        bb_upper, bb_middle, bb_lower = talib.BBANDS(
            close_array, timeperiod=20, nbdevup=2, nbdevdn=2
        )
        bb_width = bb_upper[-1] - bb_lower[-1]
        bb_position = float(
            (close_array[-1] - bb_lower[-1]) / bb_width
        ) if bb_width > 0 and not np.isnan(bb_width) else 0.5

        if c_vol > c_vol_sma * 3.0:
            volume_state = "Extreme Surge"
        elif c_vol > c_vol_sma * 1.5:
            volume_state = "High"
        elif c_vol < c_vol_sma * 0.5:
            volume_state = "Low"
        else:
            volume_state = "Average"

        # Deltas (Live Price bound, reflecting explicit immediate movement relative to recent closes)
        last_close = close_array[-1]
        close_5m_ago = close_array[-6] # 6th element from end represents exactly 5 spans ago
        
        change_1m = ((live_price - last_close) / last_close) * 100
        change_5m = ((live_price - close_5m_ago) / close_5m_ago) * 100

        # Structural Regime Logic
        regime = "sideways"
        if ema_relation == "bullish_cross" and change_5m > 0.1:
            regime = "trend_up"
        elif ema_relation == "bearish_cross" and change_5m < -0.1:
            regime = "trend_down"
        
        if volume_state in ["Extreme Surge", "High"] and (current_rsi > 70 or current_rsi < 30):
            regime = "volatile"

        return MarketFeatures(
            price=round(live_price, 2),
            change_1m=round(change_1m, 3),
            change_5m=round(change_5m, 3),
            rsi=round(current_rsi, 1),
            ema_relation=ema_relation,
            volume_state=volume_state,
            regime=regime,
            atr_pct=round(atr_pct, 4),
            rsi_slope=round(rsi_slope, 2),
            ema_distance_pct=round(ema_distance_pct, 4),
            volume_ratio=round(volume_ratio, 2),
            bb_position=round(bb_position, 4)
        )
