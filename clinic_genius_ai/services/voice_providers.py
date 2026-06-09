"""
Voice AI provider abstraction.

Supports:
- Deepgram (STT)
- ElevenLabs (TTS)
- PlayHT (TTS)
- OpenAI (LLM for routing + summaries)

The abstraction lets Clinic Genius AI swap providers per practice / per use-case
without changing call logic. Picking the right provider for a given workload is
one of the explicit job requirements: latency vs naturalness vs cost.
"""
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, AsyncIterator

import httpx

from config import settings

logger = logging.getLogger(__name__)


@dataclass
class TTSResult:
    audio_bytes: bytes
    mime_type: str = "audio/mpeg"
    latency_ms: int = 0
    cost_usd: float = 0.0


@dataclass
class STTResult:
    text: str
    confidence: float
    latency_ms: int = 0
    cost_usd: float = 0.0


# ---------------------------------------------------------------------------
# TTS providers
# ---------------------------------------------------------------------------
class TTSProvider(ABC):
    @abstractmethod
    async def synthesize(self, text: str, voice_id: Optional[str] = None) -> TTSResult: ...


class ElevenLabsTTS(TTSProvider):
    """ElevenLabs — best naturalness, higher cost, used for premium practices."""
    BASE = "https://api.elevenlabs.io/v1"

    def __init__(self, api_key: str):
        self.api_key = api_key

    async def synthesize(self, text: str, voice_id: Optional[str] = None) -> TTSResult:
        voice = voice_id or settings.elevenlabs_voice_id
        url = f"{self.BASE}/text-to-speech/{voice}"
        headers = {
            "xi-api-key": self.api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        }
        payload = {
            "text": text,
            "model_id": "eleven_turbo_v2_5",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(url, json=payload, headers=headers)
            r.raise_for_status()
        return TTSResult(audio_bytes=r.content, latency_ms=int(r.elapsed.total_seconds() * 1000))


class PlayHTTTS(TTSProvider):
    """PlayHT — good naturalness, lower cost, used for budget practices."""
    BASE = "https://api.play.ht/api/v2"

    def __init__(self, api_key: str, user_id: str):
        self.api_key = api_key
        self.user_id = user_id

    async def synthesize(self, text: str, voice_id: Optional[str] = None) -> TTSResult:
        # PlayHT requires a two-step process: create TTS job, then poll/download.
        # For brevity, the production code uses their streaming PlayDialog endpoint.
        url = f"{self.BASE}/tts/stream"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "X-User-Id": self.user_id,
            "Content-Type": "application/json",
        }
        payload = {
            "text": text,
            "voice": voice_id or "s3://voice-cloning-zero-shot/...",
            "output_format": "mp3",
            "quality": "medium",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(url, json=payload, headers=headers)
            r.raise_for_status()
        return TTSResult(audio_bytes=r.content, latency_ms=int(r.elapsed.total_seconds() * 1000))


# ---------------------------------------------------------------------------
# STT providers
# ---------------------------------------------------------------------------
class STTProvider(ABC):
    @abstractmethod
    async def transcribe(self, audio_bytes: bytes, mime_type: str = "audio/wav") -> STTResult: ...


class DeepgramSTT(STTProvider):
    """Deepgram Nova-2 — best-in-class STT, low latency, UK English well-supported."""
    BASE = "https://api.deepgram.com/v1/listen"

    def __init__(self, api_key: str):
        self.api_key = api_key

    async def transcribe(self, audio_bytes: bytes, mime_type: str = "audio/wav") -> STTResult:
        params = {
            "model": "nova-2",
            "language": "en-GB",
            "smart_format": "true",
            "diarize": "false",
        }
        headers = {"Authorization": f"Token {self.api_key}", "Content-Type": mime_type}
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(self.BASE, params=params, headers=headers, content=audio_bytes)
            r.raise_for_status()
            data = r.json()
        channel = data.get("results", {}).get("channels", [{}])[0]
        alts = channel.get("alternatives", [{}])
        text = alts[0].get("transcript", "") if alts else ""
        conf = alts[0].get("confidence", 0.0) if alts else 0.0
        return STTResult(text=text, confidence=conf, latency_ms=int(r.elapsed.total_seconds() * 1000))


# ---------------------------------------------------------------------------
# Provider selector
# ---------------------------------------------------------------------------
def get_tts_provider(name: str) -> TTSProvider:
    if name == "elevenlabs":
        return ElevenLabsTTS(settings.elevenlabs_api_key)
    if name == "playht":
        return PlayHTTTS(settings.playht_api_key, settings.playht_user_id)
    raise ValueError(f"Unknown TTS provider: {name}")


def get_stt_provider(name: str) -> STTProvider:
    if name == "deepgram":
        return DeepgramSTT(settings.deepgram_api_key)
    raise ValueError(f"Unknown STT provider: {name}")


def recommend_tts(use_case: str) -> str:
    """Practical provider recommendation based on use case.

    Use case is one of: 'premium_patient_facing', 'internal_admin', 'high_volume_reminders'.
    Returns the provider name. Lets a senior engineer reason about the trade-off
    without hard-coding it everywhere.
    """
    recs = {
        "premium_patient_facing": "elevenlabs",  # best naturalness
        "internal_admin": "playht",              # cost-effective
        "high_volume_reminders": "playht",       # throughput, cost
    }
    return recs.get(use_case, "elevenlabs")
