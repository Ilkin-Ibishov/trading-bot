# Experiment Change Log

*Product Principle: No logic changes should happen impulsively. Every rule change must reference prior evidence.*

Format for every change:
- **Date / Experiment Version:** 
- **What Changed:**
- **Why It Changed:**
- **Expected Improvement:**

---

### [2026-03-05] `experiment_v1`
- **What Changed:** Initial system baseline established. Hardcoded 2x leverage, Dummy AI logic generation.
- **Why It Changed:** To establish a controlled, stable Phase 1 execution tracking pipeline avoiding early feature bloat.
- **Expected Improvement:** 100% stable semantic tracking across the 6 logging layers before real models are connected.

---

### [2026-03-08] `prompt_v4` — Pre-Phase-16A corrections
- **What Changed:**
  1. Closed-candle gate: `MarketDataState.attempt_append_candle` now rejects candles where `is_closed=False`. `is_closed` stamped explicitly in `PublicExchangeClient.get_klines`.
  2. Warmup label: `is_warmup: bool` added to `MarketFeatures`, `SignalIntent`, and `DecisionLog`. Warmup-phase cycles are now distinguishable in all analytics queries.
  3. `GroundTruthEvaluator`: DB-polling daemon evaluates signal correctness at +5min horizon. Writes to `GroundTruthLog`. Fully decoupled from execution path.
  4. Prompt temporal alignment: added rule *"Your decision must target whether price is more likely to be higher, lower, or unchanged exactly 5 minutes from now."* to align model evaluation horizon with GroundTruth measurement window. Version bumped to `prompt_v4`.
- **Why It Changed:** Risk 1 (warmup contamination), Risk 2 (unclosed-candle feature noise), methodological inconsistency between LLM horizon and correctness measurement window.
- **Expected Improvement:** Cleaner feature inputs, labeled warmup cycles, measurable signal correctness at 5-minute horizon with temporally-aligned model reasoning.
