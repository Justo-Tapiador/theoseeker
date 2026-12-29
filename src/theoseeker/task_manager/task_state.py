"""Task lifecycle states and transitions.

The research lifecycle is cooperative: pause and cancel are requested, and the
worker honours them at safe checkpoints between mathematical operations —
never mid-HTTP-call, never losing partial results.

    CREATED → QUEUED → RUNNING ⇄ PAUSED → COMPLETED | CANCELLED | FAILED
                             │
                             └→ AWAITING_APPROVAL → RUNNING (human approved the candidates)

v0.2 adds ``AWAITING_APPROVAL``: in supervised mode the worker parks the task
while the proposed generalizations wait for a human decision. The worker
thread stays alive (like a pause) and resumes as soon as every pending
candidate has been approved or rejected.
"""

from __future__ import annotations

from enum import Enum


class TaskState(str, Enum):
    CREATED = "CREATED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    PAUSE_REQUESTED = "PAUSE_REQUESTED"
    PAUSED = "PAUSED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


# Allowed transitions: requests land on *_REQUESTED and the worker confirms.
_TRANSITIONS: dict[TaskState, set[TaskState]] = {
    TaskState.CREATED: {TaskState.QUEUED, TaskState.RUNNING, TaskState.CANCELLED},
    TaskState.QUEUED: {TaskState.RUNNING, TaskState.CANCELLED},
    TaskState.RUNNING: {
        TaskState.PAUSE_REQUESTED,
        TaskState.CANCELLED,
        TaskState.COMPLETED,
        TaskState.FAILED,
        TaskState.PAUSED,
        TaskState.AWAITING_APPROVAL,
    },
    TaskState.AWAITING_APPROVAL: {
        TaskState.RUNNING,  # decisions collected: continue validating
        TaskState.CANCELLED,
        TaskState.FAILED,
    },
    TaskState.PAUSE_REQUESTED: {
        TaskState.PAUSED,
        TaskState.CANCELLED,
        TaskState.RUNNING,  # resume before the pause landed
    },
    TaskState.PAUSED: {TaskState.RUNNING, TaskState.CANCELLED},
    TaskState.CANCELLED: set(),
    TaskState.COMPLETED: set(),
    TaskState.FAILED: set(),
}


def can_transition(current: str, target: str) -> bool:
    try:
        current_state = TaskState(current)
    except ValueError:
        return False
    try:
        target_state = TaskState(target)
    except ValueError:
        return False
    return target_state in _TRANSITIONS[current_state]
