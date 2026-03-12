import time
import requests
import sqlite3
import logging
from collections import Counter, defaultdict

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("Phase13Extended")

CADENCE_SEC = 5.0
CYCLES = 100

def main():
    print(f"--- INIT EXTENDED PHASE 13 LLM SHADOW RUN ({CYCLES} CYCLES) ---")
    requests.post('http://127.0.0.1:8000/api/v1/dashboard/kill-switch/toggle?enable=true')
    
    decisions = []
    baselines = []
    confidences_by_type = defaultdict(list)
    reasons = []
    
    for i in range(CYCLES):
        logger.info(f"\n--- Cycle {i+1}/{CYCLES} ---")
        cycle_start = time.time()
        
        try:
             res = requests.post('http://127.0.0.1:8000/api/v1/execution/evaluate', 
                                json={'side': 'BUY', 'quantity': 0.01, 'confidence': 85.0, 'hypothesis': 'Extended Behavioral Validation'},
                                timeout=20)
             if res.status_code != 200:
                 logger.error(f"HTTP Error: {res.status_code} {res.text}")
                 time.sleep(CADENCE_SEC)
                 continue
                 
             data = res.json()
             signal_id = data.get('signal_id')
             
             if not signal_id:
                 signal_id = data.get('failure', {}).get('signal_id')
                 
             if not signal_id:
                 logger.error(f"Failed to get signal_id: {data}")
                 time.sleep(CADENCE_SEC)
                 continue
                 
             time.sleep(0.5) # Flush db
             
             conn = sqlite3.connect('C:/Programming/Trading-bot/backend/trading_lab.db')
             conn.row_factory = sqlite3.Row
             c = conn.cursor()
             
             ai_dec = c.execute('SELECT side, confidence_score, decision_reason FROM decision_logs WHERE signal_id = ?', (signal_id,)).fetchone()
             base = c.execute('SELECT decision FROM baseline_reference_logs WHERE signal_id = ?', (signal_id,)).fetchone()
             
             if ai_dec and base:
                 side = ai_dec['side']
                 conf = ai_dec['confidence_score']
                 reason = ai_dec['decision_reason']
                 b_dec = base['decision']
                 
                 logger.info(f"AI: {side} ({conf}%) | Baseline: {b_dec}")
                 
                 decisions.append(side)
                 baselines.append(b_dec)
                 confidences_by_type[side].append(conf)
                 reasons.append(reason)
             else:
                 logger.info("Missing DB records for signal.")
                 
             conn.close()
             
        except Exception as e:
             logger.error(f"Error: {e}")
             
        elapsed = time.time() - cycle_start
        if elapsed < CADENCE_SEC:
             time.sleep(CADENCE_SEC - elapsed)

    print("\n=======================================")
    print("  PHASE 13 EXTENDED BEHAVIORAL REPORT  ")
    print("=======================================")
    print(f"Total Evaluated: {len(decisions)}")
    
    dist = Counter(decisions)
    print("\n1. Decision Distribution:")
    for d in ['BUY', 'SELL', 'HOLD']:
        print(f"   {d}: {dist.get(d, 0)}")
        
    divergence = sum(1 for a, b in zip(decisions, baselines) if a != b)
    div_pct = (divergence/len(decisions))*100 if decisions else 0.0
    print(f"\n2. Baseline Divergence: {divergence}/{len(decisions)} ({div_pct:.1f}%)")
    
    print("\n3. Average Confidence by Decision:")
    for d in ['BUY', 'SELL', 'HOLD']:
        if confidences_by_type[d]:
            avg_c = sum(confidences_by_type[d]) / len(confidences_by_type[d])
            print(f"   {d}: {avg_c:.1f}% (across {len(confidences_by_type[d])} decisions)")
        else:
            print(f"   {d}: N/A")
            
    freq = Counter(reasons)
    print("\n4. Repeated Reason Frequency:")
    for r, count in freq.most_common(5):
        print(f"   [{count}x] {r}")
        
    print("\n5. 10 Representative Raw Reasons:")
    unique_reasons = list(freq.keys())
    for i, r in enumerate(unique_reasons[:10]):
        print(f"   - {r}")
        
    print("=======================================\n")

if __name__ == "__main__":
    main()
