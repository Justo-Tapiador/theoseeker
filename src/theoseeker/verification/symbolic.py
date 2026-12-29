"""Level 2 — symbolic verification with SymPy.

When a candidate is expressible as an equation over known quantities, SymPy
can settle it exactly. Currently supported:

* **universal identities** — "for all a, b: a^2 - b^2 = (a-b)(a+b)" tested by
  symbolic simplification of the difference of both sides;
* **telescoping sums** — statements of the form
  "sum_{k=1}^{n} f(k) = g(n)" verified by induction: base case ``g(1) = f(1)``
  and step ``g(n) - g(n-1) = f(n)``, both by simplification.

v0.2 makes the level **hypothesis-aware** and **witness-backed**:

* the candidate's hypotheses (``n`` a positive integer, ``a, b > 0``, …) are
  parsed and fed to SymPy as symbol assumptions before simplifying, so an
  identity that holds *under* its hypotheses is recognised;
* a non-zero simplified difference is no longer automatically a refutation:
  the level searches for a concrete counterexample that satisfies every
  parsed hypothesis. Only such a witness yields ``False``. Without one the
  verdict is ``None`` — undecided, which is never evidence against a candidate.

Everything outside these families returns ``None`` (not attempted).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sympy import Integer, Rational, Symbol, simplify, sympify
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from theoseeker.ingestion.normalizer import normalize_text, symbolic_core
from theoseeker.verification.hypotheses import HypothesisSet
from theoseeker.verification.witnesses import Witness, find_counterexample, finite_sum_witness

_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)

# "^" means exponentiation in mathematical prose but XOR in Python/SymPy.
_CARET_RE = re.compile(r"\^")
_SUM_RE = re.compile(r"sum[_^]*\s*\{[^}]*\}[^=\s]*\s*(.+?)\s*=\s*(.+)$", re.IGNORECASE)


@dataclass(frozen=True)
class Verdict:
    """Outcome of one symbolic check: True / False / None plus its evidence."""

    result: bool | None
    reason: str = ""
    witness: Witness | None = None


def _parse(text: str, local_dict: dict[str, Symbol] | None = None):
    cleaned = _CARET_RE.sub("**", text.strip().rstrip("."))
    return parse_expr(cleaned, local_dict=local_dict or {}, transformations=_TRANSFORMS)


def _plain_symbols(text: str) -> set[str]:
    """Variable names appearing in a formula (parsed without assumptions)."""
    try:
        return {s.name for s in _parse(text).free_symbols}
    except Exception:
        return set()


def check_identity_detailed(
    equation_text: str, hypotheses: list[str] | HypothesisSet | None = None
) -> Verdict:
    """Verify ``lhs = rhs`` symbolically, honouring hypotheses.

    Order of evidence: (1) simplification to zero under the hypotheses'
    assumptions — ``True``; (2) a hypothesis-consistent counterexample —
    ``False``; (3) otherwise undecided — ``None``.
    """
    core = symbolic_core(equation_text)
    if core is None:
        return Verdict(None, "not a pure equation (relational, prose or no equation core)")
    hyps = (
        hypotheses if isinstance(hypotheses, HypothesisSet) else HypothesisSet.parse(list(hypotheses or []))
    )
    lhs_text, rhs_text = core.split("=", 1)
    names = sorted(_plain_symbols(lhs_text) | _plain_symbols(rhs_text))
    local = hyps.symbols_for(names)
    try:
        lhs, rhs = _parse(lhs_text, local), _parse(rhs_text, local)
    except Exception as exc:
        return Verdict(None, f"unparseable: {type(exc).__name__}")

    try:
        difference = simplify(lhs - rhs)
    except Exception as exc:
        return Verdict(None, f"simplification failed: {type(exc).__name__}")
    if difference == 0:
        how = "under the hypotheses' assumptions" if hyps.symbols_for(names) and not hyps.is_empty else ""
        return Verdict(True, f"Simplified to 0 {how}".strip())
    if difference.is_number:
        # A non-zero constant disagrees everywhere: no search needed.
        point = {Symbol(n): Rational(1) for n in names}
        if hyps.witness_ok(point) or not names:
            return Verdict(False, f"Simplified to the non-zero constant {difference}")

    witness = find_counterexample(lhs, rhs, hyps, cases=48)
    if witness is not None:
        return Verdict(False, f"Counterexample at {witness.describe(hyps=hyps)}", witness)
    return Verdict(
        None,
        f"Simplified difference {difference} is not zero, but no hypothesis-consistent "
        "counterexample was found: undecided",
    )


def check_identity(equation_text: str, hypotheses: list[str] | None = None) -> bool | None:
    """Verify ``lhs = rhs`` symbolically. True/False when decidable, else None."""
    return check_identity_detailed(equation_text, hypotheses).result


def check_telescoping(summand_text: str, closed_form_text: str, *, variable: str = "n") -> Verdict:
    """Verify ``sum_{k=1}^{n} f(k) = g(n)`` by symbolic induction.

    (1) the base case ``g(1) = f(1)``; (2) the step ``g(n) - g(n-1) = f(n)``.
    A failing check is backed by the smallest ``n`` where the finite sum and
    the closed form actually differ.
    """
    try:
        n = sympify(variable)
        k = sympify("k")
        summand = _parse(summand_text)
        closed = _parse(closed_form_text)
    except Exception:
        return Verdict(None, "unparseable finite-sum statement")

    try:
        base = simplify(closed.subs(n, Integer(1)) - summand.subs(k, Integer(1)))
        step = simplify(closed - closed.subs(n, n - 1) - summand.subs(k, n))
    except Exception:
        return Verdict(None, "simplification failed")
    if base == 0 and step == 0:
        return Verdict(True, "Induction: base case and step both simplify to 0")
    witness = finite_sum_witness(summand, closed, k=k, n=n)
    if witness is not None:
        return Verdict(
            False, f"Finite sum disagrees with the closed form at n={witness.values['n']}", witness
        )
    return Verdict(None, "induction check failed but no small counterexample found: undecided")


def verify_candidate_symbolically(statement: str, hypotheses: list[str] | None = None) -> bool | None:
    """Best-effort symbolic verification of a full statement.

    Understands "for all ... : lhs = rhs" and "sum_{k=1}^{n} f(k) = g(n)"
    patterns. Returns None when the statement is not in a decidable form —
    callers must treat None as "not attempted", never as "false".
    """
    return verify_candidate_detailed(statement, hypotheses).result


def verify_candidate_detailed(statement: str, hypotheses: list[str] | None = None) -> Verdict:
    """Like :func:`verify_candidate_symbolically`, with evidence."""
    text = normalize_text(statement).strip()
    hyps = HypothesisSet.parse(list(hypotheses or []))

    # Telescoping / finite-sum form first.
    sum_match = _SUM_RE.search(text)
    if sum_match:
        result = check_telescoping(sum_match.group(1).strip(), sum_match.group(2).strip())
        if result.result is not None:
            return result

    # Universal identity form (quantifier prefix stripped by the normalizer).
    core = text
    forall = re.search(r"^(?:for all|for every|for any|for each)[^:]*:\s*", core)
    if forall:
        core = core[forall.end() :]
    if "=" in core and "sum" not in core.lower():
        return check_identity_detailed(core, hyps)
    return Verdict(None, "statement outside the decidable symbolic fragment")
