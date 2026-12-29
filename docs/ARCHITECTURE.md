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
| `ingestion` | theorem/proof loading (JSON + Markdown), statement canonicalization and semantic comparison (Unicode/LaTeX folding, synonym folding, quantifier-aware symbolic keys, ranking similarity) | `load_library`, `canonicalize`, `same_text`, `similarity` |
| `analysis` | decomposition (or reuse of curated steps), backward engine (necessary vs. sufficient), convergence detection, generalization, equivalence detection, hypothesis weakening | `ProofDecomposer`, `BackwardEngine`, `ConvergenceDetector`, `Generalizer`, `split_iff`, `HypothesisWeakener` |
| `graph` | logical dependency graphs, retrospection, exporters (JSON/GraphML/Mermaid) | `ProofGraph`, `GraphBuilder` |
| `discovery` | the generation loop, novelty checks (canonical keys, near-duplicate review), genealogy hygiene, budget stops, approval gate | `RecursiveDiscoveryEngine` |
| `verification` | structural / symbolic / numerical / adversarial / proof-chain / Lean levels; hypothesis parsing and witness search | `ProofValidator`, `HypothesisSet`, `find_counterexample`, `LeanBridge` |
| `graph` | logical dependency graphs, cycle-safe construction, SVG/Mermaid/GraphML export | `ProofGraph`, `GraphBuilder`, `to_svg` |
| `llm` (budget) | call/token budget enforcement around any provider | `Budget`, `BudgetedProvider`, `BudgetExhausted` |
| `storage` | ORM schema, in-place SQLite migration, repository facade | `Repository`, `migrate_sqlite` |
| `task_manager` | task state machine (incl. `AWAITING_APPROVAL`), cooperative worker with in-generation checkpoints and the approval gate, guidance queue | `TaskManager`, `ResearchWorker`, `TaskState` |
| `reporting` | Markdown/JSON experiment reports | `ExperimentReport` |
| `web` | FastAPI app, routes, templates, static assets | `create_app` |

## The generation loop (`discovery/recursive_engine.py`)

One *generation* executes the full methodology:

1. **Knowledge assembly** — imported library + `discovered` theorems of the
   project (novelty-filtered by statement).
2. **Decomposition** — each proof text → validated `ProofStep` chain via the
   provider (`decompose_proof` prompt); proofs that ship curated `steps` in
   JSON are used as they are. The library is loaded **once** per generation
   (theorem ids are generated at load time).
3. **Graph building** — theorems, hypotheses and steps become a `ProofGraph`;
   edges point *from what is needed* to *what is established*.
4. **Backward analysis** — from each theorem node backwards; every dependency
   classified `necessary` / `sufficient` / `unknown`.
5. **Convergence** — pairwise graph comparison on cached canonical keys; shared
   nodes ranked by how many proofs they appear in; convergence level classified.
   Theorems whose statements are the same symbolic identity are grouped into
   equivalence classes.
6. **Generalization** — the provider proposes candidates given the shared nodes
   and the weak-hypothesis list; every candidate forced to `conjecture` status.
   In supervised experiments an approval gate parks the task until the user
   has approved or rejected each candidate (`AWAITING_APPROVAL`).
7. **Validation gauntlet** — structural → symbolic → numerical → adversarial →
   proof-chain (+ optional Lean), then hypothesis weakening of the candidate.
   Refuted candidates keep their witnesses; validated ones become `discovered`
   theorems with genealogy (domain and hypotheses preserved), and feed the
   next generation. Checkpoints are honoured between theorems and between
   candidates; an exhausted API budget stops the generation at a checkpoint.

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
| `validations` | gauntlet outcomes per candidate (witnesses, objections, per-direction results, proof origin) |
| `discoveries` | the ledger: shared nodes, conjectures, refutations, rejections, equivalences, weakening results, review items, theorems |

Design notes:

- **In-place migration**: opening a v0.1 database adds the v0.2 columns with
  `ALTER TABLE` (`migrate_sqlite`); nothing is lost.
- **Cascading deletes**: deleting a project removes its experiments, tasks,
  events, theorems (with proofs), candidates (with validations), dependencies
  and discoveries.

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
                       │ │
                       │ └→ AWAITING_APPROVAL → RUNNING (candidates decided by the user)
                       ├→ CANCELLED (cooperative, results kept)
                       └→ FAILED    (error persisted)
```

- **Cooperative control**: the worker checks task state at checkpoints —
  between generations, between theorems and between candidates (the engine
  calls back through `checkpoint=`), never mid-call.
- **Guidance**: user instructions are stored on the experiment and pulled into
  the generation context at the next generation boundary.
- **In-process supervision (v0.1)**: worker threads inside the server process.
  The state machine and persistence are designed so a separate worker process
  (Redis/ARQ, Celery) can replace `TaskManager._spawn` without touching the
  engine.

## Validation gauntlet details

| Level | Mechanism | Can prove? | Can refute? |
|---|---|---|---|
| 1. structural | local heuristics (length, leftovers, domain vocabulary) | no | no — failure is `malformed` (rejected), not a refutation |
| 2. symbolic | SymPy identity/telescoping verification with hypothesis assumptions; refutation only with a hypothesis-consistent witness | yes (decidable fragment) | yes |
| 3. numerical | deterministic sampling from the hypotheses' domain with witnesses | no | yes |
| 4a. adversarial | provider counterexample hunt (`find_counterexamples`); only *high* confidence refutes, weaker objections are recorded and withhold `proven` | no | yes |
| 4b. proof chain | provider writes a decomposed proof per direction; TheoSeeker checks completeness, gaplessness and that every citation names an earlier step | engine-verified | no |
| 4c. Lean 4 | generated statement skeleton elaborated by a local Lean + Mathlib | kernel-verified | yes |

A candidate is `proven` only via 4b (`proof_origin: engine`) or 4c
(`proof_origin: lean`). Levels 2-3 passing alone leaves the candidate a
conjecture with evidence. An equivalence proven in one direction only yields
that implication as a theorem; the converse stays a conjecture.

After the gauntlet, each hypothesis of a non-refuted candidate is dropped in
turn (`HypothesisWeakener`) and the variant validated: a refuted variant marks
the hypothesis **necessary**, a proven variant marks it **redundant**. The
finding is recorded on the parent theorem and as a `weakening` entry in the
ledger.

| Novelty verdict | Condition | Outcome |
|---|---|---|
| `duplicate` | same normalized statement *and* hypotheses, or same symbolic identity | not recorded |
| `near_duplicate` | same statement under different hypotheses, or token similarity ≥ 0.85 with a known theorem | recorded as a `review` item, never as a theorem |
| `novel` | otherwise | `discovered` theorem with genealogy |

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
- **New hypothesis constraints** → extend the patterns in
  `verification/hypotheses.py` (sign, integrality, bounds, intervals, nonzero
  today); every new pattern needs a test proving both that sampling honours it
  and that witnesses violating it are rejected.
- **New input format** → extend `ingestion/loader.py`.
