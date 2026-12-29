"""Integration tests: v0.2 workbench — graphs page, approval flow, settings persistence."""

from __future__ import annotations

import re
import time

import pytest
from fastapi.testclient import TestClient

from theoseeker.core.config import Settings
from theoseeker.web.app import create_app

RA = "examples/real_analysis"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("theoseeker.core.config.LOCAL_SETTINGS_PATH", tmp_path / "local.yaml")
    settings = Settings()
    settings.storage.database_url = f"sqlite:///{tmp_path / 'web.db'}"
    settings.llm.family = "mock"
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


def _run_task(client, *, autonomy="automatic") -> tuple[str, str]:
    pid = (
        client.post(
            "/projects/new",
            data={
                "name": "P",
                "domain": "real_analysis",
                "description": "",
                "input_dir": RA,
                "max_generations": "1",
                "autonomy_mode": autonomy,
            },
            follow_redirects=False,
        )
        .headers["location"]
        .rsplit("/", 1)[-1]
    )
    client.post(
        f"/projects/{pid}/experiments/new",
        data={"name": "E", "description": "", "max_generations": "1", "autonomy_mode": autonomy},
        follow_redirects=False,
    )
    eid = re.search(r"/experiments/(EXP-[a-z0-9]+)", client.get(f"/projects/{pid}").text).group(1)
    client.post(f"/experiments/{eid}/tasks/new", follow_redirects=False)
    tid = re.search(r"/tasks/(TASK-[a-z0-9]+)", client.get(f"/experiments/{eid}").text).group(1)
    client.post(f"/tasks/{tid}/start", follow_redirects=False)
    for _ in range(160):
        state = client.get(f"/api/tasks/{tid}").json()
        if state["status"] in {"COMPLETED", "FAILED", "CANCELLED", "AWAITING_APPROVAL"}:
            break
        time.sleep(0.1)
    return tid, pid


class TestGraphs:
    def test_page_and_exports(self, client):
        tid, _ = _run_task(client)
        assert client.get(f"/api/tasks/{tid}").json()["status"] == "COMPLETED"
        page = client.get("/graphs")
        assert page.status_code == 200 and page.text.count("<svg") >= 3
        assert "convergence nodes" in page.text and "data-shared" in page.text
        theorem_id = re.search(r"/graphs/(THM-[a-z0-9]+)\"", page.text).group(1)
        detail = client.get(f"/graphs/{theorem_id}")
        assert detail.status_code == 200 and "Nodes" in detail.text and "Decomposition report" in detail.text
        mermaid = client.get(f"/graphs/{theorem_id}.mermaid")
        assert mermaid.status_code == 200 and mermaid.text.startswith("```mermaid")
        graphml = client.get(f"/graphs/{theorem_id}.graphml")
        assert graphml.status_code == 200 and "<graphml" in graphml.text
        assert graphml.headers["content-disposition"].endswith('.graphml"')
        assert client.get("/graphs/THM-nope").status_code == 404

    def test_empty_state(self, client):
        page = client.get("/graphs")
        assert page.status_code == 200 and "No decomposed proofs stored yet" in page.text


class TestApprovalFlow:
    def test_supervised_task_waits_for_human_decisions(self, client):
        tid, pid = _run_task(client, autonomy="supervised")
        assert client.get(f"/api/tasks/{tid}").json()["status"] == "AWAITING_APPROVAL"
        pending = client.get(f"/api/tasks/{tid}/pending").json()
        assert len(pending) == 2 and all(p["approval_status"] == "pending" for p in pending)
        monitor = client.get(f"/tasks/{tid}")
        assert "Approval needed" in monitor.text and "Approve" in monitor.text
        # nothing has been validated while the task waits
        assert "status-proven" not in client.get("/discoveries").text

        approve, reject = pending[0]["id"], pending[1]["id"]
        assert (
            client.post(f"/tasks/{tid}/candidates/{approve}/approve", follow_redirects=False).status_code
            == 303
        )
        assert (
            client.post(f"/tasks/{tid}/candidates/{reject}/reject", follow_redirects=False).status_code == 303
        )
        for _ in range(160):
            state = client.get(f"/api/tasks/{tid}").json()
            if state["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
                break
            time.sleep(0.1)
        assert state["status"] == "COMPLETED"
        statuses = {c["approval_status"] for c in client.get(f"/api/tasks/{tid}/pending").json()}
        assert statuses == set()  # nothing pending any more
        page = client.get("/discoveries").text
        assert "approved" in page and "rejected" in page

    def test_decision_endpoint_validates(self, client):
        tid, _ = _run_task(client)
        assert client.post(f"/tasks/{tid}/candidates/CAND-x/maybe", follow_redirects=False).status_code == 400
        assert (
            client.post(f"/tasks/{tid}/candidates/CAND-x/approve", follow_redirects=False).status_code == 404
        )


class TestSettingsPersistence:
    def test_engine_settings_survive_a_new_app(self, client, tmp_path):
        r = client.post(
            "/settings/llm",
            data={
                "family": "mock",
                "protocol": "",
                "model": "",
                "base_url": "",
                "api_key": "sk-secret",
                "temperature": "0.3",
                "max_tokens": "2048",
            },
            follow_redirects=False,
        )
        assert r.status_code == 303
        local = (tmp_path / "local.yaml").read_text()
        assert "temperature: 0.3" in local and "max_tokens: 2048" in local and "sk-secret" not in local
        assert "sk-secret" not in client.get("/settings").text

    def test_settings_page_shows_new_toggles(self, client):
        page = client.get("/settings").text
        for text in ("Hypothesis weakening", "API budget", "Supervised mode requires approval for"):
            assert text in page, text


class TestDiscoveriesPage:
    def test_new_sections_render(self, client):
        _run_task(client)
        page = client.get("/discoveries").text
        for text in (
            "Hypothesis necessity",
            "Rejected as ill-formed",
            "Held for review",
            "Symbolic equivalences",
        ):
            assert text in page, text
