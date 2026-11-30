/*
 * Tamil Nadu pension form: validation + WebMCP tools.
 * Spec: INTERFACE_CONTRACT.md section 1-2.
 *
 * Privacy rules (enforced here):
 *  - Values live only in the DOM. No localStorage, cookies, network calls or console logging of values.
 *  - Tool results and error messages never contain field values.
 *  - Submission is a mock: a reference number is shown on screen, nothing is sent.
 */
(() => {
    "use strict";

    const FORM_ID_FALLBACK = "tn_pension_v1";
    const CONSENT_ID = "consent";

    const form = document.getElementById("pensionForm");
    const successPanel = document.getElementById("successPanel");
    const referenceEl = document.getElementById("referenceNo");
    const formMessage = document.getElementById("formMessage");
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let submitted = false;
    // field_id -> message from the last rejected fill_field call (messages only, never values)
    const rejectedFills = {};

    // ------------------------------------------------------------------
    // DOM helpers
    // ------------------------------------------------------------------
    const getFieldEls = () => Array.from(form.querySelectorAll("[data-field]"));

    function getFieldEl(fieldId) {
        if (typeof fieldId !== "string" || !fieldId) return null;
        const el = document.getElementById(fieldId);
        return el && el.hasAttribute("data-field") && form.contains(el) ? el : null;
    }

    function fieldType(el) {
        if (el.tagName === "SELECT") return "select";
        if (el.tagName === "TEXTAREA") return "textarea";
        return el.type; // text, date, number, checkbox
    }

    function textOf(el) {
        return el ? el.textContent.replace(/\s+/g, " ").trim() : "";
    }

    function labelFor(el) {
        const label = form.querySelector(`label[for="${el.id}"]`);
        return {
            en: textOf(label && label.querySelector(".label-en")),
            ta: textOf(label && label.querySelector(".label-ta")),
        };
    }

    function optionsOf(el) {
        if (el.tagName !== "SELECT") return null;
        return Array.from(el.options)
            .filter(o => o.value !== "")
            .map(o => ({ value: o.value, label: textOf(o), label_ta: o.dataset.labelTa || null }));
    }

    function currentValue(el) {
        if (fieldType(el) === "checkbox") return el.checked;
        return el.value.trim();
    }

    function isEmpty(el) {
        return fieldType(el) === "checkbox" ? !el.checked : el.value.trim() === "";
    }

    // ------------------------------------------------------------------
    // Normalisation + validation
    // ------------------------------------------------------------------

    /** Turns spoken/typed input into the canonical form for this field. Never logs. */
    function normalise(el, raw) {
        if (raw === null || raw === undefined) return "";
        let value = String(raw).trim();

        if (el.hasAttribute("data-digits")) value = value.replace(/[\s-]/g, "");
        if (el.hasAttribute("data-uppercase")) value = value.replace(/\s/g, "").toUpperCase();

        const type = fieldType(el);
        if (type === "number") value = value.replace(/[,\s₹]/g, "").replace(/^rs\.?/i, "");
        if (type === "select") {
            // Accept the option value, its English label or its Tamil label.
            const needle = value.toLowerCase();
            const match = (optionsOf(el) || []).find(o =>
                o.value.toLowerCase() === needle ||
                o.label.toLowerCase() === needle ||
                (o.label_ta && o.label_ta === value));
            if (match) value = match.value;
        }
        return value;
    }

    /** Returns an error message (never containing the value) or null if valid. */
    function validate(el, value) {
        const message = el.dataset.error || "Invalid value";
        const type = fieldType(el);

        if (type === "checkbox") {
            return el.required && value !== true ? message : null;
        }
        if (value === "") return el.required ? "This field is required" : null;

        if (el.dataset.pattern && !new RegExp(el.dataset.pattern).test(value)) return message;

        const min = el.dataset.minlength ? Number(el.dataset.minlength) : null;
        const max = el.dataset.maxlength ? Number(el.dataset.maxlength) : null;
        if ((min !== null && value.length < min) || (max !== null && value.length > max)) return message;

        if (type === "select" && !(optionsOf(el) || []).some(o => o.value === value)) return message;

        if (type === "date") {
            if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return message;
            const [y, m, day] = value.split("-").map(Number);
            const d = new Date(y, m - 1, day);
            // Rejects impossible dates such as 2023-02-30, future dates and dates before min.
            if (d.getFullYear() !== y || d.getMonth() + 1 !== m || d.getDate() !== day) return message;
            if (d > new Date() || value < (el.min || "1900-01-01")) return message;
        }

        if (type === "number") {
            const n = Number(value);
            if (!Number.isFinite(n) || !Number.isInteger(n)) return message;
            if (el.min !== "" && n < Number(el.min)) return message;
            if (el.max !== "" && n > Number(el.max)) return message;
        }
        return null;
    }

    function showError(el, message) {
        const errEl = document.getElementById(`${el.id}-error`);
        if (errEl) errEl.textContent = message || "";
        const wrapper = el.closest(".field");
        if (message) {
            el.setAttribute("aria-invalid", "true");
            wrapper && wrapper.classList.add("has-error");
        } else {
            el.removeAttribute("aria-invalid");
            wrapper && wrapper.classList.remove("has-error");
        }
    }

    function markFilled(el) {
        const wrapper = el.closest(".field");
        if (wrapper) wrapper.classList.toggle("is-filled", !isEmpty(el) && !validate(el, currentValue(el)));
    }

    function focusField(el) {
        form.querySelectorAll(".field.is-current").forEach(f => f.classList.remove("is-current"));
        const wrapper = el.closest(".field") || el;
        wrapper.classList.add("is-current");
        wrapper.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
    }

    function writeValue(el, value) {
        if (fieldType(el) === "checkbox") el.checked = value === true;
        else el.value = value;
        el.dispatchEvent(new Event("input", { bubbles: true }));
        el.dispatchEvent(new Event("change", { bubbles: true }));
    }

    // ------------------------------------------------------------------
    // State
    // ------------------------------------------------------------------
    function computeState() {
        const filled = [];
        const missing = [];
        const errors = {};

        for (const el of getFieldEls()) {
            if (isEmpty(el)) {
                if (el.required) missing.push(el.id);
                if (rejectedFills[el.id]) errors[el.id] = rejectedFills[el.id];
                continue;
            }
            filled.push(el.id);
            const err = validate(el, currentValue(el));
            if (err) errors[el.id] = err;
        }
        return { filled, missing_required: missing, errors };
    }

    // ------------------------------------------------------------------
    // Tool plumbing
    // ------------------------------------------------------------------
    const fail = (code, message) => ({ ok: false, error: { code, message } });

    function registerTool(tool) {
        window.__webmcpTools = window.__webmcpTools || {};
        window.__webmcpTools[tool.name] = tool;
        if (navigator.modelContext?.registerTool) {
            try {
                navigator.modelContext.registerTool(tool);
            } catch (_) {
                // Real WebMCP is optional; the fallback registry still works.
            }
        }
    }

    /** Wraps execute so tools never throw and always return plain JSON. */
    function safeTool(tool) {
        const inner = tool.execute;
        return {
            ...tool,
            async execute(args) {
                try {
                    const result = await inner(args && typeof args === "object" ? args : {});
                    return JSON.parse(JSON.stringify(result));
                } catch (_) {
                    return fail("internal", "Unexpected error inside the form tool");
                }
            },
        };
    }

    // ------------------------------------------------------------------
    // Tools
    // ------------------------------------------------------------------
    const tools = [
        {
            name: "get_form_schema",
            description: "Describe the form: every field with id, English and Tamil label, type, whether it is required, validation pattern, help text, options and section, plus the documents the applicant must bring.",
            inputSchema: { type: "object", properties: {}, additionalProperties: false },
            execute: () => ({
                ok: true,
                form_id: form.dataset.formId || FORM_ID_FALLBACK,
                title: textOf(document.getElementById("formTitle")),
                fields: getFieldEls().map(el => {
                    const label = labelFor(el);
                    return {
                        id: el.id,
                        label: label.en,
                        label_ta: label.ta || null,
                        type: fieldType(el),
                        required: el.required,
                        pattern: el.dataset.pattern || null,
                        help: textOf(document.getElementById(`${el.id}-help`)) || null,
                        options: optionsOf(el),
                        section: el.closest("fieldset, section")?.dataset.section ||
                                 (el.id === CONSENT_ID ? "declaration" : null),
                        settable_via_fill_field: el.id !== CONSENT_ID,
                    };
                }),
                required_documents: Array.from(document.querySelectorAll("#requiredDocuments [data-doc-id]"))
                    .map(li => ({ id: li.dataset.docId, label: textOf(li), label_ta: li.dataset.labelTa || null })),
            }),
        },
        {
            name: "fill_field",
            description: "Validate a value and write it into one form field. Select fields accept the option value, English label or Tamil label. Cannot be used for the consent checkbox (use set_consent).",
            inputSchema: {
                type: "object",
                properties: {
                    field_id: { type: "string", description: "Field id from get_form_schema" },
                    value: { type: ["string", "number"], description: "Value to write" },
                },
                required: ["field_id", "value"],
                additionalProperties: false,
            },
            execute: ({ field_id, value }) => {
                if (submitted) return fail("not_ready", "The form has already been submitted");
                if (field_id === CONSENT_ID) return fail("consent_required", "Consent can only be set with set_consent after the user confirms");
                const el = getFieldEl(field_id);
                if (!el) return fail("unknown_field", "No field with that id");

                const clean = normalise(el, value);
                const err = validate(el, clean);
                focusField(el);
                if (err) {
                    rejectedFills[el.id] = err;
                    showError(el, err);
                    return fail(clean === "" ? "required_missing" : "invalid_value", err);
                }

                delete rejectedFills[el.id];
                writeValue(el, clean);
                showError(el, null);
                markFilled(el);
                return { ok: true, field_id: el.id };
            },
        },
        {
            name: "get_form_state",
            description: "Which fields are filled, which required fields are missing, and current validation errors. Returns field ids and messages only, never values.",
            inputSchema: { type: "object", properties: {}, additionalProperties: false },
            execute: () => ({ ok: true, submitted, ...computeState() }),
        },
        {
            name: "get_terms_text",
            description: "Full text of the terms and privacy notice shown on the form.",
            inputSchema: { type: "object", properties: {}, additionalProperties: false },
            execute: () => ({
                ok: true,
                language: "en",
                text: Array.from(document.querySelectorAll("#termsText p")).map(textOf).join("\n\n"),
            }),
        },
        {
            name: "set_consent",
            description: "Tick or untick the terms consent checkbox. Only call after the user has explicitly agreed.",
            inputSchema: {
                type: "object",
                properties: { accepted: { type: "boolean" } },
                required: ["accepted"],
                additionalProperties: false,
            },
            execute: ({ accepted }) => {
                if (submitted) return fail("not_ready", "The form has already been submitted");
                if (typeof accepted !== "boolean") return fail("invalid_value", "accepted must be true or false");
                const el = getFieldEl(CONSENT_ID);
                if (!el) return fail("internal", "Consent checkbox not found");
                focusField(el);
                writeValue(el, accepted);
                showError(el, null);
                markFilled(el);
                return { ok: true, accepted };
            },
        },
        {
            name: "highlight_field",
            description: "Scroll to a field and outline it so the user can see what is being discussed.",
            inputSchema: {
                type: "object",
                properties: { field_id: { type: "string" } },
                required: ["field_id"],
                additionalProperties: false,
            },
            execute: ({ field_id }) => {
                const el = getFieldEl(field_id);
                if (!el) return fail("unknown_field", "No field with that id");
                focusField(el);
                return { ok: true };
            },
        },
        {
            name: "submit_form",
            description: "Submit the application (mock: shows a reference number, sends nothing). Fails if required fields are missing, any value is invalid, or consent is not given.",
            inputSchema: { type: "object", properties: {}, additionalProperties: false },
            execute: () => doSubmit(),
        },
    ];

    function doSubmit() {
        if (submitted) return fail("not_ready", "The form has already been submitted");

        const state = computeState();
        const missing = state.missing_required.filter(id => id !== CONSENT_ID);
        const invalid = Object.keys(state.errors);

        // Show the problems on screen too.
        for (const el of getFieldEls()) {
            const err = isEmpty(el) ? (el.required ? (el.id === CONSENT_ID ? null : "This field is required") : null)
                                    : validate(el, currentValue(el));
            showError(el, err);
        }

        if (missing.length) {
            focusField(getFieldEl(missing[0]));
            setFormMessage("Please fill in all required fields.");
            return fail("required_missing", `Required fields missing: ${missing.join(", ")}`);
        }
        if (invalid.length) {
            focusField(getFieldEl(invalid[0]));
            setFormMessage("Please correct the highlighted fields.");
            return fail("invalid_value", `Fields with invalid values: ${invalid.join(", ")}`);
        }
        const consentEl = getFieldEl(CONSENT_ID);
        if (!consentEl.checked) {
            showError(consentEl, consentEl.dataset.error);
            focusField(consentEl);
            setFormMessage("Please accept the terms before submitting.");
            return fail("consent_required", "The terms have not been accepted");
        }

        submitted = true;
        const reference_no = makeReference();
        form.querySelectorAll("input, select, textarea, button").forEach(el => { el.disabled = true; });
        setFormMessage("");
        referenceEl.textContent = reference_no;
        successPanel.classList.remove("hidden");
        successPanel.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
        successPanel.focus({ preventScroll: true });
        return { ok: true, reference_no };
    }

    function makeReference() {
        const n = new Uint32Array(1);
        crypto.getRandomValues(n);
        return `TNP-${new Date().getFullYear()}-${String(n[0] % 1000000).padStart(6, "0")}`;
    }

    function setFormMessage(text) {
        formMessage.textContent = text;
    }

    tools.forEach(t => registerTool(safeTool(t)));

    // ------------------------------------------------------------------
    // Manual use (typing directly into the page)
    // ------------------------------------------------------------------
    form.addEventListener("submit", event => {
        event.preventDefault(); // never navigate or send anything
        doSubmit();
    });

    for (const el of getFieldEls()) {
        const evt = fieldType(el) === "checkbox" || fieldType(el) === "select" ? "change" : "blur";
        el.addEventListener(evt, () => {
            if (submitted) return;
            const type = fieldType(el);
            if (type === "text" || type === "textarea") el.value = normalise(el, el.value);
            const err = isEmpty(el) ? null : validate(el, currentValue(el));
            showError(el, err);
            markFilled(el);
        });
        el.addEventListener("input", () => { delete rejectedFills[el.id]; });
    }
})();
