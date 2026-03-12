# Module: Analytics Layer

## Module Purpose
Deterministic, immutable, and fully traceable persistence of semantic trading lifecycle events and system failures. This forms the absolute truth for system evaluation.

## Owned Components
- `TradeLoggingModule` (TLM) - Primary DB interaction boundary.
- SQLAlchemy Models:
  - `DecisionLog` (Regimes, Versions)
  - `DelayAndAbortLog` (Kill switches, latencies)
  - `ExecutionPositionLog` (Order targets, entry prices)
  - `GroundTruthLog` (Semantic outcome maps: `early_entry`, `wrong_timing`)
  - `PromptTraceabilityLog` (Raw Text traces)
  - `BaselineReferenceLog` (Deterministic EMA choices)
  - `ExplicitFailureLog` (UNCERTAIN states, errors)

## Forbidden Responsibilities
- **Workflow Interruption**: Must not block trading operations if statistical aggregations are slow.
- **State Mutation**: Must never alter or update older `signal_id` data based on later events (append-only mentality, outside of ground truth reconciliation).
- **Execution Logic**: Must have zero influence on whether an order enters the execution phase.

## Critical Invariants
- **Canonical Keying**: Every log entry across all 7 layers MUST be symmetrically tied to the canonical `signal_id` generated during genesis.
- **Transparent Aborts**: If a phase drops, the abort reason MUST explicitly populate `DelayAndAbortLog` or `ExplicitFailureLog`.
- **Raw Preservation**: `PromptTraceabilityLog` must contain the absolute raw JSON string emitted by the LLM, regardless of JSON validity, to detect model degradation.
- **Normalized Confidence**: Confidence must be stored only after normalization, never raw provider ambiguity.
- **Prompt Identifiability**: Prompt version and template_id must remain queryable alongside every AI decision.

## Active Risks
- **Concurrency Locks**: SQLite `OperationalError: database is locked` exceptions during highly overlapping asynchronous thread inserts on the same 5000ms lifecycle boundary.
- **Schema Drift**: Uncoordinated field additions causing ORM impedance, leading to silent logging transaction rollbacks that obscure trade behaviors.
- **Partial Completion Illusion**: Partial layer completion can falsely appear as full signal success if later semantic layers fail.
