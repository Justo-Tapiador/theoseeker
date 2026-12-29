"""Unit tests: repository layer and task state machine."""

from __future__ import annotations

from theoseeker.core.models import (
    DiscoveryEvent,
    GeneralizationCandidate,
    Hypothesis,
    Theorem,
    TheoremStatus,
    ValidationResult,
    ValidationStatus,
)
from theoseeker.storage.repository import Repository
from theoseeker.task_manager.task_state import TaskState, can_transition


class TestRepository:
    def test_project_lifecycle(self, repo: Repository):
        p = repo.create_project(name="P1", domain="real_analysis")
        assert p["id"].startswith("PRJ")
        assert repo.get_project(p["id"])["name"] == "P1"
        repo.update_project(p["id"], description="updated")
        assert repo.get_project(p["id"])["description"] == "updated"
        assert len(repo.list_projects()) == 1
        assert repo.delete_project(p["id"])
        assert repo.list_projects() == []

    def test_experiment_and_task(self, repo: Repository):
        p = repo.create_project(name="P", domain="real_analysis")
        e = repo.create_experiment(project_id=p["id"], name="E", max_generations=3)
        t = repo.create_task(experiment_id=e["id"])
        assert t["status"] == "CREATED"
        repo.set_task_status(t["id"], "RUNNING")
        repo.update_task(t["id"], progress=0.5, generation=1)
        fresh = repo.get_task(t["id"])
        assert fresh["status"] == "RUNNING"
        assert fresh["progress"] == 0.5
        repo.save_task_checkpoint(t["id"], {"next_generation": 2})
        assert repo.get_task(t["id"])["checkpoint"]["next_generation"] == 2

    def test_events(self, repo: Repository):
        p = repo.create_project(name="P", domain="real_analysis")
        e = repo.create_experiment(project_id=p["id"], name="E")
        t = repo.create_task(experiment_id=e["id"])
        for i in range(3):
            repo.add_event(t["id"], DiscoveryEvent(kind="math", message=f"event {i}"))
        events = repo.list_events(t["id"])
        assert len(events) == 3
        assert events[0]["message"] == "event 0"

    def test_theorem_roundtrip(self, repo: Repository):
        p = repo.create_project(name="P", domain="real_analysis")
        th = Theorem(
            name="BW",
            domain="real_analysis",
            statement="bounded sequences have convergent subsequences",
            hypotheses=[Hypothesis(text="bounded")],
            status=TheoremStatus.KNOWN,
        )
        repo.save_theorem(th, project_id=p["id"])
        loaded = repo.get_theorem(th.theorem_id)
        assert loaded is not None
        assert loaded.name == "BW"
        assert loaded.hypotheses[0].text == "bounded"
        assert len(repo.list_theorems(project_id=p["id"])) == 1

    def test_candidate_and_validation(self, repo: Repository):
        p = repo.create_project(name="P", domain="real_analysis")
        c = GeneralizationCandidate(
            statement="A metric space is compact iff complete and totally bounded",
            hypotheses=["(K,d) metric"],
        )
        repo.save_candidate(c, project_id=p["id"])
        repo.save_validation(
            ValidationResult(candidate_id=c.candidate_id, status=ValidationStatus.REFUTED)
        )
        assert repo.candidate_validation_status(c.candidate_id) == "refuted"
        listed = repo.list_candidates(project_id=p["id"])
        assert listed[0]["validation_status"] == "refuted"

    def test_discoveries_and_stats(self, repo: Repository):
        p = repo.create_project(name="P", domain="real_analysis")
        repo.record_discovery(
            project_id=p["id"], generation=1, kind="theorem", title="T1"
        )
        discoveries = repo.list_discoveries(p["id"])
        assert len(discoveries) == 1
        stats = repo.stats()
        assert stats["projects"] == 1
        assert stats["discoveries"] == 1


class TestTaskState:
    def test_happy_path(self):
        assert can_transition("CREATED", "RUNNING")
        assert can_transition("RUNNING", "PAUSE_REQUESTED")
        assert can_transition("PAUSE_REQUESTED", "PAUSED")
        assert can_transition("PAUSED", "RUNNING")
        assert can_transition("RUNNING", "COMPLETED")

    def test_terminal_states_absorb(self):
        assert not can_transition("COMPLETED", "RUNNING")
        assert not can_transition("CANCELLED", "RUNNING")
        assert not can_transition("FAILED", "RUNNING")

    def test_invalid(self):
        assert not can_transition("CREATED", "PAUSED")
        assert not can_transition("BOGUS", "RUNNING")

    def test_enum_members(self):
        assert {s.value for s in TaskState} == {
            "CREATED", "QUEUED", "RUNNING", "PAUSE_REQUESTED",
            "PAUSED", "AWAITING_APPROVAL", "CANCELLED", "COMPLETED", "FAILED",
        }
