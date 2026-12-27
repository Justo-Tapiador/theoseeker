"""The research worker: runs one experiment task through its generations.

Cooperative control: the worker consults the task's database state at every
checkpoint (between stages, between generations, between candidates).
Pause/cancel requests land safely, results are persisted before advancing,
and a resumed task continues from its saved checkpoint instead of re-paying
for completed LLM calls.

The worker never trusts in-memory state across restarts: everything durable
lives in the repository, which is also what lets the web UI (a different
process) observe and steer a running experiment.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from theoseeker.core.models import DiscoveryEvent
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
    ) -> None:
        self.task_id = task_id
        self.experiment_id = experiment_id
        self.repository = repository
        self.engine = engine
        self.poll_interval = poll_interval
        self.on_event = on_event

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
            if status != TaskState.PAUSED.value and status != TaskState.PAUSE_REQUESTED.value:
                return
            time.sleep(self.poll_interval)

    def emit(self, event: DiscoveryEvent) -> None:
        self.repository.add_event(self.task_id, event)
        if self.on_event is not None:
            self.on_event(event)

    # --- main loop --------------------------------------------------------------

    def run(self) -> str:
        """Run the task to completion; returns the final task state."""
        experiment = self.repository.get_experiment(self.experiment_id)
        if experiment is None:
            self.repository.update_task(self.task_id, status=TaskState.FAILED.value,
            error="experiment not found")
            return TaskState.FAILED.value

        max_generations = int(experiment["max_generations"])
        try:
            self.repository.set_task_status(self.task_id, TaskState.RUNNING.value)
            self.emit(DiscoveryEvent(kind="task", message="Task started"))

            checkpoint = self.repository.get_task(self.task_id)["checkpoint"] or {}
            start_generation = int(checkpoint.get("next_generation", 0))
            project_id = experiment["project_id"]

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
                    self.task_id,
                    progress=self._progress(generation + 1, max_generations),
                )
                self.emit(
                    DiscoveryEvent(
                        kind="math",
                        message=f"Generation {generation + 1} finished: "
                                f"{len(result.validated_theorem_ids)} validated, "
                                f"{len(result.refuted_candidate_ids)} refuted",
                    )
                )

            self.repository.update_task(
                self.task_id,
                status=TaskState.COMPLETED.value,
                progress=1.0,
                current_stage="done",
            )
            self.emit(DiscoveryEvent(kind="task", message="Task completed"))
            return TaskState.COMPLETED.value

        except TaskCancelled:
            self.emit(DiscoveryEvent(kind="task", message="Task cancelled; partial results preserved"))
            self.repository.set_task_status(self.task_id, TaskState.CANCELLED.value)
            return TaskState.CANCELLED.value

        except Exception as exc:
            logger.exception("Task %s failed", self.task_id)
            self.repository.update_task(
                self.task_id, status=TaskState.FAILED.value, error=str(exc)[:2000]
            )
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
        }
