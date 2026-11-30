# Project Overview: Voice Form-Filling Agent for Tamil Nadu

Read this first for the big picture. Your own task is in [TASK_FORM_AND_WEBMCP.md](./TASK_FORM_AND_WEBMCP.md); exact tool and message formats are in [INTERFACE_CONTRACT.md](./INTERFACE_CONTRACT.md).

## What we are building
A voice-first agent that helps citizens in Tamil Nadu, especially elderly and visually impaired people, fill in complex government forms. The user speaks in Tamil or English. The agent works out what the form needs, asks for the missing details, checks them, reads and summarises the legal terms, asks for explicit confirmation, and only then fills in and submits the form.

Hackathon theme: **Public infrastructure and civic services**.
Submission: public GitHub repo (must start **without secret keys**), YouTube demo (max 3 min), pitch deck PDF, optional live link.

## Architecture

```mermaid
flowchart LR
    User(("User\n(voice, Tamil/English)"))

    subgraph Browser["Browser (static/)"]
        UI["Voice UI\nmic, speaker, speed slider,\nchecklist, confirm dialog"]
        subgraph Frame["iframe: pension.html"]
            Form["Pension form + terms text"]
            Tools["WebMCP tools\nget_form_schema, fill_field,\nget_terms_text, set_consent,\nsubmit_form"]
        end
    end

    subgraph Server["Python server (FastAPI)"]
        STT["STT\n(Gemini audio or Whisper)"]
        Agent["Agent core\nstate machine, NLU,\nconfirmation gate, legal sub-agent"]
        TTS["TTS\n(Edge-TTS + retry)"]
    end

    LLM["LLM\n(Gemini, or mock mode with no key)"]

    User <--> UI
    UI -- "audio" --> STT --> Agent
    Agent <--> LLM
    Agent --> TTS -- "mp3 (or browser fallback)" --> UI
    Agent <-. "WebSocket: tool_call / tool_result" .-> UI
    UI <-- "calls tools in iframe" --> Tools
    Tools <--> Form
```

## End-to-end flow

The server never sees the form's HTML. It only sends tool calls; the browser runs them inside the iframe and sends back JSON results.

```mermaid
sequenceDiagram
    autonumber
    actor U as User (voice)
    participant UI as Voice UI (app.js)
    participant F as Form iframe (pension.html + WebMCP tools)
    participant S as Server (FastAPI)
    participant A as Agent core (FormSession)

    Note over F: On page load, the form registers its tools in window.__webmcpTools
    U->>UI: Picks language (Tamil/English), clicks Start
    UI->>S: POST /session/start, then opens WebSocket /ws/{sid}
    S->>A: New FormSession (state in RAM only)

    rect rgb(235,245,255)
    Note over A,F: 1. Inspect
    A->>S: call get_form_schema
    S->>UI: WS tool_call {get_form_schema}
    UI->>F: __webmcpTools.get_form_schema.execute()
    F-->>UI: JSON: fields [{id, label, label_ta, type, required, pattern, options, help}], required_documents
    UI-->>S: WS tool_result
    S-->>A: schema
    A->>UI: checklist + highlight_field + first question (text + TTS mp3)
    end

    rect rgb(240,255,240)
    Note over U,A: 2. Collect & live fill (one or more fields per turn)
    U->>UI: Speaks the answer
    UI->>S: POST /transcribe (audio)
    S->>S: Gemini audio STT (with Faster-Whisper fallback)
    S->>A: handle(text)
    A->>A: NLU parse + validate (pattern, date, option); reports digit count on invalid numeric fields
    A->>UI: WS tool_call fill_field + highlight_field (updates form live in green)
    UI->>F: execute(): sets input, fires change event
    F-->>UI: {ok:true} or {ok:false, error}
    A-->>UI: highlight next field + next question (spoken)
    end

    rect rgb(255,250,230)
    Note over U,A: 3. Documents and read-back
    A-->>U: "Do you have Aadhaar, bank passbook...?"
    A-->>U: Reads all answers back (Aadhaar & bank masked)
    U->>A: "Yes, correct" (or corrects a field)
    end

    rect rgb(245,240,255)
    Note over A,F: 4. Final sync before terms
    loop each field
        A->>UI: WS tool_call fill_field {field_id, value}
        UI->>F: execute(): verifies DOM state matches
        F-->>UI: {ok:true} or {ok:false, error}
        UI-->>A: tool_result (on error, agent asks user again)
    end
    end

    rect rgb(255,240,240)
    Note over A,F: 5. Legal review + consent + submit (gated in code)
    A->>F: get_terms_text (via UI)
    F-->>A: terms text
    A->>A: Legal analyser finds risky clauses
    A-->>U: Speaks a simple risk summary
    A->>UI: confirm_request (set_consent)
    U->>A: Yes (voice or button)
    A->>F: set_consent {accepted:true}
    A->>UI: confirm_request (submit_form)
    U->>A: Yes
    A->>F: submit_form
    F-->>A: {ok:true, reference_no}
    A-->>U: "Submitted. Reference number ..."
    end

    U->>UI: Ends or closes tab
    UI->>S: /session/end (sendBeacon)
    S->>A: purge() wipes all values from RAM
```

If the user says **No** at either confirmation, nothing is ticked or submitted. `set_consent` and `submit_form` are refused by the agent's code unless the user has just confirmed.

## How one conversation runs
1. **Inspect:** the agent calls `get_form_schema` and learns which fields are mandatory and which documents are needed.
2. **Checklist:** it builds a step-by-step list and shows it in the UI.
3. **Collect & live fill:** it highlights the active field, asks for missing items by voice (supporting multi-field utterances), fills each valid field into the form immediately, and re-asks invalid/ambiguous answers (including the heard digit count for Aadhaar/mobile/bank).
4. **Documents and verify:** it asks about the required documents, then reads every answer back (Aadhaar and bank numbers masked) and waits for the user to confirm or correct.
5. **Sync:** it re-syncs fields with `fill_field` before legal review. If a tool fails, it asks the user for that field again.
6. **Legal review:** it calls `get_terms_text`, finds risky clauses and speaks a simple summary of them.
7. **Confirm and submit:** it asks for an explicit yes before `set_consent`, then again before `submit_form`. This is enforced in code, not only in the prompt.

## Who does what

| Person | Owns |
|---|---|
| **Praveen** | Agent core, WebSocket bridge, voice UI (reusing the existing UI, STT and TTS) |
| **Teammate** | Mock pension form and WebMCP tools; later the pitch deck and demo script |

## Rules for everyone
- **Privacy:** no persistent PII (Aadhaar, bank details) may be stored or cached. No `localStorage`, no external server calls with form values, and sensitive values (`aadhaar`, `bank_account`) are masked in read-backs and logs.
- **No secret keys** in the repo. Never commit `.env`.
- The agent only works through the tools; it never reads or edits the DOM itself.
