"""Settings routes: reasoning engine configuration and app info.

Two design rules:

* API keys are write-only: the form accepts a key, the server keeps it in the
  process environment only, and it is never echoed back to any response nor
  written to disk (rendered values always show the empty key input).
* Every other engine setting is persisted to ``data/settings.local.yaml`` so
  it survives a restart (v0.1 kept it in memory only).
* The live source of truth for "does this model work with my key?" is the
  provider itself: the ``Test connection`` button builds the exact provider
  the pipeline would use and performs one real round-trip.
"""

from __future__ import annotations

import os

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from theoseeker.llm.model_catalog import catalog_for_ui

router = APIRouter(prefix="", tags=["settings"])


def _provider_ready(request) -> tuple[bool, str]:
    settings = request.app.state.settings
    try:
        from theoseeker.llm.factory import build_provider

        provider = build_provider(settings)
        return provider.available(), provider.name
    except Exception:
        return False, settings.llm.family


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    settings = request.app.state.settings
    ready, provider_name = _provider_ready(request)
    return request.app.state.templates.TemplateResponse(
        request,
        "settings.html",
        {
            "request": request,
            "settings": settings,
            "catalog": catalog_for_ui(),
            "provider_ready": ready,
            "provider_name": provider_name,
            "current_family": settings.llm.family or "mock",
            "current_protocol": settings.llm.protocol or "",
            "current_model": settings.llm.model or "",
            "current_base_url": settings.llm.base_url or "",
            "active": "settings",
        },
    )


@router.post("/settings/llm")
async def update_llm_settings(
    request: Request,
    family: str = Form(...),
    protocol: str = Form(""),
    model: str = Form(""),
    base_url: str = Form(""),
    api_key: str = Form(""),
    temperature: float = Form(1.0),
    max_tokens: int = Form(8192),
):
    settings = request.app.state.settings
    catalog = catalog_for_ui()
    if family not in catalog:
        raise HTTPException(400, f"unknown model family '{family}'")

    settings.llm.family = family
    settings.llm.provider = family  # keep the legacy field in sync
    settings.llm.protocol = (protocol or "").strip().lower()
    settings.llm.model = (model or "").strip()
    settings.llm.base_url = (base_url or "").strip()
    settings.llm.temperature = temperature
    settings.llm.max_tokens = max_tokens

    if api_key.strip():
        # write-only: keep it in process env + settings, never on disk.
        env_name = catalog[family].get("env_key") or f"{family.upper()}_API_KEY"
        os.environ[env_name] = api_key.strip()

    # v0.2: non-secret engine settings survive a restart (data/settings.local.yaml).
    from theoseeker.core.config import save_local_settings

    save_local_settings(
        {
            "llm": {
                "family": family,
                "protocol": settings.llm.protocol,
                "model": settings.llm.model,
                "base_url": settings.llm.base_url,
                "temperature": settings.llm.temperature,
                "max_tokens": settings.llm.max_tokens,
            }
        }
    )
    return RedirectResponse("/settings", status_code=303)


@router.post("/api/llm/test-connection")
async def test_connection(
    request: Request,
    family: str = Form(...),
    protocol: str = Form(""),
    model: str = Form(""),
    base_url: str = Form(""),
    api_key: str = Form(""),
):
    """Probe the exact provider configuration the form describes.

    Uses the form values (so the user can test before saving), falling back to
    the saved settings for anything left blank. The API key, if provided, is
    used for the probe only and never stored by this endpoint.
    """
    from theoseeker.llm.factory import build_provider

    settings = request.app.state.settings
    overrides: dict = {"family": family}
    if protocol:
        overrides["protocol"] = protocol
    if model:
        overrides["model"] = model
    if base_url:
        overrides["base_url"] = base_url
    if api_key:
        overrides["api_key"] = api_key

    try:
        provider = build_provider(settings, overrides)
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)[:300]}, status_code=200)

    ok, message = provider.test_connection()
    return JSONResponse({"ok": ok, "message": message[:400], "provider": provider.name})
