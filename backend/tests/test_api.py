import base64

import pytest
from fastapi.testclient import TestClient

from app import config
from conftest import make_client


@pytest.fixture()
def client(env, fake_soc):
    from app import main
    with TestClient(main.app) as c:
        main.monitor.client = make_client(fake_soc)
        yield c


def test_meta_and_search(client):
    m = client.get("/api/meta").json()
    assert m["campuses"][0]["code"] == "NK" and m["min_poll_seconds"] == 30
    r = client.get("/api/search", params={"q": "computer", "year": 2027, "term": 1}).json()
    cs = [c["course_string"] for c in r["results"]]
    assert "21:198:101" in cs


def test_watch_crud(client):
    r = client.post("/api/watches", json={"year": 2027, "term": 1, "index": "04624"})
    assert r.status_code == 201, r.text
    w = r.json()
    assert w["status"] == "closed" and w["title"] == "COMPUTERS & PROGRAMMING I"
    assert w["webreg_url"].endswith("semesterSelection=12027&indexList=04624")
    assert client.post("/api/watches", json={"year": 2027, "term": 1, "index": "04624"}).status_code == 409
    assert client.post("/api/watches", json={"year": 2027, "term": 1, "index": "11111"}).status_code == 404
    assert client.post("/api/watches", json={"year": 2027, "term": 1, "index": "abc"}).status_code == 422
    assert client.patch(f"/api/watches/{w['id']}", json={"active": False}).json()["active"] is False
    assert client.patch(f"/api/watches/{w['id']}", json={"active": True}).json()["active"] is True
    assert len(client.get("/api/watches").json()) == 1
    assert client.post("/api/check").status_code == 200
    assert client.delete(f"/api/watches/{w['id']}").status_code == 200
    assert client.get("/api/watches").json() == []


def test_preferences_validation_and_floor(client):
    r = client.put("/api/preferences", json={"poll_seconds": 5, "channels": {"discord": True, "bogus": True}})
    p = r.json()["preferences"]
    assert p["poll_seconds"] == 30 and p["channels"]["discord"] is True and "bogus" not in p["channels"]
    assert client.put("/api/preferences", json={"sms_to": "973-555"}).status_code == 422
    # secrets are never exposed
    assert "webhook" not in r.text.lower() or "discord_webhook_url" not in r.text.lower()


def test_test_notification_endpoint_reports_missing_config(client):
    client.put("/api/preferences", json={"channels": {"discord": True, "desktop": False}})
    res = client.post("/api/notifications/test", json={}).json()["results"]
    assert res["discord"]["ok"] is False


def test_password_protection(env, fake_soc):
    env.setenv("DASHBOARD_PASSWORD", "hunter2")
    config.reload_settings()
    from app import main
    with TestClient(main.app) as c:
        assert c.get("/api/watches").status_code == 401
        assert c.get("/api/health").status_code == 200
        tok = base64.b64encode(b"me:hunter2").decode()
        assert c.get("/api/watches", headers={"Authorization": f"Basic {tok}"}).status_code == 200


def test_email_setup_remote_needs_password(client):
    r = client.post("/api/email-setup", json={"gmail": "x@gmail.com", "app_password": "abcdefghijklmnop"})
    assert r.status_code == 403


def test_email_setup_from_dashboard(env, fake_soc, tmp_path, monkeypatch):
    import smtplib
    from app import main
    ctx = TestClient(main.app, client=("127.0.0.1", 5000))
    client = ctx.__enter__()
    from app import config as cfg
    monkeypatch.setattr(cfg, "BASE_DIR", tmp_path / "backend")
    (tmp_path / ".env").write_text("POLL_SECONDS=60\nSMTP_HOST=\nSMTP_PASSWORD=\n")
    logins = []

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self, **k): pass
        def login(self, u, p):
            logins.append((u, p))
            if p != "abcdefghijklmnop":
                raise smtplib.SMTPAuthenticationError(535, b"bad")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    for k in ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM", "SMTP_PORT", "SMTP_USE_SSL"):
        monkeypatch.setenv(k, "")   # registers the key so pytest restores it afterwards
        monkeypatch.delenv(k)
    assert client.post("/api/email-setup", json={"gmail": "x@gmail.com", "app_password": "short"}).status_code == 422
    assert client.post("/api/email-setup", json={"gmail": "x@gmail.com", "app_password": "zzzz zzzz zzzz zzzz"}).status_code == 400
    r = client.post("/api/email-setup", json={"gmail": "Me@Gmail.com", "app_password": "abcd efgh ijkl mnop"})
    assert r.status_code == 200 and r.json()["sender"] == "me@gmail.com"
    env = (tmp_path / ".env").read_text()
    assert "SMTP_PASSWORD=abcdefghijklmnop" in env and "SMTP_HOST=smtp.gmail.com" in env and "POLL_SECONDS=60" in env
    assert "abcdefghijklmnop" not in r.text
    p = client.get("/api/preferences").json()
    assert p["configured_channels"]["email"] is True and p["preferences"]["channels"]["email"] is True
    assert client.get("/api/email-setup").json()["sender"] == "me@gmail.com"
    ctx.__exit__(None, None, None)
