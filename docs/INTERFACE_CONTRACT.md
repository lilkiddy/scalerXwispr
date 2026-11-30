# Interface Contract: Form + WebMCP <-> Agent/UI

Owner split: **Form/WebMCP teammate** builds the form page and tools (section 1-2).
**Agent/UI owner** builds the agent, the bridge and the voice UI (section 3-4).
Neither side should change this file without telling the other.

## 0. Principles
- The agent never touches the DOM. It only calls the tools below.
- Form values live **only in the browser page**. No `localStorage`, cookies, server calls or `console.log` of values.
- Submission is a mock: show a reference number on screen, send nothing anywhere.
- All tool functions return JSON-serialisable objects and never throw; failures return `{ ok: false, error: { code, message } }`.

## 1. Form page

- File: `static/forms/pension.html`, served at `/static/forms/pension.html`. It is embedded in the main UI as an iframe (same origin).
- Scheme: Tamil Nadu pension scheme application (old age / widow / differently abled).
- Every field needs a stable `id`, an English `label` and a Tamil `label_ta`.

Suggested fields (adjust as needed, keep ids stable once agreed):

| id | type | required | notes |
|---|---|---|---|
| `scheme_type` | select | yes | `old_age`, `widow`, `differently_abled` |
| `full_name` | text | yes | |
| `dob` | date | yes | ISO `YYYY-MM-DD` |
| `gender` | select | yes | `male`, `female`, `other` |
| `aadhaar` | text | yes | exactly 12 digits |
| `mobile` | text | yes | 10 digits, starts with 6-9 |
| `address` | textarea | yes | |
| `district` | select | yes | a handful of TN districts is enough |
| `bank_account` | text | yes | 9-18 digits |
| `ifsc` | text | yes | pattern `^[A-Z]{4}0[A-Z0-9]{6}$` |
| `annual_income` | number | yes | |
| `consent` | checkbox | yes | accept terms; must NOT be settable via `fill_field` (see `set_consent`) |

`required_documents`: Aadhaar card, age proof (birth certificate or school certificate), bank passbook, income certificate.

The page must also contain a visible terms and privacy section (a few paragraphs, ideally with 1-2 deliberately risky clauses such as data sharing with third parties, so the legal sub-agent has something to flag).

Visual feedback for the demo: filled fields get a highlight, and the field currently being filled scrolls into view.

## 2. Tools (registered by the form page)

Register each tool twice:

```js
function registerTool(tool) {
  // tool = { name, description, inputSchema, execute }
  window.__webmcpTools = window.__webmcpTools || {};
  window.__webmcpTools[tool.name] = tool;                    // fallback registry used by our bridge
  if (navigator.modelContext?.registerTool) {                // real WebMCP when the browser supports it
    navigator.modelContext.registerTool(tool);
  }
}
```

`execute(args)` is async and returns the result object. Our bridge calls `window.__webmcpTools[name].execute(args)` inside the iframe.

### Error codes
`unknown_field`, `invalid_value`, `required_missing`, `not_ready`, `consent_required`, `internal`.

### `get_form_schema()`
```json
{
  "ok": true,
  "form_id": "tn_pension_v1",
  "title": "Tamil Nadu Pension Scheme Application",
  "fields": [
    { "id": "aadhaar", "label": "Aadhaar number", "label_ta": "ஆதார் எண்", "type": "text",
      "required": true, "pattern": "^[0-9]{12}$", "help": "12 digits", "options": null, "section": "identity" },
    { "id": "gender", "label": "Gender", "label_ta": "பாலினம்", "type": "select", "required": true,
      "options": [ { "value": "male", "label": "Male", "label_ta": "ஆண்" } ] }
  ],
  "required_documents": [ { "id": "aadhaar_card", "label": "Aadhaar card", "label_ta": "ஆதார் அட்டை" } ]
}
```
Built from the DOM, not hard-coded, so the same shape can later be produced for any form.
`options` for `select` fields is a list of `{ value, label, label_ta }`; `value` is what `fill_field` receives. Dates are `YYYY-MM-DD`. `help` (and optional `help_ta` for Tamil sessions) is spoken to the user when they ask what a field means, so write it as a plain sentence.

### `fill_field({ field_id, value })`
Validates, writes to the DOM, triggers `input`/`change` events.
```json
{ "ok": true, "field_id": "aadhaar" }
{ "ok": false, "error": { "code": "invalid_value", "message": "Aadhaar must be 12 digits" } }
```
Must refuse `consent` (return `consent_required`).

### `get_form_state()`
```json
{ "ok": true, "filled": ["full_name", "dob"], "missing_required": ["aadhaar"], "errors": { "mobile": "must be 10 digits" } }
```
Returns field **ids only**, never values (so values cannot leak into the agent's logs).

### `get_terms_text()`
```json
{ "ok": true, "language": "en", "text": "<full terms and privacy text>" }
```

### `set_consent({ accepted })`
Ticks or unticks the consent checkbox. The agent only calls this after the user confirmed.
```json
{ "ok": true, "accepted": true }
```

### `highlight_field({ field_id })` (optional, nice for the demo)
Scrolls to and outlines the field. Returns `{ "ok": true }`.

### `submit_form()`
Fails with `required_missing` or `consent_required` if not ready. On success shows a confirmation panel.
```json
{ "ok": true, "reference_no": "TNP-2026-000123" }
```

## 3. Bridge (built by the agent/UI owner)

WebSocket `/ws/{session_id}`. `session_id` is created by the UI and also sent as header `X-Session-Id` on `/transcribe` and `/synthesize`.

Server -> UI:
```json
{ "type": "tool_call", "call_id": "c1", "tool": "fill_field", "args": { "field_id": "full_name", "value": "..." } }
{ "type": "checklist", "items": [ { "id": "aadhaar", "label": "Aadhaar number", "status": "pending|done|error" } ] }
{ "type": "confirm_request", "confirm_id": "k1", "action": "submit_form", "summary": "...", "risks": ["..."] }
{ "type": "state", "phase": "inspect|collect|verify|legal|confirm|execute|done" }
```

UI -> Server (over the WebSocket):
```json
{ "type": "tool_result", "call_id": "c1", "result": { "ok": true } }
```

The UI executes `tool_call` by calling the iframe's `window.__webmcpTools[tool].execute(args)` and replies with `tool_result`. A call with no result after 15 seconds is treated as a failure by the agent.

The on-screen Yes/No buttons call `POST /confirm` (section 4), not the WebSocket.

## 4. Voice endpoints (agent/UI owner)

All requests after start carry header `X-Session-Id`.

- `POST /session/start` `{ session_id, lang, mode }` -> `{ ai_response, lang, phase }` (the agent speaks first)
- `POST /transcribe` (multipart audio, headers `X-Session-Id`, `X-Lang: ta|en`) -> `{ transcription, ai_response, lang, phase }` (transcribes via Gemini audio STT when `GOOGLE_API_KEY` is set, else Faster-Whisper)
- `POST /chat` `{ text, lang }` -> `{ ai_response, lang, phase }` (typed fallback)
- `POST /confirm` `{ confirm_id, accepted }` -> `{ ai_response, ... }`
- `POST /synthesize` `{ text, lang, rate }` -> `audio/mpeg`
- `POST /session/end` -> purges all session data
- `GET /health` -> `{ status: "ok", llm: "gemini" | "mock" }`

Note: `/` and `/static/*` responses include `Cache-Control: no-store` so browser reloads always pick up UI/form updates.

## 5. Testing without each other
- Form teammate: open the page, run `await window.__webmcpTools.get_form_schema.execute({})` in the console.
- Agent owner: use a stub page exposing the same `window.__webmcpTools` until the real form lands.
