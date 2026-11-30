"""Orchestration agent: a code-enforced state machine over the form's WebMCP tools.

Phases: inspect -> collect -> docs -> verify -> (fill) -> legal -> confirm_consent -> confirm_submit -> done.
The LLM (when available) only helps understand speech and read the legal text; the order of steps and the
confirmation gates are enforced here in code, never left to a prompt.
"""
import asyncio
import logging
import time
import uuid
from typing import Awaitable, Callable

import llm_client
import legal
import nlu
from i18n import t

logger = logging.getLogger("xenon.agent")

TOOL_TIMEOUT_SECONDS = 15
LLM_TIMEOUT_SECONDS = 25
# Tools that change final state. Each needs a one-time grant issued only after the user confirmed.
GATED_TOOLS = {"set_consent": "consent", "submit_form": "submit"}
PHASE_FOR_UI = {
    "new": "inspect", "inspect": "inspect", "collect": "collect", "docs": "collect", "verify": "verify",
    "legal": "legal", "confirm_consent": "confirm", "confirm_submit": "confirm", "execute": "execute",
    "done": "done",
}

ToolTransport = Callable[[str, dict], Awaitable[dict]]


def tool_error(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}}


class FormSession:
    def __init__(self, session_id: str):
        self.id = session_id
        self.lang = "en"
        self.mode = "simple"
        self.phase = "new"
        self.ws = None
        self.tool_transport: ToolTransport | None = None   # overrides the WebSocket bridge (used by tests)
        self._pending: dict[str, asyncio.Future] = {}
        self.lock = asyncio.Lock()
        self.last_active = time.time()
        self._reset_form_state()

    def _reset_form_state(self) -> None:
        self.schema: dict | None = None
        self.required_fields: list[dict] = []
        self.values: dict[str, str] = {}
        self.statuses: dict[str, str] = {}
        self.current: str | None = None
        self.editing: str | None = None
        self.awaiting_change = False
        self.docs_done = False
        self.pending_confirm: dict | None = None
        self.granted: set[str] = set()
        self.reference: str | None = None

    # ------------------------------------------------------------ bridge
    async def emit(self, message: dict) -> None:
        if self.ws is None:
            return
        try:
            await self.ws.send_json(message)
        except Exception:
            self.ws = None

    def receive_tool_result(self, call_id: str, result: dict) -> None:
        future = self._pending.get(call_id)
        if future and not future.done():
            future.set_result(result)

    async def call(self, tool: str, args: dict) -> dict:
        safe_args = nlu.mask_log_args(args)
        guard = GATED_TOOLS.get(tool)
        unticking = tool == "set_consent" and args.get("accepted") is False
        if guard and not unticking:
            if guard not in self.granted:
                logger.warning("[%s] blocked gated tool=%s args=%s", self.id, tool, safe_args)
                return tool_error("consent_required", "Blocked: the user has not confirmed this action.")
            self.granted.discard(guard)

        logger.debug("[%s] tool_call tool=%s args=%s", self.id, tool, safe_args)
        if self.tool_transport is not None:
            result = await self.tool_transport(tool, args)
            logger.debug("[%s] tool_result(local) tool=%s ok=%s", self.id, tool, result.get("ok"))
            return result
        if self.ws is None:
            logger.warning("[%s] tool_call aborted (ws not connected) tool=%s", self.id, tool)
            return tool_error("not_ready", "The form is not connected.")

        call_id = uuid.uuid4().hex[:8]
        future = asyncio.get_running_loop().create_future()
        self._pending[call_id] = future
        await self.emit({"type": "tool_call", "call_id": call_id, "tool": tool, "args": args})
        try:
            result = await asyncio.wait_for(future, TOOL_TIMEOUT_SECONDS)
            logger.debug("[%s] tool_result call_id=%s tool=%s result=%s", self.id, call_id, tool, result)
            return result
        except asyncio.TimeoutError:
            logger.error("[%s] tool_call timeout call_id=%s tool=%s", self.id, call_id, tool)
            return tool_error("internal", "The form did not respond in time.")
        finally:
            self._pending.pop(call_id, None)

    async def set_phase(self, phase: str) -> None:
        if self.phase != phase:
            logger.info("[%s] phase: %s -> %s", self.id, self.phase, phase)
        self.phase = phase
        await self.emit({"type": "state", "phase": PHASE_FOR_UI[phase]})

    async def emit_checklist(self) -> None:
        items = []
        for f in self.required_fields:
            status = "done" if f["id"] in self.values else self.statuses.get(f["id"], "pending")
            items.append({"id": f["id"], "label": nlu.field_label(f, self.lang), "status": status})
        for doc in (self.schema or {}).get("required_documents", []):
            items.append({
                "id": f"doc:{doc['id']}",
                "label": nlu.field_label(doc, self.lang),
                "status": "done" if self.docs_done else "pending",
            })
        await self.emit({"type": "checklist", "items": items})

    def purge(self) -> None:
        """Drops everything held for this session (PII included)."""
        self._reset_form_state()
        self.phase = "new"
        for future in self._pending.values():
            if not future.done():
                future.cancel()
        self._pending.clear()

    # ------------------------------------------------------------ helpers
    def _field(self, field_id: str | None) -> dict | None:
        return next((f for f in self.required_fields if f["id"] == field_id), None)

    def current_hint(self) -> str:
        """Short non-PII hint about what the agent is currently waiting for (helps STT on 1-word replies)."""
        if self.phase == "collect" and self.current:
            f = self._field(self.current)
            if f:
                hint = f"{f.get('label', f['id'])} ({f.get('label_ta', '')})"
                if f.get("type") == "select":
                    opts = ", ".join(
                        f"{o['label']} ({o['label_ta']})" if o["label_ta"] else o["label"]
                        for o in nlu.normalize_options(f)
                    )
                    hint += f"; options: {opts}"
                return hint
        if self.phase in ("docs", "verify", "confirm_consent", "confirm_submit"):
            return "confirmation yes/no (ஆம் / இல்லை)"
        return ""

    def _question(self, f: dict) -> str:
        label = nlu.field_label(f, self.lang)
        if f.get("type") == "select":
            options = ", ".join(
                (o["label_ta"] if self.lang == "ta" and o["label_ta"] else o["label"])
                for o in nlu.normalize_options(f)
            )
            text = t("ask_select", self.lang, label=label, options=options)
        else:
            text = t("ask", self.lang, label=label)
        # Help text is only spoken where it adds something: not for options (already listed),
        # not for dates (the format hint is for typing), and not in Tamil when only English help exists.
        help_text = nlu.field_help(f, self.lang)
        spoken_help = f.get("type") not in ("select", "date") and not (
            self.lang == "ta" and not f.get("help_ta")
        )
        if self.mode == "simple" and help_text and spoken_help:
            text += " " + help_text
        return text

    def _docs_text(self) -> str:
        docs = (self.schema or {}).get("required_documents", [])
        return ", ".join(nlu.field_label(d, self.lang) for d in docs)

    def _readback(self) -> str:
        parts = [f"{nlu.field_label(f, self.lang)}: {nlu.mask_value(f, self.values[f['id']], self.lang)}."
                 for f in self.required_fields if f["id"] in self.values]
        return t("readback", self.lang, items=" ".join(parts))

    async def _next_step(self) -> str:
        """Asks for the next missing field, then the documents, then reads everything back."""
        missing = [f for f in self.required_fields if f["id"] not in self.values]
        await self.emit_checklist()
        if missing:
            self.current = missing[0]["id"]
            await self.set_phase("collect")
            await self.call("highlight_field", {"field_id": self.current})
            return self._question(missing[0])
        self.current = None
        if not self.docs_done and (self.schema or {}).get("required_documents"):
            await self.set_phase("docs")
            return t("docs_ask", self.lang, docs=self._docs_text())
        await self.set_phase("verify")
        return self._readback()

    async def _sync_field_to_form(self, f: dict, value: str, strict: bool = False) -> tuple[bool, str | None]:
        """Writes one field to the form page. Returns (ok, error_message_if_aborted)."""
        result = await self.call("fill_field", {"field_id": f["id"], "value": value})
        if result.get("ok"):
            await self.call("highlight_field", {"field_id": f["id"]})
            return True, None
        error = result.get("error", {})
        if error.get("code") in ("invalid_value", "required_missing"):
            self.values.pop(f["id"], None)
            self.statuses[f["id"]] = "error"
            return False, t("fill_error", self.lang, label=nlu.field_label(f, self.lang),
                            reason=error.get("message", ""))
        if strict:
            return False, t("tool_failed", self.lang, msg=error.get("message", ""))
        return True, None

    async def _request_confirm(self, action: str, phase: str, summary: str = "", risks: list[str] | None = None) -> None:
        self.pending_confirm = {"id": uuid.uuid4().hex[:8], "action": action}
        await self.set_phase(phase)
        await self.emit({
            "type": "confirm_request", "confirm_id": self.pending_confirm["id"], "action": action,
            "summary": summary, "risks": risks or [],
        })

    # ------------------------------------------------------------ public entry points
    async def start(self, lang: str, mode: str) -> str:
        async with self.lock:
            self.lang = lang if lang in ("ta", "en") else "en"
            self.mode = mode if mode in ("simple", "technical") else "simple"
            return await self._start()

    async def _start(self) -> str:
        self._reset_form_state()
        await self.set_phase("inspect")
        schema = await self.call("get_form_schema", {})
        if not schema.get("ok"):
            message = schema.get("error", {}).get("message", "")
            self.phase = "new"
            return t("tool_failed", self.lang, msg=message)
        self.schema = schema
        self.required_fields = [f for f in schema.get("fields", [])
                                if f.get("required") and f.get("type") != "checkbox"]
        logger.info(
            "[%s] session started lang=%s mode=%s required_fields=%s",
            self.id, self.lang, self.mode, [f["id"] for f in self.required_fields],
        )
        intro = t("greet", self.lang) + " " + t(
            "checklist_intro", self.lang, n=len(self.required_fields), docs=self._docs_text() or "-")
        return intro + " " + await self._next_step()

    async def handle(self, text: str, lang: str | None = None) -> str:
        async with self.lock:
            self.last_active = time.time()
            if lang in ("ta", "en"):
                self.lang = lang
            text = (text or "").strip()
            logger.debug(
                "[%s] handle phase=%s lang=%s current=%s editing=%s text=%r",
                self.id, self.phase, self.lang, self.current, self.editing, text,
            )
            if self.phase == "new":
                return await self._start()
            if not text:
                return t("no_speech", self.lang)
            handler = {
                "collect": self._on_collect, "docs": self._on_docs, "verify": self._on_verify,
                "confirm_consent": self._on_confirm, "confirm_submit": self._on_confirm,
            }.get(self.phase)
            if handler is None:
                if self.phase == "done":
                    return t("already_done", self.lang, ref=self.reference or "")
                return t("not_understood", self.lang)
            reply_text = await handler(text)
            logger.debug("[%s] reply phase=%s reply=%r", self.id, self.phase, reply_text)
            return reply_text

    async def resolve_confirmation(self, confirm_id: str, accepted: bool) -> str:
        """Entry point for the on-screen Yes/No buttons."""
        async with self.lock:
            pending = self.pending_confirm
            if not pending or pending["id"] != confirm_id:
                return t("confirm_unclear", self.lang)
            return await self._decide(accepted)

    # ------------------------------------------------------------ phase handlers
    async def _on_collect(self, text: str) -> str:
        current = self._field(self.current)
        missing = [f for f in self.required_fields if f["id"] not in self.values]
        extraction = None
        source = "rule_based"
        if llm_client.llm_enabled():
            try:
                extraction = await asyncio.wait_for(
                    asyncio.to_thread(llm_client.llm_extract, text, missing, current, self.lang),
                    timeout=LLM_TIMEOUT_SECONDS,
                )
                source = "gemini"
            except Exception:
                logger.exception("[%s] llm_extract failed; falling back to rule-based NLU", self.id)
                extraction = None
        if extraction is None:
            extraction = nlu.extract_rule_based(text, current, self.lang)

        logger.debug(
            "[%s] _on_collect source=%s extracted_keys=%s off_topic=%s has_answer=%s",
            self.id, source, list(extraction.values.keys()), extraction.off_topic, bool(extraction.question_answer),
        )
        repeat = self._question(current) if current else ""
        if extraction.off_topic:
            return t("off_topic", self.lang) + " " + repeat
        if extraction.question_answer and not extraction.values:
            return extraction.question_answer + " " + repeat
        if not extraction.values:
            return t("not_understood", self.lang) + " " + repeat

        problems = []
        for field_id, raw in extraction.values.items():
            f = self._field(field_id)
            if f is None:
                continue
            value = nlu.parse_value(f, raw) or raw
            reason = nlu.validate_value(f, value, self.lang)
            if reason:
                logger.debug("[%s] invalid field=%s val=%r reason=%r", self.id, field_id, nlu.mask_for_log(field_id, value), reason)
                if field_id in ("aadhaar", "mobile", "bank_account") and value.isdigit():
                    reason = f"{reason} {t('heard_digits', self.lang, count=len(value))}"
                problems.append(t("invalid", self.lang, label=nlu.field_label(f, self.lang), reason=reason))
            else:
                logger.debug("[%s] accepted field=%s val=%r", self.id, field_id, nlu.mask_for_log(field_id, value))
                self.values[field_id] = value
                self.statuses[field_id] = "done"
                ok, err_msg = await self._sync_field_to_form(f, value, strict=False)
                if not ok and err_msg:
                    problems.append(err_msg)
        if problems:
            await self.emit_checklist()
            return " ".join(problems)

        if self.editing and self.editing in self.values:
            self.editing = None
            await self.emit_checklist()
            await self.set_phase("verify")
            return t("ack", self.lang) + " " + self._readback()
        return t("ack", self.lang) + " " + await self._next_step()

    async def _on_docs(self, text: str) -> str:
        answer = nlu.classify_yes_no(text)
        if answer is None:
            return t("confirm_unclear", self.lang) + " " + t("docs_ask", self.lang, docs=self._docs_text())
        self.docs_done = True
        prefix = "" if answer == "yes" else t("docs_missing", self.lang) + " "
        return prefix + await self._next_step()

    async def _on_verify(self, text: str) -> str:
        matched = nlu.match_field_in_text(self.required_fields, text)
        answer = nlu.classify_yes_no(text)

        if matched and answer != "yes":
            return await self._start_edit(matched, text)
        if self.awaiting_change:
            return t("which_change", self.lang)
        if answer == "yes":
            return await self._fill_and_review()
        if answer == "no":
            self.awaiting_change = True
            return t("which_change", self.lang)
        return t("confirm_unclear", self.lang)

    async def _start_edit(self, field_id: str, text: str) -> str:
        self.awaiting_change = False
        f = self._field(field_id)
        direct = None
        if f.get("type") in ("select", "date", "number") or f["id"] in ("aadhaar", "mobile", "bank_account", "ifsc"):
            direct = nlu.parse_value(f, text)
        if direct and not nlu.validate_value(f, direct, self.lang):
            self.values[field_id] = direct
            self.statuses[field_id] = "done"
            ok, err_msg = await self._sync_field_to_form(f, direct, strict=False)
            if ok:
                await self.emit_checklist()
                return t("ack", self.lang) + " " + self._readback()
            if err_msg:
                self.editing = field_id
                self.current = field_id
                await self.emit_checklist()
                await self.set_phase("collect")
                return err_msg + " " + self._question(f)
        self.values.pop(field_id, None)
        self.editing = field_id
        self.current = field_id
        await self.emit_checklist()
        await self.set_phase("collect")
        await self.call("highlight_field", {"field_id": field_id})
        return self._question(f)

    async def _fill_and_review(self) -> str:
        """Enters the verified values into the form, then reads the terms to the user."""
        await self.set_phase("execute")
        for f in self.required_fields:
            ok, err_msg = await self._sync_field_to_form(f, self.values[f["id"]], strict=True)
            if ok:
                continue
            if f["id"] not in self.values:
                self.editing = f["id"]
                self.current = f["id"]
                await self.emit_checklist()
                await self.set_phase("collect")
                return (err_msg or "") + " " + self._question(f)
            await self.set_phase("verify")
            return err_msg or t("tool_failed", self.lang, msg="")

        await self.set_phase("legal")
        terms = await self.call("get_terms_text", {})
        if not terms.get("ok"):
            await self.set_phase("verify")
            return t("tool_failed", self.lang, msg=terms.get("error", {}).get("message", ""))

        summary, risks = await self._analyze_terms(terms.get("text", ""))
        message = t("legal_intro", self.lang, summary=summary) + " "
        message += (t("legal_risks", self.lang, risks=" ".join(risks)) if risks
                    else t("legal_no_risks", self.lang))
        await self._request_confirm("set_consent", "confirm_consent", summary, risks)
        return t("filling", self.lang) + " " + message + " " + t("ask_consent", self.lang)

    async def _analyze_terms(self, text: str) -> tuple[str, list[str]]:
        if llm_client.llm_enabled():
            try:
                return await asyncio.wait_for(
                    asyncio.to_thread(llm_client.llm_analyze_terms, text, self.lang),
                    timeout=LLM_TIMEOUT_SECONDS,
                )
            except Exception:
                logger.exception("[%s] llm_analyze_terms failed; falling back to rule-based legal analyzer", self.id)
        return legal.analyze_terms_rule_based(text, self.lang)

    async def _on_confirm(self, text: str) -> str:
        answer = nlu.classify_yes_no(text)
        if answer is None:
            return t("confirm_unclear", self.lang)
        return await self._decide(answer == "yes")

    async def _decide(self, accepted: bool) -> str:
        action = (self.pending_confirm or {}).get("action")
        self.pending_confirm = None

        if action == "set_consent":
            if not accepted:
                await self.call("set_consent", {"accepted": False})
                await self.set_phase("verify")
                return t("consent_declined", self.lang)
            self.granted.add("consent")
            result = await self.call("set_consent", {"accepted": True})
            if not result.get("ok"):
                await self.set_phase("verify")
                return t("tool_failed", self.lang, msg=result.get("error", {}).get("message", ""))
            await self._request_confirm("submit_form", "confirm_submit")
            return t("ask_submit", self.lang)

        if action == "submit_form":
            if not accepted:
                await self.set_phase("verify")
                return t("submit_cancelled", self.lang)
            self.granted.add("submit")
            result = await self.call("submit_form", {})
            if not result.get("ok"):
                await self.set_phase("verify")
                return t("tool_failed", self.lang, msg=result.get("error", {}).get("message", ""))
            self.reference = result.get("reference_no", "")
            await self.set_phase("done")
            return t("submitted", self.lang, ref=self.reference)

        return t("confirm_unclear", self.lang)
