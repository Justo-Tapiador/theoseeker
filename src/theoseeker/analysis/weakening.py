"""Hypothesis weakening (roadmap v0.2): ablation turns "sufficient" into "necessary".

The backward engine marks every hypothesis it meets as merely *sufficient*,
because walking a proof backwards cannot tell which assumptions are really
needed. Deciding necessity "is exactly the research question" (methodology
§3.1). For a candidate that can be validated, part of that question has a
mechanical answer:

* **Drop one hypothesis** and validate the resulting, more general statement.
  - If the variant is **refuted with a witness**, that witness is a proof that
    the dropped hypothesis is *necessary* for the statement as phrased (given
    the remaining hypotheses) — a sharp, checkable piece of knowledge.
  - If the variant is **proven**, the hypothesis was *redundant*: the weaker
    statement is a strictly more general theorem, and is recorded with its
    genealogy.
  - Otherwise the variant is an open conjecture and the hypothesis stays
    "possibly unnecessary": no claim is made either way.

Weakening operators are deliberately structural (dropping a hypothesis) so
that every variant is well-formed by construction; no domain-specific
synonym tables are involved.
"""

from __future__ import annotations

from theoseeker.core.models import GeneralizationCandidate, ValidationResult, ValidationStatus

DROP = "drop"


class HypothesisWeakener:
    """Proposes weakened variants of a candidate by dropping hypotheses."""

    def __init__(self, *, max_variants: int = 3) -> None:
        self.max_variants = max(1, max_variants)

    def propose(self, candidate: GeneralizationCandidate) -> list[GeneralizationCandidate]:
        """One variant per droppable hypothesis (within the variant budget)."""
        variants: list[GeneralizationCandidate] = []
        hypotheses = list(candidate.hypotheses)
        if not hypotheses:
            return variants
        drops: list[list[str]] = [[h] for h in hypotheses]
        if len(hypotheses) > 1:
            drops.append(list(hypotheses))  # the unconditional statement
        for dropped in drops[: self.max_variants]:
            kept = [h for h in hypotheses if h not in dropped]
            variants.append(
                GeneralizationCandidate(
                    statement=candidate.statement,
                    hypotheses=kept,
                    conclusion=candidate.conclusion,
                    shared_structure=candidate.shared_structure,
                    source_theorems=list(candidate.source_theorems),
                    shared_nodes=list(candidate.shared_nodes),
                    generalization_level="condition",
                    proof_strategy=(
                        f"Hypothesis weakening of candidate {candidate.candidate_id}: "
                        f"dropped [{'; '.join(dropped)}]. "
                        "A refutation witness shows the dropped hypothesis is necessary; "
                        "a proof shows it was redundant."
                    ),
                    possible_counterexamples=list(candidate.possible_counterexamples),
                    discovery_generation=candidate.discovery_generation,
                    validation_status=ValidationStatus.UNVERIFIED,
                    parent_candidate_id=candidate.candidate_id,
                    weakening_of=candidate.candidate_id,
                    provenance={
                        "operator": DROP,
                        "dropped": dropped,
                        "kept": kept,
                        "weakening_of": candidate.candidate_id,
                    },
                )
            )
        return variants


def necessity_record(dropped: list[str], validation: ValidationResult) -> dict[str, str]:
    """What a weakened variant's validation says about the hypotheses it dropped."""
    status = validation.status
    record: dict[str, str] = {"dropped": "; ".join(dropped)}
    if status == ValidationStatus.REFUTED:
        witness = (
            validation.witnesses[0]
            if validation.witnesses
            else (validation.refuted_by[0] if validation.refuted_by else "refuted")
        )
        record.update(status="necessary", evidence=f"dropping it is refuted by a witness: {witness}")
    elif status == ValidationStatus.PROVEN:
        record.update(status="redundant", evidence="the statement holds without it (variant proven)")
    elif status == ValidationStatus.MALFORMED:
        record.update(status="unknown", evidence="weakened variant was ill-formed")
    else:
        record.update(
            status="possibly_redundant",
            evidence="weakened variant neither refuted nor proven: open conjecture",
        )
    return record
