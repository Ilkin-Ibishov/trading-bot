from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy import Column, String, Float, Integer, DateTime, JSON, Boolean
from datetime import datetime

Base = declarative_base()

class DecisionLog(Base):
    """Layer 1: AI Decision Log"""
    __tablename__ = "decision_logs"
    
    signal_id = Column(String, primary_key=True, index=True)
    symbol = Column(String, nullable=False)
    side = Column(String, nullable=False)
    quantity = Column(Float, nullable=False)
    
    confidence_score = Column(Float)
    confidence_bucket = Column(String)  # e.g., "70-80"
    model_version = Column(String)
    prompt_version = Column(String)
    strategy_version = Column(String)
    experiment_version = Column(String)
    hypothesis = Column(String)
    decision_reason = Column(String)
    market_regime = Column(String)
    is_warmup = Column(Boolean, default=False)
    
    signal_time = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)

class MarketSnapshotLog(Base):
    """Layer 2: Market Snapshot Log at decision time"""
    __tablename__ = "market_snapshots"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(String, index=True)
    price = Column(Float)
    timestamp = Column(DateTime)

class DelayAndAbortLog(Base):
    """Layer 3: Tracking precise delays and abort reasons"""
    __tablename__ = "delay_abort_logs"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(String, index=True, nullable=False)
    
    signal_time = Column(DateTime)
    decision_time = Column(DateTime)
    execution_time = Column(DateTime, nullable=True)
    verification_time = Column(DateTime, nullable=True)
    delay_ms = Column(Float, nullable=True)
    
    abort_reason = Column(String, nullable=True)  # e.g. kill_switch_active, exchange_rejected

class ExecutionPositionLog(Base):
    """Layer 4: Execution payload and resulting position"""
    __tablename__ = "execution_position_logs"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(String, index=True)
    request_payload = Column(JSON)
    target_size = Column(Float)
    actual_entry_price = Column(Float, nullable=True)
    fixed_leverage = Column(Integer, default=2)

class GroundTruthLog(Base):
    """Layer 5: Semantic Evaluation Outcomes"""
    __tablename__ = "ground_truth_logs"
    
    signal_id = Column(String, primary_key=True, index=True)
    realized_pnl = Column(Float, nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    
    # Semantic Labels
    is_profitable = Column(Boolean, nullable=True)
    timing_label = Column(String, nullable=True) # correct_timing, wrong_timing
    entry_label = Column(String, nullable=True)  # early_entry, late_entry
    
class BaselineReferenceLog(Base):
    """Layer 6: The deterministic mathematical reference"""
    __tablename__ = "baseline_reference_logs"
    
    signal_id = Column(String, primary_key=True, index=True)
    baseline_type = Column(String) # e.g. EMA_CROSS_MOCK_MVP
    decision = Column(String)
    price_context = Column(Float)

class ExplicitFailureLog(Base):
    """Failure Semantics Log"""
    __tablename__ = "explicit_failure_logs"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(String, index=True)
    module_name = Column(String)
    failure_category = Column(String) # e.g., EXCHANGE_TRANSPORT_FAILURE
    raw_reason = Column(String)
    timestamp = Column(DateTime, default=datetime.utcnow)

class PromptTraceabilityLog(Base):
    """Prompt Traceability Context Layer"""
    __tablename__ = "prompt_traceability_logs"
    
    signal_id = Column(String, primary_key=True, index=True)
    prompt_template_id = Column(String)
    prompt_version = Column(String)
    input_payload = Column(JSON)
    final_prompt_text = Column(String)
    raw_model_output = Column(String)
    timestamp = Column(DateTime, default=datetime.utcnow)
