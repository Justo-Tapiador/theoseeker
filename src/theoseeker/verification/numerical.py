"""Level 3 — numerical testing and counterexample search.

Refutation-oriented checks: candidates that survive get a ``tested`` status,
candidates that fail get refuted with a concrete witness. Numerical search can
only refute, never prove — the code and the reports keep that asymmetry
explicit.

Currently the module knows how to test the concrete identity families the
pipeline produces (algebraic identities, telescoping sums). Statements outside
these families return ``None`` (not attempted).
"""

from __future__ import annotations

import re

from sympy import Integer, Rational, Symbol, simplify
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)
_EQUATION_RE = re.compile(r"^(.*?)=(.*)$")
_SUM_RE = re.compile(r"sum[_^]*\s*\{[^}]*\}[^=\s]*\s*(.+?)\s*=\s*(.+)$", re.IGNORECASE)

# "^" means exponentiation in mathematical prose but XOR in Python/SymPy.
_CARET_RE = re.compile(r"\^")


def _parse(text: str):
    cleaned = _CARET_RE.sub("**", text.strip().rstrip("."))
    return parse_expr(cleaned, transformations=_TRANSFORMS)


def _lhs_rhs(equation_text: str):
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
    """Deterministic pseudo-random rational evaluation points."""
    import random

    rng = random.Random(seed)
    points = []
    for _ in range(count):
        point = {}
        for s in symbols:
            point[s] = Rational(rng.randint(-40, 40), rng.randint(1, 9))
        points.append(point)
    return points


def numerical_identity_test(equation_text: str, *, cases: int = 64) -> bool | None:
    """Evaluate both sides of an equation at random rational points.

    False means a counterexample was found (and the values are reproducible
    from the fixed seed). True means all sampled cases agreed — which is
    evidence, not proof.
    """
    lhs, rhs = _lhs_rhs(equation_text)
    if lhs is None or rhs is None:
        return None
    symbols = sorted(lhs.free_symbols | rhs.free_symbols, key=lambda s: s.name)
    if not symbols:
        try:
            return bool(simplify(lhs - rhs) == 0)
        except Exception:
            return None
    difference = simplify(lhs - rhs)
    for point in _random_points(symbols, cases):
        value = difference.subs(point)
        if simplify(value) != 0:
            return False
    return True


def numerical_telescoping_test(summand_text: str, closed_text: str, *, cases: int = 24) -> bool | None:
    """Numerically compare sum_{k=1}^n f(k) with g(n) for several n."""
    try:
        n_sym = Symbol("n")
        k_sym = Symbol("k")
        summand = _parse(summand_text)
        closed = _parse(closed_text)
    except Exception:
        return None

    import random

    rng = random.Random(11)
    for _ in range(min(cases, 12)):
        n_val = rng.randint(1, 40)
        total = Integer(0)
        for k_val in range(1, n_val + 1):
            total += summand.subs(k_sym, Integer(k_val))
        if simplify(total - closed.subs(n_sym, Integer(n_val))) != 0:
            return False
    return True


def probe_candidate_numerically(statement: str, *, cases: int = 64) -> tuple[bool | None, list[str]]:
    """Numerically probe a candidate. Returns (result, witnesses)."""
    text = statement.strip().rstrip(".")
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
    forall = re.search(r"for\s+all\s+[^:]+:\s*", stripped, re.IGNORECASE)
    if forall:
        stripped = stripped[forall.end():]

    if "=" in stripped and "sum" not in stripped.lower():
        result = numerical_identity_test(stripped, cases=cases)
        if result is False:
            lhs, rhs = _lhs_rhs(stripped)
            if lhs is not None and rhs is not None:
                symbols = sorted(lhs.free_symbols | rhs.free_symbols, key=lambda s: s.name)
                for point in _random_points(symbols, 4):
                    lhs_v = lhs.subs(point)
                    rhs_v = rhs.subs(point)
                    if simplify(lhs_v - rhs_v) != 0:
                        witness = ", ".join(f"{k}={v}" for k, v in point.items())
                        witnesses.append(f"Counterexample at {witness}: "
                                         f"{lhs_v} != {rhs_v}")
                        break
        return result, witnesses

    return None, witnesses
