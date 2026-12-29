# The TheoSeeker Methodology

**Reverse Engineering of Proofs — theorem discovery by retrospective convergence**

This document describes the mathematical methodology TheoSeeker implements: not
the code, the *idea*. It originated in a research conversation between
[Justo Tapiador](https://github.com/Justo-Tapiador) and an AI assistant, and is
implemented here as a reproducible, testable system.

---

## 1. Inverting the direction of mathematical research

The traditional path of mathematics is progressive:

$$H_1, H_2, \ldots, H_n \Longrightarrow T$$

You state a conjecture (the hypotheses plus a hoped-for conclusion) and search
for the chain of reasoning that proves it. TheoSeeker runs the pipeline in the
opposite direction:

$$T \Longleftarrow L_1, L_2 \Longleftarrow P_1, P_2, P_3 \Longleftarrow \cdots$$

Start from the **final steps of proofs you already have**, walk the logical
dependencies backwards, and look for the places where the backward paths of
*apparently independent* proofs meet. Those meeting points are the seeds of
new mathematics:

$$\boxed{\text{known results} \rightarrow \text{shared structures} \rightarrow \text{general principle} \rightarrow \text{new theorems}}$$

This is not magic and not a proof technique by itself. It is a *discovery
heuristic* grounded in the observation that when several independent proofs keep
needing the same property, that property is a privileged candidate for a
principle they are all silently instances of.

## 2. The principle of retrospective convergence

> When different proofs of apparently independent mathematical results converge
> retrospectively on the same logical structure, that structure is a privileged
> candidate for formulating a more general mathematical principle.

This is a methodological hypothesis about how to *find* theorems, not a theorem
about mathematics. TheoSeeker operationalizes it with three convergence levels:

| Level | Meaning | Detected as |
|---|---|---|
| **Local** | two proofs share a lemma | a shared node in 2 graphs |
| **Structural** | different lemmas reduce to one abstract property | shared nodes across 3+ proofs |
| **Generative** | the shared property already yields new results | symbolically identical shared nodes across 3+ proofs |

## 3. The six operations

| # | Operation | What it does | Module |
|---|---|---|---|
| 0 | Domain selection | the mathematical field is a *mandatory input* conditioning everything else | `core/domain.py` |
| 1 | Selection | choose proofs and their final steps | `ingestion/loader.py` |
| 2 | Regression | identify the conditions each step truly needs, backwards | `analysis/backward_engine.py` |
| 3 | Decomposition | split conditions into earlier propositions | `analysis/proof_decomposer.py` |
| 4 | Convergence | find common nodes across dependency chains | `analysis/convergence.py` |
| 5 | Generalization | seek the property that subsumes the common nodes | `analysis/generalizer.py` |
| 6 | Validation | formulate and verify the candidate theorem | `verification/*` |

### 3.1 Necessary vs. sufficient: the honesty rule

Walking backwards from a conclusion does **not** make the conditions you find
*necessary*. Retro-analysis mostly surfaces *sufficient* conditions; deciding
which of them are genuinely necessary is exactly the research question.
TheoSeeker therefore tags every dependency as `necessary`, `sufficient` or
`unknown`, and the generalizer receives the "merely sufficient" hypotheses as
the prime suspects for weakening. This distinction is the difference between a
promising intuition and a proof, and the system refuses to blur it.

#### 3.1.1 Necessity by ablation (v0.2)

For a candidate that can be validated, part of the necessity question has a
mechanical answer. Drop one hypothesis $H_i$ and validate the weakened
statement $H_1, \dots, H_{i-1}, H_{i+1}, \dots, H_n \Rightarrow T$:

- if a **counterexample** $w$ is found — one that satisfies every remaining
  hypothesis — then $H_i$ is *necessary* for $T$ as stated: $w$ is a proof that
  the other hypotheses do not suffice;
- if the weakened statement is **proven**, $H_i$ was *redundant*: a strictly
  more general theorem holds;
- otherwise the question stays open, and the hypothesis is recorded as
  "possibly redundant" — no claim either way.

This is exactly the retro-analysis question ("which conditions does this step
*really* need?") answered by experiment rather than by introspection, and it
produces the sharpest kind of evidence: a witness.

### 3.2 The domain is data, not a label

Module 0 is not a tag. It conditions every other module: which concepts are
recognized (group? subsequence? open cover?), which proof techniques are
admissible, which generalizations are even meaningful. A node may belong to
several domains at once — the same inequality can be an analysis fact, an
algebra fact and a number theory fact — and the graph keeps the full domain
list, not a single label.

## 4. Two worked examples

### 4.1 Compactness (real analysis)

Take three classical results: **Bolzano-Weierstrass** (bounded sequences have
convergent subsequences), **Heine-Cantor** (continuous on compact implies
uniformly continuous), and **compactness of the continuous image**.

- Backwards from Bolzano-Weierstrass: nested intervals → completeness → *a
  compactness-type extraction of convergent subsequences*.
- Backwards from Heine-Cantor: contradiction sequences → convergent
  subsequence → *the same extraction*.
- Backwards from the compact image: open covers → finite subcovers → *compactness
  again, in cover language*.

The three retrospective paths converge on one structure: *extracting finite
information from an infinite setting*. Asking what single property powers both
subsequence extraction and finite subcovers in metric spaces leads to the
candidate:

> **A metric space is compact if and only if it is complete and totally bounded.**

This theorem is known — the point of the exercise is that the *method rediscovers
it*, starting only from the three proofs and their convergences. The candidate
then re-enters the knowledge base and can be used forwards (Heine-Cantor becomes
an immediate consequence for complete, totally bounded spaces), and new
collateral results fall out (a uniformly continuous image of a totally bounded
space is totally bounded, etc.).

### 4.2 Telescoping identities (number theory)

Backwards from $\sum_{k=1}^n (2k-1) = n^2$: each odd number is
$k^2 - (k-1)^2$, the sum telescopes. Backwards from the Pythagorean identity:
the engine of the cancellation is $a^2 - b^2 = (a-b)(a+b)$. The convergence on
*difference of squares* is the shared structure that unifies the family
(sum of odds, difference of consecutive squares, ...) and suggests hunting for
further closed forms that decompose the same way.

### 4.3 Hypothesis-aware validation (v0.2)

A refutation is only as good as its witness. TheoSeeker parses the decidable
fragment of a candidate's hypotheses — sign, integrality, bounds, intervals,
nonzero — and refuses any counterexample that violates them. The identity

$$\sqrt{ab} = \sqrt{a}\,\sqrt{b}$$

is *true* for positive $a, b$ and false in general; a validator that ignores
the hypotheses "refutes" it at $a = b = -1$. TheoSeeker evaluates inside the
hypothesis domain (positive rationals, here), feeds the assumptions to SymPy
before simplifying, and reports *undecided* when simplification fails and no
hypothesis-consistent witness exists — never a bare `False`.

The same discipline applies to the reasoning engine's objections: only a
high-confidence refutation counts, weaker objections are recorded and withhold
"proven"; an equivalence requires a proof of each direction separately; and a
statement that is merely ill-formed is *rejected*, not recorded as refuted.

## 5. Generative recursion

A validated discovery is never the end of an investigation — it is a new object
of investigation. TheoSeeker maintains a knowledge base

$$\mathcal{T}_{n+1} = F(\mathcal{T}_n, \mathcal{K}_n), \qquad \mathcal{K}_{n+1} = \mathcal{K}_n \cup \mathcal{T}_{n+1}$$

where $F$ is the reverse-engineering procedure and each generation re-analyses
the accumulated theorems (original library + validated discoveries). Two
safeguards keep the recursion honest:

- **novelty check**: a statement already in the library is never re-presented
  as a new discovery, even if re-derived by a different route;
- **validation gate**: only validated results enter $\mathcal{K}_{n+1}$; everything
  else stays a conjecture or a recorded refutation.

### 5.1 Mathematical fertility

Not all theorems are equally productive raw material. TheoSeeker tracks a
*fertility* metric — how many discovered results cite a given theorem — as a
prioritization tool for future exploration (not as a measure of mathematical
importance).

## 6. The role of the AI engine — and its strict limits

The LLM (DeepSeek or any OpenAI-compatible endpoint) is **one reasoning engine
among several**, and never the arbiter of truth. TheoSeeker owns the procedure:
it builds the graphs, manages hypotheses, detects convergences, validates
results. The engine helps interpret proofs and proposes candidates.

Invariants the system enforces regardless of what the engine says:

1. Every generated candidate is stored as a **conjecture**, whatever the engine
   called it.
2. A candidate becomes a theorem only after passing the validation gauntlet
   (structural → symbolic → numerical → adversarial → proof-chain), or Lean 4
   kernel verification when available. An equivalence needs both directions
   proven; a candidate that merely resembles a known theorem is held for human
   review instead of being recorded as a discovery.
3. Convergence detection never uses textual similarity as proof of equivalence:
   only SymPy-canonicalized structural identity counts, and even textual
   "candidates" are flagged for review, not asserted.
4. Every result keeps its **genealogy**: source theorems, shared nodes,
   generation, validation evidence. An AI claiming two results are related is
   recorded as a claim, not as an implication.

## 7. What would count as success

The first three capabilities the methodology promises:

1. **Reconstruction** — recover the logical structures under known results.
2. **Generalization** — find more abstract formulations unifying several
   results (the compactness characterization being the canonical example).
3. **Generative recursion** — use discoveries to make further discoveries.

The ambitious goal, beyond reconstructing known mathematics, is the one that
motivated this project:

> How many apparently independent theorems are, in fact, particular
> consequences of a more general principle nobody has identified yet?

TheoSeeker is a machine for investigating that question systematically.
