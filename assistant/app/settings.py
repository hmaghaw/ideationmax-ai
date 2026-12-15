"""Settings from environment variables (docker compose passes them in from .env)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import time


def _env(name: str, default: str = "") -> str:
    """The variable's value, or the default when it is unset or empty (compose passes empty strings)."""
    return os.environ.get(name, "").strip() or default


def _int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        v = int(_env(name, str(default)))
    except ValueError:
        return default
    return min(max(v, lo), hi)


def _time(name: str, default: str) -> time:
    raw = _env(name, default)
    if not re.fullmatch(r"\d{1,2}:\d{2}", raw):
        raw = default
    h, m = (int(x) for x in raw.split(":"))
    return time(min(h, 23), min(m, 59))


PROVIDERS = ("claude", "openai", "gemini", "deepseek")
DEFAULT_MODELS = {
    "claude": "claude-opus-5-5",
    "openai": "gpt-6-luna",
    "gemini": "gemini-3.8-flash",
    "deepseek": "deepseek-flash",
}
BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "deepseek": "https://api.deepseek.com",
}


def _provider() -> str:
    raw = _env("LLM_PROVIDER", "claude").lower()
    aliases = {"anthropic": "claude", "google": "gemini", "chatgpt": "openai", "gpt": "openai"}
    raw = aliases.get(raw, raw)
    return raw if raw in PROVIDERS else "claude"


DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass
class Settings:
    # AI provider: claude (default), openai, gemini or deepseek. Each uses its own API key.
    provider: str = field(default_factory=lambda: _provider())
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    deepseek_api_key: str = field(default_factory=lambda: _env("DEEPSEEK_API_KEY"))
    # Optional: another OpenAI-compatible endpoint for the openai provider (Azure, OpenRouter...).
    llm_base_url: str = field(default_factory=lambda: _env("LLM_BASE_URL"))
    model_setting: str = field(default_factory=lambda: _env("ASSISTANT_MODEL"))
    effort: str = field(default_factory=lambda: _env("ASSISTANT_EFFORT", "low"))
    max_turns_per_conversation: int = field(default_factory=lambda: _int("ASSISTANT_MAX_TURNS", 30, 1, 200))
    # Spoken answers on the website, made on the server with OpenAI text to speech (needs OPENAI_API_KEY).
    # TTS=off turns it off; the site then uses the browser's own speech.
    tts_setting: str = field(default_factory=lambda: _env("TTS", "on").lower())
    tts_model: str = field(default_factory=lambda: _env("TTS_MODEL", "gpt-4o-mini-tts"))
    tts_voice: str = field(default_factory=lambda: _env("TTS_VOICE", "coral"))

    # Offer (same values as the site's countdown)
    offer_discount: int = field(default_factory=lambda: _int("OFFER_DISCOUNT", 50, 0, 99))
    offer_end_date: str = field(default_factory=lambda: _env("OFFER_END_DATE", "2027-03-21"))

    # Booking
    timezone: str = field(default_factory=lambda: _env("BOOKING_TIMEZONE", "America/Toronto"))
    booking_days: list[int] = field(default_factory=lambda: [
        DAY_NAMES.index(d) for d in (x.strip().lower()[:3] for x in _env("BOOKING_DAYS", "Mon,Tue,Wed,Thu,Fri").split(",")) if d in DAY_NAMES
    ])
    booking_start: time = field(default_factory=lambda: _time("BOOKING_START", "10:00"))
    booking_end: time = field(default_factory=lambda: _time("BOOKING_END", "16:00"))
    slot_minutes: int = field(default_factory=lambda: _int("BOOKING_SLOT_MINUTES", 30, 10, 240))
    min_notice_hours: int = field(default_factory=lambda: _int("BOOKING_MIN_NOTICE_HOURS", 12, 0, 720))
    horizon_days: int = field(default_factory=lambda: _int("BOOKING_HORIZON_DAYS", 21, 1, 180))
    meeting_link: str = field(default_factory=lambda: _env("BOOKING_MEETING_LINK"))
    db_path: str = field(default_factory=lambda: _env("BOOKING_DB", "/data/bookings.db"))
    admin_token: str = field(default_factory=lambda: _env("ADMIN_TOKEN"))

    # Google Calendar (optional): busy times block slots, bookings become events
    google_calendar_id: str = field(default_factory=lambda: _env("GOOGLE_CALENDAR_ID"))
    google_busy_calendars: list[str] = field(default_factory=lambda: [
        x.strip() for x in _env("GOOGLE_BUSY_CALENDARS").split(",") if x.strip()
    ])
    google_service_account_file: str = field(default_factory=lambda: _env("GOOGLE_SERVICE_ACCOUNT_FILE", "/srv/secrets/google-service-account.json"))
    google_service_account_json: str = field(default_factory=lambda: _env("GOOGLE_SERVICE_ACCOUNT_JSON"))

    # E-mail notifications (optional)
    smtp_host: str = field(default_factory=lambda: _env("SMTP_HOST"))
    smtp_port: int = field(default_factory=lambda: _int("SMTP_PORT", 587, 1, 65535))
    smtp_user: str = field(default_factory=lambda: _env("SMTP_USER"))
    smtp_password: str = field(default_factory=lambda: _env("SMTP_PASSWORD"))
    smtp_from: str = field(default_factory=lambda: _env("SMTP_FROM"))
    notify_email: str = field(default_factory=lambda: _env("NOTIFY_EMAIL", "hanyelgaml@ideationmax.com"))

    # Twilio phone line (optional)
    twilio_auth_token: str = field(default_factory=lambda: _env("TWILIO_AUTH_TOKEN"))
    twilio_phone_number: str = field(default_factory=lambda: _env("TWILIO_PHONE_NUMBER"))
    twilio_language: str = field(default_factory=lambda: _env("TWILIO_LANGUAGE", "en-US"))
    twilio_voice: str = field(default_factory=lambda: _env("TWILIO_VOICE", "Polly.Joanna-Neural"))
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL", "https://ideationmax.com").rstrip("/"))

    @property
    def api_key(self) -> str:
        return {
            "claude": self.anthropic_api_key,
            "openai": self.openai_api_key,
            "gemini": self.gemini_api_key,
            "deepseek": self.deepseek_api_key,
        }[self.provider]

    @property
    def model(self) -> str:
        """ASSISTANT_MODEL, unless it is empty or clearly belongs to another provider."""
        m = self.model_setting
        prefixes = {"claude": ("claude-",), "openai": (), "gemini": ("gemini-", "models/"), "deepseek": ("deepseek-",)}
        foreign = any(m.startswith(p) for prov, ps in prefixes.items() if prov != self.provider for p in ps)
        if not m or foreign:
            return DEFAULT_MODELS[self.provider]
        return m

    @property
    def base_url(self) -> str:
        if self.provider == "openai":
            return self.llm_base_url
        return BASE_URLS.get(self.provider, "")

    @property
    def chat_enabled(self) -> bool:
        return bool(self.api_key)

    @property
    def tts_enabled(self) -> bool:
        return bool(self.openai_api_key and self.chat_enabled and self.tts_setting not in ("off", "0", "false", "no"))

    @property
    def phone_enabled(self) -> bool:
        return bool(self.twilio_phone_number and self.twilio_auth_token and self.chat_enabled)

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)


def load() -> Settings:
    return Settings()
