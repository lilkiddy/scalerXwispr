import asyncio
import logging
import os

import edge_tts

logger = logging.getLogger("xenon.tts")
TTS_TIMEOUT_SECONDS = float(os.getenv("TTS_TIMEOUT", "10"))

# Neural voices per language. Override with TTS_VOICE_TA / TTS_VOICE_EN.
VOICES = {
    "ta": os.getenv("TTS_VOICE_TA", "ta-IN-PallaviNeural"),
    "en": os.getenv("TTS_VOICE_EN", "en-IN-NeerjaNeural"),
}


def rate_to_percent(rate: float) -> str:
    """Converts a speed multiplier (0.5-2.0) into edge-tts's "+20%" / "-30%" format."""
    rate = min(max(float(rate), 0.5), 2.0)
    return f"{round((rate - 1.0) * 100):+d}%"


async def _stream_once(text: str, voice: str, pct: str) -> bytes:
    communicate = edge_tts.Communicate(text, voice, rate=pct)
    chunks = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    audio = b"".join(chunks)
    if not audio:
        raise RuntimeError("Edge-TTS returned empty audio")
    return audio


async def synthesize_speech(text: str, lang: str = "en", rate: float = 1.0) -> bytes:
    """Converts text into spoken MP3 bytes using Microsoft Edge neural voices (with one retry)."""
    voice = VOICES.get(lang, VOICES["en"])
    pct = rate_to_percent(rate)
    logger.debug("synthesize_speech voice=%s rate=%s chars=%d", voice, pct, len(text))
    last_err = None
    for attempt in (1, 2):
        try:
            audio = await asyncio.wait_for(_stream_once(text, voice, pct), timeout=TTS_TIMEOUT_SECONDS)
            logger.debug("synthesize_speech produced %d bytes (attempt=%d)", len(audio), attempt)
            return audio
        except Exception as err:
            last_err = err
            logger.warning("synthesize_speech attempt %d failed (%s: %s)", attempt, type(err).__name__, err)
    raise last_err
