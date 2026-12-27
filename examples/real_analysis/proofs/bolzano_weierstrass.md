# Proof: Bolzano-Weierstrass Theorem

## Statement
Every bounded sequence of real numbers has a convergent subsequence.

## Proof
Let (x_n) be a bounded sequence of real numbers, contained in some closed interval I_1.

We construct a nested sequence of closed intervals. Divide I_1 into two closed subintervals of equal length. At least one of the two halves contains infinitely many terms of the sequence; call it I_2. Repeating this construction, we obtain closed nested intervals I_1 ⊃ I_2 ⊃ I_3 ⊃ ... whose lengths satisfy |I_n| = |I_1| / 2^(n-1) and therefore tend to zero, and each I_n contains infinitely many terms of the sequence.

By the completeness of the real numbers, a nested sequence of closed intervals whose lengths tend to zero has exactly one common point: the intersection of all I_n is a singleton {x}.

We now select a subsequence: choose n_1 such that x_{n_1} lies in I_1; having chosen n_k, choose n_{k+1} > n_k such that x_{n_{k+1}} lies in I_{k+1}. This is possible because every interval contains infinitely many terms. Since both x_{n_k} and x lie in I_k, we have |x_{n_k} - x| ≤ |I_k| → 0.

Therefore the subsequence (x_{n_k}) converges to x, which completes the proof.
