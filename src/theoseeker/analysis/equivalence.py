"""Equivalence detection (roadmap v0.2): recognising and splitting ``iff``.

Two things live here, both deliberately conservative:

* :func:`split_iff` recognises an equivalence statement ("A if and only if B",
  "A ⟺ B", "A exactly when B") and returns its two halves. A proof of an
  equivalence is a proof of *two* implications, so the validator asks for one
  proof per direction instead of a single chain that might establish only one.
* :func:`equivalence_classes` groups statements whose **symbolic** canonical
  keys coincide. Only symbolic identity counts as an equivalence: prose
  that merely looks alike is never declared equivalent (methodology invariant).

Both are structural operations on text; neither claims mathematical truth.
"""

from __future__ import annotations

import re

from theoseeker.ingestion.normalizer import canonicalize, normalize_text

# Ordered: longer connectives first so "if and only if" is not split at "if".
_IFF_SPLIT = re.compile(
    r"\s*(?:\bif and only if\b|\biff\b|\bexactly when\b|\bexactly if\b|\bjust in case\b|"
    r"\bis equivalent to\b|\bcharacteri[sz]es\b|⟺|⇔|↔|\s*<=>\s*)\s*",
    re.IGNORECASE,
)
_IMPLICATION_SPLIT = re.compile(r"\s*(?:\bimplies\b|\bthen\b|\bonly if\b|⇒|⟹|->|→)\s*", re.IGNORECASE)


def _clean(part: str) -> str:
    part = re.sub(r"\s+", " ", part).strip().strip(",;")
    part = part.rstrip(".")
    part = re.sub(r"^(?:then|we have|it follows that)\s+", "", part, flags=re.IGNORECASE)
    return part


def split_iff(statement: str) -> tuple[str, str] | None:
    """Return ``(left, right)`` for an equivalence statement, else None.

    Only a *top-level* connective is accepted: exactly one equivalence
    connective in the whole statement, with non-empty sides.
    """
    matches = list(_IFF_SPLIT.finditer(statement))
    if len(matches) != 1:
        return None
    match = matches[0]
    left, right = _clean(statement[: match.start()]), _clean(statement[match.end() :])
    if not left or not right:
        return None
    return left, right


def split_implication(statement: str) -> tuple[str, str] | None:
    """Return ``(premise, conclusion)`` for a one-directional implication, else None."""
    matches = list(_IMPLICATION_SPLIT.finditer(statement))
    if len(matches) != 1:
        return None
    match = matches[0]
    left, right = _clean(statement[: match.start()]), _clean(statement[match.end() :])
    if not left or not right:
        return None
    left = re.sub(r"^if\s+", "", left, flags=re.IGNORECASE)
    return left, right


def is_equivalence(statement: str) -> bool:
    return split_iff(statement) is not None


def directions_of(statement: str) -> list[tuple[str, str]]:
    """The implications an equivalence statement asserts: (lhs ⇒ rhs), (rhs ⇒ lhs)."""
    halves = split_iff(statement)
    if halves is None:
        return []
    left, right = halves
    return [("forward", f"{left} implies {right}"), ("backward", f"{right} implies {left}")]


def canonical_key(statement: str) -> str:
    """Canonical key of a statement: symbolic when possible, else normalized text."""
    return canonicalize(statement)


def equivalence_classes(statements: dict[str, str]) -> list[list[str]]:
    """Group ids whose statements are *symbolically* identical.

    ``statements`` maps id → statement text. Prose agreement is deliberately
    ignored here: it would need a semantic judgement nobody has made.
    """
    buckets: dict[str, list[str]] = {}
    for key, statement in statements.items():
        canon = canonicalize(statement)
        if canon.startswith("sym:"):
            buckets.setdefault(canon, []).append(key)
    return [sorted(members) for members in buckets.values() if len(members) > 1]


def duplicate_statements(statements: dict[str, str]) -> list[list[str]]:
    """Group ids whose *normalized text* is identical (bookkeeping duplicates)."""
    buckets: dict[str, list[str]] = {}
    for key, statement in statements.items():
        text = normalize_text(statement)
        if text:
            buckets.setdefault(text, []).append(key)
    return [sorted(members) for members in buckets.values() if len(members) > 1]
