# Pension Form + WebMCP: Progress and Remaining Work

Part of the hackathon project **Voice Form-Filling Agent for Tamil Nadu** (theme: public infrastructure and civic services).
This folder covers the **Form/WebMCP** half of the task split. The agent, WebSocket bridge and voice UI belong to the other half (Praveen).

Project documents:
- [Project overview](../PROJECT_OVERVIEW.md)
- [Interface contract](../INTERFACE_CONTRACT.md)
- [Form and WebMCP task](../TASK_FORM_AND_WEBMCP.md)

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
    User <--> UI
    Agent <-. "WebSocket tool_call / tool_result" .-> UI
    UI --> Tools --> Form
```

The agent never touches the DOM directly. The browser bridge calls the tools
in the form iframe and returns their results to the agent.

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

### 2.5 Integration

The form and tools are in `static/forms/`. The integrated app uses its browser
bridge, not the separate Node MCP test harness. The full Tamil voice flow with
Gemini (`llm_transcribe_audio` + `llm_extract`), live `fill_field` / `highlight_field`
updates during collection, and Edge-TTS (with retry + browser `speechSynthesis`
fallback) has been tested end-to-end on `pension.html`.

---

## 3. Remaining work

### 3.1 This half (Form/WebMCP)

| # | Task | Notes |
|---|---|---|
| 1 | **Commit** the form and these docs, then push to the shared GitHub repo | Do not include secrets (keep `.env` untracked) |
| 2 | **Keep the team informed about contract additions** in section 2.2 | Coordinate any further changes |
| 3 | **Have a native speaker review the Tamil labels** | The labels were machine-written |
| 4 | **Test real WebMCP** in Chrome with the WebMCP flag (or Chrome Canary) | Check that `navigator.modelContext` registration works on the page directly *and* inside the iframe. This is optional, since the fallback already meets the contract |
| 5 | Optional: **Tamil terms text** (`get_terms_text` returning `language: "ta"`) | Helps the legal summary when the user speaks Tamil |
| 6 | Optional: **accessibility check** with a screen reader (NVDA or Narrator) and keyboard only | The target users include visually impaired people |
| 7 | **Pitch deck** covering the problem, users, dependencies and launch plan | Praveen reviews |
| 8 | **3-minute demo script** | Praveen reviews. Section 4 has a suggested outline |

### 3.2 The other half (Praveen) and integration

The agent core, browser bridge, Gemini audio/text integration, and voice UI are
integrated with the form. Before final submission, verify a clean run without an
API key (`mock` mode) and run the unit tests (`python -m pytest tests -q`).

---

## 4. Suggested demo flow (3 minutes)

1. **Intro (25s):** state the problem for elderly/visually impaired citizens and explain that XENON loads the mock Tamil Nadu pension form in a side-by-side viewer using WebMCP tools (not hardcoded).
2. **Start & Collect (65s):** start in Tamil; fields highlight and turn green live as you speak (bundle 3–4 fields per turn to stay under 3 minutes). Show one short Aadhaar error (`heard X digits`), then provide all 12 digits.
3. **Documents & Read-back (20s):** confirm required documents, show masked Aadhaar/bank read-back, and confirm.
4. **Legal (30s):** XENON reads the terms and warns about data sharing with marketing agencies, indefinite retention, and the liability waiver.
5. **Confirm & Submit (20s):** confirm consent (checkbox ticks), then separately confirm submission; the reference number appears (mock only).
6. **Close (10s):** click `END` to purge session values from memory.
