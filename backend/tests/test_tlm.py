import pytest
from datetime import datetime
from backend.modules.trade_logging.tlm import TradeLoggingModule
from backend.modules.strategy_state.ai_genesis import SignalIntent
from backend.db.session import SessionLocal
from sqlalchemy import text
import uuid

@pytest.fixture
def intent():
    signal_id = str(uuid.uuid4())
    return SignalIntent(
        signal_id=signal_id,
        symbol="BTCUSDT",
        side="BUY",
        quantity=1.2,
        confidence_score=85.5,
        confidence_bucket="80-90",
        model_version="test_model_1",
        prompt_version="v1",
        strategy_version="v1",
        experiment_version="exp_v1",
        hypothesis="test TLM writes",
        decision_reason="testing",
        market_regime="sideways",
        is_warmup=False,
        signal_time=datetime.utcnow()
    )

def test_tlm_decision_and_market_log(intent):
    snapshot = {"price": 50000.0, "volume": 100.5}
    TradeLoggingModule.log_decision_and_market(intent, snapshot)
    
    with SessionLocal() as db:
        dec_log = db.execute(text(f"SELECT * FROM decision_logs WHERE signal_id='{intent.signal_id}'")).fetchone()
        assert dec_log is not None
        assert dec_log.confidence_bucket == "80-90"
        assert dec_log.is_warmup == False
        
        mkt_log = db.execute(text(f"SELECT * FROM market_snapshots WHERE signal_id='{intent.signal_id}'")).fetchone()
        assert mkt_log is not None
        assert mkt_log.price == 50000.0
        
def test_tlm_warmup_label_persisted_to_decision_log():
    """Warmup flag originating from MarketFeatures must survive into DecisionLog."""
    signal_id = str(uuid.uuid4())
    warmup_intent = SignalIntent(
        signal_id=signal_id,
        symbol="BTCUSDT",
        side="HOLD",
        quantity=0.001,
        confidence_score=50.0,
        confidence_bucket="50-60",
        model_version="test_model_1",
        prompt_version="v1",
        strategy_version="v1",
        experiment_version="exp_v1",
        hypothesis="warmup phase test",
        decision_reason="deque not yet full",
        market_regime="sideways",
        is_warmup=True,
        signal_time=datetime.utcnow()
    )
    snapshot = {"price": 90000.0}
    TradeLoggingModule.log_decision_and_market(warmup_intent, snapshot)

    with SessionLocal() as db:
        row = db.execute(text(f"SELECT is_warmup FROM decision_logs WHERE signal_id='{signal_id}'")).fetchone()
        assert row is not None
        assert row.is_warmup == True

def test_tlm_prompt_traceability_log():
    sig = str(uuid.uuid4())
    TradeLoggingModule.log_prompt_traceability(
        signal_id=sig,
        template_id="template_1",
        version="v1",
        input_payload={"test": "ok"},
        final_prompt="final test prompt",
        raw_output="raw test output"
    )
    
    with SessionLocal() as db:
        prompt_log = db.execute(text(f"SELECT * FROM prompt_traceability_logs WHERE signal_id='{sig}'")).fetchone()
        assert prompt_log is not None
        assert prompt_log.prompt_template_id == "template_1"
        assert prompt_log.raw_model_output == "raw test output"

def test_tlm_abort_log():
    sig = str(uuid.uuid4())
    TradeLoggingModule.log_abort(sig, "kill_switch_active")
    
    with SessionLocal() as db:
        abort_log = db.execute(text(f"SELECT * FROM delay_abort_logs WHERE signal_id='{sig}'")).fetchone()
        # Note: delay_abort_logs are created in log_decision_and_market, so directly updating abort reason with logic might fail if the row isn't there, 
        # but right now log_abort updates existing. So let's mock the layer 1 injection first.
        # However, for pure test completion if the row doesn't exist it fails. Let's create it first.
        db.execute(text(f"INSERT INTO delay_abort_logs (signal_id) VALUES ('{sig}')"))
        db.commit()
    
    TradeLoggingModule.log_abort(sig, "kill_switch_active")
    
    with SessionLocal() as db:
        abort_log = db.execute(text(f"SELECT * FROM delay_abort_logs WHERE signal_id='{sig}'")).fetchone()
        assert abort_log is not None
        assert abort_log.abort_reason == "kill_switch_active"

def test_tlm_explicit_failure_log():
    sig = str(uuid.uuid4())
    TradeLoggingModule.log_explicit_failure(sig, "TEM", "ExchangeTransportFailure", "Timeout simulated")
    
    with SessionLocal() as db:
        failure_log = db.execute(text(f"SELECT * FROM explicit_failure_logs WHERE signal_id='{sig}'")).fetchone()
        assert failure_log is not None
        assert failure_log.failure_category == "ExchangeTransportFailure"
        assert failure_log.module_name == "TEM"
