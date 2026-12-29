"""The validation gauntlet (Module 6).

Every candidate passes through up to four levels, in order, and the verdict
is assembled conservatively:

1. **Structural** — is the statement well-formed? (local) A malformed
   statement is *rejected* (``malformed``), never recorded as a refutation:
   ill-formed is not the same as false.
2. **Symbolic** — SymPy decides some identities exactly, honouring the
   hypotheses; a refutation carries a witness. (local)
3. **Numerical** — hypothesis-consistent random-point testing; can only
   refute, and only with a witness. (local)
4. **Adversarial** — the reasoning engine hunts counterexamples. Only a
   *high-confidence* refutation counts; weaker objections are recorded and
   (by default) withhold promotion to ``proven`` until a human reviews them.
5. **Proof** — the engine writes a decomposed proof; TheoSeeker checks the
   chain is complete: every step cites only earlier steps, nothing dangles,
   no gaps are declared. An equivalence ("iff") candidate needs one complete
   proof *per direction*. A complete chain yields ``proven`` with
   ``proof_origin = "engine"``; Lean 4 upgrades that to kernel verification.

A candidate that fails a refuting level is ``refuted`` with the witness.
Everything else stays a conjecture. The gauntlet never marks a statement
proven on the engine's word alone.
"""

from __future__ import annotations

import logging

from theoseeker.analysis.equivalence import split_iff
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
from theoseeker.verification.symbolic import verify_candidate_detailed

logger = logging.getLogger(__name__)


def check_proof_chain(steps: list[ProofStep], *, declared_gaps: list[str] | None = None) -> list[str]:
    """Static checks on a decomposed proof; returns the list of defects (empty = sound chain).

    * every dependency must name an *earlier* step (no forward, self or dangling citations);
    * a step justified as following from previous steps must cite at least one;
    * declared gaps are defects.
    """
    defects: list[str] = []
    for gap in declared_gaps or []:
        defects.append(f"declared gap: {gap}")
    if not steps:
        defects.append("no steps")
        return defects
    seen: set[str] = set()
    for index, step in enumerate(steps):
        if step.step_id in seen:
            defects.append(f"duplicate step id '{step.step_id}'")
        seen.add(step.step_id)
        for dep in step.dependencies:
            if dep == step.step_id:
                defects.append(f"step '{step.step_id}' cites itself")
            elif dep not in seen:
                defects.append(f"step '{step.step_id}' cites '{dep}', which is not an earlier step")
        if not step.dependencies and step.justification_type == "previous_step" and index > 0:
            defects.append(f"step '{step.step_id}' claims to follow from previous steps but cites none")
    return defects


class ProofValidator:
    """Assembles the validation levels into a single verdict."""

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
        objections_block_proof: bool = True,
    ) -> None:
        self.provider = provider
        self.domain = domain
        self.structural = StructuralValidator()
        self.symbolic_enabled = symbolic
        self.numerical_enabled = numerical
        self.numerical_cases = numerical_cases
        self.lean_bridge = LeanBridge(timeout_seconds=lean_timeout_seconds)
        self.lean_enabled = lean
        self.objections_block_proof = objections_block_proof

    def validate(self, candidate: GeneralizationCandidate) -> tuple[ValidationResult, list[DiscoveryEvent]]:
        events: list[DiscoveryEvent] = []
        result = ValidationResult(candidate_id=candidate.candidate_id)
        domain = self.domain or ""
        hypotheses = list(candidate.hypotheses)

        # Level 1 — structural ------------------------------------------------
        structural_ok, notes = self.structural.validate(candidate, domain=domain)
        result.structural_ok = structural_ok
        result.notes.extend(notes)
        if not structural_ok:
            failures = [n for n in notes if "mentions no recognized concept" not in n]
            events.append(
                DiscoveryEvent(
                    kind="validation",
                    message="Structural validation rejected the statement as ill-formed: "
                    + "; ".join(failures),
                )
            )
            result.status = ValidationStatus.MALFORMED
            result.notes.append("rejected: ill-formed statement (not a mathematical refutation)")
            return result, events
        result.status = ValidationStatus.STRUCTURAL_OK
        events.append(DiscoveryEvent(kind="validation", message="Level 1 passed: structural validation"))

        # Level 2 — symbolic ---------------------------------------------------
        if self.symbolic_enabled:
            verdict = verify_candidate_detailed(candidate.statement, hypotheses)
            result.symbolic_ok = verdict.result
            if verdict.result is True:
                result.status = ValidationStatus.SYMBOLIC_OK
                result.notes.append(f"symbolic: {verdict.reason}")
                events.append(
                    DiscoveryEvent(
                        kind="validation",
                        message=f"Level 2 passed: symbolic identity verified by SymPy ({verdict.reason})",
                    )
                )
            elif verdict.result is False:
                result.status = ValidationStatus.REFUTED
                witness = verdict.witness.describe() if verdict.witness else verdict.reason
                result.refuted_by.append(f"symbolic: {verdict.reason}")
                result.witnesses.append(witness)
                events.append(
                    DiscoveryEvent(
                        kind="validation",
                        message=f"Level 2 REFUTED the candidate symbolically — {verdict.reason}",
                    )
                )
                return result, events
            else:
                events.append(
                    DiscoveryEvent(
                        kind="validation",
                        message="Level 2 not applicable: statement not in a decidable symbolic form",
                    )
                )

        # Level 3 — numerical --------------------------------------------------
        if self.numerical_enabled:
            numeric, witnesses = probe_candidate_numerically(
                candidate.statement, cases=self.numerical_cases, hypotheses=hypotheses
            )
            if numeric is False:
                result.numerical_ok = False
                result.status = ValidationStatus.REFUTED
                result.refuted_by.extend(f"numerical counterexample: {w}" for w in witnesses)
                result.witnesses.extend(witnesses)
                events.append(
                    DiscoveryEvent(
                        kind="validation",
                        message=f"Level 3 REFUTED the candidate numerically — {witnesses[:1]}",
                    )
                )
                return result, events
            if numeric is True:
                result.numerical_ok = True
                if result.status == ValidationStatus.STRUCTURAL_OK:
                    result.status = ValidationStatus.NUMERICALLY_TESTED
                events.append(
                    DiscoveryEvent(
                        kind="validation",
                        message="Level 3 passed: no hypothesis-consistent counterexample in sampled cases",
                    )
                )
            else:
                events.append(
                    DiscoveryEvent(
                        kind="validation", message="Level 3 not applicable: no decidable numerical form"
                    )
                )

        # Level 4a — adversarial counterexample hunt (engine) -----------------
        if self.provider is not None:
            refuted = self._adversarial_check(candidate, result, events)
            if refuted:
                return result, events

        # Level 4b — engine-generated decomposed proof ------------------------
        proven_by_engine = False
        if self.provider is not None:
            proven_by_engine = self._proof_check(candidate, result, events)
            if proven_by_engine and result.objections and self.objections_block_proof:
                events.append(
                    DiscoveryEvent(
                        kind="validation",
                        message=f"Proof chain complete, but {len(result.objections)} reviewer objection(s) "
                        "remain unresolved: candidate stays a conjecture pending review",
                    )
                )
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
                result.proof_complete = True
                result.proof_origin = "lean"
                return result, events

        if proven_by_engine:
            result.status = ValidationStatus.PROVEN
            result.proof_complete = True
            result.proof_origin = "engine"
            events.append(
                DiscoveryEvent(
                    kind="validation",
                    message="Candidate engine-verified: complete gapless step chain "
                    "(formal Lean verification still recommended)",
                )
            )
        elif result.objections:
            result.status = ValidationStatus.NUMERICALLY_TESTED if result.numerical_ok else result.status
        return result, events

    # --- helpers -------------------------------------------------------------

    def _adversarial_check(
        self, candidate: GeneralizationCandidate, result: ValidationResult, events: list[DiscoveryEvent]
    ) -> bool:
        provider = self.provider
        assert provider is not None  # only called when a provider is configured
        system_prompt, user_prompt, _v = render_prompt(
            "find_counterexamples",
            statement=candidate.statement,
            hypotheses="\n".join(f"- {h}" for h in candidate.hypotheses) or "- (none stated)",
        )
        response = provider.ask(system_prompt, user_prompt, schema="find_counterexamples")
        assert isinstance(response, CounterexampleResponse)
        high = [c for c in response.counterexamples if c.confidence == "high"]
        others = [c for c in response.counterexamples if c.confidence != "high"]
        if response.verdict == "refuted" and high:
            result.status = ValidationStatus.REFUTED
            result.refuted_by.extend(f"adversarial: {c.description} ({c.reasoning})" for c in high)
            events.append(
                DiscoveryEvent(
                    kind="validation",
                    message=f"Adversarial check refuted the candidate: {high[0].description}",
                )
            )
            return True
        if others:
            result.objections.extend(
                f"{c.confidence} confidence: {c.description} ({c.reasoning})" for c in others
            )
            events.append(
                DiscoveryEvent(
                    kind="validation",
                    message=f"Adversarial check raised {len(others)} objection(s) below refuting "
                    "confidence (recorded; not a refutation)",
                )
            )
        else:
            events.append(
                DiscoveryEvent(kind="validation", message="Adversarial check found no counterexample")
            )
        return False

    def _proof_check(
        self, candidate: GeneralizationCandidate, result: ValidationResult, events: list[DiscoveryEvent]
    ) -> bool:
        """Engine proof, one chain per direction for an equivalence statement."""
        halves = split_iff(candidate.statement)
        targets: list[tuple[str, str]] = [("whole", candidate.statement)]
        if halves is not None:
            left, right = halves
            targets = [
                ("forward", f"{left} implies {right}"),
                ("backward", f"{right} implies {left}"),
            ]
        complete = True
        for direction, target in targets:
            ok = self._prove_one(candidate, target, direction, result, events)
            if halves is not None:
                result.directions[direction] = ok  # per-direction evidence for iff
            complete = complete and ok
        return complete

    def _prove_one(
        self,
        candidate: GeneralizationCandidate,
        target: str,
        direction: str,
        result: ValidationResult,
        events: list[DiscoveryEvent],
    ) -> bool:
        if direction == "whole":
            hypotheses = "\n".join(f"- {h}" for h in candidate.hypotheses) or "- (none stated)"
        else:
            which = (
                "forward (left implies right)" if direction == "forward" else "backward (right implies left)"
            )
            note = f"This is the '{which}' direction of the equivalence: {candidate.statement}"
            listed = "\n".join(f"- {h}" for h in candidate.hypotheses) or "- (none stated)"
            hypotheses = f"{listed}\n- {note}"
        system_prompt, user_prompt, _v = render_prompt(
            "generate_proof",
            statement=target,
            hypotheses=hypotheses,
            domain_name=self.domain.replace("_", " ").title() or "General",
        )
        provider = self.provider
        assert provider is not None  # only called when a provider is configured
        response = provider.ask(system_prompt, user_prompt, schema="generate_proof")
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
        if direction == "whole":
            result.proof_steps = steps
            result.proof_gaps = list(response.gaps)
        else:
            result.proof_steps.extend(
                ProofStep(
                    step_id=f"{direction}:{s.step_id}",
                    statement=s.statement,
                    dependencies=[f"{direction}:{d}" for d in s.dependencies],
                    justification=s.justification,
                    justification_type=s.justification_type,
                )
                for s in steps
            )
            result.proof_gaps.extend(f"{direction}: {g}" for g in response.gaps)

        label = "" if direction == "whole" else f" ({direction} direction)"
        if not response.proof_complete:
            events.append(
                DiscoveryEvent(kind="validation", message=f"Engine declared the proof incomplete{label}")
            )
            return False
        if response.gaps:
            events.append(
                DiscoveryEvent(
                    kind="validation", message=f"Proof{label} has {len(response.gaps)} declared gap(s)"
                )
            )
            return False
        defects = check_proof_chain(steps)
        if defects:
            events.append(
                DiscoveryEvent(
                    kind="validation",
                    message=f"Proof chain{label} rejected: " + "; ".join(defects[:3]),
                )
            )
            return False
        events.append(
            DiscoveryEvent(kind="validation", message=f"Engine proof chain{label} complete and connected")
        )
        return True
