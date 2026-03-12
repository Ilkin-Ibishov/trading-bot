export const API_BASE = 'http://localhost:8000/api/v1';

export const fetcher = (url: string) => fetch(`${API_BASE}${url}`).then(res => res.json());

export const toggleKillSwitchAPI = async (enable: boolean) => {
    const res = await fetch(`${API_BASE}/dashboard/kill-switch/toggle?enable=${enable}`, {
        method: 'POST'
    });
    return res.json();
};

export const evaluateSignalAPI = async (side: string, quantity: number, confidence: number = 75, hypothesis: string = "Dummy hypothesis testing continuation") => {
    const res = await fetch(`${API_BASE}/execution/evaluate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ side, quantity, confidence, hypothesis })
    });
    return res.json();
}

export const getWeeklyEvalAPI = async () => {
    const res = await fetch(`${API_BASE}/dashboard/weekly-eval`);
    return res.json();
}
