import io
import docx
import pytest
from fastapi.testclient import TestClient

import am_web, drive_upload, server, sdf, sessions

PEOPLE = [{"id": "tri", "name": "Le Minh Tri", "department": "DEV", "role": "employee", "expected_hours": 4},
          {"id": "vi", "name": "Vi Nguyen", "department": None, "role": "employee", "expected_hours": 7},
          {"id": "thang", "name": "Thang Dam Quyet", "department": "SEO", "role": "employee", "expected_hours": 7}]
TASKS = [{"id": "t1", "name": "Fix header", "status": "In Progress", "project_id": "p1", "pic_id": "tri",
          "pic_estimation": 10, "pic_start_date": "2026-10-19", "pic_due_date": "2026-10-23"},
         {"id": "t2", "name": "Stuck job", "status": "Stuck", "project_id": "p1", "pic_id": "vi",
          "pic_estimation": 4, "pic_start_date": "2026-10-26", "pic_due_date": "2026-10-26"}]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("WUT_DEMO", "1")                              # passes the sign-in gate
    monkeypatch.setattr(sessions, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(am_web, "OUT_DIR", str(tmp_path / "out"))
    monkeypatch.setattr(sdf, "fetch_tasks", lambda s, e: TASKS)
    monkeypatch.setattr(sdf, "fetch_people", lambda: PEOPLE)
    monkeypatch.setattr(sdf, "fetch_projects", lambda: {"p1": "Kenno"})
    return TestClient(server.app), tmp_path


def gen(c, week="2026-10-19"):
    return c.post("/api/am-report/generate", json={"week": week})


def test_generate_returns_blanks_and_pictures(client):
    c, tmp = client
    r = gen(c)
    assert r.status_code == 200
    body = r.json()
    assert body["week_start"] == "2026-10-19" and body["data"]["date_text"] == "23/10/26"
    assert "Scope Creep & Upsell Tracking" in body["blank"]
    assert "Kenno: 1 in progress (Fix header)" in body["data"]["this_week"]
    assert body["data"]["blockers"] == ["Stuck job (Kenno): Stuck"]
    assert len(body["pictures"]) == 3                      # one picture per matched person, for the chosen week only
    assert all(set(p) == {"section", "person", "name", "url"} for p in body["pictures"])
    assert body["warnings"] and any("Nguyen Nguyen Thi My" in w for w in body["warnings"])   # roster name with no match
    for p in body["pictures"]:
        assert c.get(p["url"]).status_code == 200
    text = r.text
    assert str(tmp) not in text and "@" not in text        # no server paths, no emails


def test_idle_people_are_flagged_for_the_chosen_week(client):
    c, _ = client
    this_week = gen(c, "2026-10-19").json()
    assert "Thang Dam Quyet" in this_week["idle"] and "Vi Nguyen" in this_week["idle"]     # nothing planned for them
    assert "Le Minh Tri" not in this_week["idle"]                                          # his task runs Mon-Fri
    next_week = gen(c, "2026-10-26").json()
    assert "Le Minh Tri" in next_week["idle"] and "Vi Nguyen" not in next_week["idle"]


def test_not_configured_returns_503_and_writes_nothing(client, monkeypatch):
    c, tmp = client
    def boom(*a):
        raise sdf.SdfNotConfigured("SD Friday isn't connected. Add SDF_READONLY_DB_URL to .env.")
    monkeypatch.setattr(sdf, "fetch_people", boom)
    r = gen(c)
    assert r.status_code == 503 and "SDF_READONLY_DB_URL" in r.json()["detail"]
    assert not (tmp / "out").exists()


def test_database_errors_do_not_leak_details(client, monkeypatch):
    c, _ = client
    def boom(*a):
        raise RuntimeError("connection to server at host db.secret.example password=hunter2 failed")
    monkeypatch.setattr(sdf, "fetch_tasks", boom)
    r = gen(c)
    assert r.status_code == 502 and "secret" not in r.text and "hunter2" not in r.text


def test_picture_route_rejects_traversal_and_unknown_names(client):
    c, _ = client
    gen(c)
    good = "/api/am-report/pictures/2026-10-19/"
    assert c.get(good + "nope.png").status_code == 404
    for bad in ("..%2Fsettings.json", "%2e%2e%2f%2e%2e%2fetc%2fpasswd", "x.png%00"):
        assert c.get(good + bad).status_code in (400, 404)
    assert c.get("/api/am-report/pictures/..%2F..%2Fdata/x.png").status_code in (400, 404)
    assert c.get("/api/am-report/pictures/not-a-date/dev-1-this.png").status_code in (400, 404)


def test_export_returns_a_docx_with_the_edited_text(client):
    c, _ = client
    data = gen(c).json()
    data["data"]["this_week"] = ["Edited line"]
    r = c.post("/api/am-report/export", json={"week_start": data["week_start"], "data": data["data"]})
    assert r.status_code == 200 and "wordprocessingml" in r.headers["content-type"]
    assert "Account%20Manager%20Report" in r.headers["content-disposition"]
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(r.content)).paragraphs)
    assert "Edited line" in text and "Kenno: 1 in progress" not in text


def test_export_rejects_unknown_picture_names(client):
    c, _ = client
    data = gen(c).json()["data"]
    data["dev_pictures"] = ["../../etc/passwd.png"]
    assert c.post("/api/am-report/export", json={"week_start": "2026-10-19", "data": data}).status_code == 400


def test_non_monday_week_is_normalised(client):
    c, _ = client
    assert gen(c, "2026-10-21").json()["week_start"] == "2026-10-19"


def test_bad_week_is_a_400(client):
    c, _ = client
    assert gen(c, "yesterday").status_code == 400


def test_empty_week_still_builds(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(sdf, "fetch_tasks", lambda s, e: [])
    body = gen(c).json()
    assert body["data"]["last_week"] == [] and body["data"]["blockers"] == []
    assert c.post("/api/am-report/export", json={"week_start": body["week_start"], "data": body["data"]}).status_code == 200


def test_settings_round_trip(client):
    c, _ = client
    s = c.get("/api/am-report/settings").json()
    s["submitter"] = "Mimi"
    assert c.put("/api/am-report/settings", json=s).json()["submitter"] == "Mimi"
    assert c.put("/api/am-report/settings", json={**s, "submitter": ""}).status_code == 400


def test_template_endpoint_lists_every_prompt(client):
    c, _ = client
    t = c.get("/api/am-report/template").json()
    keys = [i["key"] for s in t["sections"] for sub in s["subsections"] for i in sub["items"]]
    assert len(keys) == 12 and "scope_creep" in keys and t["title"].startswith("Account Manager")


def test_export_carries_typed_answers(client):
    c, _ = client
    r = c.post("/api/am-report/export", json={"week_start": "2026-10-19", "data": {"answers": {"scope_creep": "Typed by hand"}}})
    assert r.status_code == 200
    assert "Typed by hand" in "\n".join(p.text for p in docx.Document(io.BytesIO(r.content)).paragraphs)


def test_overlong_or_unknown_answers_are_rejected(client):
    c, _ = client
    big = {"answers": {"scope_creep": "x" * 6000}}
    assert c.post("/api/am-report/export", json={"week_start": "2026-10-19", "data": big}).status_code == 400
    odd = {"answers": {"not_a_prompt": "x"}}
    assert c.post("/api/am-report/export", json={"week_start": "2026-10-19", "data": odd}).status_code == 400


def test_picture_urls_change_on_every_generate_and_are_not_cached(client):
    c, _ = client
    first = gen(c).json()["pictures"][0]["url"]
    second = gen(c).json()["pictures"][0]["url"]
    assert "?v=" in first and first != second               # the browser must refetch after "Generate again"
    assert c.get(first).headers["cache-control"] == "no-store"


class FakeDrive:
    """Just enough of the Drive v3 client: files().list/create/update(...).execute()."""
    def __init__(self, existing=(), fail=None, day_folder=False):
        self.existing, self.fail, self.calls, self.day_folder = list(existing), fail, [], day_folder

    def files(self):
        return self

    def _call(self, kind, result, kw):
        def execute():
            if self.fail:
                raise self.fail
            self.calls.append((kind, kw))
            return result
        return type("Request", (), {"execute": staticmethod(execute)})

    def list(self, **kw):
        is_folder = "mimeType" in kw["q"]
        found = ([{"id": "day1"}] if self.day_folder else []) if is_folder else self.existing
        return self._call("list", {"files": found}, kw)

    def create(self, **kw):
        return self._call("create", {"id": "new1", "webViewLink": "https://drive/new1"}, kw)

    def update(self, **kw):
        return self._call("update", {"id": kw["fileId"], "webViewLink": "https://drive/" + kw["fileId"]}, kw)


def upload(c, monkeypatch, drive):
    monkeypatch.setattr(drive_upload, "today", lambda: "2026-12-04")
    monkeypatch.setattr(drive_upload, "client", lambda user: drive)
    return c.post("/api/am-report/upload", json={"week_start": "2026-10-19", "data": {}})


def test_upload_creates_the_docx_in_the_am_folder(client, monkeypatch):
    c, _ = client
    drive = FakeDrive()
    r = upload(c, monkeypatch, drive)
    assert r.status_code == 200
    assert r.json() == {"url": "https://drive/new1", "name": "AM Report 23.10.docx", "folder": "2026-12-04", "updated": False}
    kind, kw = drive.calls[-1]
    assert kind == "create" and kw["body"]["parents"] == ["new1"]       # inside the new day folder
    folder = drive.calls[1][1]["body"]
    assert folder["name"] == "2026-12-04" and folder["parents"] == [drive_upload.FOLDER_ID]
    assert kw["body"]["appProperties"] == {"am_week": "2026-10-19"} and kw["media_body"] is not None


def test_upload_again_updates_the_same_weeks_file(client, monkeypatch):
    c, _ = client
    drive = FakeDrive(existing=[{"id": "old1"}], day_folder=True)
    r = upload(c, monkeypatch, drive)
    assert r.json()["updated"] is True and r.json()["url"] == "https://drive/old1"
    assert [k for k, _ in drive.calls] == ["list", "list", "update"]      # no second folder for the same day
    assert "2026-10-19" in drive.calls[1][1]["q"]       # matched by week, not by name (the name has no year)


def test_upload_failure_is_explained_without_details(client, monkeypatch):
    c, _ = client
    r = upload(c, monkeypatch, FakeDrive(fail=RuntimeError("token=abc123 rejected")))
    assert r.status_code == 502 and "Drive" in r.json()["detail"] and "abc123" not in r.text
