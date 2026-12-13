"""E-mail confirmations for bookings (optional: only when SMTP_* is set in .env)."""
from __future__ import annotations

import logging
import smtplib
import ssl
import threading
from email.message import EmailMessage

from .booking import KINDS, Booking, BookingStore
from .settings import Settings

log = logging.getLogger("assistant.notify")


def _send(s: Settings, msg: EmailMessage) -> None:
    ctx = ssl.create_default_context()
    if s.smtp_port == 465:
        with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, context=ctx, timeout=20) as smtp:
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            smtp.starttls(context=ctx)
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)


def booking_emails(s: Settings, store: BookingStore, b: Booking) -> list[EmailMessage]:
    pub = b.to_public(store.tz)
    ics = store.ics(b).encode()
    label = KINDS.get(b.kind, b.kind)
    out = []
    owner = EmailMessage()
    owner["From"], owner["To"] = s.smtp_from, s.notify_email
    owner["Subject"] = f"New booking: {label}, {pub['start_local']}, {b.name}"
    owner.set_content(
        f"{label} booked through the website assistant ({b.channel}).\n\nWhen: {pub['start_local']}\nName: {b.name}\n"
        f"Email: {b.email or '-'}\nPhone: {b.phone or '-'}\nNotes: {b.notes or '-'}\n"
    )
    owner.add_attachment(ics, maintype="text", subtype="calendar", filename="booking.ics")
    out.append(owner)
    if b.email:
        guest = EmailMessage()
        guest["From"], guest["To"], guest["Reply-To"] = s.smtp_from, b.email, s.notify_email
        guest["Subject"] = f"Your {label.lower()} with IdeationMax: {pub['start_local']}"
        where = f"\nJoin: {s.meeting_link}\n" if s.meeting_link else "\nWe'll send the call details before the meeting.\n"
        guest.set_content(
            f"Hi {b.name},\n\nThanks for booking a {label.lower()} with IdeationMax.\n\nWhen: {pub['start_local']} ({pub['minutes']} minutes){where}\n"
            "Need to change it? Reply to this email or call 647-872-4666.\n\nIdeationMax\nhttps://ideationmax.com\n"
        )
        guest.add_attachment(ics, maintype="text", subtype="calendar", filename="ideationmax-booking.ics")
        out.append(guest)
    return out


def notify_booking(s: Settings, store: BookingStore, b: Booking) -> None:
    if not s.smtp_enabled:
        log.info("booking %s saved (e-mail not configured)", b.id)
        return

    def run():
        for msg in booking_emails(s, store, b):
            try:
                _send(s, msg)
            except Exception:
                log.exception("could not send booking e-mail to %s", msg["To"])

    threading.Thread(target=run, daemon=True).start()
