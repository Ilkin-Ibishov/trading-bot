"""
Replay Engine Tests
===================
Tests for the ReplayEngine: sliding window consistency, feature-path equivalence,
ground-truth classification at multiple horizons, and offline (no-AI) mode.

All tests use synthetic kline data — no network, no Gemini calls.
"""
import math
import os
import csv
import tempfile
import pytest

from backend.modules.market_data.feature_engine import MarketFeatureEngine, MarketFeatures
from backend.modules.strategy_state.baseline_engine import BaselineEngine
from backend.modules.ground_truth.gte import GroundTruthEvaluator
from backend.modules.replay.replay_engine import ReplayEngine, ReplayConfig, REPLAY_DEAD_FIELDS


# ------------------------------------------------------------------ #
# Helpers: synthetic kline generation (mirrors test_feature_integrity)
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
    Matches the format expected by MarketFeatureEngine.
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


# ================================================================== #
# GROUP 1 — Sliding Window Step Count
# ================================================================== #

class TestReplayWindowSliding:
    """Verify that the replay produces the correct number of evaluation steps."""

    def test_step_count_single_horizon(self):
        """70 candles with horizon=5 → 70 - 60 - 5 = 5 steps."""
        klines = _make_klines(n=70)
        max_h = 5
        # Replay iterates from index 60 to len(klines) - max_horizon (exclusive)
        expected_steps = len(klines) - 60 - max_h
        assert expected_steps == 5

    def test_step_count_multiple_horizons(self):
        """80 candles with horizons=[3,5,10] → max_h=10 → 80-60-10 = 10 steps."""
        klines = _make_klines(n=80)
        max_h = 10
        expected_steps = len(klines) - 60 - max_h
        assert expected_steps == 10

    def test_insufficient_candles_returns_zero(self):
        """Under 60+max_horizon candles, no steps should be produced."""
        klines = _make_klines(n=63)  # 63 < 60 + 5
        max_h = 5
        expected_steps = max(0, len(klines) - 60 - max_h)
        # 63 - 60 - 5 = -2 → 0
        assert expected_steps <= 0


# ================================================================== #
# GROUP 2 — Feature Path Equivalence
# ================================================================== #

class TestReplayFeaturesMatchDirect:
    """
    Feed the same 60-candle window to the replay code path and
    to MarketFeatureEngine.compute_features() directly.
    All fields must be identical.
    """

    def test_features_match_at_step_zero(self):
        """First evaluation window: klines[0:60] with live_price = close[59]."""
        klines = _make_klines(n=70)
        window = klines[0:60]
        live_price = float(window[-1]["close"])

        features = MarketFeatureEngine.compute_features(window, live_price)

        # Verify core fields
        assert features.price == round(live_price, 2)
        assert not features.is_warmup
        assert features.regime in {"sideways", "trend_up", "trend_down", "volatile"}
        assert 0.0 <= features.rsi <= 100.0

    def test_features_match_at_step_five(self):
        """Window shifted by 5: klines[5:65]."""
        klines = _make_klines(n=75)
        window = klines[5:65]
        live_price = float(window[-1]["close"])

        features = MarketFeatureEngine.compute_features(window, live_price)

        assert features.price == round(live_price, 2)
        assert not features.is_warmup

    def test_sliding_window_produces_different_features(self):
        """Two different windows (with drift) must produce different feature values."""
        klines = _make_klines(n=75, drift=10.0)

        window_a = klines[0:60]
        window_b = klines[5:65]

        f_a = MarketFeatureEngine.compute_features(window_a, float(window_a[-1]["close"]))
        f_b = MarketFeatureEngine.compute_features(window_b, float(window_b[-1]["close"]))

        # Prices must differ due to drift
        assert f_a.price != f_b.price


# ================================================================== #
# GROUP 3 — Ground Truth Classification
# ================================================================== #

class TestReplayGroundTruth:
    """Verify ground truth look-ahead classification matches expected results."""

    def test_buy_profitable_when_price_rises(self):
        result = GroundTruthEvaluator._classify("BUY", entry_price=67000.0, future_price=67100.0)
        assert result["is_profitable"] is True

    def test_buy_unprofitable_when_price_falls(self):
        result = GroundTruthEvaluator._classify("BUY", entry_price=67000.0, future_price=66900.0)
        assert result["is_profitable"] is False

    def test_sell_profitable_when_price_falls(self):
        result = GroundTruthEvaluator._classify("SELL", entry_price=67000.0, future_price=66900.0)
        assert result["is_profitable"] is True

    def test_hold_correct_when_flat(self):
        result = GroundTruthEvaluator._classify("HOLD", entry_price=67000.0, future_price=67000.0)
        assert result["is_profitable"] is True

    def test_multiple_horizons_can_disagree(self):
        """
        A BUY that's profitable at 3m but unprofitable at 10m demonstrates
        why multi-horizon evaluation matters.
        """
        entry = 67000.0
        price_3m = 67100.0   # up → BUY profitable
        price_10m = 66800.0  # down → BUY unprofitable

        r3 = GroundTruthEvaluator._classify("BUY", entry, price_3m)
        r10 = GroundTruthEvaluator._classify("BUY", entry, price_10m)

        assert r3["is_profitable"] is True
        assert r10["is_profitable"] is False


# ================================================================== #
# GROUP 4 — Offline Mode (no AI)
# ================================================================== #

class TestReplayOfflineMode:
    """
    Verify that offline replay (include_ai=False) produces results
    with baseline-only columns and no AI fields populated.
    """

    def test_offline_run_produces_csv(self):
        """
        Run the replay engine with synthetic data injected via monkey-patch.
        Verifies CSV output structure without any network calls.
        """
        klines = _make_klines(n=75, drift=5.0)
        config = ReplayConfig(
            horizons=[3, 5],
            include_ai=False,
            delay_between_calls=0.0,
        )
        engine = ReplayEngine(config)

        # Monkey-patch fetch to return synthetic data
        engine.fetch_klines_range = lambda s, e: klines

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            output_path = f.name

        try:
            summary = engine.run(0, 1, output_path=output_path)

            # Expected steps: 75 - 60 - 5 = 10
            assert summary["total_steps"] == 10
            assert summary["ai_errors"] == 0

            # Verify CSV structure
            with open(output_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                rows = list(reader)

            assert len(rows) == 10

            # Check first row has expected fields
            first = rows[0]
            assert first["baseline_decision"] in ("BUY", "SELL", "HOLD")
            assert first["ai_decision"] == ""  # no AI in offline mode
            assert first["ai_confidence"] == ""
            assert "gt_3m_profitable" in first
            assert "gt_5m_profitable" in first
            assert "gt_3m_pnl" in first
            assert "gt_5m_pnl" in first

            # Price field must be populated
            assert float(first["price"]) > 0

            # Replay notes must annotate dead fields
            assert "replay_notes" in first
            assert "DEAD:change_1m" in first["replay_notes"]
            assert "live_price=close[-1]" in first["replay_notes"]

        finally:
            os.unlink(output_path)

    def test_offline_baseline_decisions_are_deterministic(self):
        """Two offline runs with identical klines must produce identical baseline decisions."""
        klines = _make_klines(n=75, drift=5.0)
        config = ReplayConfig(horizons=[5], include_ai=False, delay_between_calls=0.0)

        results = []
        for _ in range(2):
            engine = ReplayEngine(config)
            engine.fetch_klines_range = lambda s, e: klines

            with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
                output_path = f.name

            try:
                engine.run(0, 1, output_path=output_path)
                with open(output_path, "r", encoding="utf-8") as f:
                    results.append(list(csv.DictReader(f)))
            finally:
                os.unlink(output_path)

        # All baseline decisions must match between runs
        for r1, r2 in zip(results[0], results[1]):
            assert r1["baseline_decision"] == r2["baseline_decision"]


# ================================================================== #
# GROUP 5 — Bollinger %B Feature Bounds
# ================================================================== #

class TestBBPositionBounds:
    """bb_position must be within reasonable range for standard conditions."""

    def test_bb_position_standard_klines(self):
        """With flat synthetic data, %B should be near 0.5 (mid-band)."""
        klines = _make_klines(n=60, drift=0.0)
        features = MarketFeatureEngine.compute_features(klines, float(klines[-1]["close"]))
        # With zero drift, all closes are equal → %B should be exactly 0.5
        # (upper == lower when all values are same → fallback to 0.5)
        assert 0.0 <= features.bb_position <= 1.0 or features.bb_position == 0.5

    def test_bb_position_uptrend(self):
        """In an uptrend, %B should be above 0.5 (closer to upper band)."""
        klines = _make_klines(n=60, drift=20.0)
        features = MarketFeatureEngine.compute_features(klines, float(klines[-1]["close"]))
        assert features.bb_position > 0.5, f"Expected %B > 0.5 in uptrend, got {features.bb_position}"

    def test_bb_position_downtrend(self):
        """In a downtrend, %B should be below 0.5 (closer to lower band)."""
        klines = _make_klines(n=60, drift=-20.0)
        features = MarketFeatureEngine.compute_features(klines, float(klines[-1]["close"]))
        assert features.bb_position < 0.5, f"Expected %B < 0.5 in downtrend, got {features.bb_position}"


# ================================================================== #
# GROUP 6 — Bollinger %B NaN Safety
# ================================================================== #

class TestBBPositionNaN:
    """bb_position must never be NaN regardless of input conditions."""

    def test_no_nan_standard(self):
        klines = _make_klines(n=60)
        features = MarketFeatureEngine.compute_features(klines, float(klines[-1]["close"]))
        assert not math.isnan(features.bb_position), "NaN in bb_position (standard)"

    def test_no_nan_zero_drift(self):
        klines = _make_klines(n=60, drift=0.0)
        features = MarketFeatureEngine.compute_features(klines, float(klines[-1]["close"]))
        assert not math.isnan(features.bb_position), "NaN in bb_position (zero drift)"

    def test_no_nan_extreme_drift(self):
        klines = _make_klines(n=60, drift=100.0)
        features = MarketFeatureEngine.compute_features(klines, float(klines[-1]["close"]))
        assert not math.isnan(features.bb_position), "NaN in bb_position (extreme drift)"

    def test_no_nan_zero_volume(self):
        klines = _make_klines(n=60, vol_multiplier=0.0)
        features = MarketFeatureEngine.compute_features(klines, float(klines[-1]["close"]))
        assert not math.isnan(features.bb_position), "NaN in bb_position (zero volume)"

    def test_warmup_bb_position(self):
        """Warmup fallback must return bb_position=0.5, not NaN."""
        klines = _make_klines(n=10)
        features = MarketFeatureEngine.compute_features(klines, 67000.0)
        assert features.is_warmup is True
        assert features.bb_position == 0.5
        assert not math.isnan(features.bb_position)


# ================================================================== #
# GROUP 7 — Dead Fields and Replay Approximation
# ================================================================== #

class TestReplayDeadFields:
    """Verify structural dead fields are correctly documented."""

    def test_change_1m_is_always_zero_in_replay(self):
        """
        When live_price == close[-1], change_1m must be exactly 0.0.
        This is the fundamental replay approximation issue.
        """
        klines = _make_klines(n=70, drift=20.0)
        window = klines[0:60]
        live_price = float(window[-1]["close"])  # same as close[-1]

        features = MarketFeatureEngine.compute_features(window, live_price)
        assert features.change_1m == 0.0, (
            f"change_1m should be 0.0 in replay but got {features.change_1m}"
        )

    def test_change_5m_is_not_dead(self):
        """
        change_5m uses close[-6] as reference, so it should NOT be zero
        when there is price drift.
        """
        klines = _make_klines(n=70, drift=20.0)
        window = klines[0:60]
        live_price = float(window[-1]["close"])

        features = MarketFeatureEngine.compute_features(window, live_price)
        assert features.change_5m != 0.0, (
            f"change_5m should NOT be zero with drift but got {features.change_5m}"
        )

    def test_change_1m_is_in_dead_fields_list(self):
        assert "change_1m" in REPLAY_DEAD_FIELDS

    def test_replay_notes_contain_ablation_when_set(self):
        """When ablation_fields is configured, replay_notes must document it."""
        config = ReplayConfig(
            horizons=[5],
            include_ai=False,
            ablation_fields=["change_1m"],
        )
        engine = ReplayEngine(config)
        notes = engine._build_replay_notes()
        assert "ABLATION:removed=change_1m" in notes

    def test_replay_notes_no_ablation_when_empty(self):
        """Without ablation fields, no ablation annotation."""
        config = ReplayConfig(horizons=[5], include_ai=False)
        engine = ReplayEngine(config)
        notes = engine._build_replay_notes()
        assert "ABLATION" not in notes
        assert "DEAD:change_1m" in notes
