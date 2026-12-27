# Proof: Gauss Sum Formula

## Statement
1 + 2 + ... + n = n(n+1)/2 for every positive integer n.

## Proof
Write the sum forwards and backwards: S = 1 + 2 + ... + n and S = n + (n-1) + ... + 1.

Adding the two expressions term by term, each column sums to n + 1, and there are exactly n columns. Hence 2S = n(n+1).

Dividing by 2 gives S = n(n+1)/2.

Alternatively, by induction: the base case n = 1 gives 1 = 1·2/2. Assuming the formula for n, adding n+1 to both sides gives n(n+1)/2 + (n+1) = (n+1)(n+2)/2, which is the formula for n+1.
