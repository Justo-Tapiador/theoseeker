"""Experiment routes: create experiments, view their tasks."""

from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter(prefix="", tags=["experiments"])


@router.post("/projects/{project_id}/experiments/new")
async def create_experiment(
    request: Request,
    project_id: str,
    name: str = Form(...),
    description: str = Form(""),
    max_generations: int = Form(1),
    autonomy_mode: str = Form("supervised"),
):
    repo = request.app.state.repository
    if repo.get_project(project_id) is None:
        raise HTTPException(404, "project not found")
    repo.create_experiment(
        project_id=project_id,
        name=name.strip(),
        description=description.strip(),
        max_generations=max(1, int(max_generations)),
        autonomy_mode=autonomy_mode,
    )
    return RedirectResponse(f"/projects/{project_id}", status_code=303)


@router.get("/experiments/{experiment_id}", response_class=HTMLResponse)
async def experiment_detail(request: Request, experiment_id: str):
    repo = request.app.state.repository
    experiment = repo.get_experiment(experiment_id)
    if experiment is None:
        raise HTTPException(404, "experiment not found")
    project = repo.get_project(experiment["project_id"])
    tasks = repo.list_tasks(experiment_id)
    tm = request.app.state.task_manager
    for task in tasks:
        task["alive"] = tm.is_alive(task["id"])
    return request.app.state.templates.TemplateResponse(
        request,
        "experiment_detail.html",
        {
            "request": request,
            "experiment": experiment,
            "project": project,
            "tasks": tasks,
            "active": "projects",
        },
    )
