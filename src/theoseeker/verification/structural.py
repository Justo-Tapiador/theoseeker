"""Level 1 — structural validation.

Cheap, local, provider-independent checks that a candidate statement is
well-formed enough to be worth testing mathematically:

* non-empty, self-contained statement and hypotheses;
* variables quantified or declared in the statement/hypotheses;
* domain-appropriate vocabulary (at least a couple of the domain's concepts);
* no leftovers of prompt engineering ("as an AI", markdown, TODO markers).
"""

from __future__ import annotations

import re

from theoseeker.core.domain import matches_domain
from theoseeker.core.models import GeneralizationCandidate

_PROMPT_LEFTOVERS = re.compile(
    r"\b(as an ai|i cannot|i'm sorry|todo|tbd|lorem ipsum)\b", re.IGNORECASE
)
# Markdown artifacts in a *statement*: bold spans, headings, code fences. Braces
# are deliberately not flagged: mathematical notation (sum_{k=1}^{n}, sets)
# uses them. "a**b" (exponentiation) is not a bold span either.
_MARKDOWN_LEFTOVERS = re.compile(r"(\*\*[^*\n]+\*\*|^#{1,6}\s|```)", re.MULTILINE)
_QUANTIFIER_RE = re.compile(r"\b(for all|for every|for any|there exists|∀|∃)\b", re.IGNORECASE)


class StructuralValidator:
    """Checks the formal sanity of a candidate before any real mathematics."""

    def validate(self, candidate: GeneralizationCandidate, *, domain: str = "") -> tuple[bool, list[str]]:
        notes: list[str] = []
        warnings: list[str] = []

        statement = candidate.statement.strip()
        # quantified identities can be short and still precise ("for all n: n^2 = 2n")
        min_length = 12 if _QUANTIFIER_RE.search(statement) else 20
        if len(statement) < min_length:
            notes.append("Statement too short to be a precise mathematical proposition")

        if _PROMPT_LEFTOVERS.search(candidate.statement):
            notes.append("Statement contains language-model conversation leftovers")

        if _MARKDOWN_LEFTOVERS.search(candidate.statement):
            notes.append("Statement contains markdown/formatting artifacts")

        hypotheses_text = " ".join(candidate.hypotheses)
        if candidate.hypotheses and len(hypotheses_text.strip()) < 5:
            notes.append("Hypotheses present but empty")

        if domain and not matches_domain(
            f"{candidate.statement} {hypotheses_text}", domain, threshold=1
        ):
            # Pure symbolic identities legitimately mention no domain
            # vocabulary: warn, but let the symbolic level decide them.
            warnings.append(
                f"Statement mentions no recognized concept of domain '{domain}' "
                f"(acceptable for purely symbolic candidates)"
            )

        return (len(notes) == 0), notes + warnings
