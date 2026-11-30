import io
import logging
import os

from faster_whisper import WhisperModel

logger = logging.getLogger("xenon.stt")

# Multilingual model (Tamil + English). "small" is a good accuracy/CPU-speed balance; override with STT_MODEL.
MODEL_SIZE = os.getenv("STT_MODEL", "small")
SUPPORTED_LANGUAGES = {"ta", "en"}
_model_instance = None


def get_stt_model() -> WhisperModel:
    """Lazy-loads and caches the Faster-Whisper model in memory."""
    global _model_instance
    if _model_instance is None:
        logger.info("Loading Faster-Whisper model (%s) on CPU with INT8 quantization...", MODEL_SIZE)
        _model_instance = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
        logger.info("Faster-Whisper model loaded.")
    return _model_instance


def transcribe_audio(audio_data: bytes | str, language: str | None = None) -> str:
    """
    Transcribes in-memory audio bytes (or a file path) into text.

    Args:
        audio_data: Raw audio bytes (WebM/Opus, WAV, MP3, ...) or a file path.
        language: "ta" or "en" to force the spoken language; anything else auto-detects.
    """
    if not audio_data:
        return ""

    model = get_stt_model()
    source = io.BytesIO(audio_data) if isinstance(audio_data, (bytes, bytearray)) else audio_data
    forced_lang = language if language in SUPPORTED_LANGUAGES else None
    segments, info = model.transcribe(
        source,
        beam_size=5,
        language=forced_lang,
        vad_filter=True,
        condition_on_previous_text=False,
    )
    text = " ".join(seg.text for seg in segments).strip()
    logger.debug("transcribe_audio lang=%s detected=%s text=%r", forced_lang, getattr(info, "language", None), text)
    return text
