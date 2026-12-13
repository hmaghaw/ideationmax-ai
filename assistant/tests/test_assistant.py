import asyncio
import json
from datetime import date
from pathlib import Path

from app.booking import BookingStore
from app.llm import KNOWLEDGE, TOOLS, Assistant
from conftest import FakeClaude, resp, text, tool

VISITOR = "visitor@example.com"


def test_no_cppib_anywhere():
    here = Path(__file__).resolve()
    files = [here.parents[1] / "config" / "knowledge.md", here.parents[1] / "config" / "prompt.md", *here.parents[2].glob("site/**/*.html")]
    for f in files:
        body = f.read_text(encoding="utf-8").lower()
        assert "cppib" not in body and "canada pension" not in body, f


def test_knowledge_has_contact_offer_and_founder():
    for needle in ["647-872-4666", "@ideationmax.com", "linkedin.com/in/hanyelgaml", "Hany Elgaml", "proof of concept", "PolyDial", "KFUPM"]:
        assert needle in KNOWLEDGE


def test_request_shape(settings):
    fake = FakeClaude([resp("end_turn", text("Hello!"))])
    a = Assistant(settings, BookingStore(settings), client=fake)
    assert asyncio.run(a.reply([{"role": "user", "content": "hi"}])).reply == "Hello!"
    kw = fake.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    assert kw["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "50% off" in kw["system"][1]["text"]
    assert {t["name"] for t in kw["tools"]} == {"get_available_slots", "book_appointment"}
    assert all(t["strict"] for t in TOOLS)


def test_tool_loop_books_an_appointment(settings):
    store = BookingStore(settings)

    def pick_slot(kw):
        slots = json.loads(kw["messages"][-1]["content"][0]["content"])["slots"]
        return resp("tool_use", tool("book_appointment", {"kind": "demo", "start": slots[0]["start"], "name": "Ana Silva", "email": VISITOR, "phone": "", "notes": "restaurant phone orders"}, "tu_2"))

    fake = FakeClaude([
        resp("tool_use", tool("get_available_slots", {"from_date": date.today().isoformat(), "days": 14})),
        pick_slot,
        resp("end_turn", text("You're booked!")),
    ])
    r = asyncio.run(Assistant(settings, store, client=fake).reply([{"role": "user", "content": "Book me a demo, first slot is fine"}]))
    assert r.reply == "You're booked!"
    assert len(r.bookings) == 1 and r.bookings[0]["kind"] == "demo"
    assert store.upcoming()[0].email == VISITOR


def test_booking_error_goes_back_to_the_model(settings):
    fake = FakeClaude([
        resp("tool_use", tool("book_appointment", {"kind": "demo", "start": "2020-01-01T10:00:00+00:00", "name": "A", "email": VISITOR, "phone": "", "notes": ""})),
        lambda kw: resp("end_turn", text("error seen" if kw["messages"][-1]["content"][0]["is_error"] else "no error")),
    ])
    assert asyncio.run(Assistant(settings, BookingStore(settings), client=fake).reply([{"role": "user", "content": "book"}])).reply == "error seen"


def test_refusal_is_handled(settings):
    fake = FakeClaude([resp("refusal")])
    assert "can't help" in asyncio.run(Assistant(settings, BookingStore(settings), client=fake).reply([{"role": "user", "content": "x"}])).reply


def test_prompt_files_are_read_from_the_config_folder(settings, tmp_path, monkeypatch):
    import app.llm as llm
    (tmp_path / "prompt.md").write_text("<!-- note for Hany -->\nYou are a test assistant.", encoding="utf-8")
    (tmp_path / "knowledge.md").write_text("Fact: the sky is green.", encoding="utf-8")
    monkeypatch.setattr(llm, "CONFIG_DIR", tmp_path)
    a = Assistant(settings, BookingStore(settings), client=FakeClaude([]))
    assert a.system_static.startswith("You are a test assistant.")
    assert "note for Hany" not in a.system_static
    assert "<knowledge_base>\nFact: the sky is green.\n</knowledge_base>" in a.system_static


def test_shipped_prompt_has_the_rules():
    from app.llm import build_system_prompt
    p = build_system_prompt()
    assert p.startswith("You are the AI assistant on ideationmax.com") and "<!--" not in p
    assert "Never invent numbers" in p and "647-872-4666" in p
