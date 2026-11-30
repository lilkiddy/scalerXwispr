import asyncio
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, File, Header, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

import llm_client
from form_agent import LLM_TIMEOUT_SECONDS, FormSession
from stt_service import transcribe_audio
from tts_service import synthesize_speech

LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.DEBUG),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
# Keep noisy third-party HTTP/multipart parsers at INFO while xenon.* logs at LOG_LEVEL.
for _noisy in ("httpcore", "httpx", "python_multipart", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.INFO)
logger = logging.getLogger("xenon.server")

SESSION_TTL_SECONDS = 30 * 60
sessions: dict[str, FormSession] = {}


def get_session(session_id: str) -> FormSession:
    session = sessions.get(session_id)
    if session is None:
        session = sessions[session_id] = FormSession(session_id)
    return session


async def purge_idle_sessions() -> None:
    """Drops idle sessions so no form data lingers after the user walks away."""
    while True:
        await asyncio.sleep(60)
        cutoff = time.time() - SESSION_TTL_SECONDS
        for sid in [s for s, sess in sessions.items() if sess.last_active < cutoff]:
            sessions.pop(sid).purge()


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(purge_idle_sessions())
    yield
    task.cancel()


app = FastAPI(title="Voice Form-Filling Agent", lifespan=lifespan)


@app.middleware("http")
async def no_cache_static(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.mount("/static", StaticFiles(directory="static"), name="static")


def reply(session: FormSession, text: str, **extra) -> JSONResponse:
    return JSONResponse(content={"ai_response": text, "lang": session.lang, "phase": session.phase, **extra})


@app.get("/")
async def serve_ui():
    return FileResponse("static/index.html")


@app.get("/health")
async def health():
    return {"status": "ok", "llm": "gemini" if llm_client.llm_enabled() else "mock"}


@app.websocket("/ws/{session_id}")
async def bridge(ws: WebSocket, session_id: str):
    """Carries tool calls to the browser (which runs them inside the form iframe) and returns results."""
    await ws.accept()
    logger.info("[%s] WebSocket connected", session_id)
    session = get_session(session_id)
    session.ws = ws
    try:
        while True:
            message = await ws.receive_json()
            logger.debug("[%s] WS <- %s", session_id, message)
            if message.get("type") == "tool_result":
                session.receive_tool_result(message.get("call_id", ""), message.get("result", {}))
    except WebSocketDisconnect:
        logger.info("[%s] WebSocket disconnected", session_id)
    finally:
        if session.ws is ws:
            session.ws = None


@app.post("/session/start")
async def start_session(body: dict):
    session = get_session(body.get("session_id") or uuid.uuid4().hex)
    logger.info("[%s] POST /session/start lang=%s mode=%s llm=%s", session.id, body.get("lang"), body.get("mode"), "gemini" if llm_client.llm_enabled() else "mock")
    text = await session.start(body.get("lang", "en"), body.get("mode", "simple"))
    return reply(session, text, session_id=session.id)


@app.post("/session/end")
async def end_session(sid: str = "", x_session_id: str = Header(default="")):
    """Purges all data for a session. `sid` allows navigator.sendBeacon, which cannot set headers."""
    target = sid or x_session_id
    logger.info("[%s] POST /session/end", target)
    session = sessions.pop(target, None)
    if session:
        session.purge()
    return {"status": "purged"}


@app.post("/chat")
async def chat(body: dict, x_session_id: str = Header(default="")):
    logger.debug("[%s] POST /chat lang=%s text=%r", x_session_id, body.get("lang"), body.get("text", ""))
    session = get_session(x_session_id)
    text = await session.handle(body.get("text", ""), body.get("lang"))
    return reply(session, text)


@app.post("/confirm")
async def confirm(body: dict, x_session_id: str = Header(default="")):
    logger.info("[%s] POST /confirm confirm_id=%s accepted=%s", x_session_id, body.get("confirm_id"), body.get("accepted"))
    session = get_session(x_session_id)
    text = await session.resolve_confirmation(body.get("confirm_id", ""), bool(body.get("accepted")))
    return reply(session, text)


def _audio_mime(file: UploadFile) -> str:
    mime = (file.content_type or "audio/webm").split(";")[0].strip().lower()
    if not mime or mime == "application/octet-stream":
        ext = (file.filename or "").rsplit(".", 1)[-1].lower()
        return {"ogg": "audio/ogg", "mp4": "audio/mp4", "wav": "audio/wav", "mp3": "audio/mpeg"}.get(ext, "audio/webm")
    return mime


@app.post("/transcribe")
async def transcribe_and_respond(
    file: UploadFile = File(...),
    x_session_id: str = Header(default=""),
    x_lang: str = Header(default="en"),
):
    """Speech -> text -> agent."""
    session = get_session(x_session_id)
    audio_bytes = await file.read()
    mime_type = _audio_mime(file)
    if not audio_bytes:
        user_text = ""
    elif llm_client.llm_enabled():
        hint = session.current_hint()
        try:
            user_text = await asyncio.wait_for(
                asyncio.to_thread(llm_client.llm_transcribe_audio, audio_bytes, mime_type, x_lang, hint),
                timeout=LLM_TIMEOUT_SECONDS,
            )
        except Exception:
            logger.exception("[%s] Gemini audio transcription failed; falling back to Whisper", x_session_id)
            user_text = await asyncio.to_thread(transcribe_audio, audio_bytes, x_lang)
    else:
        user_text = await asyncio.to_thread(transcribe_audio, audio_bytes, x_lang)
    logger.info("[%s] [voice] %d audio bytes (%s) -> %d chars transcribed: %r", x_session_id, len(audio_bytes), mime_type, len(user_text), user_text)
    ai_text = await session.handle(user_text, x_lang)
    return reply(session, ai_text, transcription=user_text)


@app.post("/synthesize")
async def synthesize_endpoint(body: dict):
    text = (body.get("text") or "").strip()
    if not text:
        return Response(content=b"", media_type="audio/mpeg")
    audio = await synthesize_speech(text, body.get("lang", "en"), body.get("rate", 1.0))
    return Response(content=audio, media_type="audio/mpeg")


if __name__ == "__main__":
    uvicorn.run("server:app", host="0.0.0.0", port=8000, log_level=LOG_LEVEL.lower())
