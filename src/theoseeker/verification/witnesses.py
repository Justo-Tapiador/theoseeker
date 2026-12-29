"""Counterexample search shared by the symbolic and numerical levels.

A refutation is only as good as its witness. This module evaluates both sides
of an equation at deterministic points drawn *from the hypothesis domain* and
returns the first point where they differ while every parsed hypothesis is
satisfied. Points where either side is undefined (division by zero, ``log 0``,
…) are skipped: a statement cannot be refuted at a point where it says
nothing.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from sympy import Integer, Rational, Symbol, simplify, zoo
from sympy.core.basic import Basic

from theoseeker.verification.hypotheses import HypothesisSet


@dataclass(frozen=True)
class Witness:
    """A concrete, hypothesis-consistent point where two sides differ."""

    values: dict[str, str]
    lhs: str
    rhs: str

    def describe(self, *, hyps: HypothesisSet | None = None) -> str:
        point = ", ".join(f"{k}={v}" for k, v in self.values.items())
        text = f"{point}: {self.lhs} != {self.rhs}"
        if hyps is not None and not hyps.is_empty:
            text += f" (satisfies: {hyps.describe()})"
        return text


def parse_sides(equation_text: str, parser) -> tuple[Basic, Basic] | None:
    """Split ``lhs = rhs`` and parse both sides with ``parser``; None if impossible."""
    if "=" not in equation_text:
        return None
    lhs_text, rhs_text = equation_text.split("=", 1)
    try:
        return parser(lhs_text.strip()), parser(rhs_text.strip())
    except Exception:
        return None


def _defined(value: Basic) -> bool:
    return not (value.has(zoo) or value.has(float("nan")) or value.is_finite is False)


def evaluate(difference: Basic, point: dict[Symbol, Basic]) -> Basic | None:
    """Value of ``difference`` at ``point``; None when undefined there."""
    try:
        value = simplify(difference.subs(point))
    except Exception:
        return None
    return value if _defined(value) else None


def free_symbols_of(*exprs: Basic) -> list[Symbol]:
    """The actual Symbol objects of ``exprs`` (assumptions preserved), sorted by name.

    Re-using the expression's own symbols matters: ``Symbol('n', integer=True)``
    is not equal to a plain ``Symbol('n')``, so substituting a point built
    from plain symbols would silently substitute nothing.
    """
    merged: dict[str, Symbol] = {}
    for expr in exprs:
        for symbol in expr.free_symbols:
            current = merged.get(symbol.name)
            # prefer the richer (assumption-carrying) symbol of a same-named pair
            if current is None or (not current._assumptions and symbol._assumptions):
                merged[symbol.name] = symbol
    return [merged[name] for name in sorted(merged)]


def find_counterexample(
    lhs: Basic,
    rhs: Basic,
    hyps: HypothesisSet | None,
    *,
    cases: int = 64,
    seed: int = 7,
) -> Witness | None:
    """First hypothesis-consistent point where ``lhs != rhs``, or None."""
    hyps = hyps or HypothesisSet.parse([])
    symbols = free_symbols_of(lhs, rhs)
    if not symbols:
        value = evaluate(lhs - rhs, {})
        if value is None or value == 0:
            return None
        return Witness({}, str(lhs), str(rhs))
    for point in hyps.sample_points(symbols, cases, seed=seed):
        lhs_value, rhs_value = evaluate(lhs, point), evaluate(rhs, point)
        if lhs_value is None or rhs_value is None or lhs_value == rhs_value:
            continue
        if not hyps.witness_ok(point):
            continue
        return Witness({s.name: str(v) for s, v in point.items()}, str(lhs_value), str(rhs_value))
    return None


def finite_sum_witness(
    summand: Basic, closed: Basic, *, k: Symbol, n: Symbol, max_n: int = 12
) -> Witness | None:
    """Compare ``sum_{k=1}^{n} f(k)`` with ``g(n)`` for small ``n``."""
    for n_value in range(1, max_n + 1):
        total: Basic = Integer(0)
        for k_value in range(1, n_value + 1):
            term = summand.subs(k, Integer(k_value))
            if not _defined(term):
                total = zoo  # type: ignore[assignment]
                break
            total += term
        if not _defined(total):
            continue
        closed_value = closed.subs(n, Integer(n_value))
        try:
            if simplify(total - closed_value) != 0:
                return Witness({str(n): str(n_value)}, str(total), str(closed_value))
        except Exception:
            continue
    return None


def random_rationals(symbols: list[Symbol], count: int, seed: int = 7) -> list[dict[Symbol, Basic]]:
    """Backward-compatible helper: unconstrained pseudo-random rational points."""
    rng = random.Random(seed)
    points = []
    for _ in range(count):
        points.append({s: Rational(rng.randint(-40, 40), rng.randint(1, 9)) for s in symbols})
    return points
