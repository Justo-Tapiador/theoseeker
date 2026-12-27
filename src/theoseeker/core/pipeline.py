"""The experiment pipeline: wiring the full methodology end to end.

``run_experiment`` is the programmatic entry point used by the CLI and,
in a lighter form, by the web workbench: load library → decompose →
graphs → backward analysis → convergence → generalization → validation →
report. Generations iterate: validated results re-enter the knowledge base
and are analysed together with the original theorems in the next pass.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from theoseeker.core.config import Settings, load_settings
from theoseeker.discovery.recursive_engine import RecursiveDiscoveryEngine
from theoseeker.llm.factory import build_provider
from theoseeker.reporting.report_generator import ExperimentReport
from theoseeker.storage.repository import Repository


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

    # provider: explicit argument wins over settings
    overrides: dict[str, Any] = {}
    if provider_name and provider_name != settings.llm.family:
        overrides["family"] = provider_name
    provider = build_provider(settings, overrides)

    # A throwaway in-memory database when the caller needs no persistence.
    repository = repository or Repository("sqlite:///:memory:")
    engine = RecursiveDiscoveryEngine(
        provider=provider,
        repository=repository,
        input_dir=input_dir,
        domain=domain,
        max_candidates=settings.discovery.max_candidates_per_generation,
        symbolic=settings.validation.symbolic,
        numerical=settings.validation.numerical,
        numerical_cases=settings.validation.numerical_cases,
        lean=settings.validation.lean,
    )

    report = ExperimentReport(domain=domain, input_dir=input_dir, provider=provider.name)

    for generation in range(max(1, max_generations)):
        result = engine.run_generation(generation, guidance=guidance)
        report.generations_run = generation + 1
        if generation == 0:
            report.theorems_analysed = list(result.input_theorem_ids)
        report.shared_nodes_found.extend(
            n.model_dump() for n in result.shared_nodes_found
        )
        for candidate in result.candidates:
            entry = candidate.model_dump(mode="json")
            report.candidates.append(
                {
                    "statement": entry["statement"],
                    "hypotheses": entry["hypotheses"],
                    "validation_status": entry["validation_status"],
                    "proof_strategy": entry.get("proof_strategy", ""),
                    "candidate_id": entry["candidate_id"],
                    "discovery_generation": entry["discovery_generation"],
                }
            )
            if entry["validation_status"] == "refuted":
                report.refuted.append(
                    {"statement": entry["statement"], "refuted_by": [], "candidate_id": entry["candidate_id"]}
                )
            elif entry["validation_status"] == "proven":
                report.validated.append(
                    {
                        "name": entry["statement"][:120],
                        "statement": entry["statement"],
                        "sources": entry.get("source_theorems", []),
                        "candidate_id": entry["candidate_id"],
                    }
                )
        report.events.extend(e.model_dump(mode="json") for e in result.events)

    if save_reports:
        report.save(settings.reporting.output_dir, settings.reporting.formats)

    return report
