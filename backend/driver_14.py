import time
import requests
import sqlite3
import logging
import random
from collections import Counter, defaultdict

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("Phase14")

CADENCE_SEC = 5.0
CYCLES = 100

def generate_mock_market():
    return {
        'side': 'BUY',
        'quantity': 0.01,
        'confidence': 85.0,
        'hypothesis': 'Phase 14 Reasoning Diversity Evaluation',
        'regime': random.choice(["trend_up", "trend_down", "sideways", "volatile"]),
        'change_1m': round(random.uniform(-3.0, 3.0), 2),
        'change_5m': round(random.uniform(-10.0, 10.0), 2),
        'rsi': round(random.uniform(15.0, 85.0), 1),
        'ema_relation': random.choice(["Fast > Slow (Bullish)", "Fast < Slow (Bearish)", "Flat (Converging)"]),
        'volume_state': random.choice(["Low", "Average", "High", "Extreme Surge"])
    }

def main():
    print(f"--- INIT PHASE 14 LLM SHADOW RUN ({CYCLES} CYCLES) ---")
    requests.post('http://127.0.0.1:8000/api/v1/dashboard/kill-switch/toggle?enable=true')
    
    decisions = []
    baselines = []
    confidences_by_type = defaultdict(list)
    reasons = []
    
    for i in range(CYCLES):
        logger.info(f"\n--- Cycle {i+1}/{CYCLES} ---")
        cycle_start = time.time()
        
        try:
             payload = generate_mock_market()
             logger.info(f"Mock Data injected: RSI={payload['rsi']}, Vol={payload['volume_state']}, Regime={payload['regime']}")
             
             res = requests.post('http://127.0.0.1:8000/api/v1/execution/evaluate', 
                                json=payload, timeout=20)
                                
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

    print("\n[Phase 14 data collection complete. Extracting via json generator...]")

if __name__ == "__main__":
    main()
