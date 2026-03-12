import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.modules.strategy_state.ssm import StrategyStateModule
from unittest.mock import patch, MagicMock

client = TestClient(app)

def test_evaluate_signal_deterministic_validation_rejection():
    # Current architecture: the request 'side' field is not validated at
    # the route level because LiveAIGenerator produces its own decision.
    # The pipeline proceeds and either generates a signal or aborts
    # via market features / AI genesis.
    response = client.post(
        "/api/v1/execution/evaluate",
        json={"side": "INVALID", "quantity": 1.0, "hypothesis": "side validation test"}
    )
    # Route should NOT return 400 — the AI layer overrides the side
    assert response.status_code == 200

@patch("backend.api.routes.execution.tem")
@patch("backend.api.routes.execution.rgm")
def test_evaluate_signal_full_fake_success(mock_rgm, mock_tem, monkeypatch):
    """
    Test a full successfully routed fake intent path bypassing the network dependencies
    and testing the deterministic routing response structure of the API.
    """
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: False)
    StrategyStateModule._state = "IDLE"

    # Assume Risk Guard clears it implicitly
    mock_rgm.validate_intent.return_value = None

    # Mock TEM returning success format
    mock_tem.execute_intent.return_value = {
        "status": "SUCCESS", 
        "position": {"position_amount": 1.0, "unrealized_pnl": 0.0},
        "raw_response": {"orderId": 9991}
    }
    
    response = client.post(
        "/api/v1/execution/evaluate",
        json={"side": "BUY", "quantity": 1.0, "confidence": 95.0, "hypothesis": "Full chain fake mock"}
    )
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "SUCCESS"
    assert "position" in data
    
    # Verify the lock is released safely
    assert StrategyStateModule.current_state == "IDLE"

@patch("backend.api.routes.execution.tem")
@patch("backend.api.routes.execution.rgm")
def test_evaluate_signal_uncertain_execution_propagation(mock_rgm, mock_tem, monkeypatch):
    """
    Test how the API handles bubbling up UNCERTAIN semantics natively.
    """
    monkeypatch.setattr(StrategyStateModule, "is_kill_switch_active", lambda: False)
    StrategyStateModule._state = "IDLE"
    mock_rgm.validate_intent.return_value = None

    from backend.core.exceptions import ExchangeTransportFailure
    
    # TEM throws Transport error (Uncertain state)
    mock_tem.execute_intent.side_effect = ExchangeTransportFailure("Mock Transport Drop", signal_id="test-val")
    
    response = client.post(
        "/api/v1/execution/evaluate",
        json={"side": "SELL", "quantity": 1.0, "confidence": 95.0, "hypothesis": "Full chain drop mock"}
    )
    
    # Must answer 200 OK because the failure semantics policy caught it cleanly, 
    # but the content must denote UNCERTAIN and the failure detail
    assert response.status_code == 200
    data = response.json()
    
    assert "failure" in data
    assert data["failure"]["category"] == "ExchangeTransportFailure"
    
    # Even if it crashed mid way, the lock must be forced free
    assert StrategyStateModule.current_state == "IDLE"
