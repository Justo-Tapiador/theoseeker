"""Proof decomposition (Module 2): proofs in, logical steps out.

The decomposer sends each proof to the reasoning engine with the
``decompose_proof`` prompt and validates the response against the expected
schema. It never trusts the engine blindly:

* steps are re-numbered defensively and unknown justification types mapped to
  ``intermediate``;
* dependencies pointing to non-existent steps are reported as
  ``missing_justifications`` instead of being invented;
* the engine's own admissions (missing justifications, open questions) are
  preserved — they are research signals, not errors.
"""

from __future__ import annotations

import logging

from theoseeker.core.models import (
    DiscoveryEvent,
    Proof,
    ProofStep,
    Theorem,
)
from theoseeker.llm.base import LLMProvider
from theoseeker.llm.prompts import render_prompt
from theoseeker.llm.response_parser import DecomposeResponse

logger = logging.getLogger(__name__)


class ProofDecomposer:
    """Turns proof text into structured, dependency-linked steps."""

    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider

    def decompose(self, theorem: Theorem, proof_text: str) -> tuple[Proof, list[DiscoveryEvent]]:
        """Decompose one proof; returns the structured proof and an event log."""
        events: list[DiscoveryEvent] = []
        domain_name = theorem.domain.replace("_", " ").title() if theorem.domain else "General"

        system_prompt, user_prompt, _version = render_prompt(
            "decompose_proof",
            domain_name=domain_name,
            theorem_name=theorem.name,
            statement=theorem.statement,
            hypotheses="\n".join(f"- {h}" for h in theorem.hypothesis_texts) or "- (none stated)",
            proof_text=proof_text,
        )

        events.append(
            DiscoveryEvent(
                kind="ai",
                message=f"Requesting decomposition of '{theorem.name}' from {self.provider.name}",
            )
        )
        response = self.provider.ask(system_prompt, user_prompt, schema="decompose_proof")
        assert isinstance(response, DecomposeResponse)  # guaranteed by schema validation

        steps, known_ids = [], set()
        for i, raw in enumerate(response.steps, start=1):
            dependencies = [d for d in raw.dependencies if d != raw.id]
            unknown = [d for d in dependencies if d not in known_ids]
            # only forward references can be known at this point; report the rest
            for dep in unknown:
                if dep not in {s.step_id for s in response.steps}:
                    response.missing_justifications.append(
                        f"Step {raw.id} depends on unknown step '{dep}'"
                    )
            steps.append(
                ProofStep(
                    step_id=raw.id or f"S{i}",
                    statement=raw.statement,
                    dependencies=dependencies,
                    justification=raw.justification,
                    justification_type=raw.justification_type,
                )
            )
            known_ids.add(raw.id or f"S{i}")

        if not steps:
            events.append(
                DiscoveryEvent(
                    kind="math",
                    message=f"'{theorem.name}' produced no decomposition steps",
                )
            )

        proof = Proof(
            theorem_id=theorem.theorem_id,
            original_text=proof_text,
            steps=steps,
            missing_justifications=response.missing_justifications,
            open_questions=response.open_questions,
        )
        events.append(
            DiscoveryEvent(
                kind="math",
                message=f"Decomposed '{theorem.name}' into {len(steps)} steps "
                f"({len(proof.missing_justifications)} missing justifications reported)",
            )
        )
        return proof, events
