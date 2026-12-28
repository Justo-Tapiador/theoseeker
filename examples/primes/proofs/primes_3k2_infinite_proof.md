# Proof: Infinitely many primes congruent to two modulo three

## Proof

Suppose, for contradiction, that q_1, q_2, ..., q_n are all the primes congruent to 2 modulo 3 (the list is nonempty, since 2 itself is such a prime). Consider the integer

N = 3 * q_1 * q_2 * ... * q_n - 1.

Then N is congruent to 2 modulo 3, and N >= 3 * 2 - 1 = 5 >= 2, so by the theorem "Every integer greater than one has a prime divisor" there is a prime p dividing N. Since N is congruent to 2 modulo 3, the prime 3 does not divide N, so every prime divisor of N is congruent either to 1 or to 2 modulo 3.

The class of integers congruent to 1 modulo 3 is closed under multiplication: (3a + 1)(3b + 1) = 3(3ab + a + b) + 1. Hence, if every prime divisor of N were congruent to 1 modulo 3, then their product N would also be congruent to 1 modulo 3, contradicting the fact that N is congruent to 2 modulo 3. Therefore N has a prime divisor p that is congruent to 2 modulo 3.

And p cannot equal any of the q_i: if p = q_i, then p divides both N and 3 * q_1 * q_2 * ... * q_n, so p divides their difference 3 * q_1 * q_2 * ... * q_n - N = 1, impossible for a prime.

Thus p is a new prime congruent to 2 modulo 3, contradicting the assumed completeness of the list. Therefore infinitely many primes are congruent to 2 modulo 3.
