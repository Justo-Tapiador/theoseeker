"""Level 3 — numerical testing and counterexample search.

Refutation-oriented checks: candidates that survive get a ``tested`` status,
candidates that fail get refuted with a concrete witness. Numerical search can
only refute, never prove — the code and the reports keep that asymmetry
explicit.

v0.2: the search is **hypothesis-aware**. Evaluation points are drawn from the
domain the hypotheses describe (positive integers, ``x in [0,1]``, …) and a
witness is reported only when it satisfies every parsed hypothesis, so the
level can no longer "refute" a statement at a point the statement excludes.
Points where either side is undefined are skipped.

Currently the module knows how to test the identity families the pipeline
produces (algebraic identities, finite sums). Statements outside these
families return ``None`` (not attempted).
"""

from __future__ import annotations

import re

from sympy import Symbol
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from theoseeker.ingestion.normalizer import normalize_text
from theoseeker.verification.hypotheses import HypothesisSet
from theoseeker.verification.witnesses import (
    find_counterexample,
    finite_sum_witness,
    free_symbols_of,
    random_rationals,
)

_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)
_EQUATION_RE = re.compile(r"^(.*?)=(.*)$")
_SUM_RE = re.compile(r"sum[_^]*\s*\{[^}]*\}[^=\s]*\s*(.+?)\s*=\s*(.+)$", re.IGNORECASE)

# "^" means exponentiation in mathematical prose but XOR in Python/SymPy.
_CARET_RE = re.compile(r"\^")


def _parse(text: str, local_dict: dict[str, Symbol] | None = None):
    cleaned = _CARET_RE.sub("**", text.strip().rstrip("."))
    return parse_expr(cleaned, local_dict=local_dict or {}, transformations=_TRANSFORMS)


def _lhs_rhs(equation_text: str, hyps: HypothesisSet | None = None):
    match = _EQUATION_RE.match(equation_text.strip())
    if not match:
        return None, None
    if any(op in equation_text for op in ("<", ">", "≤", "≥", "⇒", "∈")):
        return None, None
    try:
        return _parse(match.group(1)), _parse(match.group(2))
    except Exception:
        return None, None


def _random_points(symbols, count: int, seed: int = 7):
    """Deterministic pseudo-random rational evaluation points (unconstrained)."""
    return random_rationals(list(symbols), count, seed=seed)


def numerical_identity_test(
    equation_text: str, *, cases: int = 64, hypotheses: list[str] | None = None
) -> bool | None:
    """Evaluate both sides of an equation at points from the hypothesis domain.

    False means a hypothesis-consistent counterexample was found; True means
    all sampled points agreed — evidence, not proof.
    """
    hyps = HypothesisSet.parse(list(hypotheses or []))
    lhs, rhs = _lhs_rhs(equation_text, hyps)
    if lhs is None or rhs is None:
        return None
    symbols = free_symbols_of(lhs, rhs)
    if not symbols:
        try:
            from sympy import simplify

            return bool(simplify(lhs - rhs) == 0)
        except Exception:
            return None
    witness = find_counterexample(lhs, rhs, hyps, cases=cases)
    return witness is None


def numerical_telescoping_test(summand_text: str, closed_text: str, *, cases: int = 24) -> bool | None:
    """Numerically compare sum_{k=1}^n f(k) with g(n) for several n."""
    try:
        n_sym = Symbol("n")
        k_sym = Symbol("k")
        summand = _parse(summand_text)
        closed = _parse(closed_text)
    except Exception:
        return None
    witness = finite_sum_witness(summand, closed, k=k_sym, n=n_sym, max_n=max(1, min(cases, 40)))
    return witness is None


def probe_candidate_numerically(
    statement: str, *, cases: int = 64, hypotheses: list[str] | None = None
) -> tuple[bool | None, list[str]]:
    """Numerically probe a candidate. Returns (result, witnesses)."""
    text = normalize_text(statement).strip()
    hyps = HypothesisSet.parse(list(hypotheses or []))
    witnesses: list[str] = []

    sum_match = _SUM_RE.search(text)
    if sum_match:
        result = numerical_telescoping_test(
            sum_match.group(1).strip(), sum_match.group(2).strip(), cases=cases
        )
        if result is False:
            witnesses.append("Finite-sum evaluation mismatched the closed form")
        if result is not None:
            return result, witnesses

    # strip a leading "for all ...:" quantifier before testing the equation
    stripped = text
    forall = re.search(r"^(?:for all|for every|for any|for each)[^:]*:\s*", stripped)
    if forall:
        stripped = stripped[forall.end() :]

    if "=" in stripped and "sum" not in stripped.lower():
        lhs, rhs = _lhs_rhs(stripped)
        if lhs is None or rhs is None:
            return None, witnesses
        witness = find_counterexample(lhs, rhs, hyps, cases=cases)
        if witness is not None:
            witnesses.append(f"Counterexample at {witness.describe(hyps=hyps)}")
            return False, witnesses
        sampled = hyps.sample_points(free_symbols_of(lhs, rhs), cases)
        return (True if sampled else None), witnesses

    return None, witnesses
