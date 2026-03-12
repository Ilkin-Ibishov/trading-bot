import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock
from backend.modules.trade_execution.tem import TradeExecutionService
from backend.modules.strategy_state.ai_genesis import SignalIntent
from backend.core.exceptions import ExchangeTransportFailure, ExchangeBusinessFailure, VerificationFailure
from backend.modules.strategy_state.ssm import StrategyStateModule

@pytest.fixture
def tem():
    return TradeExecutionService()

@pytest.fixture
def test_intent():
    return SignalIntent(
        signal_id="tem-test-123",
        symbol="BTCUSDT",
        side="BUY",
        quantity=1.0,
        confidence_score=90.0,
        confidence_bucket="80-90",
        model_version="test_v1",
        prompt_version="v1",
        strategy_version="v1",
        experiment_version="exp_v1",
        hypothesis="test tem mock",
        decision_reason="test mock",
        market_regime="sideways",
        signal_time=datetime.utcnow()
    )

def test_shadow_mode_shortcircuit(tem, test_intent, monkeypatch):
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: True)
    
    result = tem.execute_intent(test_intent)
    
    assert result["status"] == "SCREENDOOR_SHADOW_MODE"

def test_successful_execution_path(tem, test_intent, monkeypatch):
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: False)
    
    # Mocking client adapters
    mock_signed_client = MagicMock()
    mock_signed_client.place_order.return_value = {"orderId": 1001, "status": "NEW"}
    
    # Mock position risk to show the fill succeeded globally
    tem.pmm.get_position_truth = MagicMock(return_value={"symbol": "BTCUSDT", "position_amount": 1.0, "entry_price": 50000.0, "leverage": 2})
    
    tem.signed_client = mock_signed_client
    
    result = tem.execute_intent(test_intent)
    
    assert result["status"] == "SUCCESS"
    assert "position" in result
    assert result["position"]["position_amount"] == 1.0

def test_verification_failure_uncertainty(tem, test_intent, monkeypatch):
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: False)
    monkeypatch.setattr("backend.modules.trade_execution.tem.time.sleep", lambda x: None) # Fast forward sleeps
    
    mock_signed_client = MagicMock()
    # Order placed successfully
    mock_signed_client.place_order.return_value = {"orderId": 1002, "status": "NEW"}
    
    # Polling fails to show the order filling (returns 0.0 across all 5 loops)
    tem.pmm.get_position_truth = MagicMock(return_value={"symbol": "BTCUSDT", "position_amount": 0.0, "entry_price": 0.0, "leverage": 2})
    
    tem.signed_client = mock_signed_client
    
    with pytest.raises(VerificationFailure) as exc:
         tem.execute_intent(test_intent)
         
    assert "Position Verification Timeout" in str(exc.value)
    
def test_exchange_transport_failure(tem, test_intent, monkeypatch):
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: False)
    
    mock_signed_client = MagicMock()
    mock_signed_client.place_order.side_effect = ExchangeTransportFailure("Network dropped")
    
    tem.signed_client = mock_signed_client
    
    with pytest.raises(ExchangeTransportFailure):
         tem.execute_intent(test_intent)
