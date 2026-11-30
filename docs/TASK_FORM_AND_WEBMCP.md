# Your Task: Pension Form + WebMCP Tools

For the overall picture of the project, read [PROJECT_OVERVIEW.md](./PROJECT_OVERVIEW.md) first (5 minutes). Exact tool formats are in [INTERFACE_CONTRACT.md](./INTERFACE_CONTRACT.md), which is your spec.

## Goal
Build a realistic mock Tamil Nadu pension scheme application page that the agent can read and fill **only through tools**.

## Deliverables

1. **`static/forms/pension.html`** (plus CSS and JS in the same folder if you want)
   - Fields as listed in section 1 of the contract (scheme type, name, DOB, gender, Aadhaar, mobile, address, district, bank account, IFSC, income, consent).
   - Every field has a stable `id`, an English label, and a Tamil label.
   - Client-side validation with clear error messages (Aadhaar 12 digits, mobile 10 digits, IFSC pattern, and so on).
   - A **required documents** list: Aadhaar card, age proof, bank passbook, income certificate.
   - A visible **terms and privacy section**, a few paragraphs long, with 1-2 deliberately risky clauses (for example sharing data with third parties, broad liability waiver), so the legal sub-agent has something to flag.
   - A **success panel** with a reference number after submit.
   - Simple clean styling; large text and high contrast.

2. **The tools** (contract section 2), registered with this helper:
   ```js
   function registerTool(tool) {
     window.__webmcpTools = window.__webmcpTools || {};
     window.__webmcpTools[tool.name] = tool;
     if (navigator.modelContext?.registerTool) navigator.modelContext.registerTool(tool);
   }
   ```
   Tools: `get_form_schema`, `fill_field`, `get_form_state`, `get_terms_text`, `set_consent`, `highlight_field` (optional), `submit_form`.
   - `get_form_schema` must be **built from the DOM**, not hard-coded.
   - `get_form_state` returns field ids only, never values.
   - `fill_field` must refuse `consent`.
   - Tools never throw; failures return `{ ok: false, error: { code, message } }`.

3. **Demo visuals:** a filled field gets a highlight, and the current field scrolls into view.

4. **After the form is done:** the pitch deck (problem, users, what it depends on, launch plan) and the 3-minute demo script. Praveen will review both.

## Privacy rules (important, judges will check)
- No `localStorage`, cookies or network calls with form values.
- No `console.log` of values.
- Submission is a mock: show a reference number, send nothing anywhere.

## How to test
- Open the page directly and run in the console: `await window.__webmcpTools.get_form_schema.execute({})`
- Check the error cases: wrong Aadhaar, missing required fields, submit without consent.
- Check there is no `localStorage` use and no network request when you fill or submit.
- Check whether `navigator.modelContext` exists in your Chrome (it may be behind a flag). The page must work either way.

## Done when
- Praveen can call every tool from the console and get the documented JSON.
- The page can be embedded in an iframe on the same origin and works there.
- The terms text contains something worth flagging.

## Order of work
1. Form HTML and validation (about 1 to 1.5 hours)
2. Tools and registry (about 1 hour)
3. Terms section and success panel
4. Demo polish, then the deck and script
