import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.booking import BookingStore
from app.gcal import GoogleCalendar
from app.main import create_app

VISITOR = "visitor@example.com"


class FakeGoogle:
    """Stands in for an authorized Google session: freeBusy and events.insert."""

    def __init__(self, busy=(), fail=False, errors=None):
        self.busy = list(busy)
        self.fail = fail
        self.errors = errors
        self.events = []
        self.freebusy_calls = []

    def post(self, url, json=None, timeout=None):
        if self.fail:
            raise ConnectionError("network down")
        if url.endswith("/freeBusy"):
            self.freebusy_calls.append(json)
            cals = {}
            for item in json["items"]:
                cals[item["id"]] = {"errors": self.errors} if self.errors else {
                    "busy": [{"start": a.isoformat().replace("+00:00", "Z"), "end": b.isoformat().replace("+00:00", "Z")} for a, b in self.busy]
                }
            return SimpleNamespace(status_code=200, json=lambda: {"calendars": cals}, text="")
        if "/events" in url:
            self.events.append((url, json))
            return SimpleNamespace(status_code=200, json=lambda: {"id": f"evt{len(self.events)}"}, text="")
        return SimpleNamespace(status_code=404, json=lambda: {}, text="nope")


def make(settings, monkeypatch, fake, extra=""):
    monkeypatch.setattr(settings, "google_calendar_id", "owner@example.com")
    monkeypatch.setattr(settings, "google_busy_calendars", [extra] if extra else [])
    cal = GoogleCalendar(settings, session=fake)
    return cal, BookingStore(settings, calendar=cal)


def test_off_without_settings(settings):
    cal = GoogleCalendar(settings)
    assert not cal.enabled and BookingStore(settings, calendar=cal).calendar is None


def test_busy_meetings_hide_overlapping_slots(settings, monkeypatch):
    plain = BookingStore(settings).available_slots(limit=6)
    first, second = plain[0], plain[1]
    # A 45-minute meeting starting 10 minutes into the first slot blocks the first two 30-minute slots.
    fake = FakeGoogle(busy=[(first + timedelta(minutes=10), first + timedelta(minutes=55))])
    cal, store = make(settings, monkeypatch, fake, extra="personal@example.com")
    slots = store.available_slots(limit=6)
    assert first not in slots and second not in slots and plain[2] in slots
    assert [i["id"] for i in fake.freebusy_calls[0]["items"]] == ["owner@example.com", "personal@example.com"]


def test_booking_rechecks_google_and_adds_event(settings, monkeypatch):
    fake = FakeGoogle()
    cal, store = make(settings, monkeypatch, fake)
    slot = store.available_slots(limit=1)[0]
    # A meeting appears in Google after the visitor saw the slot: booking must be refused.
    fake.busy = [(slot, slot + timedelta(minutes=30))]
    try:
        store.book(kind="demo", start=slot.isoformat(), name="Ana Silva", email=VISITOR)
        raise AssertionError("should have been refused")
    except Exception as e:
        assert "no longer available" in str(e)
    fake.busy = []
    b = store.book(kind="demo", start=slot.isoformat(), name="Ana Silva", email=VISITOR, notes="Restaurant orders")
    url, body = fake.events[0]
    assert url.endswith("/calendars/owner%40example.com/events")
    assert body["summary"] == "IdeationMax: PolyDial / AI demo with Ana Silva"
    assert VISITOR in body["description"] and "Restaurant orders" in body["description"]
    assert body["start"]["dateTime"] == slot.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert body["extendedProperties"]["private"]["ideationmaxBookingId"] == b.id
    row = store.db.execute("SELECT gcal_event_id FROM bookings WHERE id = ?", (b.id,)).fetchone()
    assert row[0] == "evt1"


def test_google_down_does_not_stop_bookings(settings, monkeypatch):
    fake = FakeGoogle(fail=True)
    cal, store = make(settings, monkeypatch, fake)
    slots = store.available_slots(limit=3)
    assert len(slots) == 3
    b = store.book(kind="intro_call", start=slots[0].isoformat(), name="Sam Lee", email=VISITOR)
    assert store.get(b.id) is not None


def test_unshared_calendar_is_reported(settings, monkeypatch):
    fake = FakeGoogle(errors=[{"domain": "global", "reason": "notFound"}])
    cal, store = make(settings, monkeypatch, fake)
    app = create_app(settings, client=object(), calendar=cal)
    with TestClient(app) as c:
        assert c.get("/api/admin/calendar").status_code == 401
        r = c.get("/api/admin/calendar", headers={"Authorization": "Bearer admin-secret"}).json()
        assert r["enabled"] and r["status"].startswith("error") and "notFound" in r["status"]
        fake.errors = None
        r = c.get("/api/admin/calendar", headers={"Authorization": "Bearer admin-secret"}).json()
        assert r["status"].startswith("ok")


def test_key_file_is_read(settings, monkeypatch, tmp_path):
    key = tmp_path / "k.json"
    key.write_text(json.dumps({"client_email": "bot@proj.iam.gserviceaccount.com", "private_key": "x"}))
    monkeypatch.setattr(settings, "google_calendar_id", "owner@example.com")
    monkeypatch.setattr(settings, "google_service_account_file", str(key))
    cal = GoogleCalendar(settings)
    assert cal.enabled and cal.service_account_email == "bot@proj.iam.gserviceaccount.com"
    key.write_text("not json")
    assert not GoogleCalendar(settings).enabled
