"""FastAPI application: REST API + serves the built React dashboard."""
from __future__ import annotations

import logging
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, config, db
from .monitor import Monitor, build_alert
from .notifiers import CHANNELS, Alert, dispatch
from .rutgers import (RutgersAPIError, available_terms, default_term, soc_url, term_label,
                      webreg_url)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("sniper")

FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
monitor: Monitor | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global monitor
    db.get_conn()
    monitor = Monitor()
    if config.settings.monitor_enabled:
        monitor.start()
        db.log_event("info", f"Monitor started (every {config.settings.default_poll_seconds}s default)")
    yield
    await monitor.stop()
    db.close()


app = FastAPI(title="RU-Newark Course Sniper", version=__version__, lifespan=lifespan)
_basic = HTTPBasic(auto_error=False)


def require_auth(creds: HTTPBasicCredentials | None = Depends(_basic)) -> None:
    pw = config.settings.dashboard_password
    if not pw:
        return
    if creds is None or not secrets.compare_digest(creds.password.encode(), pw.encode()):
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": 'Basic realm="Course Sniper"'})


def mon() -> Monitor:
    assert monitor is not None
    return monitor


# ---------------------------------------------------------------- models
class WatchIn(BaseModel):
    year: int
    term: int = Field(ge=0, le=9)
    index: str = Field(min_length=1, max_length=5)
    campus: str | None = None


class WatchPatch(BaseModel):
    active: bool


class PrefsIn(BaseModel):
    poll_seconds: int | None = None
    channels: dict[str, bool] | None = None
    email_to: str | None = None
    sms_to: str | None = None
    notify_if_open_on_add: bool | None = None
    notify_on_close: bool | None = None


class TestIn(BaseModel):
    channels: list[str] | None = None


def _watch_out(w: dict) -> dict:
    return {**w, "term_label": term_label(w["year"], w["term"]),
            "webreg_url": webreg_url(w["year"], w["term"], w["section_index"]),
            "soc_url": soc_url(w["year"], w["term"], w["campus"], w["course_string"])}


# ---------------------------------------------------------------- routes
api = Depends(require_auth)


@app.get("/api/health")
async def health():
    return {"ok": True, "version": __version__}


@app.get("/api/meta", dependencies=[api])
async def meta():
    s = config.settings
    return {"terms": available_terms(), "default_term": default_term(),
            "campuses": [{"code": "NK", "label": "Newark"}], "campus": s.campus,
            "configured_channels": s.configured_channels(), "channels": list(CHANNELS),
            "min_poll_seconds": config.MIN_POLL_SECONDS, "version": __version__}


@app.get("/api/search", dependencies=[api])
async def search(q: str = Query(min_length=1, max_length=80), year: int = Query(...), term: int = Query(...),
                 campus: str = Query(None)):
    campus = campus or config.settings.campus
    try:
        results = await mon().client.search(year, term, campus, q)
    except RutgersAPIError as e:
        raise HTTPException(502, f"Rutgers Schedule of Classes unavailable: {e}") from e
    watched = {w["section_index"] for w in db.list_watches() if w["year"] == year and w["term"] == term}
    for c in results:
        for s in c["sections"]:
            s["watched"] = s["index"] in watched
    return {"results": results, "term_label": term_label(year, term)}


@app.get("/api/watches", dependencies=[api])
async def list_watches():
    return [_watch_out(w) for w in db.list_watches()]


@app.post("/api/watches", dependencies=[api], status_code=201)
async def add_watch(body: WatchIn):
    campus = body.campus or config.settings.campus
    idx = body.index.strip()
    if not re.fullmatch(r"\d{1,5}", idx):
        raise HTTPException(422, "Index must be a 5-digit number, e.g. 04624")
    idx = idx.zfill(5)
    if db.find_watch(body.year, body.term, campus, idx):
        raise HTTPException(409, f"Index {idx} is already being monitored for {term_label(body.year, body.term)}")
    try:
        details = await mon().client.find_section(body.year, body.term, campus, idx)
    except RutgersAPIError as e:
        raise HTTPException(502, f"Could not reach Rutgers to verify index {idx}: {e}") from e
    if details is None:
        raise HTTPException(404, f"Index {idx} was not found in the {term_label(body.year, body.term)} "
                                 f"Newark Schedule of Classes")
    w = db.add_watch(body.year, body.term, campus, idx, details)
    db.log_event("info", f"Now monitoring {details['course_string']} sec {details['section_number']} (index {idx})", w["id"])
    try:
        await mon().run_cycle(watch_ids=[w["id"]])  # immediate first check
    except RutgersAPIError:
        pass
    return _watch_out(db.get_watch(w["id"]) or w)


@app.patch("/api/watches/{watch_id}", dependencies=[api])
async def patch_watch(watch_id: int, body: WatchPatch):
    w = db.get_watch(watch_id)
    if not w:
        raise HTTPException(404, "Not found")
    w = db.update_watch(watch_id, active=body.active)
    db.log_event("info", f"{'Resumed' if body.active else 'Paused'} index {w['section_index']}", watch_id)
    if body.active:
        try:
            await mon().run_cycle(watch_ids=[watch_id])
        except RutgersAPIError:
            pass
    return _watch_out(db.get_watch(watch_id))


@app.delete("/api/watches/{watch_id}", dependencies=[api])
async def delete_watch(watch_id: int):
    w = db.get_watch(watch_id)
    if not w or not db.delete_watch(watch_id):
        raise HTTPException(404, "Not found")
    db.log_event("info", f"Stopped monitoring index {w['section_index']}")
    return {"ok": True}


@app.post("/api/check", dependencies=[api])
async def check_now():
    try:
        summary = await mon().run_cycle()
    except RutgersAPIError as e:
        raise HTTPException(502, str(e)) from e
    return {"summary": summary, "watches": [_watch_out(w) for w in db.list_watches()]}


class EmailSetupIn(BaseModel):
    gmail: str = Field(min_length=3, max_length=254)
    app_password: str = Field(min_length=8, max_length=64)


def _env_file() -> Path:
    return config.BASE_DIR.parent / ".env"


def _write_env(updates: dict[str, str]) -> None:
    """Update KEY=value lines in the project's .env (creating it if needed). Never logs values."""
    f = _env_file()
    lines = f.read_text().splitlines() if f.exists() else []
    seen = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in updates and not line.lstrip().startswith("#"):
            lines[i] = f"{key}={updates[key]}"
            seen.add(key)
    lines += [f"{k}={v}" for k, v in updates.items() if k not in seen]
    f.write_text("\n".join(lines) + "\n")
    try:
        f.chmod(0o600)  # readable only by you
    except OSError:
        pass


@app.get("/api/email-setup", dependencies=[api])
async def get_email_setup():
    s = config.settings
    return {"configured": s.configured_channels()["email"], "sender": s.smtp_username or s.smtp_from,
            "host": s.smtp_host}


@app.post("/api/email-setup", dependencies=[api])
async def email_setup(body: EmailSetupIn, request: Request):
    """Lets the user enter a Gmail sender + App Password from the dashboard (stored in .env, not the database)."""
    local = request.client is not None and request.client.host in ("127.0.0.1", "::1", "localhost")
    if not local and not config.settings.dashboard_password:
        raise HTTPException(403, "For safety, set DASHBOARD_PASSWORD before configuring email from a remote browser.")
    gmail = body.gmail.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", gmail):
        raise HTTPException(422, "That doesn't look like an email address.")
    pw = body.app_password.replace(" ", "").strip()
    if not re.fullmatch(r"[A-Za-z]{16}", pw):
        raise HTTPException(422, "A Google App Password is exactly 16 letters (like abcd efgh ijkl mnop).")
    updates = {"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587", "SMTP_USERNAME": gmail,
               "SMTP_PASSWORD": pw, "SMTP_FROM": gmail, "SMTP_USE_SSL": "false"}
    # verify the login works before saving
    import smtplib
    from .notifiers import tls_context
    def check():
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as smtp:
            smtp.starttls(context=tls_context())
            smtp.login(gmail, pw)
    try:
        import asyncio
        await asyncio.to_thread(check)
    except smtplib.SMTPAuthenticationError:
        raise HTTPException(400, "Google rejected that address/App Password. Make sure you copied the 16-letter "
                                 "App Password (not your normal password) for this same Gmail account.")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Couldn't reach Gmail to check the login: {e}")
    _write_env(updates)
    import os
    os.environ.update(updates)
    config.reload_settings()
    prefs = db.get_prefs()
    db.set_prefs({"channels": {**prefs["channels"], "email": True}})
    db.log_event("info", f"Email sender set to {gmail}")
    return {"configured": True, "sender": gmail}


@app.get("/api/preferences", dependencies=[api])
async def get_prefs():
    return {"preferences": db.get_prefs(), "configured_channels": config.settings.configured_channels()}


@app.put("/api/preferences", dependencies=[api])
async def put_prefs(body: PrefsIn):
    upd = {k: v for k, v in body.model_dump().items() if v is not None}
    if "poll_seconds" in upd:
        upd["poll_seconds"] = max(config.MIN_POLL_SECONDS, min(3600, int(upd["poll_seconds"])))
    if "channels" in upd:
        upd["channels"] = {k: bool(v) for k, v in upd["channels"].items() if k in CHANNELS}
    if upd.get("sms_to") and not re.fullmatch(r"\+\d{8,15}", upd["sms_to"].replace(" ", "")):
        raise HTTPException(422, "Phone number must be in E.164 format, e.g. +19735551234")
    if upd.get("email_to") and "@" not in upd["email_to"]:
        raise HTTPException(422, "Invalid email address")
    prefs = db.set_prefs(upd)
    mon().wake()
    return {"preferences": prefs, "configured_channels": config.settings.configured_channels()}


@app.post("/api/notifications/test", dependencies=[api])
async def test_notifications(body: TestIn | None = None):
    prefs = db.get_prefs()
    channels = (body.channels if body and body.channels else [c for c in CHANNELS if prefs["channels"].get(c)])
    if not channels:
        raise HTTPException(400, "No channels enabled. Turn on at least one channel first.")
    alert = Alert(subject="✅ Course Sniper test notification",
                  body="Notifications are configured correctly. You'll get a message like this the moment "
                       "a monitored Rutgers–Newark section opens.",
                  url=webreg_url(**{k: default_term()[k] for k in ("year", "term")}), is_test=True)
    results = await dispatch(alert, channels=channels)
    return {"results": results}


@app.get("/api/events", dependencies=[api])
async def events(after: int = 0, limit: int = 100):
    return db.list_events(limit=min(limit, 500), after_id=after)


@app.get("/api/status", dependencies=[api])
async def status():
    ws = db.list_watches()
    return {**mon().status(), "watch_count": len(ws), "active_count": sum(1 for w in ws if w["active"]),
            "open_count": sum(1 for w in ws if w["status"] == "open")}


@app.get("/api/preview-alert/{watch_id}", dependencies=[api])
async def preview_alert(watch_id: int):
    w = db.get_watch(watch_id)
    if not w:
        raise HTTPException(404, "Not found")
    a = build_alert(w)
    return {"subject": a.subject, "body": a.body, "url": a.url}


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse({"detail": f"Internal error: {exc}"}, status_code=500)


# ---------------------------------------------------------------- frontend
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False, dependencies=[api])
    async def spa(path: str):
        f = FRONTEND_DIST / path
        if path and f.is_file() and FRONTEND_DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(FRONTEND_DIST / "index.html")
else:
    @app.get("/", include_in_schema=False)
    async def no_frontend():
        return JSONResponse({"detail": "Frontend not built. Run: cd frontend && npm install && npm run build. "
                                       "API docs at /docs"})
