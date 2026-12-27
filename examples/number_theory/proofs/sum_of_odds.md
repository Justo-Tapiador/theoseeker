# Proof: Telescoping Sum of Odd Numbers

## Statement
1 + 3 + 5 + ... + (2n-1) = n^2 for every positive integer n.

## Proof
The key observation is that each odd number is a difference of consecutive squares. For every k ≥ 1, expanding the product gives k^2 - (k-1)^2 = (k - (k-1))(k + (k-1)) = 2k - 1.

Summing this identity for k = 1, 2, ..., n, the right-hand side gives the sum of the first n odd numbers, while the left-hand side telescopes: all intermediate terms k^2 cancel in pairs, because each square k^2 appears once with a plus sign (for the index k) and once with a minus sign (for the index k+1).

Only the boundary terms survive: the sum equals n^2 - 0^2 = n^2.

Therefore 1 + 3 + 5 + ... + (2n-1) = n^2.
