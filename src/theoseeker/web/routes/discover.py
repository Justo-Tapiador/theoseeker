"""Discovery browsing: conjectures, refutations, theorems, genealogy."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

router = APIRouter(prefix="", tags=["discoveries"])


@router.get("/discoveries", response_class=HTMLResponse)
async def discoveries(request: Request):
    repo = request.app.state.repository
    all_discoveries: list[dict] = []
    for project in repo.list_projects():
        for d in repo.list_discoveries(project["id"]):
            d["project_name"] = project["name"]
            all_discoveries.append(d)
    kinds: dict[str, list[dict]] = {
        "theorem": [], "conjecture": [], "refuted": [], "rejected": [],
        "shared_node": [], "equivalence": [], "weakening": [], "review": [],
    }
    for d in all_discoveries:
        kinds.setdefault(d["kind"], []).append(d)
    candidates = []
    for project in repo.list_projects():
        for c in repo.list_candidates(project_id=project["id"]):
            c["project_name"] = project["name"]
            candidates.append(c)
    return request.app.state.templates.TemplateResponse(
        request,
        "discoveries.html",
        {
            "request": request,
            "theorems": kinds["theorem"],
            "conjectures": kinds["conjecture"],
            "refuted": kinds["refuted"],
            "shared_nodes": kinds["shared_node"],
            "rejected": kinds["rejected"],
            "equivalences": kinds["equivalence"],
            "weakenings": kinds["weakening"],
            "reviews": kinds["review"],
            "candidates": candidates,
            "active": "discoveries",
        },
    )


@router.get("/discoveries/{discovery_id}", response_class=HTMLResponse)
async def discovery_detail(request: Request, discovery_id: int):
    repo = request.app.state.repository
    found = None
    for project in repo.list_projects():
        for d in repo.list_discoveries(project["id"]):
            if d["id"] == discovery_id:
                found = d
                found["project_name"] = project["name"]
                break
        if found:
            break
    if found is None:
        raise HTTPException(404, "discovery not found")
    return request.app.state.templates.TemplateResponse(
        request,
        "discovery_detail.html",
        {"request": request, "discovery": found, "active": "discoveries"},
    )
