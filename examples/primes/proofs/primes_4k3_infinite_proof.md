# Proof: Infinitely many primes congruent to three modulo four

## Proof

Suppose, for contradiction, that q_1, q_2, ..., q_n are all the primes congruent to 3 modulo 4 (the list is nonempty, since 3 itself is such a prime). Consider the integer

N = 4 * q_1 * q_2 * ... * q_n - 1.

Then N is congruent to 3 modulo 4, and N >= 4 * 3 - 1 = 11 >= 2, so by the theorem "Every integer greater than one has a prime divisor" there is a prime p dividing N. Since N is odd, p is not 2, so every prime divisor of N is congruent either to 1 or to 3 modulo 4.

Now observe that the class of integers congruent to 1 modulo 4 is closed under multiplication: (4a + 1)(4b + 1) = 4(4ab + a + b) + 1. Consequently, if every prime divisor of N were congruent to 1 modulo 4, then their product N would also be congruent to 1 modulo 4, contradicting the fact that N is congruent to 3 modulo 4. Hence N has at least one prime divisor p that is congruent to 3 modulo 4.

Finally, p cannot be any of the q_i: if p = q_i, then p divides both N and 4 * q_1 * q_2 * ... * q_n, so p divides their difference 4 * q_1 * q_2 * ... * q_n - N = 1, which is impossible for a prime.

So p is a prime congruent to 3 modulo 4 that lies outside the supposedly complete list, a contradiction. Therefore infinitely many primes are congruent to 3 modulo 4.
