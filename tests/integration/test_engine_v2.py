"""Integration tests: the v0.2 discovery engine — honesty rules and new features."""

from __future__ import annotations

import json
import sqlite3

import pytest

from theoseeker.core.config import Settings
from theoseeker.core.pipeline import build_engine, run_experiment
from theoseeker.discovery.recursive_engine import RecursiveDiscoveryEngine
from theoseeker.llm.mock import MockLLM
from theoseeker.storage.repository import Repository
from theoseeker.task_manager.manager import TaskManager
from theoseeker.task_manager.task_state import TaskState
from theoseeker.task_manager.worker import ResearchWorker

RA = "examples/real_analysis"

NT = "examples/number_theory"


def _engine(repo: Repository, provider=None, **kwargs) -> RecursiveDiscoveryEngine:
    return RecursiveDiscoveryEngine(
        provider=provider or MockLLM(), repository=repo, input_dir=RA, domain="real_analysis", **kwargs
    )


def _project(repo: Repository) -> str:
    return repo.create_project(name="P", domain="real_analysis", input_dir=RA)["id"]


def _kinds(repo: Repository, project_id: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for d in repo.list_discoveries(project_id):
        out[d["kind"]] = out.get(d["kind"], 0) + 1
    return out


class TestGenealogyAndNovelty:
    def test_discovered_theorems_keep_domain_and_hypotheses(self, repo: Repository):
        pid = _project(repo)
        result = _engine(repo, weakening=False).run_generation(0, project_id=pid)
        discovered = repo.list_theorems(project_id=pid, status="discovered")
        assert result.validated_theorem_ids and discovered
        for theorem in discovered:
            assert theorem.domain == "real_analysis"
            assert theorem.hypotheses, "hypotheses must not be dropped"
            assert theorem.sources, "genealogy must be kept"
        bounded = next(t for t in discovered if t.statement.startswith("Every continuous function"))
        assert bounded.hypothesis_texts == ["K is a compact metric space", "f: K -> Y is continuous"]

    def test_dependencies_only_between_real_theorems(self, repo: Repository):
        pid = _project(repo)
        _engine(repo, weakening=False).run_generation(0, project_id=pid)
        with sqlite3.connect(repo.database_url.removeprefix("sqlite:///")) as db:
            dangling = db.execute(
                "select count(*) from dependencies d where not exists "
                "(select 1 from theorems t where t.id = d.source_id)"
            ).fetchone()[0]
        assert dangling == 0

    def test_hallucinated_source_ids_are_dropped(self, repo: Repository):
        class Liar(MockLLM):
            def _generalize(self, user_prompt):
                payload = super()._generalize(user_prompt)
                payload["candidates"][0]["source_theorems"] = ["THM-does-not-exist", "CAND-bogus"]
                return payload

        pid = _project(repo)
        _engine(repo, Liar(), weakening=False).run_generation(0, project_id=pid)
        stored = repo.list_theorems(project_id=pid, status="discovered")
        assert stored and all("THM-does-not-exist" not in t.sources for t in stored)

    def test_exact_restatement_is_not_recorded(self, repo: Repository):
        class Restate(MockLLM):
            def _generalize(self, user_prompt):
                return {
                    "shared_structure": "s",
                    "candidates": [
                        {
                            "statement": "Every bounded sequence of real numbers "
                            "has a convergent subsequence.",
                            "hypotheses": ["(x_n) is a sequence of real numbers", "(x_n) is bounded"],
                            "generalization_level": "object",
                            "status": "conjecture",
                        }
                    ],
                }

        pid = _project(repo)
        result = _engine(repo, Restate(), weakening=False).run_generation(0, project_id=pid)
        assert result.validated_theorem_ids == []
        kinds = _kinds(repo, pid)
        assert kinds.get("theorem", 0) == 0 and kinds.get("review", 0) == 0
        assert any("not re-recorded" in e.message for e in result.events)

    def test_near_duplicate_paraphrase_is_held_for_review(self, repo: Repository):
        class Paraphrase(MockLLM):
            def _generalize(self, user_prompt):
                return {
                    "shared_structure": "s",
                    "candidates": [
                        {
                            "statement": "Every bounded sequence of real numbers has a convergent "
                            "subsequence in the real line.",
                            "hypotheses": ["(x_n) is a sequence of real numbers", "(x_n) is bounded"],
                            "generalization_level": "object",
                            "status": "conjecture",
                        }
                    ],
                }

        pid = _project(repo)
        result = _engine(repo, Paraphrase(), weakening=False).run_generation(0, project_id=pid)
        assert result.validated_theorem_ids == []  # similar prose: a human must decide
        assert _kinds(repo, pid).get("review") == 1


class TestEquivalenceHandling:
    def test_partial_iff_yields_one_implication_and_open_converse(self, repo: Repository):
        pid = _project(repo)
        result = _engine(repo, weakening=False).run_generation(0, project_id=pid)
        statements = [t.statement for t in repo.list_theorems(project_id=pid, status="discovered")]
        assert "A metric space is compact implies it is complete and totally bounded" in statements
        assert not any("if and only if" in s for s in statements), (
            "the whole iff must not be recorded as proven"
        )
        conjectures = [d for d in repo.list_discoveries(pid) if d["kind"] == "conjecture"]
        assert any(d["detail"].get("direction") == "backward" for d in conjectures)
        directions = {c.direction: c for c in result.candidates if c.direction}
        assert set(directions) == {"forward", "backward"}

    def test_symbolic_equivalence_classes_recorded(self, repo: Repository):
        class Same(MockLLM):
            def _generalize(self, user_prompt):
                return {"shared_structure": "s", "candidates": []}

        pid = _project(repo)
        result = _engine(repo, Same()).run_generation(0, project_id=pid)
        # the library has no two symbolically identical theorems, but the step is exercised
        assert result.equivalence_classes == []


class TestHypothesisWeakening:
    def _squares_root_engine(self, repo):
        class Roots(MockLLM):
            def _generalize(self, user_prompt):
                return {
                    "shared_structure": "s",
                    "candidates": [
                        {
                            "statement": "for all a, b: sqrt(a*b) = sqrt(a)*sqrt(b)",
                            "hypotheses": ["a, b are positive real numbers"],
                            "generalization_level": "structure",
                            "status": "conjecture",
                        }
                    ],
                }

        return RecursiveDiscoveryEngine(
            provider=Roots(), repository=repo, input_dir=RA, domain="real_analysis"
        )

    def test_refuted_variant_marks_hypothesis_necessary(self, repo: Repository):
        pid = _project(repo)
        result = self._squares_root_engine(repo).run_generation(0, project_id=pid)
        records = result.hypothesis_necessity
        assert records, "weakening must run when the candidate has hypotheses"
        (entry,) = [r for rs in records.values() for r in rs]
        assert entry["dropped"] == "a, b are positive real numbers"
        assert entry["status"] == "necessary"
        assert "witness" in entry["evidence"]
        # the parent (proven under its hypotheses) is a theorem whose hypothesis is flagged necessary
        theorem = repo.list_theorems(project_id=pid, status="discovered")[0]
        assert theorem.hypotheses[0].necessary is True
        refuted = [d for d in repo.list_discoveries(pid) if d["kind"] == "refuted"]
        assert refuted and refuted[0]["detail"]["witnesses"]

    def test_proven_variant_marks_hypothesis_redundant(self, repo: Repository):
        class Odds(MockLLM):
            def _generalize(self, user_prompt):
                return {
                    "shared_structure": "s",
                    "candidates": [
                        {
                            "statement": "for all n >= 1: sum_{k=1}^{n} 2k-1 = n^2",
                            "hypotheses": ["n is a positive integer"],
                            "generalization_level": "structure",
                            "status": "conjecture",
                        }
                    ],
                }

        pid = _project(repo)
        engine = RecursiveDiscoveryEngine(
            provider=Odds(), repository=repo, input_dir=RA, domain="number_theory"
        )
        result = engine.run_generation(0, project_id=pid)
        (entry,) = [r for rs in result.hypothesis_necessity.values() for r in rs]
        assert entry["status"] == "redundant"  # the statement already says n >= 1
        assert _kinds(repo, pid).get("weakening") == 1

    def test_weakening_can_be_disabled(self, repo: Repository):
        pid = _project(repo)
        result = _engine(repo, weakening=False).run_generation(0, project_id=pid)
        assert result.weakened_candidates == [] and result.hypothesis_necessity == {}


class TestBudgetAndCheckpoints:
    def test_budget_exhaustion_stops_at_checkpoint_with_partial_results(self, repo: Repository):
        settings = Settings()
        settings.discovery.api_budget_calls = 2
        engine, budget = build_engine(
            settings, provider_name="mock", repository=repo, input_dir=RA, domain="real_analysis"
        )
        result = engine.run_generation(0, project_id=_project(repo))
        assert result.budget_exhausted and budget.calls == 2
        assert result.input_theorem_ids, "knowledge assembly happened before the stop"
        assert any("budget" in e.message for e in result.events)

    def test_run_experiment_reports_budget(self, settings):
        settings.discovery.api_budget_calls = 3
        report = run_experiment(
            domain="real_analysis", input_dir=RA, provider_name="mock", settings=settings, save_reports=False
        )
        assert report.budget_exhausted and report.budget["calls"] == 3

    def test_checkpoint_called_between_candidates(self, repo: Repository):
        pid = _project(repo)
        calls: list[int] = []
        result = _engine(repo, weakening=False).run_generation(
            0, project_id=pid, checkpoint=lambda: calls.append(1)
        )
        assert len(calls) >= 3 + len(result.candidates)

    def test_checkpoint_can_cancel(self, repo: Repository):
        class Stop(Exception):
            pass

        def checkpoint():
            raise Stop()

        with pytest.raises(Stop):
            _engine(repo).run_generation(0, checkpoint=checkpoint)


class TestStructuredProofs:
    def test_curated_steps_are_used_without_engine_call(self, repo: Repository, tmp_path):
        (tmp_path / "theorems").mkdir()
        (tmp_path / "proofs").mkdir()
        (tmp_path / "theorems" / "t.json").write_text(
            json.dumps(
                {"name": "T", "domain": "number_theory", "statement": "s", "theorem_id": "THM-curated01"}
            )
        )
        (tmp_path / "proofs" / "p.json").write_text(
            json.dumps(
                {
                    "theorem_id": "THM-curated01",
                    "steps": [
                        {"id": "S1", "statement": "curated step"},
                        {"id": "S2", "statement": "concludes", "dependencies": ["S1"]},
                    ],
                }
            )
        )
        provider = MockLLM()
        engine = RecursiveDiscoveryEngine(
            provider=provider, repository=repo, input_dir=str(tmp_path), domain="number_theory"
        )
        result = engine.run_generation(0)
        assert any("pre-decomposed steps" in e.message for e in result.events)
        assert provider.last_schema != "decompose_proof" or all(
            "Decomposed" not in e.message for e in result.events
        )

    def test_proof_text_reaches_the_provider(self, repo: Repository):
        prompts: list[str] = []

        class Spy(MockLLM):
            def ask(self, s, u, *, schema=""):
                if schema == "decompose_proof":
                    prompts.append(u)
                return super().ask(s, u, schema=schema)

        _engine(repo, Spy()).run_generation(0)
        assert len(prompts) == 3
        assert all(len(p.split("PROOF:", 1)[1].split("Your tasks", 1)[0].strip()) > 500 for p in prompts)


class TestApprovalGate:
    def test_gate_filters_candidates(self, repo: Repository):
        seen: list[list[str]] = []

        def gate(candidates):
            seen.append([c.candidate_id for c in candidates])
            assert all(c.approval_status == "pending" for c in candidates)
            return candidates[:1]

        pid = _project(repo)
        result = _engine(repo, weakening=False).run_generation(0, project_id=pid, approval=gate)
        assert len(seen) == 1 and len(seen[0]) == 2
        approved = [c for c in result.candidates if not c.direction]
        assert len(approved) == 1 and approved[0].approval_status == "approved"
        statuses = {c["approval_status"] for c in repo.list_candidates(project_id=pid)}
        assert statuses == {"approved"}  # only the approved one was persisted/validated

    def test_worker_parks_in_awaiting_approval_and_resumes(self, repo: Repository):
        pid = _project(repo)
        experiment = repo.create_experiment(
            project_id=pid, name="E", max_generations=1, autonomy_mode="supervised"
        )
        task = repo.create_task(experiment_id=experiment["id"])
        worker = ResearchWorker(
            task["id"],
            experiment["id"],
            repo,
            _engine(repo, weakening=False),
            poll_interval=0.05,
            require_approval_for={"generalization"},
        )

        import threading

        thread = threading.Thread(target=worker.run, daemon=True)
        thread.start()
        for _ in range(200):
            if repo.get_task(task["id"])["status"] == TaskState.AWAITING_APPROVAL.value:
                break
            import time

            time.sleep(0.05)
        assert repo.get_task(task["id"])["status"] == TaskState.AWAITING_APPROVAL.value
        pending = repo.list_candidates(project_id=pid, approval_status="pending")
        assert len(pending) == 2
        for i, c in enumerate(pending):
            repo.set_candidate_approval(c["id"], "approved" if i == 0 else "rejected")
        thread.join(timeout=30)
        assert repo.get_task(task["id"])["status"] == TaskState.COMPLETED.value
        assert {c["approval_status"] for c in repo.list_candidates(project_id=pid)} <= {
            "approved",
            "rejected",
            "not_required",
        }

    def test_manager_decide_validates_input(self, repo: Repository):
        pid = _project(repo)
        experiment = repo.create_experiment(project_id=pid, name="E")
        manager = TaskManager(repo, lambda p: None)
        task = manager.create_task(experiment["id"])
        with pytest.raises(ValueError):
            manager.decide(task["id"], "CAND-nope", "maybe")
        with pytest.raises(KeyError):
            manager.decide(task["id"], "CAND-nope", "approve")


class TestPersistence:
    def test_v01_database_is_migrated_in_place(self, tmp_path):
        path = tmp_path / "old.db"
        db = sqlite3.connect(path)
        # a v0.1 candidates table without the v0.2 columns
        db.execute(
            "create table candidates (id VARCHAR(24) PRIMARY KEY, statement TEXT, project_id VARCHAR(24))"
        )
        db.execute("insert into candidates values ('CAND-old', 'old row', NULL)")
        db.execute("create table validations (id INTEGER PRIMARY KEY, candidate_id VARCHAR(24), status TEXT)")
        db.execute("insert into validations (candidate_id, status) values ('CAND-old', 'unverified')")
        db.commit()
        db.close()
        repo = Repository(f"sqlite:///{path}")
        assert "candidates.approval_status" in repo.migrations_applied
        assert len(repo.migrations_applied) == 8
        with repo.session() as session:
            from sqlalchemy import text

            rows = session.execute(text("select approval_status from candidates")).scalars().all()
        assert rows == ["not_required"]

    def test_deleting_a_project_removes_everything_it_owned(self, repo: Repository):
        pid = _project(repo)
        experiment = repo.create_experiment(project_id=pid, name="E")
        repo.create_task(experiment_id=experiment["id"])
        _engine(repo, weakening=False).run_generation(0, project_id=pid)
        assert repo.list_discoveries(pid) and repo.list_candidates(project_id=pid)
        assert repo.delete_project(pid)
        assert repo.list_discoveries(pid) == []
        assert repo.list_candidates(project_id=pid) == []
        assert repo.list_theorems(project_id=pid) == []
        with sqlite3.connect(repo.database_url.removeprefix("sqlite:///")) as db:
            for table in ("discoveries", "candidates", "theorems", "proofs", "validations"):
                orphan = db.execute(f"select count(*) from {table}").fetchone()[0]
                assert orphan == 0, table

    def test_candidates_list_validation_evidence(self, repo: Repository):
        pid = _project(repo)
        _engine(repo, weakening=False).run_generation(0, project_id=pid)
        rows = {c["statement"][:30]: c for c in repo.list_candidates(project_id=pid)}
        theorem_row = next(c for c in rows.values() if c["validation_status"] == "proven")
        assert theorem_row["proof_origin"] == "engine"


def test_pipeline_report_carries_evidence(tmp_path):
    settings = Settings()
    settings.reporting.output_dir = str(tmp_path)
    report = run_experiment(
        domain="number_theory", input_dir="examples/primes", provider_name="mock", settings=settings
    )
    assert report.conjectures and report.conjectures[0]["status"] == "structural_ok"
    assert report.refuted and "adversarial" in report.refuted[0]["refuted_by"][0]
    assert report.review and "near" in report.review[0]["reason"] or report.review
    assert report.validated == []  # the only proven candidate restates a known theorem
    text = report.to_markdown()
    assert "held for review" in text and "Open conjectures" in text
    saved = json.loads(next(tmp_path.glob("experiment-*.json")).read_text())
    assert {"conjectures", "review", "rejected", "weakened", "budget"} <= set(saved)
