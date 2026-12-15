"""Google Calendar link (optional): hide times that clash with your meetings, and add each booking.

Uses a Google service account that you share your calendar with ("Make changes to events").
Turned on when GOOGLE_CALENDAR_ID and the service account key are set; see .env.example.

If Google can't be reached, bookings keep working on the assistant's own list and the
problem is logged (`docker compose logs assistant`).
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .settings import Settings

log = logging.getLogger("assistant.gcal")
SCOPES = ["https://www.googleapis.com/auth/calendar"]
API = "https://www.googleapis.com/calendar/v3"
CACHE_SECONDS = 60


class CalendarError(RuntimeError):
    pass


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


class GoogleCalendar:
    def __init__(self, settings: Settings, session: Any | None = None):
        self.s = settings
        self.calendar_id = settings.google_calendar_id
        self.busy_ids = [self.calendar_id, *settings.google_busy_calendars] if self.calendar_id else []
        self._session = session
        self._cache: dict[tuple[str, str], tuple[float, list[tuple[datetime, datetime]]]] = {}
        self._lock = threading.Lock()
        self.enabled = bool(self.calendar_id and (session is not None or self._key_info()))
        if self.calendar_id and not self.enabled:
            log.warning("GOOGLE_CALENDAR_ID is set but no service account key was found; Google Calendar is off")

    # ----- auth -----
    def _key_info(self) -> dict | None:
        raw = self.s.google_service_account_json
        if not raw and self.s.google_service_account_file and Path(self.s.google_service_account_file).is_file():
            raw = Path(self.s.google_service_account_file).read_text(encoding="utf-8")
        if not raw:
            return None
        try:
            info = json.loads(raw)
            return info if info.get("client_email") and info.get("private_key") else None
        except ValueError:
            log.warning("The Google service account key is not valid JSON")
            return None

    def _http(self):
        if self._session is None:
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2 import service_account

            creds = service_account.Credentials.from_service_account_info(self._key_info(), scopes=SCOPES)
            self._session = AuthorizedSession(creds)
        return self._session

    @property
    def service_account_email(self) -> str:
        info = self._key_info() or {}
        return info.get("client_email", "")

    # ----- busy times -----
    def busy(self, start: datetime, end: datetime, fresh: bool = False) -> list[tuple[datetime, datetime]]:
        """Busy intervals (UTC) across the configured calendars. Raises CalendarError on failure."""
        if not self.enabled:
            return []
        key = (_iso(start), _iso(end))
        with self._lock:
            hit = self._cache.get(key)
            if hit and not fresh and time.monotonic() - hit[0] < CACHE_SECONDS:
                return hit[1]
        try:
            r = self._http().post(
                f"{API}/freeBusy",
                json={"timeMin": key[0], "timeMax": key[1], "items": [{"id": c} for c in self.busy_ids]},
                timeout=8,
            )
            if r.status_code != 200:
                raise CalendarError(f"freeBusy returned HTTP {r.status_code}: {r.text[:300]}")
            data = r.json()
        except CalendarError:
            raise
        except Exception as e:  # network, auth or JSON problems
            raise CalendarError(f"freeBusy failed: {e}") from e
        out: list[tuple[datetime, datetime]] = []
        for cid, cal in (data.get("calendars") or {}).items():
            if cal.get("errors"):
                # Usually: the calendar isn't shared with the service account.
                raise CalendarError(f"Google can't read calendar {cid}: {cal['errors']}")
            out.extend((_parse(b["start"]), _parse(b["end"])) for b in cal.get("busy", []))
        with self._lock:
            self._cache[key] = (time.monotonic(), out)
            if len(self._cache) > 64:
                self._cache.pop(next(iter(self._cache)))
        return out

    def forget_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    # ----- events -----
    def create_event(self, *, summary: str, description: str, start: datetime, end: datetime, location: str = "", booking_id: str = "") -> str:
        """Add an event to the booking calendar and return its id. Raises CalendarError on failure."""
        body = {
            "summary": summary,
            "description": description,
            "start": {"dateTime": _iso(start), "timeZone": self.s.timezone},
            "end": {"dateTime": _iso(end), "timeZone": self.s.timezone},
            "reminders": {"useDefault": True},
        }
        if location:
            body["location"] = location
        if booking_id:
            body["extendedProperties"] = {"private": {"ideationmaxBookingId": booking_id}}
        try:
            r = self._http().post(f"{API}/calendars/{quote(self.calendar_id, safe='')}/events", json=body, timeout=10)
            if r.status_code not in (200, 201):
                raise CalendarError(f"creating the event returned HTTP {r.status_code}: {r.text[:300]}")
            return r.json().get("id", "")
        except CalendarError:
            raise
        except Exception as e:
            raise CalendarError(f"creating the event failed: {e}") from e
        finally:
            self.forget_cache()
