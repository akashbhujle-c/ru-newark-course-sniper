# Technical details

## Stack
FastAPI (Python 3.10+) · SQLite · httpx · React 19 + Tailwind CSS 4 (Vite). The prebuilt dashboard lives in `frontend/dist` and is served by FastAPI.

## Rutgers data source (verified 16 Dec 2026)
| Endpoint (public, unauthenticated) | Returns | Server cache |
|---|---|---|
| `GET https://classes.rutgers.edu/soc/api/openSections.json?year=2027&term=1&campus=NK` | Array of every open 5-digit index for that term. It spans all campuses; index numbers are unique per term. About 27 KB gzipped. | `max-age=30` |
| `GET https://classes.rutgers.edu/soc/api/courses.json?year=2027&term=1&campus=NK` | Newark courses with sections, instructors, meeting times and `openStatus`. About 200 KB gzipped. | `max-age=900` |

Term codes: `0` Winter, `1` Spring, `7` Summer, `9` Fall. On 16 Dec 2026, Spring 2027 Newark had 1,366 courses and 2,597 sections.
WebReg deep link: `https://sims.rutgers.edu/webreg/editSchedule.htm?login=cas&semesterSelection=12027&indexList=04624`. Override it with `WEBREG_BASE_URL`.

## Monitor algorithm (`app/monitor.py`)
1. Group active watches by (year, term, campus) and make one `openSections.json` request per group.
2. Set `open = index ∈ openSections`. A change from closed to open logs an `opened` event and dispatches alerts.
3. Section details come from `courses.json`, cached for 15 minutes in the client.
4. Failures back off exponentially with jitter (30 s → 15 min). HTTP 429/503 `Retry-After` is honoured, and stale data is served if the API stays down.
5. The poll floor is 30 s, matching Rutgers' own cache lifetime. Requests use ETag/`If-None-Match`, are coalesced, and send an identifying User-Agent.

## Duplicate prevention
- Every open period gets a key, `open:<watch_id>:<transition timestamp, µs>`.
- `notification_log(dedupe_key, channel)` records successes, so a section that stays open never alerts twice on the same channel, even after a restart.
- A failed channel is retried on later cycles, up to 5 attempts, without re-sending to channels that already succeeded.
- When a section closes and then reopens, it gets a new key and exactly one new alert.

## Security
- Secrets are read only from environment variables (`app/config.py`). They are never stored in SQLite or returned by the API.
- `DASHBOARD_PASSWORD` turns on HTTP Basic auth for the API and dashboard.
- The SQLite database stores watches, preferences (enabled channels and recipients), events and the notification log.

## API
Interactive docs are at `/docs`. Endpoints:
`GET /api/meta`, `GET /api/search?q=&year=&term=`, `GET|POST /api/watches`, `PATCH|DELETE /api/watches/{id}`, `POST /api/check`, `GET|PUT /api/preferences`, `POST /api/notifications/test`, `GET /api/events`, `GET /api/status`, `GET /api/health`.

## Development
```bash
pip install -r backend/requirements-dev.txt
cd backend && python -m pytest -q
cd frontend && npm install && npm run dev    # :5173, proxies /api to :8000
npm run build
```
The tests use real Newark data captured from Rutgers, served by a fake SOC server so seats can be flipped open on demand. They also use local Discord, Telegram and Twilio mocks and a real local SMTP server.

## CLI
```
python -m app.cli live-test [--year 2027 --term 1] [--query computer] [--index 04624]
python -m app.cli test-notify [--channel discord]
```
