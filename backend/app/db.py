"""SQLite persistence for watched sections, notification preferences and an event log."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_conn_path: str | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS watches (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    year            INTEGER NOT NULL,
    term            INTEGER NOT NULL,
    campus          TEXT    NOT NULL DEFAULT 'NK',
    section_index   TEXT    NOT NULL,
    course_string   TEXT    NOT NULL DEFAULT '',
    course_number   TEXT    NOT NULL DEFAULT '',
    subject         TEXT    NOT NULL DEFAULT '',
    title           TEXT    NOT NULL DEFAULT '',
    section_number  TEXT    NOT NULL DEFAULT '',
    instructors     TEXT    NOT NULL DEFAULT '',
    schedule        TEXT    NOT NULL DEFAULT '[]',
    credits         TEXT    NOT NULL DEFAULT '',
    status          TEXT    NOT NULL DEFAULT 'unknown',   -- open | closed | unknown | not_found
    active          INTEGER NOT NULL DEFAULT 1,           -- 1 = monitoring, 0 = paused
    last_checked    TEXT,
    last_changed    TEXT,
    last_notified   TEXT,
    notified_for_open INTEGER NOT NULL DEFAULT 0,         -- dedupe flag for the current open period
    last_error      TEXT,
    created_at      TEXT    NOT NULL,
    UNIQUE(year, term, campus, section_index)
);

CREATE TABLE IF NOT EXISTS preferences (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    watch_id   INTEGER,
    kind       TEXT NOT NULL,       -- opened | closed | notify | notify_error | error | info | test
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notification_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    dedupe_key  TEXT NOT NULL,
    channel     TEXT NOT NULL,
    ok          INTEGER NOT NULL,
    detail      TEXT,
    created_at  TEXT NOT NULL,
    UNIQUE(dedupe_key, channel)
);
"""

DEFAULT_PREFS: dict[str, Any] = {
    "poll_seconds": None,  # falls back to config.settings.default_poll_seconds
    "channels": {"email": False, "discord": False, "telegram": False, "desktop": True, "sms": False},
    "email_to": "",
    "sms_to": "",
    "notify_if_open_on_add": True,
    "notify_on_close": False,
}


def now_iso(precise: bool = False) -> str:
    d = datetime.now(timezone.utc)
    return d.isoformat() if precise else d.replace(microsecond=0).isoformat()


def get_conn() -> sqlite3.Connection:
    global _conn, _conn_path
    path = config.settings.database_path
    with _lock:
        if _conn is None or _conn_path != path:
            if path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA journal_mode=WAL")
            _conn.execute("PRAGMA busy_timeout=5000")
            _conn.executescript(SCHEMA)
            _conn_path = path
        return _conn


def close() -> None:
    global _conn, _conn_path
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn = None
        _conn_path = None


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    if "schedule" in d:
        try:
            d["schedule"] = json.loads(d["schedule"] or "[]")
        except json.JSONDecodeError:
            d["schedule"] = []
    if "active" in d:
        d["active"] = bool(d["active"])
    if "notified_for_open" in d:
        d["notified_for_open"] = bool(d["notified_for_open"])
    return d


# ---------------------------------------------------------------- watches
def list_watches(active_only: bool = False) -> list[dict]:
    q = "SELECT * FROM watches"
    if active_only:
        q += " WHERE active = 1"
    q += " ORDER BY created_at DESC, id DESC"
    with _lock:
        return [_row(r) for r in get_conn().execute(q).fetchall()]


def get_watch(watch_id: int) -> dict | None:
    with _lock:
        return _row(get_conn().execute("SELECT * FROM watches WHERE id = ?", (watch_id,)).fetchone())


def find_watch(year: int, term: int, campus: str, index: str) -> dict | None:
    with _lock:
        return _row(get_conn().execute(
            "SELECT * FROM watches WHERE year=? AND term=? AND campus=? AND section_index=?",
            (year, term, campus, index)).fetchone())


def add_watch(year: int, term: int, campus: str, index: str, details: dict | None = None) -> dict:
    details = details or {}
    with _lock:
        conn = get_conn()
        conn.execute(
            """INSERT INTO watches (year, term, campus, section_index, course_string, course_number, subject,
                   title, section_number, instructors, schedule, credits, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (year, term, campus, index,
             details.get("course_string", ""), details.get("course_number", ""), details.get("subject", ""),
             details.get("title", ""), details.get("section_number", ""), details.get("instructors", ""),
             json.dumps(details.get("schedule", [])), str(details.get("credits", "") or ""), now_iso()))
        return find_watch(year, term, campus, index)  # type: ignore[return-value]


def update_watch(watch_id: int, **fields: Any) -> dict | None:
    if not fields:
        return get_watch(watch_id)
    if "schedule" in fields and not isinstance(fields["schedule"], str):
        fields["schedule"] = json.dumps(fields["schedule"])
    for b in ("active", "notified_for_open"):
        if b in fields:
            fields[b] = 1 if fields[b] else 0
    cols = ", ".join(f"{k} = ?" for k in fields)
    with _lock:
        get_conn().execute(f"UPDATE watches SET {cols} WHERE id = ?", (*fields.values(), watch_id))
    return get_watch(watch_id)


def delete_watch(watch_id: int) -> bool:
    with _lock:
        cur = get_conn().execute("DELETE FROM watches WHERE id = ?", (watch_id,))
        return cur.rowcount > 0


# ---------------------------------------------------------------- preferences
def get_prefs() -> dict:
    prefs = json.loads(json.dumps(DEFAULT_PREFS))
    with _lock:
        for r in get_conn().execute("SELECT key, value FROM preferences").fetchall():
            try:
                prefs[r["key"]] = json.loads(r["value"])
            except json.JSONDecodeError:
                pass
    # merge channels so new channels get defaults
    ch = dict(DEFAULT_PREFS["channels"])
    ch.update(prefs.get("channels") or {})
    prefs["channels"] = ch
    if not prefs.get("email_to"):
        prefs["email_to"] = config.settings.email_to_default
    if not prefs.get("sms_to"):
        prefs["sms_to"] = config.settings.sms_to_default
    return prefs


def set_prefs(updates: dict) -> dict:
    with _lock:
        conn = get_conn()
        for k, v in updates.items():
            if k not in DEFAULT_PREFS:
                continue
            conn.execute("INSERT INTO preferences(key, value) VALUES(?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, json.dumps(v)))
    return get_prefs()


# ---------------------------------------------------------------- events / dedupe
def log_event(kind: str, message: str, watch_id: int | None = None) -> None:
    with _lock:
        conn = get_conn()
        conn.execute("INSERT INTO events(watch_id, kind, message, created_at) VALUES (?,?,?,?)",
                     (watch_id, kind, message, now_iso()))
        # keep the log bounded
        conn.execute("DELETE FROM events WHERE id NOT IN (SELECT id FROM events ORDER BY id DESC LIMIT 1000)")


def list_events(limit: int = 100, after_id: int = 0) -> list[dict]:
    with _lock:
        rows = get_conn().execute(
            "SELECT * FROM events WHERE id > ? ORDER BY id DESC LIMIT ?", (after_id, limit)).fetchall()
        return [dict(r) for r in rows]


def claim_notification(dedupe_key: str, channel: str) -> bool:
    """Atomically reserve (dedupe_key, channel). Returns False if already sent successfully."""
    with _lock:
        conn = get_conn()
        row = conn.execute("SELECT ok FROM notification_log WHERE dedupe_key=? AND channel=?",
                           (dedupe_key, channel)).fetchone()
        if row is not None and row["ok"]:
            return False
        conn.execute("INSERT INTO notification_log(dedupe_key, channel, ok, detail, created_at) VALUES (?,?,0,'pending',?) "
                     "ON CONFLICT(dedupe_key, channel) DO UPDATE SET detail='pending'",
                     (dedupe_key, channel, now_iso()))
        return True


def record_notification(dedupe_key: str, channel: str, ok: bool, detail: str = "") -> None:
    with _lock:
        get_conn().execute("UPDATE notification_log SET ok=?, detail=?, created_at=? WHERE dedupe_key=? AND channel=?",
                           (1 if ok else 0, detail[:500], now_iso(), dedupe_key, channel))
