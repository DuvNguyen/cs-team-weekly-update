# pipeline.py — run.py split in two so a UI can sit between "generate" and "publish".
# generate: per client, fetch GSC data, draw the chart, write the summary (nothing is created in Google).
# publish:  create the Google Doc from the (possibly edited) previews.
# Set WUT_DEMO=1 to run the whole flow on fake data, without Google or Gemini.
import copy, datetime, io, json, os, re, threading, time, uuid
from dotenv import load_dotenv

load_dotenv()   # .env next to this file; real environment variables win

import app_config, auth, auth_web, chart, openings, store, email_parts, provenance, dates, gsc, report, trends, updates, voice, voice_store
from googleapiclient.discovery import build
from google import genai

DEMO = os.environ.get("WUT_DEMO") == "1"
OUT_DIR = store.out_dir()
JOB_DAYS = 30            # a report stays openable this long
STALE_SECONDS = 330     # a client "running" longer than this was cut off (tab closed, function timed out): run it again

_voice_lock = threading.Lock()    # report.build_prompt reads the voice from module globals, so swap + build is one step
_api_lock = threading.Lock()      # googleapiclient/httplib2 clients are not thread-safe
_svc: dict = {}
_svc_lock = threading.Lock()


class Busy(Exception):
    """Another request is generating this client right now."""


def _job_key(job_id: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{10}", job_id or ""):
        raise KeyError(job_id)
    return f"jobs/{job_id}.json"


def get_job(job_id: str) -> dict | None:
    try:
        text = store.get(_job_key(job_id))
    except KeyError:
        return None
    return json.loads(text) if text else None


def save_job(job: dict) -> None:
    store.put(_job_key(job["id"]), json.dumps(job, ensure_ascii=False), ttl_days=JOB_DAYS)


def change_job(job_id: str, fn):
    """Apply fn(job) to the saved job as one step (no other request can write in between); returns what fn returned.
    If fn raises, nothing is saved."""
    out = {}

    def apply(text):
        if not text:
            raise KeyError(job_id)
        job = json.loads(text)
        out["value"] = fn(job)
        return json.dumps(job, ensure_ascii=False)

    store.update(_job_key(job_id), apply, ttl_days=JOB_DAYS)
    return out.get("value")


def load_config() -> dict:
    config = app_config.read()
    config["gemini_api_key"] = os.environ.get("GEMINI_API_KEY", config.get("gemini_api_key", ""))
    return config


def public_config() -> dict:
    c = load_config()
    return {
        "clients": c["clients"],
        "seo_sheet_tab": c.get("seo_sheet_tab", ""),
        "seo_sheet_url": f"https://docs.google.com/spreadsheets/d/{c['seo_sheet_id']}/edit" if c.get("seo_sheet_id") and not DEMO else "",
        "include_industry_trends": c.get("include_industry_trends", False),
        "demo": DEMO,
    }


def save_clients(clients: list) -> None:
    """Save edits by client name. A client missing from the list is kept (someone else may have just added it),
    and so are settings the Clients page does not show, such as sheet_key."""
    def apply(config):
        edits = {c["name"]: c for c in clients}
        rows = []
        for old in config.get("clients", []):
            new = edits.pop(old["name"], None)
            if new is None:
                rows.append(old)
            else:
                rows.append({**{k: v for k, v in old.items() if k != "contact"}, **new})
        config["clients"] = rows + list(edits.values())

    app_config.update(apply)


def add_client(client: dict) -> None:
    """Add one client in one step. ValueError if the name is taken (the sheet is matched ignoring capitals)."""
    def apply(config):
        rows = config.setdefault("clients", [])
        if any(c["name"].strip().lower() == client["name"].lower() for c in rows):
            raise ValueError(f"There is already a client called {client['name']}")
        rows.append(client)

    app_config.update(apply)


def list_sites(email: str | None = None) -> list:
    """The Search Console properties this person can read, as the exact strings the API wants."""
    if DEMO:
        return ["https://www.example.com/", "sc-domain:example.org"]
    svc = services(load_config(), email)
    with _api_lock:
        entries = svc["webmasters"].sites().list().execute().get("siteEntry", [])
    return sorted(e["siteUrl"] for e in entries if e.get("permissionLevel") != "siteUnverifiedUser")


def sheet_names(tab: str, email: str | None = None) -> list:
    """Column A of one SEO sheet tab, where the client names are."""
    if DEMO:
        return ["Beta", "Benjamin Sharvell"]
    config = load_config()
    svc = services(config, email)
    with _api_lock:
        rows = updates.fetch_rows(svc["sheets"], config["seo_sheet_id"], f"'{tab}'!A1:A300")
    return [str(r[0]).strip() for r in rows if r and str(r[0]).strip()]


def services(config: dict, email: str | None = None):
    """Google + Gemini clients. With an email: that signed-in user's tokens. Without: the old desktop flow."""
    with _svc_lock:
        key = email or ""
        if key not in _svc:
            if email:
                creds = auth_web.credentials_for(email)
                _svc[key] = {
                    "webmasters": build("searchconsole", "v1", credentials=creds),
                    "sheets": build("sheets", "v4", credentials=creds),
                    "docs": build("docs", "v1", credentials=creds),
                    "drive": build("drive", "v3", credentials=creds),
                    "gemini": genai.Client(api_key=config["gemini_api_key"]),
                }
            else:
                _svc[key] = auth.get_services(config)       # opens a browser for Google sign-in
        return _svc[key]


def forget(email: str) -> None:
    with _svc_lock:
        _svc.pop(email, None)


auth_web.on_forget(forget)


def list_tabs(email: str | None = None) -> list:
    if DEMO:
        return ["14/9-25/9-New", "28/9-9/10", "12/10-23/10"]
    config = load_config()
    svc = services(config, email)
    meta = svc["sheets"].spreadsheets().get(
        spreadsheetId=config["seo_sheet_id"], fields="sheets.properties.title").execute()
    return [s["properties"]["title"] for s in meta.get("sheets", [])]


_latest: dict = {}      # email -> (fetched_at, iso date)


def latest_data_date(email: str | None = None) -> str:
    """Newest day Search Console has data for, which is where its own "7 days" ends.
    The lag changes (2-3 days), so ask the API instead of assuming. Tries clients until one is readable."""
    if DEMO:
        return default_period()["end"]
    hit = _latest.get(email)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    config = load_config()
    svc = services(config, email)
    today = datetime.date.today()
    last_err = None
    for c in config["clients"]:
        try:
            with _api_lock:
                rows = svc["webmasters"].searchanalytics().query(siteUrl=c["property"], body={
                    "startDate": (today - datetime.timedelta(days=10)).isoformat(), "endDate": today.isoformat(),
                    "dimensions": ["date"], "type": "web"}).execute().get("rows", [])
            if rows:
                day = max(r["keys"][0] for r in rows)
                _latest[email] = (time.time(), day)
                return day
        except Exception as e:       # no access to this property: try the next client
            last_err = e
    raise RuntimeError(f"Could not read Search Console: {last_err}")


def default_period() -> dict:
    start, end = dates.report_period(datetime.date.today())
    return {"start": start.isoformat(), "end": end.isoformat()}


_DATE_HEADER = re.compile(r"^\s*\d{1,2}/\d{1,2}\s*[-–]\s*\d{1,2}/\d{1,2}\s*:?\s*$")                  # "12/10 - 16/10"
_NO_WORK = re.compile(r"^\s*(no\s+tasks?|none|n/?a|nothing|tbd|-+|(haven'?t|not)\s+signed(\s+yet)?)\s*\.?\s*$", re.I)


def clean_notes(text: str) -> str:
    """The sheet cell holds one section per week under a date header. Drop sections with no real work
    ("No task", blank lines, "Haven't signed yet") so Gemini is never handed a placeholder as if it were work."""
    sections, head, body = [], None, []

    def flush():
        lines = [ln.rstrip() for ln in body if ln.strip() and not _NO_WORK.match(ln)]
        if lines:
            sections.append("\n".join(([head] if head else []) + lines))

    for line in (text or "").splitlines():
        if _DATE_HEADER.match(line):
            flush()
            head, body = line.strip(), []
        else:
            body.append(line)
    flush()
    return "\n\n".join(sections)


def _periods(start: datetime.date, end: datetime.date):
    days = (end - start).days + 1
    pend = start - datetime.timedelta(days=1)
    return pend - datetime.timedelta(days=days - 1), pend


def _demo_series(seed: int, start: datetime.date, end: datetime.date) -> dict:
    n = (end - start).days + 1
    rows = [{"keys": [(start + datetime.timedelta(days=i)).isoformat()],
             "clicks": 20 + (seed * 7 + i * 3) % 25,
             "impressions": 900 + (seed * 53 + i * 41) % 400,
             "position": 8 + (seed % 5) + (i % 3) * 0.4} for i in range(n)]
    return gsc.parse(rows)


def _prompt(style: dict, name: str, category: str, series: dict, prev: dict, this_week: str, next_week: str,
            start: datetime.date, end: datetime.date, trends: str = "") -> str:
    """report.build_prompt, but written in the chosen style (stays unchanged, reads voice.VOICE/EXAMPLES/STRUCTURE)."""
    with _voice_lock:
        voice.VOICE, voice.EXAMPLES = voice_store.render(style)
        voice.STRUCTURE = voice_store.render_structure(style, start, end)
        return report.build_prompt(name, category, series, prev, this_week, next_week, trends)


def _generate(gemini, prompt: str, as_json: bool = False) -> str:
    if as_json:
        from google.genai import types
        config = types.GenerateContentConfig(response_mime_type="application/json")
        return (gemini.models.generate_content(model=report.MODEL, contents=prompt, config=config).text or "").strip()
    return (gemini.models.generate_content(model=report.MODEL, contents=prompt).text or "").strip()


def _write(gemini, prompt: str, structured: bool, others: list[str]) -> str:
    """Gemini's email text. With others (the openings already used in this report), ask for a different opening,
    and try once more if it still starts too much like one of them; the second answer is kept either way."""
    if not others:
        return _generate(gemini, prompt, as_json=structured)
    summary = _generate(gemini, prompt + openings.note(others), as_json=structured)
    if openings.too_close(openings.of_sections(email_parts.from_generation(summary, structured)), others):
        summary = _generate(gemini, prompt + openings.note(others, strong=True), as_json=structured)
    return summary


def _other_openings(job: dict, name: str) -> list[str]:
    """How the report's other generated emails open (for "Vary the opening")."""
    return [o for c in job["clients"] if c["name"] != name and c["status"] == "ok" for o in [openings.of_client(c)] if o]


def _natural_trends(gemini, style: dict, name: str, text: str) -> str:
    """The sheet's Trends/News cell in friendly words. Any failure, or demo mode, keeps the cell as written."""
    if DEMO or not text.strip():
        return text
    try:
        with _voice_lock:
            voice.VOICE, voice.EXAMPLES = voice_store.render(style)
            prompt = report.build_trends_prompt(name, text)
        with _api_lock:
            return (_generate(gemini, prompt) or "").strip() or text
    except Exception:
        return text


def new_job(tab: str, client_names: list, start: str, end: str, email: str | None = None, style_id: str | None = None) -> dict:
    """Make the job and read what every client shares (the SEO sheet tab, industry trends). The browser then asks
    for each client in turn with run_client, so no request runs longer than one client."""
    config = load_config()
    style = voice_store.get_style(style_id)
    by_name = {c["name"]: c for c in config["clients"]}
    clients = []
    for name in client_names:
        c = by_name[name]
        clients.append({"name": name, "property": c["property"], "category": c.get("category", ""),
                        "status": "pending", "error": "", "include": True,
                        "totals": None, "prev_totals": None, "body": "", "has_chart": False,
                        "style_id": style["id"], "style_name": style["name"]})
    job = {"id": uuid.uuid4().hex[:10], "status": "running", "message": "Reading SEO sheet…",
           "tab": tab, "start": start, "end": end, "clients": clients,
           "doc_url": "", "error": "", "_rows": [], "_trends": {}, "_email": email}
    try:
        svc = None if DEMO else services(config, email)
        _load_sheet(job, config, svc)
        _load_trends(job, config, svc)
        if job["message"] == "Reading SEO sheet…":
            job["message"] = "Generating…"
    except auth_web.NotSignedIn:
        raise
    except Exception as e:
        job["status"], job["error"], job["message"] = "error", str(e).splitlines()[0][:1000], "Failed"
    save_job(job)
    store.maybe_sweep()
    return job


def _finish(job: dict) -> None:
    if job["status"] == "running" and not any(c["status"] in ("pending", "running") for c in job["clients"]):
        job["status"], job["message"] = "ready", "Review the previews, then publish."


def run_client(job_id: str, name: str) -> dict:
    """Generate (or retry) one client of a saved job and save the result. Returns the client for the browser.
    Raises Busy if another request started it less than STALE_SECONDS ago."""
    current = {x["name"]: x for x in load_config()["clients"]}

    def start(job):
        c = next(x for x in job["clients"] if x["name"] == name)
        if c["status"] == "running" and time.time() - c.get("started", 0) < STALE_SECONDS:
            raise Busy(name)
        if name in current:                       # a Retry uses the client's address as it is now (fixed on the Clients page)
            c["property"] = current[name]["property"]
            c["category"] = current[name].get("category", c["category"])
        c["status"], c["error"], c["started"] = "running", "", time.time()
        n = [x["name"] for x in job["clients"]].index(name) + 1
        job["message"] = f"Client {n}/{len(job['clients'])}: {name}"
        return copy.deepcopy(job)

    job = change_job(job_id, start)
    c = next(x for x in job["clients"] if x["name"] == name)
    config = load_config()
    try:
        svc = None if DEMO else services(config, job["_email"])
    except BaseException:
        change_job(job_id, lambda j: next(x for x in j["clients"] if x["name"] == name).update(status="pending"))
        raise
    generate_client(job, c, config, svc)              # never raises: a failure is kept on the client
    ctx = job.get("_ctx", {}).get(name)

    def finish(saved):
        i = [x["name"] for x in saved["clients"]].index(name)
        saved["clients"][i] = c
        if ctx is not None:
            saved.setdefault("_ctx", {})[name] = ctx
        _finish(saved)
        return client_view(saved, c)

    return change_job(job_id, finish)


def view(job: dict) -> dict:
    out = {k: v for k, v in job.items() if not k.startswith("_")}
    out["clients"] = [client_view(job, c) for c in job["clients"]]
    return out


def _load_sheet(job, config, svc):
    sheet_id, tab = config.get("seo_sheet_id", ""), job["tab"].strip()
    job["_rows"] = []
    if DEMO or not (sheet_id and tab):
        return
    try:
        with _api_lock:
            job["_rows"] = updates.fetch_rows(svc["sheets"], sheet_id, f"'{tab}'!A1:Z300")
    except Exception as e:
        job["message"] = f"Tab '{tab}' not found — continuing with charts only. ({str(e).splitlines()[0][:80]})"


def _load_trends(job, config, svc):
    if DEMO or not config.get("include_industry_trends", False):
        return
    manual = config.get("category_trends", {})
    for cat in sorted({c["category"] for c in job["clients"] if c["category"]}):
        if manual.get(cat):
            job["_trends"][cat] = (manual[cat], [])
        else:
            with _api_lock:
                job["_trends"][cat] = trends.for_category(svc["gemini"], cat, report.MODEL)


def generate_client(job: dict, c: dict, config: dict, svc) -> None:
    """Fill one client's preview. Safe to call again for Retry / Regenerate."""
    c["status"], c["error"] = "running", ""
    try:
        start, end = datetime.date.fromisoformat(job["start"]), datetime.date.fromisoformat(job["end"])
        pstart, pend = _periods(start, end)
        cfg = next((x for x in config["clients"] if x["name"] == c["name"]), {})
        style = voice_store.get_style(c.get("style_id"))
        c["style_id"], c["style_name"] = style["id"], style["name"]
        key = cfg.get("sheet_key", c["name"])
        this_week, next_week = updates.match(job["_rows"], key)
        this_week, next_week = cfg.get("this_week", this_week), cfg.get("next_week", next_week)
        this_week, next_week = clean_notes(this_week), clean_notes(next_week)
        sheet_trends, trends_status = updates.trends_status(job["_rows"], key) if job["_rows"] else ("", "no_tab" if not job["tab"].strip() else "tab_error")    # the sheet's "SEO Trends/News" cell
        if "trends" in cfg:                                                            # a hand-written override in config.json
            sheet_trends = cfg["trends"]
            trends_status = "found" if sheet_trends else "empty"
        if DEMO:
            seed = sum(map(ord, c["name"]))
            series, prev = _demo_series(seed, start, end), _demo_series(seed + 1, pstart, pend)
            summary = (f"Demo summary for {c['name']} in the style “{style['name']}”: clicks and impressions moved against the previous "
                       "period while our average position held steady. Next, our focus is on the content queue.")
            this_week = this_week or "Published two blog posts."
            sheet_trends, trends_status = sheet_trends or "Demo trend: a competitor launched a new campaign.", "found"
            next_week = next_week or "Refresh the top landing pages."
        else:
            with _api_lock:
                series = gsc.fetch(svc["webmasters"], c["property"], start, end)
                prev = gsc.fetch(svc["webmasters"], c["property"], pstart, pend)
            summary = None
        os.makedirs(OUT_DIR, exist_ok=True)
        path = chart.render(series, f"{c['name']} — {c['property']}", chart_path(job, c["name"])) or chart_path(job, c["name"])
        with open(path, "rb") as f:
            store.put_bytes(_chart_key(job, c["name"]), f.read(), ttl_days=JOB_DAYS)
        if summary is None:
            prompt = _prompt(style, c["name"], c["category"], series, prev, this_week, next_week, start, end, sheet_trends)
            others = _other_openings(job, c["name"]) if style.get("vary_opening") else []
            with _api_lock:
                summary = _write(svc["gemini"], prompt, voice_store.has_structure(style), others)
        trend, sources = job["_trends"].get(c["category"], ("", []))
        natural_trends = sheet_trends if DEMO or trends_status != "found" else _natural_trends(svc["gemini"], style, c["name"], sheet_trends)
        ctx = job.setdefault("_ctx", {})[c["name"]] = dict(series=series, prev=prev, this_week=this_week, next_week=next_week, trend=trend, sources=sources,
                                                            trends=natural_trends, trends_raw=sheet_trends, trends_status=trends_status)
        _assemble(config, cfg, c, summary, ctx)
        c["totals"], c["prev_totals"] = series["totals"], prev["totals"]
        c["has_chart"], c["status"] = True, "ok"
    except Exception as e:
        c["status"], c["error"] = "failed", str(e).splitlines()[0][:1000]
        c["include"] = False


def _assemble(config: dict, cfg: dict, c: dict, summary: str, ctx: dict) -> None:
    """Turn the generated text into the client's email parts (greeting, sections, trend, sign-off) and the email text."""
    structured = voice_store.has_structure(voice_store.get_style(c.get("style_id")))     # the sections already cover the work
    sections = email_parts.from_generation(summary, structured and not DEMO)
    hi = cfg.get("contact") or f"{c['name']} team"
    c["parts"] = email_parts.build(f"Hi {hi},", sections, ctx, structured, ctx["trend"], ctx["sources"], c["category"], config.get("sender", "Mimi Pham"))
    c["body"] = email_parts.compose_body(c["parts"])


def update_client_part(job: dict, name: str, part_id: str, patch: dict) -> dict:
    """Edit / confirm / delete one part of a client's email and rebuild the email text from the parts."""
    c = next(x for x in job["clients"] if x["name"] == name)
    ctx = job.get("_ctx", {}).get(name)
    if not c.get("parts") or not ctx:
        raise ValueError("This email has no parts to review yet.")
    email_parts.update_part(c["parts"], part_id, patch, ctx)
    c["body"] = email_parts.compose_body(c["parts"])
    return client_view(job, c)


def move_client_part(job: dict, name: str, part_id: str, direction: str | None = None, position: int | None = None) -> dict:
    """Move one part of a client's email one step up or down, or to a typed position, and rebuild the email text."""
    c = next(x for x in job["clients"] if x["name"] == name)
    if not c.get("parts"):
        raise ValueError("This email has no parts to move yet.")
    if (direction is None) == (position is None):
        raise ValueError("Say either a direction or a position.")
    if position is not None:
        email_parts.move_part_to(c["parts"], part_id, position)
    else:
        email_parts.move_part(c["parts"], part_id, direction)
    c["body"] = email_parts.compose_body(c["parts"])
    return client_view(job, c)


def confirm_all_parts(job: dict, name: str) -> dict:
    """Confirm every part of a client's email, and say how many of them carry a warning."""
    c = next(x for x in job["clients"] if x["name"] == name)
    ctx = job.get("_ctx", {}).get(name)
    if not c.get("parts") or not ctx:
        raise ValueError("This email has no parts to review yet.")
    done, warned = email_parts.confirm_all(c["parts"], ctx)
    c["body"] = current_body(c)
    return {"client": client_view(job, c), "confirmed": len(done), "with_warnings": len(warned)}


TRENDS_NOTES = {
    "empty": 'The SEO sheet has nothing in the "SEO Trends/News" column for this client, so there is no trends part.',
    "no_column": 'The selected sheet tab has no "SEO Trends/News" column, so there is no trends part.',
    "no_row": "This client has no row in the selected sheet tab, so there are no notes or trends for it.",
    "no_tab": 'No SEO sheet tab was chosen on Setup ("SEO team notes"), so there are no notes or trends for this client.',
    "tab_error": "The chosen SEO sheet tab could not be opened (it may have been renamed or removed), so there are no notes or trends. Go back to Setup and pick the tab again.",
}


def current_body(c: dict) -> str:
    """The client's email as text: rebuilt from its parts (so it can't go stale), or the hand-written body when there are none."""
    return email_parts.compose_body(c["parts"]) if c.get("parts") else c.get("body", "")


def client_view(job: dict, c: dict) -> dict:
    """A client for the browser: its parts carry the provenance check, recomputed from the current text."""
    ctx = job.get("_ctx", {}).get(c["name"]) or {}
    parts = [{**p, "check": provenance.check_part(p, ctx)} for p in c.get("parts", [])]
    done, total = email_parts.reviewed_count(c.get("parts", []))
    return {**c, "body": current_body(c), "trends_note": TRENDS_NOTES.get(ctx.get("trends_status"), ""), "parts": parts, "parts_reviewed": done, "parts_total": total, "ready": email_parts.ready(c.get("parts", [])) if parts else True}


def _chosen(job: dict) -> list:
    """Clients going into the report: ticked, generated, and every part of the email reviewed."""
    return [c for c in job["clients"] if c["include"] and c["status"] == "ok" and (not c.get("parts") or email_parts.ready(c["parts"]))]


def regenerate_client(job: dict, name: str, instruction: str, style_id: str | None = None) -> None:
    """Rewrite one client's email from the stored numbers, steered by the CS person's prompt."""
    c = next(x for x in job["clients"] if x["name"] == name)
    ctx = job.get("_ctx", {}).get(name)
    if not ctx:
        raise ValueError("Nothing to regenerate yet for this client.")
    config = load_config()
    cfg = next((x for x in config["clients"] if x["name"] == name), {})
    instruction = instruction.strip()
    if style_id:
        c["style_id"] = style_id
    style = voice_store.get_style(c.get("style_id"))
    c["style_id"], c["style_name"] = style["id"], style["name"]
    if DEMO:
        summary = f"Demo summary for {name} in the style “{style['name']}”, rewritten with your instruction: {instruction or 'none'}."
    else:
        prompt = _prompt(style, name, c["category"], ctx["series"], ctx["prev"], ctx["this_week"], ctx["next_week"],
                         datetime.date.fromisoformat(job["start"]), datetime.date.fromisoformat(job["end"]))
        if instruction:
            prompt += f"\n\nExtra instruction from the account manager (follow it, keep the rules above): {instruction}"
        svc = services(config, job["_email"])
        others = _other_openings(job, name) if style.get("vary_opening") else []
        with _api_lock:
            summary = _write(svc["gemini"], prompt, voice_store.has_structure(style), others)
    _assemble(config, cfg, c, summary, ctx)


def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in name)


def chart_path(job: dict, name: str) -> str:
    """Scratch file for a client's chart on this server. The lasting copy is in the store (chart_bytes)."""
    return os.path.join(OUT_DIR, f"{job['id']}_{_safe(name)}.png")


def _chart_key(job: dict, name: str) -> str:
    return f"charts/{job['id']}_{_safe(name)}.png"


def chart_bytes(job: dict, name: str) -> bytes | None:
    return store.get_bytes(_chart_key(job, name))


def chart_file(job: dict, name: str) -> str:
    """A local file of the chart (written from the store when this server did not draw it)."""
    path = chart_path(job, name)
    data = chart_bytes(job, name)
    if data is None:
        raise ValueError(f"The chart for {name} is gone. Retry that client.")
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def regenerate(job_id: str, name: str, instruction: str, style_id: str | None = None) -> dict:
    """regenerate_client on a saved job: the slow Gemini call runs outside the lock, then the new email is saved."""
    job = get_job(job_id)
    if job is None:
        raise KeyError(job_id)
    regenerate_client(job, name, instruction, style_id)
    c = next(x for x in job["clients"] if x["name"] == name)

    def save(saved):
        s = next(x for x in saved["clients"] if x["name"] == name)
        for k in ("style_id", "style_name", "parts", "body"):
            if k in c:
                s[k] = c[k]
        return client_view(saved, s)

    return change_job(job_id, save)


def publish(job: dict) -> str:
    chosen = _chosen(job)
    if not chosen:
        raise ValueError("Nothing to publish yet: tick a client and confirm or delete every part of its email.")
    job["status"], job["message"] = "publishing", "Creating the Google Doc…"
    try:
        if DEMO:
            job["doc_url"] = "https://docs.google.com/document/d/demo/edit"
        else:
            config = load_config()
            svc = services(config, job["_email"])
            title = f"Bi-weekly SEO Report — {job['start']} to {job['end']}"
            with _api_lock:
                doc_id = report.create_doc(svc["docs"], svc["drive"], title, config["drive_folder_id"])
                for i, c in enumerate(chosen, 1):
                    job["message"] = f"Adding {c['name']} ({i}/{len(chosen)})"
                    report.append_client(svc["docs"], svc["drive"], doc_id, c["name"],
                                         chart_file(job, c["name"]), current_body(c),
                                         config["drive_folder_id"], c["category"],
                                         headings=tuple(p["title"] for p in email_parts.kept(c.get("parts", [])) if p["title"]))
            job["doc_url"] = report.doc_url(doc_id)
        job["status"], job["message"] = "done", "Report created."
        return job["doc_url"]
    except Exception as e:
        job["status"], job["error"], job["message"] = "ready", str(e), "Publish failed — you can retry."
        raise


# ---------- Word export (local download, no Google Docs needed) ----------

def _add_hyperlink(paragraph, url: str, text: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    r_id = paragraph.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    color = OxmlElement("w:color"); color.set(qn("w:val"), "1155CC")
    underline = OxmlElement("w:u"); underline.set(qn("w:val"), "single")
    props.append(color); props.append(underline); run.append(props)
    t = OxmlElement("w:t"); t.text = text; t.set(qn("xml:space"), "preserve")
    run.append(t); link.append(run)
    paragraph._p.append(link)


def _add_text_with_links(paragraph, line: str) -> None:
    pos = 0
    for m in report.URL_RE.finditer(line):
        url = m.group(0).rstrip(".,);]")
        end = m.start() + len(url)
        if m.start() > pos:
            paragraph.add_run(line[pos:m.start()])
        _add_hyperlink(paragraph, url, url)
        pos = end
    if pos < len(line):
        paragraph.add_run(line[pos:])


def export_docx(job: dict) -> tuple:
    """Build the report as a Word file from the previews on screen. Returns (bytes, filename)."""
    from docx import Document
    from docx.shared import Inches, Pt
    chosen = _chosen(job)
    if not chosen:
        raise ValueError("Nothing to export yet: tick a client and confirm or delete every part of its email.")
    doc = Document()
    doc.add_heading(f"Bi-weekly SEO Report — {job['start']} to {job['end']}", level=0)
    for i, c in enumerate(chosen):
        if i:
            doc.add_page_break()
        doc.add_heading(c["name"], level=1)
        if c["category"]:
            doc.add_paragraph(c["category"])
        png = chart_bytes(job, c["name"])
        if png is None:
            raise ValueError(f"The chart for {c['name']} is gone. Retry that client.")
        doc.add_picture(io.BytesIO(png), width=Inches(6.3))
        if c.get("parts"):
            for part in email_parts.kept(c["parts"]):
                if part["title"]:                                           # section heading in bold, kept with its text
                    head = doc.add_paragraph()
                    head.add_run(part["title"]).bold = True
                    head.paragraph_format.space_before, head.paragraph_format.keep_with_next = Pt(10), True
                for line in filter(str.strip, part["text"].split("\n")):
                    para = doc.add_paragraph()
                    para.paragraph_format.space_after = Pt(4)
                    _add_text_with_links(para, line)
        else:                                                               # an email written by hand before parts existed
            for line in c["body"].split("\n"):
                _add_text_with_links(doc.add_paragraph(), line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), f"SEO-Report_{job['start']}_to_{job['end']}.docx"


def analyze_structure(email_text: str) -> dict:
    """Propose the email's sections for review (nothing is saved). The email stays the source; every excerpt is checked against it."""
    import structure_draft
    if DEMO:
        return structure_draft.paragraphs(email_text)
    return structure_draft.analyze(genai.Client(api_key=load_config()["gemini_api_key"]), report.MODEL, email_text)


def analyze_style(email_text: str) -> dict:
    """Draft a writing style from a pasted email (nothing is saved)."""
    if DEMO:
        return {"id": "demo", "name": "Demo style", "persona": "Write as an account manager sending a client update.",
                "style": [{"id": "d1", "text": "Keep it short and friendly.", "enabled": True}],
                "avoid": [{"id": "d2", "text": "Jargon.", "enabled": True}],
                "examples": [{"id": "d3", "label": "the email this style came from", "text": email_text.strip(), "enabled": True}],
                "structure": [{"id": "d4", "title": "Performance overview", "instruction": "Clicks, impressions and position with meaning.", "enabled": True},
                              {"id": "d5", "title": "Next steps ({next_period})", "instruction": "A bulleted list of the plan.", "enabled": True}]}
    return voice_store.analyze(genai.Client(api_key=load_config()["gemini_api_key"]), report.MODEL, email_text)
