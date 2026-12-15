"""Appointment slots and bookings, stored in SQLite."""
from __future__ import annotations

import logging
import re
import secrets
import sqlite3
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .gcal import CalendarError, GoogleCalendar
from .settings import Settings

log = logging.getLogger("assistant.booking")

KINDS = {"intro_call": "Intro call", "demo": "PolyDial / AI demo", "poc": "AI proof of concept discussion"}
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[A-Za-z]{2,}$")


class BookingError(ValueError):
    """A booking request that can't be accepted; the message is safe to show to the visitor."""


@dataclass
class Booking:
    id: str
    kind: str
    start: datetime  # aware, UTC
    end: datetime
    name: str
    email: str
    phone: str
    notes: str
    channel: str
    created_at: datetime

    def to_public(self, tz: ZoneInfo) -> dict:
        local = self.start.astimezone(tz)
        return {
            "id": self.id,
            "kind": self.kind,
            "kind_label": KINDS.get(self.kind, self.kind),
            "start": self.start.isoformat(),
            "start_local": local.strftime("%A, %B %-d, %Y at %-I:%M %p ") + local.tzname(),
            "minutes": int((self.end - self.start).total_seconds() // 60),
            "name": self.name,
        }


class BookingStore:
    def __init__(self, settings: Settings, calendar: GoogleCalendar | None = None):
        self.s = settings
        self.calendar = calendar if calendar and calendar.enabled else None
        self.tz = ZoneInfo(settings.timezone)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(settings.db_path, check_same_thread=False)
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS bookings (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, start_utc TEXT NOT NULL UNIQUE, end_utc TEXT NOT NULL,
                name TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL, notes TEXT NOT NULL,
                channel TEXT NOT NULL, created_utc TEXT NOT NULL, cancelled INTEGER NOT NULL DEFAULT 0)"""
        )
        try:
            self.db.execute("ALTER TABLE bookings ADD COLUMN gcal_event_id TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:
            pass  # column already there
        self.db.commit()

    # ----- slots -----
    def _busy(self, start: datetime, end: datetime, fresh: bool = False) -> list[tuple[datetime, datetime]]:
        """Busy times from Google Calendar. If Google can't be reached, log it and use our own list only."""
        if not self.calendar:
            return []
        try:
            return self.calendar.busy(start, end, fresh=fresh)
        except CalendarError as e:
            log.warning("Google Calendar check skipped: %s", e)
            return []

    def _taken(self) -> set[str]:
        rows = self.db.execute("SELECT start_utc FROM bookings WHERE cancelled = 0").fetchall()
        return {r[0] for r in rows}

    def available_slots(self, now: datetime | None = None, from_date: date | None = None, days: int | None = None, limit: int = 200, fresh: bool = False) -> list[datetime]:
        now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        earliest = now + timedelta(hours=self.s.min_notice_hours)
        today_local = now.astimezone(self.tz).date()
        start_day = max(from_date or today_local, today_local)
        last_day = today_local + timedelta(days=self.s.horizon_days)
        end_day = min(start_day + timedelta(days=(days or self.s.horizon_days) - 1), last_day)
        taken = self._taken()
        step = timedelta(minutes=self.s.slot_minutes)
        busy = self._busy(
            datetime.combine(start_day, self.s.booking_start, self.tz),
            datetime.combine(end_day, self.s.booking_end, self.tz),
            fresh=fresh,
        ) if start_day <= end_day else []
        out: list[datetime] = []
        d = start_day
        while d <= end_day and len(out) < limit:
            if d.weekday() in self.s.booking_days:
                t = datetime.combine(d, self.s.booking_start, self.tz)
                close = datetime.combine(d, self.s.booking_end, self.tz)
                while t + step <= close:
                    utc = t.astimezone(timezone.utc)
                    if utc >= earliest and utc.isoformat() not in taken and not any(b0 < utc + step and utc < b1 for b0, b1 in busy):
                        out.append(utc)
                    t = (t.astimezone(timezone.utc) + step).astimezone(self.tz)
            d += timedelta(days=1)
        return out[:limit]

    def describe_slots(self, slots: list[datetime]) -> list[dict]:
        return [{"start": s.isoformat(), "label": s.astimezone(self.tz).strftime("%a %b %-d, %-I:%M %p ") + s.astimezone(self.tz).tzname()} for s in slots]

    # ----- booking -----
    def book(self, *, kind: str, start: str, name: str, email: str = "", phone: str = "", notes: str = "", channel: str = "web", now: datetime | None = None) -> Booking:
        kind = kind if kind in KINDS else "intro_call"
        name = " ".join(str(name or "").split())[:80]
        email = str(email or "").strip()[:200]
        phone = re.sub(r"[^\d+]", "", str(phone or ""))[:20]
        notes = str(notes or "").strip()[:1000]
        if not name:
            raise BookingError("Please give a name for the booking.")
        if email and not EMAIL_RE.match(email):
            raise BookingError("That email address doesn't look right.")
        if not email and len(phone.lstrip("+")) < 10:
            raise BookingError("Please give an email address or a full phone number so we can confirm.")
        try:
            when = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        except ValueError as e:
            raise BookingError("That time isn't valid. Please pick one of the available times.") from e
        if when.tzinfo is None:
            when = when.replace(tzinfo=self.tz)
        when = when.astimezone(timezone.utc)
        with self._lock:
            # Check that day again, straight from Google, so a meeting added a minute ago still counts.
            day = when.astimezone(self.tz).date()
            valid = {s.isoformat() for s in self.available_slots(now=now, from_date=day, days=1, fresh=True)}
            if when.isoformat() not in valid:
                raise BookingError("That time is no longer available. Please pick another available time.")
            b = Booking(
                id=secrets.token_urlsafe(9), kind=kind, start=when, end=when + timedelta(minutes=self.s.slot_minutes),
                name=name, email=email, phone=phone, notes=notes, channel=channel,
                created_at=(now or datetime.now(timezone.utc)),
            )
            try:
                self.db.execute(
                    "INSERT INTO bookings (id, kind, start_utc, end_utc, name, email, phone, notes, channel, created_utc) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (b.id, b.kind, b.start.isoformat(), b.end.isoformat(), b.name, b.email, b.phone, b.notes, b.channel, b.created_at.isoformat()),
                )
                self.db.commit()
            except sqlite3.IntegrityError as e:
                raise BookingError("That time was just taken. Please pick another available time.") from e
        self._add_to_calendar(b)
        return b

    def _add_to_calendar(self, b: Booking) -> None:
        if not self.calendar:
            return
        lines = [
            f"{KINDS.get(b.kind, b.kind)} booked on ideationmax.com ({b.channel}).",
            f"Name: {b.name}",
            f"Email: {b.email or '-'}",
            f"Phone: {b.phone or '-'}",
        ]
        if b.notes:
            lines.append(f"Notes: {b.notes}")
        lines.append(f"Booking id: {b.id}")
        try:
            event_id = self.calendar.create_event(
                summary=f"IdeationMax: {KINDS.get(b.kind, b.kind)} with {b.name}",
                description="\n".join(lines), start=b.start, end=b.end,
                location=self.s.meeting_link, booking_id=b.id,
            )
            self.db.execute("UPDATE bookings SET gcal_event_id = ? WHERE id = ?", (event_id, b.id))
            self.db.commit()
        except CalendarError as e:
            log.error("Booking %s saved, but adding it to Google Calendar failed: %s", b.id, e)

    def get(self, booking_id: str) -> Booking | None:
        r = self.db.execute(
            "SELECT id, kind, start_utc, end_utc, name, email, phone, notes, channel, created_utc FROM bookings WHERE id = ? AND cancelled = 0",
            (booking_id,),
        ).fetchone()
        if not r:
            return None
        return Booking(r[0], r[1], datetime.fromisoformat(r[2]), datetime.fromisoformat(r[3]), r[4], r[5], r[6], r[7], r[8], datetime.fromisoformat(r[9]))

    def upcoming(self, now: datetime | None = None) -> list[Booking]:
        now = now or datetime.now(timezone.utc)
        ids = [r[0] for r in self.db.execute("SELECT id FROM bookings WHERE cancelled = 0 AND end_utc >= ? ORDER BY start_utc", (now.isoformat(),))]
        return [b for b in (self.get(i) for i in ids) if b]

    def ics(self, b: Booking) -> str:
        fmt = "%Y%m%dT%H%M%SZ"
        loc = self.s.meeting_link or "Phone or video call, details by email"
        desc = f"{KINDS.get(b.kind, b.kind)} with IdeationMax. Questions: call 647-872-4666 or email hanyelgaml@ideationmax.com."
        esc = lambda t: t.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
        return "\r\n".join([
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//IdeationMax//Assistant//EN", "METHOD:PUBLISH", "BEGIN:VEVENT",
            f"UID:{b.id}@ideationmax.com", f"DTSTAMP:{b.created_at.astimezone(timezone.utc).strftime(fmt)}",
            f"DTSTART:{b.start.strftime(fmt)}", f"DTEND:{b.end.strftime(fmt)}",
            f"SUMMARY:{esc(KINDS.get(b.kind, b.kind) + ' with IdeationMax')}", f"DESCRIPTION:{esc(desc)}", f"LOCATION:{esc(loc)}",
            "END:VEVENT", "END:VCALENDAR", "",
        ])
