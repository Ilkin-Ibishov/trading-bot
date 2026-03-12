"""
GroundTruthEvaluator (GTE)
==========================
Fully decoupled correctness evaluator for signal quality measurement.

Design constraints:
  - Zero coupling to execution path: no signal_id is ever explicitly
    passed here by execution.py. GTE derives pending signals from SQLite.
  - Only evaluates live, non-warmup signals (is_warmup = 0).
  - Uses NOT EXISTS subquery to find unevaluated mature signals.
  - Price fetch failures are routed to ExplicitFailureLog; thread never crashes.
  - Singleton; one background daemon thread; poll interval = 15s.

State ownership:
  - Owner: this module (gte.py)
  - Lock: threading.Lock on singleton construction only
  - Mutation authority: only this module writes to ground_truth_logs
  - Failure mode: price fetch failure → ExplicitFailureLog, skip signal
"""
import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from backend.db.session import SessionLocal
from backend.db.models import GroundTruthLog
from backend.adapters.public_client import PublicExchangeClient
from backend.core.config import settings

logger = logging.getLogger("GroundTruthEvaluator")

# --- Constants ---
EVAL_HORIZON_S: int = 300       # 5-minute fixed evaluation window
HOLD_THRESHOLD: float = 0.001   # ±0.1% price movement = HOLD was correct
POLL_INTERVAL_S: int = 15       # DB poll cadence (seconds)
CANDIDATE_LIMIT: int = 20       # max signals evaluated per poll cycle


@dataclass
class _EvalCandidate:
    signal_id: str
    side: str
    entry_price: float


class GroundTruthEvaluator:
    """
    Singleton background evaluator.
    Polls SQLite every 15s for non-warmup signals whose evaluation
    window has expired and writes correctness outcomes to GroundTruthLog.
    """
    _instance = None
    _init_lock = threading.Lock()

    def __new__(cls):
        with cls._init_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
        return cls._instance

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def start_background_thread(self) -> None:
        t = threading.Thread(
            target=self._evaluate_loop,
            name="GroundTruthEvaluator",
            daemon=True,   # dies with the main process
        )
        t.start()
        logger.info("[GTE] Background evaluation thread started (horizon=%ds, poll=%ds).",
                    EVAL_HORIZON_S, POLL_INTERVAL_S)

    # ------------------------------------------------------------------ #
    # Internal loop
    # ------------------------------------------------------------------ #

    def _evaluate_loop(self) -> None:
        while True:
            try:
                candidates = self._fetch_due_candidates()
                if candidates:
                    logger.info("[GTE] %d signal(s) due for evaluation.", len(candidates))
                for candidate in candidates:
                    self._evaluate_candidate(candidate)
            except Exception as e:
                # Log but never crash — lose one poll window, not the thread
                logger.critical("[GTE] Unexpected loop error: %s", e)
            time.sleep(POLL_INTERVAL_S)

    # ------------------------------------------------------------------ #
    # DB query — fully decoupled from execution path
    # ------------------------------------------------------------------ #

    def _fetch_due_candidates(self) -> list[_EvalCandidate]:
        """
        Returns live, non-warmup signals whose evaluation window has elapsed
        and that have no existing GroundTruthLog row.

        Uses NOT EXISTS (preferred over NOT IN for NULL-safety and query plan).
        Entry price is read from market_snapshots (written at signal genesis).
        """
        db = SessionLocal()
        try:
            rows = db.execute(text("""
                SELECT
                    d.signal_id,
                    d.side,
                    m.price AS entry_price
                FROM decision_logs d
                JOIN market_snapshots m ON m.signal_id = d.signal_id
                WHERE d.is_warmup = 0
                  AND d.signal_time <= DATETIME('now', :horizon)
                  AND NOT EXISTS (
                      SELECT 1
                      FROM ground_truth_logs g
                      WHERE g.signal_id = d.signal_id
                  )
                LIMIT :limit
            """), {"horizon": f"-{EVAL_HORIZON_S} seconds", "limit": CANDIDATE_LIMIT}).fetchall()

            return [
                _EvalCandidate(
                    signal_id=row.signal_id,
                    side=row.side,
                    entry_price=float(row.entry_price),
                )
                for row in rows
            ]
        except Exception as e:
            logger.critical("[GTE] Failed to fetch due candidates: %s", e)
            return []
        finally:
            db.close()

    # ------------------------------------------------------------------ #
    # Evaluation: fetch price, classify, persist
    # ------------------------------------------------------------------ #

    def _evaluate_candidate(self, candidate: _EvalCandidate) -> None:
        """Fetch live price, classify direction correctness, write GroundTruthLog."""
        try:
            client = PublicExchangeClient()
            future_price = client.get_price(settings.TRADE_SYMBOL)
        except Exception as e:
            logger.error("[GTE] Price fetch failed for %s: %s", candidate.signal_id, e)
            self._log_fetch_failure(candidate.signal_id, str(e))
            return

        result = self._classify(candidate.side, candidate.entry_price, future_price)
        self._write_ground_truth(candidate.signal_id, result)

        logger.info(
            "[GTE] %s | side=%s | entry=%.2f | future=%.2f | pnl=%.3f%% | correct=%s",
            candidate.signal_id, candidate.side,
            candidate.entry_price, future_price,
            result["realized_pnl"], result["is_profitable"],
        )

    @staticmethod
    def _classify(side: str, entry_price: float, future_price: float) -> dict:
        """
        Pure classification function — stateless, no I/O.
        Extracted for direct unit-testability.

        Returns:
            is_profitable (bool)
            realized_pnl  (float, percentage, not dollar)
            timing_label  (str)
        """
        pct_change = (future_price - entry_price) / entry_price

        if side == "BUY":
            is_profitable = future_price > entry_price
        elif side == "SELL":
            is_profitable = future_price < entry_price
        else:  # HOLD
            is_profitable = abs(pct_change) <= HOLD_THRESHOLD

        return {
            "is_profitable": is_profitable,
            "realized_pnl": round(pct_change * 100, 4),
            "timing_label": "correct_timing" if is_profitable else "wrong_timing",
        }

    def _write_ground_truth(self, signal_id: str, result: dict) -> None:
        db = SessionLocal()
        try:
            log = GroundTruthLog(
                signal_id=signal_id,
                realized_pnl=result["realized_pnl"],
                duration_seconds=EVAL_HORIZON_S,
                is_profitable=result["is_profitable"],
                timing_label=result["timing_label"],
            )
            db.add(log)
            db.commit()
        except Exception as e:
            logger.critical("[GTE] DB write failed for %s: %s", signal_id, e)
        finally:
            db.close()

    def _log_fetch_failure(self, signal_id: str, reason: str) -> None:
        """Route price-fetch failures to ExplicitFailureLog — do not re-evaluate."""
        from backend.modules.trade_logging.tlm import TradeLoggingModule
        TradeLoggingModule.log_explicit_failure(
            signal_id=signal_id,
            module="GTE",
            category="GROUND_TRUTH_FETCH_FAILURE",
            reason=reason,
        )


# Module-level singleton — importable directly
gte = GroundTruthEvaluator()
