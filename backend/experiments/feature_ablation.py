"""
Feature Ablation Experiment
===========================
Determines whether prompt features (ATR%, RSI Slope, EMA Distance%, Volume Ratio)
are causally influencing Gemini's decisions or only appearing in reason text.

Design:
  - 3 frozen snapshots: sideways, trend_up, volatile
  - 4 ablation variants (one feature removed per variant) + 1 control
  - N=5 runs per variant per snapshot
  - Full line deletion for ablation (no placeholders)
  - Control variance reported BEFORE ablation interpretation

Total Gemini calls: 3 snapshots × 5 variants × 5 runs = 75

Usage:
  python -m backend.experiments.feature_ablation [--dry-run] [--n N]
"""
import json
import time
import argparse
import sys
from collections import Counter
from datetime import datetime, timezone

from backend.modules.strategy_state.ai_genesis import GeminiProvider
from backend.modules.prompt_module.prompt_engine import PromptOutputParser


# ------------------------------------------------------------------ #
# Prompt template (prompt_v7) — identical to production
# ------------------------------------------------------------------ #

FULL_TEMPLATE = """You are a strict internal AI trading evaluation agent restricted to BTCUSDT.

Your task is to evaluate short-term market state independently and return only one JSON object.

CURRENT MARKET SNAPSHOT:

Price: {price}
1m Change: {change_1m}%
5m Change: {change_5m}%
Market Regime: {regime}
RSI: {rsi}
Volume Ratio: {volume_ratio}
ATR %: {atr_pct}
RSI Slope (3m): {rsi_slope}
EMA Distance %: {ema_distance_pct}

RULES:

* Your decision must target whether price is more likely to be higher, lower, or unchanged exactly 5 minutes from now.
* Baseline is reference only, not authority.
* You may disagree with baseline.
* Prefer HOLD if evidence is weak.
* Confidence must reflect uncertainty honestly.
* Reason must mention at least one concrete market feature.
* Confidence must be an integer percentage like 65, 72, 80 — never decimals like 0.8

Internal reference only:
Baseline suggests: {baseline_decision}

REQUIRED OUTPUT:

{{
"decision": "BUY" | "SELL" | "HOLD",
"confidence": number,
"reason": "One short sentence referencing a market feature."
}}

Return JSON only.
No markdown.
No extra text."""


# ------------------------------------------------------------------ #
# Ablatable feature lines — exact strings to delete
# ------------------------------------------------------------------ #

ABLATABLE_FEATURES = {
    "volume_ratio":    "Volume Ratio: {volume_ratio}\n",
    "atr_pct":         "ATR %: {atr_pct}\n",
    "rsi_slope":       "RSI Slope (3m): {rsi_slope}\n",
    "ema_distance_pct": "EMA Distance %: {ema_distance_pct}\n",
}


# ------------------------------------------------------------------ #
# Frozen snapshots — one per regime
# ------------------------------------------------------------------ #

SNAPSHOTS = {
    "sideways": {
        "price": 67200.0,
        "change_1m": 0.02,
        "change_5m": -0.05,
        "regime": "sideways",
        "rsi": 49.5,
        "volume_ratio": 0.95,
        "atr_pct": 0.03,
        "rsi_slope": 1.2,
        "ema_distance_pct": 0.01,
        "baseline_decision": "HOLD",
    },
    "trend_up": {
        "price": 68500.0,
        "change_1m": 0.15,
        "change_5m": 0.55,
        "regime": "trend_up",
        "rsi": 65.0,
        "volume_ratio": 1.4,
        "atr_pct": 0.06,
        "rsi_slope": 7.0,
        "ema_distance_pct": 0.18,
        "baseline_decision": "BUY",
    },
    "volatile": {
        "price": 66800.0,
        "change_1m": -0.35,
        "change_5m": 0.80,
        "regime": "volatile",
        "rsi": 55.0,
        "volume_ratio": 2.1,
        "atr_pct": 0.12,
        "rsi_slope": -3.5,
        "ema_distance_pct": -0.08,
        "baseline_decision": "HOLD",
    },
}


# ------------------------------------------------------------------ #
# Core logic
# ------------------------------------------------------------------ #

def build_prompt(snapshot: dict, ablate_feature: str | None = None) -> str:
    """
    Render the prompt template for a snapshot.
    If ablate_feature is set, delete that feature's line entirely.
    """
    template = FULL_TEMPLATE

    if ablate_feature and ablate_feature in ABLATABLE_FEATURES:
        line_to_remove = ABLATABLE_FEATURES[ablate_feature]
        template = template.replace(line_to_remove, "")

    return template.format(**snapshot)


def run_single(provider: GeminiProvider, prompt: str) -> dict:
    """Call Gemini once and parse the result."""
    import re
    raw_output, model = provider.evaluate(prompt)

    # Same stripping logic as ai_genesis.py
    clean = raw_output.strip()
    clean = re.sub(r'^```(?:json)?\s*', '', clean)
    clean = re.sub(r'\s*```\s*$', '', clean)

    parsed = PromptOutputParser.parse_output(clean.strip())
    return {
        "decision": parsed["decision"],
        "confidence": parsed["confidence"],
        "reason": parsed["reason"],
    }


def run_variant(provider: GeminiProvider, snapshot: dict,
                ablate_feature: str | None, n: int, dry_run: bool) -> list[dict]:
    """Run N iterations of a single variant."""
    prompt = build_prompt(snapshot, ablate_feature)
    results = []

    for i in range(n):
        if dry_run:
            # Deterministic mock for testing script structure
            results.append({
                "decision": "HOLD",
                "confidence": 65,
                "reason": f"Mock run {i+1} for {'CONTROL' if not ablate_feature else ablate_feature}",
            })
        else:
            try:
                result = run_single(provider, prompt)
                results.append(result)
                time.sleep(1.5)  # Rate limit spacing
            except Exception as e:
                results.append({
                    "decision": "ERROR",
                    "confidence": 0,
                    "reason": str(e),
                })
    return results


def compute_stats(results: list[dict]) -> dict:
    """Compute summary statistics from a list of run results."""
    decisions = [r["decision"] for r in results]
    confidences = [r["confidence"] for r in results if r["decision"] != "ERROR"]
    counts = Counter(decisions)
    majority = counts.most_common(1)[0][0] if counts else "N/A"

    return {
        "decisions": decisions,
        "counts": dict(counts),
        "majority": majority,
        "avg_confidence": round(sum(confidences) / len(confidences), 1) if confidences else 0,
        "reasons": [r["reason"] for r in results],
    }


def compute_flip_rate(control_stats: dict, ablation_stats: dict) -> float:
    """
    Flip rate = fraction of ablation runs where the decision differs
    from the control's majority decision.
    """
    control_majority = control_stats["majority"]
    ablation_decisions = ablation_stats["decisions"]
    flips = sum(1 for d in ablation_decisions if d != control_majority)
    return round(flips / len(ablation_decisions), 2) if ablation_decisions else 0


# ------------------------------------------------------------------ #
# Main experiment loop
# ------------------------------------------------------------------ #

def run_experiment(n: int = 5, dry_run: bool = False):
    provider = GeminiProvider()
    all_results = {}
    timestamp = datetime.now(timezone.utc).isoformat()

    print("=" * 72)
    print(f"FEATURE ABLATION EXPERIMENT  |  N={n}  |  {'DRY RUN' if dry_run else 'LIVE'}")
    print(f"Timestamp: {timestamp}")
    print(f"Variants: CONTROL + {len(ABLATABLE_FEATURES)} ablations × {len(SNAPSHOTS)} snapshots")
    print(f"Total Gemini calls: {(1 + len(ABLATABLE_FEATURES)) * len(SNAPSHOTS) * n}")
    print("=" * 72)

    for snap_name, snapshot in SNAPSHOTS.items():
        print(f"\n{'─' * 72}")
        print(f"SNAPSHOT: {snap_name.upper()} | Price: {snapshot['price']} | RSI: {snapshot['rsi']} | Regime: {snapshot['regime']}")
        print(f"{'─' * 72}")

        snap_results = {}

        # ── CONTROL (full prompt) ──────────────────────────────────
        print(f"\n  Running CONTROL (full prompt) × {n}...")
        control_runs = run_variant(provider, snapshot, None, n, dry_run)
        control_stats = compute_stats(control_runs)
        snap_results["CONTROL"] = {
            "runs": control_runs,
            "stats": control_stats,
        }

        # Report control variance FIRST
        print(f"\n  ┌─ CONTROL VARIANCE ─────────────────────────────────────")
        print(f"  │ Decisions:  {' '.join(control_stats['decisions'])}")
        print(f"  │ Counts:     {control_stats['counts']}")
        print(f"  │ Majority:   {control_stats['majority']}")
        print(f"  │ Avg Conf:   {control_stats['avg_confidence']}")
        print(f"  └────────────────────────────────────────────────────────")

        # ── ABLATION VARIANTS ──────────────────────────────────────
        for feature_name in ABLATABLE_FEATURES:
            print(f"\n  Running ABLATE -{feature_name} × {n}...")
            ablation_runs = run_variant(provider, snapshot, feature_name, n, dry_run)
            ablation_stats = compute_stats(ablation_runs)
            flip_rate = compute_flip_rate(control_stats, ablation_stats)

            snap_results[f"ABLATE_{feature_name}"] = {
                "runs": ablation_runs,
                "stats": ablation_stats,
                "flip_rate": flip_rate,
            }

            # Interpret relative to control variance
            control_variance = 1.0 - (max(control_stats["counts"].values()) / n)
            is_significant = flip_rate > control_variance

            print(f"    Decisions:  {' '.join(ablation_stats['decisions'])}")
            print(f"    Flip rate:  {flip_rate}  (vs control variance: {round(control_variance, 2)})")
            if is_significant:
                print(f"    ⚠️  ABOVE CONTROL NOISE — feature may be decision-impacting")
            else:
                print(f"    ✓  Within control noise — feature likely decorative")

        all_results[snap_name] = snap_results

    # ── SUMMARY TABLE ──────────────────────────────────────────────
    print(f"\n\n{'=' * 72}")
    print("SUMMARY TABLE")
    print(f"{'=' * 72}")

    header = f"{'Variant':<24}"
    for snap_name in SNAPSHOTS:
        header += f"| {snap_name:<15}"
    print(header)
    print("─" * (24 + 18 * len(SNAPSHOTS)))

    # Control row
    row = f"{'CONTROL':<24}"
    for snap_name in SNAPSHOTS:
        ctrl = all_results[snap_name]["CONTROL"]["stats"]
        row += f"| {ctrl['majority']:<5} conf={ctrl['avg_confidence']:<5}"
    print(row)

    # Ablation rows
    for feature_name in ABLATABLE_FEATURES:
        row = f"{'- ' + feature_name:<24}"
        for snap_name in SNAPSHOTS:
            key = f"ABLATE_{feature_name}"
            abl = all_results[snap_name][key]
            flip = abl["flip_rate"]
            maj = abl["stats"]["majority"]
            row += f"| {maj:<5} flip={flip:<5}"
        print(row)

    # ── SAVE JSON ──────────────────────────────────────────────────
    output = {
        "experiment": "feature_ablation",
        "timestamp": timestamp,
        "n_per_variant": n,
        "dry_run": dry_run,
        "snapshots_used": list(SNAPSHOTS.keys()),
        "features_ablated": list(ABLATABLE_FEATURES.keys()),
        "results": all_results,
    }

    output_file = "ablation_results.json"
    with open(output_file, "w") as f:
        json.dump(output, f, indent=2, default=str)

    print(f"\n✅ Results saved to {output_file}")
    return output


# ------------------------------------------------------------------ #
# CLI entry point
# ------------------------------------------------------------------ #

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Feature Ablation Experiment")
    parser.add_argument("--dry-run", action="store_true",
                        help="Use mock responses instead of calling Gemini")
    parser.add_argument("--n", type=int, default=5,
                        help="Number of runs per variant (default: 5)")
    args = parser.parse_args()

    run_experiment(n=args.n, dry_run=args.dry_run)
