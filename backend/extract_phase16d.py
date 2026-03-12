"""
Phase 16D — Post-Run Extraction Script
=======================================
Run after the 100-cycle observation run completes.

Usage (from c:\\Programming\\Trading-bot):
    backend\\venv\\Scripts\\python.exe backend\\extract_phase16d.py

Output: phase16d_results.json  (same directory as this script)
"""
import sqlite3
import json
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "trading_lab.db"
OUT_PATH = Path(__file__).parent / "phase16d_results.json"

PROMPT_VERSION = 'prompt_v7'


def run(c, label: str, sql: str, params=()):
    c.execute(sql, params)
    return c.fetchall()


def extract():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # named-column access
    c = conn.cursor()
    results = {}

    # ------------------------------------------------------------------ #
    # 0. TOTAL CYCLE COUNTS (sanity gate — read this first)
    # ------------------------------------------------------------------ #
    rows = run(c, "totals", f"""
        SELECT
            COUNT(*)                                     AS total_cycles,
            SUM(CASE WHEN is_warmup = 1 THEN 1 ELSE 0 END) AS warmup_cycles,
            SUM(CASE WHEN is_warmup = 0 THEN 1 ELSE 0 END) AS live_cycles
        FROM decision_logs
        WHERE prompt_version = '{PROMPT_VERSION}'
    """)
    results["totals"] = dict(rows[0])

    # ------------------------------------------------------------------ #
    # 1. DECISION DISTRIBUTION  (live cycles only)
    # ------------------------------------------------------------------ #
    rows = run(c, "decision_distribution", f"""
        SELECT side, COUNT(*) AS count
        FROM decision_logs
        WHERE is_warmup = 0
          AND prompt_version = '{PROMPT_VERSION}'
        GROUP BY side
        ORDER BY count DESC
    """)
    results["decision_distribution"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 2. BASELINE DIVERGENCE %  (live cycles only)
    #    Divergence = AI side != Baseline decision
    # ------------------------------------------------------------------ #
    rows = run(c, "baseline_divergence", f"""
        SELECT
            COUNT(*)                                                   AS joined_cycles,
            SUM(CASE WHEN d.side != b.decision THEN 1 ELSE 0 END)     AS divergent_cycles,
            ROUND(
                100.0 * SUM(CASE WHEN d.side != b.decision THEN 1 ELSE 0 END)
                / NULLIF(COUNT(*), 0),
                1
            )                                                          AS divergence_pct,
            d.side         AS ai_decision,
            b.decision     AS baseline_decision,
            COUNT(*)       AS pair_count
        FROM decision_logs d
        JOIN baseline_reference_logs b ON d.signal_id = b.signal_id
        WHERE d.is_warmup = 0
          AND d.prompt_version = '{PROMPT_VERSION}'
        GROUP BY d.side, b.decision
        ORDER BY pair_count DESC
    """)
    first = dict(rows[0]) if rows else {}
    results["baseline_divergence"] = {
        "joined_cycles":    first.get("joined_cycles"),
        "divergent_cycles": first.get("divergent_cycles"),
        "divergence_pct":   first.get("divergence_pct"),
        "decision_pairs":   [{"ai": dict(r)["ai_decision"],
                               "baseline": dict(r)["baseline_decision"],
                               "count": dict(r)["pair_count"]} for r in rows]
    }

    # ------------------------------------------------------------------ #
    # 3. WARMUP CYCLE COUNT
    # ------------------------------------------------------------------ #
    rows = run(c, "warmup_detail", f"""
        SELECT
            SUM(CASE WHEN is_warmup = 1 THEN 1 ELSE 0 END) AS warmup_count,
            MIN(CASE WHEN is_warmup = 1 THEN signal_time END) AS warmup_first,
            MAX(CASE WHEN is_warmup = 1 THEN signal_time END) AS warmup_last,
            MIN(CASE WHEN is_warmup = 0 THEN signal_time END) AS live_first
        FROM decision_logs
        WHERE prompt_version = '{PROMPT_VERSION}'
    """)
    results["warmup_detail"] = dict(rows[0])

    # ------------------------------------------------------------------ #
    # 4. REGIME DISTRIBUTION  (live cycles only)
    # ------------------------------------------------------------------ #
    rows = run(c, "regime_distribution", f"""
        SELECT market_regime, COUNT(*) AS count
        FROM decision_logs
        WHERE is_warmup = 0
          AND prompt_version = '{PROMPT_VERSION}'
        GROUP BY market_regime
        ORDER BY count DESC
    """)
    results["regime_distribution"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 5. AVERAGE CONFIDENCE BY DECISION  (live cycles only)
    # ------------------------------------------------------------------ #
    rows = run(c, "avg_confidence_by_decision", f"""
        SELECT
            side,
            ROUND(AVG(confidence_score), 1)  AS avg_confidence,
            ROUND(MIN(confidence_score), 1)  AS min_confidence,
            ROUND(MAX(confidence_score), 1)  AS max_confidence,
            COUNT(*)                         AS count
        FROM decision_logs
        WHERE is_warmup = 0
          AND prompt_version = '{PROMPT_VERSION}'
        GROUP BY side
        ORDER BY avg_confidence DESC
    """)
    results["avg_confidence_by_decision"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 6. PARTIAL / INCOMPLETE SIGNAL_ID COUNT
    # ------------------------------------------------------------------ #
    rows = run(c, "incomplete_signals", f"""
        SELECT d.signal_id, d.side, d.signal_time, d.market_regime
        FROM decision_logs d
        LEFT JOIN prompt_traceability_logs p ON d.signal_id = p.signal_id
        WHERE p.signal_id IS NULL
          AND d.prompt_version = '{PROMPT_VERSION}'
        ORDER BY d.signal_time DESC
    """)
    results["incomplete_signals"] = {
        "count": len(rows),
        "signal_ids": [dict(r)["signal_id"] for r in rows]
    }

    # ------------------------------------------------------------------ #
    # 7. REPEATED REASON FREQUENCY
    # ------------------------------------------------------------------ #
    rows = run(c, "reason_frequency", f"""
        SELECT decision_reason, COUNT(*) AS occurrences
        FROM decision_logs
        WHERE is_warmup = 0
          AND prompt_version = '{PROMPT_VERSION}'
        GROUP BY decision_reason
        HAVING COUNT(*) > 1
        ORDER BY occurrences DESC
        LIMIT 20
    """)
    results["repeated_reason_frequency"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 8. MAX / AVG LATENCY
    # ------------------------------------------------------------------ #
    rows = run(c, "latency", f"""
        SELECT
            COUNT(*)                         AS cycles_with_latency,
            ROUND(AVG(da.delay_ms), 0)       AS avg_latency_ms,
            ROUND(MAX(da.delay_ms), 0)       AS max_latency_ms,
            ROUND(MIN(da.delay_ms), 0)       AS min_latency_ms,
            SUM(CASE WHEN da.delay_ms > 5000 THEN 1 ELSE 0 END) AS overrun_cycles
        FROM delay_abort_logs da
        JOIN decision_logs d ON d.signal_id = da.signal_id
        WHERE da.delay_ms IS NOT NULL
          AND d.prompt_version = '{PROMPT_VERSION}'
    """)
    results["latency"] = dict(rows[0])

    rows = run(c, "latency_by_abort", f"""
        SELECT
            COALESCE(da.abort_reason, 'completed')  AS outcome,
            COUNT(*)                                AS count,
            ROUND(AVG(da.delay_ms), 0)              AS avg_latency_ms
        FROM delay_abort_logs da
        JOIN decision_logs d ON d.signal_id = da.signal_id
        WHERE da.delay_ms IS NOT NULL
          AND d.prompt_version = '{PROMPT_VERSION}'
        GROUP BY da.abort_reason
        ORDER BY count DESC
    """)
    results["latency"]["breakdown_by_outcome"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 9. GROUND TRUTH ACCURACY  (live cycles only, 5-min correctness)
    # ------------------------------------------------------------------ #
    rows = run(c, "ground_truth_accuracy", f"""
        SELECT
            d.side,
            COUNT(g.signal_id)                                               AS evaluated,
            SUM(CASE WHEN g.is_profitable = 1 THEN 1 ELSE 0 END)            AS correct,
            ROUND(
                100.0 * SUM(CASE WHEN g.is_profitable = 1 THEN 1 ELSE 0 END)
                / NULLIF(COUNT(g.signal_id), 0),
                1
            )                                                                AS accuracy_pct,
            ROUND(AVG(g.realized_pnl), 3)                                   AS avg_pnl_pct,
            ROUND(MIN(g.realized_pnl), 3)                                   AS worst_pnl_pct,
            ROUND(MAX(g.realized_pnl), 3)                                   AS best_pnl_pct
        FROM decision_logs d
        JOIN ground_truth_logs g ON g.signal_id = d.signal_id
        WHERE d.is_warmup = 0
          AND d.prompt_version = '{PROMPT_VERSION}'
        GROUP BY d.side
        ORDER BY d.side
    """)
    results["ground_truth_accuracy"] = [dict(r) for r in rows]

    rows = run(c, "unevaluated_live_signals", f"""
        SELECT COUNT(*) AS unevaluated_count
        FROM decision_logs d
        WHERE d.is_warmup = 0
          AND d.prompt_version = '{PROMPT_VERSION}'
          AND NOT EXISTS (
              SELECT 1 FROM ground_truth_logs g WHERE g.signal_id = d.signal_id
          )
    """)
    results["unevaluated_live_signals"] = dict(rows[0])["unevaluated_count"]

    # ------------------------------------------------------------------ #
    # 10. WRONG BUY REASONS (Isolate LLM logic failures)
    # ------------------------------------------------------------------ #
    rows = run(c, "wrong_buy_reasons", f"""
        SELECT d.decision_reason, g.realized_pnl
        FROM decision_logs d
        JOIN ground_truth_logs g ON g.signal_id = d.signal_id
        WHERE d.prompt_version = '{PROMPT_VERSION}'
          AND d.side = 'BUY'
          AND g.is_profitable = 0
        ORDER BY g.realized_pnl ASC
        LIMIT 10
    """)
    results["wrong_buy_reasons"] = [{"reason": dict(r)["decision_reason"], "pnl": dict(r)["realized_pnl"]} for r in rows]

    # ------------------------------------------------------------------ #
    # 11. VOLUME RATIO BUCKET BREAKDOWN  (BUY + SELL only)
    #     Buckets: < 0.7  |  0.7 - 1.2  |  > 1.2
    #     Source: Volume ratio extracted from prompt_traceability_logs
    #             input_payload JSON via json_extract
    # ------------------------------------------------------------------ #
    rows = run(c, "volume_ratio_buckets", f"""
        SELECT
            CASE
                WHEN CAST(json_extract(p.input_payload, '$.volume_ratio') AS REAL) < 0.7 THEN '< 0.7'
                WHEN CAST(json_extract(p.input_payload, '$.volume_ratio') AS REAL) <= 1.2 THEN '0.7 - 1.2'
                ELSE '> 1.2'
            END AS vol_bucket,
            d.side,
            COUNT(*)                                                          AS count,
            SUM(CASE WHEN g.is_profitable = 1 THEN 1 ELSE 0 END)             AS correct,
            ROUND(
                100.0 * SUM(CASE WHEN g.is_profitable = 1 THEN 1 ELSE 0 END)
                / NULLIF(COUNT(*), 0),
                1
            )                                                                 AS accuracy_pct,
            ROUND(AVG(g.realized_pnl), 4)                                    AS avg_pnl_pct
        FROM decision_logs d
        JOIN prompt_traceability_logs p ON p.signal_id = d.signal_id
        JOIN ground_truth_logs g ON g.signal_id = d.signal_id
        WHERE d.is_warmup = 0
          AND d.prompt_version = '{PROMPT_VERSION}'
          AND d.side IN ('BUY', 'SELL')
          AND json_extract(p.input_payload, '$.volume_ratio') IS NOT NULL
        GROUP BY vol_bucket, d.side
        ORDER BY vol_bucket, d.side
    """)
    results["volume_ratio_buckets"] = [dict(r) for r in rows]

    conn.close()

    with open(OUT_PATH, "w") as f:
        json.dump(results, f, indent=2, default=str)

    _print_summary(results)
    print(f"\nFull results written to: {OUT_PATH}")


def _print_summary(r):
    print("\n" + "=" * 60)
    print("PHASE 16D — EXTRACTION SUMMARY")
    print("=" * 60)

    t = r["totals"]
    print(f"\n[0] TOTALS")
    print(f"    Total cycles  : {t['total_cycles']}")
    print(f"    Warmup cycles : {t['warmup_cycles']}")
    print(f"    Live cycles   : {t['live_cycles']}")

    print(f"\n[1] DECISION DISTRIBUTION (live cycles)")
    for row in r["decision_distribution"]:
        print(f"    {row['side']:<6} : {row['count']}")

    div = r["baseline_divergence"]
    print(f"\n[2] BASELINE DIVERGENCE")
    print(f"    Joined cycles    : {div['joined_cycles']}")
    print(f"    Divergent cycles : {div['divergent_cycles']}")
    print(f"    Divergence %     : {div['divergence_pct']}%")
    print(f"    Decision pairs   :")
    for p in div["decision_pairs"]:
        print(f"      AI={p['ai']:<5} BASE={p['baseline']:<5} -> {p['count']} cycles")

    wd = r["warmup_detail"]
    print(f"\n[3] WARMUP DETAIL")
    print(f"    Warmup count : {wd['warmup_count']}")
    print(f"    Warmup window: {wd['warmup_first']} -> {wd['warmup_last']}")
    print(f"    Live started : {wd['live_first']}")

    print(f"\n[4] REGIME DISTRIBUTION (live cycles)")
    for row in r["regime_distribution"]:
        print(f"    {row['market_regime']:<15} : {row['count']}")

    print(f"\n[5] AVG CONFIDENCE BY DECISION (live cycles)")
    for row in r["avg_confidence_by_decision"]:
        print(f"    {row['side']:<6} : avg={row['avg_confidence']}  min={row['min_confidence']}  max={row['max_confidence']}  n={row['count']}")

    ic = r["incomplete_signals"]
    print(f"\n[6] INCOMPLETE SIGNALS (missing prompt trace)")
    print(f"    Count: {ic['count']}")
    if ic["signal_ids"]:
        for sid in ic["signal_ids"]:
            print(f"    - {sid}")

    print(f"\n[7] REPEATED REASON FREQUENCY (top 10)")
    for i, row in enumerate(r["repeated_reason_frequency"][:10]):
        print(f"    [{row['occurrences']}x] {row['decision_reason'][:80]}")

    lat = r["latency"]
    print(f"\n[8] LATENCY (ms)")
    print(f"    Cycles with latency : {lat['cycles_with_latency']}")
    print(f"    Avg                 : {lat['avg_latency_ms']} ms")
    print(f"    Max                 : {lat['max_latency_ms']} ms")
    print(f"    Min                 : {lat['min_latency_ms']} ms")
    print(f"    >5000ms overruns    : {lat['overrun_cycles']}")
    print(f"    By outcome:")
    for row in lat.get("breakdown_by_outcome", []):
        print(f"      {row['outcome']:<40} n={row['count']}  avg={row['avg_latency_ms']}ms")

    print(f"\n[9] GROUND TRUTH ACCURACY (+5 min horizon)")
    for row in r.get("ground_truth_accuracy", []):
        print(f"    {row['side']:<6} : {row['correct']}/{row['evaluated']} = {row['accuracy_pct']}%  avg_pnl={row['avg_pnl_pct']}%  worst={row['worst_pnl_pct']}%  best={row['best_pnl_pct']}%")

    wb = r.get("wrong_buy_reasons", [])
    print(f"\n[10] WRONG BUY REASONS (Sample of up to 10)")
    if not wb:
        print("    None! (Or no BUYs generated)")
    for i, row in enumerate(wb):
        print(f"    {i+1}. [PnL: {row['pnl']}%] {row['reason']}")

    print(f"\n[11] VOLUME RATIO BUCKET BREAKDOWN (BUY + SELL only)")
    vb = r.get("volume_ratio_buckets", [])
    if not vb:
        print("    No volume_ratio data found in prompt payloads.")
    else:
        print(f"    {'Bucket':<12} {'Side':<6} {'Count':<7} {'Correct':<9} {'Accuracy':<10} {'Avg PnL'}")
        print(f"    {'-'*12} {'-'*6} {'-'*7} {'-'*9} {'-'*10} {'-'*10}")
        for row in vb:
            print(f"    {row['vol_bucket']:<12} {row['side']:<6} {row['count']:<7} {row['correct']:<9} {row['accuracy_pct']}%{'':<5} {row['avg_pnl_pct']}%")

if __name__ == "__main__":
    extract()
