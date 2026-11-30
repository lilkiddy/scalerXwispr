"""Optional Gemini integration. Everything here degrades to the rule-based path on any failure."""
import base64
import logging
import os

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from nlu import Extraction, mask_for_log, normalize_options

load_dotenv()
logger = logging.getLogger("xenon.llm")

SYSTEM_PROMPT = """You are the Orchestration Agent for a regional accessibility framework in Tamil Nadu.
You help citizens, especially the elderly and visually impaired, complete government form applications by voice.
Handle Tamil, English and mixed Tamil-English speech. Treat ambiguous input as a request for clarification.
Only discuss the form-filling task; politely refuse anything off-topic.
Never store or repeat sensitive personal data beyond what the current task needs."""


class FieldValue(BaseModel):
    field_id: str
    value: str


class ExtractionResult(BaseModel):
    values: list[FieldValue] = Field(default_factory=list, description="Form field values stated by the user.")
    answer: str = Field(default="", description="Short answer if the user asked a question about the form, else empty.")
    off_topic: bool = Field(default=False, description="True if the utterance is unrelated to the form task.")


class TermsAnalysis(BaseModel):
    summary: str = Field(description="Two simple sentences summarising the terms for an elderly user.")
    risks: list[str] = Field(default_factory=list, description="Short plain-language risks, one per item.")


class AudioTranscript(BaseModel):
    transcript: str = Field(
        default="",
        description="Exact verbatim speech transcription with all repeated words/digits preserved, or empty string if only silence/noise.",
    )


_llm = None
_llm_checked = False


def get_llm():
    """Returns a Gemini chat model, or None when no API key is configured."""
    global _llm, _llm_checked
    if _llm_checked:
        return _llm
    _llm_checked = True
    key = os.getenv("GOOGLE_API_KEY")
    if not key:
        logger.info("GOOGLE_API_KEY not set; LLM disabled (running in mock/rule-based mode)")
        return None
    from langchain_google_genai import ChatGoogleGenerativeAI

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    timeout = float(os.getenv("GEMINI_TIMEOUT", "20"))
    logger.info("Initializing Gemini model=%s timeout=%.1fs", model_name, timeout)
    _llm = ChatGoogleGenerativeAI(model=model_name, google_api_key=key, timeout=timeout, max_retries=1)
    return _llm


def llm_enabled() -> bool:
    return get_llm() is not None


def llm_extract(text: str, fields: list[dict], current: dict | None, lang: str) -> Extraction:
    """Extracts one or many field values from an utterance using Gemini."""
    from langchain_core.messages import HumanMessage, SystemMessage

    described = []
    for f in fields:
        entry = {
            "id": f["id"],
            "label": f.get("label"),
            "label_ta": f.get("label_ta"),
            "type": f.get("type"),
            "help": f.get("help"),
        }
        if f.get("type") == "select":
            entry["allowed_options"] = [
                {"value": o["value"], "label": o["label"], "label_ta": o["label_ta"]}
                for o in normalize_options(f)
            ]
        described.append(entry)

    prompt = (
        f"Language of the user: {lang}.\nFields still needed: {described}\n"
        f"Field currently being asked: {current['id'] if current else 'none'}\n"
        f"User said (from speech-to-text, may be Tamil, English, or mixed Tanglish): {text!r}\n\n"
        "Extract values for any fields the user stated. Convert spoken Tamil or English numbers, "
        "dates (e.g. '15 மார்ச் 1955' -> '1955-03-15'), spoken digit sequences, and rupee amounts "
        "(e.g. 'இருபதாயிரம்' -> '20000', 'ஒரு லட்சம்' -> '100000') into canonical formats: "
        "dates as YYYY-MM-DD, digits only for Aadhaar/mobile/bank_account, uppercase IFSC, "
        "select fields must use the option's 'value' key, numbers as plain integer digits without commas. "
        "Only fill 'answer' if the user explicitly asked a question; do not put formatting instructions in 'answer'. "
        "Mark off_topic if unrelated to the form. Do not guess missing values."
    )
    logger.debug(
        "llm_extract request lang=%s current=%s missing=%s text=%r",
        lang, current["id"] if current else None, [f["id"] for f in fields], text,
    )
    structured = get_llm().with_structured_output(ExtractionResult)
    result = structured.invoke([SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)])
    known = {f["id"] for f in fields}
    values = {v.field_id: v.value.strip() for v in result.values if v.field_id in known and v.value.strip()}
    masked = {k: mask_for_log(k, v) for k, v in values.items()}
    logger.debug(
        "llm_extract response values=%s answer=%r off_topic=%s",
        masked, result.answer.strip(), result.off_topic,
    )
    return Extraction(values=values, question_answer=result.answer.strip(), off_topic=result.off_topic)


def llm_analyze_terms(text: str, lang: str) -> tuple[str, list[str]]:
    from langchain_core.messages import HumanMessage, SystemMessage

    language = "Tamil" if lang == "ta" else "English"
    logger.debug("llm_analyze_terms request lang=%s chars=%d", lang, len(text))
    prompt = (
        f"Act as an advocate for the user. Read these terms and consent text and reply in {language}, "
        "in very simple spoken language for an elderly person. List predatory clauses, data sharing, "
        f"hidden liabilities or loopholes as risks.\n\nTERMS:\n{text[:12000]}"
    )
    structured = get_llm().with_structured_output(TermsAnalysis)
    result = structured.invoke([SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)])
    summary = result.summary.strip()
    risks = [r.strip() for r in result.risks if r.strip()]
    logger.debug("llm_analyze_terms response summary=%r risks=%s", summary, risks)
    return summary, risks


def llm_transcribe_audio(audio_bytes: bytes, mime_type: str, lang: str, hint: str = "") -> str:
    """Transcribes raw audio directly with Gemini so Tamil numbers and repetitions are preserved."""
    from langchain_core.messages import HumanMessage

    language = "Tamil (or mixed Tamil-English)" if lang == "ta" else "English (or Indian English)"
    hint_line = f"Context (the user is answering): {hint}. " if hint else ""
    prompt = (
        f"Transcribe this {language} speech audio verbatim. {hint_line}"
        "Write Tamil words in Tamil script (never phonetic English such as 'on' for 'ஆண்' or 'pen' for 'பெண்'). "
        "CRITICAL: Do NOT collapse, summarize, or omit repeated digits or repeated words. "
        "For example, if the speaker says '1 2 3 4' or 'ஒன்று இரண்டு மூன்று நாலு' three times, "
        "preserve every single repetition in the transcript (write digits as digits or exact spoken words). "
        "If there is only silence or background noise with no speech, set transcript to an empty string."
    )
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    logger.debug("llm_transcribe_audio bytes=%d mime=%s lang=%s hint=%r", len(audio_bytes), mime_type, lang, hint)
    structured = get_llm().with_structured_output(AudioTranscript)
    result = structured.invoke([
        HumanMessage(content=[
            {"type": "text", "text": prompt},
            {"type": "media", "data": b64, "mime_type": mime_type},
        ])
    ])
    transcript = result.transcript.strip()
    logger.debug("llm_transcribe_audio response transcript=%r", transcript)
    return transcript
