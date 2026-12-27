"""Integration tests: the web workbench (FastAPI TestClient)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from theoseeker.core.config import Settings
from theoseeker.web.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def client(tmp_path):
    settings = Settings()
    settings.storage.database_url = f"sqlite:///{tmp_path / 'web.db'}"
    settings.llm.family = "mock"
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


class TestPages:
    def test_dashboard_renders(self, client):
        r = client.get("/")
        assert r.status_code == 200
        assert "Dashboard" in r.text
        assert "TheoSeeker" in r.text

    def test_static_css_is_dark_theme(self, client):
        r = client.get("/static/css/style.css")
        assert r.status_code == 200
        assert "--bg: #0d1117" in r.text

    def test_projects_empty(self, client):
        r = client.get("/projects")
        assert r.status_code == 200
        assert "No projects yet" in r.text

    def test_new_project_form(self, client):
        r = client.get("/projects/new")
        assert r.status_code == 200
        assert "Mathematical domain" in r.text

    def test_discoveries_empty(self, client):
        r = client.get("/discoveries")
        assert r.status_code == 200

    def test_settings_page(self, client):
        r = client.get("/settings")
        assert r.status_code == 200
        assert "Provider family" in r.text
        assert "Protocol" in r.text
        # the catalog reaches the page as JSON for the dynamic form
        assert "deepseek-flash" in r.text
        assert "Test connection" in r.text

    def test_settings_page_lists_all_families(self, client):
        r = client.get("/settings")
        for label in ("DeepSeek", "OpenAI", "Anthropic (Claude)", "Google (Gemini)",
                      "xAI (Grok)", "Mistral AI", "Alibaba (Qwen)", "Custom / other"):
            assert label in r.text, f"family label missing: {label}"

    def test_settings_js_served(self, client):
        r = client.get("/static/js/settings.js")
        assert r.status_code == 200
        assert "test-connection" in r.text


class TestSettingsFlows:
    def test_save_engine_settings(self, client):
        r = client.post(
            "/settings/llm",
            data={
                "family": "deepseek",
                "protocol": "openai",
                "model": "deepseek-flash",
                "base_url": "https://api.deepseek.com",
                "api_key": "",
                "temperature": "0.7",
                "max_tokens": "4096",
            },
            follow_redirects=False,
        )
        assert r.status_code == 303
        page = client.get("/settings")
        assert "deepseek" in page.text

    def test_save_unknown_family_rejected(self, client):
        r = client.post(
            "/settings/llm",
            data={"family": "alchemy", "protocol": "", "model": "", "base_url": ""},
            follow_redirects=False,
        )
        assert r.status_code == 400

    def test_api_key_write_only(self, client):
        secret = "sk-super-secret-value"
        client.post(
            "/settings/llm",
            data={
                "family": "deepseek",
                "protocol": "",
                "model": "deepseek-flash",
                "base_url": "",
                "api_key": secret,
                "temperature": "1.0",
                "max_tokens": "8192",
            },
        )
        # the key lives in the process env, never in any rendered response
        page = client.get("/settings")
        assert secret not in page.text

    def test_connection_probe_with_mock(self, client):
        """The probe endpoint builds the provider described by the form."""
        r = client.post(
            "/api/llm/test-connection",
            data={"family": "mock", "protocol": "", "model": "", "base_url": "", "api_key": ""},
        )
        assert r.status_code == 200
        data = r.json()
        assert data["ok"] is True
        assert "MockLLM" in data["message"]

    def test_connection_probe_bad_family(self, client):
        r = client.post(
            "/api/llm/test-connection",
            data={"family": "nonexistent", "protocol": "", "model": "", "base_url": "", "api_key": ""},
        )
        assert r.status_code == 200
        assert r.json()["ok"] is False

    def test_connection_probe_unreachable_endpoint(self, client):
        r = client.post(
            "/api/llm/test-connection",
            data={
                "family": "custom",
                "protocol": "",
                "model": "whatever",
                "base_url": "http://127.0.0.1:1/v1",  # nothing listens here
                "api_key": "k",
            },
        )
        data = r.json()
        assert data["ok"] is False
        assert data["message"]



class TestProjectFlows:
    def test_create_project(self, client):
        r = client.post(
            "/projects/new",
            data={
                "name": "Compactness",
                "domain": "real_analysis",
                "description": "",
                "input_dir": "examples/real_analysis",
                "max_generations": "1",
                "autonomy_mode": "supervised",
            },
            follow_redirects=False,
        )
        assert r.status_code == 303
        project_id = r.headers["location"].rsplit("/", 1)[-1]
        detail = client.get(f"/projects/{project_id}")
        assert detail.status_code == 200
        assert "Compactness" in detail.text

    def test_unknown_domain_rejected(self, client):
        r = client.post(
            "/projects/new",
            data={"name": "X", "domain": "alchemy", "input_dir": "x"},
            follow_redirects=False,
        )
        assert r.status_code == 400

    def test_404_for_missing_project(self, client):
        assert client.get("/projects/PRJ-nope").status_code == 404


class TestTaskApi:
    def test_task_state_api(self, client):
        # project -> experiment -> task, then inspect the JSON API
        pid = self._make_project(client)
        client.post(
            f"/projects/{pid}/experiments/new",
            data={"name": "E", "description": "", "max_generations": "1", "autonomy_mode": "supervised"},
            follow_redirects=False,
        )
        experiments_page = client.get(f"/projects/{pid}").text
        import re

        eid = re.search(r"/experiments/(EXP-[a-z0-9]+)", experiments_page).group(1)
        client.post(f"/experiments/{eid}/tasks/new", follow_redirects=False)
        exp_page = client.get(f"/experiments/{eid}").text
        tid = re.search(r"/tasks/(TASK-[a-z0-9]+)", exp_page).group(1)

        state = client.get(f"/api/tasks/{tid}").json()
        assert state["status"] == "CREATED"

        events = client.get(f"/api/tasks/{tid}/events").json()
        assert isinstance(events, list)

    def test_start_and_wait_for_completion(self, client):
        pid = self._make_project(client)
        client.post(
            f"/projects/{pid}/experiments/new",
            data={"name": "E", "description": "", "max_generations": "1", "autonomy_mode": "automatic"},
            follow_redirects=False,
        )
        import re

        eid = re.search(
            r"/experiments/(EXP-[a-z0-9]+)", client.get(f"/projects/{pid}").text
        ).group(1)
        client.post(f"/experiments/{eid}/tasks/new", follow_redirects=False)
        tid = re.search(
            r"/tasks/(TASK-[a-z0-9]+)", client.get(f"/experiments/{eid}").text
        ).group(1)

        r = client.post(f"/tasks/{tid}/start", follow_redirects=False)
        assert r.status_code == 303

        import time

        for _ in range(80):
            state = client.get(f"/api/tasks/{tid}").json()
            if state["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
                break
            time.sleep(0.25)
        assert state["status"] == "COMPLETED"
        assert state["progress"] == 1.0

    def _make_project(self, client) -> str:
        r = client.post(
            "/projects/new",
            data={
                "name": "Compactness",
                "domain": "real_analysis",
                "description": "",
                "input_dir": str(REPO_ROOT / "examples" / "real_analysis"),
                "max_generations": "1",
                "autonomy_mode": "supervised",
            },
            follow_redirects=False,
        )
        return r.headers["location"].rsplit("/", 1)[-1]
