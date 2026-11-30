# Testing the Pension Form and Tools

Three ways to test, from quickest to most realistic. Use **made-up data only**.

## 1. Browser console

Start a static server from the repo root. `python` isn't on PATH on this machine, so use the `py` launcher (or the full path to `python.exe`):

```powershell
py -m http.server 8765 --bind 127.0.0.1 --directory static
```

Open http://localhost:8765/forms/pension.html, press F12 and open the Console:

```js
const T = window.__webmcpTools;
await T.get_form_schema.execute({})

// error cases
await T.fill_field.execute({ field_id: "aadhaar", value: "1234" })   // invalid_value
await T.fill_field.execute({ field_id: "consent", value: "yes" })    // consent_required
await T.fill_field.execute({ field_id: "nope", value: "x" })         // unknown_field
await T.submit_form.execute({})                                       // required_missing

// happy path
const demo = { scheme_type: "old_age", full_name: "Test Person", dob: "1955-06-15", gender: "female",
  aadhaar: "1111 2222 3333", mobile: "9876543210", address: "12 Test Street, Testville 600001",
  district: "madurai", bank_account: "000123456789", ifsc: "SBIN0001234", annual_income: "48000" };
for (const [k, v] of Object.entries(demo)) await T.fill_field.execute({ field_id: k, value: v });
await T.get_form_state.execute({})              // missing_required: ["consent"]
await T.submit_form.execute({})                 // consent_required
await T.get_terms_text.execute({})
await T.set_consent.execute({ accepted: true })
await T.submit_form.execute({})                 // { ok: true, reference_no: "TNP-..." }
```

Reload the page to start again.

**Privacy checks in DevTools:**
- **Network:** only `pension.html`, `pension.css` and `pension.js` load. Nothing new appears while you fill or submit.
- **Application:** Local storage, Session storage and Cookies stay empty.

**iframe check** (on any page served from the same origin):

```js
document.body.innerHTML = '<iframe id="f" src="/forms/pension.html" style="width:100%;height:600px"></iframe>';
await new Promise(r => document.getElementById('f').onload = r);
await document.getElementById('f').contentWindow.__webmcpTools.get_form_state.execute({})
```

## 2. Claude drives the form (MCP harness)

See [`mcp/form-mcp/README.md`](../../mcp/form-mcp/README.md).

1. `cd mcp\form-mcp` and run `npm install` (once).
2. Open a Claude Code session in the repo root and approve the `pension-form` server. If no prompt appears, type `/mcp`.
3. Ask: *"Help me apply for the old age pension, ask me one question at a time."* A browser window opens and fills as you answer. You can dictate instead of typing.

If the server fails, run `node mcp/form-mcp/server.mjs` from the repo root and read the error it prints.

## 3. Real WebMCP (optional)

In the page console:

```js
"modelContext" in navigator
```

- `false`: normal for current Chrome. The fallback registry is used, and that meets the contract.
- To try native support, enable the WebMCP flag in `chrome://flags` (or use Chrome Canary) and relaunch. Then check that the 7 tools are registered, for example with `navigator.modelContextTesting?.listTools?.()` or a WebMCP inspector extension. The API is still changing, so these names may differ.

## Through the main FastAPI server

Once Praveen's FastAPI server is in this repo and running, the same page is served at http://localhost:8000/static/forms/pension.html.
