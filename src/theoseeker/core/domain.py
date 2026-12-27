"""Mathematical domain registry (Module 0).

The domain is a first-class input of the whole methodology: it conditions which
concepts the analysis recognizes, which proof techniques are admissible, and
which generalizations make sense. This module loads the registry from
``config/domains.yaml`` and exposes small, testable helpers.
"""

from __future__ import annotations

from functools import lru_cache

from theoseeker.core.config import load_domains
from theoseeker.core.models import MathematicalDomain


@lru_cache(maxsize=1)
def registry() -> dict[str, MathematicalDomain]:
    """Load and cache the domain registry."""
    raw = load_domains()
    out: dict[str, MathematicalDomain] = {}
    for key, spec in raw.items():
        out[key] = MathematicalDomain(
            key=key,
            name=spec.get("name", key.replace("_", " ").title()),
            description=spec.get("description", ""),
            concepts=spec.get("concepts", []),
            typical_proof_techniques=spec.get("typical_proof_techniques", []),
        )
    return out


def get_domain(key: str) -> MathematicalDomain:
    """Return a domain by key; raises a helpful error for unknown keys."""
    domains = registry()
    if key not in domains:
        available = ", ".join(sorted(domains))
        raise KeyError(f"Unknown mathematical domain '{key}'. Available: {available}")
    return domains[key]


def known_keys() -> list[str]:
    return sorted(registry())


def is_known(key: str) -> bool:
    return key in registry()


def matches_domain(statement: str, domain_key: str, *, threshold: int = 2) -> bool:
    """Heuristic check that a statement mentions at least ``threshold`` concepts
    of the domain. Used as a cheap structural sanity filter for candidates.

    Case-insensitive, substring-based: intentionally conservative and
    language-agnostic for mathematical vocabulary.
    """
    domain = get_domain(domain_key)
    text = statement.lower()
    hits = sum(1 for concept in domain.concepts if concept.lower() in text)
    return hits >= threshold
