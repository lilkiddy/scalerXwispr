#!/usr/bin/env node
/*
 * Pension form MCP server (test harness).
 *
 * Lets Claude (Claude Code or Claude Desktop) drive the mock pension form through the same
 * WebMCP tools the real agent will use. It opens the form in a visible Chrome/Edge window and
 * forwards each MCP tool call to window.__webmcpTools[name].execute(args) in the page.
 *
 * - Tool list is read from the page itself, so it always matches pension.js.
 * - Serves static/ on 127.0.0.1 (random port) unless FORM_URL is set.
 * - Never logs tool arguments or results (they can contain form values).
 *
 * Env:
 *   FORM_URL         use an already-running page instead of the built-in server
 *                    e.g. http://localhost:8000/static/forms/pension.html
 *   BROWSER_CHANNEL  chrome (default) or msedge
 *   HEADLESS=1       run without a visible window
 */
import http from "node:http";
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { ListToolsRequestSchema, CallToolRequestSchema } from "@modelcontextprotocol/sdk/types.js";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATIC_DIR = path.resolve(HERE, "..", "..", "static");
const FORM_PATH = "/forms/pension.html";
const TOOL_TIMEOUT_MS = 15000; // same limit as the WebSocket bridge in the contract

// stdout is the MCP channel, so all diagnostics go to stderr (and never include values).
const log = msg => process.stderr.write(`[pension-form-mcp] ${msg}\n`);

// ----------------------------------------------------------------------
// Tiny static file server for static/
// ----------------------------------------------------------------------
const MIME = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".json": "application/json", ".jpg": "image/jpeg",
    ".png": "image/png", ".svg": "image/svg+xml", ".ico": "image/x-icon",
};

let staticServer = null;
async function startStaticServer() {
    staticServer = http.createServer(async (req, res) => {
        try {
            const urlPath = decodeURIComponent(new URL(req.url, "http://x").pathname);
            const filePath = path.resolve(STATIC_DIR, "." + urlPath);
            if (!filePath.startsWith(STATIC_DIR + path.sep)) throw new Error("outside static dir");
            const body = await fs.readFile(filePath);
            res.writeHead(200, { "Content-Type": MIME[path.extname(filePath)] || "application/octet-stream" });
            res.end(body);
        } catch {
            res.writeHead(404).end();
        }
    });
    await new Promise(resolve => staticServer.listen(0, "127.0.0.1", resolve));
    return `http://127.0.0.1:${staticServer.address().port}${FORM_PATH}`;
}

// ----------------------------------------------------------------------
// Browser (launched lazily, relaunched if the window is closed)
// ----------------------------------------------------------------------
let formUrl = process.env.FORM_URL || null;
let browser = null;
let page = null;

async function launchBrowser() {
    const headless = process.env.HEADLESS === "1";
    const channels = [process.env.BROWSER_CHANNEL || "chrome", "msedge"];
    let lastErr;
    for (const channel of [...new Set(channels)]) {
        try {
            return await chromium.launch({ channel, headless, args: ["--start-maximized"] });
        } catch (err) {
            lastErr = err;
        }
    }
    throw new Error(`Could not launch Chrome or Edge: ${lastErr?.message?.split("\n")[0]}`);
}

async function getPage() {
    if (page && !page.isClosed()) return page;
    if (!formUrl) formUrl = await startStaticServer();
    if (!browser || !browser.isConnected()) browser = await launchBrowser();
    const context = await browser.newContext({ viewport: null });
    page = await context.newPage();
    await page.goto(formUrl, { waitUntil: "load" });
    await page.waitForFunction(() => !!window.__webmcpTools, null, { timeout: 10000 });
    log(`form open at ${formUrl}`);
    return page;
}

/** Reads name/description/inputSchema of every tool the page registered. */
async function pageTools() {
    const p = await getPage();
    return p.evaluate(() => Object.values(window.__webmcpTools).map(t => ({
        name: t.name, description: t.description, inputSchema: t.inputSchema,
    })));
}

async function callPageTool(name, args) {
    const p = await getPage();
    const call = p.evaluate(async ({ name, args }) => {
        const tool = window.__webmcpTools && window.__webmcpTools[name];
        if (!tool) return { ok: false, error: { code: "unknown_tool", message: "Tool not registered on the page" } };
        return tool.execute(args);
    }, { name, args });
    const timeout = new Promise(resolve => setTimeout(
        () => resolve({ ok: false, error: { code: "internal", message: "Tool timed out after 15s" } }), TOOL_TIMEOUT_MS));
    return Promise.race([call, timeout]);
}

// Extra harness-only tool: start over with an empty form.
const RESET_TOOL = {
    name: "reset_form",
    description: "Test harness only: reload the pension form so it is empty again (also re-opens the window if it was closed).",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
};

// ----------------------------------------------------------------------
// MCP server
// ----------------------------------------------------------------------
const server = new Server(
    { name: "pension-form", version: "0.1.0" },
    {
        capabilities: { tools: {} },
        instructions:
            "Tools for the mock Tamil Nadu pension form. Start with get_form_schema. " +
            "Ask the user for each missing field and fill it with fill_field. Before set_consent, read get_terms_text, " +
            "summarise risky clauses to the user and get an explicit yes. Only call submit_form after the user confirms. " +
            "This is a demo form: use made-up test data, never real Aadhaar or bank details.",
    },
);

server.setRequestHandler(ListToolsRequestSchema, async () => {
    try {
        return { tools: [...(await pageTools()), RESET_TOOL] };
    } catch (err) {
        log(`could not read tools from page: ${err.message.split("\n")[0]}`);
        return { tools: [RESET_TOOL] };
    }
});

server.setRequestHandler(CallToolRequestSchema, async request => {
    const { name, arguments: args = {} } = request.params;
    let result;
    try {
        if (name === RESET_TOOL.name) {
            const p = await getPage();
            await p.reload({ waitUntil: "load" });
            await p.waitForFunction(() => !!window.__webmcpTools, null, { timeout: 10000 });
            result = { ok: true };
        } else {
            result = await callPageTool(name, args);
        }
    } catch (err) {
        page = null; // force a fresh page next time
        result = { ok: false, error: { code: "internal", message: `Browser error: ${err.message.split("\n")[0]}` } };
    }
    return {
        content: [{ type: "text", text: JSON.stringify(result) }],
        isError: result?.ok === false,
    };
});

async function shutdown() {
    try { await browser?.close(); } catch { /* already gone */ }
    staticServer?.close();
    process.exit(0);
}
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
process.stdin.on("close", shutdown);

await server.connect(new StdioServerTransport());
log("ready (browser opens on first tool use)");
