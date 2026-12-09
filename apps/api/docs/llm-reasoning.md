# Multi-LLM Scenario Reasoning

The scenario reasoning layer is an optional backend intelligence layer over stored deterministic
artifacts. It does not classify signals, override deterministic outputs, execute orders, provide
financial advice, or predict certain outcomes.

## Purpose

Scenario reasoning answers backend-safe questions after a persisted signal exists:

- plausible follow-through, reversal, consolidation, volatility, event-volatility, fakeout, or
  insufficient-context scenarios to monitor
- deterministic evidence supporting or weakening each scenario
- stored outcome history for similar profile, pattern, symbol, timeframe, and horizon conditions
- next observations to watch in future final candles
- backend follow-up actions such as outcome evaluation, replay, news correlation, waiting for more
  final candles, or human review

## Adapter Architecture

Adapters live under `app/modules/llm_adapters/` and implement:

```txt
generate_structured(request: LlmAdapterRequest) -> LlmAdapterResponse
```

The request includes provider, model, system prompt, user prompt, bounded input JSON, response schema
name, output-token budget, temperature, timeout, and metadata. The response includes text, optional
JSON, finish reason, token usage, estimated cost, sanitized raw metadata, and latency.

Supported providers:

- `mock`: deterministic local provider used by tests and local development
- `openai` / `openai_compatible`: generic HTTP chat-completions adapter using `OPENAI_API_KEY` and
  optional `OPENAI_BASE_URL`
- `anthropic`: clean integration stub that reports provider-not-configured until production wiring
  is intentionally added

Adding Gemini, Ollama, OpenRouter, or another provider should only require a new adapter and registry
entry. Reasoning services consume the provider-agnostic contract.

## Configuration

```txt
LLM_REASONING_ENABLED=false
LLM_DEFAULT_PROVIDER=mock
LLM_DEFAULT_MODEL=mock-scenario-v1
LLM_PROVIDER_TIMEOUT_SECONDS=12
LLM_MAX_OUTPUT_TOKENS=450
LLM_TEMPERATURE=0.2
OPENAI_API_KEY=
OPENAI_BASE_URL=
ANTHROPIC_API_KEY=
LLM_STORE_INPUTS=false
LLM_STORE_OUTPUTS=true
```

Real provider keys are optional at startup. Tests use `mock` and make no external calls.

## Persistence

Reasoning runs are stored in `llm_reasoning_runs`. Individual scenarios are stored in
`scenario_hypotheses`.

Run statuses include `pending`, `completed`, `failed`, `blocked`, `fallback_used`, and
`provider_not_configured`. Safety status and grounding status are persisted separately for audit.

## Prompt And Output

Prompt version: `scenario_reasoning_v1`.

The prompt instructs the model to use only supplied facts, avoid signal classification or overrides,
avoid invented evidence, avoid causation claims, avoid trading advice, and return strict JSON:

```json
{
  "summary": "string",
  "scenarios": [
    {
      "scenarioType": "continuation",
      "scenarioLabel": "string",
      "possibilityLabel": "medium",
      "supportingEvidence": ["string"],
      "conflictingEvidence": ["string"],
      "outcomeHistory": { "available": true, "summary": "string" },
      "nextObservations": ["string"],
      "suggestedBackendActions": ["evaluate_outcome_after_horizon"],
      "riskNotes": ["string"]
    }
  ],
  "limitations": ["string"]
}
```

Allowed backend actions are:

- `evaluate_outcome_after_horizon`
- `run_replay`
- `run_news_correlation`
- `wait_for_more_final_candles`
- `request_human_review`
- `no_action`

## Safety And Grounding

Safety blocks direct trade instructions and prohibited claims such as buy/sell-now language,
position-change instructions, margin instructions, order placement, certainty claims, impossible-risk claims, and
certain future direction claims.

Grounding blocks output that mentions patterns or strategy profiles not in input, numeric values not
present in input, news when no news correlation exists, news causation claims, disallowed backend
actions, certain future scenarios, or invented outcome history.

Blocked or ungrounded output is not exposed. The service stores fallback scenario hypotheses that
direct the caller to review deterministic artifacts or request human review.

## APIs

```txt
POST /signals/{signal_id}/reasoning/scenarios
GET /signals/{signal_id}/reasoning/runs
GET /signals/{signal_id}/reasoning/scenarios/latest
GET /reasoning/runs/{reasoning_run_id}
```

Generation is manual only. The analysis lifecycle does not automatically invoke scenario reasoning.

## Phase 4 historical AI research assessments

The opt-in `app/modules/ai_research` capability interprets immutable Phase 2 snapshots and completed
Phase 3 experiments. It is separate from signal scenario reasoning and the paper suggestion
workflow. Research schemas have no trade side, entry, target, sizing, order, or forecast fields.
Existing single-timeframe analysis, monitoring, scanning, signal backtests and suggestions retain
their contracts. This implementation and Phases 1–3 remain unverified.

### Context, provenance and temporal modes

Every assessment saves its exact bounded `ResearchContext`, agent configuration, graph/prompt
versions and prompt content hashes. Context records identify workspace, symbol, source, snapshot,
observation timestamp, higher/lower timeframes, quality and evidence cutoff. Evidence identifiers
resolve within that saved context:

- `snapshot:<snapshot UUID>:higher|lower`: calculated frame observations and quality.
- `evidence:<snapshot UUID>:<fact ID>`: original calculated/observable/contradictory evidence.
- `pattern:<snapshot UUID>:<pattern ID>`: original detector observations and pivot references.
- `experiment:<experiment UUID>:cohort:<bounded ordinal>`: persisted cohort, baseline and partition
  results, dataset identity and versioned outcome definition. `path` identifies the original cohort.
- `case:<experiment UUID>:<observation UUID>`: a prior feature-comparable snapshot; similarity never
  consumes subsequent outcomes. The saved case contains no subsequent outcome results.
- `outcome:<outcome UUID>`: separately evaluated later measurements, retrospective mode only.

The source provider and existing symbol market type are retained exactly. A generic `crypto`
market type is not additional proof of an exchange product or account type. Source configurations,
credentials, unrestricted database records and raw candle histories are never supplied to models.
Calculated frame references retain their native candle IDs and confirmation timestamps.

`as_of` requires cutoff equal to the snapshot timestamp. It excludes all subsequent outcomes and
withholds experiments whose completion or full dataset cutoff is later. This deliberately withholds
some otherwise retrospectively reconstructible statistics. Confirmed pivots must already be
confirmed; future timestamps embedded in stored snapshot evidence cause rejection.

`retrospective` requires a cutoff at or after the observation, bounded by the present. Later
outcomes must already have been evaluated by that cutoff and are labeled `subsequent`. Historical
cohort/case artifact availability uses the later of dataset cutoff and experiment completion;
research completed later than the observation remains explicitly subsequent in retrospective mode. Claims using
these records must be explicitly `hindsight` or retrospective `historical` claims. Neither mode
updates snapshots, outcomes, signals, experiments or prior assessments.

By default the context includes the latest eight confirmed swings, twelve patterns and twenty-four facts per
frame, plus bounded original hypotheses. Omissions are reported. At most three selected experiments
(or the latest three completed candidates, without outcome-based selection), eight matching horizons,
six baseline strata per horizon and three comparable prior cases per experiment are considered.
Contradictory facts receive priority over ordinary facts; an insufficient contradiction allowance is
rejected. Oversized contexts are rejected rather than silently discarding required review evidence.
All selection bounds are recorded in the agent configuration and can be adjusted within hard safety
caps through `AI_RESEARCH_CONTEXT_SELECTION_JSON` (`maxSwingsPerFrame`, `maxPatternsPerFrame`,
`maxFactsPerFrame`, `maxHypothesesPerFrame`, `maxExperiments`, `maxHorizons`,
`maxBaselineStrata`, `maxCasesPerExperiment`; zero cases disables comparable-case retrieval).

### Historical retrieval

Retrieval composes existing Phase 3 feature extraction, cohort dimensions, timezone fingerprints,
stored summaries and deterministic historical-case search. It requires the same workspace,
symbol/source, provider/market type, detector configuration, engine/features/statistics versions,
outcome definition and timezone rules. Multi-symbol experiments require an explicit symbol cohort
dimension. Current snapshot cohort filters and dimensions must match persisted cohorts. Trend and volatility
must be explicit cohort dimensions or exact single-value cohort filters; otherwise the research is
incompatible. Pattern-specific conclusions remain limited to actually selected pattern dimensions
and filters; unrecorded matching context is never manufactured.

Findings are `AVAILABLE`, `INSUFFICIENT_SAMPLE`, `INCOMPATIBLE_RESEARCH`,
`TEMPORALLY_UNAVAILABLE` or `RESEARCH_NOT_FOUND`. Findings from different experiments stay separate;
no cohort pooling, favorable-result search, new experiment or statistical recalculation is triggered.
Stored disagreements, baselines, temporal stability and all supplied uncertainty warnings remain
available to the specialists and the UI. Confidence bounds suppressed by Phase 3 remain unavailable.

### Roles and LangGraph workflow

Versioned prompts live in `ai_research/prompts.py`. The logical specialists are market structure,
momentum, volume/volatility and statistical research. Structure interprets existing confirmed
swings and patterns. Momentum keeps RSI, MACD line/signal/histogram and percentage-normalized PPO
separate. Volume interpretations acknowledge both sides of each transaction; absorption and
exhaustion remain hypotheses. Statistics explains stored measurements and limitations without
calculating new frequencies or probabilities.

The graph executes specialists → chief consolidation → contrarian review → independent evidence
review → deterministic validation → bounded revision or terminal result. Compact mode groups the
four specialists into one structured response, needing four calls for an unrevised assessment.
Detailed mode makes four bounded concurrent specialist calls, followed by three sequential calls.
One chief revision repeats both reviews and validation, adding three calls. No stage is skipped
when a budget is exhausted. Both reviews must be `APPROVED` and deterministic validation must pass
before `completed`; remaining review corrections yield `blocked`. Explicit insufficient-evidence
verdicts withhold conclusions. Approval evaluates research support, not forecast reliability.

Prompts define trusted instructions; every JSON payload, prior explanation and annotation is
untrusted data. Models receive no database, shell, exchange, retrieval or mutation tools. Only
structured user-facing findings and operational metadata are stored; provider response bodies and
private reasoning traces are not persisted. Prompt content, version or endpoint fingerprint changes
block interrupted execution under old inputs. Intentional reassessment creates a new immutable run.

### Deterministic checks and their limits

`validation.py` checks every cited identifier, scope, cutoff, retrospective label, numeric path,
finite Decimal value and hypothesis uncertainty. Narrative numeric literals are disallowed. Models
must use `NumericClaim(evidence_id, path, value)`; values must equal the saved payload exactly.
Null/suppressed confidence bounds cannot resolve numerically. The terminal renders the authoritative
saved value, rather than the model's proposed replacement.

Deterministic text checks reject numerical prose, explicit execution language, certainty/forecast
phrases and unsupported participant/causal assertions. Independent review also checks contradictory
facts, misleading statistical interpretations and unsupported explanations. These lexical checks do
not prove arbitrary natural-language entailment or exhaust every paraphrase. Specialist/chief/reviewer
semantic assessments remain model-based. Evidence identity validation proves the reference exists,
not that every possible interpretation of it is correct. Assessments are educational research only.

Historical limitations remain explicit: nominal Wilson intervals assume independence; retained
overlap suppresses bounds; non-overlap does not establish independence; selection bias, serial and
cross-market dependence, multiple comparisons and changing regimes remain possible. No bootstrap
inference, causal conclusion or calibrated future probability is added.

### Persistence, idempotency and workers

Migration `202612071200_ai_research` follows `202612062000_historical_research`. It adds:

- `research_assessments`: immutable context/configuration, snapshot/workspace foreign key,
  reassessment lineage, status/stage, deadline, final structured results and validation history.
- `research_assessment_requests`: immutable workspace/request identities, including aliases that
  reuse the same assessment without another charge or model call.
- `research_assessment_calls`: one durable role/revision checkpoint, input hash, model, actual
  reported usage, conservative reservation, latency and typed user-facing output.

Completed/blocked/cancelled/insufficient-evidence assessments reject updates. A failed run can only
be retried before any provider attempt; otherwise explicit reassessment is required. Completed role
records reject updates. Existing Phase 2/3 immutability triggers are unchanged. A saved job UUID is
an operational identity rather than a retention-blocking foreign key; queue retention does not
rewrite immutable research artifacts.

Existing queue workers register `research.assess` on `research_assessments`. Claims, heartbeat
checks, attempt/owner fencing, deadlines and cancellation use the existing persistent queue.
Provider calls occur outside database transactions. Detailed specialists use separate short-lived
sessions and a semaphore. The watcher cancels outstanding asynchronous calls when cancellation,
deadline or lease loss is detected. Transport cancellation cannot prove that a remote provider
stopped computation or billing; unknown attempts stay recorded and are not automatically repeated. Reclaimed workers reuse completed role checkpoints whose input
hashes match. A started/failed/interrupted call is never automatically repeated: its provider result
may be unknown. Such runs fail visibly and require explicit reassessment. Expired/exhausted jobs
are reconciled; no partial report is published as reviewed.

### Usage and budgets

The existing billing reservation and entitlement system is reused. One platform assessment credit
is reserved at submission and consumed atomically with the first provider-attempt record. All roles
and allowed revisions share that credit. Failed/refused/rate-limited/cancelled attempts after that
point still consume the credit; this is platform quota accounting, not a statement of provider cost.
Pre-call cancellations/failures release the reservation. Explicit retries before a provider call use
a fresh reservation identity; reassessments are new operations. Existing suggestion/scenario billing
retains its default reservation behavior.

Reported input/output tokens, model identifiers and per-role latency are saved even for parsed
failures when available. Unknown usage remains null; it is never reported as zero. For admission,
UTF-8 input/prompt/schema bytes plus output-token allowance and framing reserve conservatively bound
tokens. In-flight or unreported usage retains that reservation. No exact price estimate is displayed.
Wall-clock assessment latency includes worker interruptions and recovery time.

### Configuration

No ignored local environment files are modified. New values in `apps/api/.env.example` are disabled
by default. All workers and the API must use compatible settings:

| Variable                             | Default                                |
| ------------------------------------ | -------------------------------------- |
| `AI_RESEARCH_ENABLED`                | `false`                                |
| `AI_RESEARCH_CONTEXT_SELECTION_JSON` | `{}` uses versioned bounded defaults   |
| `AI_RESEARCH_MAX_CONTEXT_BYTES`      | `100000`                               |
| `AI_RESEARCH_MAX_CALLS`              | `10`                                   |
| `AI_RESEARCH_MAX_OUTPUT_TOKENS`      | `6144` per call                        |
| `AI_RESEARCH_MAX_TOTAL_TOKENS`       | `500000` conservative admission budget |
| `AI_RESEARCH_DEADLINE_SECONDS`       | `300`                                  |
| `AI_RESEARCH_QUEUE_TIMEOUT_SECONDS`  | `300`                                  |
| `AI_RESEARCH_CALL_TIMEOUT_SECONDS`   | `60`                                   |
| `AI_RESEARCH_REVISION_ALLOWANCE`     | `1`                                    |
| `AI_RESEARCH_SPECIALIST_CONCURRENCY` | `2`                                    |
| `AI_RESEARCH_WORKER_CONCURRENCY`     | `1` per worker process                 |
| `AI_RESEARCH_WORKSPACE_ACTIVE_LIMIT` | `2`                                    |
| `AI_RESEARCH_WORKSPACE_HOURLY_LIMIT` | `10`                                   |

Also enable `MARKET_RESEARCH_ENABLED`, select the existing `LLM_DEFAULT_PROVIDER`,
`LLM_DEFAULT_MODEL`, `LLM_TEMPERATURE`, `OPENAI_API_KEY` and optional `OPENAI_BASE_URL`. This path
uses the existing LangChain OpenAI-compatible strict structured-output integration, with retries
and provider-side storage disabled. Thread-backed legacy adapters are intentionally not used for
leased cancellable calls. Unsupported providers, the default mock configuration and missing keys
report unavailable; deterministic research remains usable. Use a model/endpoint supporting strict
JSON Schema and the configured temperature. Saved requests retain the exact model and budgets.

Existing billing reservations expire after thirty minutes; queue/run budgets should fit that
reservation window. Expired reservations block pre-call execution. Context size and conservative
token admission can exhaust budgets before the configured maximum call count; increase budgets
explicitly or narrow historical evidence, rather than removing mandatory reviews.

After migrations and acceptance are separately authorized, the documented startup commands are:

```sh
cd apps/api
python -m app.workers.job_queue_worker --queue research_assessments --concurrency 1
```

Or start the opt-in deployment profile from the repository root:

```sh
docker compose --profile ai-research up -d api web ai-research-worker
```

These commands were not executed during implementation. Never apply migrations to production as
part of a code-only task. Existing market-data/scan/replay workers remain independently configured.

### API and terminal

All paths below use `/market-research/assessments`. Existing authentication and `analysis.read`
apply; writes additionally require `analysis.write` and workspace access.

- `GET /availability`: enablement/provider reason, compact default, configuration and role versions.
- `GET /evidence-options?workspace_id=...&snapshot_id=...`: at most twenty completed same-source
  experiment names/IDs, projected without large statistical result blobs. Exact eligibility remains
  checked at assessment creation. This narrow selector avoids loading full experiment histories.
- `POST /`: workspace/snapshot/request UUID, `as_of|retrospective`, `compact|detailed`, up to three
  explicit experiment IDs, optional cutoff and `reassessmentOf`. Returns an existing/new queued
  assessment, or a withheld insufficient-quality result. No synchronous graph execution.
- `GET /?workspace_id=...&snapshot_id=...&limit=...&offset=...`: bounded saved history.
- `GET /{id}?workspace_id=...`: status/stage, exact context, validated specialist findings,
  reviews, validation results, usage and a final assessment only when completed.
- `POST /{id}/cancel` and `POST /{id}/retry`: scoped cancellation and safe pre-call retry.
- `GET /{id}/evidence/{evidence_id}`: resolve only evidence within that saved context.
- `GET /{id}/summary`: versioned read-only summary for future reasoning consumers.

API schemas use existing camel-case serialization. Evidence `payload` keys are original artifact
keys and must not be recursively renamed: numeric paths resolve against those exact keys. The new
frontend requests raw response shapes for that reason. The typed `ResearchEvidenceReader` binds a workspace supplied by authorized application code and
provides snapshot, completed assessment, specialist, evidence, historical-summary/case and saved
comparison retrieval. Models cannot supply a different workspace. It exposes no mutation or
conversational agent.

Terminal Intelligence and historical experiment case inspection show the snapshot timestamp,
mode/cutoff, timeframe quality, historical availability, explicit request/reassessment controls,
progress/cancel, saved history, specialists, competing explanations, contradictory references,
contrarian/independent reviews and exact evidence payloads. Original and subsequent evidence are
labeled separately. Request ownership/abort checks prevent stale snapshot and history responses.
Existing historical chart filtering and separate subsequent-outcome charts remain authoritative;
this phase does not add another chart library or conversational interface.

### Failure handling and pending verification

Disabled/unconfigured AI returns unavailable; invalid workspace/snapshot/context requests fail
before provider execution. Incompatible or temporally unavailable research is descriptive context,
not fabricated statistics. Malformed output/refusal, timeout/rate limit, unknown call completion,
validation failure, reviewer veto, exhausted budgets and deadlines have explicit failed/blocked or
insufficient-evidence results. Diagnostics exclude raw provider exception payloads. UI errors never
substitute a successful conclusion.

Added tests: `app/tests/unit/test_ai_research.py`,
`app/tests/test_ai_research_integration.py`, `apps/web/tests/e2e/ai-research.spec.ts` and the existing
single-head/disposable-schema test extension. They use synthetic fixtures and mocked providers;
integration tests require a disposable local test database and refuse non-local targets.
No automated checks or acceptance tests have been run. Source formatting alone is not verification.

When authorized, run the focused unit/integration/browser suites and repository `make api-check`,
`make web-check`, Go tests, disposable migration upgrade/downgrade and integrated acceptance.
Exercise compact/detailed approval, incompatible/as-of research, duplicate requests, partial role
checkpoint recovery, unknown provider completion, cancellation, lease theft/deadline, paid quota,
review rejection and stale UI responses. Live provider testing requires separate authorization.
Remaining blockers are dependency/runtime compatibility, disposable migration/constraint execution,
paid-account accounting/concurrency verification, mocked browser checks and complete Phases 1–4
acceptance. No production-readiness claim is made from source inspection.

## Phase 5: Conversational historical research copilot

The opt-in `research_copilot` module is an evidence interface over Phases 2–4. It does not
recalculate indicators, run replay, generate new specialist assessments, select live opportunities
or place orders. The existing LangGraph, OpenAI-compatible structured provider, persistent job
queue, workspace authorization and billing ledger are reused. Provider-neutral structured chat
transport is shared with Phase 4 in `llm_adapters/structured_chat.py`; legacy suggestions retain
their own contracts. All Phase 1–5 runtime acceptance remains unverified.

### Conversations, contexts and memory

A conversation belongs to one user in one authorized workspace, including team workspaces. Existing
`analysis.read` protects reads; `research_chat.write` permits personal chat creation/generation for
user, analyst and administrator roles without granting market-research mutation rights. Preferences
use `preferences.write`. API keys cannot own or read personal conversations. Current membership is
checked outside the model, including before worker calls and publication.

Every explicit snapshot/mode/cutoff/experiment/assessment selection creates an immutable context
version. As-of cutoff equals the snapshot observation timestamp. Retrospective selections require
an explicit cutoff, bounded by the present. Changing context while a response is active requires
cancelling it first. Follow-ups inherit the current version; tools cannot replace it silently.
Chart navigation and conversation selection are separate actions.

Memory has three layers: immutable user/completed assistant messages, explicit context versions,
and editable enum-only educational preferences. Preferences never infer financial circumstances or
convert user opinions into facts. Common credential/private-balance/investment-instruction patterns
are rejected before storage; this is a bounded detector, not comprehensive personal-data recognition.
Do not enter sensitive information. Credentials and provider settings are never included in prompts.

Only completed messages from the exact current context version enter model memory. Recent history
is bounded; a deterministic versioned summary captures up to one additional recent-history window
of older questions, cited identifiers and unresolved questions. It is explicitly a conversation
artifact, never authoritative market evidence. Messages outside those two windows remain paginated
in the database and are not automatically recalled. Summaries retain source message IDs, mode and
cutoff and are reused only for the exact boundary. Switching retrospective → as-of creates a new
version and excludes all earlier history, summaries and per-message cached tool results, even for
the same snapshot. A bounded list of previously selected eligible snapshot identities supports
explicit comparisons, without importing their prior conversation contents. User assertions and
previous AI text remain untrusted; precise measurements must be retrieved again.

### Typed tools and temporal restrictions

`ToolRequest`, `ToolArguments`, `ToolResult` and `ResolvedContext` form a provider-neutral read-only
registry. Unknown tool names/arguments are rejected; no SQL, arbitrary HTTP, shell, file, account,
execution or write tool exists. All reads are workspace scoped and bounded. Tool receipts persist
exact scope, arguments, identity and result for audit and restart recovery.

| Tool                                   | Existing evidence used                                                                |
| -------------------------------------- | ------------------------------------------------------------------------------------- |
| `get_research_snapshot`                | Immutable Phase 2 snapshot, quality, configuration and bounded evidence               |
| `get_market_structure`                 | Stored higher/lower structure, confirmed pivots and contradictory facts               |
| `get_momentum_observations`            | Stored RSI, MACD line/signal/histogram, PPO and deviations                            |
| `get_volume_observations`              | Stored volume and volatility, with OHLCV interpretation limitations                   |
| `get_pattern_evidence`                 | Existing pattern observations; exact selected pattern or bounded list                 |
| `get_historical_research_summary`      | Compatible completed Phase 3 cohorts, denominators, baselines and chronology          |
| `list_compatible_research_experiments` | Bounded projected candidate metadata using Phase 4 compatibility rules                |
| `get_historical_cases`                 | Phase 3 feature-comparable cases, excluding their subsequent outcomes                 |
| `get_research_assessment`              | Completed eligible Phase 4 interpretation and original evidence                       |
| `get_specialist_findings`              | Saved Phase 4 specialist findings; no fresh specialist execution                      |
| `get_contrarian_findings`              | Saved contrarian/independent review, validation and unresolved uncertainty            |
| `get_research_outcomes`                | Separately persisted outcomes, retrospective mode only                                |
| `compare_research_snapshots`           | Explicit eligible selections with matching engine/configuration/exchange/market       |
| `get_evidence_reference`               | Exact snapshot/pattern/selected assessment or experiment reference, eligible outcomes |

`AVAILABLE`, `NOT_FOUND`, `INSUFFICIENT_DATA`, `INCOMPATIBLE`, `TEMPORALLY_UNAVAILABLE`,
`CLARIFICATION_REQUIRED` and `BUDGET_EXCEEDED` are descriptive tool states. Missing research never
launches an experiment or manufactures an outcome. Candidate discovery is bounded to recent matching
source/symbol experiments and may require explicit selection to reach older research.

The registry reuses Phase 4 native-candle close/confirmation checks and compatibility rules:
workspace, same source, symbol, exchange/market, configuration, engine/feature/statistical/outcome
versions, regime population and completed research availability. An experiment completed after an
as-of cutoff is conservatively unavailable even if some constituent candles are older. Retrospective
assessments and future outcomes cannot enter as-of mode through memory, receipts, cases or saved
assessment retrieval. Feature comparisons never pool incompatible statistics. Source histories are
not implicitly merged. Exact indicator/pivot timestamps remain the deterministic source of truth.

Snapshot projection bounds frames, swings, patterns, hypotheses, facts and reference arrays. Cropped
fact candle references retain their original counts and indices; the original immutable snapshot
remains available for inspection. Contradictory facts are prioritized and excessive contradictory
context fails admission rather than silently dropping it.

### Conversational graph and evidence validation

The typed LangGraph runs: context/memory → intent and tool plan → approved retrieval → answer →
validation → persistence. One additional retrieval round is allowed. A normal question uses two
model calls, with at most three by default. No specialist debate is duplicated. Clarification,
unsupported and as-of outcome requests can stop after planning. Repeated additional requests
terminate as incomplete; critical validation is never skipped to fit a budget.

Versioned prompts separate trusted instructions from serialized untrusted history and tool data.
The exact input, context, preferences, prompt/schema identity, model configuration and bounded tool
receipts are saved. Model call checkpoints contain only typed user-facing plans/conclusions and
operational usage, not private reasoning traces or raw provider response bodies.

Completed responses contain typed claims, general education, citations, exact numeric paths,
original deterministic values, limitations, contradictory references, unresolved questions and
approved visualization kinds. Phase 4 deterministic validation verifies evidence identities,
workspace/source/symbol scopes, cutoff, Decimal equality and claim phase. Numeric references to AI
interpretations are rejected; historical statistics require their cohort/denominator contract.
Suppressed/null confidence bounds remain unavailable. Narrative numeric literals are disallowed;
the UI renders authoritative numeric paths from persisted tool payloads. Significant historical
claims belong in cited claim records. The published summary uses the first validated claim or
explicitly labeled educational explanation where available.

Additional deterministic safeguards normalize Markdown emphasis and zero-width characters for
boundary checks, reject execution/unsupported-forecast/private-content patterns, prohibit selected
market assertions in education, enforce visual artifact compatibility and preserve retrieved
contradictory facts. Statistical warnings returned by deterministic services are preserved separately
from model-authored prose. These checks cannot prove arbitrary prose entailment or eliminate all
prompt injection. Semantic explanation remains model-generated, not independently reviewed anew
by Phase 4. Saved reviewer findings retain their original meaning; conversational validation does
not imply a forecast is reliable or a trade authorized.

Historical frequencies retain actual successes and denominators; Wilson intervals remain nominal
independence-based estimates. Overlap may suppress bounds. Serial dependence, selection bias,
multiple comparisons, regime instability and population mismatch remain possible. No bootstrap,
causal conclusion, effective independent-sample estimate or future probability is manufactured.

### Queue, recovery, cancellation and accounting

`research.chat` uses the existing persistent queue `research_copilot`. Request UUIDs are unique per
conversation, with immutable input hashes. Retrying the same HTTP submission returns the existing
assistant message without a second credit reservation or model call. A failed/cancelled/incomplete
response requires an explicit retry request UUID; it creates a new assistant attempt and preserves
the old response and user question. One active response is permitted per conversation, with
workspace active/hourly bounds and per-worker concurrency caps.

Worker execution fences writes with message, conversation, job, owner, attempt and live lease.
Heartbeat monitoring cancels local generation after deletion, cancellation, deadline or lease loss.
Matching completed model checkpoints resume without another provider call. An interrupted/unknown
provider attempt is never automatically repeated; explicit retry may incur additional usage.
Read-only tool checkpoints can safely be recovered or reused. Completed responses/context versions/
summaries/events and finished checkpoints are database protected. No incomplete result is exposed
as validated completed content. Preparation failures remain visible through queue retry/exhaustion
and message deadline reconciliation.

The existing entitlement and billing ledger reserves one AI credit per assistant attempt. Consumption
is atomic with the first durable provider-attempt record. Failed/refused/cancelled post-call requests
retain that debit; pre-call cancellation releases the reservation. HTTP rollback releases staged
reservations; existing reservation TTL bounds crash leftovers. Per-call actual provider tokens,
model identity, latency and unknown usage are retained. Unknown token usage consumes conservative
reserved budget. No exact monetary price is inferred. Remote provider work/cost may continue after
local cancellation; the platform cannot guarantee remote cancellation or exact unknown usage.

Progress is persisted as ordered events: accepted, context resolved, retrieval start/end, generation,
validation and completed/failed/cancelled. `GET .../events?stream=true` streams **progress only** as
SSE; completed content is fetched after validation. Last-Event-ID/`after` reconnect cursors, heartbeats
and a JSON-event/status fallback support browser reconnects. Closing the browser does not cancel
the durable job. Frontend request generations, aborts and response-contract checks discard stale,
unvalidated and cross-conversation updates. The existing authenticated Next.js proxy passes SSE
through without buffering and retains mutation-origin protection.

Retention cleanup runs in the copilot queue worker, including while generation is disabled. It
reconciles bounded batches of expired/exhausted responses and deletes inactive conversations after
`RETENTION_DAYS`. Explicit deletion immediately hides the conversation, cancels active messages,
and permits hard deletion after the deadline+queue grace period. Inactive preferences remain until
edited/deleted by the user or workspace/user deletion. External read-tool audits use the same
retention period. If no copilot worker is running, cleanup is deferred; HTTP reads still expire
responses safely. Do not start redundant consumers outside the existing queue infrastructure.

### Configuration and worker startup

Ignored local `.env` files were not changed. `.env.example` documents defaults. Reuse
`LLM_DEFAULT_PROVIDER`, `LLM_DEFAULT_MODEL`, `LLM_TEMPERATURE`, `OPENAI_API_KEY` and existing optional
`OPENAI_BASE_URL`. The model must support strict typed structured responses. OpenAI-compatible
providers may differ; compatibility has not been exercised. No model identifier is hardcoded.
Saved prompt/schema or endpoint mismatches require explicit retry under current configuration.

| Environment variable                      | Default  | Purpose                                                                       |
| ----------------------------------------- | -------- | ----------------------------------------------------------------------------- |
| `RESEARCH_COPILOT_ENABLED`                | `false`  | Explicit native generation enablement                                         |
| `RESEARCH_COPILOT_EXTERNAL_ENABLED`       | `false`  | Separate read-only integration gateway                                        |
| `RESEARCH_COPILOT_MAX_MESSAGE_CHARS`      | `4000`   | User question admission                                                       |
| `RESEARCH_COPILOT_MAX_TOOL_CALLS`         | `5`      | Distinct durable tool receipts per attempt                                    |
| `RESEARCH_COPILOT_MAX_MODEL_CALLS`        | `3`      | Planner and bounded answer calls                                              |
| `RESEARCH_COPILOT_MAX_CONTEXT_TOKENS`     | `64000`  | Conservative UTF-8-byte token admission including instructions/schema/framing |
| `RESEARCH_COPILOT_MAX_CONTEXT_BYTES`      | `96000`  | Per-call serialized input and individual tool-result bound                    |
| `RESEARCH_COPILOT_MAX_TOTAL_TOKENS`       | `200000` | Total actual/reserved provider token allowance                                |
| `RESEARCH_COPILOT_MAX_OUTPUT_TOKENS`      | `4096`   | Per-call output cap                                                           |
| `RESEARCH_COPILOT_DEADLINE_SECONDS`       | `180`    | Running message deadline                                                      |
| `RESEARCH_COPILOT_CALL_TIMEOUT_SECONDS`   | `60`     | Individual provider timeout                                                   |
| `RESEARCH_COPILOT_QUEUE_TIMEOUT_SECONDS`  | `300`    | Queue admission expiry                                                        |
| `RESEARCH_COPILOT_RECENT_MESSAGES`        | `8`      | Recent messages plus one older summary window                                 |
| `RESEARCH_COPILOT_HISTORY_ENTRY_CHARS`    | `1000`   | Bounded remembered question/summary text                                      |
| `RESEARCH_COPILOT_WORKER_CONCURRENCY`     | `1`      | Per-worker cap within existing queue concurrency                              |
| `RESEARCH_COPILOT_WORKSPACE_ACTIVE_LIMIT` | `2`      | Concurrent responses across workspace users                                   |
| `RESEARCH_COPILOT_WORKSPACE_HOURLY_LIMIT` | `30`     | Attempt admission per workspace/hour                                          |
| `RESEARCH_COPILOT_RETENTION_DAYS`         | `30`     | Conversation/external-tool audit cleanup                                      |
| `RESEARCH_COPILOT_EXTERNAL_PER_MINUTE`    | `10`     | Read-only gateway requests per workspace/minute                               |

The byte-based token admission deliberately overestimates ordinary text rather than adding a
provider-specific tokenizer; it may reject otherwise usable context. Select models with capacity
for these input and output budgets, or lower the configured bounds. Actual usage still comes from
the provider. Critical warnings remain visible regardless of preference depth.

Migration `202612071600_research_copilot` follows `202612071200_ai_research`. It adds eight scoped
conversation/context/message/call/tool/summary/preference/event tables, ordered pagination and quota
indexes, immutable audit/request/completed-message guards, a deferred composite current-context FK,
and extends existing job-type constraints. Existing research immutability triggers are preserved.
No candle history or historical experiment dataset is copied. User references deliberately use
`users.id` because a team user's active workspace can differ from their home workspace. Authorization
still requires active membership, ownership and workspace-scoped artifact references. Migration
chain/upgrade/downgrade/constraints have **not** been executed or verified.

After separate authorization and disposable migration/acceptance verification, configure the API
and worker consistently, then use the existing deployment path:

```sh
docker compose --profile research-copilot up -d postgres api web research-copilot-worker
```

For development include `-f docker-compose.yml -f docker-compose.dev.yml`. The profile uses the
existing Python worker image and local Compose PostgreSQL URL. An equivalent existing API runtime
command is `python -m app.workers.job_queue_worker --queue research_copilot --concurrency 1`.
A completed snapshot can be read independently of active replay/assessment workers. Start those
existing profiles separately only for explicitly requested new research. No startup, deployment or
migration command was executed in this task.

### API and terminal contracts

All native routes use `/research-copilot` and explicit `workspace_id` query scoping (creation also
contains workspace ID in its typed body). Conversation ownership is required for every native read,
write, cancellation and export. UUIDs are not authorization. Lists are bounded and ordered;
message history/export uses ordinal cursors, context/history lists use bounded limit/offset.

- `GET /availability`; `POST/GET /conversations`; `GET/PATCH/DELETE /conversations/{id}`.
- `GET/POST /conversations/{id}/contexts` selects/version-controls context and mode explicitly.
- `GET/POST /conversations/{id}/messages`; `GET .../messages/{message_id}` returns status,
  validated response only, usage and tool receipt references.
- `POST .../messages/{message_id}/cancel` and `/retry`; retries require current context/request UUIDs.
- `GET .../messages/{message_id}/events?after=N[&stream=true]` provides progress, never private reasoning.
- `GET .../export?after_ordinal=N&limit=100` preserves context versions/citations/numeric paths and
  `nextOrdinal`; follow pages for full history. The terminal downloads one bounded export page.
- `GET/PUT/DELETE /preferences` manages the current user's explicit educational settings.
- `POST /read-tools` is the separately gated external read-only service contract described below.

The terminal adds a Copilot tab alongside existing Intelligence/Experiments. Select a saved research
snapshot first, then create a linked conversation; education-only conversations can omit a snapshot.
The active historical identity/mode/cutoff remains visible. Suggested questions are educational and
make no claim that a divergence, completed cohort or reviewer finding exists before retrieval.

Validated response renderers show explanations, indicator comparisons, exact sample counts/fractions,
suppressed intervals, baselines/chronology, hypotheses, reviews, historical cases and limitations.
Markdown renders as inert React text/emphasis/code/lists and HTTP(S) links with explicit hosts and
safe rel attributes; model HTML/JavaScript is never executed. No new charting or Markdown dependency
is introduced. Cited chart targets are built from actual candle/pivot references. Inspection shows
the target snapshot first; opening it is explicit, preserves conversation context and uses the
existing chart's finalized as-of filtering. Highlighting requires a matching native timeframe,
snapshot and actual visible candle. Missing chart history remains missing.

### External integration boundary

`ReadOnlyResearchGateway` and the registry are reusable independently of the native UI or a
particular conversational vendor. `/read-tools` requires the separate feature flag and an existing
active, unexpired, workspace-scoped API key with `analysis.read` and only the allowed optional
`market_data.read`/`workspace.read` scopes. Wildcard/write/admin credentials are rejected. Existing
key revocation applies on every request. Workspace rate limits and immutable audited tool receipts
apply. This endpoint cannot read private conversations/preferences or generate research/assessments.

This is **not** a ChatGPT/MCP protocol implementation. No external vendor specification/dependency
was selected or verified, no subscription capability is assumed, and no public unauthenticated
adapter exists. A future dedicated adapter needs official protocol compatibility, scoped credential
provisioning, revocation/rate/audit acceptance and separate integration verification. The native
copilot does not depend on that adapter or external ChatGPT connectivity.

### Added tests and deferred acceptance

Added `app/tests/unit/test_research_copilot.py`, `app/tests/test_research_copilot_integration.py` and
`apps/web/tests/e2e/research-copilot.spec.ts`. They cover synthetic evidence/Decimal references,
uncertainty/denominators/suppressed bounds, tools and mode gates, saved findings, bounded graph rounds,
ownership/team membership, histories/context switches, summaries/preferences, idempotency, usage,
checkpoint recovery, errors/deadlines/budgets/cancellation, read-only credentials/audits and mocked
terminal progress/evidence/chart/mode/stale-response/Markdown/export behavior. Disposable integration
fixtures explicitly refuse non-local or non-test database targets. None has been run.

When verification is explicitly authorized, execute the focused backend unit/integration tests,
mocked Playwright `research-copilot.spec.ts`, disposable migration upgrade/downgrade/single-head checks,
`make api-check`, `make web-check`, Go tests and complete Phases 1–5 acceptance. Confirm paid and team
quota/concurrent cancellation/lease theft/restart behavior using a disposable database, native API
RBAC/export/SSE through the authenticated proxy, symbol/source/native-timeframe chart navigation,
model structured-output compatibility and memory leakage regressions. No automated checks, provider
calls, live connectivity, migrations or deployment were executed for Phase 5. Source formatting
alone establishes neither runtime correctness nor production readiness.

## Phase 6: Read-only simulation reflection

Paper Lab extends the existing Phase 5 registry with eight private tools:
`get_simulation_summary`, `get_virtual_portfolio`, `get_historical_equity_curve`,
`get_simulated_transaction`, `get_hypothetical_decision`, `get_decision_review`,
`get_simulation_cost_breakdown` and `compare_completed_simulations`.
They read deterministic stored accounting; no new agent graph or provider configuration is added.
Existing conversation model/tool/token/deadline budgets, entitlements and usage accounting apply.
Opening an explicitly requested reflection conversation does not call a model; submitting a message
uses the existing accounted chat workflow. No replay, assessment, decision or transaction is launched.

A tool requires an authenticated owning user, an explicitly selected completed simulation and
retrospective mode. The cutoff must cover both historical replay end and actual run completion;
review retrieval additionally checks the review's actual availability. Optional snapshot context
must belong to the same source/symbol population. As-of contexts reject simulation selection and
rebuild eligible memory under the existing exact-context rules. Switching mode never imports
retrospective tool receipts or summaries into an as-of decision.

Simulation citations use stable artifact IDs plus the tool name, exact numeric paths and an
explicit simulation navigation target; they do not fabricate snapshot IDs or chart coordinates.
Summaries omit full equity curves, and detail tools page through bounded records. Original notes
are user-authored hypotheses; retrospective review labels are user assertions and cannot establish
numeric market facts. Historical accounting claims must be labeled hindsight. User-defined
quantities/costs describe hypothetical assumptions, not personalized recommendations.

These tools and simulation contexts are rejected by the external read-only gateway, including with
otherwise valid API keys. No external accounting mutations or ChatGPT/MCP adapter are introduced.
See [the Paper Lab runbook](backtest-experiments.md#phase-6-historical-paper-lab) for assumptions,
API/configuration, ownership, accounting precision, limitations and unexecuted acceptance checks.



## Phase 7 release verification record

The latest instruction reserves testing/builds for the owner. This source hardening pass did not
execute migrations, application tests, lint/type checks, builds, providers or acceptance workflows.
Earlier implementation statements remain unverified. Shared candidate changes address disposable
DB/env isolation and queue lease/terminal persistence; they do not establish numerical, temporal,
security or end-to-end correctness. See the authoritative
[release runbook and verification matrix](../../../docs/deployment.md#phase-7-release-runbook-and-readiness-record)
for source defect references, environment observations, pending commands and controlled staging gates.

## Native historical indicator evidence

The [native Studio guide](native-indicator-studio.md) documents five new internal read-only Copilot
tools for saved native definitions/readings/regimes/zones/confirmed observations. They recheck input
revisions and use existing citation/numeric/mode validation; routine descriptions are deterministic.
The UI explicitly prepares a separate saved context/question and does not automatically send paid
requests or change an active answer. New native tools/references are denied by the external gateway.
Native Studio remains disabled by default; no provider or runtime acceptance was executed.

## Scanner evidence tools

The historical research scanner adds internal `get_historical_scanner_observations` and
`get_historical_scanner_digests` retrieval, plus exact `scanner:` reference resolution. These read
owner-scoped persisted evidence inside the selected dataset/cutoff, omit notes and enforce row/byte
budgets; they do not scan, assess, infer missing numbers or retrieve future outcomes. External gateways
reject these tools/references. Deterministic discovery/digest explanations need no LLM. See
[scheduled research](scheduled-research-scanner.md); this integration is not runtime-verified.
