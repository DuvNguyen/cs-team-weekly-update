# server.py — HTTP API for the Next.js UI.   Run:  .venv/bin/uvicorn server:app --port 8000
import os
if os.environ.get("VERCEL"):                       # only /tmp is writable on Vercel; matplotlib keeps its font cache there
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")
import hashlib
import io
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from googleapiclient.http import MediaIoBaseUpload
from pydantic import BaseModel
import am_web, auth_web, drive_upload, pipeline, seen_tabs, settings_web, tab_order, voice_store
from auth_web import require_user

app = FastAPI(title="Weekly update tool")
api = APIRouter(dependencies=[Depends(require_user)])      # every route here needs a valid session


@app.exception_handler(auth_web.NotSignedIn)
def _not_signed_in(request: Request, exc: auth_web.NotSignedIn):
    return JSONResponse({"detail": str(exc)}, status_code=401)


class ClientIn(BaseModel):
    name: str
    property: str
    category: str = ""
    contact: str = ""          # greeting name: "Ben" makes the email start "Hi Ben,"; empty keeps "Hi <name> team,"


class JobIn(BaseModel):
    style_id: str | None = None
    tab: str = ""
    clients: list[str]
    start: str
    end: str


class ClientPatch(BaseModel):
    body: str | None = None
    include: bool | None = None


class PartPatch(BaseModel):
    title: str | None = None
    text: str | None = None
    status: str | None = None


class MoveIn(BaseModel):
    direction: str | None = None      # one step up or down ...
    position: int | None = None       # ... or a typed position (1 = the greeting)


class Regen(BaseModel):
    prompt: str = ""
    style_id: str | None = None


def _owner(job: dict | None, user: dict) -> dict:
    if not job or job.get("_email") != (None if pipeline.DEMO else user["email"]):
        raise HTTPException(404, "Unknown job")
    return job


def _job(job_id: str, user: dict) -> dict:
    return _owner(pipeline.get_job(job_id), user)


def _change(job_id: str, user: dict, fn):
    """Edit a saved job in one step: fn(job) runs under the job's lock; its result is returned."""
    _job(job_id, user)                                   # 404 before taking the lock
    try:
        return pipeline.change_job(job_id, lambda job: fn(_owner(job, user)))
    except KeyError:
        raise HTTPException(404, "Unknown job")


def _client(job: dict, name: str) -> dict:
    c = next((x for x in job["clients"] if x["name"] == name), None)
    if not c:
        raise HTTPException(404, "Unknown client")
    return c


@api.get("/api/config")
def get_config():
    return {**pipeline.public_config(), "period": pipeline.default_period()}


def _client_row(c: ClientIn) -> dict:
    row = {"property": c.property.strip(), "name": c.name.strip(), "category": c.category.strip()}
    contact = c.contact.strip()
    if not row["name"] or not row["property"]:
        raise HTTPException(400, "Every client needs a name and a website")
    if len(contact) > 60 or any(ch in contact for ch in "\r\n\t"):
        raise HTTPException(400, f"{row['name']}: the greeting name must be one line, up to 60 characters")
    if contact:
        row["contact"] = contact
    return row


@api.put("/api/clients")
def put_clients(clients: list[ClientIn]):
    rows = [_client_row(c) for c in clients]
    if len({r["name"] for r in rows}) != len(rows):
        raise HTTPException(400, "Client names must be unique and not empty")
    pipeline.save_clients(rows)
    return {"ok": True}


@api.post("/api/clients")
def add_client(client: ClientIn):
    row = _client_row(client)
    if len(row["name"]) > 60 or any(ch in row["name"] for ch in "/\r\n\t"):      # the name is part of page addresses
        raise HTTPException(400, "The client name must be one line, up to 60 characters, without “/”")
    if not row["property"].startswith(("sc-domain:", "https://", "http://")):
        raise HTTPException(400, "The website must look like sc-domain:example.com or https://www.example.com/")
    try:
        pipeline.add_client(row)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return row


@api.get("/api/clients/options")
def client_options(user: dict = Depends(require_user)):
    """What the Add client form offers. The websites and the sheet fail on their own, so one can work without the other."""
    email = None if pipeline.DEMO else user["email"]
    out = {"sites": [], "sites_error": "", "tab": "", "sheet_names": None, "sheet_error": ""}
    try:
        out["sites"] = pipeline.list_sites(email)
    except auth_web.NotSignedIn:
        raise
    except Exception as e:
        out["sites_error"] = str(e).splitlines()[0][:150]
    try:
        out["tab"] = tab_order.newest_first(pipeline.list_tabs(email))[0]
        out["sheet_names"] = pipeline.sheet_names(out["tab"], email)
    except auth_web.NotSignedIn:
        raise
    except Exception as e:
        out["sheet_error"] = str(e).splitlines()[0][:150]
    return out


@api.get("/api/voice")
def get_voice():
    return voice_store.load()


@api.put("/api/voice")
def put_voice(body: dict):
    try:
        return voice_store.save(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


class AnalyzeIn(BaseModel):
    email: str


@api.post("/api/voice/structure/analyze")
def analyze_structure(body: AnalyzeIn):
    try:
        return pipeline.analyze_structure(body.email)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Could not analyse the email: {str(e).splitlines()[0][:150]}")


@api.post("/api/voice/analyze")
def analyze_voice(body: AnalyzeIn):
    try:
        return pipeline.analyze_style(body.email)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Could not analyse the email: {str(e).splitlines()[0][:150]}")


@api.post("/api/voice/reset")
def reset_voice():
    return voice_store.reset()


@api.get("/api/period")
def get_period(user: dict = Depends(require_user)):
    try:
        return {"end": pipeline.latest_data_date(None if pipeline.DEMO else user["email"])}
    except auth_web.NotSignedIn:
        raise
    except Exception as e:
        raise HTTPException(502, str(e).splitlines()[0][:200])


@api.get("/api/tabs")
def get_tabs(user: dict = Depends(require_user)):
    try:
        tabs = pipeline.list_tabs(None if pipeline.DEMO else user["email"])
        return {"tabs": tab_order.newest_first(tabs), "new": seen_tabs.new_tabs(pipeline.load_config().get("seo_sheet_id", "demo"), tabs)}
    except auth_web.NotSignedIn:
        raise
    except Exception as e:
        raise HTTPException(502, f"Could not read the SEO sheet: {str(e).splitlines()[0][:150]}")


class TabSeen(BaseModel):
    tab: str


@api.post("/api/tabs/seen")
def mark_tab_seen(body: TabSeen):
    seen_tabs.mark_seen(pipeline.load_config().get("seo_sheet_id", "demo"), body.tab)
    return {"ok": True}


@api.post("/api/jobs")
def create_job(body: JobIn, user: dict = Depends(require_user)):
    known = {c["name"] for c in pipeline.load_config()["clients"]}
    if not body.clients or any(n not in known for n in body.clients):
        raise HTTPException(400, "Pick at least one known client")
    return pipeline.view(pipeline.new_job(body.tab, body.clients, body.start, body.end, None if pipeline.DEMO else user["email"], body.style_id))


@api.get("/api/jobs/{job_id}")
def get_job(job_id: str, user: dict = Depends(require_user)):
    return pipeline.view(_job(job_id, user))


@api.get("/api/jobs/{job_id}/chart/{name}")
def get_chart(job_id: str, name: str, user: dict = Depends(require_user)):
    job = _job(job_id, user)
    _client(job, name)
    data = pipeline.chart_bytes(job, name)
    if data is None:
        raise HTTPException(404, "No chart for this client yet")
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@api.patch("/api/jobs/{job_id}/clients/{name}")
def patch_client(job_id: str, name: str, patch: ClientPatch, user: dict = Depends(require_user)):
    def edit(job):
        c = _client(job, name)
        if patch.body is not None:
            c["body"], c["parts"] = patch.body, []              # a hand-written body replaces the reviewed parts
        if patch.include is not None:
            c["include"] = patch.include
        return pipeline.client_view(job, c)
    return _change(job_id, user, edit)


@api.patch("/api/jobs/{job_id}/clients/{name}/parts/{part_id}")
def patch_part(job_id: str, name: str, part_id: str, patch: PartPatch, user: dict = Depends(require_user)):
    def edit(job):
        _client(job, name)
        return pipeline.update_client_part(job, name, part_id, patch.model_dump(exclude_none=True))
    try:
        return _change(job_id, user, edit)
    except ValueError as e:
        raise HTTPException(409 if "not in the sources" in str(e) else 400, str(e))


@api.post("/api/jobs/{job_id}/clients/{name}/parts/{part_id}/move")
def move_part(job_id: str, name: str, part_id: str, body: MoveIn, user: dict = Depends(require_user)):
    def edit(job):
        _client(job, name)
        return pipeline.move_client_part(job, name, part_id, body.direction, body.position)
    try:
        return _change(job_id, user, edit)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/api/jobs/{job_id}/clients/{name}/parts/confirm-all")
def confirm_all_parts(job_id: str, name: str, user: dict = Depends(require_user)):
    def edit(job):
        _client(job, name)
        return pipeline.confirm_all_parts(job, name)
    try:
        return _change(job_id, user, edit)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/api/jobs/{job_id}/clients/{name}/generate")
@api.post("/api/jobs/{job_id}/clients/{name}/retry")
def generate_client(job_id: str, name: str, user: dict = Depends(require_user)):
    """Generate one client (the browser calls this for each client in turn), or retry it. Takes up to a minute."""
    _client(_job(job_id, user), name)
    try:
        return pipeline.run_client(job_id, name)
    except pipeline.Busy:
        raise HTTPException(409, "This client is already being generated.")


@api.post("/api/jobs/{job_id}/clients/{name}/regenerate")
def regenerate(job_id: str, name: str, body: Regen, user: dict = Depends(require_user)):
    _client(_job(job_id, user), name)
    try:
        return pipeline.regenerate(job_id, name, body.prompt, body.style_id)
    except auth_web.NotSignedIn:
        raise
    except Exception as e:
        raise HTTPException(502, str(e).splitlines()[0][:200])


@api.post("/api/jobs/{job_id}/publish")
def publish(job_id: str, user: dict = Depends(require_user)):
    job = _job(job_id, user)
    if job["status"] not in ("ready", "done"):
        raise HTTPException(409, "Report is not ready to publish")
    try:
        url = pipeline.publish(job)
        _change(job_id, user, lambda j: j.update(doc_url=url, status="done", message="Report created."))
        return {"doc_url": url}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except auth_web.NotSignedIn:
        raise
    except Exception as e:
        raise HTTPException(502, f"Publish failed: {str(e).splitlines()[0][:200]}")


def _word_file(job: dict) -> tuple:
    if job["status"] not in ("ready", "done"):
        raise HTTPException(409, "Report is not ready to export")
    try:
        return pipeline.export_docx(job)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/api/jobs/{job_id}/export")
def export(job_id: str, user: dict = Depends(require_user)):
    data, filename = _word_file(_job(job_id, user))
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@api.post("/api/jobs/{job_id}/upload")
def upload(job_id: str, user: dict = Depends(require_user)):
    job = _job(job_id, user)
    data, filename = _word_file(job)
    # one file per period and set of clients, so a one-client report never overwrites the full one
    chosen = sorted(c["name"] for c in pipeline._chosen(job))
    names = "|".join(chosen)
    tag = f"{job['start']}_{job['end']}_{hashlib.sha256(names.encode()).hexdigest()[:12]}"
    media = MediaIoBaseUpload(io.BytesIO(data), mimetype=drive_upload.DOCX_TYPE)
    # short name for Drive, e.g. "LPE SEO 18.11-01.12.docx"
    period = "-".join(f"{d[8:10]}.{d[5:7]}" for d in (job["start"], job["end"]))
    who = chosen[0].replace("/", "-") if len(chosen) == 1 else f"{len(chosen)} clients"
    return drive_upload.save(drive_upload.client(user), f"{who} SEO {period}.docx", media, "seo_report", tag)


app.include_router(auth_web.router)
app.include_router(settings_web.router)
app.include_router(am_web.router)
app.include_router(api)
