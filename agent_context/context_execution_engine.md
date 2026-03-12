# Module: Execution Engine

## Module Purpose
Safe, linear, strictly authorized progression of a generated `SignalIntent` into an Exchange Order, followed by explicit state verification.

## Owned Components
- `StrategyStateModule` (SSM) - Execution Mutex lock and basic lifecycle manager.
- `RiskGuardModule` (RGM) - Pre-trade safety validations.
- `TradeExecutionService` (TEM) - The SOLE execution authority.
- `SignedExchangeClient` & `PositionManagementModule` (PMM) - Authenticated exchange boundaries.
- Global Kill Switch (Shadow Mode toggler).

## Forbidden Responsibilities
- **Signal Generation**: Must never create intent, interpret technical indicators, or second-guess the AI's reason.
- **Market Data Storage**: Must not store prices or maintain rolling arrays.
- **Analytics Construction**: Must not aggregate weekly metrics or evaluate performance, only generate the raw event.
- **Lock Entanglement**: Execution lock (`SSM`) must never attempt to acquire or own market-data rolling state locks.

## Critical Invariants
- **Single Authority Mutex**: Only one signal can traverse the execution path at a time. Concurrency must be blocked by `SSM.acquire_lock`.
- **Default to UNCERTAIN**: If the exchange transport layer drops or order verification times out, the system must explicitly emit an `UNCERTAIN` state and halt, rather than assuming success or failure.
- **Fixed Parameters**: Leverage and trading pairs are fixed globally. No dynamic leverage shifting is allowed.
- **Kill Switch Finality**: If Shadow Mode is active, order execution must be aborted deterministically without touching external Binance networks.
- **Position Truth**: Position state is confirmed true *only* through `PMM.positionRisk` verification, never by assuming an order placement succeeded.
- **Shadow Log Parity**: Shadow Mode execution must still produce a complete, 1:1 signal traceability log as if it were a live run.

## Active Risks
- **Stale Locks**: A crash during an active execution block failing to release the lock, preventing future cycles (partially guarded by the 45s override).
- **Silent Exchange Changes**: Binance updating error code mappings (e.g., Margin limits), causing unparseable business failures.
- **Sync Drift**: Local position state decoupling from Binance true position state due to missed or failed HTTP 5xx REST polling errors during order verification.
- **LLM Lock Occupancy**: Slow LLM generation responses stretching cycle time, increasing lock occupancy and triggering `REJECTED_LOCK` for subsequent overlapping 5000ms cycles.
