"""Configuration loaded from environment variables (and an optional .env file).

Secrets (SMTP password, Discord webhook, Telegram token, Twilio auth token) are
ONLY read from the environment and are never stored in SQLite or returned by the API.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")  # repo root .env also works


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


# Rutgers publishes openSections.json with Cache-Control: max-age=30, so polling
# more often than every 30 s cannot produce fresher data. We enforce that floor.
MIN_POLL_SECONDS = 30


@dataclass
class Settings:
    # Rutgers Schedule of Classes (public, unauthenticated JSON used by classes.rutgers.edu)
    soc_base_url: str = field(default_factory=lambda: os.getenv("SOC_BASE_URL", "https://classes.rutgers.edu/soc/api").rstrip("/"))
    campus: str = field(default_factory=lambda: os.getenv("CAMPUS", "NK"))
    webreg_base_url: str = field(default_factory=lambda: os.getenv("WEBREG_BASE_URL", "https://sims.rutgers.edu/webreg/editSchedule.htm"))
    user_agent: str = field(default_factory=lambda: os.getenv("USER_AGENT", "RUN-CourseSniper/1.0 (personal seat monitor)"))
    request_timeout: int = field(default_factory=lambda: _int("REQUEST_TIMEOUT", 20))
    max_retries: int = field(default_factory=lambda: _int("MAX_RETRIES", 5))
    default_poll_seconds: int = field(default_factory=lambda: max(MIN_POLL_SECONDS, _int("POLL_SECONDS", 60)))
    course_detail_ttl: int = field(default_factory=lambda: _int("COURSE_DETAIL_TTL", 900))

    # Storage / server
    database_path: str = field(default_factory=lambda: os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "sniper.db")))
    host: str = field(default_factory=lambda: os.getenv("HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: _int("PORT", 8000))
    # Optional shared password for the dashboard (strongly recommended on cloud hosts)
    dashboard_password: str = field(default_factory=lambda: os.getenv("DASHBOARD_PASSWORD", ""))
    monitor_enabled: bool = field(default_factory=lambda: _bool("MONITOR_ENABLED", True))

    # Email (SMTP)
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: _int("SMTP_PORT", 587))
    smtp_username: str = field(default_factory=lambda: os.getenv("SMTP_USERNAME", ""))
    # Google shows App Passwords as "abcd efgh ijkl mnop"; spaces are not part of the password
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", "").strip().replace(" ", "")
                               if "gmail" in os.getenv("SMTP_HOST", "") else os.getenv("SMTP_PASSWORD", ""))
    smtp_from: str = field(default_factory=lambda: os.getenv("SMTP_FROM") or os.getenv("SMTP_USERNAME", ""))
    smtp_use_ssl: bool = field(default_factory=lambda: _bool("SMTP_USE_SSL", False))
    email_to_default: str = field(default_factory=lambda: os.getenv("EMAIL_TO", ""))

    # Discord
    discord_webhook_url: str = field(default_factory=lambda: os.getenv("DISCORD_WEBHOOK_URL", ""))

    # Telegram
    telegram_bot_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", ""))
    telegram_chat_id: str = field(default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", ""))
    telegram_api_base: str = field(default_factory=lambda: os.getenv("TELEGRAM_API_BASE", "https://api.telegram.org"))

    # Twilio SMS (optional)
    twilio_account_sid: str = field(default_factory=lambda: os.getenv("TWILIO_ACCOUNT_SID", ""))
    twilio_auth_token: str = field(default_factory=lambda: os.getenv("TWILIO_AUTH_TOKEN", ""))
    twilio_from_number: str = field(default_factory=lambda: os.getenv("TWILIO_FROM_NUMBER", ""))
    sms_to_default: str = field(default_factory=lambda: os.getenv("SMS_TO", ""))
    twilio_api_base: str = field(default_factory=lambda: os.getenv("TWILIO_API_BASE", "https://api.twilio.com"))

    # Desktop notifications (only meaningful when running on your own computer)
    desktop_notifications: bool = field(default_factory=lambda: _bool("DESKTOP_NOTIFICATIONS", True))

    def configured_channels(self) -> dict[str, bool]:
        """Which channels have the server-side secrets they need."""
        return {
            "email": bool(self.smtp_host and self.smtp_from),
            "discord": bool(self.discord_webhook_url),
            "telegram": bool(self.telegram_bot_token and self.telegram_chat_id),
            "sms": bool(self.twilio_account_sid and self.twilio_auth_token and self.twilio_from_number),
            "desktop": self.desktop_notifications,
        }


settings = Settings()


def reload_settings() -> Settings:
    global settings
    settings = Settings()
    return settings
