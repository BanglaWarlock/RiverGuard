"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

All settings, read once from the environment (compose passes .env.docker; a local run reads .env).
Invalid values stop the program at start with a clear message instead of failing at 00:10 at night.
"""
import os
import re
from dataclasses import dataclass, field
from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=False)


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    db_uri: str
    db_name: str
    timezone_name: str
    tz: ZoneInfo
    report_time: time                 # local time of day the previous day's report is sent
    max_backlog_days: int             # most days one run will send after an outage
    retry_minutes: int                # wait after a failed run before trying again
    recipients: list = field(default_factory=list)
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_security: str = "ssl"        # ssl | starttls | none
    smtp_user: str = ""
    smtp_pass: str = field(default="", repr=False)    # repr=False: never shows up in a printed config
    email_from: str = "RiverGuard <noreply@riverguard.local>"
    max_email_mb: float = 18.0        # largest email (after zipping). Gmail's real ceiling is 25 MB encoded, ~18 MB raw
    state_dir: str = ""

    @property
    def email_ready(self):
        return bool(self.smtp_user and self.smtp_pass and self.recipients)


def _num(env, name, default, cast, minimum):
    raw = env.get(name, "").strip()
    if raw == "":
        return default
    try:
        value = cast(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number, got '{raw}'")
    if value < minimum:
        raise ConfigError(f"{name} must be at least {minimum}, got {value}")
    return value


def load(env=None):
    env = os.environ if env is None else env
    tz_name = env.get("REPORT_TIMEZONE", "").strip() or "Asia/Kuching"
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ConfigError(f"REPORT_TIMEZONE '{tz_name}' is not a time zone name (example: Asia/Kuching)")

    raw_time = env.get("REPORT_TIME", "").strip() or "00:10"
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", raw_time)
    if not m:
        raise ConfigError(f"REPORT_TIME must look like 00:10 (24 hour clock), got '{raw_time}'")

    port = _num(env, "SMTP_PORT", 465, int, 1)
    security = env.get("SMTP_SECURITY", "").strip().lower() or ("ssl" if port == 465 else "starttls")
    if security not in ("ssl", "starttls", "none"):
        raise ConfigError(f"SMTP_SECURITY must be ssl, starttls or none, got '{security}'")

    here = os.path.dirname(os.path.abspath(__file__))
    return Config(
        db_uri=env.get("DB_URI", "").strip() or "mongodb://localhost:27017",
        db_name=env.get("DB_NAME", "").strip() or "RiverGuard",
        timezone_name=tz_name,
        tz=tz,
        report_time=time(int(m.group(1)), int(m.group(2))),
        max_backlog_days=_num(env, "MAX_BACKLOG_DAYS", 7, int, 1),
        retry_minutes=_num(env, "RETRY_MINUTES", 60, int, 1),
        recipients=[r.strip() for r in env.get("RECIPIENTS", "").split(",") if r.strip()],
        smtp_host=env.get("SMTP_HOST", "").strip() or "smtp.gmail.com",
        smtp_port=port,
        smtp_security=security,
        smtp_user=env.get("SMTP_USER", "").strip(),
        smtp_pass=env.get("SMTP_PASS", "").strip(),
        email_from=env.get("EMAIL_FROM", "").strip() or "RiverGuard <noreply@riverguard.local>",
        max_email_mb=_num(env, "MAX_EMAIL_MB", 18.0, float, 1.0),
        state_dir=env.get("STATE_DIR", "").strip() or os.path.join(here, "state"),
    )
