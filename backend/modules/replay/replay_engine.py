"""
ReplayEngine
============
Historical replay module that feeds Binance candles through the exact
production pipeline: MarketFeatureEngine → BaselineEngine → LiveAIGenerator.

Design constraints:
  - Zero coupling to production singletons (MarketDataState, GTE).
  - Uses its own local sliding window (list[dict]), never the deque.
  - Ground truth is computed by looking ahead in the historical array.
  - Rate limiting protects against Gemini 429 errors.

State ownership:
  - Owner: this module only
  - Lock ownership: none (single-threaded batch process)
  - Mutation authority: writes only to the output CSV file
  - Failure mode: Gemini API error → log, skip step, continue

WARNING — Replay Ticker Simplification:
  Using close[-1] as live_price suppresses intraminute drift and may
  understate short-horizon momentum compared to live execution.
  Replay results must be interpreted as:
  feature-consistent but ticker-simplified simulations.

KNOWN STRUCTURAL DEAD FIELD:
  change_1m is ALWAYS 0.0 in replay because live_price == close[-1].
  This field is functionally dead and must not be used for replay analysis.
  See replay_notes column in CSV output.
"""
import csv
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from backend.adapters.public_client import PublicExchangeClient
from backend.modules.market_data.feature_engine import MarketFeatureEngine
from backend.modules.strategy_state.baseline_engine import BaselineEngine
from backend.modules.ground_truth.gte import GroundTruthEvaluator

logger = logging.getLogger("ReplayEngine")

# Binance klines endpoint caps at 1500 per request
_BINANCE_KLINE_LIMIT = 1500

# Structural dead fields in replay mode (always have trivial values)
REPLAY_DEAD_FIELDS = ["change_1m"]


@dataclass
class ReplayConfig:
    """Immutable configuration for a replay run."""
    symbol: str = "BTCUSDT"
    horizons: list[int] = field(default_factory=lambda: [5])   # minutes
    include_ai: bool = True
    delay_between_calls: float = 1.0   # seconds between Gemini requests
    ablation_fields: list[str] = field(default_factory=list)
    """
    Fields to strip from the AI prompt during ablation experiments.
    Example: ["change_1m"] removes the '1m Change: ...' line from the prompt.
    Only affects AI path; features are still computed and logged in CSV.
    This is a TEMPORARY experiment mechanism — not a production feature.
    It will be removed once ablation results are collected and analyzed.
    """


class ReplayEngine:
    """
    Batch historical replay engine.
    Slides a 60-candle window across fetched klines and evaluates each step
    through the canonical feature → baseline → (optional) AI pipeline.
    """

    WINDOW_SIZE = 60  # Must match MarketDataState deque maxlen

    def __init__(self, config: ReplayConfig | None = None):
        self.config = config or ReplayConfig()
        self._client = PublicExchangeClient()
        self._baseline = BaselineEngine()

    # ------------------------------------------------------------------ #
    # Historical data fetching (paginated)
    # ------------------------------------------------------------------ #

    def fetch_klines_range(self, start_ms: int, end_ms: int) -> list[dict]:
        """
        Fetch all 1m klines between start_ms and end_ms (inclusive).
        Paginates in chunks of 1500, deduplicates by open_time.
        """
        all_klines: list[dict] = []
        seen_open_times: set[int] = set()
        cursor = start_ms

        while cursor < end_ms:
            batch = self._client.get_klines(
                symbol=self.config.symbol,
                interval="1m",
                limit=_BINANCE_KLINE_LIMIT,
                start_time=cursor,
                end_time=end_ms,
            )

            if not batch:
                break

            new_count = 0
            for candle in batch:
                ot = candle["open_time"]
                if ot not in seen_open_times:
                    seen_open_times.add(ot)
                    all_klines.append(candle)
                    new_count += 1

            if new_count == 0:
                break  # no progress — avoid infinite loop

            # Advance cursor past the last candle's close_time
            cursor = batch[-1]["close_time"] + 1

        # Sort by open_time for deterministic ordering
        all_klines.sort(key=lambda k: k["open_time"])
        logger.info("[REPLAY] Fetched %d candles (%s → %s)",
                     len(all_klines),
                     _ms_to_iso(start_ms),
                     _ms_to_iso(end_ms))
        return all_klines

    # ------------------------------------------------------------------ #
    # Main replay loop
    # ------------------------------------------------------------------ #

    def run(self, start_ms: int, end_ms: int, output_path: str = "replay_results.csv") -> dict:
        """
        Execute historical replay and write results to CSV.

        Returns a summary dict: {total_steps, ai_errors, skipped, output_path}
        """
        klines = self.fetch_klines_range(start_ms, end_ms)
        max_horizon = max(self.config.horizons)
        min_required = self.WINDOW_SIZE + max_horizon

        if len(klines) < min_required:
            logger.warning(
                "[REPLAY] Insufficient candles: got %d, need at least %d (window=%d + horizon=%d)",
                len(klines), min_required, self.WINDOW_SIZE, max_horizon,
            )
            return {"total_steps": 0, "ai_errors": 0, "skipped": 0, "output_path": output_path}

        # Build CSV header
        header = self._build_header()

        # Build replay notes string
        replay_notes = self._build_replay_notes()

        total_steps = 0
        ai_errors = 0
        skipped = 0

        with open(output_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=header)
            writer.writeheader()

            last_index = len(klines) - max_horizon
            for i in range(self.WINDOW_SIZE, last_index):
                window = klines[i - self.WINDOW_SIZE : i]
                live_price = float(window[-1]["close"])  # ticker-simplified
                timestamp_ms = window[-1]["open_time"]

                # 1. Canonical feature computation
                features = MarketFeatureEngine.compute_features(window, live_price)

                if features.is_warmup:
                    skipped += 1
                    continue

                signal_id = f"replay-{uuid.uuid4().hex[:12]}"

                # 2. Baseline decision
                baseline = self._baseline.generate_reference_decision(signal_id, features)

                # 3. AI decision (optional)
                ai_decision = None
                ai_confidence = None
                ai_reason = None
                ai_model = None

                if self.config.include_ai:
                    try:
                        if self.config.ablation_fields:
                            # Ablation path: strip fields from prompt
                            ai_result = self._call_ai_ablation(
                                signal_id, features, baseline["decision"], live_price
                            )
                        else:
                            # Standard path: exact production prompt
                            ai_result = self._call_ai(
                                signal_id, features, baseline["decision"], live_price
                            )

                        ai_decision = ai_result["decision"]
                        ai_confidence = ai_result["confidence"]
                        ai_reason = ai_result["reason"]
                        ai_model = ai_result["model"]
                    except Exception as e:
                        logger.warning("[REPLAY] AI error at step %d: %s", i, e)
                        ai_errors += 1

                    # Rate limiting
                    time.sleep(self.config.delay_between_calls)

                # 4. Ground truth at each horizon
                gt_data = {}
                for h in self.config.horizons:
                    future_idx = i + h
                    if future_idx < len(klines):
                        future_price = float(klines[future_idx]["close"])
                        # Classify using the AI decision if available, else baseline
                        eval_side = ai_decision or baseline["decision"]
                        result = GroundTruthEvaluator._classify(eval_side, live_price, future_price)
                        gt_data[f"gt_{h}m_future_price"] = round(future_price, 2)
                        gt_data[f"gt_{h}m_pnl"] = result["realized_pnl"]
                        gt_data[f"gt_{h}m_profitable"] = result["is_profitable"]
                        gt_data[f"gt_{h}m_timing"] = result["timing_label"]

                        # Also classify baseline decision separately
                        bl_result = GroundTruthEvaluator._classify(baseline["decision"], live_price, future_price)
                        gt_data[f"gt_{h}m_baseline_profitable"] = bl_result["is_profitable"]
                        gt_data[f"gt_{h}m_baseline_pnl"] = bl_result["realized_pnl"]

                # 5. Assemble row
                row = {
                    "timestamp": _ms_to_iso(timestamp_ms),
                    "signal_id": signal_id,
                    "price": features.price,
                    "change_1m": features.change_1m,
                    "change_5m": features.change_5m,
                    "rsi": features.rsi,
                    "rsi_slope": features.rsi_slope,
                    "ema_relation": features.ema_relation,
                    "ema_distance_pct": features.ema_distance_pct,
                    "atr_pct": features.atr_pct,
                    "volume_state": features.volume_state,
                    "volume_ratio": features.volume_ratio,
                    "regime": features.regime,
                    "bb_position": features.bb_position,
                    "baseline_decision": baseline["decision"],
                    "ai_decision": ai_decision or "",
                    "ai_confidence": ai_confidence or "",
                    "ai_reason": ai_reason or "",
                    "ai_model": ai_model or "",
                    "replay_notes": replay_notes,
                }
                row.update(gt_data)
                writer.writerow(row)
                total_steps += 1

                if total_steps % 50 == 0:
                    logger.info("[REPLAY] Progress: %d steps completed", total_steps)

        summary = {
            "total_steps": total_steps,
            "ai_errors": ai_errors,
            "skipped": skipped,
            "output_path": output_path,
        }
        logger.info("[REPLAY] Complete: %s", summary)
        return summary

    # ------------------------------------------------------------------ #
    # AI call — standard production path
    # ------------------------------------------------------------------ #

    def _call_ai(self, signal_id: str, features, baseline_decision: str, live_price: float) -> dict:
        """
        Call LiveAIGenerator.generate_signal() with the canonical feature set.
        Returns a normalized dict: {decision, confidence, reason, model}.
        """
        from backend.modules.strategy_state.ai_genesis import LiveAIGenerator

        intent, prompt_ctx = LiveAIGenerator.generate_signal(
            quantity=0.001,  # minimal; replay never executes trades
            current_price=live_price,
            regime=features.regime,
            baseline_decision=baseline_decision,
            change_1m=features.change_1m,
            change_5m=features.change_5m,
            rsi=features.rsi,
            ema_relation=features.ema_relation,
            volume_state=features.volume_state,
            atr_pct=features.atr_pct,
            rsi_slope=features.rsi_slope,
            ema_distance_pct=features.ema_distance_pct,
            volume_ratio=features.volume_ratio,
            hypothesis=f"Replay evaluation {signal_id}",
        )
        return {
            "decision": intent.side,
            "confidence": intent.confidence_score,
            "reason": intent.decision_reason,
            "model": intent.model_version,
        }

    # ------------------------------------------------------------------ #
    # AI call — ablation path (strips fields from prompt)
    # ------------------------------------------------------------------ #

    def _call_ai_ablation(self, signal_id: str, features, baseline_decision: str, live_price: float) -> dict:
        """
        Ablation experiment path: builds the prompt with specified fields
        stripped, then calls GeminiProvider directly.

        WARNING: This duplicates the prompt_v7 template from LiveAIGenerator.
        If the production template changes, this MUST be updated in sync.
        This is an intentional, labeled duplication for experiment isolation.
        It will be removed once ablation results are analyzed.
        """
        from backend.modules.strategy_state.ai_genesis import GeminiProvider
        from backend.modules.prompt_module.prompt_engine import PromptOutputParser

        # --- Build prompt lines (mirrors prompt_v7 exactly) ---
        prompt_lines = [
            "You are a strict internal AI trading evaluation agent restricted to BTCUSDT.",
            "",
            "Your task is to evaluate short-term market state independently and return only one JSON object.",
            "",
            "CURRENT MARKET SNAPSHOT:",
            "",
            f"Price: {live_price}",
        ]

        # Conditionally include fields (skip ablated ones)
        field_lines = {
            "change_1m":        f"1m Change: {features.change_1m}%",
            "change_5m":        f"5m Change: {features.change_5m}%",
            "regime":           f"Market Regime: {features.regime}",
            "rsi":              f"RSI: {features.rsi}",
            "volume_ratio":     f"Volume Ratio: {features.volume_ratio}",
            "atr_pct":          f"ATR %: {features.atr_pct}",
            "rsi_slope":        f"RSI Slope (3m): {features.rsi_slope}",
            "ema_distance_pct": f"EMA Distance %: {features.ema_distance_pct}",
        }

        for field_name, line in field_lines.items():
            if field_name not in self.config.ablation_fields:
                prompt_lines.append(line)

        prompt_lines.extend([
            "",
            "RULES:",
            "",
            "* Your decision must target whether price is more likely to be higher, lower, or unchanged exactly 5 minutes from now.",
            "* Baseline is reference only, not authority.",
            "* You may disagree with baseline.",
            "* Prefer HOLD if evidence is weak.",
            "* Confidence must reflect uncertainty honestly.",
            "* Reason must mention at least one concrete market feature.",
            "* Confidence must be an integer percentage like 65, 72, 80 — never decimals like 0.8",
            "",
            "Internal reference only:",
            f"Baseline suggests: {baseline_decision}",
            "",
            "REQUIRED OUTPUT:",
            "",
            '{',
            '"decision": "BUY" | "SELL" | "HOLD",',
            '"confidence": number,',
            '"reason": "One short sentence referencing a market feature."',
            '}',
            "",
            "Return JSON only.",
            "No markdown.",
            "No extra text.",
        ])

        prompt_text = "\n".join(prompt_lines)

        # Call Gemini directly
        provider = GeminiProvider()
        raw_output, model_version = provider.evaluate(prompt_text)

        # Parse output (same logic as LiveAIGenerator)
        clean_output = raw_output.strip()
        clean_output = re.sub(r'^```(?:json)?\s*', '', clean_output)
        clean_output = re.sub(r'\s*```\s*$', '', clean_output)
        parsed = PromptOutputParser.parse_output(clean_output.strip())

        return {
            "decision": parsed["decision"],
            "confidence": parsed["confidence"],
            "reason": parsed["reason"],
            "model": model_version,
        }

    # ------------------------------------------------------------------ #
    # CSV header builder
    # ------------------------------------------------------------------ #

    def _build_header(self) -> list[str]:
        header = [
            "timestamp", "signal_id",
            "price", "change_1m", "change_5m",
            "rsi", "rsi_slope",
            "ema_relation", "ema_distance_pct",
            "atr_pct",
            "volume_state", "volume_ratio",
            "regime", "bb_position",
            "baseline_decision",
            "ai_decision", "ai_confidence", "ai_reason", "ai_model",
            "replay_notes",
        ]
        for h in self.config.horizons:
            header.extend([
                f"gt_{h}m_future_price",
                f"gt_{h}m_pnl",
                f"gt_{h}m_profitable",
                f"gt_{h}m_timing",
                f"gt_{h}m_baseline_profitable",
                f"gt_{h}m_baseline_pnl",
            ])
        return header

    def _build_replay_notes(self) -> str:
        """Build the replay approximation annotation string."""
        notes = [f"DEAD:{f}=always_zero" for f in REPLAY_DEAD_FIELDS]
        notes.append("live_price=close[-1]")
        if self.config.ablation_fields:
            notes.append(f"ABLATION:removed={','.join(self.config.ablation_fields)}")
        return "; ".join(notes)


# ------------------------------------------------------------------ #
# Utility
# ------------------------------------------------------------------ #

def _ms_to_iso(ms: int) -> str:
    """Convert millisecond timestamp to ISO 8601 UTC string."""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()
