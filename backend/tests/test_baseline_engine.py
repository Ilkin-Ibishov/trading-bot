"""
Baseline Engine Test Suite
==========================
Tests for BaselineEngine.generate_reference_decision() — the deterministic
EMA-cross decision generator that produces reference decisions for divergence
measurement.

All tests are pure unit tests with synthetic MarketFeatures. No network calls.
"""
import math
import pytest
from backend.modules.strategy_state.baseline_engine import BaselineEngine
from backend.modules.market_data.feature_engine import MarketFeatures


@pytest.fixture
def engine():
    return BaselineEngine()


def _make_features(**overrides) -> MarketFeatures:
    """Create a MarketFeatures instance with sensible defaults and overrides."""
    defaults = {
        "price": 67000.0,
        "change_1m": 0.0,
        "change_5m": 0.0,
        "rsi": 50.0,
        "ema_relation": "flat",
        "volume_state": "Average",
        "regime": "sideways",
        "is_warmup": False,
        "atr_pct": 0.03,
        "rsi_slope": 0.0,
        "ema_distance_pct": 0.0,
        "volume_ratio": 1.0,
    }
    defaults.update(overrides)
    return MarketFeatures(**defaults)


# ================================================================== #
# GROUP 1 — EMA Fast > Slow → BUY
# ================================================================== #

class TestBullishCross:
    """When ema_relation is bullish_cross and RSI is not overbought, decision must be BUY."""

    def test_bullish_cross_normal_rsi_buys(self, engine):
        features = _make_features(ema_relation="bullish_cross", rsi=50.0)
        result = engine.generate_reference_decision("test-1", features)
        assert result["decision"] == "BUY"

    def test_bullish_cross_low_rsi_buys(self, engine):
        features = _make_features(ema_relation="bullish_cross", rsi=30.0)
        result = engine.generate_reference_decision("test-2", features)
        assert result["decision"] == "BUY"

    def test_bullish_cross_boundary_rsi_74_buys(self, engine):
        """RSI just below the 75 overbought filter — should still BUY."""
        features = _make_features(ema_relation="bullish_cross", rsi=74.9)
        result = engine.generate_reference_decision("test-3", features)
        assert result["decision"] == "BUY"

    def test_bullish_cross_overbought_rsi_holds(self, engine):
        """RSI >= 75 with bullish cross should be filtered to HOLD."""
        features = _make_features(ema_relation="bullish_cross", rsi=75.0)
        result = engine.generate_reference_decision("test-4", features)
        assert result["decision"] == "HOLD"

    def test_bullish_cross_extreme_overbought_holds(self, engine):
        features = _make_features(ema_relation="bullish_cross", rsi=90.0)
        result = engine.generate_reference_decision("test-5", features)
        assert result["decision"] == "HOLD"


# ================================================================== #
# GROUP 2 — EMA Fast < Slow → SELL
# ================================================================== #

class TestBearishCross:
    """When ema_relation is bearish_cross and RSI is not oversold, decision must be SELL."""

    def test_bearish_cross_normal_rsi_sells(self, engine):
        features = _make_features(ema_relation="bearish_cross", rsi=50.0)
        result = engine.generate_reference_decision("test-6", features)
        assert result["decision"] == "SELL"

    def test_bearish_cross_high_rsi_sells(self, engine):
        features = _make_features(ema_relation="bearish_cross", rsi=70.0)
        result = engine.generate_reference_decision("test-7", features)
        assert result["decision"] == "SELL"

    def test_bearish_cross_boundary_rsi_26_sells(self, engine):
        """RSI just above the 25 oversold filter — should still SELL."""
        features = _make_features(ema_relation="bearish_cross", rsi=25.1)
        result = engine.generate_reference_decision("test-8", features)
        assert result["decision"] == "SELL"

    def test_bearish_cross_oversold_rsi_holds(self, engine):
        """RSI <= 25 with bearish cross should be filtered to HOLD."""
        features = _make_features(ema_relation="bearish_cross", rsi=25.0)
        result = engine.generate_reference_decision("test-9", features)
        assert result["decision"] == "HOLD"

    def test_bearish_cross_extreme_oversold_holds(self, engine):
        features = _make_features(ema_relation="bearish_cross", rsi=10.0)
        result = engine.generate_reference_decision("test-10", features)
        assert result["decision"] == "HOLD"


# ================================================================== #
# GROUP 3 — Equal / Flat EMAs → HOLD
# ================================================================== #

class TestFlatEMA:
    """When ema_relation is flat, decision must be HOLD."""

    def test_flat_ema_holds(self, engine):
        features = _make_features(ema_relation="flat", rsi=50.0)
        result = engine.generate_reference_decision("test-11", features)
        assert result["decision"] == "HOLD"

    def test_flat_ema_low_rsi_holds(self, engine):
        """Even with low RSI, flat EMAs should hold (unless extreme reversion triggers)."""
        features = _make_features(ema_relation="flat", rsi=30.0, regime="sideways")
        result = engine.generate_reference_decision("test-12", features)
        assert result["decision"] == "HOLD"

    def test_flat_ema_high_rsi_holds(self, engine):
        features = _make_features(ema_relation="flat", rsi=80.0)
        result = engine.generate_reference_decision("test-13", features)
        assert result["decision"] == "HOLD"


# ================================================================== #
# GROUP 4 — Threshold-Flat Zone → HOLD
# ================================================================== #

class TestThresholdFlatZone:
    """
    The 0.001 threshold zone where EMAs are nearly equal.
    Flat zone must always resolve to HOLD unless extreme reversion
    triggers override it.
    """

    def test_flat_zone_neutral_rsi(self, engine):
        features = _make_features(ema_relation="flat", rsi=50.0)
        result = engine.generate_reference_decision("test-14", features)
        assert result["decision"] == "HOLD"

    def test_extreme_reversion_overrides_flat(self, engine):
        """
        When regime is trend_down AND RSI < 20, the extreme reversion
        rule fires BUY regardless of ema_relation.
        """
        features = _make_features(
            ema_relation="flat",
            rsi=15.0,
            regime="trend_down"
        )
        result = engine.generate_reference_decision("test-15", features)
        assert result["decision"] == "BUY"

    def test_extreme_reversion_boundary_rsi_20(self, engine):
        """RSI exactly at 20 should NOT trigger extreme reversion (< 20, not <=)."""
        features = _make_features(
            ema_relation="flat",
            rsi=20.0,
            regime="trend_down"
        )
        result = engine.generate_reference_decision("test-16", features)
        assert result["decision"] == "HOLD"

    def test_extreme_reversion_requires_trend_down(self, engine):
        """Even with RSI < 20, if regime is NOT trend_down, no reversion override."""
        features = _make_features(
            ema_relation="flat",
            rsi=15.0,
            regime="sideways"
        )
        result = engine.generate_reference_decision("test-17", features)
        assert result["decision"] == "HOLD"


# ================================================================== #
# GROUP 5 — NaN Input Handling
# ================================================================== #

class TestNaNInputHandling:
    """
    NaN values in feature inputs must fail explicitly or produce
    a deterministic fallback — never silently corrupt decisions.
    """

    def test_nan_rsi_clamped_to_neutral(self, engine):
        """
        NaN RSI is clamped to 50.0 (neutral). With flat EMA, this produces HOLD.
        """
        features = _make_features(rsi=float("nan"), ema_relation="flat")
        result = engine.generate_reference_decision("test-nan-1", features)
        assert result["decision"] == "HOLD"

    def test_nan_rsi_bullish_cross_buys(self, engine):
        """
        With NaN RSI clamped to 50.0, bullish_cross + RSI 50 < 75 fires BUY.
        """
        features = _make_features(rsi=float("nan"), ema_relation="bullish_cross")
        result = engine.generate_reference_decision("test-nan-2", features)
        assert result["decision"] == "BUY"

    def test_nan_rsi_bearish_cross_sells(self, engine):
        """
        With NaN RSI clamped to 50.0, bearish_cross + RSI 50 > 25 fires SELL.
        """
        features = _make_features(rsi=float("nan"), ema_relation="bearish_cross")
        result = engine.generate_reference_decision("test-nan-3", features)
        assert result["decision"] == "SELL"

    def test_result_structure_always_valid(self, engine):
        """Every result must contain the required keys regardless of input."""
        features = _make_features()
        result = engine.generate_reference_decision("test-struct", features)
        assert "signal_id" in result
        assert "baseline_type" in result
        assert "decision" in result
        assert "price_context" in result
        assert result["signal_id"] == "test-struct"
        assert result["baseline_type"] == "EMA_CROSS_V2"
        assert result["decision"] in ("BUY", "SELL", "HOLD")
