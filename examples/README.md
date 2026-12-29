# Example theorem libraries

## `real_analysis/` — the worked case study

The compactness experiment from the methodology: three classical results whose
proofs look unrelated on the surface — subsequences, uniform continuity, open
covers — but whose backward analysis converges on **compactness** and on the
shared trick of *extracting finite information from an infinite setting*.
That convergence is what suggests the metric characterization of compactness
(complete + totally bounded) as a generalization candidate.

- `theorems/bolzano_weierstrass.json` — bounded sequences have convergent subsequences
- `theorems/heine_cantor.json` — continuous on compact implies uniformly continuous
- `theorems/compact_image.json` — the continuous image of a compact is compact
- `proofs/*.md` — full proof texts for the decomposition stage

## `number_theory/` — the algebraic identity experiment

The telescoping experiment from the methodology: consecutive-square differences
and the sum of the first odd numbers share the structure a^2 - b^2 = (a - b)(a + b);
the sum of the first integers completes the family of classical closed forms.

- `theorems/difference_of_squares.json`
- `theorems/sum_of_odds.json`
- `theorems/gauss_sum.json`
- `proofs/*.md`

Run one of them:

```bash
python -m theoseeker.main --domain real_analysis --input examples/real_analysis --generations 1
python -m theoseeker.main --domain number_theory --input examples/number_theory --generations 1
```
## `primes/` — the Euclid-type construction experiment

Four classical results about prime numbers whose proofs, on the surface, pursue
different goals — an existence lemma, Euclid's infinitude argument, and two
infinitude results for arithmetic progressions — but whose backward analysis
converges on two shared structures:

1. **The divisor lemma as a shared node.** All three infinitude proofs depend
   on the same elementary fact: *every integer n >= 2 has a prime divisor*.
2. **The Euclid construction as a shared scheme.** Assume a complete finite
   list of primes of the target class, build an integer that avoids them all
   (a product plus/minus one), extract a prime divisor with the required
   congruence, and derive a contradiction.

The mod-4 and mod-3 proofs additionally share the closure fact that products
of integers congruent to 1 (mod q) remain congruent to 1 (mod q) — the reason
the construction forces the new prime into the target class.

- `theorems/prime_divisor_existence.json` — every integer n >= 2 has a prime divisor
- `theorems/euclid_infinitude.json` — Euclid's theorem on the infinitude of primes
- `theorems/primes_4k3_infinite.json` — infinitely many primes congruent to 3 (mod 4)
- `theorems/primes_3k2_infinite.json` — infinitely many primes congruent to 2 (mod 3)
- `proofs/*.md` — full proof texts for the decomposition stage

Run it:

```bash
python -m theoseeker.main --domain number_theory --input examples/primes --generations 1
```

Generalization candidates this experiment is designed to surface: why the same
construction proves the cases 3 (mod 4) and 2 (mod 3) but fails for the classes
1 (mod 4) and 1 (mod 3) — pointing towards Dirichlet's theorem on primes in
arithmetic progressions, and to quadratic-residue arguments (a prime divisor
of m^2 + 1 is 2 or congruent to 1 mod 4) as the missing tool for the
complementary classes.

## What the offline demo shows (v0.2)

`MockLLM` is domain-aware: it returns the decomposition each of these proofs
actually has, so `python scripts/demo_offline.py` exhibits genuine convergences
and every validation outcome without any API key:

- the three compactness proofs share the lemma *"a bounded sequence in a
  compact metric space has a convergent subsequence"*; the proposed
  characterization of compactness is proven in the `forward` direction and its
  converse is left open (the mock declines to fake the diagonal argument);
- the sum-of-odds proof expands `k^2 - (k-1)^2` while the difference-of-squares
  proof factors it — one identity written two ways, recognised as one node;
  the identity `sum k^3 = (n(n+1)/2)^2` is verified symbolically, the false
  `sum k^2 = (n(n+1)/2)^2` is refuted with the witness `n = 2`;
- the four Euclid-type proofs all cite *"every integer n >= 2 has a prime
  divisor"*; the restatement of that lemma is caught by the novelty check and
  held for review, the 1 (mod 4) claim stays a conjecture (incomplete proof),
  and the false 3 (mod 4) claim is refuted.
