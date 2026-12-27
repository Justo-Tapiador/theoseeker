"""FastAPI application factory for the TheoSeeker workbench.

The web UI is the control center, not the engine: routes validate input,
call the repository/task manager, and render templates. Mathematical
execution lives in the task manager's worker threads. The server binds
to localhost only.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from theoseeker import __version__
from theoseeker.core.config import Settings, load_settings
from theoseeker.core.domain import registry as domain_registry
from theoseeker.llm.factory import build_provider
from theoseeker.storage.repository import Repository
from theoseeker.task_manager.manager import TaskManager
from theoseeker.web.routes import discover as discover_routes
from theoseeker.web.routes import experiments as experiment_routes
from theoseeker.web.routes import projects as project_routes
from theoseeker.web.routes import settings as settings_routes
from theoseeker.web.routes import tasks as task_routes

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the workbench application with all routes wired."""
    settings = settings or load_settings()
    repository = Repository(settings.storage.database_url)

    def engine_factory(project_id: str):
        from theoseeker.discovery.recursive_engine import RecursiveDiscoveryEngine

        project = repository.get_project(project_id) or {}
        provider = build_provider(settings, (project.get("config") or {}).get("llm") or {})
        return RecursiveDiscoveryEngine(
            provider=provider,
            repository=repository,
            input_dir=project.get("input_dir", "examples/real_analysis"),
            domain=project.get("domain", ""),
            max_candidates=settings.discovery.max_candidates_per_generation,
            symbolic=settings.validation.symbolic,
            numerical=settings.validation.numerical,
            numerical_cases=settings.validation.numerical_cases,
            lean=settings.validation.lean,
        )

    task_manager = TaskManager(repository, engine_factory)

    app = FastAPI(title="TheoSeeker Workbench", version=__version__, docs_url="/api/docs")
    app.state.settings = settings
    app.state.repository = repository
    app.state.task_manager = task_manager

    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    app.state.templates = templates

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.middleware("http")
    async def no_cache_html(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static"):
            response.headers["Cache-Control"] = "public, max-age=3600"
        else:
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    async def dashboard(request: Request):
        stats = repository.stats()
        recent_events: list[dict] = []
        # most recent events across tasks
        for project in repository.list_projects():
            for experiment in repository.list_experiments(project["id"]):
                for task in repository.list_tasks(experiment["id"]):
                    events = repository.list_events(task["id"], limit=5)
                    for e in events:
                        e["project_name"] = project["name"]
                        e["task_id"] = task["id"]
                        recent_events.append(e)
        recent_events = sorted(
            recent_events, key=lambda e: e.get("created_at") or "", reverse=True
        )[:8]
        return templates.TemplateResponse(
            request,
            "dashboard.html",
            {"request": request, "stats": stats, "recent_events": recent_events, "active": "dashboard"},
        )

    # template globals (after routes, before include)
    templates.env.globals["app_version"] = __version__
    templates.env.globals["domains"] = {k: v.model_dump() for k, v in domain_registry().items()}

    app.include_router(project_routes.router)
    app.include_router(experiment_routes.router)
    app.include_router(task_routes.router)
    app.include_router(discover_routes.router)
    app.include_router(settings_routes.router)

    return app


app = create_app()
