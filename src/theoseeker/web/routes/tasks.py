"""Task routes: start, pause, resume, cancel, guide, monitor.

The web UI never executes mathematics: it sends orders to the task manager
and observes the event log. Monitoring pages poll the task state endpoint.
"""

from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter(prefix="", tags=["tasks"])


@router.post("/experiments/{experiment_id}/tasks/new")
async def create_task(request: Request, experiment_id: str):
    repo = request.app.state.repository
    if repo.get_experiment(experiment_id) is None:
        raise HTTPException(404, "experiment not found")
    task = request.app.state.task_manager.create_task(experiment_id)
    return RedirectResponse(f"/tasks/{task['id']}", status_code=303)


@router.get("/tasks/{task_id}", response_class=HTMLResponse)
async def task_monitor(request: Request, task_id: str):
    repo = request.app.state.repository
    tm = request.app.state.task_manager
    task = tm.status(task_id)
    experiment = repo.get_experiment(task["experiment_id"])
    project = repo.get_project(experiment["project_id"]) if experiment else None
    events = repo.list_events(task_id, limit=100)
    pending = []
    if task["status"] == "AWAITING_APPROVAL" and project:
        pending = repo.list_candidates(
            project_id=project["id"], approval_status="pending"
        )
    return request.app.state.templates.TemplateResponse(
        request,
        "task_monitor.html",
        {
            "request": request,
            "task": task,
            "experiment": experiment,
            "project": project,
            "events": events,
            "pending": pending,
            "active": "projects",
        },
    )


@router.post("/tasks/{task_id}/candidates/{candidate_id}/{decision}")
async def decide_candidate(request: Request, task_id: str, candidate_id: str, decision: str):
    """Approve or reject a candidate the task is waiting on (supervised mode)."""
    if decision not in {"approve", "reject"}:
        raise HTTPException(400, "decision must be approve or reject")
    try:
        request.app.state.task_manager.decide(task_id, candidate_id, decision)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.get("/api/tasks/{task_id}/pending")
async def pending_candidates_api(request: Request, task_id: str):
    repo = request.app.state.repository
    task = repo.get_task(task_id)
    if task is None:
        raise HTTPException(404, "unknown task")
    experiment = repo.get_experiment(task["experiment_id"])
    if experiment is None:
        raise HTTPException(404, "unknown experiment")
    return repo.list_candidates(project_id=experiment["project_id"], approval_status="pending")


@router.post("/tasks/{task_id}/start")
async def start_task(request: Request, task_id: str):
    try:
        request.app.state.task_manager.start(task_id)
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, str(exc))
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/tasks/{task_id}/pause")
async def pause_task(request: Request, task_id: str):
    try:
        request.app.state.task_manager.pause(task_id)
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, str(exc))
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/tasks/{task_id}/resume")
async def resume_task(request: Request, task_id: str):
    try:
        request.app.state.task_manager.resume(task_id)
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, str(exc))
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(request: Request, task_id: str):
    try:
        request.app.state.task_manager.cancel(task_id)
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, str(exc))
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/tasks/{task_id}/guide")
async def guide_task(request: Request, task_id: str, instruction: str = Form(...)):
    if not instruction.strip():
        raise HTTPException(400, "empty instruction")
    try:
        request.app.state.task_manager.guide(task_id, instruction.strip())
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


# --- JSON API (used by the monitor page polling and external clients) --------


@router.get("/api/tasks/{task_id}")
async def task_state_api(request: Request, task_id: str):
    try:
        return request.app.state.task_manager.status(task_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc))


@router.get("/api/tasks/{task_id}/events")
async def task_events_api(request: Request, task_id: str, limit: int = 50):
    repo = request.app.state.repository
    if repo.get_task(task_id) is None:
        raise HTTPException(404, "unknown task")
    return repo.list_events(task_id, limit=limit)
