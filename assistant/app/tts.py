"""Spoken answers for the website chat, made on the server (OpenAI text to speech).

Phone browsers often refuse to play the browser's own speech (speechSynthesis) when it starts after a
network call, and their voices vary a lot. An MP3 from here plays through one <audio> element that the
page unlocks on the visitor's tap, which works the same on iPhone, Android and laptops.
Needs OPENAI_API_KEY; without it the site falls back to the browser's speech.
"""
from __future__ import annotations

from collections import OrderedDict
from typing import Any

import openai

from .settings import Settings

MAX_CHARS = 1500
INSTRUCTIONS = "Speak warmly and clearly at a natural, friendly pace, like a helpful receptionist. Use the language of the text."


class Speech:
    def __init__(self, settings: Settings, client: Any | None = None):
        self.s = settings
        self.client = client
        if self.client is None and settings.tts_enabled:
            self.client = openai.AsyncOpenAI(api_key=settings.openai_api_key, max_retries=1, timeout=30)
        self._cache: OrderedDict[str, bytes] = OrderedDict()  # the same greeting or answer is often spoken twice

    async def mp3(self, text: str) -> bytes:
        text = " ".join(text.split())[:MAX_CHARS]
        key = f"{self.s.tts_model}|{self.s.tts_voice}|{text}"
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        extra = {"instructions": INSTRUCTIONS} if self.s.tts_model.startswith("gpt-") else {}
        r = await self.client.audio.speech.create(model=self.s.tts_model, voice=self.s.tts_voice, input=text, response_format="mp3", **extra)
        audio = r.content
        self._cache[key] = audio
        while len(self._cache) > 50:
            self._cache.popitem(last=False)
        return audio
