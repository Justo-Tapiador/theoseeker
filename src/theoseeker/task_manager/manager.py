"""Task manager: creates, queues, steers and supervises research tasks.

In-process supervisor for the v0.1 workbench: tasks run in background threads
of the server process. The state machine and the persistence design are the
interesting part, not the executor: swapping threads for a separate worker
process (Redis/ARQ, Celery) later only replaces ``_spawn``.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from theoseeker.core.models import DiscoveryEvent
from theoseeker.storage.repository import Repository
from theoseeker.task_manager.task_state import TaskState, can_transition
from theoseeker.task_manager.worker import ResearchWorker

logger = logging.getLogger(__name__)


class TaskManager:
    """Owns every running research task in this process."""

    def __init__(
        self, repository: Repository, engine_factory, *, require_approval_for: set[str] | None = None
    ) -> None:
        self.repository = repository
        self.engine_factory = engine_factory  # project_id -> RecursiveDiscoveryEngine
        self.require_approval_for = set(require_approval_for or ())
        self._threads: dict[str, threading.Thread] = {}

    @property
    def active_tasks(self) -> list[str]:
        """Tasks whose worker thread is alive in this process."""
        return [tid for tid, thread in self._threads.items() if thread.is_alive()]

    # --- lifecycle actions -----------------------------------------------------

    def create_task(self, experiment_id: str) -> dict[str, Any]:
        task = self.repository.create_task(experiment_id=experiment_id)
        self._log(task["id"], "Task created")
        return task

    def start(self, task_id: str) -> dict[str, Any]:
        task = self.repository.get_task(task_id)
        if task is None:
            raise KeyError(f"unknown task {task_id}")
        if not can_transition(task["status"], TaskState.RUNNING.value):
            raise ValueError(f"cannot start task in state {task['status']}")
        if task_id in self._threads and self._threads[task_id].is_alive():
            raise ValueError("task already running in this process")

        experiment = self.repository.get_experiment(task["experiment_id"])
        if experiment is None:
            raise ValueError("task belongs to a missing experiment")
        engine = self.engine_factory(experiment["project_id"])

        worker = ResearchWorker(
            task_id,
            task["experiment_id"],
            self.repository,
            engine,
            require_approval_for=self.require_approval_for,
        )
        thread = threading.Thread(target=worker.run, name=f"task-{task_id}", daemon=True)
        self._threads[task_id] = thread
        thread.start()
        self._log(task_id, "Task started by user")
        return self.repository.get_task(task_id)

    def pause(self, task_id: str) -> dict[str, Any]:
        self._request(task_id, TaskState.PAUSE_REQUESTED.value, "Pause requested")
        return self.repository.get_task(task_id)

    def resume(self, task_id: str) -> dict[str, Any]:
        task = self.repository.get_task(task_id)
        if task is None:
            raise KeyError(f"unknown task {task_id}")
        if task["status"] == TaskState.PAUSED.value and self.is_alive(task_id):
            self.repository.set_task_status(task_id, TaskState.RUNNING.value)
            self._log(task_id, "Task resumed")
            return self.repository.get_task(task_id)
        if task["status"] == TaskState.PAUSE_REQUESTED.value:
            # pause hasn't landed yet: take it back
            self.repository.set_task_status(task_id, TaskState.RUNNING.value)
            self._log(task_id, "Pending pause withdrawn; task continues")
            return self.repository.get_task(task_id)
        # not paused: if the thread died after completion, restart from checkpoint
        return self.start(task_id)

    def cancel(self, task_id: str) -> dict[str, Any]:
        self._request(task_id, TaskState.CANCELLED.value, "Cancellation requested")
        return self.repository.get_task(task_id)

    def guide(self, task_id: str, text: str) -> dict[str, Any]:
        task = self.repository.get_task(task_id)
        if task is None:
            raise KeyError(f"unknown task {task_id}")
        self.repository.add_guidance(task["experiment_id"], text)
        self._log(task_id, f"Guidance received: {text[:120]}")
        return self.repository.get_task(task_id)

    def status(self, task_id: str) -> dict[str, Any]:
        task = self.repository.get_task(task_id)
        if task is None:
            raise KeyError(f"unknown task {task_id}")
        thread = self._threads.get(task_id)
        task["alive_in_process"] = bool(thread and thread.is_alive())
        return task

    def decide(self, task_id: str, candidate_id: str, decision: str) -> dict[str, Any]:
        """Record the user's approval/rejection of a pending candidate."""
        task = self.repository.get_task(task_id)
        if task is None:
            raise KeyError(f"unknown task {task_id}")
        if decision not in {"approve", "reject"}:
            raise ValueError("decision must be 'approve' or 'reject'")
        if not self.repository.set_candidate_approval(
            candidate_id, "approved" if decision == "approve" else "rejected"
        ):
            raise KeyError(f"unknown candidate {candidate_id}")
        self._log(task_id, f"Candidate {candidate_id} {decision}d by user")
        return task

    # --- helpers ------------------------------------------------------------------

    def _request(self, task_id: str, target: str, message: str) -> None:
        task = self.repository.get_task(task_id)
        if task is None:
            raise KeyError(f"unknown task {task_id}")
        if not can_transition(task["status"], target):
            raise ValueError(f"cannot transition from {task['status']} to {target}")
        self.repository.set_task_status(task_id, target)
        self._log(task_id, message)

    def _log(self, task_id: str, message: str) -> None:
        self.repository.add_event(task_id, DiscoveryEvent(kind="task", message=message))

    def is_alive(self, task_id: str) -> bool:
        thread = self._threads.get(task_id)
        return bool(thread and thread.is_alive())
