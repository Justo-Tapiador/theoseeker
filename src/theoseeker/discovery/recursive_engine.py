"""The recursive discovery engine (Modules 5-7 + the generative loop).

One generation = the full methodological cycle:

1. load the knowledge available in the project (theorems + validated
   discoveries of previous generations);
2. decompose proofs, build dependency graphs;
3. walk them backwards (retro-analysis, necessary vs. sufficient);
4. detect convergences across proofs;
5. generate generalization candidates (all conjectures);
6. push each candidate through the validation gauntlet;
7. validated results re-enter the knowledge base as ``discovered`` theorems,
   with full genealogy — and become input for the next generation
   (``T_{n+1} = F(T_n, K_n)``).

A theorem already proven is never presented again as a new discovery:
candidates are checked against the existing library before being recorded.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from theoseeker.analysis.backward_engine import BackwardEngine
from theoseeker.analysis.convergence import ConvergenceDetector
from theoseeker.analysis.generalizer import Generalizer
from theoseeker.analysis.proof_decomposer import ProofDecomposer
from theoseeker.core.models import (
    DiscoveryEvent,
    GeneralizationCandidate,
    GenerationResult,
    Theorem,
    TheoremStatus,
    ValidationStatus,
)
from theoseeker.graph.proof_graph import GraphBuilder, ProofGraph
from theoseeker.ingestion.loader import load_library
from theoseeker.storage.repository import Repository
from theoseeker.verification.proof_validator import ProofValidator

logger = logging.getLogger(__name__)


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
    ) -> None:
        self.provider = provider
        self.repository = repository
        self.input_dir = input_dir
        self.domain = domain
        self.decomposer = ProofDecomposer(provider)
        self.backward = BackwardEngine()
        self.detector = ConvergenceDetector()
        self.generalizer = Generalizer(provider, max_candidates=max_candidates)
        self.validator = ProofValidator(
            provider,
            domain=domain,
            symbolic=symbolic,
            numerical=numerical,
            numerical_cases=numerical_cases,
            lean=lean,
        )

    # --- one generation --------------------------------------------------------

    def run_generation(
        self,
        generation: int,
        *,
        project_id: str | None = None,
        guidance: list[str] | None = None,
        on_event: Callable[[DiscoveryEvent], None] | None = None,
    ) -> GenerationResult:
        events: list[DiscoveryEvent] = []

        def emit(event: DiscoveryEvent) -> None:
            events.append(event)
            if on_event is not None:
                on_event(event)

        result = GenerationResult(generation=generation)

        # 1. knowledge available in this generation
        theorems = self._available_theorems(project_id)
        result.input_theorem_ids = [t.theorem_id for t in theorems]
        emit(
            DiscoveryEvent(
                kind="math",
                message=f"Generation {generation}: {len(theorems)} theorems available",
            )
        )
        if len(theorems) < 1:
            emit(DiscoveryEvent(kind="math", message="No theorems available; stopping"))
            result.events = events
            return result

        # 2. decompose proofs and build graphs
        graphs: list[ProofGraph] = []
        proofs_by_theorem = self._proofs_by_theorem(theorems)
        builder = GraphBuilder()
        for theorem in theorems:
            proof_text = proofs_by_theorem.get(theorem.theorem_id, "")
            proof, dec_events = self.decomposer.decompose(theorem, proof_text)
            for e in dec_events:
                emit(e)
            graph = builder.build(theorem, proof)
            graphs.append(graph)
            if project_id:
                self.repository.save_theorem(theorem, project_id=project_id)
                self.repository.save_proof(proof)
        emit(
            DiscoveryEvent(
                kind="math",
                message=f"Built {len(graphs)} dependency graphs",
            )
        )

        # 3. retrospective analysis
        retros = [self.backward.analyze(g) for g in graphs]
        emit(
            DiscoveryEvent(
                kind="math",
                message="Backward pass complete: conditions classified as necessary/sufficient",
            )
        )

        # 4. convergence detection
        convergence = self.detector.find_convergences(graphs)
        level = self.detector.classify_level(convergence.shared_nodes)
        result.shared_nodes_found = convergence.shared_nodes
        emit(
            DiscoveryEvent(
                kind="math",
                message=f"Convergence scan: {len(convergence.shared_nodes)} shared nodes "
                f"({convergence.pairs_compared} proof pairs compared, level: {level})",
            )
        )
        if project_id:
            for node in convergence.shared_nodes:
                self.repository.record_discovery(
                    project_id=project_id,
                    generation=generation,
                    kind="shared_node",
                    title=node.text[:200],
                    detail={"canonical": node.canonical_form, "appeared_in": node.appeared_in},
                    provenance={"source_theorems": node.appeared_in},
                )

        # 5. generalization candidates
        candidates, gen_events = self.generalizer.generate(
            theorems,
            convergence.shared_nodes,
            generation=generation,
            retro_analyses=retros,
            guidance=guidance,
        )
        for e in gen_events:
            emit(e)
        result.candidates = candidates

        # 6. validation gauntlet
        existing_statements = {t.statement.strip().lower() for t in theorems}
        for candidate in candidates:
            emit(
                DiscoveryEvent(
                    kind="math",
                    message=f"Validating candidate: {candidate.statement[:100]}",
                )
            )
            if project_id:
                self.repository.save_candidate(candidate, project_id=project_id)

            validation, val_events = self.validator.validate(candidate)
            for e in val_events:
                emit(e)
            candidate.validation_status = validation.status
            if project_id:
                self.repository.save_validation(validation)

            if validation.status == ValidationStatus.REFUTED:
                result.refuted_candidate_ids.append(candidate.candidate_id)
                if project_id:
                    self.repository.record_discovery(
                        project_id=project_id,
                        generation=generation,
                        kind="refuted",
                        title=candidate.statement[:200],
                        detail={"refuted_by": validation.refuted_by},
                        provenance=candidate.provenance,
                    )
                continue

            if validation.is_proven:
                # novelty check: never re-present known results as discoveries
                if candidate.statement.strip().lower() in existing_statements:
                    emit(
                        DiscoveryEvent(
                            kind="math",
                            message="Validated candidate coincides with an existing theorem; not re-recorded",
                        )
                    )
                    continue
                theorem = self._candidate_to_theorem(candidate)
                result.validated_theorem_ids.append(theorem.theorem_id)
                if project_id:
                    self.repository.save_theorem(theorem, project_id=project_id)
                    for source_id in candidate.source_theorems:
                        self.repository.save_dependency(source_id, theorem.theorem_id)
                    self.repository.record_discovery(
                        project_id=project_id,
                        generation=generation,
                        kind="theorem",
                        title=theorem.name,
                        detail={
                            "statement": theorem.statement,
                            "hypotheses": theorem.hypothesis_texts,
                        },
                        provenance={
                            "sources": theorem.sources,
                            "shared_nodes": candidate.shared_nodes,
                            "validation": validation.model_dump(mode="json"),
                        },
                    )
                emit(
                    DiscoveryEvent(
                        kind="validation",
                        message=f"New validated theorem: {theorem.name}",
                    )
                )
            else:
                if project_id:
                    self.repository.record_discovery(
                        project_id=project_id,
                        generation=generation,
                        kind="conjecture",
                        title=candidate.statement[:200],
                        detail={"hypotheses": candidate.hypotheses},
                        provenance=candidate.provenance,
                    )

        result.events = events
        return result

    # --- helpers -----------------------------------------------------------------

    def _available_theorems(self, project_id: str | None) -> list[Theorem]:
        """Imported library + validated discoveries of this project."""
        imported, _ = load_library(self.input_dir)
        discovered: list[Theorem] = []
        if project_id:
            discovered = self.repository.list_theorems(
                project_id=project_id, status=TheoremStatus.DISCOVERED.value
            )
        seen = {t.statement.strip().lower() for t in imported}
        merged = list(imported)
        for theorem in discovered:
            if theorem.statement.strip().lower() not in seen:
                merged.append(theorem)
                seen.add(theorem.statement.strip().lower())
        return merged

    def _proofs_by_theorem(self, theorems: list[Theorem]) -> dict[str, str]:
        """Proof texts from the imported library, keyed by theorem id."""
        try:
            _, proofs = load_library(self.input_dir)
        except Exception:
            return {}
        out: dict[str, str] = {}
        for proof in proofs:
            out[proof.theorem_id] = proof.original_text
        # markdown-ingested theorems keep their proof embedded in the model
        for theorem in theorems:
            if not theorem.proof_id:
                continue
            if theorem.theorem_id not in out:
                out[theorem.theorem_id] = getattr(theorem, "_proof_text", "")
        return out

    @staticmethod
    def _candidate_to_theorem(candidate: GeneralizationCandidate) -> Theorem:
        return Theorem(
            name=candidate.statement[:120],
            domain="",
            statement=candidate.statement,
            hypotheses=[],
            conclusion=candidate.conclusion or candidate.statement,
            status=TheoremStatus.DISCOVERED,
            generation=candidate.discovery_generation,
            sources=list(candidate.source_theorems),
        )
