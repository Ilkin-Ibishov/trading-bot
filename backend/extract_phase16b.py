"""
Phase 16A — Post-Run Extraction Script
=======================================
Run after the 100-cycle observation run completes.

Usage (from c:\\Programming\\Trading-bot\\backend):
    venv\\Scripts\\python.exe extract_phase16b.py

Output: phase16b_results.json  (same directory as this script)
"""
import sqlite3
import json
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "trading_lab.db"
OUT_PATH = Path(__file__).parent / "phase16b_results.json"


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
    rows = run(c, "totals", """
        SELECT
            COUNT(*)                                     AS total_cycles,
            SUM(CASE WHEN is_warmup = 1 THEN 1 ELSE 0 END) AS warmup_cycles,
            SUM(CASE WHEN is_warmup = 0 THEN 1 ELSE 0 END) AS live_cycles
        FROM decision_logs
        WHERE prompt_version = 'prompt_v5'
    """)
    results["totals"] = dict(rows[0])

    # ------------------------------------------------------------------ #
    # 1. DECISION DISTRIBUTION  (live cycles only)
    # ------------------------------------------------------------------ #
    rows = run(c, "decision_distribution", """
        SELECT side, COUNT(*) AS count
        FROM decision_logs
        WHERE is_warmup = 0
          AND prompt_version = 'prompt_v5'
        GROUP BY side
        ORDER BY count DESC
    """)
    results["decision_distribution"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 2. BASELINE DIVERGENCE %  (live cycles only)
    #    Divergence = AI side != Baseline decision
    # ------------------------------------------------------------------ #
    rows = run(c, "baseline_divergence", """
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
          AND d.prompt_version = 'prompt_v5'
        GROUP BY d.side, b.decision
        ORDER BY pair_count DESC
    """)
    # Compute totals from first row's aggregates (they're repeated; just take first)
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
    # 3. WARMUP CYCLE COUNT  (already in totals; also show time window)
    # ------------------------------------------------------------------ #
    rows = run(c, "warmup_detail", """
        SELECT
            SUM(CASE WHEN is_warmup = 1 THEN 1 ELSE 0 END) AS warmup_count,
            MIN(CASE WHEN is_warmup = 1 THEN signal_time END) AS warmup_first,
            MAX(CASE WHEN is_warmup = 1 THEN signal_time END) AS warmup_last,
            MIN(CASE WHEN is_warmup = 0 THEN signal_time END) AS live_first
        FROM decision_logs
        WHERE prompt_version = 'prompt_v5'
    """)
    results["warmup_detail"] = dict(rows[0])

    # ------------------------------------------------------------------ #
    # 4. REGIME DISTRIBUTION  (live cycles only)
    # ------------------------------------------------------------------ #
    rows = run(c, "regime_distribution", """
        SELECT market_regime, COUNT(*) AS count
        FROM decision_logs
        WHERE is_warmup = 0
          AND prompt_version = 'prompt_v5'
        GROUP BY market_regime
        ORDER BY count DESC
    """)
    results["regime_distribution"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 5. AVERAGE CONFIDENCE BY DECISION  (live cycles only)
    # ------------------------------------------------------------------ #
    rows = run(c, "avg_confidence_by_decision", """
        SELECT
            side,
            ROUND(AVG(confidence_score), 1)  AS avg_confidence,
            ROUND(MIN(confidence_score), 1)  AS min_confidence,
            ROUND(MAX(confidence_score), 1)  AS max_confidence,
            COUNT(*)                         AS count
        FROM decision_logs
        WHERE is_warmup = 0
          AND prompt_version = 'prompt_v5'
        GROUP BY side
        ORDER BY avg_confidence DESC
    """)
    results["avg_confidence_by_decision"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 6. PARTIAL / INCOMPLETE SIGNAL_ID COUNT
    #    Definition: present in decision_logs but absent from
    #    prompt_traceability_logs (prompt never stored = incomplete cycle)
    # ------------------------------------------------------------------ #
    rows = run(c, "incomplete_signals", """
        SELECT d.signal_id, d.side, d.signal_time, d.market_regime
        FROM decision_logs d
        LEFT JOIN prompt_traceability_logs p ON d.signal_id = p.signal_id
        WHERE p.signal_id IS NULL
          AND d.prompt_version = 'prompt_v5'
        ORDER BY d.signal_time DESC
    """)
    results["incomplete_signals"] = {
        "count": len(rows),
        "signal_ids": [dict(r)["signal_id"] for r in rows]
    }

    # ------------------------------------------------------------------ #
    # 7. REPEATED REASON FREQUENCY
    #    Detects LLM reason anchoring (same boilerplate reason appearing
    #    across many cycles — key divergence quality signal)
    # ------------------------------------------------------------------ #
    rows = run(c, "reason_frequency", """
        SELECT decision_reason, COUNT(*) AS occurrences
        FROM decision_logs
        WHERE is_warmup = 0
          AND prompt_version = 'prompt_v5'
        GROUP BY decision_reason
        HAVING COUNT(*) > 1
        ORDER BY occurrences DESC
        LIMIT 20
    """)
    results["repeated_reason_frequency"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 8. MAX / AVG LATENCY  (completed cycles only — abort_reason IS NULL)
    #    delay_ms is populated in log_execution_success for live executions
    #    and in log_abort for shadow mode. We separate both paths.
    # ------------------------------------------------------------------ #
    rows = run(c, "latency", """
        SELECT
            COUNT(*)                         AS cycles_with_latency,
            ROUND(AVG(da.delay_ms), 0)       AS avg_latency_ms,
            ROUND(MAX(da.delay_ms), 0)       AS max_latency_ms,
            ROUND(MIN(da.delay_ms), 0)       AS min_latency_ms,
            SUM(CASE WHEN da.delay_ms > 5000 THEN 1 ELSE 0 END) AS overrun_cycles
        FROM delay_abort_logs da
        JOIN decision_logs d ON d.signal_id = da.signal_id
        WHERE da.delay_ms IS NOT NULL
          AND d.prompt_version = 'prompt_v5'
    """)
    results["latency"] = dict(rows[0])

    rows = run(c, "latency_by_abort", """
        SELECT
            COALESCE(da.abort_reason, 'completed')  AS outcome,
            COUNT(*)                                AS count,
            ROUND(AVG(da.delay_ms), 0)              AS avg_latency_ms
        FROM delay_abort_logs da
        JOIN decision_logs d ON d.signal_id = da.signal_id
        WHERE da.delay_ms IS NOT NULL
          AND d.prompt_version = 'prompt_v5'
        GROUP BY da.abort_reason
        ORDER BY count DESC
    """)
    results["latency"]["breakdown_by_outcome"] = [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # 9. GROUND TRUTH ACCURACY  (live cycles only, 5-min correctness)
    # ------------------------------------------------------------------ #
    rows = run(c, "ground_truth_accuracy", """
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
          AND d.prompt_version = 'prompt_v5'
        GROUP BY d.side
        ORDER BY d.side
    """)
    results["ground_truth_accuracy"] = [dict(r) for r in rows]

    rows = run(c, "unevaluated_live_signals", """
        SELECT COUNT(*) AS unevaluated_count
        FROM decision_logs d
        WHERE d.is_warmup = 0
          AND d.prompt_version = 'prompt_v5'
          AND NOT EXISTS (
              SELECT 1 FROM ground_truth_logs g WHERE g.signal_id = d.signal_id
          )
    """)
    results["unevaluated_live_signals"] = dict(rows[0])["unevaluated_count"]

    # 10. WRONG BUY REASONS (Isolate LLM logic failures)
    rows = run(c, "wrong_buy_reasons", """
        SELECT d.decision_reason, g.realized_pnl
        FROM decision_logs d
        JOIN ground_truth_logs g ON g.signal_id = d.signal_id
        WHERE d.prompt_version = 'prompt_v5'
          AND d.side = 'BUY'
          AND g.is_profitable = 0
        ORDER BY g.realized_pnl ASC
        LIMIT 10
    """)
    results["wrong_buy_reasons"] = [{"reason": dict(r)["decision_reason"], "pnl": dict(r)["realized_pnl"]} for r in rows]

    conn.close()

    with open(OUT_PATH, "w") as f:
        json.dump(results, f, indent=2, default=str)  # default=str handles datetime

    _print_summary(results)
    print(f"\nFull results written to: {OUT_PATH}")


def _print_summary(r):
    print("\n" + "=" * 60)
    print("PHASE 16B — EXTRACTION SUMMARY")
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
        print(f"      AI={p['ai']:<5} BASE={p['baseline']:<5} → {p['count']} cycles")

    wd = r["warmup_detail"]
    print(f"\n[3] WARMUP DETAIL")
    print(f"    Warmup count : {wd['warmup_count']}")
    print(f"    Warmup window: {wd['warmup_first']} → {wd['warmup_last']}")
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

    wb = r.get("wrong_buy_reasons", [])
    print(f"\n[9] WRONG BUY REASONS (Sample of up to 10)")
    if not wb:
        print("    None! (Or no BUYs generated)")
    for i, row in enumerate(wb):
        print(f"    {i+1}. [PnL: {row['pnl']}%] {row['reason']}")

if __name__ == "__main__":
    extract()
