"""Project routes: list, create, view, edit, delete."""

from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from theoseeker.core.domain import known_keys

router = APIRouter(prefix="", tags=["projects"])


@router.get("/projects", response_class=HTMLResponse)
async def list_projects(request: Request):
    repo = request.app.state.repository
    projects = repo.list_projects()
    enrich = []
    for p in projects:
        experiments = repo.list_experiments(p["id"])
        discoveries = repo.list_discoveries(p["id"])
        enrich.append(
            {
                **p,
                "experiments": len(experiments),
                "discoveries": len(discoveries),
            }
        )
    return request.app.state.templates.TemplateResponse(
        request,
        "projects.html",
        {"request": request, "projects": enrich, "active": "projects"},
    )


@router.get("/projects/new", response_class=HTMLResponse)
async def new_project_form(request: Request):
    return request.app.state.templates.TemplateResponse(
        request,
        "project_form.html",
        {"request": request, "domains": known_keys(), "active": "projects", "mode": "create"},
    )


@router.post("/projects/new")
async def create_project(
    request: Request,
    name: str = Form(...),
    domain: str = Form(...),
    description: str = Form(""),
    input_dir: str = Form("examples/real_analysis"),
    max_generations: int = Form(1),
    autonomy_mode: str = Form("supervised"),
):
    repo = request.app.state.repository
    if domain not in known_keys():
        raise HTTPException(400, f"unknown domain '{domain}'")
    project = repo.create_project(
        name=name.strip(),
        domain=domain,
        description=description.strip(),
        input_dir=input_dir.strip() or "examples/real_analysis",
        config={"max_generations": max_generations, "autonomy_mode": autonomy_mode},
    )
    return RedirectResponse(f"/projects/{project['id']}", status_code=303)


@router.get("/projects/{project_id}", response_class=HTMLResponse)
async def project_detail(request: Request, project_id: str):
    repo = request.app.state.repository
    project = repo.get_project(project_id)
    if project is None:
        raise HTTPException(404, "project not found")
    experiments = repo.list_experiments(project_id)
    with_counts = []
    for e in experiments:
        tasks = repo.list_tasks(e["id"])
        with_counts.append({**e, "tasks": len(tasks)})
    theorems = repo.list_theorems(project_id=project_id)
    discoveries = repo.list_discoveries(project_id)
    return request.app.state.templates.TemplateResponse(
        request,
        "project_detail.html",
        {
            "request": request,
            "project": project,
            "experiments": with_counts,
            "theorems": theorems,
            "discoveries": discoveries,
            "active": "projects",
        },
    )


@router.post("/projects/{project_id}/delete")
async def delete_project(request: Request, project_id: str):
    repo = request.app.state.repository
    if repo.get_project(project_id) is None:
        raise HTTPException(404, "project not found")
    repo.delete_project(project_id)
    return RedirectResponse("/projects", status_code=303)
