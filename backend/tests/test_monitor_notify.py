import json

import httpx
import pytest
import respx
from aiosmtpd.controller import Controller

from app import config, db
from app.monitor import Monitor
from app.notifiers import Alert, dispatch
from conftest import make_client

WEBHOOK = "https://discord.com/api/webhooks/123/abc"


class Sink:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append(envelope)
        return "250 OK"


@pytest.fixture()
def smtp():
    sink = Sink()
    import socket
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0)); port = so.getsockname()[1]
    ctl = Controller(sink, hostname="127.0.0.1", port=port)
    ctl.start()
    yield ctl, sink
    ctl.stop()


@pytest.fixture()
def channels(env, smtp):
    ctl, _ = smtp
    env.setenv("DISCORD_WEBHOOK_URL", WEBHOOK)
    env.setenv("TELEGRAM_BOT_TOKEN", "123:TEST")
    env.setenv("TELEGRAM_CHAT_ID", "555")
    env.setenv("TWILIO_ACCOUNT_SID", "ACtest")
    env.setenv("TWILIO_AUTH_TOKEN", "secret")
    env.setenv("TWILIO_FROM_NUMBER", "+15550001111")
    env.setenv("SMTP_HOST", "127.0.0.1")
    env.setenv("SMTP_PORT", str(ctl.port))
    env.setenv("SMTP_FROM", "sniper@example.com")
    config.reload_settings()
    db.set_prefs({"channels": {"email": True, "discord": True, "telegram": True, "sms": True, "desktop": False},
                  "email_to": "student@example.com", "sms_to": "+19735551234"})
    with respx.mock(assert_all_called=False) as r:
        routes = {
            "discord": r.post(WEBHOOK).mock(return_value=httpx.Response(204)),
            "telegram": r.post("https://api.telegram.org/bot123:TEST/sendMessage").mock(
                return_value=httpx.Response(200, json={"ok": True})),
            "sms": r.post("https://api.twilio.com/2010-04-01/Accounts/ACtest/Messages.json").mock(
                return_value=httpx.Response(201, json={"sid": "SM1"})),
        }
        yield routes


def _counts(routes, smtp):
    return {k: v.call_count for k, v in routes.items()} | {"email": len(smtp[1].messages)}


@pytest.mark.asyncio
async def test_test_notification_all_channels(channels, smtp):
    res = await dispatch(Alert("✅ test", "hello", "https://sims.rutgers.edu/webreg/", is_test=True))
    assert all(r["ok"] for r in res.values()), res
    assert _counts(channels, smtp) == {"discord": 1, "telegram": 1, "sms": 1, "email": 1}
    body = json.loads(channels["telegram"].calls[0].request.content)
    assert body["chat_id"] == "555" and body["reply_markup"]["inline_keyboard"][0][0]["text"] == "Open WebReg"
    sms = channels["sms"].calls[0].request
    assert b"To=%2B19735551234" in sms.content and sms.headers["authorization"].startswith("Basic ")
    msg = smtp[1].messages[0]
    assert msg.rcpt_tos == ["student@example.com"]


@pytest.mark.asyncio
async def test_closed_to_open_flow_and_dedupe(channels, smtp, fake_soc, no_sleep):
    m = Monitor(make_client(fake_soc))
    w = db.add_watch(2027, 1, "NK", "04624", {})  # 21:198:101 sec 01 — CLOSED in real data
    await m.run_cycle()
    w = db.get_watch(w["id"])
    assert w["status"] == "closed" and w["course_string"] == "21:198:101" and w["instructors"] == "WIDANAARACHCHIL"
    assert w["schedule"][0]["text"].startswith("Mon 1:00PM") and w["last_checked"]
    assert _counts(channels, smtp) == {"discord": 0, "telegram": 0, "sms": 0, "email": 0}

    # seat opens
    fake_soc.set_open("04624", True)
    m.client._cache.clear()
    s = await m.run_cycle()
    assert s["opened"] == 1
    w = db.get_watch(w["id"])
    assert w["status"] == "open" and w["notified_for_open"] and w["last_notified"]
    assert _counts(channels, smtp) == {"discord": 1, "telegram": 1, "sms": 1, "email": 1}
    embed = json.loads(channels["discord"].calls[0].request.content)["embeds"][0]
    assert "21:198:101" in embed["title"] and "indexList=04624" in embed["url"]

    # still open on later polls → no duplicates
    for _ in range(3):
        m.client._cache.clear()
        await m.run_cycle()
    assert _counts(channels, smtp) == {"discord": 1, "telegram": 1, "sms": 1, "email": 1}

    # simulated restart (new Monitor, same DB) → still no duplicate
    m2 = Monitor(make_client(fake_soc))
    await m2.run_cycle()
    assert _counts(channels, smtp)["discord"] == 1

    # closes, then reopens → exactly one new alert
    fake_soc.set_open("04624", False); m2.client._cache.clear(); await m2.run_cycle()
    assert db.get_watch(w["id"])["status"] == "closed"
    fake_soc.set_open("04624", True); m2.client._cache.clear(); await m2.run_cycle()
    assert _counts(channels, smtp) == {"discord": 2, "telegram": 2, "sms": 2, "email": 2}
    kinds = [e["kind"] for e in db.list_events(200)]
    assert kinds.count("opened") == 2 and kinds.count("closed") == 1


@pytest.mark.asyncio
async def test_paused_watch_not_checked(channels, smtp, fake_soc):
    m = Monitor(make_client(fake_soc))
    w = db.add_watch(2027, 1, "NK", "04649", {})
    db.update_watch(w["id"], active=False)
    fake_soc.set_open("04649", True)
    await m.run_cycle()
    assert db.get_watch(w["id"])["status"] == "unknown"
    assert _counts(channels, smtp)["discord"] == 0


@pytest.mark.asyncio
async def test_failed_channel_retried_next_cycle_without_duplicating_others(channels, smtp, fake_soc, no_sleep):
    channels["telegram"].mock(side_effect=[httpx.Response(500)] * 3 + [httpx.Response(200, json={"ok": True})])
    m = Monitor(make_client(fake_soc))
    w = db.add_watch(2027, 1, "NK", "04633", {})
    await m.run_cycle()                      # closed baseline
    fake_soc.set_open("04633", True); m.client._cache.clear()
    await m.run_cycle()                      # telegram fails 3x (internal retries), others ok
    assert db.get_watch(w["id"])["notified_for_open"] is False
    m.client._cache.clear(); await m.run_cycle()   # retry: only telegram re-sent
    c = _counts(channels, smtp)
    assert c["discord"] == 1 and c["email"] == 1 and c["sms"] == 1 and channels["telegram"].call_count == 4
    assert db.get_watch(w["id"])["notified_for_open"] is True


@pytest.mark.asyncio
async def test_rutgers_outage_marks_error_not_status(channels, smtp, fake_soc, no_sleep):
    m = Monitor(make_client(fake_soc))
    w = db.add_watch(2027, 1, "NK", "04624", {})
    await m.run_cycle()
    fake_soc.fail_next = 100
    m.client._cache.clear()
    with pytest.raises(Exception):
        await m.run_cycle()
    w = db.get_watch(w["id"])
    assert w["status"] == "closed" and "failed" in (w["last_error"] or "")
    assert _counts(channels, smtp)["discord"] == 0


@pytest.mark.asyncio
async def test_missing_config_reports_clear_error(env):
    db.set_prefs({"channels": {"discord": True, "desktop": False}})
    res = await dispatch(Alert("t", "b", is_test=True))
    assert res["discord"]["ok"] is False and "DISCORD_WEBHOOK_URL" in res["discord"]["detail"]
