from datetime import date

import pytest

from app import rutgers
from app.rutgers import (available_terms, backoff_delay, default_term, format_meetings, search_courses,
                         webreg_url)
from conftest import FIXTURE, make_client


def test_term_helpers():
    assert default_term(date(2026, 12, 16))["code"] == "12027"
    assert default_term(date(2026, 4, 1))["code"] == "92026"
    codes = [t["code"] for t in available_terms(date(2026, 12, 16))]
    assert "12027" in codes and "92026" in codes and "02027" in codes


def test_webreg_link(env):
    assert webreg_url(2027, 1, "04624") == \
        "https://sims.rutgers.edu/webreg/editSchedule.htm?login=cas&semesterSelection=12027&indexList=04624"


def test_format_meetings_real_data():
    sec = FIXTURE[0]["sections"][0]  # 21:198:101 sec 01, M/Th 1:00-2:20 PM ENG 309
    m = format_meetings(sec["meetingTimes"])
    assert m[0]["text"] == "Mon 1:00PM–2:20PM · ENG 309"
    assert m[1]["day"] == "Thu"
    online = format_meetings(FIXTURE[1]["sections"][0]["meetingTimes"])
    assert online[0]["location"] == "Online" and "ONLINE" in online[0]["text"]
    evening = format_meetings(FIXTURE[0]["sections"][2]["meetingTimes"])
    assert evening[0]["text"].startswith("Mon 6:00PM–9:00PM")


@pytest.mark.parametrize("q,expect", [
    ("04624", "21:198:101"),          # index
    ("21:198:101", "21:198:101"),     # full course string
    ("198:395", "21:198:395"),        # subject:number
    ("395", "21:198:395"),            # course number
    ("full stack", "21:198:395"),     # title words
    ("apple ios", "21:198:107"),
])
def test_search(q, expect):
    res = search_courses(FIXTURE, q, {"04627"}, 10)
    assert res and res[0]["course_string"] == expect


def test_search_index_only_returns_that_section():
    res = search_courses(FIXTURE, "04627", {"04627"}, 10)
    assert len(res) == 1 and [s["index"] for s in res[0]["sections"]] == ["04627"]
    assert res[0]["sections"][0]["is_open"] is True


def test_backoff_bounds():
    for a in range(1, 10):
        d = backoff_delay(a)
        assert 0 < d <= 300
    assert backoff_delay(1, retry_after=42) == 42


@pytest.mark.asyncio
async def test_client_retries_then_succeeds(env, fake_soc, no_sleep):
    fake_soc.fail_next = 2
    c = make_client(fake_soc)
    s = await c.open_sections(2027, 1, "NK")
    assert "04627" in s and fake_soc.calls["openSections.json"] == 3
    assert len(no_sleep) == 2 and no_sleep[1] >= no_sleep[0] * 0.5  # exponential w/ jitter
    await c.aclose()


@pytest.mark.asyncio
async def test_client_honours_retry_after(env, fake_soc, no_sleep):
    fake_soc.fail_next, fake_soc.fail_status, fake_soc.retry_after = 1, 429, 17
    c = make_client(fake_soc)
    await c.open_sections(2027, 1, "NK")
    assert no_sleep == [17]
    await c.aclose()


@pytest.mark.asyncio
async def test_client_caches_and_gives_up(env, fake_soc, no_sleep):
    c = make_client(fake_soc)
    await c.open_sections(2027, 1, "NK")
    await c.open_sections(2027, 1, "NK")
    assert fake_soc.calls["openSections.json"] == 1  # 30 s cache respected
    c2 = make_client(fake_soc)
    fake_soc.fail_next = 100
    with pytest.raises(rutgers.RutgersAPIError):
        await c2.courses(2027, 1, "NK")
    assert c2.consecutive_failures == 1
    await c.aclose(); await c2.aclose()


@pytest.mark.asyncio
async def test_find_section(env, fake_soc):
    c = make_client(fake_soc)
    d = await c.find_section(2027, 1, "NK", "4649")
    assert d["course_string"] == "21:198:395" and d["instructors"] == "CHAKRABARTY" and d["section_number"] == "01"
    assert await c.find_section(2027, 1, "NK", "12345") is None
    await c.aclose()
