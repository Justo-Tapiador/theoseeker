# TheoSeeker Architecture

Technical reference: modules, data flow, storage schema, task lifecycle and
the extension points.

```
┌────────────────────────────────────────────────────────────────┐
│                     WEB WORKBENCH (localhost)                  │
│        FastAPI + Jinja2 templates · dark theme · JSON API      │
└───────────────┬────────────────────────────────────────────────┘
                │ orders (create/start/pause/guide/cancel)
                ▼
┌────────────────────────────────────────────────────────────────┐
│                        TASK MANAGER                            │
│   states & transitions · worker threads · checkpoints · events │
└───────────────┬────────────────────────────────────────────────┘
                ▼
┌────────────────────────────────────────────────────────────────┐
│                  RECURSIVE DISCOVERY ENGINE                     │
│  generation loop: load → decompose → graphs → backwards →      │
│  convergence → generalization → validation → persist           │
└──┬──────────────┬───────────────┬───────────────┬─────────────┘
   │              │               │               │
   ▼              ▼               ▼               ▼
┌────────┐  ┌──────────┐  ┌───────────────┐  ┌─────────────┐
│  LLM   │  │ GRAPHS  │  │  VALIDATION   │  │  STORAGE    │
│ layer  │  │ NetworkX│  │ SymPy/numer. │  │ SQLAlchemy  │
│ (plug) │  │          │  │ Lean 4 (opt) │  │ SQLite      │
└────────┘  └──────────┘  └───────────────┘  └─────────────┘
```

## Module map

| Package | Responsibility | Key classes |
|---|---|---|
| `core` | settings, structured models, domain registry, CLI pipeline | `Settings`, `Theorem`, `Proof`, `run_experiment` |
| `llm` | provider abstraction over two wire protocols (OpenAI chat completions, Anthropic Messages), the multi-family model catalog, offline mock, prompt registry, JSON repair, connection probe | `LLMProvider`, `DeepSeekClient`, `AnthropicClient`, `ModelInfo`/`FamilyInfo` (`model_catalog`), `MockLLM`, `build_provider` |
| `ingestion` | theorem/proof loading (JSON + Markdown), statement canonicalization | `load_library`, `canonicalize` |
| `analysis` | decomposition, backward engine (necessary vs. sufficient), convergence detection, generalization | `ProofDecomposer`, `BackwardEngine`, `ConvergenceDetector`, `Generalizer` |
| `graph` | logical dependency graphs, retrospection, exporters (JSON/GraphML/Mermaid) | `ProofGraph`, `GraphBuilder` |
| `discovery` | the generation loop, novelty checks, genealogy | `RecursiveDiscoveryEngine` |
| `verification` | structural / symbolic / numerical / adversarial / Lean levels | `ProofValidator`, `LeanBridge` |
| `storage` | ORM schema + repository facade | `Repository` |
| `task_manager` | task state machine, cooperative worker, guidance queue | `TaskManager`, `ResearchWorker`, `TaskState` |
| `reporting` | Markdown/JSON experiment reports | `ExperimentReport` |
| `web` | FastAPI app, routes, templates, static assets | `create_app` |

## The generation loop (`discovery/recursive_engine.py`)

One *generation* executes the full methodology:

1. **Knowledge assembly** — imported library + `discovered` theorems of the
   project (novelty-filtered by statement).
2. **Decomposition** — each proof text → validated `ProofStep` chain via the
   provider (`decompose_proof` prompt).
3. **Graph building** — theorems, hypotheses and steps become a `ProofGraph`;
   edges point *from what is needed* to *what is established*.
4. **Backward analysis** — from each theorem node backwards; every dependency
   classified `necessary` / `sufficient` / `unknown`.
5. **Convergence** — pairwise graph comparison; shared nodes ranked by how many
   proofs they appear in; convergence level classified.
6. **Generalization** — the provider proposes candidates given the shared nodes
   and the weak-hypothesis list; every candidate forced to `conjecture` status.
7. **Validation gauntlet** — structural → symbolic → numerical → adversarial →
   proof-chain (+ optional Lean). Refuted candidates keep their witnesses;
   validated ones become `discovered` theorems with genealogy, and feed the
   next generation.

## Storage schema (SQLite via SQLAlchemy)

| Table | Content |
|---|---|
| `projects` | one investigation: domain, library dir, config JSON |
| `experiments` | research lines inside a project; guidance queue lives here |
| `tasks` | executions: status, progress, generation, checkpoint JSON |
| `events` | activity log: `ai` / `math` / `validation` / `task` kinds |
| `theorems` | known + discovered theorems, hypotheses, genealogy sources |
| `proofs` | original text + decomposed steps |
| `dependencies` | theorem-to-theorem relations (who cites whom) |
| `candidates` | conjectures with level, strategy, shared nodes |
| `validations` | gauntlet outcomes per candidate |
| `discoveries` | the ledger: shared nodes, conjectures, refutations, theorems |

Design notes:

- **Checkpoints make tasks resumable**: `tasks.checkpoint_json` stores
  `next_generation` after each completed generation; a resumed task continues
  instead of re-paying for LLM calls.
- **Nothing is deleted by stopping**: cancel preserves all stored rows; only an
  explicit project delete cascades.
- SQLite keeps v0.1 dependency-free; the ORM is standard SQLAlchemy 2.0, so
  PostgreSQL is a URL change.

## Task lifecycle

```
CREATED → QUEUED → RUNNING ⇄ PAUSED → COMPLETED
                       │
                       ├→ CANCELLED (cooperative, results kept)
                       └→ FAILED    (error persisted)
```

- **Cooperative control**: the worker checks task state at checkpoints
  (between generations and around provider calls), never mid-call.
- **Guidance**: user instructions are stored on the experiment and pulled into
  the generation context at the next generation boundary.
- **In-process supervision (v0.1)**: worker threads inside the server process.
  The state machine and persistence are designed so a separate worker process
  (Redis/ARQ, Celery) can replace `TaskManager._spawn` without touching the
  engine.

## Validation gauntlet details

| Level | Mechanism | Can prove? | Can refute? |
|---|---|---|---|
| 1. structural | local heuristics (length, leftovers, domain vocabulary) | no | yes |
| 2. symbolic | SymPy identity/telescoping verification | yes (decidable fragment) | yes |
| 3. numerical | deterministic random-point sampling with witnesses | no | yes |
| 4a. adversarial | provider counterexample hunt (`find_counterexamples`) | no | yes |
| 4b. proof chain | provider writes decomposed proof; TheoSeeker checks completeness + connectivity | engine-verified | no |
| 4c. Lean 4 | generated statement skeleton elaborated by a local Lean + Mathlib | kernel-verified | yes |

A candidate is `proven` only via 4b (engine-verified, always reported as such)
or 4c (kernel-verified). Levels 2-3 passing alone leaves the candidate a
conjecture with evidence.

## The provider layer (family × protocol)

Two orthogonal decisions select the reasoning engine:

```
family ──── which provider: default base URL + env var for the key
              (deepseek, openai, anthropic, google, xai, mistral, qwen, custom, mock)
protocol ── which wire dialect TheoSeeker speaks:
              openai    POST {base}/chat/completions   (OpenAI SDK, JSON mode)
              anthropic POST {base}/v1/messages        (httpx, x-api-key header)
```

Resolution order (first non-empty wins):

| Piece | Order |
|---|---|
| family | per-project override > `settings.llm.family` |
| protocol | per-project override > `settings.llm.protocol` > the family's native dialect |
| base URL | per-project override > `settings.llm.base_url` > family catalog default (env var aware, protocol aware) |
| model | override > `settings.llm.model` > first catalog model of the family |
| API key | override > family's env var (`DEEPSEEK_API_KEY`, …) > `llm.deepseek.api_key` legacy |

Protocol-aware URL resolution matters for providers with dual endpoints:
DeepSeek serves OpenAI-compatible requests at `https://api.deepseek.com` and
Anthropic-compatible ones at `https://api.deepseek.com/anthropic`; when the
env override (`DEEPSEEK_API_BASE`) names the OpenAI endpoint and the user
switches dialect, the catalog maps to the Anthropic URL automatically. The
base URL field in Settings is always editable, so any proxy or self-hosted
endpoint overrides every default.

`LLMProvider.test_connection()` gives the Settings page its probe: build the
exact provider the form describes (with the form's key, without saving it)
and perform one real round-trip. The Anthropic client has no server-side JSON
mode, so it enforces JSON discipline client-side (system-prompt instruction,
thinking-block stripping, prelude stripping, repair parsing) — the same
schema validation as the OpenAI path.

The model catalog (`config/models.yaml` + `llm/model_catalog.py`) is a curated
convenience for the UI dropdowns; it never restricts input. Snapshots go
stale: "Test connection" and each provider's models endpoint are the live
source of truth.

## Security posture

- Server binds `127.0.0.1` only (configurable, local by default).
- API keys: environment / write-only settings form; never echoed in responses,
  never stored in the database. The connection probe uses the typed key for
  one request and never persists it.
- All state-changing routes are same-origin form posts; the workbench is a
  single-user local application.

## Extension points

- **New provider family** → add an entry in `config/models.yaml` (label,
  protocol, base URL, env var, models). If it speaks one of the two supported
  dialects — most do — no code is needed; otherwise implement `LLMProvider`
  and route it in `llm/factory.py`.
- **New domain** → add an entry in `config/domains.yaml`.
- **New prompt** → add to `config/prompts.yaml` with a version number.
- **New validation level** → add a method to `ProofValidator` between the
  existing levels.
- **Distributed tasks** → replace `TaskManager` threading with a queue worker;
  the repository contract stays unchanged.
- **New input format** → extend `ingestion/loader.py`.
