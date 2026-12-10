# Report jobs live in the store, so any server (or a restarted one) can carry on, and the browser drives one client at a time.
import json
import time

import pytest
from fastapi.testclient import TestClient

import pipeline, server


@pytest.fixture
def api(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"clients": [{"property": "https://a.test/", "name": "Alpha", "category": "Retail"},
                                           {"property": "https://b.test/", "name": "Beta", "category": "Retail"}],
                               "seo_sheet_tab": "", "sender": "Mimi Pham", "gemini_api_key": "x"}))
    monkeypatch.setenv("WUT_CONFIG", str(cfg))
    monkeypatch.setenv("WUT_OUT", str(tmp_path / "out"))
    monkeypatch.setattr(pipeline, "OUT_DIR", str(tmp_path / "out"))
    monkeypatch.setattr(pipeline, "DEMO", True)
    monkeypatch.setenv("WUT_DEMO", "1")
    return TestClient(server.app)


def start(api):
    return api.post("/api/jobs", json={"tab": "", "clients": ["Alpha", "Beta"], "start": "2026-10-05", "end": "2026-10-18"}).json()


def test_a_new_job_waits_for_the_browser_then_is_ready_after_the_last_client(api):
    job = start(api)
    assert job["status"] == "running" and [c["status"] for c in job["clients"]] == ["pending", "pending"]
    a = api.post(f"/api/jobs/{job['id']}/clients/Alpha/generate").json()
    assert a["status"] == "ok"
    assert api.get(f"/api/jobs/{job['id']}").json()["status"] == "running"
    api.post(f"/api/jobs/{job['id']}/clients/Beta/generate")
    assert api.get(f"/api/jobs/{job['id']}").json()["status"] == "ready"


def test_the_chart_is_served_from_the_store_even_after_the_scratch_file_is_gone(api, tmp_path):
    job = start(api)
    api.post(f"/api/jobs/{job['id']}/clients/Alpha/generate")
    for f in (tmp_path / "out").glob("*.png"):
        f.unlink()                                                     # another server, or a fresh /tmp
    r = api.get(f"/api/jobs/{job['id']}/chart/Alpha")
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")


def test_the_job_survives_a_restart(api, monkeypatch):
    job = start(api)
    api.post(f"/api/jobs/{job['id']}/clients/Alpha/generate")
    monkeypatch.setattr(pipeline, "_svc", {})                          # nothing in memory carries over
    again = api.get(f"/api/jobs/{job['id']}").json()
    assert again["clients"][0]["status"] == "ok" and again["clients"][1]["status"] == "pending"


def test_a_client_being_generated_is_not_started_twice_but_a_cut_off_one_is(api):
    job = start(api)
    pipeline.change_job(job["id"], lambda j: j["clients"][0].update(status="running", started=time.time()))
    assert api.post(f"/api/jobs/{job['id']}/clients/Alpha/generate").status_code == 409
    pipeline.change_job(job["id"], lambda j: j["clients"][0].update(started=time.time() - pipeline.STALE_SECONDS - 1))
    assert api.post(f"/api/jobs/{job['id']}/clients/Alpha/generate").json()["status"] == "ok"


def test_unknown_or_malformed_job_ids_are_404(api):
    assert api.get("/api/jobs/0123456789").status_code == 404
    assert api.get("/api/jobs/..%2F..%2Fconfig").status_code == 404
    assert api.post("/api/jobs/zzzz/clients/Alpha/generate").status_code == 404


def test_retry_uses_the_address_fixed_on_the_clients_page(api):
    job = start(api)
    rows = [{"name": "Alpha", "property": "sc-domain:a.test", "category": "Retail"},
            {"name": "Beta", "property": "https://b.test/", "category": "Retail"}]
    assert api.put("/api/clients", json=rows).status_code == 200
    c = api.post(f"/api/jobs/{job['id']}/clients/Alpha/retry").json()
    assert c["property"] == "sc-domain:a.test"


# ---- Vary the opening ----

def _fake_gemini(monkeypatch, answers):
    prompts = []

    def fake(gemini, prompt, as_json=False):
        prompts.append(prompt)
        return answers[len(prompts) - 1]
    monkeypatch.setattr(pipeline, "_generate", fake)
    return prompts


def test_write_without_other_openings_leaves_the_prompt_alone(monkeypatch):
    prompts = _fake_gemini(monkeypatch, ["Hello there. Body."])
    assert pipeline._write(None, "PROMPT", False, []) == "Hello there. Body."
    assert prompts == ["PROMPT"]


def test_write_shows_the_other_openings_and_keeps_a_different_answer(monkeypatch):
    prompts = _fake_gemini(monkeypatch, ["Great news on traffic this period. Body."])
    pipeline._write(None, "PROMPT", False, ["It is a pleasure to connect again."])
    assert len(prompts) == 1 and "It is a pleasure to connect again." in prompts[0]


def test_write_tries_once_more_when_the_opening_is_too_close(monkeypatch):
    prompts = _fake_gemini(monkeypatch, ["It is a pleasure to share our update. Body.", "Quick news from our side. Body."])
    out = pipeline._write(None, "PROMPT", False, ["It is a pleasure to connect again."])
    assert out == "Quick news from our side. Body." and len(prompts) == 2
    assert "completely different" in prompts[1]


def test_write_keeps_the_second_answer_even_if_still_close(monkeypatch):
    prompts = _fake_gemini(monkeypatch, ["It is a pleasure. A.", "It is a pleasure. B."])
    assert pipeline._write(None, "PROMPT", False, ["It is a pleasure too."]) == "It is a pleasure. B."
    assert len(prompts) == 2


def test_other_openings_come_from_generated_clients_except_this_one(api):
    job = start(api)
    api.post(f"/api/jobs/{job['id']}/clients/Alpha/generate")
    saved = pipeline.get_job(job["id"])
    assert pipeline._other_openings(saved, "Beta") and pipeline._other_openings(saved, "Alpha") == []
