"""Client for Rutgers' public Schedule of Classes (SOC) JSON API.

Verified endpoints (Dec 2026; these are what https://classes.rutgers.edu/soc/ itself calls):

  GET {base}/openSections.json?year=2027&term=1&campus=NK
      -> JSON array of 5-digit index strings for every OPEN section in that term.
         ~27 KB gzipped, Cache-Control: max-age=30. Note: the list spans all campuses
         (index numbers are unique within a term), so we only use it as a membership test.
  GET {base}/courses.json?year=2027&term=1&campus=NK
      -> full course + section details (title, instructors, meetingTimes, openStatus).
         ~200 KB gzipped for Newark, Cache-Control: max-age=900.

Term codes: 0 = Winter, 1 = Spring, 7 = Summer, 9 = Fall. "Semester" strings used by the
SOC site and WebReg are f"{term}{year}", e.g. "12027" for Spring 2027.

Politeness: one shared request per term per poll cycle (never one per watched section),
conditional GETs with ETag, a 30 s floor that matches the server's own cache lifetime, and
exponential backoff with jitter on failures (honouring Retry-After on 429/503).
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from . import config

log = logging.getLogger("sniper.rutgers")

TERM_NAMES = {0: "Winter", 1: "Spring", 7: "Summer", 9: "Fall"}
DAY_NAMES = {"M": "Mon", "T": "Tue", "W": "Wed", "H": "Thu", "F": "Fri", "S": "Sat", "U": "Sun"}
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


class RutgersAPIError(Exception):
    pass


def semester_code(year: int, term: int) -> str:
    return f"{term}{year}"


def term_label(year: int, term: int) -> str:
    return f"{TERM_NAMES.get(term, f'Term {term}')} {year}"


def available_terms(today: date | None = None) -> list[dict]:
    """Terms the SOC site normally offers: the current/next Fall-Spring pair, Winter/Summer, and recent ones."""
    today = today or date.today()
    y = today.year
    candidates = []
    for yr in (y - 1, y, y + 1):
        for t in (0, 1, 7, 9):
            candidates.append((yr, t))
    # month in which each term roughly starts; keep terms from ~11 months ago through ~10 months ahead
    start_month = {0: 1, 1: 1, 7: 6, 9: 9}
    out = []
    for yr, t in candidates:
        months_from_now = (yr - y) * 12 + start_month[t] - today.month
        if -11 <= months_from_now <= 10:
            out.append({"year": yr, "term": t, "code": semester_code(yr, t), "label": term_label(yr, t),
                        "months_from_now": months_from_now})
    # most relevant (upcoming) first
    out.sort(key=lambda d: (d["months_from_now"] < -1, abs(d["months_from_now"])))
    for d in out:
        d.pop("months_from_now")
    return out


def default_term(today: date | None = None) -> dict:
    """Registration-relevant term: Spring after mid-Oct, Fall after mid-Mar."""
    today = today or date.today()
    m, y = today.month, today.year
    if m >= 10 or m <= 1:
        yr = y + 1 if m >= 10 else y
        return {"year": yr, "term": 1, "code": semester_code(yr, 1), "label": term_label(yr, 1)}
    if 3 <= m <= 9:
        return {"year": y, "term": 9, "code": semester_code(y, 9), "label": term_label(y, 9)}
    return {"year": y, "term": 1, "code": semester_code(y, 1), "label": term_label(y, 1)}


def webreg_url(year: int, term: int, index: str | None = None) -> str:
    """Deep link that opens WebReg (CAS login) with the semester selected and the index pre-filled.

    The user still logs in and clicks Register themselves; we never automate registration.
    """
    base = config.settings.webreg_base_url
    url = f"{base}?login=cas&semesterSelection={semester_code(year, term)}"
    if index:
        url += f"&indexList={index}"
    return url


def soc_url(year: int, term: int, campus: str, course_string: str = "") -> str:
    subject = course_string.split(":")[1] if course_string.count(":") == 2 else ""
    url = f"https://classes.rutgers.edu/soc/#courses?semester={semester_code(year, term)}&campus={campus}&level=U%2CG"
    if subject:
        url += f"&subject={subject}"
    return url


# ---------------------------------------------------------------- formatting helpers
def _fmt_time(t: str, pm: str) -> str:
    if not t or len(t) < 3:
        return ""
    t = t.zfill(4)
    return f"{int(t[:2])}:{t[2:]}{'PM' if pm == 'P' else 'AM'}"


def format_meetings(meeting_times: list[dict]) -> list[dict]:
    out = []
    for m in meeting_times or []:
        day = m.get("meetingDay") or ""
        start, end = m.get("startTime") or "", m.get("endTime") or ""
        pm = m.get("pmCode") or ""
        # pmCode applies to the start time; compute end AM/PM from military time when present
        end_mil = m.get("endTimeMilitary") or ""
        end_pm = "P" if end_mil and int(end_mil[:2] or 0) >= 12 else ("A" if end_mil else pm)
        mode = (m.get("meetingModeDesc") or "").strip()
        where = " ".join(x for x in [m.get("buildingCode") or "", m.get("roomNumber") or ""] if x).strip()
        online = "ONLINE" in mode.upper() or (not day and not start)
        out.append({
            "day": DAY_NAMES.get(day, day),
            "start": _fmt_time(start, pm),
            "end": _fmt_time(end, end_pm),
            "location": where or ("Online" if online else ""),
            "campus": (m.get("campusName") or "").title(),
            "mode": mode,
            "text": (f"{DAY_NAMES.get(day, day)} {_fmt_time(start, pm)}–{_fmt_time(end, end_pm)}".strip()
                     if day and start else ("Asynchronous / by arrangement" if online else "TBA"))
                    + (f" · {where}" if where else "") + (f" ({mode})" if mode and mode not in {"LEC"} else ""),
        })
    return out


def section_details(course: dict, section: dict) -> dict:
    instr = section.get("instructorsText") or "; ".join(i.get("name", "") for i in section.get("instructors") or [])
    return {
        "course_string": course.get("courseString", ""),
        "course_number": course.get("courseNumber", ""),
        "subject": course.get("subject", ""),
        "subject_description": course.get("subjectDescription", ""),
        "title": (course.get("expandedTitle") or course.get("title") or "").strip(),
        "short_title": course.get("title", ""),
        "credits": course.get("credits", ""),
        "section_number": section.get("number", ""),
        "index": section.get("index", ""),
        "instructors": instr or "TBA",
        "schedule": format_meetings(section.get("meetingTimes") or []),
        "open_flag": bool(section.get("openStatus")),
        "comments": section.get("commentsText", ""),
    }


@dataclass
class _CacheEntry:
    fetched_at: float
    etag: str | None
    data: Any


class RutgersClient:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client
        self._cache: dict[str, _CacheEntry] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self.last_request_at: float | None = None
        self.last_error: str | None = None
        self.consecutive_failures = 0

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            s = config.settings
            self._client = httpx.AsyncClient(
                timeout=s.request_timeout,
                headers={"User-Agent": s.user_agent, "Accept": "application/json"},
                follow_redirects=True,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _get_json(self, path: str, params: dict, ttl: float) -> Any:
        """GET with caching (ttl seconds), ETag revalidation, retries and exponential backoff."""
        s = config.settings
        key = f"{path}?{sorted(params.items())}"
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:  # coalesce concurrent identical requests
            entry = self._cache.get(key)
            if entry and time.monotonic() - entry.fetched_at < ttl:
                return entry.data
            client = await self._http()
            url = f"{s.soc_base_url}/{path}"
            headers = {"If-None-Match": entry.etag} if entry and entry.etag else {}
            attempt = 0
            while True:
                attempt += 1
                try:
                    self.last_request_at = time.time()
                    resp = await client.get(url, params=params, headers=headers)
                    if resp.status_code == 304 and entry:
                        entry.fetched_at = time.monotonic()
                        self._ok()
                        return entry.data
                    if resp.status_code in RETRYABLE_STATUS:
                        raise _Retryable(f"HTTP {resp.status_code}", _retry_after(resp))
                    if resp.status_code >= 400:
                        raise RutgersAPIError(f"HTTP {resp.status_code} from {path}")
                    try:
                        data = resp.json()
                    except ValueError as e:  # HTML error page, maintenance page, truncated body ...
                        raise _Retryable(f"invalid JSON from {path}: {e}", None) from e
                    self._cache[key] = _CacheEntry(time.monotonic(), resp.headers.get("etag"), data)
                    self._ok()
                    return data
                except (httpx.TransportError, _Retryable) as e:
                    retry_after = getattr(e, "retry_after", None)
                    if attempt > s.max_retries:
                        self._fail(f"{path}: {e}")
                        if entry is not None:  # serve stale data rather than nothing
                            log.warning("serving stale %s after %d failed attempts", path, attempt)
                            return entry.data
                        raise RutgersAPIError(f"{path} failed after {attempt} attempts: {e}") from e
                    delay = backoff_delay(attempt, retry_after)
                    log.warning("Rutgers %s attempt %d failed (%s); retrying in %.1fs", path, attempt, e, delay)
                    await asyncio.sleep(delay)
                except RutgersAPIError as e:
                    self._fail(str(e))
                    raise

    def _ok(self) -> None:
        self.consecutive_failures = 0
        self.last_error = None

    def _fail(self, msg: str) -> None:
        self.consecutive_failures += 1
        self.last_error = msg

    # ------------------------------------------------------------ public API
    async def open_sections(self, year: int, term: int, campus: str, max_age: float = 30) -> set[str]:
        data = await self._get_json("openSections.json", {"year": year, "term": term, "campus": campus},
                                    ttl=max(config.MIN_POLL_SECONDS - 1, max_age))
        if not isinstance(data, list):
            raise RutgersAPIError("openSections.json did not return a list")
        return {str(x) for x in data}

    async def courses(self, year: int, term: int, campus: str, max_age: float | None = None) -> list[dict]:
        ttl = config.settings.course_detail_ttl if max_age is None else max_age
        data = await self._get_json("courses.json", {"year": year, "term": term, "campus": campus}, ttl=ttl)
        if not isinstance(data, list):
            raise RutgersAPIError("courses.json did not return a list")
        return data

    async def find_section(self, year: int, term: int, campus: str, index: str) -> dict | None:
        index = index.strip().zfill(5)
        for c in await self.courses(year, term, campus):
            for s in c.get("sections") or []:
                if s.get("index") == index:
                    return section_details(c, s)
        return None

    async def search(self, year: int, term: int, campus: str, query: str, limit: int = 25) -> list[dict]:
        courses = await self.courses(year, term, campus)
        try:
            open_set = await self.open_sections(year, term, campus)
        except RutgersAPIError:
            open_set = None
        return search_courses(courses, query, open_set, limit)


class _Retryable(Exception):
    def __init__(self, msg: str, retry_after: float | None):
        super().__init__(msg)
        self.retry_after = retry_after


def _retry_after(resp: httpx.Response) -> float | None:
    v = resp.headers.get("retry-after")
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        return None


def backoff_delay(attempt: int, retry_after: float | None = None, base: float = 2.0, cap: float = 300.0) -> float:
    """Exponential backoff with full jitter: base * 2^(attempt-1), capped, randomised to [50%, 100%]."""
    if retry_after is not None:
        return min(cap, max(retry_after, 1.0))
    raw = min(cap, base * (2 ** (attempt - 1)))
    return raw * random.uniform(0.5, 1.0)


def _norm(s: str) -> str:
    return " ".join("".join(ch if ch.isalnum() else " " for ch in s.lower()).split())


def search_courses(courses: list[dict], query: str, open_set: set[str] | None, limit: int = 25) -> list[dict]:
    """Match by 5-digit index, course string (21:198:101 / 198:101), course number (101) or title words."""
    q = query.strip()
    if not q:
        return []
    qn = _norm(q)
    digits = q.replace(":", "").replace(" ", "")
    results: list[tuple[int, dict]] = []
    for c in courses:
        cs = c.get("courseString", "")
        parts = cs.split(":")
        subj_num = ":".join(parts[1:]) if len(parts) == 3 else cs
        title = f"{c.get('title', '')} {c.get('expandedTitle', '')}"
        score = 0
        matched_sections = None
        if q.isdigit() and len(q) == 5:
            matched_sections = [s for s in c.get("sections") or [] if s.get("index") == q]
            if matched_sections:
                score = 100
        if not score:
            if q == cs or q == subj_num or digits == cs.replace(":", "") or digits == subj_num.replace(":", ""):
                score = 90
            elif q.isdigit() and len(q) == 3 and c.get("courseNumber") == q:
                score = 60
            elif q.isdigit() and len(q) == 3 and c.get("subject") == q:
                score = 40
            else:
                words = qn.split()
                hay = _norm(f"{title} {c.get('subjectDescription', '')} {cs}")
                if words and all(w in hay for w in words):
                    score = 50 if _norm(c.get("expandedTitle") or c.get("title") or "").startswith(qn) else 30
        if not score:
            continue
        sections = []
        for s in (matched_sections if matched_sections is not None else c.get("sections") or []):
            d = section_details(c, s)
            d["is_open"] = (s.get("index") in open_set) if open_set is not None else bool(s.get("openStatus"))
            sections.append(d)
        sections.sort(key=lambda d: d["section_number"])
        results.append((score, {
            "course_string": cs,
            "course_number": c.get("courseNumber", ""),
            "subject": c.get("subject", ""),
            "subject_description": c.get("subjectDescription", ""),
            "title": (c.get("expandedTitle") or c.get("title") or "").strip(),
            "credits": c.get("credits", ""),
            "open_sections": sum(1 for s in sections if s["is_open"]),
            "sections": sections,
        }))
    results.sort(key=lambda x: (-x[0], x[1]["course_string"]))
    return [r for _, r in results[:limit]]
