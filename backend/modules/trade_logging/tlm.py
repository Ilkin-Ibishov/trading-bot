import logging
from datetime import datetime
from backend.db.session import SessionLocal
from backend.db.models import (
    DecisionLog, MarketSnapshotLog, DelayAndAbortLog, 
    ExecutionPositionLog, GroundTruthLog, ExplicitFailureLog, BaselineReferenceLog
)
from backend.modules.strategy_state.ai_genesis import SignalIntent

logger = logging.getLogger("TradeLoggingModule")

class TradeLoggingModule:
    """
    TLM - Orchestrates persistence across the 6 Semantic Layers.
    Ensures signal_id perfectly binds the narrative.
    """
    
    @classmethod
    def log_decision_and_market(cls, intent: SignalIntent, snapshot: dict):
        """Layers 1 & 2: Decison & Market Context"""
        db = SessionLocal()
        try:
            # Layer 1
            decision = DecisionLog(
                signal_id=intent.signal_id,
                symbol=intent.symbol,
                side=intent.side,
                quantity=intent.quantity,
                confidence_score=intent.confidence_score,
                confidence_bucket=intent.confidence_bucket,
                model_version=intent.model_version,
                prompt_version=intent.prompt_version,
                strategy_version=intent.strategy_version,
                experiment_version=intent.experiment_version,
                hypothesis=intent.hypothesis,
                decision_reason=intent.decision_reason,
                market_regime=intent.market_regime,
                is_warmup=intent.is_warmup,
                signal_time=intent.signal_time
            )
            
            # Layer 2
            market = MarketSnapshotLog(
                signal_id=intent.signal_id,
                price=snapshot.get("price", 0.0),
                timestamp=datetime.utcnow()
            )
            
            # Init Layer 3 (Timestamps)
            delay = DelayAndAbortLog(
                signal_id=intent.signal_id,
                signal_time=intent.signal_time,
                decision_time=datetime.utcnow()
            )
            
            db.add(decision)
            db.add(market)
            db.add(delay)
            db.commit()
        except Exception as e:
            logger.critical(f"LOGGING_FAILURE: Failed to log decision {intent.signal_id}: {str(e)}")
        finally:
            db.close()

    @classmethod
    def log_baseline_decision(cls, baseline_data: dict):
        """Layer 6: Baseline Reference Log"""
        db = SessionLocal()
        try:
            base_log = BaselineReferenceLog(
                signal_id=baseline_data["signal_id"],
                baseline_type=baseline_data["baseline_type"],
                decision=baseline_data["decision"],
                price_context=baseline_data["price_context"]
            )
            db.add(base_log)
            db.commit()
        except Exception as e:
             logger.critical(f"LOGGING_FAILURE: {str(e)}")
        finally:
             db.close()

    @classmethod
    def log_abort(cls, signal_id: str, reason: str):
        """Updates Layer 3 with explicit abort reasons."""
        db = SessionLocal()
        try:
            delay_log = db.query(DelayAndAbortLog).filter(DelayAndAbortLog.signal_id == signal_id).first()
            if delay_log:
                delay_log.abort_reason = reason
                db.commit()
        except Exception as e:
            logger.critical(f"LOGGING_FAILURE: Failed to log abort {signal_id}: {str(e)}")
        finally:
            db.close()

    @classmethod
    def log_execution_success(cls, signal_id: str, payload: dict, target_size: float, position: dict):
        """Layer 4: Execution payload & Position"""
        db = SessionLocal()
        try:
            # Update Layer 3 timings
            now = datetime.utcnow()
            delay_log = db.query(DelayAndAbortLog).filter(DelayAndAbortLog.signal_id == signal_id).first()
            if delay_log:
                delay_log.execution_time = now
                delay_log.verification_time = now
                # Naive delay calc for MVP
                if delay_log.signal_time:
                    diff = now - delay_log.signal_time
                    delay_log.delay_ms = diff.total_seconds() * 1000
                
            # Layer 4 Execution
            exec_log = ExecutionPositionLog(
                signal_id=signal_id,
                request_payload=payload,
                target_size=target_size,
                actual_entry_price=position.get("entry_price"),
                fixed_leverage=position.get("leverage", 2)
            )
            
            db.add(exec_log)
            db.commit()
        except Exception as e:
            logger.critical(f"LOGGING_FAILURE: Failed to log exec success {signal_id}: {str(e)}")
        finally:
            db.close()
            
    @classmethod
    def log_explicit_failure(cls, signal_id: str, module: str, category: str, reason: str):
        """Explicit Failure Semantics Logging"""
        db = SessionLocal()
        try:
            fail_log = ExplicitFailureLog(
                signal_id=signal_id,
                module_name=module,
                failure_category=category,
                raw_reason=reason
            )
            db.add(fail_log)
            db.commit()
        except Exception as e:
            logger.critical(f"LOGGING_FAILURE: {str(e)}")
        finally:
            db.close()

    @classmethod
    def log_outcome(cls, signal_id: str, realized_pnl: float, duration_sec: int):
        """Layer 5: Semantic Ground Truth Outcome"""
        db = SessionLocal()
        try:
            is_prof = realized_pnl > 0
            
            outcome = GroundTruthLog(
                signal_id=signal_id,
                realized_pnl=realized_pnl,
                duration_seconds=duration_sec,
                is_profitable=is_prof,
                # Simple semantic derivation for Phase 1
                timing_label="correct_timing" if is_prof else "wrong_timing"
            )
            db.add(outcome)
            db.commit()
        except Exception as e:
            logger.critical(f"LOGGING_FAILURE: {str(e)}")
        finally:
            db.close()

    @classmethod
    def log_prompt_traceability(cls, signal_id: str, template_id: str, version: str, 
                                input_payload: dict, final_prompt: str, raw_output: str):
        from backend.db.models import PromptTraceabilityLog
        db = SessionLocal()
        try:
            prompt_log = PromptTraceabilityLog(
                signal_id=signal_id,
                prompt_template_id=template_id,
                prompt_version=version,
                input_payload=input_payload,
                final_prompt_text=final_prompt,
                raw_model_output=raw_output
            )
            db.add(prompt_log)
            db.commit()
        except Exception as e:
            logger.critical(f"LOGGING_FAILURE: Failed to log prompt traceability {signal_id}: {str(e)}")
        finally:
            db.close()
