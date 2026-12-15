"""HTTP API for the IdeationMax assistant.

Behind the site's nginx:
  GET  /api/config           which features are on (the widget reads this)
  POST /api/chat             text and voice chat with the assistant
  POST /api/tts              an answer as spoken MP3 audio (when OPENAI_API_KEY is set)
  GET  /api/slots            open appointment times
  POST /api/book             book from the form
  GET  /api/bookings/{id}.ics calendar file for a booking
  GET  /api/admin/bookings   upcoming bookings (Authorization: Bearer ADMIN_TOKEN)
  POST /twilio/voice         Twilio webhook: incoming call
  POST /twilio/gather        Twilio webhook: caller's speech
"""
from __future__ import annotations

import hmac
import logging
from datetime import date, datetime, timedelta, timezone

import anthropic
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field

from . import phone
from .booking import BookingError, BookingStore
from .gcal import CalendarError, GoogleCalendar
from .llm import Assistant
from .notify import notify_booking
from .settings import Settings, load
from .tts import Speech

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("assistant")


class ChatMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    mode: str = Field(default="text", pattern="^(text|voice)$")


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class BookRequest(BaseModel):
    kind: str = "intro_call"
    start: str
    name: str = Field(max_length=80)
    email: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=30)
    notes: str = Field(default="", max_length=1000)
    consent: bool = False


def create_app(settings: Settings | None = None, client=None, calendar: GoogleCalendar | None = None, tts_client=None) -> FastAPI:
    s = settings or load()
    calendar = calendar or GoogleCalendar(s)
    store = BookingStore(s, calendar=calendar)
    assistant = Assistant(s, store, client=client, on_booked=lambda b: notify_booking(s, store, b))
    app = FastAPI(title="IdeationMax assistant", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings, app.state.store, app.state.assistant = s, store, assistant

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/config")
    def config():
        return {
            "chat": s.chat_enabled,
            "voice": s.chat_enabled,
            "booking": True,
            "phone": s.twilio_phone_number if s.phone_enabled else "",
            "tts": s.tts_enabled,
            "timezone": s.timezone,
            "slotMinutes": s.slot_minutes,
        }

    @app.post("/api/chat")
    async def chat(req: ChatRequest):
        if not s.chat_enabled:
            raise HTTPException(503, "The assistant isn't configured.")
        history = [m.model_dump() for m in req.messages][-s.max_turns_per_conversation:]
        while history and history[0]["role"] != "user":
            history.pop(0)
        if not history or history[-1]["role"] != "user":
            raise HTTPException(400, "The last message must be from the user.")
        try:
            result = await assistant.reply(history, mode=req.mode, channel="web-voice" if req.mode == "voice" else "web-chat")
        except anthropic.RateLimitError:
            raise HTTPException(503, "The assistant is busy. Please try again in a minute.")
        except anthropic.APIConnectionError:
            raise HTTPException(503, "The assistant can't be reached right now.")
        except anthropic.APIStatusError as e:
            log.error("Claude API error %s: %s", e.status_code, e.message)
            raise HTTPException(503, "The assistant had a problem. Please try again.")
        return {"reply": result.reply, "bookings": result.bookings}

    speech = Speech(s, client=tts_client)

    @app.post("/api/tts")
    async def tts(req: SpeakRequest):
        if not s.tts_enabled:
            raise HTTPException(503, "Spoken answers aren't configured.")
        try:
            audio = await speech.mp3(req.text)
        except Exception as e:  # any provider problem: the page falls back to the browser's speech
            log.error("Text to speech failed: %s", e)
            raise HTTPException(503, "Spoken answers aren't available right now.")
        return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/slots")
    def slots(from_date: str | None = None, days: int = 14):
        try:
            start = date.fromisoformat(from_date) if from_date else None
        except ValueError:
            raise HTTPException(400, "from_date must be YYYY-MM-DD")
        found = store.available_slots(from_date=start, days=max(1, min(days, s.horizon_days)), limit=120)
        return {"timezone": s.timezone, "minutes": s.slot_minutes, "slots": store.describe_slots(found)}

    @app.post("/api/book")
    def book(req: BookRequest):
        if not req.consent:
            raise HTTPException(400, "Please agree to be contacted about this booking.")
        try:
            b = store.book(kind=req.kind, start=req.start, name=req.name, email=req.email, phone=req.phone, notes=req.notes, channel="web-form")
        except BookingError as e:
            return JSONResponse({"error": str(e)}, status_code=409)
        try:
            notify_booking(s, store, b)
        except Exception:
            log.exception("booking notification failed")
        return {"booked": True, **b.to_public(store.tz)}

    @app.get("/api/bookings/{booking_id}.ics")
    def booking_ics(booking_id: str):
        b = store.get(booking_id)
        if not b:
            raise HTTPException(404, "Not found")
        return Response(store.ics(b), media_type="text/calendar", headers={"Content-Disposition": 'attachment; filename="ideationmax-booking.ics"'})

    def _admin(authorization: str) -> None:
        token = authorization.removeprefix("Bearer ").strip()
        if not s.admin_token or not hmac.compare_digest(token, s.admin_token):
            raise HTTPException(401, "Unauthorized")

    @app.get("/api/admin/calendar")
    def admin_calendar(authorization: str = Header(default="")):
        """Check the Google Calendar link: is it on, and can Google be read right now?"""
        _admin(authorization)
        info = {"enabled": calendar.enabled, "calendar": s.google_calendar_id, "alsoChecks": s.google_busy_calendars,
                "serviceAccount": calendar.service_account_email if calendar.enabled else ""}
        if not calendar.enabled:
            info["status"] = "off: set GOOGLE_CALENDAR_ID and the service account key"
            return info
        now = datetime.now(timezone.utc)
        try:
            busy = calendar.busy(now, now + timedelta(days=7), fresh=True)
            info["status"] = f"ok: {len(busy)} busy periods in the next 7 days"
        except CalendarError as e:
            info["status"] = f"error: {e}"
        return info

    @app.get("/api/admin/bookings")
    def admin_bookings(authorization: str = Header(default="")):
        _admin(authorization)
        return {"bookings": [
            {**b.to_public(store.tz), "email": b.email, "phone": b.phone, "notes": b.notes, "channel": b.channel}
            for b in store.upcoming()
        ]}

    # ----- Twilio phone line -----
    async def _twilio_params(request: Request) -> dict:
        form = await request.form()
        params = {k: str(v) for k, v in form.items()}
        if not s.phone_enabled or not phone.valid_signature(s, request.url.path, params, request.headers.get("X-Twilio-Signature", "")):
            raise HTTPException(403, "Forbidden")
        return params

    def _xml(body: str) -> Response:
        return Response(body, media_type="application/xml")

    @app.post("/twilio/voice")
    async def twilio_voice(request: Request):
        params = await _twilio_params(request)
        phone.history_for(params.get("CallSid", ""))
        return _xml(phone.twiml_say_and_listen(s, phone.GREETING))

    @app.post("/twilio/gather")
    async def twilio_gather(request: Request):
        params = await _twilio_params(request)
        sid = params.get("CallSid", "")
        history = phone.history_for(sid)
        speech = params.get("SpeechResult", "").strip()
        if not speech:
            silent = phone.CALLS[sid].get("silent", 0) + 1
            phone.CALLS[sid]["silent"] = silent
            if silent >= 2:
                return _xml(phone.twiml_say_and_listen(s, "I didn't hear anything, so I'll hang up now. Thanks for calling IdeationMax. Goodbye!", hangup=True))
            return _xml(phone.twiml_say_and_listen(s, "Sorry, I didn't catch that. What can I help you with?"))
        phone.CALLS[sid]["silent"] = 0
        if len(history) >= phone.MAX_TURNS * 2:
            return _xml(phone.twiml_say_and_listen(s, "We've covered a lot. To go further, please book a call on our website or call 647-872-4666. Goodbye!", hangup=True))
        history.append({"role": "user", "content": speech[:1000]})
        try:
            result = await assistant.reply(history, mode="phone", channel="phone", caller_phone=params.get("From", ""))
            text = result.reply
        except anthropic.APIError:
            log.exception("Claude API error on phone call")
            text = "Sorry, I'm having trouble right now. Please call 647-872-4666 or visit ideationmax.com."
        history.append({"role": "assistant", "content": text})
        return _xml(phone.twiml_say_and_listen(s, text))

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

    return app

