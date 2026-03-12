import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock
from backend.modules.risk_guard.rgm import RiskGuardModule
from backend.core.exceptions import RiskGuardFailure
from backend.modules.strategy_state.ai_genesis import SignalIntent
from backend.modules.strategy_state.ssm import StrategyStateModule
from backend.modules.market_data.mdm import MarketDataModule
from backend.modules.position_management.pmm import PositionManagementModule

@pytest.fixture
def rgm():
    return RiskGuardModule()

@pytest.fixture
def valid_intent():
    return SignalIntent(
        signal_id="test-val-signal",
        symbol="BTCUSDT",
        side="BUY",
        quantity=1.0,
        confidence_score=80.0,
        confidence_bucket="80-90",
        model_version="test_v1",
        prompt_version="v1",
        strategy_version="v1",
        experiment_version="exp_test",
        hypothesis="test hyp",
        decision_reason="test",
        market_regime="bullish",
        signal_time=datetime.utcnow()
    )

def test_clean_intent_passes(rgm, valid_intent, monkeypatch):
    # Mock PMM to show flat position
    monkeypatch.setattr(PositionManagementModule, "get_position_truth", lambda *args, **kwargs: {"position_amount": 0.0, "unrealized_pnl": 0.0})
    
    # Mock SSM to show IDLE (no active signal lock)
    # The lock was already acquired by the route before calling RGM, so SSM is in SUBMITTING or OPEN for THIS signal.
    # Actually RGM doesn't check SSM lock ownership currently, it just evaluates risk logic.
    
    # ensure kill switch is OFF for this specific test so it passes cleanly
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: False)
    
    # Should not raise any exception
    rgm.validate_intent(valid_intent)

def test_duplicate_position_blocked(rgm, valid_intent, monkeypatch):
    # Mock PMM to show already LONG
    monkeypatch.setattr(PositionManagementModule, "get_position_truth", lambda *args, **kwargs: {"position_amount": 1.0, "unrealized_pnl": 0.0})
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: False)

    valid_intent.side = "BUY" # Trying to buy while already long

    with pytest.raises(RiskGuardFailure) as exc:
        rgm.validate_intent(valid_intent)
        
    assert "Position already net LONG" in str(exc.value)

def test_quantity_rejection(rgm, valid_intent, monkeypatch):
    monkeypatch.setattr(PositionManagementModule, "get_position_truth", lambda *args, **kwargs: {"position_amount": 0.0, "unrealized_pnl": 0.0})
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: False)
    
    valid_intent.quantity = -1.0
    
    with pytest.raises(RiskGuardFailure) as exc:
        rgm.validate_intent(valid_intent)
        
    assert "Quantity must be greater than 0" in str(exc.value)

def test_kill_switch_bypass_validation(rgm, valid_intent, monkeypatch):
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: True)
    
    # Even if quantity is technically invalid or we are already long, Kill Switch might abort it eventually,
    # but the RGM validation currently enforces:
    # 1. Quantity Check
    # 2. Duplicate Direction Check
    # Let's check that if kill switch is active, validate_intent STILL checks rules (because kill switch logic is actually in TEM/execution flow, not RGM)
    
    # If the Kill switch logic is evaluated in TEM, RGM should just pass or fail normally depending on position
    # But wait, looking at RGM logic: does it short-circuit if kill switch is active?
    # RGM validates intent independently. 
    monkeypatch.setattr(PositionManagementModule, "get_position_truth", lambda *args, **kwargs: {"position_amount": 0.0, "unrealized_pnl": 0.0})
    
    # The intent is clean, so it passes.
    rgm.validate_intent(valid_intent)
