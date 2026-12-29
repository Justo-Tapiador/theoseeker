# Changelog

All notable changes to TheoSeeker are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); the project uses
[semantic versioning](https://semver.org/).

## [0.2.0] — 2026-12-29

v0.2 delivers the roadmap items of the README — *semantic comparison of
propositions, hypothesis weakening, equivalence detection* — and, above all,
a validation gauntlet that is honest in the places where v0.1 could be wrong.

### Fixed — honesty of the validation gauntlet

- **Refutations respect the hypotheses.** The symbolic and numerical levels
  now parse the candidate's hypotheses (`n is a positive integer`, `a, b > 0`,
  `x in [0,1]`, `n >= 2`, `a != 0`, …), build assumption-carrying SymPy
  symbols from them and draw evaluation points *inside* that domain. A
  counterexample is reported only when it satisfies every parsed hypothesis.
  v0.1 refuted `sqrt(a*b) = sqrt(a)*sqrt(b)` — true for positive `a, b` —
  because it ignored the hypotheses (`verification/hypotheses.py`,
  `verification/witnesses.py`).
- **Symbolic refutation needs a witness.** A non-zero simplified difference is
  no longer an automatic `False`; the level looks for a concrete
  hypothesis-consistent counterexample and otherwise reports *undecided*
  (`None`), which is never evidence against a candidate.
- **Ill-formed ≠ refuted.** Candidates that fail structural validation are
  `malformed` (rejected) instead of `refuted`; they no longer enter the
  discoveries ledger as mathematical refutations.
- **Adversarial objections have grades.** Only a *high-confidence* engine
  refutation refutes. Weaker objections are recorded on the result and, by
  default, withhold promotion to `proven` (`validation.objections_block_proof`).
- **Proof chains must be gapless.** Every step must cite earlier steps only;
  dangling, forward or self citations are gaps (`check_proof_chain`).
- **Equivalences are proven per direction.** An "if and only if" candidate
  requires one complete proof per direction. A proof of one direction yields
  *that implication* as a theorem and records the converse as an open
  conjecture — never the whole equivalence as proven.
- **Near-duplicates wait for a human.** Validated candidates that restate a
  known theorem (same normalized statement, or token similarity ≥ 0.85) are
  recorded as *review* items, not as discoveries. The novelty check uses
  canonical keys instead of raw string equality.

### Fixed — defects found while reading v0.1

- **Proof texts never reached the engine.** The library was loaded twice per
  generation and theorem ids are random per load, so Markdown proofs never
  matched their theorems and the reasoning engine was sent an *empty* proof
  for every Markdown library. The library is now loaded once per generation.
- **Structured JSON proofs were discarded** (the engine re-decomposed empty
  text) and crashed the loader when no `proof_id` was given. Curated steps
  are now used as they are, with no engine call.
- **Finite sums were rejected as ill-formed**: `{` and `}` were treated as
  Markdown artifacts, so every `sum_{k=1}^{n}` statement was refused by the
  structural level.
- **Discovered theorems lost their domain and hypotheses**, and genealogy kept
  source ids that named no theorem. Both are preserved; only real theorem ids
  enter the genealogy.
- **Cyclic decompositions crashed the backward walk** (`NetworkXUnfeasible`)
  when the engine cited a later step. `GraphBuilder` refuses cycle-creating
  edges and reports the defect as a missing justification; steps that do not
  contribute to the conclusion are reported as open questions.
- **Deleting a project left orphans**: theorems, candidates and discoveries
  survived the delete. Deletion now cascades to everything the project owns.
- **Convergence was miscounted**: `convergence_degree` was always 1.0, the
  same lemma could appear under several entries, and the scan ran one SymPy
  simplification per node *pair*. Keys are now cached per node; the degree is
  the fraction of distinct nodes that are shared.
- **GraphML export failed** on real proof graphs (list attributes) and the
  route order hid the Mermaid/GraphML endpoints.
- **Loader**: `proof_id` generation; `data/theoseeker.db` from v0.1 is migrated
  in place on first open (new columns are added with `ALTER TABLE`).

### Added — methodology (the README roadmap for v0.2)

- **Semantic comparison of statements** (`ingestion/normalizer.py`): Unicode
  and LaTeX mathematics are folded to one vocabulary (`∀`/`\forall`, `≤`/`\leq`,
  `×`/`\cdot`, superscripts…), logical synonyms are folded (`if and only if`,
  `⟺`, `exactly when` → `iff`), discourse prefixes are stripped, and quantifier
  prefixes are removed before the symbolic route so quantified identities get a
  symbolic key. `similarity()` (token Jaccard) is a *ranking* signal only.
- **Hypothesis weakening by ablation** (`analysis/weakening.py`): each
  hypothesis of a candidate is dropped in turn and the variant is validated. A
  *refuted* variant proves the dropped hypothesis **necessary** (with the
  counterexample); a *proven* variant proves it **redundant**. Results are
  recorded against the parent theorem (`necessary` flags) and in the
  discoveries ledger as `weakening` entries. This gives the backward engine's
  "necessary vs. sufficient" question a mechanical partial answer.
- **Equivalence detection** (`analysis/equivalence.py`): `iff` statements are
  split into directions; theorems whose statements are the same *symbolic*
  identity are grouped into equivalence classes (prose is never declared
  equivalent).

### Added — operations and workbench

- **API budget is enforced.** `discovery.api_budget_calls` and
  `api_budget_tokens` existed in v0.1 settings but nothing read them. The
  provider is wrapped in `BudgetedProvider`; when the budget is spent the
  generation stops at a checkpoint and keeps every partial result.
- **Checkpoints between candidates and theorems**: pause and cancel requests
  now land inside a generation (v0.1 only checked between generations, despite
  what its docstring said).
- **Human approval in supervised mode**: the new task state
  `AWAITING_APPROVAL` parks a supervised task when candidates are proposed; the
  monitor page shows each candidate with Approve/Reject, and the task resumes
  with the approved ones. `discovery.require_approval_for` selects the gated
  stages.
- **Graphs page** (`/graphs`): server-rendered SVG of every stored proof graph
  — hypotheses at the bottom, theorem at the top, convergence nodes with an
  amber halo — plus Mermaid and GraphML exports. No CDN, works offline.
- **Settings persist**: engine settings edited in the web UI are written to
  `data/settings.local.yaml` (never the API key) and survive a restart.
- **Reports** carry the new evidence: counterexample witnesses, open
  conjectures with reviewer objections, rejected candidates, equivalence
  splits, hypothesis necessity, near-duplicates held for review and the
  budget used.
- **Domain-aware `MockLLM`**: the offline demo now exhibits genuine
  convergences (Bolzano–Weierstrass shared by three compactness proofs; the
  prime-divisor lemma shared by four Euclid-type proofs; one identity written
  two ways) and every validation outcome (symbolically proven, refuted with
  witness, equivalence proven in one direction, restatement caught by the
  novelty check, adversarial refutation, incomplete proof left open).
- **Packaging**: `config/` ships inside the wheel and runtime data falls back
  to `~/.theoseeker`, so a non-editable install works; `httpx` is declared as a
  runtime dependency (v0.1's Anthropic-protocol client imported it although it
  was only a dev dependency, so a plain `pip install theoseeker` could not
  import the CLI); Python 3.13 in CI.

### Changed

- `RecursiveDiscoveryEngine.run_generation` accepts `checkpoint=` and
  `approval=` callables; `ProofDecomposer.decompose` takes the `Proof` object
  (text **or** curated steps) instead of bare text.
- `verify_candidate_symbolically` / `probe_candidate_numerically` accept
  `hypotheses=`; `ValidationStatus` gains `MALFORMED`; `TaskState` gains
  `AWAITING_APPROVAL`; discovery kinds gain `rejected`, `equivalence`,
  `weakening`, `review`.
- `ValidationResult` gains `witnesses`, `objections`, `directions`,
  `proof_origin`; `GeneralizationCandidate` gains `approval_status`,
  `parent_candidate_id`, `weakening_of`, `direction`.

### Tests

The suite grew from 110 to 202 tests, all offline. New suites cover the
hypothesis parser, the hypothesis-aware symbolic/numerical levels, the
adversarial confidence policy, proof-chain defects, per-direction equivalence
proofs, the normalizer, equivalence splitting, weakening, budgets, graph
rendering/exports, the engine's honesty rules, the approval gate, the SQLite
migration, cascading deletes and the new pages.

## [0.1.0]

Initial public release: ingestion → decomposition → graphs → backward
analysis → convergence → candidates → validation → recursive generations,
with the FastAPI workbench and the offline `MockLLM`.
