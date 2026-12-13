"""Twilio phone line: callers talk to the same assistant. Twilio sends speech as text
(<Gather input="speech">), we answer with <Say>, and loop until the caller hangs up."""
from __future__ import annotations

import time
from xml.sax.saxutils import escape

from twilio.request_validator import RequestValidator

from .settings import Settings

CALLS: dict[str, dict] = {}  # CallSid -> {"history": [...], "seen": ts}
CALL_TTL = 2 * 3600
MAX_TURNS = 20


def valid_signature(s: Settings, path: str, params: dict, signature: str) -> bool:
    if not s.twilio_auth_token or not signature:
        return False
    return RequestValidator(s.twilio_auth_token).validate(s.public_base_url + path, params, signature)


def _prune() -> None:
    cutoff = time.time() - CALL_TTL
    for sid in [k for k, v in CALLS.items() if v["seen"] < cutoff]:
        CALLS.pop(sid, None)


def history_for(call_sid: str) -> list[dict]:
    _prune()
    entry = CALLS.setdefault(call_sid, {"history": [], "seen": time.time()})
    entry["seen"] = time.time()
    return entry["history"]


def twiml_say_and_listen(s: Settings, text: str, hangup: bool = False) -> str:
    say = f'<Say voice="{escape(s.twilio_voice)}" language="{escape(s.twilio_language)}">{escape(text)}</Say>'
    if hangup:
        return f'<?xml version="1.0" encoding="UTF-8"?><Response>{say}<Hangup/></Response>'
    gather = (
        f'<Gather input="speech" action="/twilio/gather" method="POST" speechTimeout="auto" '
        f'language="{escape(s.twilio_language)}" actionOnEmptyResult="true">{say}</Gather>'
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{gather}<Redirect method="POST">/twilio/gather</Redirect></Response>'


GREETING = (
    "Hi, you've reached the IdeationMax AI assistant, powered by PolyDial. "
    "I can tell you about our services, our AI proof of concept offer, or book you a call or a demo. How can I help?"
)
