import sqlite3
import json

def extract_phase_15_results():
    conn = sqlite3.connect('C:\\Programming\\Trading-bot\\backend\\trading_lab.db')
    c = conn.cursor()
    
    # We join decision_logs with baseline_reference_logs to compare decisions
    # We pull the JSON request payload from execution_position_logs to verify Features scaling
    query = """
    SELECT 
        d.signal_id, 
        d.decision_reason, 
        d.market_regime, 
        d.side as ai_decision,
        b.decision as baseline_decision
    FROM decision_logs d
    JOIN baseline_reference_logs b ON d.signal_id = b.signal_id
    ORDER BY d.created_at DESC
    LIMIT 20;
    """
    
    c.execute(query)
    results = c.fetchall()
    
    formatted = []
    for r in results:
        formatted.append({
            "signal_id": r[0],
            "ai_reason": r[1],
            "live_regime": r[2],
            "ai_decision": r[3],
            "baseline_decision": r[4]
        })
        
    with open('C:\\Programming\\Trading-bot\\backend\\phase15_results.json', 'w') as f:
        json.dump(formatted, f, indent=2)
        
    print(f"Extracted {len(formatted)} live validation cycles.")

if __name__ == "__main__":
    extract_phase_15_results()
