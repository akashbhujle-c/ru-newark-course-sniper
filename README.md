# 🎯 RU-Newark Course Sniper

[![Tests](https://github.com/akashbhujle-c/ru-newark-course-sniper/actions/workflows/tests.yml/badge.svg)](https://github.com/akashbhujle-c/ru-newark-course-sniper/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Tailwind](https://img.shields.io/badge/Tailwind_CSS-4-06B6D4?logo=tailwindcss&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Fly.io](https://img.shields.io/badge/Deployed_on-Fly.io-8B5CF6)
![License: MIT](https://img.shields.io/badge/License-MIT-green)

A full-stack web app that watches **closed Rutgers University–Newark course sections**. When a seat opens, it alerts students by **email, Discord, Telegram, SMS, desktop or browser push**, with a one-click link to WebReg.

It reads Rutgers' live public Schedule of Classes data, runs 24/7 on a ~$2/month cloud server, and has been used to monitor real Spring 2027 sections.

![Dashboard](docs/images/dashboard.png)

---

## Features
- **Live course search** across all ~1,400 Newark courses by name, course code (`21:198:101`), number, or 5-digit index.
- **Multi-section monitoring.** Add, pause, resume or remove sections. Each one shows its status, instructor, schedule and last check time.
- **Closed → open detection** on a configurable interval with a 30-second floor, which matches Rutgers' own data refresh rate.
- **Six notification channels:** SMTP email, Discord webhook, Telegram bot, Twilio SMS, native desktop (macOS/Windows/Linux) and browser notifications with sound. A test button checks each channel's setup.
- **Exactly-once alerts** per opening, per channel, even across restarts. A failed channel is retried without re-sending to the channels that worked.
- **Resilience:** exponential backoff with jitter, `Retry-After` support, ETag revalidation, request coalescing and stale-data fallback.
- **Security:** secrets only in environment variables, optional HTTP Basic auth, and an in-app Gmail App Password setup that verifies the login before saving.
- **Responsive** scarlet/black/white dashboard: a table on desktop, cards on mobile.
- **Two deployment modes:** a one-click local install (macOS LaunchAgent, Windows batch) or a Docker / Fly.io cloud deploy.

<p align="center"><img src="docs/images/mobile.png" width="260" alt="Mobile view"></p>

## Architecture
```
 ┌───────────── React 19 + Tailwind (Vite) ─────────────┐
 │  search · watchlist · notification settings · log     │
 └──────────────────────────┬────────────────────────────┘
                            │ REST (/api/*)
 ┌──────────────────────────▼────────────────────────────┐
 │ FastAPI app                                            │
 │  ├─ rutgers.py   SOC client: cache, ETag, backoff      │──► classes.rutgers.edu/soc/api
 │  ├─ monitor.py   asyncio loop, closed→open detection   │      openSections.json (30 s cache)
 │  ├─ notifiers.py email / Discord / Telegram / SMS / OS │      courses.json      (15 min cache)
 │  └─ db.py        SQLite (WAL): watches, prefs, events, │
 │                  notification_log (dedupe keys)        │──► SMTP · Discord · Telegram · Twilio
 └────────────────────────────────────────────────────────┘
```

### How it works
1. **Data source.** Rutgers' Schedule of Classes site loads two public JSON endpoints. `openSections.json` is a small (~27 KB) list of every open index number in a term. `courses.json` holds full course and section details. I verified both and found their cache headers: 30 s and 15 min.
2. **Efficient polling.** Each cycle makes **one** `openSections.json` request per term, however many sections are watched, and checks membership against that list. Instructor and schedule details come from `courses.json` and are cached for 15 minutes.
3. **Change detection.** Each section's last status is stored in SQLite. Only a `closed → open` transition triggers alerts.
4. **Deduplication.** Every open period gets a unique key (`open:<watch>:<µs timestamp>`). Delivered `(key, channel)` pairs are recorded in a `notification_log` table, which makes alerts idempotent across restarts and retries.
5. **Respectful by design.** It never polls faster than the server's cache lifetime, sends an identifying User-Agent, backs off on errors, never logs in, and never automates registration.

## Tech stack
| Layer | Tools |
|---|---|
| Backend | Python, FastAPI, httpx (async), asyncio, SQLite, smtplib |
| Frontend | React 19, Tailwind CSS 4, Vite |
| Testing | pytest, pytest-asyncio, respx, aiosmtpd. 28 tests run against real captured Rutgers data |
| Deployment | Docker (multi-stage), Fly.io, macOS LaunchAgent, GitHub Actions CI |

## Quick start
```bash
git clone https://github.com/akashbhujle-c/ru-newark-course-sniper.git
cd ru-newark-course-sniper
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
cp .env.example .env                                    # add notification credentials
cd frontend && npm install && npm run build && cd ..
cd backend && python run.py                             # → http://localhost:8000
```
Verify the live Rutgers connection with `python -m app.cli live-test --query computer`.

Beginner-friendly setup (no coding required) is in **[docs/GETTING_STARTED.md](docs/GETTING_STARTED.md)**.

## Documentation
- [Getting started](docs/GETTING_STARTED.md): installing and using it on macOS or Windows
- [Notifications](docs/NOTIFICATIONS.md): Gmail, Discord, Telegram, Twilio and desktop setup
- [Deployment](docs/DEPLOYMENT.md): Fly.io, Docker or an always-on home computer
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Technical details](docs/TECHNICAL.md): API endpoints, algorithm, CLI

## Tests
```bash
pip install -r backend/requirements-dev.txt
cd backend && python -m pytest -q
```
The tests serve **real Newark course data** (captured from the Rutgers API) through a fake SOC server, so seats can be flipped open on demand. They also use mocked Discord, Telegram and Twilio endpoints and a real local SMTP server.

They cover:
- search, and parsing of meeting times
- retries, backoff and `Retry-After`
- closed → open detection
- duplicate prevention across restarts
- partial-channel retry
- outages and paused sections
- input validation and authentication

## Disclaimer
Not affiliated with Rutgers University. Uses only public Schedule of Classes data. Registration is always done by the student in WebReg.

## License
[MIT](LICENSE)
