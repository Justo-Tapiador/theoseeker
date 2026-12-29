"""Canonicalization and semantic comparison of mathematical statements.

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

v0.2 adds a *normalization pipeline* shared by every comparison in the system
(novelty checks, convergence, equivalence classes):

* Unicode and LaTeX mathematics are folded to one vocabulary (``∀`` and
  ``\\forall`` both become ``for all``; ``≤`` becomes ``<=``; ``×`` and
  ``\\cdot`` become ``*``).
* Logical synonyms are folded: ``if and only if``, ``⟺`` and ``exactly when``
  all become ``iff``; ``⇒`` and ``\\Rightarrow`` become ``implies``.
* Discourse prefixes (``Theorem:``, ``We have``, ``It follows that``) and
  trailing punctuation are removed, so the same proposition written by two
  authors in two styles compares equal.
* Quantifier prefixes (``for all a, b:``) are stripped before the symbolic
  route, so quantified identities get a symbolic key too.

The module also exposes :func:`similarity`, a token-overlap score in ``[0, 1]``.
It exists for *ranking and de-duplication review only*: a high similarity is
never treated as evidence that two statements are mathematically equivalent.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Any

from sympy import simplify
from sympy.core.sympify import SympifyError
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

SYMPY_AVAILABLE = True

_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)

# --- character-level normalization -----------------------------------------

_LATEX_COMMANDS: list[tuple[str, str]] = [
    (r"\Leftrightarrow", " iff "),
    (r"\Longrightarrow", " implies "),
    (r"\Rightarrow", " implies "),
    (r"\leftrightarrow", " iff "),
    (r"\leftarrow", " iff "),
    (r"\forall", " for all "),
    (r"\exists", " there exists "),
    (r"\nexists", " there is no "),
    (r"\in", " in "),
    (r"\notin", " not in "),
    (r"\subseteq", " subset "),  # order matters: before \subset
    (r"\subset", " subset "),
    (r"\leqslant", " <= "),
    (r"\geqslant", " >= "),
    (r"\leq", " <= "),
    (r"\geq", " >= "),
    (r"\neq", " != "),
    (r"\ne", " != "),
    (r"\times", " * "),
    (r"\cdot", " * "),
    (r"\div", " / "),
    (r"\sqrt", " sqrt "),
    (r"\sum", " sum "),
    (r"\prod", " product "),
    (r"\dots", " ... "),
    (r"\ldots", " ... "),
    (r"\cdots", " ... "),
    (r"\to", " -> "),
    (r"\mapsto", " -> "),
    (r"\infty", " infinity "),
    (r"\emptyset", " empty set "),
    (r"\mathbb{R}", " R "),
    (r"\mathbb{N}", " N "),
    (r"\mathbb{Z}", " Z "),
    (r"\mathbb{Q}", " Q "),
    (r"\mathbb{C}", " C "),
]

# Longest first so that "\\Longrightarrow" is not eaten by "\\Rightarrow" etc.
_LATEX_COMMANDS.sort(key=lambda pair: -len(pair[0]))

_UNICODE_MATH = {
    "∀": " for all ",
    "∃": " there exists ",
    "⟹": " implies ",
    "⇒": " implies ",
    "⟺": " iff ",
    "⇔": " iff ",
    "↔": " iff ",
    "∈": " in ",
    "∉": " not in ",
    "⊆": " subset ",
    "⊂": " subset ",
    "≤": " <= ",
    "⩽": " <= ",
    "≥": " >= ",
    "⩾": " >= ",
    "≠": " != ",
    "×": " * ",
    "·": " * ",
    "⋅": " * ",
    "÷": " / ",
    "−": "-",  # mathematical minus sign
    "–": "-",  # en dash
    "∞": " infinity ",
    "∅": " empty set ",
    "ℝ": " R ",
    "ℕ": " N ",
    "ℤ": " Z ",
    "ℚ": " Q ",
    "ℂ": " C ",
    "¬": " not ",
    "□": " ",
    "∎": " ",
}

_MATH_DELIMITERS = re.compile(r"\$\$|\$|\\\[|\\\]|\\\(|\\\)")
_SMART_QUOTES = {"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'"}
# NFKC would turn "n²" into "n2" (a different symbol); restore the exponent.
_SUPERSCRIPTS = {"\u00b9": "^1", "\u00b2": "^2", "\u00b3": "^3", "\u207f": "^n", "\u2026": "..."}

_LOGICAL_SYNONYMS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bif and only if\b"), "iff"),
    (re.compile(r"\bif & only if\b"), "iff"),
    (re.compile(r"\bexactly (?:when|if)\b"), "iff"),
    (re.compile(r"\bjust in case\b"), "iff"),
    (re.compile(r"\bis equivalent to\b"), "iff"),
    (re.compile(r"\bcharacteri[sz]es\b"), "iff"),
    (re.compile(r"\bsuch that\b"), ":"),
]

# Discourse that surrounds a proposition without being part of it.
_PREFIX_RE = re.compile(
    r"^(?:\s*(?:theorem|lemma|proposition|corollary|claim|statement|conjecture|"
    r"fact|result|we have|we know|we show|we prove|note that|recall that|observe that|"
    r"then|hence|therefore|thus|so|it follows that|and)\s*[:.,]?\s*)+",
    re.IGNORECASE,
)
_TRAILING_RE = re.compile(r"[\s.;,!?]+$")
_QED_RE = re.compile(r"\s*(?:qed|□|∎)\s*$", re.IGNORECASE)

# "for all a, b:" / "for every n >= 1:" / "for any real x" (when followed by ':')
_QUANTIFIER_PREFIX_RE = re.compile(
    r"^\s*(?:for all|for every|for any|for each|let)\s+[^:]{1,80}:\s*",
    re.IGNORECASE,
)
# Quantified variables may carry their own domain: "for all integers n >= 1:".
_LEADING_LET_RE = re.compile(r"^\s*let\s+[^.]{1,80}\.\s*", re.IGNORECASE)

_STOPWORDS = {
    "the",
    "a",
    "an",
    "of",
    "is",
    "are",
    "be",
    "every",
    "any",
    "each",
    "all",
    "then",
    "we",
    "have",
    "that",
    "it",
    "its",
    "this",
    "if",
    "iff",
    "implies",
    "and",
    "or",
    "not",
    "there",
    "exists",
    "for",
    "to",
    "in",
    "on",
    "with",
    "by",
}

_TEXT_NOISE = re.compile(r"[\s.,;:!?()\[\]{}'\"]+")
_CARET_RE = re.compile(r"\^")
_DIGIT_LETTER_RE = re.compile(r"(\d)([A-Za-z(])")  # 2n -> 2*n, 3( -> 3*(


# --- text normalization ------------------------------------------------------


def normalize_text(statement: str) -> str:
    """Fold a statement to one vocabulary: NFKC, LaTeX/Unicode math, synonyms,
    lower case, discourse stripped, whitespace collapsed."""
    if not statement:
        return ""
    for src, dst in _SUPERSCRIPTS.items():
        if src in statement:
            statement = statement.replace(src, dst)
    text = unicodedata.normalize("NFKC", statement)
    text = _MATH_DELIMITERS.sub(" ", text)
    for src, dst in _LATEX_COMMANDS:
        if src in text:
            text = text.replace(src, dst)
    for src, dst in _UNICODE_MATH.items():
        if src in text:
            text = text.replace(src, dst)
    for src, dst in _SMART_QUOTES.items():
        text = text.replace(src, dst)
    text = text.lower()
    text = _PREFIX_RE.sub("", text)
    for pattern, replacement in _LOGICAL_SYNONYMS:
        text = pattern.sub(replacement, text)
    text = _QED_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([:,;.])", r"\1", text)
    text = _TRAILING_RE.sub("", text)
    return text


def canonical_text(statement: str) -> str:
    """Conservative text canonicalization for non-symbolic statements."""
    return _TEXT_NOISE.sub(" ", normalize_text(statement)).strip()


def _preprocess(text: str) -> str:
    """Massage common math notation into something SymPy can parse."""
    text = _CARET_RE.sub("**", text)
    text = _DIGIT_LETTER_RE.sub(r"\1*\2", text)
    # implicit multiplication like "(a-b)(a+b)" is handled by the parser
    # transformation; only digit-letter pairs need manual help.
    return text


def _canon_expr(text: str, local_dict: dict[str, Any] | None = None):
    """Parse and canonicalize one side of an equation."""
    expr = parse_expr(_preprocess(text.strip()), local_dict=local_dict or {}, transformations=_TRANSFORMS)
    simplified = simplify(expr)
    free = sorted(simplified.free_symbols, key=lambda s: s.name)
    if free:
        from sympy import Symbol

        renamed = simplified.subs({s: Symbol(f"s{i}") for i, s in enumerate(free)}, simultaneous=True)
    else:
        renamed = simplified
    return str(renamed)


_SYMBOLIC_HINTS = ("+", "-", "*", "/", "^", "=", "(", ")", "**")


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


def _strip_quantifier(text: str) -> str:
    """Remove a leading ``for all ...:`` prefix (the variables are free anyway)."""
    text = _LEADING_LET_RE.sub("", text)
    return _QUANTIFIER_PREFIX_RE.sub("", text)


def symbolic_core(statement: str) -> str | None:
    """The equation core of a statement, or None when it is not symbolic.

    Strips a quantifier prefix and requires the remainder to look like a
    formula. The returned string still contains the ``=`` sign.
    """
    text = normalize_text(statement)
    if not text:
        return None
    text = _strip_quantifier(text)
    if "=" not in text:
        return None
    guarded = ["<=", ">=", "!=", "=>", "<", ">", "implies", "iff", " in ", "subset"]
    if any(op in text for op in guarded):
        return None
    if not _looks_symbolic(text):
        return None
    return text


def canonical_symbolic(statement: str, *, local_dict: dict[str, Any] | None = None) -> str | None:
    """Canonical form of an equation ``lhs = rhs``; None when not parseable.

    The key is ``canon(lhs) == canon(rhs)`` where each side is simplified and
    its variables renamed positionally. Two statements that are the same
    identity under a renaming of variables produce the same key; different
    identities do not. ``local_dict`` may supply assumption-carrying Symbols.
    """
    text = symbolic_core(statement)
    if text is None:
        return None
    try:
        lhs, rhs = text.split("=", 1)
        return f"{_canon_expr(lhs, local_dict)}=={_canon_expr(rhs, local_dict)}"
    except (SympifyError, SyntaxError, TypeError, ValueError, ZeroDivisionError):
        return None
    except Exception:  # sympy raises a wide variety on weird input
        return None


def canonicalize(statement: str) -> str:
    """Return the canonical key used for node comparison (cached)."""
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


def same_text(statement_a: str, statement_b: str) -> bool:
    """Same proposition after normalization (NOT a mathematical equivalence).

    Used by the novelty check: a candidate whose normalized text equals that
    of a known theorem is a re-statement, so it is never re-recorded as a new
    discovery. This is a bookkeeping decision, not a mathematical claim.
    """
    ca, cb = canonical_text(statement_a), canonical_text(statement_b)
    return bool(ca) and ca == cb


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


def tokens(statement: str) -> set[str]:
    """Content tokens of a statement (stop words removed)."""
    words = re.findall(r"[a-z0-9_]+", canonical_text(statement))
    return {w for w in words if w not in _STOPWORDS and len(w) > 1}


@lru_cache(maxsize=4096)
def similarity(statement_a: str, statement_b: str) -> float:
    """Token Jaccard overlap in ``[0, 1]`` — a *ranking* signal only.

    Used to surface near-duplicate candidates for human review. It is never
    evidence of mathematical equivalence and never feeds a validation verdict.
    """
    ta, tb = tokens(statement_a), tokens(statement_b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def similarity_to_any(statement: str, others: list[str], *, threshold: float = 0.8) -> str | None:
    """Return the first statement in ``others`` whose similarity to ``statement``
    reaches ``threshold`` (review signal for the novelty check), else None."""
    for other in others:
        if similarity(statement, other) >= threshold:
            return other
    return None
