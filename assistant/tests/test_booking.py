from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.booking import BookingError, BookingStore

TZ = ZoneInfo("America/Toronto")
MONDAY = datetime(2027, 1, 11, 8, 0, tzinfo=TZ)  # a Monday, before opening
VISITOR = "visitor@example.com"


def test_slots_follow_days_hours_and_size(settings):
    store = BookingStore(settings)
    local = [s.astimezone(TZ) for s in store.available_slots(now=MONDAY, days=7)]
    assert all(s.weekday() < 5 for s in local)
    assert all(10 <= s.hour < 16 for s in local)
    assert len([s for s in local if s.date() == date(2027, 1, 11)]) == 12  # 10:00-16:00, 30 min


def test_minimum_notice_hides_near_slots(settings):
    settings.min_notice_hours = 12
    first = BookingStore(settings).available_slots(now=MONDAY, days=7)[0].astimezone(TZ)
    assert first.date() == date(2027, 1, 12) and first.hour == 10


def test_booking_takes_the_slot_and_blocks_double_booking(settings):
    store = BookingStore(settings)
    slot = store.available_slots(now=MONDAY, days=1)[0]
    b = store.book(kind="demo", start=slot.isoformat(), name="Ana", email=VISITOR, now=MONDAY)
    assert b.kind == "demo" and b.start == slot
    assert slot not in store.available_slots(now=MONDAY, days=1)
    with pytest.raises(BookingError):
        store.book(kind="demo", start=slot.isoformat(), name="Bo", email=VISITOR, now=MONDAY)


def test_booking_validation(settings):
    store = BookingStore(settings)
    slot = store.available_slots(now=MONDAY, days=1)[0].isoformat()
    with pytest.raises(BookingError):
        store.book(kind="demo", start=slot, name="", email=VISITOR, now=MONDAY)
    with pytest.raises(BookingError):
        store.book(kind="demo", start=slot, name="A", email="not-an-email", now=MONDAY)
    with pytest.raises(BookingError):
        store.book(kind="demo", start=slot, name="A", now=MONDAY)  # no contact
    with pytest.raises(BookingError):
        store.book(kind="demo", start="2027-01-11T03:00:00+00:00", name="A", email=VISITOR, now=MONDAY)  # outside hours
    b = store.book(kind="nonsense", start=slot, name="A", phone="+1 416 555 0123", now=MONDAY)
    assert b.kind == "intro_call" and b.phone == "+14165550123"


def test_ics_has_event(settings):
    store = BookingStore(settings)
    slot = store.available_slots(now=MONDAY, days=1)[0]
    b = store.book(kind="intro_call", start=slot.isoformat(), name="Ana", email=VISITOR, now=MONDAY)
    ics = store.ics(b)
    assert "BEGIN:VEVENT" in ics and f"DTSTART:{slot.strftime('%Y%m%dT%H%M%SZ')}" in ics
