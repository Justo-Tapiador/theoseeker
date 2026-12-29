"""The experiment pipeline: wiring the full methodology end to end.

``run_experiment`` is the programmatic entry point used by the CLI and,
in a lighter form, by the web workbench: load library → decompose →
graphs → backward analysis → convergence → generalization → validation →
report. Generations iterate: validated results re-enter the knowledge base
and are analysed together with the original theorems in the next pass.

v0.2: the reasoning engine is wrapped in a budget (``api_budget_calls``,
``api_budget_tokens`` are now enforced), and the report carries the new
evidence — refutation witnesses, open conjectures, rejected (ill-formed)
candidates, equivalence classes and the necessity learned from hypothesis
weakening.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from theoseeker.core.config import Settings, load_settings
from theoseeker.core.models import ValidationStatus
from theoseeker.discovery.recursive_engine import RecursiveDiscoveryEngine
from theoseeker.llm.budget import Budget, BudgetedProvider
from theoseeker.llm.factory import build_provider
from theoseeker.reporting.report_generator import ExperimentReport
from theoseeker.storage.repository import Repository


def build_engine(
    settings: Settings,
    *,
    provider_name: str = "",
    repository: Repository,
    input_dir: str | Path,
    domain: str,
    budget: Budget | None = None,
) -> tuple[RecursiveDiscoveryEngine, Budget | None]:
    """Provider (budgeted when configured) + engine, as the CLI and the web app both need them."""
    provider_name = (provider_name or "").strip() or settings.llm.family
    overrides: dict[str, Any] = {}
    if provider_name != settings.llm.family:
        overrides["family"] = provider_name
    provider = build_provider(settings, overrides)

    used_budget = budget
    limits = Budget(
        max_calls=settings.discovery.api_budget_calls or None,
        max_tokens=settings.discovery.api_budget_tokens or None,
    )
    if limits.max_calls is not None or limits.max_tokens is not None:
        used_budget = used_budget or limits
        provider = BudgetedProvider(provider, used_budget)

    engine = RecursiveDiscoveryEngine(
        provider=provider,
        repository=repository,
        input_dir=str(input_dir),
        domain=domain,
        max_candidates=settings.discovery.max_candidates_per_generation,
        symbolic=settings.validation.symbolic,
        numerical=settings.validation.numerical,
        numerical_cases=settings.validation.numerical_cases,
        lean=settings.validation.lean,
        weakening=settings.discovery.hypothesis_weakening,
        max_weakened_variants=settings.discovery.max_weakened_variants,
        objections_block_proof=settings.validation.objections_block_proof,
    )
    return engine, used_budget


def run_experiment(
    *,
    domain: str,
    input_dir: str | Path,
    provider_name: str = "mock",
    max_generations: int = 1,
    settings: Settings | None = None,
    repository: Repository | None = None,
    save_reports: bool = True,
    guidance: list[str] | None = None,
) -> ExperimentReport:
    """Run a complete discovery experiment and return its report."""
    settings = settings or load_settings()
    input_dir = str(input_dir)
    provider_name = (provider_name or "").strip() or settings.llm.family

    # A throwaway in-memory database when the caller needs no persistence.
    repository = repository or Repository("sqlite:///:memory:")
    engine, budget = build_engine(
        settings,
        provider_name=provider_name,
        repository=repository,
        input_dir=input_dir,
        domain=domain,
    )

    report = ExperimentReport(
        domain=domain,
        input_dir=input_dir,
        provider=engine.provider.name,
    )

    for generation in range(max(1, max_generations)):
        result = engine.run_generation(generation, guidance=guidance)
        report.generations_run = generation + 1
        if generation == 0:
            report.theorems_analysed = list(result.input_theorem_ids)
        report.shared_nodes_found.extend(n.model_dump(mode="json") for n in result.shared_nodes_found)
        report.equivalences.extend(result.equivalence_classes)
        report.hypothesis_necessity.update(result.hypothesis_necessity)
        if result.budget_exhausted:
            report.budget_exhausted = True
        for candidate in [*result.candidates, *result.weakened_candidates]:
            entry = candidate.model_dump(mode="json")
            validation = result.validations.get(candidate.candidate_id)
            item = {
                "statement": entry["statement"],
                "hypotheses": entry["hypotheses"],
                "validation_status": entry["validation_status"],
                "proof_strategy": entry.get("proof_strategy", ""),
                "candidate_id": entry["candidate_id"],
                "discovery_generation": entry["discovery_generation"],
                "generalization_level": entry["generalization_level"],
                "weakening_of": entry.get("weakening_of"),
                "direction": entry.get("direction") or "",
            }
            if candidate.weakening_of:
                report.weakened.append(item)
            elif candidate.direction:
                report.directional.append(item)
            else:
                report.candidates.append(item)
            if validation is None:
                continue
            status = validation.status
            if validation.directions and not candidate.direction and not validation.is_proven:
                continue  # the iff was split: its directions are listed on their own
            if status == ValidationStatus.REFUTED:
                report.refuted.append(
                    {
                        "statement": entry["statement"],
                        "refuted_by": validation.refuted_by,
                        "witnesses": validation.witnesses,
                        "candidate_id": entry["candidate_id"],
                        "weakening_of": entry.get("weakening_of"),
                        "hypotheses": entry["hypotheses"],
                    }
                )
            elif status == ValidationStatus.PROVEN and candidate.is_new_theorem:
                # is_new_theorem is set by the engine only when the result was
                # actually recorded (novel, and not a weakening variant of an
                # existing theorem).
                report.validated.append(
                    {
                        "name": entry["statement"][:120],
                        "statement": entry["statement"],
                        "hypotheses": entry["hypotheses"],
                        "sources": entry.get("source_theorems", []),
                        "candidate_id": entry["candidate_id"],
                        "proof_origin": validation.proof_origin or "engine",
                        "direction": entry.get("direction") or "",
                    }
                )
            elif status == ValidationStatus.PROVEN and candidate.weakening_of:
                pass  # proven variant: the finding is the redundancy record, kept in weakened/necessity
            elif status == ValidationStatus.PROVEN and not candidate.is_new_theorem:
                report.review.append(
                    {
                        "statement": entry["statement"],
                        "hypotheses": entry["hypotheses"],
                        "reason": "near-duplicate of a known theorem (or of another candidate); "
                        "not recorded without human review",
                        "candidate_id": entry["candidate_id"],
                    }
                )
            elif status == ValidationStatus.MALFORMED:
                report.rejected.append(
                    {
                        "statement": entry["statement"],
                        "notes": validation.notes,
                        "candidate_id": entry["candidate_id"],
                    }
                )
            else:
                report.conjectures.append(
                    {
                        "statement": entry["statement"],
                        "hypotheses": entry["hypotheses"],
                        "status": status.value,
                        "objections": validation.objections,
                        "directions": validation.directions,
                        "candidate_id": entry["candidate_id"],
                    }
                )
        report.events.extend(e.model_dump(mode="json") for e in result.events)

    if budget is not None:
        report.budget = budget.snapshot()
    if save_reports:
        report.save(settings.reporting.output_dir, settings.reporting.formats)

    return report
