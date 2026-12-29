<div align="left">
<img src="theoseeker.png" width="358">
</div>

**Reverse Engineering & Mathematical Discovery**

*Seek theorems you never conjectured — by reverse-engineering the proofs you already have.*

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)[![License: MIT](https://img.shields.io/badge/license-MIT-green)](./LICENSE)[![Tests](https://img.shields.io/badge/tests-pytest-brightgreen)](./tests)[![Code style: Ruff](https://img.shields.io/badge/code%20style-ruff-black)](https://github.com/astral-sh/ruff)[![Changelog](https://img.shields.io/badge/changelog-0.2.0-blue)](./CHANGELOG.md)



---

## What is TheoSeeker?

TheoSeeker is an open-source research workbench for **discovering, generalizing, and validating mathematical
theorems** through a methodology we call **Reverse Engineering of Proofs** (also described as *theorem
discovery by retrospective convergence*).

Instead of the traditional path — state a conjecture, then try to prove it — TheoSeeker inverts the
direction of research:

```
Known theorems  ─▶  Shared structures  ─▶  General principle  ─▶  New theorems
```

The system starts from the **final steps of existing proofs**, walks the logical dependency graph
**backwards**, identifies **common nodes** where independent proofs converge, and uses those convergences
as seeds for **generalization**: formulating broader principles that may unify several known results and
even yield theorems that were never conjectured before.

The reasoning engine (DeepSeek, OpenAI, Anthropic, Google, xAI, Mistral, Qwen or any
OpenAI-/Anthropic-compatible endpoint) is **not** the mathematical system. TheoSeeker owns the
procedure: it builds the proof graphs, manages hypotheses, detects convergences, and validates results.
The engine is one pluggable *reasoning engine* that helps interpret proofs and propose candidate
generalizations — never the arbiter of mathematical truth. Unverified statements are always stored as
**conjectures**, never as theorems.

### Highlights

- **Retrospective proof analysis** — decompose proofs into steps, reconstruct logical dependency graphs,
  and traverse them backwards from conclusions to assumptions.
- **Convergence detection** — find shared nodes and structures across proofs of apparently independent
  results (with semantic matching, not mere textual similarity).
- **Generalization engine** — propose weaker hypotheses, object/condition/structure generalizations, and
  equivalence candidates, each traceable to its sources.
- **Multi-level validation** — structural checks, symbolic verification (SymPy), numerical
  counterexample search, and an optional Lean 4 bridge. A candidate becomes a theorem only when a proof
  is verified.
- **Honest by construction** *(new in v0.2)* — refutations must come with a counterexample that
  satisfies the statement's hypotheses; ill-formed statements are *rejected*, never recorded as
  refuted; only high-confidence engine objections refute; proof chains must be gapless; an "if and
  only if" is proven one direction at a time.
- **Hypothesis weakening** *(new)* — each hypothesis is dropped in turn and the variant validated:
  a refuted variant shows the hypothesis was *necessary*, a proven one that it was *redundant*.
- **Equivalence & semantic comparison** *(new)* — `iff` statements are split into their two
  implications; statements are compared after folding Unicode/LaTeX notation and logical synonyms;
  symbolically identical theorems are grouped.
- **Bounded and supervised** *(new)* — the API budget is enforced (the run stops at a checkpoint and
  keeps partial results); in supervised mode the task waits for your approval of each candidate.
- **Proof graphs in the browser** *(new)* — a Graphs page renders every dependency graph as SVG,
  highlighting convergence nodes, with Mermaid and GraphML exports.
- **Any provider, any dialect** — pick a model family from the Settings catalog (or type any model ID
  and any base URL), choose the request/response method (OpenAI chat completions or Anthropic
  Messages), and verify your choice with the built-in connection test.
- **Recursive discovery** — validated theorems feed back into the knowledge base and become input for the
  next discovery generation (`T_{n+1} = F(T_n, K_n)`).
- **Discovery genealogy** — every result records where it came from: source theorems, common nodes,
  generalization path, validation evidence.
- **Mathematical fertility metric** — score theorems by how much new mathematics they help generate,
  to prioritize exploration.
- **Human guidance** — pause, resume, steer, and approve: you direct the research, the system executes.
- **Local web workbench** — a dark-themed UI at `http://127.0.0.1:8000` to create projects, run
  experiments, monitor reasoning activity, and browse discoveries.
- **Runs fully offline** — a deterministic `MockLLM` provider lets the whole pipeline run (and be tested)
  without any API key.

## The methodology in one minute

1. **Select** proven theorems of a mathematical domain (e.g. real analysis).
2. **Decompose** their proofs into logical steps with explicit dependencies.
3. **Regress** — walk each proof graph backwards, extracting the conditions each step truly needs.
4. **Converge** — detect nodes shared by different proofs (e.g. *compactness* appearing inside
   Bolzano–Weierstrass, Heine–Cantor, and *continuous image of a compact is compact*).
5. **Generalize** — strip the particulars, weaken hypotheses, propose a broader principle
   (e.g. *a metric space is compact iff it is complete and totally bounded*).
6. **Validate** — refute with counterexamples, verify symbolically/numerically, and (optionally) prove
   formally in Lean 4.
7. **Recurs** — validated results re-enter the knowledge base as raw material for the next generation.

> The node where several independent proofs converge is a privileged candidate for a more general
> mathematical principle. — *principle of retrospective convergence*

## Quick start

```bash
# 1. Clone
git clone https://github.com/Justo-Tapiador/TheoSeeker.git
cd TheoSeeker

# 2. Create environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Install (editable, with dev tools)
pip install -e ".[dev]"

# 4. Configure (optional — MockLLM works out of the box)
cp .env.example .env             # then edit DEEPSEEK_API_KEY if you have one

# 5. Run the tests
pytest

# 6. Launch the web workbench
python scripts/start_server.py
# open http://127.0.0.1:8000
```
### Quick start (Windows / PowerShell)

> The general quick start above uses bash. On Windows, follow these equivalent steps in PowerShell.

```powershell
# 1. Clone
git clone https://github.com/Justo-Tapiador/TheoSeeker.git
cd TheoSeeker

# 2. Create virtual environment (Python 3.11+ required)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
# If you get an ExecutionPolicy error, run this once and retry:
#   Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser

# 3. Install (editable, with dev tools)
pip install -e ".[dev]"

# 4. Configure (optional — MockLLM works out of the box)
Copy-Item .env.example .env   # then edit DEEPSEEK_API_KEY if you have one

# 5. Run the tests
pytest

# 6. Launch the web workbench
python scripts/start_server.py
# open http://127.0.0.1:8000
```

Run an experiment from the CLI (single line — PowerShell does not support `\` line continuations):

```powershell
python -m theoseeker.main --domain real_analysis --input examples/real_analysis --generations 2 --provider mock
```

### Run an experiment from the CLI

```bash
python -m theoseeker.main \
    --domain real_analysis \
    --input examples/real_analysis \
    --generations 2 \
    --provider mock
```

### Or in one Python snippet

```python
from theoseeker.core.pipeline import run_experiment

report = run_experiment(
    domain="real_analysis",
    input_dir="examples/real_analysis",
    provider="mock",
    max_generations=1,
)
print(report.summary())
```

## The web workbench

TheoSeeker ships with a local FastAPI + Jinja2 web UI (dark theme by default) that is the control
center of the system — not just a dashboard. The interface never executes mathematical reasoning itself;
it sends commands to the task manager, which drives the Python engine. Close the browser tab and your
experiment keeps running.

| Section        | What you do there                                                        |
| -------------- | ------------------------------------------------------------------------- |
| **Dashboard**  | Overview of projects, active experiments, discoveries, recent activity   |
| **Projects**   | Create research projects via a form (domain, strategy, validation, budget) |
| **Experiments**| Define experiments inside a project, launch tasks, guide them live        |
| **Graphs**     | Explore proof dependency graphs as SVG, with convergence nodes highlighted; export Mermaid/GraphML |
| **Discoveries**| Browse conjectures, refuted candidates, validated theorems, genealogy     |
| **Settings**   | Configure LLM provider, model, budgets, logging, validation backends (persisted to `data/settings.local.yaml`) |

Every task supports the full research lifecycle:

```
CREATED → QUEUED → RUNNING ⇄ PAUSED → COMPLETED | CANCELLED | FAILED
                     ▲                        │
                     └── guidance & approvals ─┘
```

While a task runs you can **pause** it at the next safe checkpoint (checked between theorems and
between candidates), **guide** it with natural-language instructions ("*don't generalize to
topological spaces yet; first try weakening the hypotheses within metric spaces*"), **approve or
reject** proposed generalizations (experiments in *supervised* mode park in `AWAITING_APPROVAL` until
you decide), or **stop** it while keeping all partial results.

## Configuration

Global settings live in `config/settings.yaml`; per-project settings override them. The web UI's
Settings page edits the same values. Secrets go in `.env` (never committed).

```yaml
llm:
  family: deepseek         # deepseek | openai | anthropic | google | xai | mistral | qwen | custom | mock
  protocol: ""             # "" = family native dialect; openai | anthropic to force
  model: deepseek-flash    # any ID your endpoint accepts
  base_url: ""             # "" = family default; always editable in the UI
  temperature: 1.0
  max_tokens: 8192
  request_timeout_seconds: 120
  max_retries: 3
discovery:
  max_generations: 3
  max_candidates_per_generation: 8
  api_budget_calls: 500   # enforced since v0.2: the run stops at a checkpoint when reached
  hypothesis_weakening: true   # v0.2: drop each hypothesis and validate the variant
  max_weakened_variants: 3
  require_approval_for: [generalization, new_generation]   # supervised mode gates these stages
validation:
  symbolic: true
  numerical: true          # v0.2: evaluation points come from the hypotheses' domain
  lean: false             # requires a local Lean 4 + Mathlib installation
  objections_block_proof: true   # v0.2: reviewer objections below "high" withhold "proven"
web:
  host: 127.0.0.1
  port: 8000
```

### Model families, protocols and URLs

The Settings page picks the reasoning engine from a curated catalog in
[`config/models.yaml`](./config/models.yaml) — **DeepSeek** (`deepseek-flash`, `deepseek-v4-pro`, …),
**OpenAI** (GPT-6.x family), **Anthropic** (Claude 5.x), **Google** (Gemini 4.x), **xAI** (Grok 4.x),
**Mistral**, **Qwen**, a **custom** family for any other endpoint, and the offline **mock**. The
catalog is a convenience, never a cage: you can type any model ID and any base URL.

Two orthogonal choices control how TheoSeeker talks to the engine:

| Choice | Meaning | Example |
| --- | --- | --- |
| **Family** | Provider: default base URL + which env var holds the key (`DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, …) | `deepseek` |
| **Protocol** | The request/response method: OpenAI chat completions or Anthropic Messages | `anthropic` |

Providers can offer both dialects — DeepSeek's Anthropic-compatible endpoint is
`https://api.deepseek.com/anthropic` — so switching protocol switches the URL automatically (the
field is always editable). The **Test connection** button probes the exact configuration in the form,
saved or not, with one real round-trip; it never stores the key you type.

Catalog snapshots go stale; "Test connection" and each provider's own models endpoint are the live
source of truth for what your key can call.

## Repository layout

```
TheoSeeker/
├── config/                 # settings, domains, prompts, model catalog (YAML)
├── data/                   # runtime data: projects, knowledge base, discoveries
├── docs/                   # methodology and architecture deep-dives
├── examples/               # curated theorem/proof libraries (real analysis, number theory)
├── scripts/                # start_server, run_experiment, CLI helpers
├── src/theoseeker/
│   ├── core/               # models, domain registry, experiment pipeline
│   ├── llm/                # provider interface: OpenAI & Anthropic protocols, catalog, mock
│   ├── ingestion/          # loading and normalizing theorems & proofs (Markdown/JSON)
│   ├── analysis/           # decomposition, backward engine, convergence, generalizer
│   ├── graph/              # logical dependency graphs (NetworkX) + exporters
│   ├── discovery/          # candidate generation, counterexamples, recursive engine
│   ├── verification/       # structural / symbolic / numerical validation, Lean bridge
│   ├── storage/            # SQLAlchemy repository + knowledge store (SQLite)
│   ├── task_manager/       # task states, checkpoints, worker, guidance, event log
│   ├── reporting/          # experiment reports (Markdown / JSON)
│   └── web/                # FastAPI app, routes, templates, static assets
├── tests/                  # unit + integration test suite
├── CHANGELOG.md            # release history (Keep a Changelog format)
└── pyproject.toml
```

## Documentation

- [`docs/METHODOLOGY.md`](./docs/METHODOLOGY.md) — the mathematical methodology in depth: the six
  operations, the principle of retrospective convergence, generative recursion, fertility.
- [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) — modules, data flow, database schema, task lifecycle.
- [`CHANGELOG.md`](./CHANGELOG.md) — what changed in each release (v0.2.0 fixes and features).
- [`examples/real_analysis/`](./examples/real_analysis) — the worked case study: from Bolzano–Weierstrass,
  Heine–Cantor and compactness of the continuous image to the metric characterization of compactness.

## Roadmap

| Version | Goal |
| ------- | ---- |
| v0.1 | MVP: ingestion → decomposition → graphs → convergence → candidates |
| v0.2 | Semantic comparison of propositions; hypothesis weakening; equivalence detection — **released** (see [CHANGELOG](./CHANGELOG.md)), together with a hypothesis-aware, witness-backed validation gauntlet, enforced API budgets, supervised approvals and the Graphs page |
| v0.3 | Lean 4 / Mathlib integration; verified-proof registry |
| v0.4 | Recursive generations at scale; redundancy pruning; fertility-based prioritization |
| v1.0 | Multi-domain knowledge base; pluggable AI providers; interdisciplinary graphs |

## Security notes

The web server binds to `127.0.0.1` only. API keys are read from `.env` or the settings page and are
never returned in full by the server, never written to disk, and never committed to the repository;
the other engine settings edited in the UI are persisted to `data/settings.local.yaml` (git-ignored).
Cancelled tasks preserve all partial results — stopping an experiment never deletes its discoveries.

### What "proven" means here

A candidate marked `proven` has a complete, gapless proof chain written by the reasoning engine and
checked structurally by TheoSeeker (`proof_origin: engine`), or has been elaborated by a local Lean 4
kernel (`proof_origin: lean`). The engine is never the arbiter of truth: reports always state the
origin, and formal verification remains recommended for anything you intend to rely on.

## License

[MIT](./LICENSE) — contributions welcome! See [`CONTRIBUTING.md`](./CONTRIBUTING.md).

## Attribution

TheoSeeker implements the *reverse engineering of proofs* methodology developed in conversation between
[Justo Tapiador](https://github.com/Justo-Tapiador) and an AI assistant. The LLM proposes; verification
disposes.
