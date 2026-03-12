"""
Tests for GroundTruthEvaluator._classify()
==========================================
All tests exercise the pure static method in isolation — no DB, no threads,
no network. The method is deterministic and has no side effects.
"""
import pytest
from backend.modules.ground_truth.gte import GroundTruthEvaluator, HOLD_THRESHOLD


classify = GroundTruthEvaluator._classify


# ------------------------------------------------------------------ #
# BUY classification
# ------------------------------------------------------------------ #

def test_buy_profitable():
    result = classify("BUY", entry_price=100.0, future_price=101.0)
    assert result["is_profitable"] is True
    assert result["timing_label"] == "correct_timing"
    assert abs(result["realized_pnl"] - 1.0) < 0.001


def test_buy_unprofitable():
    result = classify("BUY", entry_price=100.0, future_price=99.0)
    assert result["is_profitable"] is False
    assert result["timing_label"] == "wrong_timing"
    assert abs(result["realized_pnl"] - (-1.0)) < 0.001


def test_buy_exact_flat():
    """Price unchanged — BUY is not profitable (no gain)."""
    result = classify("BUY", entry_price=100.0, future_price=100.0)
    assert result["is_profitable"] is False
    assert result["realized_pnl"] == 0.0


# ------------------------------------------------------------------ #
# SELL classification
# ------------------------------------------------------------------ #

def test_sell_profitable():
    result = classify("SELL", entry_price=100.0, future_price=99.0)
    assert result["is_profitable"] is True
    assert result["timing_label"] == "correct_timing"
    assert abs(result["realized_pnl"] - (-1.0)) < 0.001


def test_sell_unprofitable():
    result = classify("SELL", entry_price=100.0, future_price=101.0)
    assert result["is_profitable"] is False
    assert result["timing_label"] == "wrong_timing"
    assert abs(result["realized_pnl"] - 1.0) < 0.001


# ------------------------------------------------------------------ #
# HOLD classification
# ------------------------------------------------------------------ #

def test_hold_neutral_inside_threshold():
    """Movement of 0.05% is inside ±0.1% — HOLD was correct."""
    future = 100.0 * (1 + HOLD_THRESHOLD / 2)   # 0.05% up
    result = classify("HOLD", entry_price=100.0, future_price=future)
    assert result["is_profitable"] is True
    assert result["timing_label"] == "correct_timing"


def test_hold_missed_outside_threshold():
    """Movement of 0.5% exceeds ±0.1% — HOLD was a missed opportunity."""
    future = 100.0 * (1 + 0.005)   # 0.5% up
    result = classify("HOLD", entry_price=100.0, future_price=future)
    assert result["is_profitable"] is False
    assert result["timing_label"] == "wrong_timing"


def test_hold_at_exact_threshold():
    """Movement exactly at the threshold boundary — treated as correct (<=)."""
    future = 100.0 * (1 + HOLD_THRESHOLD)        # exactly 0.1% up
    result = classify("HOLD", entry_price=100.0, future_price=future)
    assert result["is_profitable"] is True


def test_hold_negative_inside_threshold():
    """Downward movement of 0.05% — HOLD still correct."""
    future = 100.0 * (1 - HOLD_THRESHOLD / 2)
    result = classify("HOLD", entry_price=100.0, future_price=future)
    assert result["is_profitable"] is True


# ------------------------------------------------------------------ #
# Realized PnL accuracy
# ------------------------------------------------------------------ #

def test_realized_pnl_precision():
    """Verify pnl is rounded to 4 decimal places."""
    result = classify("BUY", entry_price=83521.47, future_price=83604.92)
    # pct = (83604.92 - 83521.47) / 83521.47 * 100 ≈ 0.0999...%
    assert isinstance(result["realized_pnl"], float)
    # Ensure 4 decimal place rounding applied
    assert result["realized_pnl"] == round(result["realized_pnl"], 4)
