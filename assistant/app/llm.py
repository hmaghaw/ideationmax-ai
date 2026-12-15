"""The IdeationMax assistant: an AI model with the company knowledge base and booking tools.

LLM_PROVIDER in .env picks the model provider:
- claude (default): the Claude Messages API, claude-opus-5-5 at low effort, with
  server-side refusal fallback on.
- openai, gemini, deepseek: each provider's OpenAI-compatible Chat Completions API.
All of them run the same short manual tool loop (we host it, so voice and phone stay fast).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import anthropic
import openai

from .booking import KINDS, Booking, BookingError, BookingStore
from .settings import Settings

log = logging.getLogger("assistant")
# prompt.md and knowledge.md live in assistant/config/. docker compose mounts that folder,
# so editing them only needs `docker compose restart assistant`.
CONFIG_DIR = Path(os.environ.get("ASSISTANT_CONFIG_DIR") or Path(__file__).resolve().parents[1] / "config")


def _read_config(name: str) -> str:
    text = (CONFIG_DIR / name).read_text(encoding="utf-8")
    return re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()


def build_system_prompt() -> str:
    return f"{_read_config('prompt.md')}\n\n<knowledge_base>\n{_read_config('knowledge.md')}\n</knowledge_base>"


KNOWLEDGE = _read_config("knowledge.md")
MAX_TOOL_ROUNDS = 5



STYLE = {
    "text": "Format: plain conversational text for a small chat window, two to five short sentences or a short list. No headings, no tables.",
    "voice": "Format: your reply will be spoken aloud. Answer in one to three short spoken sentences. No lists, no markdown, no URLs read out letter by letter, no emoji. Say times like 'Tuesday at 2 PM'.",
    "phone": "Format: you are on a phone call. Answer in one to three short spoken sentences. No lists, no markdown, no emoji. The caller's phone number is known, so you don't need to ask for it.",
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_available_slots",
        "description": "List open appointment times (Toronto time) for an intro call, demo or proof of concept discussion. Call this before suggesting any time.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "from_date": {"type": "string", "description": "First day to look at, YYYY-MM-DD. Use today's date if the visitor gave none."},
                "days": {"type": "integer", "description": "How many days to look at, 1 to 14."},
            },
            "required": ["from_date", "days"],
            "additionalProperties": False,
        },
    },
    {
        "name": "book_appointment",
        "description": "Book a confirmed appointment. Only call after the visitor agreed to a specific time from get_available_slots and gave their name and contact.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": list(KINDS.keys()), "description": "intro_call, demo or poc"},
                "start": {"type": "string", "description": "The exact start value from get_available_slots."},
                "name": {"type": "string"},
                "email": {"type": "string", "description": "Visitor's email, or empty string if not given (phone bookings)."},
                "phone": {"type": "string", "description": "Visitor's phone number, or empty string."},
                "notes": {"type": "string", "description": "What they want to discuss, in a sentence. Empty string if nothing."},
            },
            "required": ["kind", "start", "name", "email", "phone", "notes"],
            "additionalProperties": False,
        },
    },
]


@dataclass
class TurnResult:
    reply: str
    bookings: list[dict] = field(default_factory=list)


class Assistant:
    def __init__(self, settings: Settings, store: BookingStore, client: Any | None = None, on_booked=None):
        self.s = settings
        self.store = store
        self.client = client or self._make_client(settings)
        self.on_booked = on_booked  # callback(Booking) for notifications
        self.system_static = build_system_prompt()  # read at start-up

    @staticmethod
    def _make_client(s: Settings):
        if s.provider == "claude":
            return anthropic.AsyncAnthropic(api_key=s.anthropic_api_key or None, max_retries=2, timeout=40)
        return openai.AsyncOpenAI(api_key=s.api_key or "missing", base_url=s.base_url or None, max_retries=2, timeout=40)

    def _details(self, mode: str, caller_phone: str = "") -> str:
        now_local = datetime.now(timezone.utc).astimezone(self.store.tz)
        offer = (
            f"The AI proof of concept offer is currently {self.s.offer_discount}% off for proofs of concept booked by {self.s.offer_end_date}."
            if self.s.offer_discount > 0 and self.s.offer_end_date >= now_local.date().isoformat()
            else "There is no discount offer running right now."
        )
        details = f"Current details:\n- Today is {now_local.strftime('%A, %B %-d, %Y')}, {now_local.strftime('%-I:%M %p')} Toronto time.\n- {offer}\n- {STYLE.get(mode, STYLE['text'])}"
        if caller_phone:
            details += f"\n- The caller's phone number is {caller_phone}."
        return details

    def _system(self, mode: str, caller_phone: str = "") -> list[dict]:
        # Stable knowledge first (cached), changing details after the breakpoint.
        return [
            {"type": "text", "text": self.system_static, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": self._details(mode, caller_phone)},
        ]

    def _run_tool(self, name: str, args: dict, channel: str, caller_phone: str, booked: list[Booking]) -> tuple[str, bool]:
        try:
            if name == "get_available_slots":
                try:
                    start = date.fromisoformat(str(args.get("from_date", "")))
                except ValueError:
                    start = None
                days = max(1, min(int(args.get("days") or 7), 14))
                slots = self.store.available_slots(from_date=start, days=days, limit=24)
                if not slots:
                    return json.dumps({"slots": [], "note": "No open times in that range. Try later dates or suggest calling 647-872-4666."}), False
                return json.dumps({"timezone": self.s.timezone, "minutes": self.s.slot_minutes, "slots": self.store.describe_slots(slots)}), False
            if name == "book_appointment":
                b = self.store.book(
                    kind=args.get("kind", "intro_call"), start=args.get("start", ""), name=args.get("name", ""),
                    email=args.get("email", ""), phone=args.get("phone") or caller_phone, notes=args.get("notes", ""), channel=channel,
                )
                booked.append(b)
                if self.on_booked:
                    try:
                        self.on_booked(b)
                    except Exception:  # notification problems never fail a booking
                        log.exception("booking notification failed")
                return json.dumps({"booked": True, **b.to_public(self.store.tz)}), False
            return json.dumps({"error": f"Unknown tool {name}"}), True
        except BookingError as e:
            return json.dumps({"error": str(e)}), True

    async def reply(self, history: list[dict], mode: str = "text", channel: str = "web", caller_phone: str = "") -> TurnResult:
        """history: [{"role": "user"|"assistant", "content": str}, ...] ending with the user's message."""
        if self.s.provider != "claude":
            return await self._reply_openai_compatible(history, mode, channel, caller_phone)
        messages: list[dict] = [{"role": m["role"], "content": m["content"]} for m in history]
        booked: list[Booking] = []
        max_tokens = 1500 if mode == "text" else 600
        for _ in range(MAX_TOOL_ROUNDS):
            response = await self.client.beta.messages.create(
                model=self.s.model,
                max_tokens=max_tokens,
                system=self._system(mode, caller_phone),
                tools=TOOLS,
                messages=messages,
                output_config={"effort": self.s.effort},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            if response.stop_reason == "refusal":
                return TurnResult("Sorry, I can't help with that. I'm happy to answer questions about IdeationMax, PolyDial or our offer, or book you a call.", [])
            if response.stop_reason == "tool_use":
                messages.append({"role": "assistant", "content": response.content})
                results = []
                for block in response.content:
                    if block.type == "tool_use":
                        content, is_error = await asyncio.to_thread(self._run_tool, block.name, dict(block.input or {}), channel, caller_phone, booked)
                        results.append({"type": "tool_result", "tool_use_id": block.id, "content": content, "is_error": is_error})
                messages.append({"role": "user", "content": results})
                continue
            if response.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": response.content})
                continue
            text = "".join(b.text for b in response.content if b.type == "text").strip()
            return TurnResult(text or "Sorry, I didn't catch that. Could you say it another way?", [b.to_public(self.store.tz) for b in booked])
        return TurnResult("Sorry, that took too many steps. Please try again, or call 647-872-4666.", [b.to_public(self.store.tz) for b in booked])

    # ---------- OpenAI, Gemini and DeepSeek (OpenAI-compatible Chat Completions) ----------

    async def _reply_openai_compatible(self, history: list[dict], mode: str, channel: str, caller_phone: str) -> TurnResult:
        strict = self.s.provider == "openai"
        tools = [
            {"type": "function", "function": {
                "name": t["name"], "description": t["description"], "parameters": t["input_schema"],
                **({"strict": True} if strict else {}),
            }}
            for t in TOOLS
        ]
        messages: list[dict] = [
            {"role": "system", "content": self.system_static + "\n\n" + self._details(mode, caller_phone)},
            *({"role": m["role"], "content": m["content"]} for m in history),
        ]
        booked: list[Booking] = []
        max_tokens = 1500 if mode == "text" else 600
        extra: dict[str, Any] = {}
        if self.s.provider == "openai":
            # On the newest OpenAI models, Chat Completions only calls functions with reasoning off.
            extra = {"max_completion_tokens": max_tokens, "reasoning_effort": "none"}
        else:
            extra = {"max_tokens": max_tokens}
        for _ in range(MAX_TOOL_ROUNDS):
            response = await self.client.chat.completions.create(
                model=self.s.model, messages=messages, tools=tools, tool_choice="auto", **extra,
            )
            msg = response.choices[0].message
            if getattr(msg, "refusal", None):
                return TurnResult("Sorry, I can't help with that. I'm happy to answer questions about IdeationMax, PolyDial or our offer, or book you a call.", [])
            calls = [c for c in (msg.tool_calls or []) if getattr(c, "type", "function") == "function"]
            if calls:
                messages.append({
                    "role": "assistant", "content": msg.content or None,
                    "tool_calls": [{"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"}} for c in calls],
                })
                for c in calls:
                    try:
                        args = json.loads(c.function.arguments or "{}")
                        if not isinstance(args, dict):
                            raise ValueError
                        content, _err = await asyncio.to_thread(self._run_tool, c.function.name, args, channel, caller_phone, booked)
                    except ValueError:
                        content = json.dumps({"error": "The tool arguments were not valid JSON. Please try again."})
                    messages.append({"role": "tool", "tool_call_id": c.id, "content": content})
                continue
            text = (msg.content or "").strip()
            return TurnResult(text or "Sorry, I didn't catch that. Could you say it another way?", [b.to_public(self.store.tz) for b in booked])
        return TurnResult("Sorry, that took too many steps. Please try again, or call 647-872-4666.", [b.to_public(self.store.tz) for b in booked])
