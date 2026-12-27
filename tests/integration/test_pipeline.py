"""Integration tests: ingestion, full pipeline, recursive engine, task manager."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from theoseeker.core.models import TheoremStatus
from theoseeker.core.pipeline import run_experiment
from theoseeker.discovery.recursive_engine import RecursiveDiscoveryEngine
from theoseeker.ingestion.loader import IngestionError, load_library
from theoseeker.llm.mock import MockLLM
from theoseeker.storage.repository import Repository
from theoseeker.task_manager.manager import TaskManager

REPO_ROOT = Path(__file__).resolve().parents[2]
RA = REPO_ROOT / "examples" / "real_analysis"
NT = REPO_ROOT / "examples" / "number_theory"


class TestIngestion:
    def test_real_analysis_library(self):
        theorems, proofs = load_library(RA)
        assert len(theorems) == 3
        assert len(proofs) == 3
        names = {t.name for t in theorems}
        assert "Bolzano-Weierstrass Theorem" in names

    def test_number_theory_library(self):
        theorems, proofs = load_library(NT)
        assert len(theorems) == 3
        assert all(len(p.original_text) > 100 for p in proofs)

    def test_missing_dir_raises(self):
        with pytest.raises(IngestionError):
            load_library(REPO_ROOT / "does_not_exist")

    def test_unknown_domain_rejected(self):
        from theoseeker.ingestion.loader import theorem_from_dict

        with pytest.raises(IngestionError):
            theorem_from_dict({"name": "X", "statement": "s", "domain": "alchemy"})


class TestPipeline:
    def test_full_experiment_real_analysis(self, settings):
        report = run_experiment(
            domain="real_analysis",
            input_dir=RA,
            provider_name="mock",
            max_generations=1,
            settings=settings,
            save_reports=True,
        )
        assert report.generations_run == 1
        assert len(report.theorems_analysed) == 3
        assert report.candidates, "the mock must propose generalizations"
        assert report.shared_nodes_found, "compactness proofs must converge"
        # reports actually written
        out_dir = Path(settings.reporting.output_dir)
        files = list(out_dir.glob("experiment-*"))
        assert any(f.suffix == ".md" for f in files)
        assert any(f.suffix == ".json" for f in files)

    def test_two_generations_recursion(self, settings):
        report = run_experiment(
            domain="number_theory",
            input_dir=NT,
            provider_name="mock",
            max_generations=2,
            settings=settings,
            save_reports=False,
        )
        assert report.generations_run == 2
        # second generation re-runs on the accumulated knowledge
        assert len(report.events) > 0


class TestRecursiveEngine:
    def test_generation_persists_to_repository(self, repo: Repository):
        project = repo.create_project(name="P", domain="real_analysis", input_dir=str(RA))
        engine = RecursiveDiscoveryEngine(
            provider=MockLLM(),
            repository=repo,
            input_dir=str(RA),
            domain="real_analysis",
        )
        result = engine.run_generation(0, project_id=project["id"])
        assert result.input_theorem_ids
        # theorems, candidates and discoveries persisted
        assert len(repo.list_theorems(project_id=project["id"])) >= 3
        assert len(repo.list_candidates(project_id=project["id"])) >= 1
        assert len(repo.list_discoveries(project["id"])) >= 1
        # validated candidates become discovered theorems with genealogy
        if result.validated_theorem_ids:
            discovered = repo.list_theorems(
                project_id=project["id"], status=TheoremStatus.DISCOVERED.value
            )
            assert discovered
            assert all(t.sources for t in discovered)

    def test_guidance_flows_into_generation(self, repo: Repository):
        engine = RecursiveDiscoveryEngine(
            provider=MockLLM(),
            repository=repo,
            input_dir=str(RA),
            domain="real_analysis",
        )
        result = engine.run_generation(0, guidance=["stay within metric spaces"])
        kinds = [e.kind for e in result.events]
        assert "ai" in kinds  # the request reached the provider


class TestTaskManager:
    def test_full_task_lifecycle(self, repo: Repository, tmp_path):
        project = repo.create_project(
            name="P", domain="real_analysis", input_dir=str(RA)
        )
        experiment = repo.create_experiment(
            project_id=project["id"], name="E", max_generations=1
        )

        def factory(project_id):
            return RecursiveDiscoveryEngine(
                provider=MockLLM(),
                repository=repo,
                input_dir=str(RA),
                domain="real_analysis",
            )

        manager = TaskManager(repo, factory)
        task = manager.create_task(experiment["id"])
        assert task["status"] == "CREATED"

        manager.start(task["id"])
        # wait for the background thread to finish the mock generation
        for _ in range(60):
            if manager.status(task["id"])["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
                break
            time.sleep(0.25)
        assert manager.status(task["id"])["status"] == "COMPLETED"
        assert manager.status(task["id"])["progress"] == 1.0

    def test_guidance_recorded(self, repo: Repository):
        project = repo.create_project(name="P", domain="real_analysis", input_dir=str(RA))
        experiment = repo.create_experiment(project_id=project["id"], name="E")
        manager = TaskManager(repo, lambda pid: None)
        task = manager.create_task(experiment["id"])
        manager.guide(task["id"], "weaken hypotheses first")
        pending = repo.pending_guidance(experiment["id"])
        assert [g.text for g in pending] == ["weaken hypotheses first"]

    def test_pause_needs_valid_state(self, repo: Repository):
        project = repo.create_project(name="P", domain="real_analysis", input_dir=str(RA))
        experiment = repo.create_experiment(project_id=project["id"], name="E")
        manager = TaskManager(repo, lambda pid: None)
        task = manager.create_task(experiment["id"])
        with pytest.raises(ValueError):
            manager.pause(task["id"])  # CREATED -> PAUSE_REQUESTED is not allowed
        manager.cancel(task["id"])
        assert manager.status(task["id"])["status"] == "CANCELLED"
        # partial results preserved: nothing deleted, task still queryable
        assert repo.get_task(task["id"]) is not None
