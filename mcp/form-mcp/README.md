# Pension form MCP (test harness)

Lets Claude drive the mock pension form (`static/forms/pension.html`) through the **same WebMCP tools** the real agent uses. Use it to try the conversation flow (inspect → collect → legal → confirm → submit) by typing or speaking to Claude, before the agent and bridge are ready.

Claude → MCP (stdio) → this server → Chrome/Edge window → `window.__webmcpTools[name].execute(args)`

## Setup (once)

```powershell
cd mcp\form-mcp
npm install
```

No browser download needed: it uses your installed Chrome, or Edge if Chrome is missing.

## Use from Claude Code (this repo)

The repo root has `.mcp.json`, which registers the server as `pension-form`. Restart the Claude Code session in the repo root and approve the server when asked. Then try:

> Help me apply for the old age pension. Ask me one question at a time.

A browser window opens on the first tool call, and you can watch the fields fill in.

## Use from Claude Desktop (chat tab)

Add this to `%APPDATA%\Claude\claude_desktop_config.json` (use your own absolute path) and restart Claude Desktop:

```json
{
  "mcpServers": {
    "pension-form": {
      "command": "node",
      "args": ["C:\\path\\to\\scalerXwispr\\mcp\\form-mcp\\server.mjs"]
    }
  }
}
```

## Tools

The 7 tools come from the page itself (`get_form_schema`, `fill_field`, `get_form_state`, `get_terms_text`, `set_consent`, `highlight_field`, `submit_form`), plus a harness-only `reset_form` that empties the form.

## Options (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `FORM_URL` | built-in server on a random port | Use an already-running page, for example `http://localhost:8000/static/forms/pension.html` |
| `BROWSER_CHANNEL` | `chrome` | `msedge` to use Edge |
| `HEADLESS` | unset | `1` runs with no visible window |

## Debug with MCP Inspector

```powershell
npm run inspect
```

## Privacy

- Use made-up test data only. Whatever you tell Claude goes to Claude as part of the chat.
- The server never logs tool arguments or results; diagnostics on stderr contain no form values.
- The form itself still sends nothing anywhere (see the contract).
