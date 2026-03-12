from fastapi import APIRouter
from backend.modules.strategy_state.ssm import StrategyStateModule
from backend.modules.market_data.mdm import MarketDataModule
from backend.modules.position_management.pmm import PositionManagementModule

router = APIRouter()
mdm = MarketDataModule()
pmm = PositionManagementModule()

@router.get("/status")
def get_system_status():
    """
    Returns data needed for the MVP Operator Dashboard.
    """
    try:
        btc_price = mdm.get_current_price("BTCUSDT")
        position = pmm.get_position_truth("BTCUSDT")
        balance = pmm.get_account_balance()
        
        return {
            "kill_switch_active": StrategyStateModule.is_kill_switch_active(),
            "execution_state": StrategyStateModule.current_state,
            "btc_price": btc_price,
            "account_balance_usdt": balance,
            "position": position
        }
    except Exception as e:
        return {"error": str(e), "status": "FAILED_TO_FETCH_STATUS"}

@router.post("/kill-switch/toggle")
def toggle_kill_switch(enable: bool):
    StrategyStateModule.toggle_kill_switch(enable)
    return {"kill_switch_active": StrategyStateModule.is_kill_switch_active()}

from backend.db.session import SessionLocal
from backend.db.models import DecisionLog, DelayAndAbortLog, GroundTruthLog
from sqlalchemy import func

@router.get("/weekly-eval")
def get_weekly_evaluation():
    db = SessionLocal()
    try:
        # 1. AI Win Rate
        total_resolved = db.query(GroundTruthLog).count()
        profitable = db.query(GroundTruthLog).filter(GroundTruthLog.is_profitable == True).count()
        win_rate = (profitable / total_resolved * 100) if total_resolved > 0 else 0.0

        # 2. Abort Distribution
        aborts = db.query(DelayAndAbortLog.abort_reason, func.count(DelayAndAbortLog.id))\
                   .filter(DelayAndAbortLog.abort_reason != None)\
                   .group_by(DelayAndAbortLog.abort_reason).all()
        
        # 3. Confidence Distribution
        conf_dist = db.query(DecisionLog.confidence_bucket, func.count(DecisionLog.signal_id))\
                      .group_by(DecisionLog.confidence_bucket).all()

        return {
            "total_signals_tracked": total_resolved,
            "win_rate_percent": round(win_rate, 2),
            "aborts_distribution": {k: v for k, v in aborts},
            "confidence_distribution": {k: v for k, v in conf_dist}
        }
    except Exception as e:
        return {"error": str(e), "status": "FAILED_TO_FETCH_EVAL"}
    finally:
        db.close()
