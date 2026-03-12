import time
import requests
import json
import logging

logging.basicConfig(level=logging.INFO, format="%(message)s")

BASE_URL = "http://localhost:8000/api/v1"

def main():
    logging.info("--- INIT EXTENDED LIVE HYBRID RUN (100 CYCLES) ---")
    
    # Enable Shadow Mode explicitly
    try:
        res = requests.post(f"{BASE_URL}/dashboard/kill-switch/toggle", params={"enable": True})
        if res.json().get("kill_switch_active") is not True:
            logging.error("Failed to enable shadow mode. Aborting.")
            return
    except Exception as e:
        logging.error(f"Kill switch toggle failed: {e}")
        return

    # Warmup Backend MDM
    try:
        requests.post(f"{BASE_URL}/api/debug/mdm/init", timeout=5.0)
    except:
        pass # We'll build this route if missing, or it auto-warms on first eval

    total_cycles = 100
    for i in range(1, total_cycles + 1):
        payload = {
            "side": "BUY",
            "quantity": 0.001,
            "hypothesis": f"Phase 15 Canonical Verification Cycle {i}"
        }
        
        logging.info(f"\n--- Cycle {i}/{total_cycles} ---")
        try:
            # We don't inject any mock data. The backend derives it from mdm.get_features() natively.
            resp = requests.post(f"{BASE_URL}/execution/evaluate", json=payload, timeout=20.0)
            
            if resp.status_code == 200:
                data = resp.json()
                logging.info(f"Cycle SUCCESS: {json.dumps(data, indent=2)}")
            else:
                logging.error(f"Cycle FAILED ({resp.status_code}): {resp.text}")
                
        except requests.exceptions.ReadTimeout:
             logging.error(f"Cycle TIMED OUT (likely LLM stall)")
        except Exception as e:
             logging.error(f"Cycle CRASHED: {e}")
             
        if i < total_cycles:
            time.sleep(5.0)
            
    logging.info("\n[Phase 15 Verification Complete.]")

if __name__ == "__main__":
    main()
