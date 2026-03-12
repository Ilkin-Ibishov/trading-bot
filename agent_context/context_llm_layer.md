# Module: LLM Layer

## Module Purpose
Non-deterministic semantic evaluation of canonical market snapshots, enforcing explicit and structured Intent translation via prompted reasoning constraints.

## Owned Components
- `LiveAIGenerator` - The core AI inference wrapper.
- `PromptTemplate` & `PromptInputBuilder` - The strict text-mapping boundaries.
- `PromptOutputParser` - Schema validation layer.
- Providers (`GeminiProvider`, `OpenAIProvider`).

## Forbidden Responsibilities
- **Direct Execution**: Must never hold API keys to the exchange or interact with `TEM`.
- **Feature Math**: Must never calculate RSI, EMA crosses, or indicators inside prompt interpolation.
- **State Maintenance**: Must not maintain conversation memory or historical context arrays. Every inference is completely stateless.

## Critical Invariants
- **Prompt Identity**: Every prompt execution must carry `prompt_version` and `template_id`.
- **Decision Strictness**: Decision values must remain strictly limited to `BUY`, `SELL`, `HOLD` with no aliases.
- **Integer Confidence Scaling**: Confidence scores strictly clamped to integer percentages. If confidence <= 1.0, normalize probability-to-percentage before storage.
- **Schema Rigidity**: All outputs must conform to the strict JSON `{"decision", "confidence", "reason"}` schema.
- **Explicit Failure Categorization**: Any JSON parse failure, timeout, or schema mutation must raise `PromptParserFailure` and abort the cycle, rather than silently retrying.
- **Traceability Isolation**: The exact injected prompt vs raw textual output must be passed unmodified to the logging mechanism.

## Active Risks
- **Baseline Anchoring**: The LLM inherently attempts to parrot the deterministic `BaselineEngine` decision due to loss-minimization bias, destroying diverse evaluation.
- **Latency Overruns**: Provider API delays breaching the 5000ms cadence window of the underlying driver.
- **Hallucinated Formats**: LLM prepending markdown code blocks (` ```json `) or extraneous text requiring stripping before `json.loads`.
- **Provider Semantic Bias**: Different providers may obey identical prompts with different semantic confidence and decision styles.
