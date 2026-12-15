import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def text(t):
    return SimpleNamespace(type="text", text=t)


def tool(name, args, id_="tu_1"):
    return SimpleNamespace(type="tool_use", name=name, input=args, id=id_)


def resp(stop, *blocks):
    return SimpleNamespace(stop_reason=stop, content=list(blocks))


class FakeClaude:
    """Stands in for anthropic.AsyncAnthropic: returns scripted responses and records requests."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **kw):
        self.calls.append(kw)
        step = self.script.pop(0)
        return step(kw) if callable(step) else step


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith(("BOOKING_", "TWILIO_", "SMTP_", "ANTHROPIC_", "ASSISTANT_", "OFFER_", "ADMIN_", "LLM_", "OPENAI_", "GEMINI_", "DEEPSEEK_", "GOOGLE_")):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BOOKING_DB", str(tmp_path / "b.db"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("BOOKING_MIN_NOTICE_HOURS", "0")
    monkeypatch.setenv("ADMIN_TOKEN", "admin-secret")
    from app.settings import load
    return load()


class FakeOpenAI:
    """Stands in for openai.AsyncOpenAI (also used for Gemini and DeepSeek): scripted chat completions."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kw):
        self.calls.append({**kw, "messages": [dict(m) for m in kw["messages"]]})
        step = self.script.pop(0)
        return step(kw) if callable(step) else step


def oa_text(t):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=t, refusal=None, tool_calls=None))])


def oa_tool(name, args, id_="call_1"):
    import json
    call = SimpleNamespace(id=id_, type="function", function=SimpleNamespace(name=name, arguments=json.dumps(args) if not isinstance(args, str) else args))
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, refusal=None, tool_calls=[call]))])
