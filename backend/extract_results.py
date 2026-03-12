import sqlite3
import collections
import json

conn = sqlite3.connect('C:/Programming/Trading-bot/backend/trading_lab.db')
conn.row_factory = sqlite3.Row
c = conn.cursor()

rows = c.execute('''
    SELECT d.side, d.confidence_score, d.decision_reason, b.decision as base_decision 
    FROM decision_logs d 
    JOIN baseline_reference_logs b ON d.signal_id = b.signal_id 
    ORDER BY d.signal_time DESC LIMIT 100
''').fetchall()

decisions = [r['side'] for r in rows]
baselines = [r['base_decision'] for r in rows]
reasons = [r['decision_reason'] for r in rows]

# The prompt asks for "confidence": number. The LLM might return 0.8 or 80.
# Normalize to 0-100 scale for evaluation report.
confidences = []
for r in rows:
    c_val = r['confidence_score']
    if c_val <= 1.0:
        c_val = c_val * 100.0
    confidences.append((r['side'], c_val))

dist = dict(collections.Counter(decisions))
divergence = sum(1 for a, b in zip(decisions, baselines) if a != b)
freq = collections.Counter(reasons)
unique_reasons = list(freq.keys())[:10]

conf_by_side = collections.defaultdict(list)
for s, c_val in confidences: conf_by_side[s].append(c_val)

conf_avg = {}
for d in ['BUY', 'SELL', 'HOLD']:
    if conf_by_side[d]:
        conf_avg[d] = sum(conf_by_side[d]) / len(conf_by_side[d])

output = {
    "distribution": dist,
    "divergence": divergence,
    "divergence_pct": (divergence/100)*100,
    "conf_avg": conf_avg,
    "freq_top_5": dict(freq.most_common(5)),
    "reasons_sample": unique_reasons
}

with open("C:/Programming/Trading-bot/backend/results_json.json", "w", encoding="utf-8") as f:
    json.dump(output, f, indent=2)

conn.close()
