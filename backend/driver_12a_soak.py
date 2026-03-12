import time
import requests
import json
import statistics
import logging
import psutil
from datetime import datetime

# Setup Logger
logger = logging.getLogger("Driver30Min")
logger.setLevel(logging.INFO)
fh = logging.FileHandler("driver_soak_heartbeat.log")
formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
fh.setFormatter(formatter)
logger.addHandler(fh)

CADENCE_SEC = 5.0
RUN_DURATION_SEC = 1800  # 30 minutes

def get_backend_process():
    for p in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            cmd = ' '.join(p.info.get('cmdline') or [])
            if 'uvicorn' in cmd and 'main:app' in cmd:
                return psutil.Process(p.info['pid'])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return None

def calculate_slope(y_values):
    if len(y_values) < 2: return 0.0
    x = list(range(len(y_values)))
    n = len(x)
    sum_x = sum(x)
    sum_y = sum(y_values)
    sum_xy = sum(i*j for i,j in zip(x,y_values))
    sum_xx = sum(i*i for i in x)
    denominator = n * sum_xx - sum_x**2
    if denominator == 0: return 0.0
    return (n * sum_xy - sum_x * sum_y) / denominator

def main():
    print(f"--- STARTING 30-MINUTE OBSERVATIONAL RUN ({RUN_DURATION_SEC}s) ---")
    requests.post('http://127.0.0.1:8000/api/v1/dashboard/kill-switch/toggle?enable=true')
    
    backend_proc = get_backend_process()

    metrics = {
        "cycle_durations": [],
        "skipped_cycles": 0,
        "failed_cycles": 0,
        "completed_cycles": 0,
        "status_timeouts": 0,
        "memories_mb": []
    }
    
    driver_start = time.time()
    cycle_count = 0
    
    while True:
        cycle_start = time.time()
        if (cycle_start - driver_start) > RUN_DURATION_SEC:
            break
            
        cycle_count += 1
        anomaly = False
        
        # Prevent output spam, just logging to file
        logger.info(f"cycle_started | #{cycle_count}")
        
        try:
            status_res = requests.get('http://127.0.0.1:8000/api/v1/dashboard/status', timeout=2)
            if status_res.status_code != 200:
                metrics["failed_cycles"] += 1
                anomaly = True
                logger.error("cycle_failed | dashboard/status non-200")
        except requests.exceptions.Timeout:
            metrics["status_timeouts"] += 1
            metrics["skipped_cycles"] += 1
            anomaly = True
            logger.warning("cycle_skipped | dashboard/status timeout")
        except Exception as e:
            metrics["failed_cycles"] += 1
            anomaly = True
            logger.error(f"cycle_failed | {e}")
            
        if anomaly:
            time.sleep(max(0, CADENCE_SEC - (time.time() - cycle_start)))
            continue
            
        try:
             side = "BUY" if cycle_count % 2 == 1 else "SELL"
             res = requests.post('http://127.0.0.1:8000/api/v1/execution/evaluate', 
                                json={'side': side, 'quantity': 0.01, 'confidence': 85.0, 'hypothesis': 'Phase 12 30-Min Run'},
                                timeout=4)
             res.raise_for_status()
             
             eval_dur = time.time() - cycle_start
             metrics["cycle_durations"].append(eval_dur)
             metrics["completed_cycles"] += 1
             
             if backend_proc:
                 mem_mb = backend_proc.memory_info().rss / (1024 * 1024)
                 metrics["memories_mb"].append(mem_mb)
                 
             logger.info("cycle_completed")
                 
        except requests.exceptions.Timeout:
             metrics["skipped_cycles"] += 1
             logger.warning("cycle_skipped | execution/evaluate timeout")
        except Exception as e:
             metrics["failed_cycles"] += 1
             logger.error(f"cycle_failed | {e}")
             
        loop_dur = time.time() - cycle_start
        sleep_time = CADENCE_SEC - loop_dur
        if sleep_time > 0:
             time.sleep(sleep_time)
        else:
             metrics["skipped_cycles"] += 1
             logger.warning(f"cycle_skipped | loop duration {loop_dur} exceeded CADENCE")

    print("\n=======================================")
    print("      OPERATIONAL SUMMARY (30 MIN)     ")
    print("=======================================")
    print(f"* total cycles: {cycle_count}")
    print(f"* failed cycles: {metrics['failed_cycles']}")
    print(f"* skipped cycles: {metrics['skipped_cycles']}")
    print(f"* status timeout count: {metrics['status_timeouts']}")
    
    if metrics["cycle_durations"]:
        avg_lat = statistics.mean(metrics["cycle_durations"])
        max_lat = max(metrics["cycle_durations"])
        lat_slope = calculate_slope(metrics["cycle_durations"])
        
        print(f"* avg latency: {avg_lat*1000:.2f}ms")
        print(f"* max latency: {max_lat*1000:.2f}ms")
        print(f"* SQLite latency slope: {lat_slope*1000:.4f}ms per cycle")
        print(f"* Latency drifted upward: {'YES' if lat_slope > 0.5 else 'NO'}")
        
    if metrics["memories_mb"]:
        mem_start = metrics["memories_mb"][0]
        mem_end = metrics["memories_mb"][-1]
        mem_delta = mem_end - mem_start
        mem_slope = calculate_slope(metrics["memories_mb"])
        print(f"* memory delta: {mem_delta:+.2f}MB")
        print(f"* Memory drifted upward: {'YES' if mem_slope > 0.01 else 'NO'}")
        
    print("=======================================\n")

if __name__ == "__main__":
    main()
