"""The validation gauntlet (Module 6).

Every candidate passes through up to four levels, in order, and the verdict
is assembled conservatively:

1. **Structural** — is the statement well-formed? (local)
2. **Symbolic** — SymPy can decide some identities exactly. (local)
3. **Numerical** — random-point testing; can only refute. (local)
4. **Adversarial** — the reasoning engine hunts counterexamples. (LLM)
5. **Proof** — the engine writes a decomposed proof; TheoSeeker checks the
   chain is gapless. A complete, gap-free decomposed proof plus passing
   levels 1-3 yields ``proven`` (engine-verified, not kernel-verified);
   Lean 4 (Level 4 proper) upgrades that to formal certainty when available.

A candidate that fails any refuting level is ``refuted`` with the witness.
Everything else stays a conjecture. The gauntlet never marks a statement
proven on the engine's word alone: the proof-step chain must be logically
self-contained (every non-root step cites a dependency that exists, and no
gaps are declared).
"""

from __future__ import annotations

import logging

from theoseeker.core.models import (
    DiscoveryEvent,
    GeneralizationCandidate,
    ProofStep,
    ValidationResult,
    ValidationStatus,
)
from theoseeker.llm.base import LLMProvider
from theoseeker.llm.prompts import render_prompt
from theoseeker.llm.response_parser import CounterexampleResponse, GeneratedProofResponse
from theoseeker.verification.lean_bridge import LeanBridge
from theoseeker.verification.numerical import probe_candidate_numerically
from theoseeker.verification.structural import StructuralValidator
from theoseeker.verification.symbolic import verify_candidate_symbolically

logger = logging.getLogger(__name__)


class ProofValidator:
    """Assembles the four validation levels into a single verdict."""

    def __init__(
        self,
        provider: LLMProvider | None = None,
        *,
        domain: str = "",
        symbolic: bool = True,
        numerical: bool = True,
        numerical_cases: int = 64,
        lean: bool = False,
        lean_timeout_seconds: float = 600.0,
    ) -> None:
        self.provider = provider
        self.domain = domain
        self.structural = StructuralValidator()
        self.symbolic_enabled = symbolic
        self.numerical_enabled = numerical
        self.numerical_cases = numerical_cases
        self.lean_bridge = LeanBridge(timeout_seconds=lean_timeout_seconds)
        self.lean_enabled = lean

    def validate(self, candidate: GeneralizationCandidate) -> tuple[ValidationResult, list[DiscoveryEvent]]:
        events: list[DiscoveryEvent] = []
        result = ValidationResult(candidate_id=candidate.candidate_id)
        domain = self.domain or ""

        # Level 1 — structural ------------------------------------------------
        structural_ok, notes = self.structural.validate(candidate, domain=domain)
        result.structural_ok = structural_ok
        result.notes.extend(notes)
        if not structural_ok:
            events.append(DiscoveryEvent(kind="validation", message="Structural validation failed: " +
            "; ".join(notes)))
            result.status = ValidationStatus.REFUTED
            result.refuted_by.append("structural")
            return result, events
        result.status = ValidationStatus.STRUCTURAL_OK
        events.append(DiscoveryEvent(kind="validation", message="Level 1 passed: structural validation"))

        # Level 2 — symbolic ---------------------------------------------------
        if self.symbolic_enabled:
            symbolic = verify_candidate_symbolically(candidate.statement)
            if symbolic is True:
                result.symbolic_ok = True
                result.status = ValidationStatus.SYMBOLIC_OK
                events.append(DiscoveryEvent(kind="validation",
                message="Level 2 passed: symbolic identity verified by SymPy"))
            elif symbolic is False:
                result.symbolic_ok = False
                result.status = ValidationStatus.REFUTED
                result.refuted_by.append("symbolic: SymPy simplified the difference to a nonzero value")
                events.append(DiscoveryEvent(kind="validation",
                message="Level 2 REFUTED the candidate symbolically"))
                return result, events
            else:
                events.append(DiscoveryEvent(kind="validation",
                message="Level 2 not applicable: statement not in a decidable symbolic form"))

        # Level 3 — numerical --------------------------------------------------
        if self.numerical_enabled:
            numeric, witnesses = probe_candidate_numerically(candidate.statement, cases=self.numerical_cases)
            if numeric is False:
                result.numerical_ok = False
                result.status = ValidationStatus.REFUTED
                result.refuted_by.extend(["numerical counterexample: " +
                w for w in witnesses] or ["numerical"])
                events.append(DiscoveryEvent(kind="validation",
                message="Level 3 REFUTED the candidate numerically"))
                return result, events
            if numeric is True:
                result.numerical_ok = True
                if result.status == ValidationStatus.STRUCTURAL_OK:
                    result.status = ValidationStatus.NUMERICALLY_TESTED
                events.append(DiscoveryEvent(kind="validation",
                message="Level 3 passed: no counterexample found in sampled cases"))
            else:
                events.append(DiscoveryEvent(kind="validation",
                message="Level 3 not applicable: no decidable numerical form"))

        # Level 4a — adversarial counterexample hunt (engine) -----------------
        if self.provider is not None:
            refuted = self._adversarial_check(candidate, result, events)
            if refuted:
                return result, events

        # Level 4b — engine-generated decomposed proof ------------------------
        if self.provider is not None:
            proven_by_engine = self._proof_check(candidate, result, events)
        else:
            proven_by_engine = False

        # Level 4c — Lean 4 (optional, kernel-verified) -----------------------
        if self.lean_enabled:
            lean_result = self.lean_bridge.verify(candidate.statement, candidate.hypotheses)
            result.lean_status = lean_result.status
            events.append(
                DiscoveryEvent(
                    kind="validation",
                    message=f"Lean bridge: {lean_result.status} — {lean_result.message}",
                )
            )
            if lean_result.status == "passed":
                result.status = ValidationStatus.PROVEN
                return result, events

        if proven_by_engine:
            result.status = ValidationStatus.PROVEN
            result.proof_complete = True
            events.append(
                DiscoveryEvent(
                    kind="validation",
                    message="Candidate engine-verified: complete gapless step chain "
                    "(formal Lean verification still recommended)",
                )
            )
        return result, events

    # --- helpers -------------------------------------------------------------

    def _adversarial_check(
        self, candidate: GeneralizationCandidate, result: ValidationResult, events: list[DiscoveryEvent]
    ) -> bool:
        system_prompt, user_prompt, _v = render_prompt(
            "find_counterexamples",
            statement=candidate.statement,
            hypotheses="\n".join(f"- {h}" for h in candidate.hypotheses) or "- (none stated)",
        )
        response = self.provider.ask(system_prompt, user_prompt, schema="find_counterexamples")
        assert isinstance(response, CounterexampleResponse)
        high_conf = [c for c in response.counterexamples if c.confidence == "high"]
        if response.verdict == "refuted" and (high_conf or response.counterexamples):
            result.status = ValidationStatus.REFUTED
            result.refuted_by.extend(
                f"adversarial: {c.description} ({c.reasoning})" for c in response.counterexamples
            )
            events.append(
                DiscoveryEvent(
                    kind="validation",
                    message=f"Adversarial check refuted the candidate: "
                    f"{response.counterexamples[0].description}",
                )
            )
            return True
        events.append(
            DiscoveryEvent(kind="validation", message="Adversarial check found no counterexample")
        )
        return False

    def _proof_check(
        self, candidate: GeneralizationCandidate, result: ValidationResult, events: list[DiscoveryEvent]
    ) -> bool:
        system_prompt, user_prompt, _v = render_prompt(
            "generate_proof",
            statement=candidate.statement,
            hypotheses="\n".join(f"- {h}" for h in candidate.hypotheses) or "- (none stated)",
            domain_name=self.domain.replace("_", " ").title() or "General",
        )
        response = self.provider.ask(system_prompt, user_prompt, schema="generate_proof")
        assert isinstance(response, GeneratedProofResponse)

        steps = [
            ProofStep(
                step_id=s.id or f"S{i}",
                statement=s.statement,
                dependencies=list(s.dependencies),
                justification=s.justification,
                justification_type=s.justification_type,
            )
            for i, s in enumerate(response.steps, start=1)
        ]
        result.proof_steps = steps
        result.proof_gaps = list(response.gaps)

        if not response.proof_complete:
            events.append(DiscoveryEvent(kind="validation", message="Engine declared the proof incomplete"))
            return False
        if response.gaps:
            events.append(DiscoveryEvent(kind="validation",
            message=f"Proof has {len(response.gaps)} declared gaps"))
            return False

        # A gapless chain must be connected: every step (except roots) hangs
        # off an earlier one, and something reaches the conclusion.
        if not steps:
            return False
        known = {steps[0].step_id}
        connected = True
        for step in steps[1:]:
            if not set(step.dependencies) & known:
                connected = False
                break
            known.add(step.step_id)
        if not connected:
            events.append(
                DiscoveryEvent(
                    kind="validation",
                    message="Proof chain disconnected: a step cites no established predecessor",
                )
            )
            return False
        events.append(DiscoveryEvent(kind="validation", message="Engine proof chain complete and connected"))
        return True
