# Module: Market Data

## Module Purpose
Strict fetching, thread-safe maintenance, and deterministic mathematical feature derivation of exchange data. Ensures that all downstream consumers (Baseline, LLM) operate on the exact same canonical market snapshot.

## Owned Components
- `MarketDataModule` (MDM) - The HTTP/REST interface wrapper.
- `MarketDataState` (Singleton) - The thread-safe deque (rolling window) and timestamp manager.
- `MarketFeatureEngine` - The pure math derivation kernel (TA-Lib / Pandas).
- `PublicExchangeClient` - Adaptor mapping for Binance Futures testnet.

## Forbidden Responsibilities
- **Trading Decisions**: Must never evaluate whether a feature implies BUY, SELL, or HOLD.
- **Execution**: Must never submit orders or interact with authenticating endpoints.
- **Persistence**: Must not store permanent history (SQLite); state is ephemeral (memory-only).

## Critical Invariants
- **Exchange Time Validation**: Appends to the deque must strictly evaluate `live_candle.open_time > last_open_time`. Local system time (`datetime.utcnow()`) is never trusted for array progression.
- **Deque Constraints**: Maximum length is strictly maintained at `60` elements.
- **Math Stability**: Heavy indicators (RSI, EMAs, Volume SMA) must only be calculated against closed candles to prevent intra-minute extreme oscillation.
- **Live Ticker Mutation**: Live ticker must never mutate candle arrays; it only updates short delta fields.
- **Heavy Math Trigger**: Heavy feature recomputation occurs only when a new closed candle is accepted into the deque.

## Active Risks
- **Network Desync**: Binance network delays causing stalled `open_time` rollovers, requiring downstream logic to safely fallback on the existing `MarketFeatures` snapshot.
- **Thread Starvation**: Inefficient lock management on `MarketDataState` during `compute_features` causing downstream FastApi endpoint bottlenecks.
- **Stale Feature Loop**: Prolonged delayed candle updates can cause repeated LLM decisions over stale feature states.
