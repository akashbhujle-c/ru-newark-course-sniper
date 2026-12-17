"""Command-line helpers.

  python -m app.cli live-test            # verify live Rutgers endpoints for Newark
  python -m app.cli live-test --query "computer"   # plus a search
  python -m app.cli test-notify          # send a test notification on every enabled channel
  python -m app.cli test-notify --channel discord
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time

from . import config, db
from .notifiers import CHANNELS, Alert, dispatch
from .rutgers import RutgersClient, default_term, term_label, webreg_url


async def live_test(year: int, term: int, query: str | None, index: str | None) -> int:
    c = RutgersClient()
    campus = config.settings.campus
    print(f"Rutgers SOC base: {config.settings.soc_base_url}  campus={campus}  term={term_label(year, term)}")
    try:
        t0 = time.time()
        open_set = await c.open_sections(year, term, campus)
        print(f"  ✔ openSections.json: {len(open_set)} open index numbers ({time.time() - t0:.1f}s)")
        t0 = time.time()
        courses = await c.courses(year, term, campus)
        n_sec = sum(len(x.get('sections') or []) for x in courses)
        nk_open = sum(1 for x in courses for s in x.get('sections') or [] if s.get('index') in open_set)
        print(f"  ✔ courses.json: {len(courses)} Newark courses, {n_sec} sections, {nk_open} open now "
              f"({time.time() - t0:.1f}s)")
        if query:
            res = await c.search(year, term, campus, query, limit=5)
            print(f"  ✔ search {query!r}: {len(res)} course(s)")
            for r in res:
                print(f"      {r['course_string']}  {r['title'][:40]:40}  {r['open_sections']}/{len(r['sections'])} open")
        if index:
            d = await c.find_section(year, term, campus, index)
            if d:
                print(f"  ✔ index {d['index']}: {d['course_string']} sec {d['section_number']} {d['title']} — "
                      f"{'OPEN' if d['index'] in open_set else 'CLOSED'}; {d['instructors']}")
                print(f"      WebReg: {webreg_url(year, term, d['index'])}")
            else:
                print(f"  ✘ index {index} not found for Newark in {term_label(year, term)}")
        print("Live Rutgers integration OK.")
        return 0
    except Exception as e:  # noqa: BLE001
        print(f"  ✘ FAILED: {e}")
        return 1
    finally:
        await c.aclose()


async def test_notify(channel: str | None) -> int:
    alert = Alert(subject="✅ Course Sniper test notification",
                  body="If you can read this, notifications are configured correctly.",
                  url=webreg_url(default_term()["year"], default_term()["term"]), is_test=True)
    prefs = db.get_prefs()
    chans = [channel] if channel else [c for c in CHANNELS if prefs["channels"].get(c)]
    if not chans:
        print("No channels enabled in preferences; pass --channel NAME"); return 1
    res = await dispatch(alert, channels=chans)
    for ch, r in res.items():
        print(f"  {'✔' if r['ok'] else '✘'} {ch}: {r['detail']}")
    return 0 if all(r["ok"] for r in res.values()) else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    dt = default_term()
    lt = sub.add_parser("live-test")
    lt.add_argument("--year", type=int, default=dt["year"])
    lt.add_argument("--term", type=int, default=dt["term"], help="0=Winter 1=Spring 7=Summer 9=Fall")
    lt.add_argument("--query")
    lt.add_argument("--index")
    tn = sub.add_parser("test-notify")
    tn.add_argument("--channel", choices=CHANNELS)
    a = p.parse_args(argv)
    if a.cmd == "live-test":
        return asyncio.run(live_test(a.year, a.term, a.query, a.index))
    return asyncio.run(test_notify(a.channel))


if __name__ == "__main__":
    sys.exit(main())
