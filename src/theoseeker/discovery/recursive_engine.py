"""The recursive discovery engine (Modules 5-7 + the generative loop).

One generation = the full methodological cycle:

1. load the knowledge available in the project (theorems + validated
   discoveries of previous generations);
2. decompose proofs (or reuse curated steps), build dependency graphs;
3. walk them backwards (retro-analysis, necessary vs. sufficient);
4. detect convergences across proofs, and symbolic equivalence classes;
5. generate generalization candidates (all conjectures; in supervised mode
   the human approves them before anything is validated);
6. push each candidate through the validation gauntlet, then its
   hypothesis-weakening variants — a refuted variant proves the dropped
   hypothesis was necessary, a proven variant proves it was redundant;
7. validated results re-enter the knowledge base as ``discovered`` theorems
   with full genealogy — and become input for the next generation
   (``T_{n+1} = F(T_n, K_n)``).

Honesty rules enforced here, whatever the engine proposes:

* a theorem already in the library is never presented again as a discovery
  (novelty is checked on canonical keys, not on raw strings);
* only source identifiers that name real theorems enter the genealogy;
* an ill-formed candidate is *rejected*, never recorded as a refutation;
* an equivalence proven in one direction only yields that implication as a
  theorem; the converse is recorded as an open conjecture;
* when the API budget is exhausted the generation stops at a checkpoint and
  keeps every partial result.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from theoseeker.analysis.backward_engine import BackwardEngine
from theoseeker.analysis.convergence import ConvergenceDetector
from theoseeker.analysis.equivalence import directions_of, equivalence_classes
from theoseeker.analysis.generalizer import Generalizer
from theoseeker.analysis.proof_decomposer import ProofDecomposer
from theoseeker.analysis.weakening import HypothesisWeakener, necessity_record
from theoseeker.core.models import (
    DiscoveryEvent,
    GeneralizationCandidate,
    GenerationResult,
    Hypothesis,
    Theorem,
    TheoremStatus,
    ValidationResult,
    ValidationStatus,
)
from theoseeker.graph.proof_graph import GraphBuilder, ProofGraph
from theoseeker.ingestion.loader import load_library
from theoseeker.ingestion.normalizer import are_equivalent, canonical_text, same_text, similarity
from theoseeker.llm.budget import BudgetExhausted
from theoseeker.storage.repository import Repository
from theoseeker.verification.proof_validator import ProofValidator

logger = logging.getLogger(__name__)

# Candidates: a callable that receives the proposed candidates and returns the
# approved ones (it may block, persist, ask a human...). None = approve all.
ApprovalGate = Callable[[list[GeneralizationCandidate]], list[GeneralizationCandidate]]
Checkpoint = Callable[[], None]

NEAR_DUPLICATE_SIMILARITY = 0.85


class RecursiveDiscoveryEngine:
    """Executes discovery generations for one project."""

    def __init__(
        self,
        *,
        provider,
        repository: Repository,
        input_dir: str,
        domain: str,
        max_candidates: int = 8,
        symbolic: bool = True,
        numerical: bool = True,
        lean: bool = False,
        numerical_cases: int = 64,
        weakening: bool = True,
        max_weakened_variants: int = 3,
        objections_block_proof: bool = True,
    ) -> None:
        self.provider = provider
        self.repository = repository
        self.input_dir = input_dir
        self.domain = domain
        self.decomposer = ProofDecomposer(provider)
        self.backward = BackwardEngine()
        self.detector = ConvergenceDetector()
        self.generalizer = Generalizer(provider, max_candidates=max_candidates)
        self.weakener = HypothesisWeakener(max_variants=max_weakened_variants)
        self.weakening_enabled = weakening
        self.validator = ProofValidator(
            provider,
            domain=domain,
            symbolic=symbolic,
            numerical=numerical,
            numerical_cases=numerical_cases,
            lean=lean,
            objections_block_proof=objections_block_proof,
        )

    # --- one generation --------------------------------------------------------

    def run_generation(
        self,
        generation: int,
        *,
        project_id: str | None = None,
        guidance: list[str] | None = None,
        on_event: Callable[[DiscoveryEvent], None] | None = None,
        checkpoint: Checkpoint | None = None,
        approval: ApprovalGate | None = None,
    ) -> GenerationResult:
        events: list[DiscoveryEvent] = []

        def emit(event: DiscoveryEvent) -> None:
            events.append(event)
            if on_event is not None:
                on_event(event)

        def safe_point() -> None:
            if checkpoint is not None:
                checkpoint()

        result = GenerationResult(generation=generation)
        try:
            self._run_generation(generation, result, events, emit, safe_point, project_id, guidance, approval)
        except BudgetExhausted as exc:
            result.budget_exhausted = True
            emit(
                DiscoveryEvent(
                    kind="task",
                    message=f"API budget exhausted ({exc}); generation stopped at a checkpoint, "
                    "partial results preserved",
                )
            )
        result.events = events
        return result

    def _run_generation(
        self, generation, result, events, emit, safe_point, project_id, guidance, approval
    ) -> None:
        # 1. knowledge available in this generation
        # Load the library once per generation: theorem ids are generated at
        # load time, so a second load would produce ids that no longer match
        # the proofs (v0.1 fed the engine empty proof texts because of this).
        imported, proofs = self._load()
        theorems = self._available_theorems(project_id, imported)
        result.input_theorem_ids = [t.theorem_id for t in theorems]
        emit(
            DiscoveryEvent(
                kind="math", message=f"Generation {generation}: {len(theorems)} theorems available"
            )
        )
        if not theorems:
            emit(DiscoveryEvent(kind="math", message="No theorems available; stopping"))
            return

        # 2. decompose proofs and build graphs
        graphs: list[ProofGraph] = []
        proofs_by_theorem = {proof.theorem_id: proof for proof in proofs}
        builder = GraphBuilder()
        for theorem in theorems:
            safe_point()
            proof, dec_events = self.decomposer.decompose(theorem, proofs_by_theorem.get(theorem.theorem_id))
            for e in dec_events:
                emit(e)
            graph = builder.build(theorem, proof)
            if graph.warnings:
                emit(
                    DiscoveryEvent(
                        kind="math",
                        message=f"'{theorem.name}': {len(graph.warnings)} decomposition defect(s) reported",
                    )
                )
            graphs.append(graph)
            if project_id:
                self.repository.save_theorem(theorem, project_id=project_id)
                self.repository.save_proof(proof)
        emit(DiscoveryEvent(kind="math", message=f"Built {len(graphs)} dependency graphs"))
        safe_point()

        # 3. retrospective analysis
        retros = [self.backward.analyze(g) for g in graphs]
        emit(
            DiscoveryEvent(
                kind="math", message="Backward pass complete: conditions classified as necessary/sufficient"
            )
        )

        # 4. convergence detection + symbolic equivalence classes
        convergence = self.detector.find_convergences(graphs)
        level = self.detector.classify_level(convergence.shared_nodes)
        result.shared_nodes_found = convergence.shared_nodes
        emit(
            DiscoveryEvent(
                kind="math",
                message=f"Convergence scan: {len(convergence.shared_nodes)} shared nodes "
                f"({convergence.pairs_compared} proof pairs compared, level: {level}, "
                f"degree {convergence.convergence_degree:.2f})",
            )
        )
        if project_id:
            for node in convergence.shared_nodes:
                self.repository.record_discovery(
                    project_id=project_id,
                    generation=generation,
                    kind="shared_node",
                    title=node.text[:200],
                    detail={
                        "canonical": node.canonical_form,
                        "appeared_in": node.appeared_in,
                        "evidence": node.evidence,
                    },
                    provenance={"source_theorems": node.appeared_in},
                )
        result.equivalence_classes = equivalence_classes({t.theorem_id: t.statement for t in theorems})
        for group in result.equivalence_classes:
            emit(
                DiscoveryEvent(
                    kind="math",
                    message=f"Equivalence detected: {', '.join(group)} state the same symbolic identity",
                )
            )
            if project_id:
                self.repository.record_discovery(
                    project_id=project_id,
                    generation=generation,
                    kind="equivalence",
                    title=f"Symbolically equivalent statements: {', '.join(group)}",
                    detail={"members": group},
                    provenance={"evidence": "symbolic"},
                )

        # 5. generalization candidates (conjectures) + human approval gate
        safe_point()
        candidates, gen_events = self.generalizer.generate(
            theorems,
            convergence.shared_nodes,
            generation=generation,
            retro_analyses=retros,
            guidance=guidance,
        )
        for e in gen_events:
            emit(e)
        if approval is not None:
            for c in candidates:
                c.approval_status = "pending"
            safe_point()
            result_candidates_before_gate = list(candidates)
            before = {c.candidate_id for c in candidates}
            candidates = approval(candidates)
            rejected = before - {c.candidate_id for c in candidates}
            # The decision is the engine's record, not the gate's bookkeeping.
            for c in candidates:
                c.approval_status = "approved"
            for c in result_candidates_before_gate:
                if c.candidate_id in rejected:
                    c.approval_status = "rejected"
            emit(
                DiscoveryEvent(
                    kind="task",
                    message=f"Approval gate: {len(candidates)} approved, "
                    f"{len(rejected)} rejected by the user",
                )
            )
        else:
            for c in candidates:
                c.approval_status = "not_required"
        result.candidates = candidates

        # 6. validation gauntlet (+ hypothesis weakening). Iterate over a
        # snapshot: directional splits append derived candidates to
        # ``result.candidates`` (the same list) and must not be re-validated
        # as whole statements.
        existing = list(theorems)
        for candidate in list(candidates):
            safe_point()
            emit(DiscoveryEvent(kind="math", message=f"Validating candidate: {candidate.statement[:100]}"))
            self._validate_and_record(candidate, generation, project_id, existing, result, emit)

        result.events = events

    # --- validation of one candidate (and its weakened variants) --------------

    def _validate_and_record(self, candidate, generation, project_id, existing, result, emit) -> None:
        if project_id:
            self.repository.save_candidate(candidate, project_id=project_id)

        validation, val_events = self.validator.validate(candidate)
        for e in val_events:
            emit(e)
        candidate.validation_status = validation.status
        result.validations[candidate.candidate_id] = validation
        if project_id:
            self.repository.save_validation(validation)
            self.repository.save_candidate(candidate, project_id=project_id)

        if validation.status == ValidationStatus.MALFORMED:
            emit(
                DiscoveryEvent(
                    kind="validation",
                    message="Candidate rejected as ill-formed (not recorded as a refutation)",
                )
            )
            self._record(
                project_id,
                generation,
                "rejected",
                candidate,
                validation,
                detail={"hypotheses": candidate.hypotheses, "notes": validation.notes},
            )
            return

        if validation.status == ValidationStatus.REFUTED:
            result.refuted_candidate_ids.append(candidate.candidate_id)
            self._record(
                project_id,
                generation,
                "refuted",
                candidate,
                validation,
                detail={
                    "hypotheses": candidate.hypotheses,
                    "refuted_by": validation.refuted_by,
                    "witnesses": validation.witnesses,
                },
            )
            return

        # An equivalence: the two implications are theorems/conjectures of
        # their own. With at least one direction proven, only the directions
        # are recorded; with none, the whole equivalence stays a conjecture.
        if validation.directions and not validation.is_proven:
            proven = [d for d, ok in validation.directions.items() if ok]
            if proven:
                self._split_directions(candidate, validation, generation, project_id, existing, result, emit)
            else:
                emit(
                    DiscoveryEvent(
                        kind="validation",
                        message="Equivalence unproven in both directions: remains a conjecture",
                    )
                )
                self._record(
                    project_id,
                    generation,
                    "conjecture",
                    candidate,
                    validation,
                    detail={
                        "hypotheses": candidate.hypotheses,
                        "directions": validation.directions,
                        "objections": validation.objections,
                    },
                )
            self._weaken(candidate, validation, generation, project_id, existing, result, emit)
            return

        if validation.is_proven:
            self._promote(candidate, validation, generation, project_id, existing, result, emit)
        else:
            self._record(
                project_id,
                generation,
                "conjecture",
                candidate,
                validation,
                detail={
                    "hypotheses": candidate.hypotheses,
                    "objections": validation.objections,
                    "notes": validation.notes,
                },
            )
        self._weaken(candidate, validation, generation, project_id, existing, result, emit)

    def _weaken(self, candidate, validation, generation, project_id, existing, result, emit) -> None:
        """Validate hypothesis-ablation variants; learn which hypotheses are necessary.

        A *refuted* variant shows the dropped hypothesis is necessary; a
        *proven* variant shows it was redundant. Because a variant keeps the
        parent's statement, a proven variant is not a new theorem: the finding
        is recorded against the parent (and, when the parent is a theorem, in
        its hypotheses' necessity flags).
        """
        if not self.weakening_enabled or not candidate.hypotheses:
            return
        necessity: list[dict] = []
        for variant in self.weakener.propose(candidate):
            dropped = variant.provenance["dropped"]
            emit(
                DiscoveryEvent(
                    kind="math",
                    message=f"Hypothesis weakening: dropping [{'; '.join(dropped)}]",
                )
            )
            v_result, v_events = self.validator.validate(variant)
            for e in v_events:
                emit(e)
            variant.validation_status = v_result.status
            variant.approval_status = "not_required"
            result.weakened_candidates.append(variant)
            result.validations[variant.candidate_id] = v_result
            record = necessity_record(dropped, v_result)
            record["variant"] = variant.candidate_id
            necessity.append(record)
            if project_id:
                self.repository.save_candidate(variant, project_id=project_id)
                self.repository.save_validation(v_result)

            status = record["status"]
            if v_result.status == ValidationStatus.REFUTED:
                emit(
                    DiscoveryEvent(
                        kind="validation",
                        message=f"Hypothesis shown NECESSARY: [{record['dropped']}] — {record['evidence']}",
                    )
                )
                self._record(
                    project_id,
                    generation,
                    "refuted",
                    variant,
                    v_result,
                    detail={
                        "hypotheses": variant.hypotheses,
                        "refuted_by": v_result.refuted_by,
                        "witnesses": v_result.witnesses,
                        "weakening_of": candidate.candidate_id,
                    },
                    provenance={**variant.provenance, "necessity": record},
                )
            elif v_result.status == ValidationStatus.PROVEN:
                emit(
                    DiscoveryEvent(
                        kind="validation",
                        message=f"Hypothesis shown REDUNDANT: [{record['dropped']}] — variant proven",
                    )
                )
                if not same_text(variant.statement, candidate.statement):
                    # A variant with a different statement is a genuinely new theorem.
                    self._promote(variant, v_result, generation, project_id, existing, result, emit)
            else:
                self._record(
                    project_id,
                    generation,
                    "conjecture",
                    variant,
                    v_result,
                    detail={"hypotheses": variant.hypotheses, "weakening_of": candidate.candidate_id},
                    provenance={**variant.provenance, "necessity": record},
                )
            if status != "possibly_redundant":
                self._record(
                    project_id,
                    generation,
                    "weakening",
                    variant,
                    v_result,
                    detail={
                        "statement": candidate.statement,
                        "hypotheses": candidate.hypotheses,
                        "necessity": record,
                    },
                    provenance={**variant.provenance, "necessity": record},
                )

        if necessity:
            result.hypothesis_necessity[candidate.candidate_id] = necessity
            candidate.provenance["hypothesis_necessity"] = necessity
            if project_id:
                self.repository.save_candidate(candidate, project_id=project_id)
                self.repository.apply_necessity(candidate.candidate_id, necessity)

    def _split_directions(
        self, candidate, validation, generation, project_id, existing, result, emit
    ) -> None:
        """Record the two implications of a partially proven equivalence."""
        texts = dict(directions_of(candidate.statement))
        for direction, statement in texts.items():
            ok = validation.directions.get(direction, False)
            derived = GeneralizationCandidate(
                statement=statement,
                hypotheses=list(candidate.hypotheses),
                conclusion=statement,
                shared_structure=candidate.shared_structure,
                source_theorems=list(candidate.source_theorems),
                shared_nodes=list(candidate.shared_nodes),
                generalization_level=candidate.generalization_level,
                proof_strategy=candidate.proof_strategy,
                discovery_generation=generation,
                parent_candidate_id=candidate.candidate_id,
                direction=direction,
                validation_status=ValidationStatus.PROVEN if ok else ValidationStatus.UNVERIFIED,
                approval_status=candidate.approval_status,
                provenance={"direction_of": candidate.candidate_id, "equivalence": candidate.statement},
            )
            if derived not in result.candidates:
                result.candidates.append(derived)
            if project_id:
                self.repository.save_candidate(derived, project_id=project_id)
            if ok:
                emit(
                    DiscoveryEvent(
                        kind="validation",
                        message=f"Equivalence partially proven: '{direction}' direction is a theorem; "
                        "the converse remains open",
                    )
                )
                sub = ValidationResult(
                    candidate_id=derived.candidate_id,
                    status=ValidationStatus.PROVEN,
                    structural_ok=validation.structural_ok,
                    symbolic_ok=validation.symbolic_ok,
                    numerical_ok=validation.numerical_ok,
                    proof_complete=True,
                    proof_origin=validation.proof_origin or "engine",
                    notes=[f"{direction} direction of: {candidate.statement}"],
                )
                result.validations[derived.candidate_id] = sub
                if project_id:
                    self.repository.save_validation(sub)
                self._promote(derived, sub, generation, project_id, existing, result, emit)
            else:
                emit(
                    DiscoveryEvent(
                        kind="validation",
                        message=f"Equivalence: '{direction}' direction remains an open conjecture",
                    )
                )
                self._record(
                    project_id,
                    generation,
                    "conjecture",
                    derived,
                    validation,
                    detail={"hypotheses": candidate.hypotheses, "direction": direction},
                    provenance=derived.provenance,
                )

    def _promote(self, candidate, validation, generation, project_id, existing, result, emit) -> None:
        status, reason = self._novelty(candidate.statement, existing, candidate.hypotheses)
        if status != "novel":
            candidate.is_new_theorem = False
            if status == "near_duplicate":
                emit(DiscoveryEvent(kind="math", message=f"Validated candidate held for review — {reason}"))
                self._record(
                    project_id,
                    generation,
                    "review",
                    candidate,
                    validation,
                    detail={"hypotheses": candidate.hypotheses, "novelty": reason},
                )
            else:
                emit(DiscoveryEvent(kind="math", message=f"Validated candidate not re-recorded: {reason}"))
            return
        theorem = self._candidate_to_theorem(candidate, self.domain)
        candidate.is_new_theorem = True
        result.validated_theorem_ids.append(theorem.theorem_id)
        existing.append(theorem)  # later candidates are checked against it too
        if project_id:
            known_sources = self._resolvable_sources(candidate.source_theorems)
            theorem.sources = known_sources
            self.repository.save_theorem(theorem, project_id=project_id, candidate_id=candidate.candidate_id)
            for source_id in known_sources:
                self.repository.save_dependency(source_id, theorem.theorem_id)
            self.repository.record_discovery(
                project_id=project_id,
                generation=generation,
                kind="theorem",
                title=theorem.name,
                detail={
                    "statement": theorem.statement,
                    "hypotheses": theorem.hypothesis_texts,
                    "proof_origin": validation.proof_origin or "engine",
                },
                provenance={
                    "sources": known_sources,
                    "shared_nodes": candidate.shared_nodes,
                    "validation": validation.model_dump(mode="json"),
                    "novelty": reason,
                    **candidate.provenance,
                },
            )
        emit(
            DiscoveryEvent(
                kind="validation",
                message=f"New validated theorem ({validation.proof_origin or 'engine'}-verified): "
                f"{theorem.name[:80]}",
            )
        )

    # --- helpers -----------------------------------------------------------------

    def _record(self, project_id, generation, kind, candidate, validation, *, detail, provenance=None):
        if not project_id:
            return
        self.repository.record_discovery(
            project_id=project_id,
            generation=generation,
            kind=kind,
            title=candidate.statement[:200],
            detail={"statement": candidate.statement, **detail},
            provenance={
                **(provenance or {}),
                **candidate.provenance,
                "validation": validation.model_dump(mode="json"),
            },
        )

    def _available_theorems(
        self, project_id: str | None, imported: list[Theorem] | None = None
    ) -> list[Theorem]:
        """Imported library + validated discoveries of this project, deduplicated by canonical key."""
        if imported is None:
            imported, _ = self._load()
        discovered: list[Theorem] = []
        if project_id:
            discovered = self.repository.list_theorems(
                project_id=project_id, status=TheoremStatus.DISCOVERED.value
            )
        seen: dict[str, Theorem] = {}
        for theorem in [*imported, *discovered]:
            key = canonical_text(theorem.statement)
            if key not in seen:
                seen[key] = theorem
        return list(seen.values())

    def _load(self):
        return load_library(self.input_dir)

    def _resolvable_sources(self, source_ids: list[str]) -> list[str]:
        """Genealogy hygiene: keep only identifiers that name a stored theorem."""
        out: list[str] = []
        for source in source_ids:
            if source in out:
                continue
            if source.startswith("THM") and self.repository.get_theorem(source) is not None:
                out.append(source)
            elif source.startswith("CAND"):
                theorem_id = self.repository.theorem_id_for_candidate(source)
                if theorem_id:
                    out.append(theorem_id)
        return out

    @staticmethod
    def _novelty(
        statement: str, existing: list[Theorem], hypotheses: list[str] | None = None
    ) -> tuple[str, str]:
        """Novelty of (statement, hypotheses) against the library.

        Returns ``(status, reason)`` with status one of

        * ``duplicate`` — same normalized statement and hypotheses (or the same
          symbolic identity): never re-recorded as a discovery;
        * ``near_duplicate`` — very similar prose (token Jaccard >= 0.85) or the
          same statement under different hypotheses: not recorded as a theorem
          without a human, but kept as a review item;
        * ``novel``.
        """
        hyp_key = canonical_text(" ".join(sorted(hypotheses or [])))
        for theorem in existing:
            same_statement = same_text(statement, theorem.statement)
            if not same_statement and are_equivalent(statement, theorem.statement):
                return "duplicate", f"symbolically identical to '{theorem.name}'"
            if same_statement:
                if hyp_key == canonical_text(" ".join(sorted(theorem.hypothesis_texts))):
                    return "duplicate", f"restates known theorem '{theorem.name}'"
                return (
                    "near_duplicate",
                    f"same statement as '{theorem.name}' under different hypotheses; review advised",
                )
        near = [(t.name, similarity(statement, t.statement)) for t in existing]
        near = [(n, sc) for n, sc in near if sc >= NEAR_DUPLICATE_SIMILARITY]
        if near:
            name, score = near[0]
            return "near_duplicate", f"near-duplicate of '{name}' (similarity {score:.2f})"
        return "novel", "novel"

    @staticmethod
    def _candidate_to_theorem(candidate: GeneralizationCandidate, domain: str) -> Theorem:
        necessity = {
            item["dropped"][0]: item["status"]
            for item in candidate.provenance.get("hypothesis_necessity", [])
            if len(item.get("dropped", [])) == 1
        }
        return Theorem(
            name=candidate.statement[:120],
            domain=domain,
            statement=candidate.statement,
            hypotheses=[
                Hypothesis(text=h, necessary=necessity.get(h) == "necessary") for h in candidate.hypotheses
            ],
            conclusion=candidate.conclusion or candidate.statement,
            status=TheoremStatus.DISCOVERED,
            generation=candidate.discovery_generation,
            sources=list(candidate.source_theorems),
        )
