"""Notification channels: email (SMTP), Discord webhook, Telegram bot, desktop, Twilio SMS.

Every channel retries transient failures with exponential backoff. Secrets come only from
environment variables (see config.py); recipients/enable flags come from saved preferences.
"""
from __future__ import annotations

import asyncio
import logging
import platform
import shutil
import smtplib
import ssl
import subprocess
from dataclasses import dataclass
from email.message import EmailMessage

import httpx

from . import config, db
from .rutgers import backoff_delay

log = logging.getLogger("sniper.notify")

CHANNELS = ("email", "discord", "telegram", "desktop", "sms")


@dataclass
class Alert:
    subject: str       # short headline
    body: str          # plain text body
    url: str = ""      # WebReg link
    is_test: bool = False


class NotifyError(Exception):
    pass


def tls_context() -> ssl.SSLContext:
    """TLS context using certifi's CA bundle.

    The python.org installer on macOS ships without system CA certificates (until the user runs
    "Install Certificates.command"), which makes Gmail's STARTTLS fail with CERTIFICATE_VERIFY_FAILED.
    certifi is already installed as an httpx dependency, so use it everywhere.
    """
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001
        return ssl.create_default_context()


async def _with_retries(fn, *, attempts: int = 3):
    last: Exception | None = None
    for i in range(1, attempts + 1):
        try:
            return await fn()
        except NotifyError:
            raise  # permanent (bad config, 4xx) — retrying won't help
        except Exception as e:  # noqa: BLE001
            last = e
            if i < attempts:
                await asyncio.sleep(backoff_delay(i, base=1.0, cap=15.0))
    raise NotifyError(str(last))


# ---------------------------------------------------------------- email
def _send_email_sync(to: str, alert: Alert) -> None:
    s = config.settings
    msg = EmailMessage()
    msg["Subject"] = alert.subject
    msg["From"] = s.smtp_from
    msg["To"] = to
    text = alert.body + (f"\n\nRegister on WebReg: {alert.url}\n" if alert.url else "")
    msg.set_content(text)
    link = (f'<p><a href="{alert.url}" style="background:#CC0033;color:#fff;padding:10px 16px;'
            f'border-radius:6px;text-decoration:none;font-weight:bold">Open WebReg</a></p>') if alert.url else ""
    body_html = alert.body.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")
    msg.add_alternative(
        f'<div style="font-family:Arial,sans-serif"><h2 style="color:#CC0033">{alert.subject}</h2>'
        f"<p>{body_html}</p>{link}<p style='color:#666;font-size:12px'>RU-Newark Course Sniper</p></div>",
        subtype="html")
    ctx = tls_context()
    if s.smtp_use_ssl or s.smtp_port == 465:
        with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, context=ctx, timeout=20) as smtp:
            if s.smtp_username:
                smtp.login(s.smtp_username, s.smtp_password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            smtp.ehlo()
            if smtp.has_extn("starttls"):
                smtp.starttls(context=ctx)
                smtp.ehlo()
            if s.smtp_username:
                smtp.login(s.smtp_username, s.smtp_password)
            smtp.send_message(msg)


async def send_email(alert: Alert, prefs: dict) -> str:
    s = config.settings
    to = (prefs.get("email_to") or "").strip()
    if not (s.smtp_host and s.smtp_from):
        raise NotifyError("SMTP_HOST / SMTP_FROM not set in environment")
    if not to:
        raise NotifyError("No email recipient set (Settings → Email address)")

    async def go():
        try:
            await asyncio.to_thread(_send_email_sync, to, alert)
        except smtplib.SMTPAuthenticationError as e:
            raise NotifyError(f"SMTP login failed: {e.smtp_code} {e.smtp_error!r}") from e
    await _with_retries(go)
    return f"sent to {to}"


# ---------------------------------------------------------------- HTTP-based channels
async def _post(client: httpx.AsyncClient, url: str, **kw) -> httpx.Response:
    resp = await client.post(url, **kw)
    if resp.status_code == 429:
        retry = float(resp.headers.get("retry-after", "2") or 2)
        await asyncio.sleep(min(retry, 30))
        raise RuntimeError("rate limited (429)")
    if resp.status_code >= 500:
        raise RuntimeError(f"HTTP {resp.status_code}")
    if resp.status_code >= 400:
        raise NotifyError(f"HTTP {resp.status_code}: {resp.text[:200]}")
    return resp


async def send_discord(alert: Alert, prefs: dict, client: httpx.AsyncClient) -> str:
    url = config.settings.discord_webhook_url
    if not url:
        raise NotifyError("DISCORD_WEBHOOK_URL not set in environment")
    embed = {"title": alert.subject, "description": alert.body, "color": 0xCC0033}
    if alert.url:
        embed["url"] = alert.url
        embed["fields"] = [{"name": "Register", "value": f"[Open WebReg]({alert.url})"}]
    payload = {"username": "RU-N Course Sniper", "content": None if alert.is_test else "@here seat open!",
               "embeds": [embed], "allowed_mentions": {"parse": [] if alert.is_test else ["everyone"]}}
    await _with_retries(lambda: _post(client, url, json=payload))
    return "posted to webhook"


async def send_telegram(alert: Alert, prefs: dict, client: httpx.AsyncClient) -> str:
    s = config.settings
    if not (s.telegram_bot_token and s.telegram_chat_id):
        raise NotifyError("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set in environment")
    url = f"{s.telegram_api_base}/bot{s.telegram_bot_token}/sendMessage"
    payload: dict = {"chat_id": s.telegram_chat_id, "text": f"{alert.subject}\n\n{alert.body}",
                     "disable_web_page_preview": True}
    if alert.url:
        payload["reply_markup"] = {"inline_keyboard": [[{"text": "Open WebReg", "url": alert.url}]]}
    await _with_retries(lambda: _post(client, url, json=payload))
    return f"sent to chat {s.telegram_chat_id}"


async def send_sms(alert: Alert, prefs: dict, client: httpx.AsyncClient) -> str:
    s = config.settings
    to = (prefs.get("sms_to") or "").strip()
    if not (s.twilio_account_sid and s.twilio_auth_token and s.twilio_from_number):
        raise NotifyError("TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN / TWILIO_FROM_NUMBER not set")
    if not to:
        raise NotifyError("No SMS recipient set (Settings → Phone number, E.164 like +19735551234)")
    url = f"{s.twilio_api_base}/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json"
    text = f"{alert.subject}: {alert.body}"[:1200] + (f" {alert.url}" if alert.url else "")
    await _with_retries(lambda: _post(client, url, data={"To": to, "From": s.twilio_from_number, "Body": text},
                                      auth=(s.twilio_account_sid, s.twilio_auth_token)))
    return f"sent to {to}"


# ---------------------------------------------------------------- desktop
def _desktop_sync(alert: Alert) -> str:
    title, msg = alert.subject[:60], alert.body.split("\n")[0][:200]
    system = platform.system()
    # 1) plyer (cross-platform, optional dependency)
    try:
        from plyer import notification  # type: ignore
        notification.notify(title=title, message=msg, app_name="RU Course Sniper", timeout=15)
        return f"plyer ({system})"
    except Exception:  # noqa: BLE001
        pass
    # 2) native fallbacks
    if system == "Darwin" and shutil.which("osascript"):
        esc = lambda x: x.replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
        subprocess.run(["osascript", "-e", f'display notification "{esc(msg)}" with title "{esc(title)}" sound name "Glass"'],
                       check=True, timeout=10)
        return "osascript"
    if system == "Windows":
        ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
              "$t=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
              "$x=$t.GetElementsByTagName('text');$x.Item(0).AppendChild($t.CreateTextNode($env:SN_T))>$null;"
              "$x.Item(1).AppendChild($t.CreateTextNode($env:SN_M))>$null;"
              "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('RU Course Sniper').Show([Windows.UI.Notifications.ToastNotification]::new($t))")
        import os
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, timeout=15,
                       env={**os.environ, "SN_T": title, "SN_M": msg})
        return "powershell toast"
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", title, msg], check=True, timeout=10)
        return "notify-send"
    raise NotifyError("no OS notification mechanism available (headless server?) — browser notifications still work")


async def send_desktop(alert: Alert, prefs: dict) -> str:
    if not config.settings.desktop_notifications:
        raise NotifyError("DESKTOP_NOTIFICATIONS=false")
    try:
        how = await asyncio.to_thread(_desktop_sync, alert)
    except NotifyError:
        raise
    except Exception as e:  # noqa: BLE001
        raise NotifyError(f"desktop notification failed: {e}") from e
    return f"shown via {how} (dashboard tabs also show a browser notification)"


# ---------------------------------------------------------------- dispatcher
async def dispatch(alert: Alert, *, channels: list[str] | None = None, dedupe_key: str | None = None,
                   watch_id: int | None = None, client: httpx.AsyncClient | None = None) -> dict[str, dict]:
    """Send alert on every enabled channel (or the given list). Returns per-channel results.

    If dedupe_key is given, each (dedupe_key, channel) pair is delivered at most once — even
    across restarts — so a section that opens never triggers duplicate messages.
    """
    prefs = db.get_prefs()
    enabled = channels if channels is not None else [c for c in CHANNELS if prefs["channels"].get(c)]
    results: dict[str, dict] = {}
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=20)
    try:
        async def one(ch: str):
            if dedupe_key and not db.claim_notification(dedupe_key, ch):
                results[ch] = {"ok": True, "detail": "already sent (deduplicated)", "skipped": True}
                return
            try:
                if ch == "email":
                    detail = await send_email(alert, prefs)
                elif ch == "discord":
                    detail = await send_discord(alert, prefs, client)
                elif ch == "telegram":
                    detail = await send_telegram(alert, prefs, client)
                elif ch == "sms":
                    detail = await send_sms(alert, prefs, client)
                elif ch == "desktop":
                    detail = await send_desktop(alert, prefs)
                else:
                    raise NotifyError(f"unknown channel {ch}")
                results[ch] = {"ok": True, "detail": detail}
            except Exception as e:  # noqa: BLE001
                results[ch] = {"ok": False, "detail": str(e)}
            if dedupe_key:
                db.record_notification(dedupe_key, ch, results[ch]["ok"], results[ch]["detail"])
            kind = "test" if alert.is_test else ("notify" if results[ch]["ok"] else "notify_error")
            db.log_event(kind, f"[{ch}] {'OK' if results[ch]['ok'] else 'FAILED'}: {results[ch]['detail']}", watch_id)

        await asyncio.gather(*(one(c) for c in enabled))
    finally:
        if own_client:
            await client.aclose()
    return results
