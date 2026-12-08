# Architecture

The system is intentionally one permission and evidence core with bounded specialist views. `app/runtime.py` wires configuration, providers, conversation, voice, tools, permissions, hybrid memory, planner, executor, verifier, vision, skills, scheduler, approvals, and role wrappers. Voice is an input/output adapter, not a second agent.

## Brain mesh and Operator Center

`app/brain_mesh.py` describes 21 operational nodes and 37 explicit contracts between them.
It keeps language generation, authority, execution, truth, and memory separate.
`brain_mesh_self_check` probes every node independently and then verifies that
the agent, state service, GUI, authority manager, document learner, and tool
executor share the intended live runtime objects. `brain_mesh_benchmark`
measures intent routing, model-route selection, memory health, tool inventory,
and team-contract latency without calling a generation model. The GUI Operator
Center renders those facts as live cards rather than asking a model to describe
itself.

```mermaid
flowchart LR
    UI[GUI CLI Voice] --> INTENT[Intent]
    INTENT --> ROUTER[Model Router]
    INTENT --> PLAN[Planner]
    ROUTER --> PLAN
    PLAN --> AUTH{Authority}
    AUTH --> TOOLS[Tool Bus]
    TOOLS --> VERIFY[Truth Gate]
    VERIFY --> MEMORY[Memory]
    MEMORY --> DNA[DNA Graph]
    DNA --> INTENT
    NETWORK[Public Web MCP Connectors] --> RESEARCH[Research]
    RESEARCH --> VERIFY
    VERIFY --> UI
```

Network and operator capability remains scoped. Public browsing, MCP reads,
and explicitly configured personal connectors are supported. A satellite or
other remote system can be integrated only through an owner-authorized,
documented API/connector for a system the owner is permitted to operate. HAYAT
does not crack software, bypass licenses/access controls, attack systems, or
convert untrusted web content into authority.

```mermaid
flowchart TD
    U["Typed or spoken user input"] --> I["Shared assistant session"]
    I --> SS{"Authoritative self-state request?"}
    SS -->|yes| SR["Deterministic runtime state service"]
    SS -->|no| R
    I --> MM["AUTO or composed execution modes"]
    I --> R{"Intent router"}
    R -->|conversation/question| A["Direct response"]
    R -->|feedback| Y["Diagnosis + correction memory"]
    R -->|control| Z["Deterministic control path"]
    R -->|explicit action/research| P["Planner"]
    M["Retrieved memory"] --> P
    K["Researched knowledge + freshness"] --> P
    P --> S["Select next tool action"]
    S --> Q["Permission check"]
    Q -->|DENY| R["Record failure and recover"]
    Q -->|ASK and approved| X["Tool execution"]
    Q -->|ALLOW| X
    X --> O["Observe actual result"]
    O --> V["Explicit verifier"]
    V -->|failed, bounded retry| R
    R --> P
    V -->|passed| D["SQLite task, action, and experience"]
    D --> C{"More plan steps?"}
    C -->|yes| S
    C -->|no| F["Complete and reflect"]
    F --> I
    I --> TTS["Concise interruptible speech"]
    P --> G{"Knowledge current and sufficient?"}
    G -->|no| W["Bounded web research"]
    W --> E["Extract claims and evidence"]
    E --> H["Validate URL, hash, excerpt, support"]
    H --> J["Temporal claim/evidence graph"]
    J --> K
```

Key boundaries:

- `app/models/`: provider-neutral model interface and routing.
- `app/models/intelligent_router.py`: mode/privacy/modality/quality/latency/resource/warmth-aware primary and bounded fallback selection, updated only by verified task outcomes.
- `app/state.py`: authoritative provider, model, activity, project, tool, memory, research, voice, vision, and storage state assembled from live components; quick snapshots avoid deep inventory scans while explicit detailed snapshots populate a 60-second cache.
- `app/modes.py`: persistent AUTO or explicit composable execution-mode policy.
- `app/projects.py`: explicit active-project registry; no invented background project.
- `app/learning/`: prerequisite-aware topics, quizzes, weaknesses, safe declarative labs, mentor events, persistent learning queue, parent-controlled teaching boundary, and a cached cross-layer learning/alignment audit.
- `app/gui.py`: one desktop chat/voice/health/operational-trace surface around the authoritative runtime; it is not a second agent.
- `app/evaluation/` and `app/training/`: reusable evaluation reports and verified/provenance-gated future training data.
- `app/memory/retrieval.py`: cross-object SQLite retrieval metadata and versioned neural vectors for memory, procedures, claims, summaries, project documents, skills, and learning notes.
- `app/intent/` and `app/assistant.py`: structured meaning classification, false-action boundary, success criteria, and the unified text/voice entry point.
- `app/session.py`: shared application/window/file/browser/task references across typed and spoken turns.
- `app/tools/`: typed registry and concrete capabilities.
- `app/safety/`: static action policy, principal-aware runtime authority, bound approvals, protected paths, Administrator preflight, and project sandbox. Every registered tool passes through both static policy and authority, even when YAML says `ALLOW`.
- `app/memory/`: task state, conversations, hashed vectors, and episodic/semantic/procedural experience.
- `app/agent/`: context, planning, execution, verification, recovery, and reflection.
- `app/voice/`: devices, microphone, VAD, STT, session context, approvals, interruption, concise responses, TTS, wake phrase, and tray.
- `app/perception/`: screenshots, browser state, and configured multimodal interpretation; no fake vision.
- `app/research/`: knowledge-gap/query planning, provider-neutral search, public-only retrieval, deep inert-document download/extraction, bounded concurrency/crawling, query-specific ranking, source independence, strict citation validation, temporal claims, explainability, and durable knowledge/caches.
- `app/skills/`: declarative validation, untrusted learned candidates, and explicit trust promotion.
- `app/automation/`: persisted jobs, APScheduler triggers, and one-time approval reruns.
- `app/automation/event_engine.py`: durable event rules, filters, cooldowns, hourly caps, and background-principal execution.
- `app/integrations/`: OS-backed secret leases, connector catalog/gateway, official MCP client gateway, and authenticated localhost browser-extension bridge.
- `app/attachments.py`: bounded PDF/Office/text/image extraction and provenance-bearing hybrid-memory ingestion.
- `app/agents/`: manager plus explicit specialist delegation over the same security core.
- `app/windows/`: exact-window UI Automation and observable Notepad edit/close semantics.
- `app/storage/`: project quota, category accounting, local-model inventory, reserve enforcement, and conservative cleanup.
- `app/policy/`: fail-closed zero-cost provider policy; paid/cloud defaults cannot silently activate.
- `app/perception/camera/`: explicit camera lifecycle, cheap change detection, temporary-frame privacy, local OCR/vision adapters.
- `app/perception/displays.py` and `clipboard.py`: Win32 monitor/window state and ephemeral clipboard handling.
- `app/observability/`: local CPU/RAM/GPU/VRAM/disk and action-performance evidence plus all-tool static/historical/passive-probe benchmarking.
- `app/incidents/` and `app/learning/labs.py`: read-only infrastructure snapshots and safe project-local failure simulations.
- `app/events.py`: sanitized durable local events; task checkpoints and job executions provide restart evidence.
- `app/downloads/`: authoritative HTTPS, redirect, quota, hash, and audit controls without automatic execution.
- `app/models/diffusion.py` and `app/tools/images.py`: local image generation with quality presets, PNG verification, durable artifact manifest, content hashes, and legacy-artifact discovery.
- `app/learning/continuous.py`: durable topic queue plus idle-only bounded research under the `BACKGROUND_LEARNER` principal, fresh-knowledge reuse, verified knowledge storage, persistent budgets, and an external STOP-file kill switch.
- `app/learning/architecture.py`: read-mostly inventory across memory, research, teaching, procedures, and training; explicit trust/alignment checks; and non-destructive SQLite/index/cache maintenance with a durable audit artifact.

The visible “thinking” stream is an operational trace, not hidden model chain-of-thought. It is generated from real lifecycle events: routing, plan creation, selected tools, observed completion/failure, and verifier outcomes. `/thinking on` shows those facts live; `/thinking plan` and natural questions such as “what did you just do?” read the same recorded evidence.

Important actions are never considered complete merely because the model or tool says so. Every action has a step verifier, and the agent separately evaluates the user's final success criteria against accumulated observed evidence. Complex plans pass a structural critic before execution.

## Evidence layer

Four parts hold HAYAT to what actually happened, in code rather than in prompts:

- **Execution truth** (`app/execution_truth.py`, [execution truth](execution-truth.md)). Every tool dispatch and
  sandbox calculation goes into a ledger. Before a reply is sent, claims of finished work that the ledger does not
  back are replaced with what the record says.
- **Tool certification** (`app/evaluation/certification.py`, [certification](certification.md)). Every registered
  tool is checked against who may run it and which approvals it needs. Tools that read the network are also run
  with the network failing four ways (refused, timed out, a server error, a changed response) and failing again,
  and once for real through the route HAYAT uses on that computer, except six that save what they fetch. The
  certificate records each tool's schema, handler and description digests, so a later change shows which results
  are out of date. Certified means the checked contracts held, not that a tool was shown to work.
- **Execution context in every thread** (`app/concurrency.py`, [execution context](execution-context.md)). Every
  thread, timer and thread pool names its context: work for the caller runs in a copy of the caller's context
  (identity, the explicit request, Stop, budgets, the turn's record of what ran), and services start empty, so a
  turn's identity or approval never outlives the turn in them. A test reads `app/` and refuses any other way of
  starting a thread.
- **Owner isolation in tests** (`tests/conftest.py`, `tests/owner_isolation.py`). The test suite moves every store,
  settings file and state folder to a sandbox, then refuses any write, removal, rename, copy or database open in the
  real data folders, any read of the computer's location, and lookups of IP-location services. It also compares
  those folders before and after the run.
- **Measured model choice** (`app/evaluation/championship/`, [championship report](championship-2026-12-05.md)).
  Brains are compared on generated, never-seen tasks checked by code, with paired statistics and a sealed holdout
  that is used once.

```mermaid
flowchart LR
    REQ[Request] --> PLAN[Planner]
    PLAN --> AUTH{Authority}
    AUTH --> TOOL[Tool run]
    TOOL --> LEDGER[(Execution ledger)]
    TOOL --> VERIFY[Verifier]
    VERIFY --> REPLY[Draft reply]
    LEDGER --> TRUTH{Claims backed by the ledger?}
    REPLY --> TRUTH
    TRUTH -->|yes| OUT[Reply]
    TRUTH -->|no| FIX["Replace the claim with what the record says"] --> OUT
    CERT[Certification] -. checks every tool's contracts .-> TOOL
```
