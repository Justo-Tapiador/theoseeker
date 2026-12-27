"""Generalization engine (Module 5): from convergences to new statements.

Receives the theorems analysed, the shared nodes detected and the
necessary-vs-sufficient classification of each dependency chain, and asks the
reasoning engine for candidate generalizations. Then it enforces the
methodology's invariants locally:

* every candidate is a **conjecture** (``status`` is rewritten, whatever the
  engine claimed);
* genealogy is preserved: source theorems, shared nodes, generation;
* hypothesis weakening is recorded explicitly (which conditions were marked
  merely sufficient and are being dropped or weakened);
* the engine may not exceed the configured candidate budget.
"""

from __future__ import annotations

import logging

from theoseeker.analysis.backward_engine import BackwardEngine, RetroAnalysis
from theoseeker.core.domain import get_domain
from theoseeker.core.models import (
    DiscoveryEvent,
    GeneralizationCandidate,
    SharedNode,
    Theorem,
    ValidationStatus,
)
from theoseeker.llm.base import LLMProvider
from theoseeker.llm.prompts import render_prompt
from theoseeker.llm.response_parser import GeneralizeResponse

logger = logging.getLogger(__name__)


class Generalizer:
    """Proposes candidate generalizations from detected convergences."""

    def __init__(self, provider: LLMProvider, *, max_candidates: int = 8) -> None:
        self.provider = provider
        self.max_candidates = max_candidates
        self.backward = BackwardEngine()

    def generate(
        self,
        theorems: list[Theorem],
        shared_nodes: list[SharedNode],
        *,
        generation: int = 0,
        retro_analyses: list[RetroAnalysis] | None = None,
        guidance: list[str] | None = None,
    ) -> tuple[list[GeneralizationCandidate], list[DiscoveryEvent]]:
        events: list[DiscoveryEvent] = []
        if not shared_nodes:
            events.append(DiscoveryEvent(kind="math", message="No shared nodes: nothing to generalize"))
            return [], events

        domain = theorems[0].domain if theorems else ""
        domain_obj = get_domain(domain) if domain else None

        theorems_block = "\n".join(
            f"- [{t.theorem_id}] {t.name}: {t.statement}\n"
            f"  Hypotheses: {'; '.join(t.hypothesis_texts) or '(none)'}"
            for t in theorems
        )
        nodes_block = "\n".join(
            f"- '{n.text}' (canonical: {n.canonical_form or 'n/a'}), "
            f"appearing in {len(n.appeared_in)} proofs"
            for n in shared_nodes
        )

        guidance_lines = ""
        if guidance:
            guidance_lines = "\nRESEARCH GUIDANCE FROM THE USER (follow it):\n" + "\n".join(
                f"- {g}" for g in guidance
            )

        system_prompt, user_prompt, _v = render_prompt(
            "propose_generalization",
            domain_name=domain_obj.name if domain_obj else "General",
            domain_concepts=", ".join(domain_obj.concepts) if domain_obj else "",
            theorems=theorems_block,
            shared_nodes=nodes_block + guidance_lines,
        )

        events.append(
            DiscoveryEvent(
                kind="ai",
                message=f"Requesting generalization candidates from {self.provider.name} "
                f"({len(shared_nodes)} shared nodes)",
            )
        )
        response = self.provider.ask(system_prompt, user_prompt, schema="propose_generalization")
        assert isinstance(response, GeneralizeResponse)

        weak_hypotheses = self._weak_hypotheses(theorems, retro_analyses or [])

        candidates: list[GeneralizationCandidate] = []
        for payload in response.candidates[: self.max_candidates]:
            provenance = {
                "shared_structure": response.shared_structure,
                "weak_hypotheses": weak_hypotheses,
            }
            candidates.append(
                GeneralizationCandidate(
                    statement=payload.statement,
                    hypotheses=payload.hypotheses,
                    conclusion=payload.conclusion,
                    shared_structure=response.shared_structure,
                    source_theorems=[
                        s if s.startswith(("THM", "CAND")) else s
                        for s in payload.source_theorems
                    ]
                    or [t.theorem_id for t in theorems],
                    shared_nodes=payload.shared_nodes or [n.text for n in shared_nodes],
                    generalization_level=payload.generalization_level,
                    proof_strategy=payload.proof_strategy,
                    possible_counterexamples=payload.possible_counterexamples,
                    discovery_generation=generation,
                    validation_status=ValidationStatus.UNVERIFIED,
                    provenance=provenance,
                )
            )
        events.append(
            DiscoveryEvent(
                kind="math",
                message=f"Generated {len(candidates)} generalization candidates "
                f"(all stored as conjectures)",
            )
        )
        return candidates, events

    def _weak_hypotheses(
        self, theorems: list[Theorem], retros: list[RetroAnalysis]
    ) -> list[str]:
        """Hypotheses marked merely sufficient by retro-analysis — the prime
        suspects for weakening."""
        out: list[str] = []
        seen: set[str] = set()
        for analysis in retros:
            for node in analysis.sufficient_conditions:
                if node.role == "hypothesis" and node.statement not in seen:
                    seen.add(node.statement)
                    out.append(node.statement)
        for theorem in theorems:
            for hyp in theorem.hypotheses:
                if not hyp.necessary and hyp.text not in seen:
                    seen.add(hyp.text)
                    out.append(hyp.text)
        return out
