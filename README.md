# XENON: Voice Form Assistant for Tamil Nadu

A voice-first agent that helps citizens, especially the elderly and visually impaired, fill in complex government forms. The user speaks in **Tamil or English**. The agent reads the form, builds a checklist, collects and verifies the details by voice, **reads the legal terms and warns about risks**, and only fills in and submits the form after **explicit confirmation**.

Hackathon theme: Public infrastructure and civic services.

## How it works

```text
Browser (voice UI + form in iframe)  <-- WebSocket tool calls -->  FastAPI server
  mic -> /transcribe -> Gemini Audio STT (or Whisper fallback) -> Agent (state machine) -> Edge-TTS (or browser fallback) -> speaker
  Agent calls form tools (get_form_schema, highlight_field, fill_field, get_terms_text, set_consent, submit_form)
  through the browser, which runs them in the form page (WebMCP).
```

Conversation flow: inspect form -> checklist -> collect by voice (fields fill & highlight live as answered) -> documents check -> read-back and verify -> legal review with risk summary -> **confirm consent** -> **confirm submit**.

- **Code-enforced guardrails:** `set_consent` and `submit_form` are blocked in code unless the user has just confirmed (by voice or the on-screen YES button). See [form_agent.py](form_agent.py).
- **Privacy:** no database, no memory files, no `localStorage`. Values live only in server RAM for the session and in the form page, and are purged on END or after 30 minutes idle. Aadhaar and bank numbers are masked in read-backs and logs (set `LOG_LEVEL=INFO` to reduce debug logging).
- **Scope:** the agent only works on the form task; off-topic requests are declined.
- **Accessibility:** large controls, space-bar / hands-free microphone with silence auto-stop (2.2s), adjustable voice speed, Tamil UI, screen-reader friendly live regions, typed input fallback, browser `speechSynthesis` fallback if Edge-TTS fails.

## Run it (no API keys needed)

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows;  source .venv/bin/activate on Linux/macOS
pip install -r requirements.txt
python server.py
```

Open http://localhost:8000, choose a language and press START. Allow the microphone when asked (or use the typing box).

- **No key (default):** runs in built-in "mock" mode with local Faster-Whisper STT and rule-based understanding. Everything works offline except Edge-TTS (which falls back to browser `speechSynthesis`).
- **With Gemini (optional):** copy `.env.example` to `.env` and set `GOOGLE_API_KEY` for Gemini direct audio transcription (preserving Tamil digits/repetitions, with Faster-Whisper fallback), multi-field NLU extraction, and legal analysis. Check `GET /health` to verify `"llm": "gemini"`.
- The first voice request (or Docker build) downloads the Whisper `small` model (about 460 MB). Set `STT_MODEL=base` for something lighter.

Docker: `docker compose up --build`, then open http://localhost:8000. On WSL2/VPN setups with MTU < 1500, build with `docker build --network=host -t voice-agent:latest . && docker compose up` (the Compose bridge network is configured with `mtu: "1400"`).

Tests: `pip install pytest` then `python -m pytest tests -q`.

## Project layout

| Path | Purpose |
|---|---|
| `server.py` | FastAPI gateway: voice endpoints, WebSocket tool bridge, session purge |
| `form_agent.py` | Orchestration state machine and confirmation gates |
| `nlu.py` / `i18n.py` | Tamil and English understanding (numbers, dates, yes/no) and messages |
| `legal.py` / `llm_client.py` | Terms risk analysis; optional Gemini integration |
| `stt_service.py` / `tts_service.py` | Faster-Whisper (multilingual) and Edge-TTS (`ta-IN`, `en-IN`) |
| `static/` | Voice UI; `static/forms/` holds the target form pages |
| `docs/` | [Overview](docs/PROJECT_OVERVIEW.md), [interface contract](docs/INTERFACE_CONTRACT.md), [form task](docs/TASK_FORM_AND_WEBMCP.md); older docs are in `docs/legacy/` |

The target form is loaded from `static/forms/pension.html` (override with `?form=other.html`). `static/forms/_stub.html` is a minimal stand-in that implements the same tools.

## Roadmap

Sarvam AI for Tamil STT/TTS and code-mixed speech, document image reading with a vision model, real WebMCP in browsers that ship it, more forms.
