import asyncio
import json

import pytest

from app.booking import BookingStore
from app.llm import Assistant
from app.settings import load
from conftest import FakeOpenAI, oa_text, oa_tool

VISITOR = "visitor@example.com"


def provider_settings(monkeypatch, provider, key_var, model=""):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv(key_var, "k-test")
    monkeypatch.setenv("ASSISTANT_MODEL", model)
    return load()


@pytest.mark.parametrize("provider,key_var,default_model,base", [
    ("openai", "OPENAI_API_KEY", "gpt-6-luna", ""),
    ("gemini", "GEMINI_API_KEY", "gemini-3.8-flash", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    ("deepseek", "DEEPSEEK_API_KEY", "deepseek-flash", "https://api.deepseek.com"),
    ("claude", "ANTHROPIC_API_KEY", "claude-opus-5-5", ""),
])
def test_provider_settings(settings, monkeypatch, provider, key_var, default_model, base):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    s = provider_settings(monkeypatch, provider, key_var)
    assert s.provider == provider and s.api_key == "k-test" and s.chat_enabled
    assert s.model == default_model and s.base_url == base


def test_foreign_model_falls_back_to_provider_default(settings, monkeypatch):
    # An old .env with ASSISTANT_MODEL=claude-opus-5-5 must not break the gemini provider.
    s = provider_settings(monkeypatch, "gemini", "GEMINI_API_KEY", "claude-opus-5-5")
    assert s.model == "gemini-3.8-flash"
    s = provider_settings(monkeypatch, "openai", "OPENAI_API_KEY", "gpt-6.3-astra")
    assert s.model == "gpt-6.3-astra"


def test_unknown_provider_and_missing_key(settings, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "Google")
    assert load().provider == "gemini"
    monkeypatch.setenv("LLM_PROVIDER", "nonsense")
    assert load().provider == "claude"
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    assert not load().chat_enabled  # only the Anthropic key is set in the fixture


def test_real_clients_are_built_for_each_provider(settings, monkeypatch):
    for provider, var in [("openai", "OPENAI_API_KEY"), ("gemini", "GEMINI_API_KEY"), ("deepseek", "DEEPSEEK_API_KEY")]:
        s = provider_settings(monkeypatch, provider, var)
        client = Assistant(s, BookingStore(s)).client
        assert type(client).__name__ == "AsyncOpenAI"
        if s.base_url:
            assert str(client.base_url).rstrip("/") == s.base_url.rstrip("/")


@pytest.mark.parametrize("provider,key_var", [("openai", "OPENAI_API_KEY"), ("gemini", "GEMINI_API_KEY"), ("deepseek", "DEEPSEEK_API_KEY")])
def test_openai_compatible_tool_loop_books(settings, monkeypatch, provider, key_var):
    s = provider_settings(monkeypatch, provider, key_var)
    store = BookingStore(s)
    slot = store.describe_slots(store.available_slots(limit=1))[0]["start"]
    fake = FakeOpenAI([
        oa_tool("get_available_slots", {"from_date": "2026-12-14", "days": 3}, "c1"),
        oa_tool("book_appointment", {"kind": "demo", "start": slot, "name": "Ana Silva", "email": VISITOR, "phone": "", "notes": ""}, "c2"),
        oa_text("Booked!"),
    ])
    a = Assistant(s, store, client=fake)
    out = asyncio.run(a.reply([{"role": "user", "content": "book me a demo"}], mode="voice"))
    assert out.reply == "Booked!" and out.bookings and out.bookings[0]["kind"] == "demo"
    first, last = fake.calls[0], fake.calls[-1]
    assert first["model"] == s.model and first["tool_choice"] == "auto"
    assert first["messages"][0]["role"] == "system" and "PolyDial" in first["messages"][0]["content"]
    assert "spoken" in first["messages"][0]["content"]
    names = {t["function"]["name"] for t in first["tools"]}
    assert names == {"get_available_slots", "book_appointment"}
    if provider == "openai":
        assert first["reasoning_effort"] == "none" and first["max_completion_tokens"] == 600
        assert all(t["function"]["strict"] for t in first["tools"])
    else:
        assert "reasoning_effort" not in first and first["max_tokens"] == 600
        assert all("strict" not in t["function"] for t in first["tools"])
    tool_msgs = [m for m in last["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["c1", "c2"]
    assert json.loads(tool_msgs[1]["content"])["booked"] is True


def test_openai_compatible_bad_arguments_and_refusal(settings, monkeypatch):
    s = provider_settings(monkeypatch, "deepseek", "DEEPSEEK_API_KEY")
    fake = FakeOpenAI([oa_tool("get_available_slots", "{not json", "c1"), oa_text("Here are some times.")])
    out = asyncio.run(Assistant(s, BookingStore(s), client=fake).reply([{"role": "user", "content": "times?"}]))
    assert out.reply == "Here are some times."
    assert "not valid JSON" in fake.calls[1]["messages"][-1]["content"]

    from types import SimpleNamespace
    refusal = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, refusal="no", tool_calls=None))])
    out = asyncio.run(Assistant(s, BookingStore(s), client=FakeOpenAI([refusal])).reply([{"role": "user", "content": "x"}]))
    assert out.reply.startswith("Sorry, I can't help")
