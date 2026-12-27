"""Canonicalization of mathematical statements.

Convergence detection must recognize that

    a^2 - b^2 = (a - b)(a + b)     and     x^2 - y^2 = (x - y)(x + y)

are the same identity. Textual similarity is never used as evidence of
equivalence. Instead, when a statement can be parsed as a symbolic equation,
each side is canonicalized with SymPy (simplified, free symbols renamed in
sorted order to ``s0, s1, ...``); the canonical key is the ordered pair of
the two canonical sides. This makes the key invariant under variable renaming
and under algebraic re-arrangement of either side, while keeping genuinely
different identities apart. Anything not symbolically parseable falls back to
a conservative normalized text form.
"""

from __future__ import annotations

import re

from sympy import simplify
from sympy.core.sympify import SympifyError
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

SYMPY_AVAILABLE = True

_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)
_TEXT_NOISE = re.compile(r"[\s.,;:!?()\[\]{}'\"]+")
_CARET_RE = re.compile(r"\^")
_DIGIT_LETTER_RE = re.compile(r"(\d)([A-Za-z(])")  # 2n -> 2*n, 3( -> 3*(
_LETTER_LETTER_PAR_RE = re.compile(r"([A-Za-z\d)])\s*\(")  # n( -> n*(


def canonical_text(statement: str) -> str:
    """Conservative text canonicalization for non-symbolic statements."""
    lowered = statement.lower().strip().rstrip(".")
    return _TEXT_NOISE.sub(" ", lowered).strip()


def _preprocess(text: str) -> str:
    """Massage common math notation into something SymPy can parse."""
    text = _CARET_RE.sub("**", text)
    text = _DIGIT_LETTER_RE.sub(r"\1*\2", text)
    # implicit multiplication like "(a-b)(a+b)" is handled by the parser
    # transformation; only digit-letter pairs need manual help.
    return text


def _canon_expr(text: str):
    """Parse and canonicalize one side of an equation."""
    expr = parse_expr(_preprocess(text.strip()), transformations=_TRANSFORMS)
    simplified = simplify(expr)
    free = sorted(simplified.free_symbols, key=lambda s: s.name)
    if free:
        from sympy import Symbol

        renamed = simplified.subs(
            {s: Symbol(f"s{i}") for i, s in enumerate(free)}, simultaneous=True
        )
    else:
        renamed = simplified
    return str(renamed)


_SYMBOLIC_HINTS = ("+", "-", "*", "/", "^", "=", "(", ")", "**")
_MATH_WORD_RE = re.compile(r"^[A-Za-z0-9_()\s+\-*/^=.,]+$")


def _looks_symbolic(text: str) -> bool:
    """Guard against parsing prose as a symbol product.

    'alpha hypothesis' is not an equation: without a hint of mathematical
    structure (an operator or an '=' sign) we refuse the symbolic route.
    Multi-letter words are prose words, not implicit multiplication.
    """
    if not any(ch in text for ch in _SYMBOLIC_HINTS):
        return False
    # Any alphabetic token longer than 2 characters that is not a known
    # function name means this is prose, not a formula.
    allowed_words = {"sqrt", "exp", "log", "sin", "cos", "tan", "sum", "iff", "pi", "for", "all"}
    tokens = re.findall(r"[A-Za-z]+", text)
    for token in tokens:
        if len(token) > 2 and token.lower() not in allowed_words:
            return False
    return True


def canonical_symbolic(statement: str) -> str | None:
    """Canonical form of an equation ``lhs = rhs``; None when not parseable.

    The key is ``canon(lhs) == canon(rhs)`` where each side is simplified and
    its variables renamed positionally. Two statements that are the same
    identity under a renaming of variables produce the same key; different
    identities do not.
    """
    text = statement.strip()
    if not text or not _looks_symbolic(text):
        return None
    guarded = ["<=", ">=", "!=", "=>", "<", ">"]
    if any(op in text for op in guarded):
        return None
    try:
        if "=" in text:
            lhs, rhs = text.split("=", 1)
            return f"{_canon_expr(lhs)}=={_canon_expr(rhs)}"
        return _canon_expr(text)
    except (SympifyError, SyntaxError, TypeError, ValueError, ZeroDivisionError):
        return None
    except Exception:  # sympy raises a wide variety on weird input
        return None


def canonicalize(statement: str) -> str:
    """Return the canonical key used for node comparison."""
    symbolic = canonical_symbolic(statement)
    if symbolic is not None:
        return f"sym:{symbolic}"
    return f"txt:{canonical_text(statement)}"


def are_equivalent(statement_a: str, statement_b: str) -> bool:
    """Structural equivalence: same canonical key, both symbolic.

    Text keys never count as proof of equivalence — two English sentences
    being equal is evidence of duplication at best, never of mathematical
    identity.
    """
    key_a, key_b = canonicalize(statement_a), canonicalize(statement_b)
    return key_a.startswith("sym:") and key_a == key_b


def statements_agree(a: str, b: str) -> bool:
    """Weaker similarity used to flag *candidate* shared nodes for review.

    Two statements agree if they are structurally equivalent, or if one
    canonical text form contains the other (substring after normalization).
    Candidate matches found this way are marked for human/LLM review; they
    are never treated as proven equivalence.
    """
    if are_equivalent(a, b):
        return True
    ta, tb = canonical_text(a), canonical_text(b)
    if not ta or not tb:
        return False
    return ta in tb or tb in ta
