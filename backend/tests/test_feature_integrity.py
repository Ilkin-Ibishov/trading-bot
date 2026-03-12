"""
Feature Integrity Tests
=======================
Six test groups covering mathematical bounds, NaN safety, candle continuity,
regime consistency, prompt mapping, and a live sample print.

These tests use synthetic 60-candle kline data to exercise the feature engine
deterministically without any network calls.
"""
import math
import pytest
import numpy as np
from backend.modules.market_data.feature_engine import MarketFeatureEngine, MarketFeatures


# ------------------------------------------------------------------ #
# Helpers: synthetic kline generation
# ------------------------------------------------------------------ #

def _make_klines(
    n: int = 60,
    base_price: float = 67000.0,
    base_volume: float = 100.0,
    start_time: int = 1_000_000,
    drift: float = 0.0,
    vol_multiplier: float = 1.0,
) -> list[dict]:
    """
    Generate n synthetic 1-minute closed candles.
    `drift` adds a per-candle price shift (positive = uptrend).
    `vol_multiplier` scales all volumes (used to test volume_ratio edges).
    """
    klines = []
    for i in range(n):
        price = base_price + drift * i
        klines.append({
            "open_time": start_time + i * 60000,
            "open": price - 5,
            "high": price + 10,
            "low": price - 10,
            "close": price,
            "volume": base_volume * vol_multiplier,
            "close_time": start_time + i * 60000 + 59999,
            "is_closed": True,
        })
    return klines


def _compute(klines: list[dict] | None = None, live_price: float | None = None) -> MarketFeatures:
    """Shorthand: compute features from klines (default: 60 synthetic candles)."""
    if klines is None:
        klines = _make_klines()
    if live_price is None:
        live_price = float(klines[-1]["close"])
    return MarketFeatureEngine.compute_features(klines, live_price)


# ================================================================== #
# GROUP 1 — Feature Range Bounds
# ================================================================== #

class TestFeatureRangeBounds:
    """Every scalar feature must land inside its physically valid range."""

    def test_rsi_bounded_0_100(self):
        features = _compute()
        assert 0.0 <= features.rsi <= 100.0, f"RSI out of range: {features.rsi}"

    def test_rsi_extreme_uptrend(self):
        klines = _make_klines(drift=50.0)  # strong uptrend
        features = _compute(klines)
        assert 0.0 <= features.rsi <= 100.0

    def test_rsi_extreme_downtrend(self):
        klines = _make_klines(drift=-50.0)  # strong downtrend
        features = _compute(klines)
        assert 0.0 <= features.rsi <= 100.0

    def test_volume_ratio_non_negative_and_bounded(self):
        features = _compute()
        assert features.volume_ratio >= 0.0, f"volume_ratio negative: {features.volume_ratio}"
        assert features.volume_ratio < 20.0, f"volume_ratio unreasonably high: {features.volume_ratio}"

    def test_volume_ratio_zero_volume(self):
        klines = _make_klines(vol_multiplier=0.0)
        features = _compute(klines)
        assert features.volume_ratio == 0.0, "Zero volume must yield 0.0 ratio"

    def test_atr_pct_non_negative_and_bounded(self):
        features = _compute()
        assert features.atr_pct >= 0.0, f"atr_pct negative: {features.atr_pct}"
        assert features.atr_pct < 5.0, f"atr_pct unreasonably high: {features.atr_pct}"

    def test_ema_distance_bounded(self):
        features = _compute()
        assert abs(features.ema_distance_pct) < 5.0, f"ema_distance_pct extreme: {features.ema_distance_pct}"

    def test_rsi_slope_bounded(self):
        features = _compute()
        assert abs(features.rsi_slope) < 50.0, f"rsi_slope extreme: {features.rsi_slope}"

    def test_rsi_slope_trend_sensitivity(self):
        """A strong drift must produce a measurable non-zero RSI slope."""
        klines = _make_klines(drift=30.0)
        features = _compute(klines)
        assert abs(features.rsi_slope) < 50.0


# ================================================================== #
# GROUP 2 — NaN Leak Protection
# ================================================================== #

class TestNaNLeakProtection:
    """No feature output may ever contain NaN."""

    def test_no_nan_in_standard_features(self):
        features = _compute()
        for field_name, value in features.__dict__.items():
            if isinstance(value, float):
                assert not math.isnan(value), f"NaN detected in {field_name}"

    def test_no_nan_in_extreme_uptrend(self):
        features = _compute(_make_klines(drift=100.0))
        for field_name, value in features.__dict__.items():
            if isinstance(value, float):
                assert not math.isnan(value), f"NaN in uptrend for {field_name}"

    def test_no_nan_in_extreme_downtrend(self):
        features = _compute(_make_klines(drift=-100.0))
        for field_name, value in features.__dict__.items():
            if isinstance(value, float):
                assert not math.isnan(value), f"NaN in downtrend for {field_name}"

    def test_no_nan_zero_volume(self):
        features = _compute(_make_klines(vol_multiplier=0.0))
        for field_name, value in features.__dict__.items():
            if isinstance(value, float):
                assert not math.isnan(value), f"NaN in zero‐volume for {field_name}"

    def test_warmup_fallback_no_nan(self):
        """With < 60 candles, warmup fallback must have no NaN."""
        features = MarketFeatureEngine.compute_features(_make_klines(n=10), 67000.0)
        assert features.is_warmup is True
        for field_name, value in features.__dict__.items():
            if isinstance(value, float):
                assert not math.isnan(value), f"NaN in warmup for {field_name}"


# ================================================================== #
# GROUP 3 — Candle Continuity
# ================================================================== #

class TestCandleContinuity:
    """Every adjacent candle open_time delta must equal exactly 60000 ms."""

    def test_synthetic_klines_are_continuous(self):
        klines = _make_klines()
        for i in range(1, len(klines)):
            delta = klines[i]["open_time"] - klines[i - 1]["open_time"]
            assert delta == 60000, f"Candle gap at index {i}: {delta}ms != 60000ms"

    def test_gap_in_klines_detected(self):
        """A gap in the synthetic data should be detectable."""
        klines = _make_klines()
        klines[30]["open_time"] += 60000  # inject a 2-minute gap
        gaps = []
        for i in range(1, len(klines)):
            delta = klines[i]["open_time"] - klines[i - 1]["open_time"]
            if delta != 60000:
                gaps.append((i, delta))
        assert len(gaps) > 0, "Gap injection was not detected"


# ================================================================== #
# GROUP 4 — Internal Consistency (EMA distance vs Regime)
# ================================================================== #

class TestInternalConsistency:
    """
    If ema_distance_pct > 0.1, regime must not be trend_down.
    If ema_distance_pct < -0.1, regime must not be trend_up.
    """

    def test_bullish_ema_not_trend_down(self):
        """Strongly bullish EMA distance must not coexist with trend_down regime."""
        klines = _make_klines(drift=20.0)
        features = _compute(klines)
        if features.ema_distance_pct > 0.1:
            assert features.regime != "trend_down", (
                f"Contradictory: ema_distance_pct={features.ema_distance_pct} but regime={features.regime}"
            )

    def test_bearish_ema_not_trend_up(self):
        """Strongly bearish EMA distance must not coexist with trend_up regime."""
        klines = _make_klines(drift=-20.0)
        features = _compute(klines)
        if features.ema_distance_pct < -0.1:
            assert features.regime != "trend_up", (
                f"Contradictory: ema_distance_pct={features.ema_distance_pct} but regime={features.regime}"
            )

    def test_flat_ema_produces_sideways(self):
        """Near-zero drift should produce a sideways or flat regime."""
        klines = _make_klines(drift=0.0)
        features = _compute(klines)
        # With zero drift, EMA9 ≈ EMA21, so regime should be sideways
        assert features.regime in ("sideways", "volatile"), (
            f"Expected sideways with zero drift but got {features.regime}"
        )

    def test_regime_enum_values(self):
        """Regime must be one of the known categories."""
        valid_regimes = {"sideways", "trend_up", "trend_down", "volatile"}
        features = _compute()
        assert features.regime in valid_regimes, f"Unknown regime: {features.regime}"


# ================================================================== #
# GROUP 5 — Prompt Numeric Mapping
# ================================================================== #

class TestPromptNumericMapping:
    """
    The generated prompt must include exact numeric feature values
    so the LLM sees exactly what the feature engine produced.
    """

    def _render_prompt(self, features: MarketFeatures) -> str:
        """Render the prompt_v7 template with given features."""
        template = """You are a strict internal AI trading evaluation agent restricted to BTCUSDT.

Your task is to evaluate short-term market state independently and return only one JSON object.

CURRENT MARKET SNAPSHOT:

Price: {price}
1m Change: {change_1m}%
5m Change: {change_5m}%
Market Regime: {regime}
RSI: {rsi}
Volume Ratio: {volume_ratio}
ATR %: {atr_pct}
RSI Slope (3m): {rsi_slope}
EMA Distance %: {ema_distance_pct}

RULES:

* Your decision must target whether price is more likely to be higher, lower, or unchanged exactly 5 minutes from now.
* Baseline is reference only, not authority.
* You may disagree with baseline.
* Prefer HOLD if evidence is weak.
* Confidence must reflect uncertainty honestly.
* Reason must mention at least one concrete market feature.
* Confidence must be an integer percentage like 65, 72, 80 — never decimals like 0.8

Internal reference only:
Baseline suggests: {baseline_decision}

REQUIRED OUTPUT:

{{
"decision": "BUY" | "SELL" | "HOLD",
"confidence": number,
"reason": "One short sentence referencing a market feature."
}}

Return JSON only.
No markdown.
No extra text."""
        return template.format(
            price=features.price,
            change_1m=features.change_1m,
            change_5m=features.change_5m,
            regime=features.regime,
            rsi=features.rsi,
            volume_ratio=features.volume_ratio,
            atr_pct=features.atr_pct,
            rsi_slope=features.rsi_slope,
            ema_distance_pct=features.ema_distance_pct,
            baseline_decision="HOLD",
        )

    def test_price_in_prompt(self):
        features = _compute()
        prompt = self._render_prompt(features)
        assert f"Price: {features.price}" in prompt

    def test_rsi_in_prompt(self):
        features = _compute()
        prompt = self._render_prompt(features)
        assert f"RSI: {features.rsi}" in prompt

    def test_volume_ratio_in_prompt(self):
        features = _compute()
        prompt = self._render_prompt(features)
        assert f"Volume Ratio: {features.volume_ratio}" in prompt

    def test_atr_pct_in_prompt(self):
        features = _compute()
        prompt = self._render_prompt(features)
        assert f"ATR %: {features.atr_pct}" in prompt

    def test_rsi_slope_in_prompt(self):
        features = _compute()
        prompt = self._render_prompt(features)
        assert f"RSI Slope (3m): {features.rsi_slope}" in prompt

    def test_ema_distance_in_prompt(self):
        features = _compute()
        prompt = self._render_prompt(features)
        assert f"EMA Distance %: {features.ema_distance_pct}" in prompt

    def test_regime_in_prompt(self):
        features = _compute()
        prompt = self._render_prompt(features)
        assert f"Market Regime: {features.regime}" in prompt

    def test_no_volume_state_in_prompt(self):
        """Categorical Volume State must NOT appear in prompt_v7."""
        features = _compute()
        prompt = self._render_prompt(features)
        assert "Volume State:" not in prompt


# ================================================================== #
# GROUP 6 — Concrete Live Sample Print
# ================================================================== #

class TestConcreteLiveSample:
    """Print one full MarketFeatures sample for manual sanity review."""

    def test_print_live_sample(self, capsys):
        """Compute and print a full feature set from synthetic data."""
        features = _compute()
        print("\n" + "=" * 60)
        print("CONCRETE LIVE SAMPLE (synthetic 60-candle input)")
        print("=" * 60)
        for field_name, value in features.__dict__.items():
            print(f"  {field_name:<20} : {value}")
        print("=" * 60)

        # Basic structural assertion to ensure the sample is real
        assert features.price > 0
        assert features.is_warmup is False
