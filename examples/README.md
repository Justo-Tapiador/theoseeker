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
