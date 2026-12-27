# Proof: Continuous Image of a Compact Space is Compact

## Statement
If f: X → Y is continuous and X is a compact metric space, then f(X) is compact.

## Proof
Let f: X → Y be continuous and let X be a compact metric space. We show that f(X) is a compact subset of Y using open covers.

Let (V_α)_{α ∈ A} be an arbitrary open cover of f(X) in Y, that is, f(X) ⊆ ⋃_{α ∈ A} V_α.

For each α, the preimage U_α = f⁻¹(V_α) is open in X, because f is continuous. Moreover, every x in X satisfies f(x) ∈ f(X), so f(x) lies in some V_α; hence x ∈ U_α. Therefore the family (U_α)_{α ∈ A} is an open cover of X.

Since X is compact, this open cover admits a finite subcover: there exist indices α₁, ..., α_m such that X = U_{α₁} ∪ ... ∪ U_{α_m}.

We claim the corresponding V's cover f(X). Let y ∈ f(X); then y = f(x) for some x ∈ X, and x ∈ U_{α_j} for some j, which means f(x) ∈ V_{α_j}. Hence f(X) ⊆ V_{α₁} ∪ ... ∪ V_{α_m}.

Every open cover of f(X) has a finite subcover, so f(X) is compact.
