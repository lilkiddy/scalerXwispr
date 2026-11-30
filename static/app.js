const STRINGS = {
    en: {
        idle: "Press the microphone or the space bar to speak",
        listening: "Listening… speak now",
        thinking: "Thinking…",
        speaking: "Speaking…",
        ready: "Your turn. Press the microphone or space bar.",
        starting: "Starting…",
        micDenied: "Microphone permission denied: ",
        error: "Something went wrong. Please try again.",
        noSpeech: "(no speech detected)",
        confirmTitle: { set_consent: "Accept the terms?", submit_form: "Submit the application?" },
        confirmHint: "You can also say yes or no.",
        yes: "YES", no: "NO",
        phases: { inspect: "Reading form", collect: "Collecting", verify: "Verifying", legal: "Reviewing terms", confirm: "Confirm", execute: "Filling form", done: "Done" },
    },
    ta: {
        idle: "பேச மைக் அல்லது ஸ்பேஸ் விசையை அழுத்துங்கள்",
        listening: "கேட்கிறேன்… பேசுங்கள்",
        thinking: "யோசிக்கிறேன்…",
        speaking: "பேசுகிறேன்…",
        ready: "உங்கள் முறை. மைக் அல்லது ஸ்பேஸ் விசையை அழுத்துங்கள்.",
        starting: "தொடங்குகிறது…",
        micDenied: "மைக் அனுமதி மறுக்கப்பட்டது: ",
        error: "ஏதோ தவறு நடந்தது. மீண்டும் முயற்சிக்கவும்.",
        noSpeech: "(பேச்சு கேட்கவில்லை)",
        confirmTitle: { set_consent: "விதிமுறைகளை ஏற்கிறீர்களா?", submit_form: "விண்ணப்பத்தை சமர்ப்பிக்கலாமா?" },
        confirmHint: "நீங்கள் ஆம் அல்லது இல்லை என்றும் சொல்லலாம்.",
        yes: "ஆம்", no: "இல்லை",
        phases: { inspect: "படிவம் படிக்கிறது", collect: "விவரங்கள் சேகரிப்பு", verify: "சரிபார்ப்பு", legal: "விதிமுறைகள் ஆய்வு", confirm: "உறுதிப்படுத்தவும்", execute: "படிவம் நிரப்புதல்", done: "முடிந்தது" },
    },
};

const SILENCE_MS = 2200;      // auto-stop after this much silence once speech was heard
const MAX_RECORD_MS = 30000;
const SPEECH_RMS = 0.02;

let lang = "ta";
let mode = "simple";
let sessionId = null;
let ws = null;
let mediaRecorder = null;
let activeStream = null;
let audioChunks = [];
let isRecording = false;
let isProcessing = false;
let vadTimer = null;
let audioCtx = null;
let pendingConfirm = null;
let ttsAbort = null;
const audioPlayer = new Audio();

const $ = id => document.getElementById(id);
const startScreen = $("startScreen");
const agentScreen = $("agentScreen");
const formFrame = $("formFrame");
const micBtn = $("micBtn");
const statusEl = $("status");
const userText = $("userText");
const aiText = $("aiText");
const stopAudioBtn = $("stopAudioBtn");
const rateSlider = $("rateSlider");

const S = () => STRINGS[lang];
const FORM_URL = new URLSearchParams(location.search).get("form") || "pension.html";

// ---------------------------------------------------------------- start screen
document.querySelectorAll(".choice").forEach(btn => {
    btn.addEventListener("click", () => {
        const group = btn.parentElement;
        group.querySelectorAll(".choice").forEach(b => { b.classList.remove("active"); b.setAttribute("aria-checked", "false"); });
        btn.classList.add("active");
        btn.setAttribute("aria-checked", "true");
        if (btn.dataset.lang) lang = btn.dataset.lang;
        if (btn.dataset.mode) mode = btn.dataset.mode;
    });
});

rateSlider.addEventListener("input", () => {
    $("rateValue").innerText = Number(rateSlider.value).toFixed(1) + "×";
    audioPlayer.playbackRate = Number(rateSlider.value);
});

function setStatus(text) { statusEl.innerText = text; }

function loadForm() {
    return new Promise(resolve => {
        formFrame.onload = () => resolve();
        formFrame.src = "/static/forms/" + FORM_URL;
    });
}

function connectBridge() {
    return new Promise((resolve, reject) => {
        const proto = location.protocol === "https:" ? "wss" : "ws";
        ws = new WebSocket(`${proto}://${location.host}/ws/${sessionId}`);
        ws.onopen = resolve;
        ws.onerror = () => reject(new Error("Could not connect to the server"));
        ws.onmessage = event => handleServerEvent(JSON.parse(event.data));
    });
}

async function startSession() {
    $("startBtn").disabled = true;
    $("startStatus").innerText = S().starting;
    sessionId = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random()).replace(/-/g, "");
    try {
        startScreen.classList.add("hidden");
        agentScreen.classList.remove("hidden");
        document.documentElement.lang = lang === "ta" ? "ta" : "en";
        userText.innerText = "…";
        aiText.innerText = S().starting;
        $("checklist").innerHTML = "";
        await loadForm();
        await connectBridge();
        const data = await postJSON("/session/start", { session_id: sessionId, lang, mode });
        showAI(data.ai_response);
        await speak(data.ai_response);
    } catch (err) {
        aiText.innerText = S().error + " " + err.message;
        setStatus(S().error);
    } finally {
        $("startBtn").disabled = false;
    }
}

async function endSession() {
    stopTTS();
    if (isRecording) stopRecording(true);
    try { await fetch("/session/end", { method: "POST", headers: { "X-Session-Id": sessionId } }); } catch (e) { /* ignore */ }
    if (ws) { ws.onclose = null; ws.close(); ws = null; }
    formFrame.src = "about:blank";             // drops any values typed into the form
    hideConfirm();
    userText.innerText = "…";
    aiText.innerText = "…";
    $("checklist").innerHTML = "";
    sessionId = null;
    agentScreen.classList.add("hidden");
    startScreen.classList.remove("hidden");
    $("startStatus").innerText = "";
}

// ---------------------------------------------------------------- server events + WebMCP tool bridge
async function handleServerEvent(msg) {
    console.debug("[xenon WS <-]", msg.type, msg.type === "tool_call" ? { tool: msg.tool, call_id: msg.call_id } : msg);
    if (msg.type === "tool_call") {
        const result = await runTool(msg.tool, msg.args || {});
        console.debug("[xenon WS -> tool_result]", msg.tool, msg.call_id, result);
        ws.send(JSON.stringify({ type: "tool_result", call_id: msg.call_id, result }));
    } else if (msg.type === "checklist") {
        renderChecklist(msg.items);
    } else if (msg.type === "state") {
        $("phaseTag").innerText = S().phases[msg.phase] || msg.phase;
        if (msg.phase !== "confirm") hideConfirm();
    } else if (msg.type === "confirm_request") {
        showConfirm(msg);
    }
}

async function runTool(name, args) {
    try {
        const tools = formFrame.contentWindow && formFrame.contentWindow.__webmcpTools;
        if (!tools || !tools[name]) return { ok: false, error: { code: "not_ready", message: "Form tool not available: " + name } };
        return await tools[name].execute(args);
    } catch (err) {
        return { ok: false, error: { code: "internal", message: String(err && err.message || err) } };
    }
}

function renderChecklist(items) {
    const icons = { done: "✓", error: "⚠", pending: "○" };
    $("checklist").innerHTML = items.map(item =>
        `<li class="${item.status}"><span class="tick" aria-hidden="true">${icons[item.status] || "○"}</span>${escapeHtml(item.label)}</li>`).join("");
}

function escapeHtml(text) {
    return String(text).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ---------------------------------------------------------------- confirmation dialog
function showConfirm(msg) {
    pendingConfirm = msg;
    $("confirmTitle").innerText = S().confirmTitle[msg.action] || "";
    $("confirmSummary").innerText = msg.summary || "";
    $("confirmRisks").innerHTML = (msg.risks || []).map(r => `<li>${escapeHtml(r)}</li>`).join("");
    $("confirmYes").innerText = S().yes;
    $("confirmNo").innerText = S().no;
    $("confirmHint").innerText = S().confirmHint;
    $("confirmOverlay").classList.remove("hidden");
    $("confirmYes").focus();
}

function hideConfirm() {
    pendingConfirm = null;
    $("confirmOverlay").classList.add("hidden");
}

async function answerConfirm(accepted) {
    if (!pendingConfirm) return;
    const confirmId = pendingConfirm.confirm_id;
    hideConfirm();
    await runTurn(() => postJSON("/confirm", { confirm_id: confirmId, accepted }), accepted ? S().yes : S().no);
}
$("confirmYes").addEventListener("click", () => answerConfirm(true));
$("confirmNo").addEventListener("click", () => answerConfirm(false));

// ---------------------------------------------------------------- turn handling
async function postJSON(url, body) {
    const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Session-Id": sessionId || "" },
        body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error("Server error " + res.status);
    return res.json();
}

function showAI(text) { aiText.innerText = text || "…"; }

async function runTurn(requestFn, shownUserText) {
    if (isProcessing) return;
    isProcessing = true;
    micBtn.disabled = true;
    setStatus(S().thinking);
    if (shownUserText !== undefined) userText.innerText = shownUserText || S().noSpeech;
    let reply = null;
    try {
        const data = await requestFn();
        console.debug("[xenon turn]", data);
        if (data.transcription !== undefined) userText.innerText = data.transcription || S().noSpeech;
        reply = data.ai_response;
        showAI(reply);
    } catch (err) {
        console.error("[xenon turn error]", err);
        setStatus(S().error);
        showAI(S().error + " " + err.message);
    } finally {
        isProcessing = false;
        micBtn.disabled = false;
    }
    if (reply) await speak(reply);
}

async function sendTyped(event) {
    event.preventDefault();
    const input = $("textInput");
    const text = input.value.trim();
    if (!text) return false;
    input.value = "";
    stopTTS();
    await runTurn(() => postJSON("/chat", { text, lang }), text);
    return false;
}

// ---------------------------------------------------------------- speech output
function stopTTS() {
    if (ttsAbort) { ttsAbort.abort(); ttsAbort = null; }
    audioPlayer.pause();
    audioPlayer.currentTime = 0;
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    stopAudioBtn.classList.add("hidden");
}

function speakBrowserFallback(text) {
    if (!("speechSynthesis" in window)) return Promise.resolve();
    return new Promise(resolve => {
        const timer = setTimeout(resolve, Math.max(4000, text.length * 120));
        const done = () => { clearTimeout(timer); resolve(); };
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = lang === "ta" ? "ta-IN" : "en-IN";
        utter.rate = Number(rateSlider.value);
        utter.onend = done;
        utter.onerror = done;
        stopAudioBtn.classList.remove("hidden");
        window.speechSynthesis.speak(utter);
    });
}

async function speak(text) {
    stopTTS();
    const controller = new AbortController();
    ttsAbort = controller;
    let url = null;
    try {
        setStatus(S().speaking);
        const res = await fetch("/synthesize", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text, lang, rate: 1.0 }),
            signal: controller.signal,
        });
        if (!res.ok) throw new Error("TTS error " + res.status);
        if (controller.signal.aborted) return;
        url = URL.createObjectURL(await res.blob());
        audioPlayer.src = url;
        audioPlayer.preservesPitch = true;
        audioPlayer.playbackRate = Number(rateSlider.value);
        stopAudioBtn.classList.remove("hidden");
        await audioPlayer.play();
        await new Promise(resolve => {
            audioPlayer.onended = resolve;
            audioPlayer.onerror = resolve;
            audioPlayer.onpause = resolve;
        });
    } catch (err) {
        if (err.name === "AbortError") return;
        console.error("TTS failed, using browser fallback:", err.message);
        await speakBrowserFallback(text);
    } finally {
        if (url) URL.revokeObjectURL(url);
        if (ttsAbort === controller) ttsAbort = null;
    }
    stopAudioBtn.classList.add("hidden");
    if (!isRecording && !isProcessing) {
        setStatus(S().ready);
        if ($("handsFree").checked && !pendingConfirm && sessionId && !agentScreen.classList.contains("hidden")) {
            toggleRecording();
        }
    }
}

// ---------------------------------------------------------------- speech input (with silence auto-stop)
function releaseMic() {
    if (vadTimer) { clearInterval(vadTimer); vadTimer = null; }
    if (audioCtx) { audioCtx.close().catch(() => {}); audioCtx = null; }
    if (activeStream) { activeStream.getTracks().forEach(t => t.stop()); activeStream = null; }
}

function fileExtension(mime) {
    const m = (mime || "").toLowerCase();
    if (m.includes("ogg")) return "ogg";
    if (m.includes("mp4")) return "mp4";
    if (m.includes("wav")) return "wav";
    return "webm";
}

function watchSilence(stream) {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const analyser = audioCtx.createAnalyser();
    analyser.fftSize = 1024;
    audioCtx.createMediaStreamSource(stream).connect(analyser);
    const buffer = new Float32Array(analyser.fftSize);
    const startedAt = Date.now();
    let heardSpeech = false;
    let lastSpeechAt = Date.now();
    vadTimer = setInterval(() => {
        analyser.getFloatTimeDomainData(buffer);
        const rms = Math.sqrt(buffer.reduce((sum, v) => sum + v * v, 0) / buffer.length);
        const now = Date.now();
        if (rms > SPEECH_RMS) { heardSpeech = true; lastSpeechAt = now; }
        if ((heardSpeech && now - lastSpeechAt > SILENCE_MS) || now - startedAt > MAX_RECORD_MS) {
            stopRecording(false);
        }
    }, 100);
}

async function toggleRecording() {
    if (isProcessing) return;
    if (isRecording) { stopRecording(false); return; }

    stopTTS();
    try {
        activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        mediaRecorder = new MediaRecorder(activeStream);
        audioChunks = [];
        mediaRecorder.ondataavailable = e => { if (e.data.size > 0) audioChunks.push(e.data); };
        mediaRecorder.onstop = async () => {
            const mime = mediaRecorder.mimeType || "audio/webm";
            const discard = mediaRecorder.discard;
            releaseMic();
            if (discard) return;
            const blob = new Blob(audioChunks, { type: mime });
            await runTurn(async () => {
                const form = new FormData();
                form.append("file", blob, `recording.${fileExtension(mime)}`);
                const res = await fetch("/transcribe", {
                    method: "POST",
                    headers: { "X-Session-Id": sessionId, "X-Lang": lang },
                    body: form,
                });
                if (!res.ok) throw new Error("Server error " + res.status);
                return res.json();
            });
        };
        mediaRecorder.start();
        watchSilence(activeStream);
        isRecording = true;
        micBtn.classList.add("recording");
        micBtn.innerText = "⏹️";
        setStatus(S().listening);
    } catch (err) {
        releaseMic();
        setStatus(S().micDenied + err.message);
    }
}

function stopRecording(discard) {
    if (!isRecording || !mediaRecorder) return;
    mediaRecorder.discard = discard;
    isRecording = false;
    micBtn.classList.remove("recording");
    micBtn.innerText = "🎙️";
    mediaRecorder.stop();
    if (!discard) setStatus(S().thinking);
}

// Space bar toggles the microphone (keyboard-only and low-vision friendly)
document.addEventListener("keydown", event => {
    if (event.code !== "Space" || agentScreen.classList.contains("hidden")) return;
    const tag = (event.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea") return;
    if (!$("confirmOverlay").classList.contains("hidden")) return;
    event.preventDefault();
    toggleRecording();
});

window.addEventListener("beforeunload", () => {
    if (sessionId) navigator.sendBeacon("/session/end?sid=" + sessionId);   // best effort; the server also expires idle sessions
});
