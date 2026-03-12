import time
import requests
import json
import statistics
import logging
import psutil
from datetime import datetime

# Setup Heartbeat Logger
logger = logging.getLogger("Driver12A")
logger.setLevel(logging.INFO)
fh = logging.FileHandler("driver_heartbeat.log")
formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
fh.setFormatter(formatter)
logger.addHandler(fh)
sh = logging.StreamHandler()
sh.setFormatter(formatter)
logger.addHandler(sh)

CADENCE_SEC = 5.0
RUN_DURATION_SEC = 120  # 2 minutes for the small initial verification

def get_backend_process():
    """Finds the Uvicorn running main:app to track exact memory usage"""
    for p in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            cmd = ' '.join(p.info.get('cmdline') or [])
            if 'uvicorn' in cmd and 'main:app' in cmd:
                return psutil.Process(p.info['pid'])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return None

def main():
    print(f"--- STARTING PHASE 12A DRIVER (Duration: {RUN_DURATION_SEC}s) ---")
    
    # 1. Enforce Shadow Mode First
    try:
        requests.post('http://127.0.0.1:8000/api/v1/dashboard/kill-switch/toggle?enable=true')
        logger.info("[INIT] Global Kill Switch ENABLED for Shadow operations.")
    except Exception as e:
        logger.error(f"[INIT FAIL] Could not reach API: {e}")
        return

    backend_proc = get_backend_process()
    if backend_proc:
        logger.info(f"[INIT] Monitoring Uvicorn backend process (PID: {backend_proc.pid})")
    else:
        logger.warning("[INIT] Could not find Uvicorn process. Memory tracking may be restricted.")

    metrics = {
        "cycle_durations": [],
        "intervals": [],
        "skipped_cycles": 0,
        "failed_cycles": 0,
        "completed_cycles": 0,
        "lock_anomalies": 0,
        "memories_mb": []
    }
    
    driver_start = time.time()
    last_cycle_start = driver_start
    cycle_count = 0
    
    while True:
        cycle_start = time.time()
        elapsed = cycle_start - driver_start
        
        if elapsed > RUN_DURATION_SEC:
            break
            
        cycle_count += 1
        
        interval = cycle_start - last_cycle_start
        if metrics["completed_cycles"] > 0:
            metrics["intervals"].append(interval)
            
        last_cycle_start = cycle_start
        
        # 1. Lock Anomaly Check
        anomaly = False
        try:
            status_res = requests.get('http://127.0.0.1:8000/api/v1/dashboard/status', timeout=2)
            state = status_res.json().get('execution_state', 'UNKNOWN')
            if state != 'IDLE':
                metrics["lock_anomalies"] += 1
                logger.warning(f"cycle_skipped | Lock Anomaly Detected | State: {state}")
                metrics["skipped_cycles"] += 1
                anomaly = True
        except Exception as e:
            logger.error(f"cycle_failed | Status Check Error: {e}")
            metrics["failed_cycles"] += 1
            anomaly = True
            
        if anomaly:
            # Maintain cadence despite skip
            time.sleep(max(0, CADENCE_SEC - (time.time() - cycle_start)))
            continue
            
        logger.info(f"cycle_started | #{cycle_count}")
        
        # 2. Trigger Evaluation
        try:
             # Using alternate sides to test logic flow evenly
             side = "BUY" if cycle_count % 2 == 1 else "SELL"
             res = requests.post('http://127.0.0.1:8000/api/v1/execution/evaluate', 
                                json={'side': side, 'quantity': 0.01, 'confidence': 85.0, 'hypothesis': 'Phase 12A Auto-Driver'},
                                timeout=4)
             res.raise_for_status()
             
             eval_duration = time.time() - cycle_start
             metrics["cycle_durations"].append(eval_duration)
             metrics["completed_cycles"] += 1
             
             # Track backend memory
             mem_mb = 0
             if backend_proc:
                 mem_mb = backend_proc.memory_info().rss / (1024 * 1024)
                 metrics["memories_mb"].append(mem_mb)
                 
             logger.info(f"cycle_completed | SQLite/Logic Latency: {eval_duration*1000:.2f}ms | API Mem: {mem_mb:.2f}MB")
             
        except Exception as e:
             logger.error(f"cycle_failed | Execution Request Error: {e}")
             metrics["failed_cycles"] += 1
             
        # 3. Pacing / Interval Management
        loop_duration = time.time() - cycle_start
        sleep_time = CADENCE_SEC - loop_duration
        
        if sleep_time > 0:
             time.sleep(sleep_time)
        else:
             logger.warning(f"cycle_skipped | Processing lag detected. Overlap prevented. Loop took {loop_duration:.2f}s > {CADENCE_SEC}s")
             metrics["skipped_cycles"] += 1

    # End Report
    print("\n=======================================")
    print("      PHASE 12A DRIVER RESULTS (2m)    ")
    print("=======================================")
    print(f"Total Cycles Completed : {metrics['completed_cycles']}")
    print(f"Total Cycles Skipped   : {metrics['skipped_cycles']}")
    print(f"Total Cycles Failed    : {metrics['failed_cycles']}")
    print(f"Total Lock Anomalies   : {metrics['lock_anomalies']}")
    print("---")
    
    if metrics["cycle_durations"]:
        print(f"API/SQLite Latency Avg : {statistics.mean(metrics['cycle_durations'])*1000:.2f}ms")
        print(f"API/SQLite Latency Max : {max(metrics['cycle_durations'])*1000:.2f}ms")
    
    if metrics["intervals"]:
        print(f"Interval Stability Avg   : {statistics.mean(metrics['intervals']):.4f}s")
        variance = (max(metrics['intervals']) - 5.0) * 1000
        print(f"Interval Drift (Max)   : +{variance:.2f}ms")
        
    if metrics["memories_mb"]:
        print("---")
        start_mem = metrics["memories_mb"][0]
        end_mem = metrics["memories_mb"][-1]
        print(f"Uvicorn Memory Start   : {start_mem:.2f}MB")
        print(f"Uvicorn Memory End     : {end_mem:.2f}MB")
        print(f"Memory Delta           : {end_mem - start_mem:+.2f}MB")
        
    print("=======================================\n")

if __name__ == "__main__":
    main()
