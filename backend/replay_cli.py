"""
Replay CLI
==========
Command-line entry point for historical replay.

Usage examples:

  # Offline replay (baseline-only, no Gemini cost):
  python -m backend.replay_cli --start 2026-03-10T00:00:00Z --end 2026-03-10T01:00:00Z --no-ai

  # Full replay with AI at 3/5/10 minute horizons:
  python -m backend.replay_cli --start 2026-03-10T00:00:00Z --end 2026-03-10T02:00:00Z --horizons 3,5,10

  # Ablation experiment (remove change_1m from prompt):
  python -m backend.replay_cli --start 2026-03-10T00:00:00Z --end 2026-03-10T01:00:00Z --ablation change_1m

  # Custom delay and output path:
  python -m backend.replay_cli --start 2026-03-10T00:00:00Z --end 2026-03-10T01:00:00Z --delay 2.0 --output my_results.csv
"""
import argparse
import logging
import sys
from datetime import datetime, timezone

from backend.modules.replay.replay_engine import ReplayEngine, ReplayConfig


def _iso_to_ms(iso_str: str) -> int:
    """Parse ISO 8601 string to millisecond timestamp."""
    dt = datetime.fromisoformat(iso_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def main():
    parser = argparse.ArgumentParser(
        description="Historical replay through the canonical trading pipeline."
    )
    parser.add_argument(
        "--start", required=True,
        help="Start time in ISO 8601 format (e.g. 2026-03-10T00:00:00Z)"
    )
    parser.add_argument(
        "--end", required=True,
        help="End time in ISO 8601 format"
    )
    parser.add_argument(
        "--horizons", default="5",
        help="Comma-separated evaluation horizons in minutes (default: 5)"
    )
    parser.add_argument(
        "--no-ai", action="store_true",
        help="Skip Gemini API calls (baseline-only offline mode)"
    )
    parser.add_argument(
        "--ablation", default="",
        help="Comma-separated feature fields to strip from AI prompt (e.g. change_1m)"
    )
    parser.add_argument(
        "--delay", type=float, default=1.0,
        help="Seconds to wait between Gemini API calls (default: 1.0)"
    )
    parser.add_argument(
        "--output", default="replay_results.csv",
        help="Output CSV file path (default: replay_results.csv)"
    )
    parser.add_argument(
        "--symbol", default="BTCUSDT",
        help="Trading pair symbol (default: BTCUSDT)"
    )

    args = parser.parse_args()

    # Parse arguments
    start_ms = _iso_to_ms(args.start)
    end_ms = _iso_to_ms(args.end)
    horizons = [int(h.strip()) for h in args.horizons.split(",")]
    ablation_fields = [f.strip() for f in args.ablation.split(",") if f.strip()]

    # Validate
    if end_ms <= start_ms:
        print("ERROR: --end must be after --start", file=sys.stderr)
        sys.exit(1)

    if any(h <= 0 for h in horizons):
        print("ERROR: All horizons must be positive integers", file=sys.stderr)
        sys.exit(1)

    if args.no_ai and ablation_fields:
        print("ERROR: --ablation requires AI mode (cannot use with --no-ai)", file=sys.stderr)
        sys.exit(1)

    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    # Build config
    config = ReplayConfig(
        symbol=args.symbol,
        horizons=horizons,
        include_ai=not args.no_ai,
        delay_between_calls=args.delay,
        ablation_fields=ablation_fields,
    )

    # Print run summary
    mode = "FULL (features + baseline + AI)" if config.include_ai else "OFFLINE (features + baseline only)"
    print(f"\n{'='*60}")
    print(f"  REPLAY ENGINE")
    print(f"{'='*60}")
    print(f"  Symbol:    {config.symbol}")
    print(f"  Start:     {args.start}")
    print(f"  End:       {args.end}")
    print(f"  Horizons:  {horizons} minutes")
    print(f"  Mode:      {mode}")
    if ablation_fields:
        print(f"  Ablation:  removing {ablation_fields} from prompt")
    print(f"  AI delay:  {config.delay_between_calls}s")
    print(f"  Output:    {args.output}")
    print(f"")
    print(f"  ⚠ APPROXIMATIONS:")
    print(f"    change_1m = ALWAYS 0 (live_price = close[-1])")
    print(f"    Results are feature-consistent but ticker-simplified.")
    print(f"{'='*60}\n")

    # Run
    engine = ReplayEngine(config)
    summary = engine.run(start_ms, end_ms, output_path=args.output)

    # Print results
    print(f"\n{'='*60}")
    print(f"  REPLAY COMPLETE")
    print(f"{'='*60}")
    print(f"  Total steps:  {summary['total_steps']}")
    print(f"  AI errors:    {summary['ai_errors']}")
    print(f"  Skipped:      {summary['skipped']}")
    print(f"  Output:       {summary['output_path']}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
