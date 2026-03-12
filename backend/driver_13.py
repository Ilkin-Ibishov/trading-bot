import time
import requests
import json
import sqlite3
import logging
from collections import Counter

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("Phase13")

CADENCE_SEC = 5.0
CYCLES = 10

def main():
    print(f"--- INIT PHASE 13 LLM SHADOW RUN ({CYCLES} CYCLES) ---")
    requests.post('http://127.0.0.1:8000/api/v1/dashboard/kill-switch/toggle?enable=true')
    
    decisions = []
    confidences = []
    baselines = []
    
    for i in range(CYCLES):
        logger.info(f"\n--- Cycle {i+1}/{CYCLES} ---")
        cycle_start = time.time()
        
        try:
             res = requests.post('http://127.0.0.1:8000/api/v1/execution/evaluate', 
                                json={'side': 'BUY', 'quantity': 0.01, 'confidence': 85.0, 'hypothesis': 'Phase 13 JSON Output Validation'},
                                timeout=8)
             data = res.json()
             signal_id = data.get('signal_id')
             
             if not signal_id:
                 signal_id = data.get('failure', {}).get('signal_id')
                 
             if not signal_id:
                 logger.error(f"Failed to get signal_id: {data}")
                 continue
                 
             time.sleep(0.5) # Flush db
             
             conn = sqlite3.connect('C:/Programming/Trading-bot/backend/trading_lab.db')
             conn.row_factory = sqlite3.Row
             c = conn.cursor()
             
             ai_dec = c.execute('SELECT side, confidence_score, decision_reason FROM decision_logs WHERE signal_id = ?', (signal_id,)).fetchone()
             base = c.execute('SELECT decision FROM baseline_reference_logs WHERE signal_id = ?', (signal_id,)).fetchone()
             prompt = c.execute('SELECT raw_model_output FROM prompt_traceability_logs WHERE signal_id = ?', (signal_id,)).fetchone()
             
             if ai_dec and base:
                 logger.info(f"AI: {ai_dec['side']} ({ai_dec['confidence_score']}%) | Baseline: {base['decision']}")
                 logger.info(f"AI Reason: {ai_dec['decision_reason']}")
                 if prompt:
                     logger.info(f"Raw Output: {prompt['raw_model_output'].strip()}")
                     
                 decisions.append(ai_dec['side'])
                 confidences.append(ai_dec['confidence_score'])
                 baselines.append(base['decision'])
             else:
                 logger.info("Missing DB records for signal.")
                 
             conn.close()
             
        except Exception as e:
             logger.error(f"Error: {e}")
             
        elapsed = time.time() - cycle_start
        if elapsed < CADENCE_SEC:
             time.sleep(CADENCE_SEC - elapsed)

    print("\n=======================================")
    print("      PHASE 13 LLM OBSERVATION         ")
    print("=======================================")
    print(f"Total Evaluated: {len(decisions)}")
    print(f"AI Decisions: {Counter(decisions)}")
    print(f"Baseline Decisions: {Counter(baselines)}")
    
    divergence = sum(1 for a, b in zip(decisions, baselines) if a != b)
    print(f"AI vs Baseline Divergence: {divergence}/{len(decisions)} ({(divergence/len(decisions))*100 if decisions else 0:.1f}%)")
    
    if confidences:
        print(f"Avg Confidence: {sum(confidences)/len(confidences):.1f}%")
        
    print("=======================================\n")

if __name__ == "__main__":
    main()
