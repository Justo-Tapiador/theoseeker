# Proof: Every integer greater than one has a prime divisor

## Proof

We argue by strong induction on n.

Base case: if n = 2, then n is itself prime and divides n, so the claim holds.

Inductive step: let n > 2 and assume that every integer m with 2 <= m < n has a prime divisor. Two cases arise. If n is prime, then n divides itself and we are done. If n is composite, then by definition n = a * b for integers a and b with 1 < a < n and 1 < b < n. By the inductive hypothesis, the integer a has a prime divisor p. Since p divides a and a divides n, transitivity of divisibility gives that p divides n. In both cases, n has a prime divisor.

By the principle of strong induction, every integer n >= 2 has at least one prime divisor.
