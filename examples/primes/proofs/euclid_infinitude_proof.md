# Proof: Infinitude of the primes

## Proof

Suppose, for contradiction, that the primes are finitely many, and let p_1, p_2, ..., p_n be a complete list of all primes. Consider the integer

N = p_1 * p_2 * ... * p_n + 1.

Since p_1 >= 2, the product p_1 * p_2 * ... * p_n is at least 2, so N >= 3 >= 2. By the theorem "Every integer greater than one has a prime divisor", the integer N has a prime divisor p.

The prime p cannot belong to the list: if p = p_i for some i, then p_i divides both N and the product p_1 * p_2 * ... * p_n, and hence p_i divides their difference N - p_1 * p_2 * ... * p_n = 1, which is impossible for a prime.

Thus p is a prime lying outside the supposedly complete list p_1, ..., p_n, a contradiction. Therefore there are infinitely many primes.
