"""The research worker: runs one experiment task through its generations.

Cooperative control: the worker consults the task's database state at every
checkpoint — between stages, between theorems and between candidates (the
engine calls back through ``checkpoint``), and between generations. Pause and
cancel requests therefore land promptly even inside a long generation, results
are persisted before advancing, and a resumed task continues from its saved
checkpoint instead of re-paying for completed generations.

In supervised mode the worker also acts as the **approval gate**: it parks the
task in ``AWAITING_APPROVAL`` when the generalizer proposes candidates, and
continues with the approved ones once the user has decided on each.

The worker never trusts in-memory state across restarts: everything durable
lives in the repository, which is also what lets the web UI observe and steer
a running experiment.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from theoseeker.core.models import DiscoveryEvent, GeneralizationCandidate
from theoseeker.discovery.recursive_engine import RecursiveDiscoveryEngine
from theoseeker.storage.repository import Repository
from theoseeker.task_manager.task_state import TaskState

logger = logging.getLogger(__name__)


class TaskCancelled(Exception):
    """Raised at a checkpoint when the user cancelled the task."""


class ResearchWorker:
    """Drives one experiment task, honouring cooperative pause/cancel."""

    def __init__(
        self,
        task_id: str,
        experiment_id: str,
        repository: Repository,
        engine: RecursiveDiscoveryEngine,
        *,
        poll_interval: float = 0.2,
        on_event: Callable[[DiscoveryEvent], None] | None = None,
        require_approval_for: set[str] | None = None,
    ) -> None:
        self.task_id = task_id
        self.experiment_id = experiment_id
        self.repository = repository
        self.engine = engine
        self.poll_interval = poll_interval
        self.on_event = on_event
        self.require_approval_for = require_approval_for or set()

    # --- checkpoint protocol --------------------------------------------------

    def _task_status(self) -> str:
        task = self.repository.get_task(self.task_id)
        return task["status"] if task else TaskState.CANCELLED.value

    def checkpoint(self) -> None:
        """Safe point: honour pause/cancel; raise on cancellation."""
        while True:
            status = self._task_status()
            if status == TaskState.CANCELLED.value:
                raise TaskCancelled()
            if status == TaskState.PAUSE_REQUESTED.value:
                self.repository.set_task_status(self.task_id, TaskState.PAUSED.value)
                self.emit(DiscoveryEvent(kind="task", message="Task paused at a safe checkpoint"))
            if status not in (TaskState.PAUSED.value, TaskState.PAUSE_REQUESTED.value):
                return
            time.sleep(self.poll_interval)

    def emit(self, event: DiscoveryEvent) -> None:
        self.repository.add_event(self.task_id, event)
        if self.on_event is not None:
            self.on_event(event)

    # --- approval gate ----------------------------------------------------------

    def approval_gate(
        self, project_id: str, candidates: list[GeneralizationCandidate]
    ) -> list[GeneralizationCandidate]:
        """Park the task until the user has approved or rejected every candidate.

        Runs inside the worker thread (like a pause). Cancellation while
        waiting is honoured; the thread keeps its context so validation
        resumes exactly where it stopped.
        """
        stale = self.repository.supersede_pending_candidates(project_id)
        if stale:
            self.emit(DiscoveryEvent(kind="task", message=f"{stale} stale pending candidate(s) superseded"))
        for candidate in candidates:
            candidate.approval_status = "pending"
            self.repository.save_candidate(candidate, project_id=project_id)
        self.repository.update_task(
            self.task_id,
            status=TaskState.AWAITING_APPROVAL.value,
            current_stage=f"awaiting approval of {len(candidates)} candidate(s)",
        )
        self.emit(
            DiscoveryEvent(
                kind="task",
                message=f"Supervised mode: {len(candidates)} candidate(s) proposed. "
                "Approve or reject each one below to continue.",
            )
        )
        while True:
            if self._task_status() == TaskState.CANCELLED.value:
                raise TaskCancelled()
            decisions = {
                c.candidate_id: self.repository.candidate_approval_status(c.candidate_id) for c in candidates
            }
            if not any(status == "pending" for status in decisions.values()):
                break
            time.sleep(self.poll_interval)
        approved = []
        for candidate in candidates:
            candidate.approval_status = decisions[candidate.candidate_id]
            if candidate.approval_status == "approved":
                approved.append(candidate)
        self.repository.set_task_status(self.task_id, TaskState.RUNNING.value)
        self.emit(
            DiscoveryEvent(
                kind="task",
                message=f"Approval complete: {len(approved)} approved, "
                f"{len(candidates) - len(approved)} rejected",
            )
        )
        return approved

    # --- main loop --------------------------------------------------------------

    def run(self) -> str:
        """Run the task to completion; returns the final task state."""
        experiment = self.repository.get_experiment(self.experiment_id)
        if experiment is None:
            self.repository.update_task(
                self.task_id, status=TaskState.FAILED.value, error="experiment not found"
            )
            return TaskState.FAILED.value

        max_generations = int(experiment["max_generations"])
        project_id = experiment["project_id"]
        supervised = (
            experiment.get("autonomy_mode") == "supervised" and "generalization" in self.require_approval_for
        )
        try:
            self.repository.set_task_status(self.task_id, TaskState.RUNNING.value)
            self.emit(DiscoveryEvent(kind="task", message="Task started"))

            checkpoint = self.repository.get_task(self.task_id)["checkpoint"] or {}
            start_generation = int(checkpoint.get("next_generation", 0))
            budget_exhausted = False

            for generation in range(start_generation, max_generations):
                self.checkpoint()
                self.repository.update_task(
                    self.task_id,
                    current_stage=f"generation {generation + 1}/{max_generations}",
                    progress=self._progress(generation, max_generations),
                    generation=generation,
                )

                # Pull pending human guidance into this generation.
                guidance = self.repository.pending_guidance(self.experiment_id)
                guidance_texts = [g.text for g in guidance]
                for text in guidance_texts:
                    self.repository.mark_guidance_applied(self.experiment_id, text)
                if guidance_texts:
                    self.emit(
                        DiscoveryEvent(
                            kind="task",
                            message=f"Applied {len(guidance_texts)} guidance instruction(s) from the user",
                        )
                    )

                result = self.engine.run_generation(
                    generation,
                    project_id=project_id,
                    guidance=guidance_texts,
                    on_event=lambda e: self.emit(e),
                    checkpoint=self.checkpoint,
                    approval=(lambda cands: self.approval_gate(project_id, cands)) if supervised else None,
                )

                # Persist progress before advancing: resumability.
                self.repository.save_task_checkpoint(
                    self.task_id,
                    {
                        "next_generation": generation + 1,
                        "last_result": self._summarize(result),
                    },
                )
                self.repository.update_task(
                    self.task_id, progress=self._progress(generation + 1, max_generations)
                )
                self.emit(
                    DiscoveryEvent(
                        kind="math",
                        message=f"Generation {generation + 1} finished: "
                        f"{len(result.validated_theorem_ids)} validated, "
                        f"{len(result.refuted_candidate_ids)} refuted",
                    )
                )
                if result.budget_exhausted:
                    budget_exhausted = True
                    break

            self.repository.update_task(
                self.task_id,
                status=TaskState.COMPLETED.value,
                progress=1.0,
                current_stage="done (budget exhausted)" if budget_exhausted else "done",
            )
            self.emit(DiscoveryEvent(kind="task", message="Task completed"))
            return TaskState.COMPLETED.value

        except TaskCancelled:
            self.emit(DiscoveryEvent(kind="task", message="Task cancelled; partial results preserved"))
            self.repository.set_task_status(self.task_id, TaskState.CANCELLED.value)
            return TaskState.CANCELLED.value

        except Exception as exc:
            logger.exception("Task %s failed", self.task_id)
            self.repository.update_task(self.task_id, status=TaskState.FAILED.value, error=str(exc)[:2000])
            self.emit(DiscoveryEvent(kind="task", message=f"Task failed: {exc}"))
            return TaskState.FAILED.value

    # --- helpers -----------------------------------------------------------------

    @staticmethod
    def _progress(generation: int, max_generations: int) -> float:
        if max_generations <= 0:
            return 1.0
        return round(min(generation / max_generations, 1.0), 4)

    @staticmethod
    def _summarize(result: Any) -> dict:
        return {
            "generation": result.generation,
            "candidates": len(result.candidates),
            "validated": len(result.validated_theorem_ids),
            "refuted": len(result.refuted_candidate_ids),
            "shared_nodes": len(result.shared_nodes_found),
            "weakened_variants": len(result.weakened_candidates),
            "budget_exhausted": result.budget_exhausted,
        }
