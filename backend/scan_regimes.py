"""
Regime Scanner
==============
Offline utility that scans a historical time range to identify market regime
distribution. Helps find diverse windows (sideways, trend_up, volatile) for
replay experiments.

Usage:
  python -m backend.scan_regimes --start 2026-03-08T00:00:00Z --end 2026-03-11T00:00:00Z

Output: prints regime distribution and suggests windows for each regime.
"""
import argparse
import logging
import sys
from collections import defaultdict
from datetime import datetime, timezone

from backend.adapters.public_client import PublicExchangeClient
from backend.modules.market_data.feature_engine import MarketFeatureEngine
from backend.modules.replay.replay_engine import ReplayEngine, ReplayConfig, _ms_to_iso


WINDOW_SIZE = 60  # canonical window size


def _iso_to_ms(iso_str: str) -> int:
    dt = datetime.fromisoformat(iso_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def scan(start_ms: int, end_ms: int, symbol: str = "BTCUSDT"):
    """Scan a time range and classify regime at each minute."""
    config = ReplayConfig(symbol=symbol, include_ai=False)
    engine = ReplayEngine(config)
    klines = engine.fetch_klines_range(start_ms, end_ms)

    if len(klines) < WINDOW_SIZE:
        print(f"ERROR: Need at least {WINDOW_SIZE} candles, got {len(klines)}", file=sys.stderr)
        return

    # --- Classify each step ---
    regime_log: list[dict] = []
    for i in range(WINDOW_SIZE, len(klines)):
        window = klines[i - WINDOW_SIZE : i]
        live_price = float(window[-1]["close"])
        features = MarketFeatureEngine.compute_features(window, live_price)

        regime_log.append({
            "index": i,
            "timestamp": _ms_to_iso(window[-1]["open_time"]),
            "regime": features.regime,
            "rsi": features.rsi,
            "ema_relation": features.ema_relation,
            "baseline_would": "BUY" if features.ema_relation == "bullish_cross" and features.rsi < 75
                              else ("SELL" if features.ema_relation == "bearish_cross" and features.rsi > 25
                              else "HOLD"),
        })

    # --- Summarize ---
    total = len(regime_log)
    regime_counts = defaultdict(int)
    baseline_counts = defaultdict(int)
    for entry in regime_log:
        regime_counts[entry["regime"]] += 1
        baseline_counts[entry["baseline_would"]] += 1

    print(f"\n{'='*60}")
    print(f"  REGIME SCAN RESULTS")
    print(f"{'='*60}")
    print(f"  Total candles scanned: {total}")
    print(f"")
    print(f"  Regime Distribution:")
    for regime, count in sorted(regime_counts.items(), key=lambda x: -x[1]):
        pct = count / total * 100
        bar = "█" * int(pct / 2)
        print(f"    {regime:<15} {count:>5} ({pct:5.1f}%) {bar}")

    print(f"")
    print(f"  Baseline Decision Distribution:")
    for decision, count in sorted(baseline_counts.items(), key=lambda x: -x[1]):
        pct = count / total * 100
        print(f"    {decision:<6} {count:>5} ({pct:5.1f}%)")

    # --- Find best windows for each regime ---
    print(f"\n{'='*60}")
    print(f"  SUGGESTED WINDOWS (30-min blocks)")
    print(f"{'='*60}")

    target_regimes = ["sideways", "trend_up", "trend_down", "volatile"]

    for target in target_regimes:
        best_start = None
        best_count = 0
        best_window = None

        # Slide a 30-step window and find the one with most target-regime candles
        for j in range(len(regime_log) - 30):
            block = regime_log[j : j + 30]
            count = sum(1 for e in block if e["regime"] == target)
            if count > best_count:
                best_count = count
                best_start = j
                best_window = block

        if best_window and best_count > 0:
            pct = best_count / 30 * 100
            start_ts = best_window[0]["timestamp"]
            end_ts = best_window[-1]["timestamp"]
            print(f"\n  {target.upper()} — best 30-min block: {best_count}/30 ({pct:.0f}%)")
            print(f"    Start: {start_ts}")
            print(f"    End:   {end_ts}")

            # Show baseline diversity in this window
            bl_in_window = defaultdict(int)
            for e in best_window:
                bl_in_window[e["baseline_would"]] += 1
            bl_summary = ", ".join(f"{k}={v}" for k, v in sorted(bl_in_window.items()))
            print(f"    Baseline: {bl_summary}")
        else:
            print(f"\n  {target.upper()} — NOT FOUND in scanned range")

    print(f"\n{'='*60}\n")


def main():
    parser = argparse.ArgumentParser(
        description="Scan historical data for market regime distribution."
    )
    parser.add_argument("--start", required=True, help="Start time ISO 8601")
    parser.add_argument("--end", required=True, help="End time ISO 8601")
    parser.add_argument("--symbol", default="BTCUSDT", help="Trading pair (default: BTCUSDT)")

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    start_ms = _iso_to_ms(args.start)
    end_ms = _iso_to_ms(args.end)

    if end_ms <= start_ms:
        print("ERROR: --end must be after --start", file=sys.stderr)
        sys.exit(1)

    scan(start_ms, end_ms, symbol=args.symbol)


if __name__ == "__main__":
    main()
