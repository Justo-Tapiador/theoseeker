# Contributing to TheoSeeker

Thanks for your interest in improving TheoSeeker — an open workbench for
discovering mathematics by reverse engineering proofs.

## Ground rules (the mathematical ones)

These matter more than style:

1. **Never present unverified statements as theorems.** Every new result enters
   the knowledge base as a conjecture; only the validation gauntlet (or Lean)
   promotes it. If you touch `verification/` or `discovery/`, keep that invariant.
2. **Textual similarity is never equivalence.** Convergence detection may only
   count structural (symbolically canonicalized) matches; textual matches are
   review candidates.
3. **Keep genealogy.** Any new result must record its sources, shared nodes and
   validation evidence. A discovery without provenance is a bug.
4. **The provider is pluggable and distrusted.** No module outside `llm/` may
   import a concrete provider, and no engine response is trusted without schema
   validation.
5. **Novelty check.** A theorem already in the library must never be recorded
   as a new discovery, however it was re-derived. Candidates that merely
   resemble a known theorem are held for review (`review` entries), not
   recorded as theorems.
6. **Refutations carry a witness that satisfies the hypotheses.** No level may
   mark a candidate `refuted` without a concrete counterexample consistent with
   every parsed hypothesis; when none is found, the verdict is *undecided*.
7. **Ill-formed is not false.** Structural failures are `malformed` (rejected)
   and never enter the ledger as refutations.
8. **Equivalences are proven per direction.** An `iff` candidate is `proven`
   only with a complete proof of each implication; one direction yields that
   implication as a theorem and leaves the converse open.

## Development setup

```bash
git clone https://github.com/Justo-Tapiador/TheoSeeker.git
cd TheoSeeker
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Running the checks

```bash
pytest                     # full suite (mock provider; no API key needed)
pytest --cov=theoseeker    # with coverage
ruff check src tests        # lint
mypy src                   # type check (best effort; sympy stubs are partial)
python scripts/demo_offline.py   # end-to-end offline demo
python scripts/start_server.py   # the workbench at 127.0.0.1:8000
```

The whole test suite runs offline against `MockLLM`. Please keep it that way:
tests that need a real API key cannot run in CI and will be rejected.

## Making changes

1. Open an issue describing the bug or the feature (especially for anything
   touching the methodology invariants above).
2. Branch: `fix/...` or `feat/...`.
3. Small, focused commits; tests for every new behaviour.
4. `pytest` and `ruff` clean before you push.
5. PRs describe *what changed* and *why*, in English.

## Areas that especially welcome contributions

- **New theorem libraries** under `examples/` (please include proof texts and,
   where possible, references).
- **New domains** in `config/domains.yaml` with a curated concept list.
- **Symbolic verification fragments**: extend `verification/symbolic.py` to
   decide more statement families with SymPy (each new fragment needs tests
   proving both directions: accepted identities and rejected non-identities,
   the latter with a hypothesis-consistent witness).
- **Hypothesis constraints**: teach `verification/hypotheses.py` to parse more
  prose conditions (divisibility, primes, monotonicity...) so the checkers can
  honour them; a constraint the checker cannot parse is simply ignored.
- **Lean 4 bridge**: richer statement translation in `verification/lean_bridge.py`.
- **Semantic node matching**: anything that improves convergence detection
   beyond canonicalization, as long as it respects rule 2.

## Reporting a mathematical bug

If TheoSeeker marks something `proven` that is false, or `refuted` that is
true, that is a **critical bug**: open an issue with the exact statement, the
provider used, and the stored event log. The whole point of the project is
that its honesty mechanisms actually work.
