"""Background monitor: polls Rutgers once per term per cycle and alerts on closed → open."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict

from . import config, db
from .notifiers import Alert, dispatch
from .rutgers import RutgersAPIError, RutgersClient, backoff_delay, term_label, webreg_url

log = logging.getLogger("sniper.monitor")

MAX_NOTIFY_ATTEMPTS = 5  # per open-period, for channels that failed


def poll_interval() -> int:
    p = db.get_prefs().get("poll_seconds") or config.settings.default_poll_seconds
    return max(config.MIN_POLL_SECONDS, int(p))


def build_alert(w: dict, already_open: bool = False) -> Alert:
    sched = "; ".join(m.get("text", "") for m in w.get("schedule") or []) or "TBA"
    head = "is OPEN" if already_open else "just OPENED"
    subject = f"🎯 {w['course_string'] or 'Index ' + w['section_index']} sec {w['section_number'] or '?'} {head}"
    body = (f"{w['title'] or 'Course'}\n"
            f"Index {w['section_index']} · Section {w['section_number'] or '?'} · {term_label(w['year'], w['term'])} · Newark\n"
            f"Instructor: {w['instructors'] or 'TBA'}\n"
            f"Schedule: {sched}\n"
            f"Register now — seats go fast. Course Sniper never registers for you.")
    return Alert(subject=subject, body=body, url=webreg_url(w["year"], w["term"], w["section_index"]))


class Monitor:
    def __init__(self, client: RutgersClient | None = None):
        self.client = client or RutgersClient()
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self.running = False
        self.last_cycle_at: float | None = None
        self.next_cycle_at: float | None = None
        self.last_cycle_error: str | None = None
        self.cycles = 0
        self._notify_attempts: dict[int, int] = defaultdict(int)
        self._cycle_lock = asyncio.Lock()

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._task is None or self._task.done():
            self.running = True
            self._task = asyncio.create_task(self._loop(), name="sniper-monitor")

    async def stop(self) -> None:
        self.running = False
        self._wake.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        await self.client.aclose()

    def wake(self) -> None:
        """Run a cycle now (e.g. after adding a section)."""
        self._wake.set()

    async def _loop(self) -> None:
        failures = 0
        while self.running:
            try:
                await self.run_cycle()
                failures = 0
                delay = poll_interval()
            except Exception as e:  # noqa: BLE001 — never let the loop die
                failures += 1
                self.last_cycle_error = str(e)
                delay = max(poll_interval(), backoff_delay(failures, base=30, cap=900))
                log.exception("monitor cycle failed (%d in a row); next try in %.0fs", failures, delay)
                db.log_event("error", f"Check failed ({failures} in a row): {e}. Backing off {delay:.0f}s.")
            self.next_cycle_at = time.time() + delay
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass

    # ------------------------------------------------------------ one cycle
    async def run_cycle(self, watch_ids: list[int] | None = None) -> dict:
        async with self._cycle_lock:
            watches = db.list_watches(active_only=True)
            if watch_ids is not None:
                watches = [w for w in watches if w["id"] in watch_ids]
            by_term: dict[tuple, list[dict]] = defaultdict(list)
            for w in watches:
                by_term[(w["year"], w["term"], w["campus"])].append(w)

            summary = {"checked": 0, "opened": 0, "errors": 0}
            errors: list[str] = []
            for (year, term, campus), group in by_term.items():
                try:
                    open_set = await self.client.open_sections(year, term, campus)
                except RutgersAPIError as e:
                    summary["errors"] += len(group)
                    errors.append(str(e))
                    for w in group:
                        db.update_watch(w["id"], last_error=str(e)[:300])
                    continue
                details_by_index = await self._maybe_refresh_details(year, term, campus, group)
                for w in group:
                    summary["checked"] += 1
                    if await self._evaluate(w, open_set, details_by_index):
                        summary["opened"] += 1
            self.cycles += 1
            self.last_cycle_at = time.time()
            self.last_cycle_error = "; ".join(errors) or None
            if errors and summary["checked"] == 0:
                raise RutgersAPIError(self.last_cycle_error or "all checks failed")
            return summary

    async def _maybe_refresh_details(self, year, term, campus, group) -> dict[str, dict] | None:
        """courses.json is cached ~15 min by the client, so this is cheap after the first call."""
        need = any(not w["course_string"] or w["status"] in ("unknown", "not_found") for w in group)
        try:
            courses = await self.client.courses(year, term, campus)
        except RutgersAPIError as e:
            if need:
                log.warning("course details unavailable: %s", e)
            return None
        out = {}
        from .rutgers import section_details
        for c in courses:
            for s in c.get("sections") or []:
                out[s.get("index")] = section_details(c, s)
        return out

    async def _evaluate(self, w: dict, open_set: set[str], details_by_index: dict | None) -> bool:
        now = db.now_iso()
        is_open = w["section_index"] in open_set
        updates: dict = {"last_checked": now, "last_error": None}
        d = details_by_index.get(w["section_index"]) if details_by_index is not None else None
        if d:
            updates.update(course_string=d["course_string"], course_number=d["course_number"], subject=d["subject"],
                           title=d["title"], section_number=d["section_number"], instructors=d["instructors"],
                           schedule=d["schedule"], credits=str(d["credits"] or ""))
        elif details_by_index is not None and not is_open:
            # Not in the Newark course list and not open anywhere: likely a typo or cancelled section.
            updates["status"] = "not_found"
            if w["status"] != "not_found":
                db.log_event("error", f"Index {w['section_index']} not found in {term_label(w['year'], w['term'])} "
                                      f"Newark listings (cancelled or wrong index?)", w["id"])
            db.update_watch(w["id"], **updates)
            return False

        prev = w["status"]
        new = "open" if is_open else "closed"
        updates["status"] = new
        opened_now = False
        prefs = db.get_prefs()

        if new == "open":
            first_seen = prev in ("unknown", "not_found")
            if prev != "open":
                updates["last_changed"] = db.now_iso(precise=True)
                updates["notified_for_open"] = False
                self._notify_attempts.pop(w["id"], None)
                if not first_seen:
                    opened_now = True
                    db.log_event("opened", f"{w['course_string'] or w['section_index']} sec {w['section_number']} "
                                           f"(index {w['section_index']}) OPENED", w["id"])
            w2 = db.update_watch(w["id"], **updates) or w
            should_notify = (not w2["notified_for_open"]) and (not first_seen or prefs.get("notify_if_open_on_add", True)
                                                              or self._notify_attempts.get(w["id"], 0) > 0)
            if should_notify and self._notify_attempts[w["id"]] < MAX_NOTIFY_ATTEMPTS:
                self._notify_attempts[w["id"]] += 1
                key = f"open:{w['id']}:{w2['last_changed'] or now}"
                results = await dispatch(build_alert(w2, already_open=first_seen), dedupe_key=key, watch_id=w["id"])
                all_done = all(r["ok"] for r in results.values())
                if all_done or self._notify_attempts[w["id"]] >= MAX_NOTIFY_ATTEMPTS:
                    db.update_watch(w["id"], notified_for_open=True, last_notified=db.now_iso())
                    if not results:
                        db.log_event("error", "Section is open but no notification channels are enabled", w["id"])
        else:
            if prev == "open":
                updates["last_changed"] = db.now_iso(precise=True)
                updates["notified_for_open"] = False
                self._notify_attempts.pop(w["id"], None)
                db.log_event("closed", f"{w['course_string'] or w['section_index']} sec {w['section_number']} "
                                       f"(index {w['section_index']}) closed again", w["id"])
                if prefs.get("notify_on_close"):
                    a = build_alert({**w, **updates})
                    a.subject = a.subject.replace("just OPENED", "CLOSED again")
                    await dispatch(a, dedupe_key=f"close:{w['id']}:{now}", watch_id=w["id"])
            db.update_watch(w["id"], **updates)
        return opened_now

    def status(self) -> dict:
        c = self.client
        return {
            "running": self.running and self._task is not None and not self._task.done(),
            "cycles": self.cycles,
            "last_cycle_at": self.last_cycle_at,
            "next_cycle_at": self.next_cycle_at,
            "last_cycle_error": self.last_cycle_error,
            "poll_seconds": poll_interval(),
            "min_poll_seconds": config.MIN_POLL_SECONDS,
            "rutgers_last_request_at": c.last_request_at,
            "rutgers_last_error": c.last_error,
            "rutgers_consecutive_failures": c.consecutive_failures,
        }
