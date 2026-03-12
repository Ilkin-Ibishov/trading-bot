"use client";

import { useEffect, useState } from "react";
import useSWR from "swr";
import { fetcher, toggleKillSwitchAPI, evaluateSignalAPI, getWeeklyEvalAPI } from "@/lib/api";
import { useDashboardStore } from "@/lib/store";
import { ShieldAlert, ShieldCheck, Activity, BarChart3, DatabaseZap, ListFilter } from "lucide-react";

export default function Home() {
  const { setSystemStatus, killSwitchActive, executionState, btcPrice, position } = useDashboardStore();
  const [logs, setLogs] = useState<any[]>([]);

  // Poll system status every 2 seconds
  const { data: statusData } = useSWR("/dashboard/status", fetcher, { refreshInterval: 2000 });
  const { data: weeklyEval } = useSWR("/dashboard/weekly-eval", getWeeklyEvalAPI, { refreshInterval: 5000 });

  useEffect(() => {
    if (statusData) {
      setSystemStatus(statusData);
    }
  }, [statusData, setSystemStatus]);

  const handleToggleKillSwitch = async () => {
    const newState = !killSwitchActive;
    await toggleKillSwitchAPI(newState);
    // SWR will catch up on the next tick
  };

  const handleManualEval = async (side: string) => {
    setLogs(prev => [...prev, { time: new Date().toISOString(), message: `Generating ${side} evaluation intent...` }]);
    try {
      const result = await evaluateSignalAPI(side, 1.0, 85.0);
      setLogs(prev => [...prev, { time: new Date().toISOString(), message: JSON.stringify(result) }]);
    } catch (e: any) {
      setLogs(prev => [...prev, { time: new Date().toISOString(), message: `Error: ${e.message}` }]);
    }
  };

  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 p-8 font-mono">
      <header className="flex justify-between items-center border-b border-slate-800 pb-6 mb-8">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <Activity className="text-indigo-500" />
            AI Evaluation Laboratory <span className="text-xs ml-2 bg-slate-800 px-2 py-1 rounded text-slate-400">Phase 1 MVP</span>
          </h1>
          <p className="text-slate-400 text-sm mt-1">Determinism & Observability Console</p>
        </div>

        {/* Global Kill Switch Toggle */}
        <div className="flex items-center gap-4 bg-slate-900 border border-slate-800 p-3 rounded-lg">
          <div className="flex flex-col items-end">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Global Execution</span>
            <span className={killSwitchActive ? "text-amber-500 font-bold" : "text-emerald-500 font-bold"}>
              {killSwitchActive ? "SHADOW MODE (DISABLED)" : "LIVE EXECUTION (ENABLED)"}
            </span>
          </div>
          <button
            onClick={handleToggleKillSwitch}
            className={`p-3 rounded-full transition-all ${killSwitchActive ? 'bg-amber-500/20 text-amber-500 hover:bg-amber-500/30' : 'bg-emerald-500/20 text-emerald-500 hover:bg-emerald-500/30'}`}
          >
            {killSwitchActive ? <ShieldAlert size={28} /> : <ShieldCheck size={28} />}
          </button>
        </div>
      </header>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
        {/* State KPI */}
        <div className="bg-slate-900 border border-slate-800 rounded-lg p-6">
          <h2 className="text-slate-500 text-sm uppercase tracking-wider mb-2 flex items-center gap-2">
            <DatabaseZap size={16} /> Canonical Execution State
          </h2>
          <div className="text-3xl font-bold font-sans">
            <span className={executionState === 'IDLE' ? 'text-slate-300' : 'text-indigo-400 animate-pulse'}>
              {executionState || 'UNKNOWN'}
            </span>
          </div>
        </div>

        {/* Price KPI */}
        <div className="bg-slate-900 border border-slate-800 rounded-lg p-6">
          <h2 className="text-slate-500 text-sm uppercase tracking-wider mb-2 flex items-center gap-2">
            <BarChart3 size={16} /> BTCUSDT Mark Price
          </h2>
          <div className="text-3xl font-bold font-sans">
            ${btcPrice ? btcPrice.toFixed(2) : '---'}
          </div>
        </div>

        {/* Position KPI */}
        <div className="bg-slate-900 border border-slate-800 rounded-lg p-6">
          <h2 className="text-slate-500 text-sm uppercase tracking-wider mb-2">Position State Truth</h2>
          {position && position.position_amount !== 0 ? (
            <div className="flex flex-col">
              <span className={`text-2xl font-bold font-sans ${position.position_amount > 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                {position.position_amount > 0 ? 'LONG' : 'SHORT'} {Math.abs(position.position_amount)} BTC
              </span>
              <span className="text-sm text-slate-400">Entry: ${position.entry_price}</span>
              <span className={`text-sm ${position.unrealized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                uPnL: ${position.unrealized_pnl}
              </span>
            </div>
          ) : (
            <div className="text-2xl font-bold font-sans text-slate-500">FLAT (0.0)</div>
          )}
        </div>
      </div>

      {/* Experiment Engine Weekly Evaluation */}
      <div className="bg-slate-900 border border-slate-800 rounded-lg p-6 mb-8">
        <h2 className="text-slate-500 text-sm uppercase tracking-wider mb-4 border-b border-slate-800 pb-2 flex justify-between">
          <span className="flex items-center gap-2"><ListFilter size={16} /> Experiment Engine Evaluation (experiment_v1)</span>
          <span className="text-indigo-400 font-bold">Samples: {weeklyEval?.total_signals_tracked || 0}</span>
        </h2>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <div>
            <p className="text-slate-400 text-xs mb-1">AI Win Rate (vs Baseline)</p>
            <p className="text-2xl font-bold">{weeklyEval?.win_rate_percent || 0}%</p>
          </div>

          <div>
            <p className="text-slate-400 text-xs mb-1">Abort Distribution Tracker</p>
            <div className="text-sm font-mono mt-2">
              {weeklyEval?.aborts_distribution && Object.keys(weeklyEval.aborts_distribution).length > 0 ? (
                Object.entries(weeklyEval.aborts_distribution).map(([reason, count]) => (
                  <div key={reason} className="flex justify-between border-b border-slate-800/50 py-1">
                    <span className="text-rose-400">{reason}</span>
                    <span>{String(count)}</span>
                  </div>
                ))
              ) : (
                <span className="text-slate-600">No aborts recorded.</span>
              )}
            </div>
          </div>

          <div>
            <p className="text-slate-400 text-xs mb-1">Confidence Bucket Distribution</p>
            <div className="text-sm font-mono mt-2">
              {weeklyEval?.confidence_distribution && Object.keys(weeklyEval.confidence_distribution).length > 0 ? (
                Object.entries(weeklyEval.confidence_distribution).map(([bucket, count]) => (
                  <div key={bucket} className="flex justify-between border-b border-slate-800/50 py-1">
                    <span className="text-indigo-400">{bucket}</span>
                    <span>{String(count)}</span>
                  </div>
                ))
              ) : (
                <span className="text-slate-600">No confidence data.</span>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
        {/* Manual Genesis Triggers */}
        <div className="bg-slate-900 border border-slate-800 rounded-lg overflow-hidden flex flex-col">
          <div className="bg-slate-800/50 p-4 border-b border-slate-800">
            <h3 className="font-semibold text-slate-300">Phase 1 Evaluation Genesis (Test Harness)</h3>
            <p className="text-xs text-slate-500">Generates identical intent payload as the incoming AI Service</p>
          </div>
          <div className="p-6 flex gap-4 border-b border-slate-800">
            <button
              onClick={() => handleManualEval("BUY")}
              disabled={executionState !== 'IDLE'}
              className="flex-1 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 disabled:cursor-not-allowed text-white font-bold py-3 px-4 rounded transition-colors"
            >
              Generate AI BUY Intent
            </button>
            <button
              onClick={() => handleManualEval("SELL")}
              disabled={executionState !== 'IDLE'}
              className="flex-1 bg-rose-600 hover:bg-rose-500 disabled:opacity-50 disabled:cursor-not-allowed text-white font-bold py-3 px-4 rounded transition-colors"
            >
              Generate AI SELL Intent
            </button>
          </div>
          {/* Disclaimer */}
          <div className="p-4 bg-slate-900/50 text-xs text-slate-500 leading-relaxed">
            <strong>Note:</strong> Pressing these buttons bypasses actual AI model generation time, directly injecting a `SignalIntent` struct into the Evaluation Pipeline. The system will branch deterministically: Logging $\rightarrow$ Baseline $\rightarrow$ Execution Lock $\rightarrow$ Risk Guard $\rightarrow$ Exchange Adapter $\rightarrow$ Position Verifier.
          </div>
        </div>

        {/* Traceability Log View */}
        <div className="bg-black border border-slate-800 rounded-lg overflow-hidden flex flex-col h-96">
          <div className="bg-slate-800/50 p-4 border-b border-slate-800 flex justify-between items-center">
            <h3 className="font-semibold text-slate-300">Live Traceability Stream</h3>
            <button onClick={() => setLogs([])} className="text-xs text-slate-500 hover:text-slate-300">Clear</button>
          </div>
          <div className="p-4 overflow-y-auto flex-1 font-mono text-xs">
            {logs.length === 0 ? (
              <p className="text-slate-600 italic">Waiting for signal trace...</p>
            ) : (
              logs.map((log, i) => (
                <div key={i} className="mb-2 pb-2 border-b border-slate-800/50 break-words">
                  <span className="text-slate-500">[{log.time.split('T')[1].slice(0, 12)}]</span>
                  <span className="ml-2 text-indigo-300">{log.message}</span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </main>
  );
}
