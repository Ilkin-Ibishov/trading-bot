from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel
import logging

from backend.modules.strategy_state.ai_genesis import DummyAIGenerator
from backend.modules.strategy_state.baseline_engine import BaselineEngine
from backend.modules.strategy_state.ssm import StrategyStateModule
from backend.modules.risk_guard.rgm import RiskGuardModule
from backend.modules.trade_execution.tem import TradeExecutionService
from backend.modules.market_data.mdm import MarketDataModule
from backend.modules.trade_logging.tlm import TradeLoggingModule
from backend.core.failure_policy import FailurePolicyManager
from backend.core.exceptions import TradingLaboratoryException, RiskGuardFailure

logger = logging.getLogger("ExecutionController")
router = APIRouter()

# Instantiate singletons/services
mdm = MarketDataModule()
baseline_engine = BaselineEngine()
rgm = RiskGuardModule()
tem = TradeExecutionService()

class SimulateSignalRequest(BaseModel):
    side: str
    quantity: float
    hypothesis: str = "Live Phase 15 evaluation"
    
from backend.modules.strategy_state.ai_genesis import LiveAIGenerator

# ...

@router.post("/evaluate")
def evaluate_signal(req: SimulateSignalRequest, background_tasks: BackgroundTasks):
    """
    The Core Pipeline: Features -> Baseline -> AI Intent -> Guard -> Execute -> Verify -> Log
    """
    import uuid
    signal_id = str(uuid.uuid4())
    
    # 1. Generate Canonical Market Features (Layer 2)
    try:
        features = mdm.get_features()
        current_price = features.price
        
        # Legacy snapshot wrapper for logging backwards compatibility
        snapshot = {
            "symbol": "BTCUSDT",
            "price": current_price
        }
    except Exception as e:
        return {"status": "ABORTED", "reason": "Failed to derive market features", "error": str(e)}

    # 2. Baseline Engine evaluates the identically derived features FIRST
    baseline_decision = baseline_engine.generate_reference_decision(signal_id, features)
    background_tasks.add_task(TradeLoggingModule.log_baseline_decision, baseline_decision)
    
    # 3. AI Genesis generates the fully tagged intent + explicit Prompt tracing
    try:
        intent, prompt_context = LiveAIGenerator.generate_signal(
            quantity=req.quantity,
            current_price=current_price,
            regime=features.regime,
            baseline_decision=baseline_decision.get("decision", "HOLD"),
            change_1m=features.change_1m,
            change_5m=features.change_5m,
            rsi=features.rsi,
            ema_relation=features.ema_relation,
            volume_state=features.volume_state,
            atr_pct=features.atr_pct,
            rsi_slope=features.rsi_slope,
            ema_distance_pct=features.ema_distance_pct,
            volume_ratio=features.volume_ratio,
            hypothesis=req.hypothesis
        )
        
        intent.signal_id = signal_id
        intent.is_warmup = features.is_warmup
        
    except Exception as e:
        from backend.core.exceptions import PromptParserFailure
        if isinstance(e, PromptParserFailure):
             if hasattr(e, 'prompt_context'):
                 background_tasks.add_task(
                     TradeLoggingModule.log_prompt_traceability,
                     signal_id=signal_id,
                     **e.prompt_context
                 )
             TradeLoggingModule.log_explicit_failure(signal_id, "AI_GENESIS", "PROMPT_PARSER_FAILURE", str(e))
             return {"status": "ABORTED", "reason": "Prompt parsing mismatch", "error": str(e)}
        return {"status": "ABORTED", "reason": "AI Genesis Failed", "error": str(e)}

    # Log Prompt Traceability safely in background
    background_tasks.add_task(
        TradeLoggingModule.log_prompt_traceability,
        signal_id=signal_id,
        template_id=prompt_context["template_id"],
        version=prompt_context["version"],
        input_payload=prompt_context["input_payload"],
        final_prompt=prompt_context["final_prompt_text"],
        raw_output=prompt_context["raw_model_output"]
    )
    
    # Commit decision layers to DB asynchronously
    background_tasks.add_task(TradeLoggingModule.log_decision_and_market, intent, snapshot)

    
    # 3. Strategy State Lock
    try:
        StrategyStateModule.acquire_lock(signal_id)
    except RiskGuardFailure as rgf:
        TradeLoggingModule.log_abort(signal_id, "system_lock_active")
        TradeLoggingModule.log_explicit_failure(signal_id, "SSM", rgf.category, rgf.raw_reason)
        return {"signal_id": signal_id, "status": "REJECTED_LOCK", "reason": rgf.raw_reason}

    try:
        # 4. Risk Guard Evaluation
        try:
            rgm.validate_intent(intent)
        except RiskGuardFailure as rgf:
            TradeLoggingModule.log_abort(signal_id, "rejected_by_risk_guard")
            TradeLoggingModule.log_explicit_failure(signal_id, "RGM", rgf.category, rgf.raw_reason)
            return {"signal_id": signal_id, "status": "REJECTED_RISK", "reason": rgf.raw_reason}
        except Exception as e:
            return {"signal_id": signal_id, "status": "ERROR", "reason": str(e)}

        # 5. Execution Service via Kill Switch
        try:
            exec_result = tem.execute_intent(intent)
            
            if exec_result.get("status") == "SCREENDOOR_SHADOW_MODE":
                 TradeLoggingModule.log_abort(signal_id, "kill_switch_active")
                 return exec_result
                 
            # Log successful execution payload and position reality (Layer 4)
            background_tasks.add_task(
                TradeLoggingModule.log_execution_success, 
                signal_id, 
                exec_result.get("raw_response", {}), 
                intent.quantity, 
                exec_result.get("position", {})
            )
            
            return exec_result

        except Exception as e:
            # 6. Explicit Failure Semantics Policy execution
            parsed_failure = FailurePolicyManager.handle_failure(e, signal_id)
            
            TradeLoggingModule.log_abort(signal_id, f"execution_failed: {parsed_failure['category']}")
            TradeLoggingModule.log_explicit_failure(signal_id, "TEM", parsed_failure['category'], parsed_failure['reason'])
            
            return {"signal_id": signal_id, "failure": parsed_failure}

    finally:
        # Guarantee lock release no matter what exceptions occur within the execution/guard phase
        StrategyStateModule.release_lock(signal_id)
