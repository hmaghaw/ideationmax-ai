from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.main import create_app
from conftest import FakeClaude, resp, text

VISITOR = "visitor@example.com"


def client_for(settings, script=()):
    return TestClient(create_app(settings, client=FakeClaude(script)))


def test_config_reports_features(settings):
    assert client_for(settings).get("/api/config").json()["chat"] is True
    settings.anthropic_api_key = ""
    assert client_for(settings).get("/api/config").json() == {"chat": False, "voice": False, "booking": True, "phone": "", "tts": False, "timezone": "America/Toronto", "slotMinutes": 30}


def test_chat_endpoint(settings):
    c = client_for(settings, [resp("end_turn", text("We build AI products."))])
    r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "What do you do?"}], "mode": "voice"})
    assert r.status_code == 200 and r.json()["reply"] == "We build AI products."


def test_chat_disabled_without_key(settings):
    settings.anthropic_api_key = ""
    assert client_for(settings).post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 503


def test_chat_validates_input(settings):
    c = client_for(settings)
    assert c.post("/api/chat", json={"messages": []}).status_code == 422
    assert c.post("/api/chat", json={"messages": [{"role": "system", "content": "x"}]}).status_code == 422


def test_form_booking_and_admin(settings):
    c = client_for(settings)
    slot = c.get("/api/slots").json()["slots"][0]["start"]
    assert c.post("/api/book", json={"start": slot, "name": "A", "email": VISITOR}).status_code == 400  # no consent
    ok = c.post("/api/book", json={"kind": "demo", "start": slot, "name": "Ana", "email": VISITOR, "consent": True})
    assert ok.status_code == 200, ok.text
    assert c.post("/api/book", json={"kind": "demo", "start": slot, "name": "Bo", "email": VISITOR, "consent": True}).status_code == 409
    ics = c.get(f"/api/bookings/{ok.json()['id']}.ics")
    assert ics.status_code == 200 and "VEVENT" in ics.text
    assert c.get("/api/admin/bookings").status_code == 401
    listed = c.get("/api/admin/bookings", headers={"Authorization": "Bearer admin-secret"}).json()["bookings"]
    assert listed[0]["email"] == VISITOR


def _signed(settings, path, params):
    sig = RequestValidator(settings.twilio_auth_token).compute_signature(settings.public_base_url + path, params)
    return {"X-Twilio-Signature": sig}


def test_twilio_rejects_unsigned_and_answers_signed(settings):
    settings.twilio_auth_token = "tw-secret"
    settings.twilio_phone_number = "+16475550100"
    c = client_for(settings, [resp("end_turn", text("We offer AI proofs of concept."))])
    params = {"CallSid": "CA1", "From": "+14165550123"}
    assert c.post("/twilio/voice", data=params).status_code == 403
    r = c.post("/twilio/voice", data=params, headers=_signed(settings, "/twilio/voice", params))
    assert r.status_code == 200 and "<Gather" in r.text and "IdeationMax" in r.text
    params2 = {**params, "SpeechResult": "What do you offer?"}
    r2 = c.post("/twilio/gather", data=params2, headers=_signed(settings, "/twilio/gather", params2))
    assert "We offer AI proofs of concept." in r2.text and "<Say" in r2.text
    assert c.get("/api/config").json()["phone"] == "+16475550100"


def test_twilio_off_when_not_configured(settings):
    assert client_for(settings).post("/twilio/voice", data={"CallSid": "CA1"}).status_code == 403


class FakeSpeech:
    def __init__(self):
        self.calls = []
        from types import SimpleNamespace
        self.audio = SimpleNamespace(speech=SimpleNamespace(create=self._create))

    async def _create(self, **kw):
        self.calls.append(kw)
        from types import SimpleNamespace
        return SimpleNamespace(content=b"ID3fake-mp3")


def test_tts_off_without_openai_key(settings):
    c = client_for(settings)
    assert c.get("/api/config").json()["tts"] is False
    assert c.post("/api/tts", json={"text": "Hello"}).status_code == 503


def test_tts_returns_mp3_and_caches(settings):
    settings.openai_api_key = "sk-test"
    fake = FakeSpeech()
    c = TestClient(create_app(settings, client=FakeClaude([]), tts_client=fake))
    assert c.get("/api/config").json()["tts"] is True
    for _ in range(2):
        r = c.post("/api/tts", json={"text": "Hello   there"})
        assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"ID3fake-mp3"
    assert len(fake.calls) == 1
    assert fake.calls[0]["input"] == "Hello there" and fake.calls[0]["model"] == "gpt-4o-mini-tts" and "instructions" in fake.calls[0]


def test_tts_can_be_turned_off(settings):
    settings.openai_api_key = "sk-test"
    settings.tts_setting = "off"
    assert client_for(settings).get("/api/config").json()["tts"] is False
