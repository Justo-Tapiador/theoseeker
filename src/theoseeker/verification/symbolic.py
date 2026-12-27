"""Level 2 — symbolic verification with SymPy.

When (part of) a candidate statement is expressible as an equation over
known quantities, SymPy can settle it exactly. Currently supported:

* **universal identities** — "for all a, b: a^2 - b^2 = (a-b)(a+b)" tested by
  symbolic simplification of the difference of both sides;
* **telescoping sums** — statements of the form
  "sum_{k=1}^{n} f(k) = g(n)" where f(k) itself decomposes as a difference
  F(k) - F(k-1); the engine tries to discover the telescoping structure and
  verifies the closed form symbolically.

Anything else returns ``None`` (not attempted) — a symbolic non-check is
never evidence against a candidate.
"""

from __future__ import annotations

import re

from sympy import Integer, simplify, sympify
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)

# "^" means exponentiation in mathematical prose but XOR in Python/SymPy.
_CARET_RE = re.compile(r"\^")


def _parse(text: str):
    cleaned = _CARET_RE.sub("**", text.strip().rstrip("."))
    return parse_expr(cleaned, transformations=_TRANSFORMS)

_FORALL_RE = re.compile(
    r"for\s+all\s+[^:]+:\s*(.+?)\s*$", re.IGNORECASE | re.DOTALL
)
_EQUATION_RE = re.compile(r"^(.*?)=(.*)$")
_SUM_RE = re.compile(
    r"sum[_^]*\s*\{[^}]*\}[^=\s]*\s*(.+?)\s*=\s*(.+)$", re.IGNORECASE
)
_SIGMA_RE = re.compile(r"Σ+\s*(.+)", re.IGNORECASE)


def check_identity(equation_text: str) -> bool | None:
    """Verify ``lhs = rhs`` symbolically. True/False when decidable, else None."""
    match = _EQUATION_RE.match(equation_text.strip())
    if not match:
        return None
    lhs_text, rhs_text = match.group(1), match.group(2)
    if any(op in equation_text for op in ("<", ">", "≤", "≥", "⇒", "∈", "⊂")):
        return None
    try:
        difference = simplify(_parse(lhs_text) - _parse(rhs_text))
        return difference == 0
    except Exception:
        return None


def check_telescoping(summand_text: str, closed_form_text: str, *, variable: str = "n") -> bool | None:
    """Try to verify ``sum_{k=1}^{n} f(k) = g(n)`` by symbolic induction.

    The check: (1) the base case g(1) = f(1) must hold; (2) the induction step
    g(n) - g(n-1) = f(n) must hold. Both verified by SymPy simplification.
    """
    try:
        n = sympify(variable)
        k = sympify("k")
        summand = _parse(summand_text)
        closed = _parse(closed_form_text)

        base = simplify(closed.subs(n, Integer(1)) - summand.subs(k, Integer(1)))
        if base != 0:
            return False
        step = simplify(closed - closed.subs(n, n - 1) - summand.subs(k, n))
        return step == 0
    except Exception:
        return None


def verify_candidate_symbolically(statement: str) -> bool | None:
    """Best-effort symbolic verification of a full statement.

    Understands "for all ... : lhs = rhs" and "sum_{k=1}^{n} f(k) = g(n)"
    patterns. Returns None when the statement is not in a decidable form —
    callers must treat None as "not attempted", never as "false".
    """
    text = statement.strip().rstrip(".")

    # Telescoping / finite-sum form first.
    sum_match = _SUM_RE.search(text)
    if sum_match:
        result = check_telescoping(sum_match.group(1).strip(), sum_match.group(2).strip())
        if result is not None:
            return result

    # Universal identity form.
    forall = _FORALL_RE.search(text)
    equation = forall.group(1).strip() if forall else text
    if "=" in equation and "sum" not in equation.lower():
        return check_identity(equation)

    return None
