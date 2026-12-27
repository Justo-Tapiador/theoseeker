# Proof: Heine-Cantor Theorem

## Statement
Every continuous function from a compact metric space to a metric space is uniformly continuous.

## Proof
Let (K, d_K) be a compact metric space, Y a metric space, and f: K → Y continuous. We show f is uniformly continuous.

Suppose, for contradiction, that f is not uniformly continuous. Then there exists ε₀ > 0 such that for every δ > 0 one can find points x, y in K with d_K(x, y) < δ but d_Y(f(x), f(y)) ≥ ε₀. Taking δ = 1/n, we obtain sequences (x_n) and (y_n) in K with d_K(x_n, y_n) < 1/n and d_Y(f(x_n), f(y_n)) ≥ ε₀ for all n.

Since K is compact, the sequence (x_n) has a subsequence (x_{n_k}) converging to some point x in K. Because d_K(x_{n_k}, y_{n_k}) < 1/n_k → 0, the subsequence (y_{n_k}) also converges to x.

By continuity of f at x, both f(x_{n_k}) → f(x) and f(y_{n_k}) → f(x). Consequently d_Y(f(x_{n_k}), f(y_{n_k})) → 0.

But this contradicts d_Y(f(x_{n_k}), f(y_{n_k})) ≥ ε₀ for all k. Hence f is uniformly continuous.
