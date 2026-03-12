import sys
import os
import requests
import time
import json
import statistics

sys.path.append(os.path.abspath('C:/Programming/Trading-bot'))
from backend.modules.trade_execution.tem import TradeExecutionService

def run_throughput_test(iterations=5):
    print(f'--- INIT CONTINUOUS THROUGHPUT TEST: {iterations} CYCLES ---')
    tem = TradeExecutionService()
    
    # 0. Ensure FLAT
    try:
        tem.force_close_position("BTCUSDT", "cleanup_pre_test")
    except:
        pass
        
    # 1. Disable Kill Switch
    print('-- Disabling Kill Switch --')
    requests.post('http://127.0.0.1:8000/api/v1/dashboard/kill-switch/toggle?enable=false')
    time.sleep(1)
    
    durations = []
    first_poll_hits = 0
    fallbacks = 0
    
    for i in range(iterations):
        print(f'\n--- Cycle {i+1} ---')
        
        # BUY
        start = time.time()
        res = requests.post('http://127.0.0.1:8000/api/v1/execution/evaluate', json={'side': 'BUY', 'quantity': 0.01, 'confidence': 80.0, 'hypothesis': f'Throughput Iteration {i+1}'})
        end = time.time()
        
        if res.status_code != 200:
            print(f"API Error: {res.text}")
            
        buy_dur = end - start
        durations.append(buy_dur)
        
        if buy_dur < 1.5:
            first_poll_hits += 1
            print(f'BUY {i+1} Duration: {buy_dur*1000:.2f}ms [FIRST POLL HIT]')
        else:
            fallbacks += 1
            print(f'BUY {i+1} Duration: {buy_dur*1000:.2f}ms [FALLBACK SLEEP]')
            
        time.sleep(1) # Pacing between buy and close
        
        # CLOSE
        start = time.time()
        try:
            tem.force_close_position("BTCUSDT", f"close_cycle_{i+1}")
            end = time.time()
            close_dur = end - start
            durations.append(close_dur)
            
            if close_dur < 1.5:
                first_poll_hits += 1
                print(f'CLOSE {i+1} Duration: {close_dur*1000:.2f}ms [FIRST POLL HIT]')
            else:
                fallbacks += 1
                print(f'CLOSE {i+1} Duration: {close_dur*1000:.2f}ms [FALLBACK SLEEP]')
        except Exception as e:
            print(f"CLOSE {i+1} Failed: {e}")
            
        time.sleep(1) # Pacing before next cycle
        
    print('\n--- ENABLING KILL SWITCH ---')
    requests.post('http://127.0.0.1:8000/api/v1/dashboard/kill-switch/toggle?enable=true')

    avg_dur = statistics.mean(durations)
    max_dur = max(durations)
    total_actions = iterations * 2
    
    print('\n=======================================')
    print('       THROUGHPUT TEST RESULTS         ')
    print('=======================================')
    print(f'Total Cycles Evaluated : {iterations} (BUY) + {iterations} (CLOSE) = {total_actions} actions')
    print(f'Average Cycle Duration : {avg_dur*1000:.2f}ms')
    print(f'Max Cycle Duration     : {max_dur*1000:.2f}ms')
    print(f'First-Poll Hit Rate    : {(first_poll_hits/total_actions)*100:.2f}% ({first_poll_hits}/{total_actions})')
    print(f'Fallback Sleep Freq.   : {(fallbacks/total_actions)*100:.2f}% ({fallbacks}/{total_actions})')
    print('=======================================')

if __name__ == "__main__":
    run_throughput_test(5)
