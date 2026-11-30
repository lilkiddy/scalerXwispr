# Pension Form + WebMCP: Progress and Remaining Work

Part of the hackathon project **Voice Form-Filling Agent for Tamil Nadu** (theme: public infrastructure and civic services).
This folder covers the **Form/WebMCP** half of the task split. The agent, WebSocket bridge and voice UI belong to the other half (Praveen).

Specs this work follows (kept outside the repo for now):
- `PROJECT_OVERVIEW.md`: the big picture
- `INTERFACE_CONTRACT.md`: exact tool and message formats (sections 1-2 are this half)
- `TASK_FORM_AND_WEBMCP.md`: the task and its "done when" list

How to run and test everything below: [TESTING.md](./TESTING.md).

---

## 1. Where this half fits

```mermaid
flowchart LR
    User(("User<br/>voice, Tamil/English"))
    subgraph Browser
        UI["Voice UI<br/>(Praveen)"]
        subgraph Frame["iframe: pension.html (this work)"]
            Form["Form + terms"]
            Tools["7 WebMCP tools"]
        end
    end
    Agent["Agent core + bridge<br/>(Praveen)"]
    Harness["MCP test harness<br/>(this work)"]
    Claude["Claude<br/>(testing only)"]

    User <--> UI
    Agent <-. "WebSocket tool_call / tool_result" .-> UI
    UI --> Tools --> Form
    Claude <--> Harness --> Tools
```

The agent never touches the DOM. It only calls the tools. The MCP harness is a stand-in for the agent so the tools can be exercised end to end before the bridge exists.

---

## 2. Done

### 2.1 Mock pension form: `static/forms/`

| File | What it contains |
|---|---|
| `pension.html` | The 12 contract fields, required documents list, terms and privacy section, success panel, and a "demo, not an official website" banner |
| `pension.js` | Validation, demo highlighting, and the 7 tools |
| `pension.css` | Large text (20px base), high contrast, visible focus, reduced-motion support, mobile layout |

- **Fields** (ids are stable, as agreed in the contract): `scheme_type`, `full_name`, `dob`, `gender`, `aadhaar`, `mobile`, `address`, `district`, `bank_account`, `ifsc`, `annual_income`, `consent`.
- **Every field has an English label and a Tamil label.** Dropdown options and documents carry Tamil labels too.
- **Validation:**
  - Aadhaar must be exactly 12 digits.
  - Mobile must be 10 digits starting with 6 to 9.
  - Bank account must be 9 to 18 digits.
  - IFSC must match `^[A-Z]{4}0[A-Z0-9]{6}$`.
  - Date of birth must be a real past date (it rejects dates like 30 Feb).
  - Income must be a whole number of rupees, 0 or more.
  - Name and address have length limits.
  - Dropdowns only accept listed options.
- **Required documents:** Aadhaar card, age proof, bank passbook, income certificate.
- **Terms with clauses for the legal sub-agent to flag:**
  - Clause 4 shares Aadhaar, bank details and mobile with private financial firms and *marketing agencies*.
  - Clause 5 keeps data indefinitely, with no right to deletion.
  - Clause 6 is a broad liability waiver that gives up any right to compensation.
- **Demo visuals:**
  - A filled field turns green with a ✓.
  - An invalid field turns red with a message.
  - The field being worked on gets an orange outline and scrolls into view.
- **Mock submit:** shows a reference number (`TNP-YYYY-NNNNNN`), sends nothing anywhere, and locks the form.

### 2.2 WebMCP tools (contract section 2)

Each tool is registered with the contract's `registerTool` helper. It goes into the `window.__webmcpTools` fallback registry, and also into `navigator.modelContext` when the browser supports it.

| Tool | Behaviour |
|---|---|
| `get_form_schema` | Built **from the DOM**, not hard-coded. Returns id, label, label_ta, type, required, pattern, help, options, section, plus required_documents |
| `fill_field` | Cleans up the value, validates it, writes it, fires `input`/`change`, and scrolls to the field. Refuses `consent` with `consent_required` |
| `get_form_state` | Returns `filled`, `missing_required` and `errors` as **ids and messages only, never values** |
| `get_terms_text` | Full terms text, in English |
| `set_consent` | Ticks or unticks consent. Accepts booleans only |
| `highlight_field` | Scrolls to a field and outlines it |
| `submit_form` | Checks in order: `required_missing`, then `invalid_value`, then `consent_required`. On success returns `{ ok, reference_no }` |

- No tool ever throws. Each one is wrapped and returns `{ ok: false, error: { code, message } }`, with `internal` as the catch-all code.
- Any tool that changes the form returns `not_ready` once the form has been submitted.

**Additions beyond the contract (Praveen needs to know about these):**
1. `fill_field` cleans up spoken-style input:
   - `"1111 2222 3333"` becomes `111122223333`
   - `"98765-43210"` becomes `9876543210`
   - `"₹48,000"` becomes `48000`
   - `sbin0001234` becomes `SBIN0001234`
2. For dropdowns, `fill_field` accepts the option value, its English label or its Tamil label (`"பெண்"` becomes `female`).
3. `get_form_schema` adds Tamil labels for options and documents, plus a `settable_via_fill_field` flag on each field.
4. `get_form_state` adds a `submitted` flag.
5. A `fill_field` call with an empty value returns `required_missing` rather than `invalid_value`.

### 2.3 Privacy rules (checked)

- No `localStorage`, `sessionStorage` or cookies. After a full fill and submit, all three were confirmed empty.
- No network calls. The only requests are the page's own 3 files.
- No `console.log` anywhere in `pension.js`.
- Error messages never include the value that was entered.

### 2.4 Verified

- Every tool, from the browser console, against the documented JSON. That covers each error case, the full happy path, and calls after submit.
- The page embedded in a **same-origin iframe**, with the tools called through `iframe.contentWindow.__webmcpTools`.
- `navigator.modelContext` doesn't exist in the test browser, so the page correctly falls back to the registry.

### 2.5 MCP test harness: `mcp/form-mcp/`

A small Node MCP server (`server.mjs`) that lets **Claude drive the form**. It is for testing only and isn't part of the product.
- It opens the form in a visible Chrome or Edge window, using the installed browser, so nothing extra downloads.
- It reads the tool list from the page, so it always matches `pension.js`. It also adds a harness-only `reset_form`.
- It serves `static/` itself on a random port, or you can point it at a running server with `FORM_URL`.
- It never logs tool arguments or results.
- It is registered for this repo in `.mcp.json` as `pension-form`. It was smoke-tested over stdio and is working in Claude Code.
- You can dictate to Claude, which then follows the agent flow (inspect, collect, legal summary, confirm, submit) against the real form.

### 2.6 Repo housekeeping

- This work started in a personal prototype repo (the XENON voice agent in `langchainAgent/`) and was moved into this repo, `scalerXwispr`, as its first commit. Paths match the contract (`static/forms/pension.html` at the repo root).
- `.gitignore` ignores secrets (`.env`), Python and Node build output, `memory/` (per-user agent memory), and `.claude/launch.json`. The launch file is only for the local preview and contains a path specific to one machine.

---

## 3. Remaining work

### 3.1 This half (Form/WebMCP)

| # | Task | Notes |
|---|---|---|
| 1 | **Commit** the form, the harness and these docs, then push to the shared GitHub repo | `.claude/launch.json` is already git-ignored |
| 2 | **Tell Praveen about the contract additions** in section 2.2 | The contract says neither side changes it silently |
| 3 | **Have a native speaker review the Tamil labels** | The labels were machine-written |
| 4 | **Test real WebMCP** in Chrome with the WebMCP flag (or Chrome Canary) | Check that `navigator.modelContext` registration works on the page directly *and* inside the iframe. This is optional, since the fallback already meets the contract |
| 5 | Optional: **Tamil terms text** (`get_terms_text` returning `language: "ta"`) | Helps the legal summary when the user speaks Tamil |
| 6 | Optional: **accessibility check** with a screen reader (NVDA or Narrator) and keyboard only | The target users include visually impaired people |
| 7 | **Pitch deck** covering the problem, users, dependencies and launch plan | Praveen reviews |
| 8 | **3-minute demo script** | Praveen reviews. Section 4 has a suggested outline |

### 3.2 The other half (Praveen) and integration

From the contract (sections 3-4). None of this is in this repo yet. The notes describe the existing XENON prototype (`server.py`, `agent.py`, `static/app.js`), which Praveen plans to reuse:

| # | Task | Notes |
|---|---|---|
| 0 | **Bring the reused code into this repo:** FastAPI server, STT, TTS and voice UI | Serve this repo's `static/` folder so the form stays at `/static/forms/pension.html` |
| 1 | **WebSocket bridge** `/ws/{session_id}` with `tool_call` / `tool_result`, `checklist`, `confirm_request` / `confirm_response`, `state` | The prototype `server.py` only has HTTP endpoints |
| 2 | **Agent core:** state machine (inspect → collect → verify → legal → confirm → execute → done), tool loop, a confirmation gate enforced in code, legal sub-agent | The prototype `agent.py` is a chat agent with memory and no tool calling |
| 3 | **Voice UI:** embed `/static/forms/pension.html` in an iframe, run tool calls inside it, show the checklist, confirm dialog and speed slider | The prototype `static/app.js` is the XENON chat UI |
| 4 | **Tamil support:** `/transcribe` returns `lang`, `/synthesize` accepts `lang` and `rate` | STT is `base.en` (English only) today, so Tamil needs a multilingual Whisper model. TTS needs a Tamil voice |
| 5 | **Mock LLM mode** when there's no API key | The repo has to start with no secrets. `VoiceAgent` currently fails without `GOOGLE_API_KEY` |
| 6 | **Session isolation** | `server.py` uses one global `VoiceAgent`, so every browser shares it |
| 7 | **Public repo hygiene** | Don't copy the prototype's `memory/*.json` files (personal memory facts) into this repo. `memory/` is already git-ignored here. No `.env` either |
| 8 | **End-to-end test** of voice → agent → bridge → iframe tools → submit | Use the stub-page approach in contract section 5 until both halves meet |

---

## 4. Suggested demo flow (3 minutes)

1. **Problem (20s):** an elderly applicant faces a long government form in English and has small print to read.
2. **Start (20s):** the user says, in Tamil, "I want to apply for old age pension." The agent loads the schema and shows the checklist.
3. **Collect (60s):** the agent asks each question by voice. Fields turn green as they fill. Show one wrong Aadhaar, the agent's clarifying question, and the correction.
4. **Legal (30s):** the agent reads the terms and warns about data sharing with marketing agencies, indefinite retention and the liability waiver.
5. **Confirm (20s):** the confirm dialog appears and the user says "yes". Consent is set only after that.
6. **Submit (20s):** the reference number appears. Point out that nothing was sent anywhere.
7. **Close (10s):** privacy by design. Values stay in the browser, and the agent only sees field ids.
