import json
import os
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "courses_nk_spring2027.json").read_text())


class FakeSOC:
    """Mimics classes.rutgers.edu/soc/api using real Newark data captured Dec 2026."""

    def __init__(self):
        self.courses = json.loads(json.dumps(FIXTURE))
        self.open = {s["index"] for c in self.courses for s in c["sections"] if s["openStatus"]}
        self.open |= {"99999"}  # an index on another campus (openSections spans all campuses)
        self.calls = {"openSections.json": 0, "courses.json": 0}
        self.fail_next = 0
        self.fail_status = 503
        self.retry_after = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        self.calls[name] = self.calls.get(name, 0) + 1
        if self.fail_next > 0:
            self.fail_next -= 1
            h = {"Retry-After": str(self.retry_after)} if self.retry_after else {}
            return httpx.Response(self.fail_status, headers=h, text="busy")
        assert request.url.params["campus"] == "NK"
        if name == "openSections.json":
            return httpx.Response(200, json=sorted(self.open), headers={"cache-control": "max-age=30"})
        if name == "courses.json":
            return httpx.Response(200, json=self.courses, headers={"etag": "1"})
        return httpx.Response(404)

    def set_open(self, index: str, is_open: bool):
        (self.open.add if is_open else self.open.discard)(index)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("MONITOR_ENABLED", "false")
    monkeypatch.setenv("DESKTOP_NOTIFICATIONS", "false")
    for k in ("DISCORD_WEBHOOK_URL", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "SMTP_HOST", "TWILIO_ACCOUNT_SID",
              "DASHBOARD_PASSWORD", "EMAIL_TO", "SMS_TO"):
        monkeypatch.delenv(k, raising=False)
    from app import config, db
    db.close()
    config.reload_settings()
    yield monkeypatch
    db.close()


@pytest.fixture()
def fake_soc():
    return FakeSOC()


@pytest.fixture()
def no_sleep(monkeypatch):
    import asyncio
    sleeps = []
    real = asyncio.sleep

    async def fake(d, *a, **k):
        sleeps.append(d)
        await real(0)
    monkeypatch.setattr("app.rutgers.asyncio.sleep", fake)
    monkeypatch.setattr("app.notifiers.asyncio.sleep", fake)
    return sleeps


def make_client(fake: FakeSOC):
    from app.rutgers import RutgersClient
    return RutgersClient(httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)))
