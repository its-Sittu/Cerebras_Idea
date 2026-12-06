/* PulseGuard Frontend Controller */

const AXIS_LABELS = [
  ["urgency", "Urgency Pressure"],
  ["fear_coercion", "Fear / Threats"],
  ["authority_spoofing", "Authority Spoof"],
  ["secrecy_isolation", "Secrecy / Isolation"],
  ["off_platform_shift", "Off-Platform Shift"],
  ["financial_access_bait", "Money / OTP / App Bait"],
];

const state = {
  apiKey: sessionStorage.getItem("pg_cerebras_key") || "",
  hasEnvKey: false,
  activeProvider: "demo",
  textModel: sessionStorage.getItem("pg_text_model") || "gpt-oss-120b",
  visionModel: sessionStorage.getItem("pg_vision_model") || "qwen-3.8-27b",
  language: "english",

  scenarios: [],
  presets: [],
  personas: [],

  // Tab 1 state
  transcript: [],
  activeScenario: null,
  scenarioStep: 0,
  autoTimer: null,
  recognition: null,
  isRecording: false,
  micStream: null,
  micAudioCtx: null,
  micRafId: null,
  micRecorder: null,
  micFallbackTimer: null,
  micPeakLevel: 0,
  micLastSttAt: 0,
  micUsingAudioFallback: false,
  camStream: null,

  // Tab 2 state
  xrayImageDataUrl: null,

  // Tab 3 state
  decoyHistory: [],
  decoyLatencies: [],
  capturedIocs: { upi_ids: [], phone_numbers: [], urls: [], emails: [], ifsc_codes: [] },
};

const isLocalAltPort =
  (window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost") &&
  window.location.port !== "" &&
  window.location.port !== "8000";

const API_BASE =
  window.location.protocol === "file:" || isLocalAltPort ? "http://127.0.0.1:8000" : "";

function apiUrl(path) {
  return `${API_BASE}${path}`;
}

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function apiHeaders() {
  const headers = { "Content-Type": "application/json" };
  if (state.apiKey) {
    headers["X-Cerebras-Api-Key"] = state.apiKey;
  }
  return headers;
}

function updateTelemetry(telemetry) {
  if (!telemetry) return;
  const modeBadge = $("modeBadge");
  if (telemetry.mode === "live_cerebras") {
    modeBadge.textContent = "LIVE CEREBRAS";
    modeBadge.className = "metric-value mode-live";
  } else if (telemetry.mode === "live_gemini") {
    modeBadge.textContent = "LIVE GEMINI";
    modeBadge.className = "metric-value mode-live";
  } else {
    modeBadge.textContent = state.apiKey || state.hasEnvKey ? "LIVE READY" : "SIMULATED DEMO";
    modeBadge.className = state.apiKey || state.hasEnvKey ? "metric-value mode-live" : "metric-value mode-demo";
  }
  if (telemetry.latency_ms !== undefined) {
    $("latencyValue").textContent = `${telemetry.latency_ms} ms`;
  }
  if (telemetry.tokens_per_sec && telemetry.tokens_per_sec > 0) {
    $("tpsValue").textContent = `${Math.round(telemetry.tokens_per_sec)} tok/s`;
  } else if (telemetry.mode === "simulated_demo") {
    $("tpsValue").textContent = "Demo";
  }
}

function speakText(text) {
  if (!("speechSynthesis" in window) || !text) return;
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  utter.rate = 1.03;
  window.speechSynthesis.speak(utter);
}

/* ==================== INITIALIZATION ==================== */
async function init() {
  bindTabs();
  bindLanguageSwitch();
  bindApiModal();
  bindCallShield();
  bindXRay();
  bindDecoy();
  renderAxes({});

  try {
    const [healthRes, scenRes] = await Promise.all([
      fetch(apiUrl("/api/health")).then((r) => r.json()),
      fetch(apiUrl("/api/scenarios")).then((r) => r.json()),
    ]);
    state.hasEnvKey = Boolean(healthRes.has_env_api_key);
    state.activeProvider = healthRes.active_provider || "demo";
    if (!sessionStorage.getItem("pg_text_model") && healthRes.default_text_model) {
      state.textModel = healthRes.default_text_model;
    }
    if (!sessionStorage.getItem("pg_vision_model") && healthRes.default_vision_model) {
      state.visionModel = healthRes.default_vision_model;
    }
    if (state.apiKey) {
      $("modeBadge").textContent = "LIVE READY";
      $("modeBadge").className = "metric-value mode-live";
    } else if (healthRes.active_provider === "gemini") {
      $("modeBadge").textContent = "LIVE GEMINI";
      $("modeBadge").className = "metric-value mode-live";
    } else if (healthRes.active_provider === "cerebras") {
      $("modeBadge").textContent = "LIVE CEREBRAS";
      $("modeBadge").className = "metric-value mode-live";
    }

    state.scenarios = scenRes.call_scenarios || [];
    state.presets = scenRes.message_presets || [];
    state.personas = scenRes.decoy_personas || [];

    renderScenarioChips();
    renderPresetChips();
    renderPersonas();
  } catch (err) {
    console.error("Failed to initialize PulseGuard:", err);
  }
}

function bindTabs() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(btn.dataset.tab).classList.add("active");
    });
  });
}

function bindLanguageSwitch() {
  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".lang-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.language = btn.dataset.lang;
    });
  });
}

/* ==================== API MODAL ==================== */
function bindApiModal() {
  $("openApiModalBtn").addEventListener("click", () => {
    $("apiKeyInput").value = state.apiKey;
    $("apiModal").classList.remove("hidden");
  });
  $("closeApiModalBtn").addEventListener("click", () => $("apiModal").classList.add("hidden"));

  $("clearApiKeyBtn").addEventListener("click", () => {
    state.apiKey = "";
    sessionStorage.removeItem("pg_cerebras_key");
    $("apiKeyInput").value = "";
    $("apiSyncStatus").classList.add("hidden");
    $("modeBadge").textContent = state.hasEnvKey ? "LIVE READY" : "SIMULATED DEMO";
    $("modeBadge").className = state.hasEnvKey ? "metric-value mode-live" : "metric-value mode-demo";
    $("apiModal").classList.add("hidden");
  });

  $("saveSyncApiBtn").addEventListener("click", async () => {
    const key = $("apiKeyInput").value.trim();
    const statusBox = $("apiSyncStatus");
    statusBox.classList.remove("hidden");
    statusBox.textContent = "Testing connection and syncing available models...";

    state.apiKey = key;
    if (key) sessionStorage.setItem("pg_cerebras_key", key);

    try {
      const resp = await fetch(apiUrl("/api/models/sync"), { method: "POST", headers: apiHeaders() });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        statusBox.textContent = `❌ ${data.error || "Could not verify API key."}`;
        return;
      }

      const models = data.models || [];
      populateModelSelect("textModelSelect", models, data.recommended_text_model);
      populateModelSelect("visionModelSelect", models, data.recommended_vision_model);

      state.textModel = $("textModelSelect").value;
      state.visionModel = $("visionModelSelect").value;
      sessionStorage.setItem("pg_text_model", state.textModel);
      sessionStorage.setItem("pg_vision_model", state.visionModel);

      const label = data.provider === "gemini" ? "LIVE GEMINI" : "LIVE CEREBRAS";
      $("modeBadge").textContent = label;
      $("modeBadge").className = "metric-value mode-live";
      statusBox.textContent = `✅ Connected (${data.provider || "cerebras"})! Found ${models.length} models. Active: ${state.textModel} & ${state.visionModel}`;
    } catch (err) {
      statusBox.textContent = `❌ Network error: ${err.message}`;
    }
  });

  $("textModelSelect").addEventListener("change", (e) => {
    state.textModel = e.target.value;
    sessionStorage.setItem("pg_text_model", state.textModel);
  });
  $("visionModelSelect").addEventListener("change", (e) => {
    state.visionModel = e.target.value;
    sessionStorage.setItem("pg_vision_model", state.visionModel);
  });
}

function populateModelSelect(selectId, models, recommended) {
  if (!models.length) return;
  const sel = $(selectId);
  sel.innerHTML = models
    .map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`)
    .join("");
  if (recommended && models.includes(recommended)) {
    sel.value = recommended;
  }
}

/* ==================== TAB 1: LIVE CALL SHIELD ==================== */
function renderScenarioChips() {
  const container = $("callScenarioButtons");
  container.innerHTML = state.scenarios
    .map(
      (s) =>
        `<button class="chip-btn" data-scenario-id="${escapeHtml(s.id)}">${escapeHtml(s.title)}</button>`
    )
    .join("");

  container.querySelectorAll(".chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => startScenario(btn.dataset.scenarioId, btn));
  });
}

function startScenario(scenarioId, clickedBtn) {
  resetCallState();
  const scen = state.scenarios.find((s) => s.id === scenarioId);
  if (!scen) return;

  document.querySelectorAll("#callScenarioButtons .chip-btn").forEach((b) => b.classList.remove("active"));
  if (clickedBtn) clickedBtn.classList.add("active");

  state.activeScenario = scen;
  state.scenarioStep = 0;
  $("scenarioControls").classList.remove("hidden");
  updateScenarioProgress();
  advanceScenarioTurn();
}

function updateScenarioProgress() {
  if (!state.activeScenario) return;
  $("scenarioProgress").textContent = `Turn ${state.scenarioStep} / ${state.activeScenario.turns.length}`;
  $("nextTurnBtn").disabled = state.scenarioStep >= state.activeScenario.turns.length;
}

async function advanceScenarioTurn() {
  if (!state.activeScenario || state.scenarioStep >= state.activeScenario.turns.length) {
    stopAutoPlay();
    return;
  }
  const turn = state.activeScenario.turns[state.scenarioStep];
  state.scenarioStep += 1;
  updateScenarioProgress();
  await appendAndAnalyzeCallTurn(turn.speaker, turn.text);
}

function stopAutoPlay() {
  if (state.autoTimer) {
    clearInterval(state.autoTimer);
    state.autoTimer = null;
    $("autoPlayBtn").textContent = "⚡ Auto-Stream Call";
  }
}

function resetCallState() {
  stopAutoPlay();
  state.transcript = [];
  state.activeScenario = null;
  state.scenarioStep = 0;
  $("scenarioControls").classList.add("hidden");
  document.querySelectorAll("#callScenarioButtons .chip-btn").forEach((b) => b.classList.remove("active"));
  $("transcriptFeed").innerHTML =
    `<div class="empty-state">Start your microphone or pick a <strong>Stage Demo Scenario</strong> above to watch Cerebras detect scams mid-sentence.</div>`;
  renderCallHud({
    risk_score: 0,
    verdict: "SAFE",
    scam_type: "Monitoring",
    summary: "No active call analyzed yet.",
    manipulation_axes: {},
    fact_checks: [],
    trap_questions: [],
    early_grooming_alert: "",
  });
  $("callVerdictBadge").textContent = "STANDBY";
}

function bindCallShield() {
  $("resetCallBtn").addEventListener("click", resetCallState);
  $("nextTurnBtn").addEventListener("click", advanceScenarioTurn);
  $("autoPlayBtn").addEventListener("click", () => {
    if (state.autoTimer) {
      stopAutoPlay();
      return;
    }
    $("autoPlayBtn").textContent = "⏸ Pause Stream";
    state.autoTimer = setInterval(async () => {
      if (!state.activeScenario || state.scenarioStep >= state.activeScenario.turns.length) {
        stopAutoPlay();
        return;
      }
      await advanceScenarioTurn();
    }, 2400);
  });

  $("manualCallForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = $("manualCallInput").value.trim();
    if (!text) return;
    $("manualCallInput").value = "";
    await appendAndAnalyzeCallTurn($("speakerSelect").value, text);
  });

  $("micToggleBtn").addEventListener("click", toggleMic);
  $("camToggleBtn").addEventListener("click", toggleCamera);
  $("captureFrameBtn").addEventListener("click", captureAndInspectFrame);

  $("handoverDecoyBtn").addEventListener("click", async () => {
    const callerLines = state.transcript
      .filter((t) => t.speaker.toLowerCase() !== "you")
      .map((t) => t.text)
      .join(" ");
    const handoffMsg =
      callerLines ||
      "Hello, I am calling regarding your urgent account freeze. Send verification fee right now!";
    // Switch to Tab 3
    document.querySelector('.tab-btn[data-tab="tab-decoy"]').click();
    await sendToDecoy(handoffMsg);
  });
}

async function appendAndAnalyzeCallTurn(speaker, text) {
  state.transcript.push({ speaker, text });
  renderTranscriptFeed();

  $("callModelTag").textContent = "Analyzing stream with Cerebras...";
  try {
    const resp = await fetch(apiUrl("/api/call/analyze"), {
      method: "POST",
      headers: apiHeaders(),
      body: JSON.stringify({
        transcript: state.transcript,
        model: state.textModel,
        language: state.language,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      $("callModelTag").textContent = `Error: ${data.error || resp.statusText}`;
      return;
    }
    updateTelemetry(data.telemetry);
    if (data.telemetry) {
      $("callModelTag").textContent = `${data.telemetry.model} • ${data.telemetry.latency_ms} ms`;
    }
    renderCallHud(data);
  } catch (err) {
    $("callModelTag").textContent = `Network error: ${err.message}`;
  }
}

function renderTranscriptFeed() {
  const feed = $("transcriptFeed");
  feed.innerHTML = state.transcript
    .map((t) => {
      const cls = t.speaker.toLowerCase() === "you" ? "you" : "caller";
      return `
        <div class="msg-bubble ${cls}">
          <div class="msg-meta"><span>${escapeHtml(t.speaker)}</span></div>
          <div>${escapeHtml(t.text)}</div>
        </div>
      `;
    })
    .join("");
  feed.scrollTop = feed.scrollHeight;
}

function renderCallHud(data) {
  const score = Math.max(0, Math.min(100, Number(data.risk_score || 0)));
  const circumference = 314;
  const offset = circumference - (score / 100) * circumference;
  const arc = $("riskArc");
  arc.style.strokeDashoffset = offset;

  let color = "var(--safe)";
  let badgeClass = "safe";
  if (score >= 70 || data.verdict === "HIGH_RISK_SCAM") {
    color = "var(--danger)";
    badgeClass = "danger";
  } else if (score >= 35 || data.verdict === "SUSPICIOUS") {
    color = "var(--warn)";
    badgeClass = "suspicious";
  }
  arc.style.stroke = color;

  $("callRiskScore").textContent = `${score}%`;
  const badge = $("callVerdictBadge");
  badge.textContent = (data.verdict || "SAFE").replaceAll("_", " ");
  badge.className = `verdict-pill ${badgeClass}`;

  $("callScamType").textContent = data.scam_type || "Monitoring";
  $("callSummary").textContent = data.summary || "";

  const groomBox = $("groomingAlertBox");
  if (data.early_grooming_alert) {
    groomBox.textContent = `⚠️ ${data.early_grooming_alert}`;
    groomBox.classList.remove("hidden");
  } else {
    groomBox.classList.add("hidden");
  }

  renderAxes(data.manipulation_axes || {});

  const fcList = $("factCheckList");
  const checks = data.fact_checks || [];
  if (!checks.length) {
    fcList.innerHTML = `<div class="muted-box">Claims made by the caller (laws, bank rules, badges) are verified here in &lt;1s.</div>`;
  } else {
    fcList.innerHTML = checks
      .map((fc) => {
        const st = String(fc.status || "UNVERIFIED").toLowerCase();
        const cls = st === "false" ? "false" : st === "verified" ? "verified" : "unverified";
        return `
          <div class="fact-card ${cls}">
            <div><strong>${escapeHtml(fc.status)}:</strong> "${escapeHtml(fc.claim)}"</div>
            <div class="muted" style="margin-top:4px">${escapeHtml(fc.reality)}</div>
          </div>
        `;
      })
      .join("");
  }

  const trapList = $("trapQuestionList");
  const traps = data.trap_questions || [];
  if (!traps.length) {
    trapList.innerHTML = `<div class="muted-box">Tailored counter-questions will appear here to trip up fake callers.</div>`;
  } else {
    trapList.innerHTML = traps
      .map(
        (q, i) => `
        <div class="trap-card">
          <span>${escapeHtml(q)}</span>
          <button class="btn btn-outline btn-sm speak-trap-btn" data-idx="${i}" title="Speak or use">🔊</button>
        </div>
      `
      )
      .join("");
    trapList.querySelectorAll(".speak-trap-btn").forEach((btn) => {
      btn.addEventListener("click", () => speakText(traps[Number(btn.dataset.idx)]));
    });
  }
}

function renderAxes(axes) {
  $("axesGrid").innerHTML = AXIS_LABELS.map(([key, label]) => {
    const val = Math.max(0, Math.min(100, Number(axes[key] || 0)));
    const barColor = val >= 70 ? "var(--danger)" : val >= 35 ? "var(--warn)" : "var(--safe)";
    return `
      <div class="axis-item">
        <div class="axis-head"><span>${label}</span><span>${val}%</span></div>
        <div class="axis-track"><div class="axis-bar" style="width:${val}%;background:${barColor}"></div></div>
      </div>
    `;
  }).join("");
}

/* Live Microphone (Hybrid Web Speech STT + Audio Meter + Gemini Audio Fallback) */
function stopMic() {
  state.isRecording = false;
  state.micUsingAudioFallback = false;

  if (state.recognition) {
    try { state.recognition.onend = null; state.recognition.stop(); } catch {}
    state.recognition = null;
  }
  if (state.micFallbackTimer) {
    clearTimeout(state.micFallbackTimer);
    state.micFallbackTimer = null;
  }
  if (state.micRecorder) {
    try { if (state.micRecorder.state !== "inactive") state.micRecorder.stop(); } catch {}
    state.micRecorder = null;
  }
  if (state.micRafId) {
    cancelAnimationFrame(state.micRafId);
    state.micRafId = null;
  }
  if (state.micAudioCtx) {
    try { state.micAudioCtx.close(); } catch {}
    state.micAudioCtx = null;
  }
  if (state.micStream) {
    state.micStream.getTracks().forEach((t) => t.stop());
    state.micStream = null;
  }

  $("micToggleBtn").textContent = "🎙️ Start Mic";
  $("micToggleBtn").classList.remove("recording");
  $("micStatusBar").classList.add("hidden");
  $("micLevelFill").style.width = "0%";
}

async function startMicLevelMeter(stream) {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return;
  const ctx = new AudioCtx();
  if (ctx.state === "suspended") {
    try { await ctx.resume(); } catch {}
  }
  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 256;
  source.connect(analyser);

  const data = new Uint8Array(analyser.frequencyBinCount);
  state.micAudioCtx = ctx;

  const tick = () => {
    if (!state.isRecording) return;
    analyser.getByteTimeDomainData(data);
    let peak = 0;
    for (let i = 0; i < data.length; i++) {
      const amp = Math.abs(data[i] - 128);
      if (amp > peak) peak = amp;
    }
    const pct = Math.min(100, Math.round((peak / 55) * 100));
    state.micPeakLevel = Math.max(state.micPeakLevel, pct);
    $("micLevelFill").style.width = `${pct}%`;
    state.micRafId = requestAnimationFrame(tick);
  };
  tick();
}

function startAudioChunkFallback() {
  if (!state.isRecording || !state.micStream || state.micUsingAudioFallback) return;
  if (typeof MediaRecorder === "undefined") {
    $("micModeLabel").textContent = "⚠️ Mic fallback unavailable in this browser";
    return;
  }

  state.micUsingAudioFallback = true;
  if (state.recognition) {
    try { state.recognition.onend = null; state.recognition.stop(); } catch {}
    state.recognition = null;
  }

  $("micModeLabel").textContent = "🎙️ Listening (Live Audio → AI)";
  $("micInterimText").textContent = "Speak clearly — audio is processed every ~3.5 seconds...";

  const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
    ? "audio/webm;codecs=opus"
    : (MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "");

  const recordNextSlice = () => {
    if (!state.isRecording || !state.micStream) return;
    const chunks = [];
    state.micPeakLevel = 0;

    const recorder = mimeType
      ? new MediaRecorder(state.micStream, { mimeType })
      : new MediaRecorder(state.micStream);
    state.micRecorder = recorder;

    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunks.push(ev.data);
    };

    recorder.onstop = async () => {
      const ctxRunning = state.micAudioCtx && state.micAudioCtx.state === "running";
      const hadVoice = !ctxRunning || state.micPeakLevel >= 2;
      if (state.isRecording) {
        recordNextSlice();
      }
      if (!hadVoice || !chunks.length) return;

      const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      const reader = new FileReader();
      reader.onloadend = async () => {
        $("micInterimText").textContent = "Transcribing your speech...";
        try {
          const resp = await fetch(apiUrl("/api/call/audio"), {
            method: "POST",
            headers: apiHeaders(),
            body: JSON.stringify({ audio_data_url: reader.result }),
          });
          const resData = await resp.json();
          if (resData.unsupported) {
            $("micModeLabel").textContent = "⚠️ Browser speech blocked; connect Gemini key or type below";
            $("micInterimText").textContent = "Audio transcription fallback requires active Gemini API.";
            return;
          }
          const spoken = (resData.transcript || "").trim();
          if (spoken) {
            $("micInterimText").textContent = `"${spoken}"`;
            await appendAndAnalyzeCallTurn($("speakerSelect").value, spoken);
          } else {
            $("micInterimText").textContent = "Listening for speech...";
          }
        } catch (err) {
          $("micInterimText").textContent = `Audio error: ${err.message}`;
        }
      };
      reader.readAsDataURL(blob);
    };

    recorder.start();
    setTimeout(() => {
      if (recorder.state === "recording") recorder.stop();
    }, 3500);
  };

  recordNextSlice();
}

async function toggleMic() {
  if (state.isRecording) {
    stopMic();
    return;
  }

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    alert("Microphone capture requires HTTPS or localhost in Chrome/Edge.");
    return;
  }

  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (err) {
    alert(`Microphone access denied or unavailable: ${err.message}`);
    return;
  }

  state.micStream = stream;
  state.isRecording = true;
  state.micUsingAudioFallback = false;
  state.micPeakLevel = 0;
  state.micLastSttAt = Date.now();

  $("micToggleBtn").textContent = "⏹ Stop Mic";
  $("micToggleBtn").classList.add("recording");
  $("micStatusBar").classList.remove("hidden");
  $("micInterimText").textContent = "Speak now — live words appear here...";

  await startMicLevelMeter(stream);

  const geminiActive =
    state.activeProvider === "gemini" ||
    state.apiKey.startsWith("AIza") ||
    state.apiKey.startsWith("AQ.");

  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (geminiActive || !SpeechRec) {
    startAudioChunkFallback();
    return;
  }

  $("micModeLabel").textContent = "🎙️ Listening (Live Browser STT)";
  const rec = new SpeechRec();
  rec.continuous = true;
  rec.interimResults = true;
  rec.lang = state.language === "hinglish" ? "hi-IN" : "en-IN";

  rec.onresult = async (event) => {
    state.micLastSttAt = Date.now();
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const result = event.results[i];
      const text = (result[0]?.transcript || "").trim();
      if (!text) continue;
      if (result.isFinal) {
        $("micInterimText").textContent = "Listening...";
        await appendAndAnalyzeCallTurn($("speakerSelect").value, text);
      } else {
        interim += (interim ? " " : "") + text;
      }
    }
    if (interim) {
      $("micInterimText").textContent = interim;
    }
  };

  rec.onerror = (e) => {
    console.warn("SpeechRecognition error:", e.error);
    if (["network", "service-not-allowed", "not-allowed", "language-not-supported"].includes(e.error)) {
      startAudioChunkFallback();
    } else if (e.error === "no-speech") {
      $("micInterimText").textContent = "Listening... (speak closer to mic)";
    }
  };

  rec.onend = () => {
    if (state.isRecording && !state.micUsingAudioFallback) {
      try { rec.start(); } catch {}
    }
  };

  state.recognition = rec;
  try {
    rec.start();
  } catch {
    startAudioChunkFallback();
    return;
  }

  // Auto-switch to Gemini audio fallback if browser STT silently produces nothing despite audible speech
  state.micFallbackTimer = setTimeout(() => {
    if (state.isRecording && !state.micUsingAudioFallback && Date.now() - state.micLastSttAt >= 5000 && state.micPeakLevel >= 12) {
      startAudioChunkFallback();
    }
  }, 5500);
}

/* Camera Frame Check (Cerebras Vision) */
async function toggleCamera() {
  const box = $("cameraBox");
  if (state.camStream) {
    state.camStream.getTracks().forEach((t) => t.stop());
    state.camStream = null;
    box.classList.add("hidden");
    $("camToggleBtn").textContent = "📷 Camera Check";
    return;
  }
  try {
    state.camStream = await navigator.mediaDevices.getUserMedia({ video: true });
    $("callVideo").srcObject = state.camStream;
    box.classList.remove("hidden");
    $("camToggleBtn").textContent = "📷 Hide Camera";
  } catch (err) {
    alert("Could not open webcam: " + err.message);
  }
}

async function captureAndInspectFrame() {
  const video = $("callVideo");
  const canvas = $("frameCanvas");
  if (!video.videoWidth) return;
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0);
  const dataUrl = canvas.toDataURL("image/jpeg", 0.78);

  $("frameStatus").textContent = "Inspecting frame with Cerebras Vision...";
  try {
    const ctx = state.transcript.slice(-3).map((t) => t.text).join(" ");
    const resp = await fetch(apiUrl("/api/call/frame"), {
      method: "POST",
      headers: apiHeaders(),
      body: JSON.stringify({
        image_data_url: dataUrl,
        context_text: ctx,
        vision_model: state.visionModel,
        language: state.language,
      }),
    });
    const data = await resp.json();
    updateTelemetry(data.telemetry);
    $("frameStatus").textContent = `Visual Risk: ${data.visual_risk_score ?? 0}%`;
    const box = $("frameResultBox");
    box.classList.remove("hidden");
    box.innerHTML = `<strong>${escapeHtml(data.document_or_ui_alert || "Frame checked")}</strong><br/>${(data.findings || []).map(escapeHtml).join(" • ")}`;
  } catch (err) {
    $("frameStatus").textContent = `Error: ${err.message}`;
  }
}

/* ==================== TAB 2: MESSAGE / LINK / QR X-RAY ==================== */
function renderPresetChips() {
  const container = $("xrayPresetButtons");
  container.innerHTML = state.presets
    .map((p) => `<button class="chip-btn" data-preset-id="${escapeHtml(p.id)}">${escapeHtml(p.title)}</button>`)
    .join("");
  container.querySelectorAll(".chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const preset = state.presets.find((p) => p.id === btn.dataset.presetId);
      if (preset) {
        $("xrayTextInput").value = preset.text;
        runXrayAnalysis();
      }
    });
  });
}

function bindXRay() {
  $("runXrayBtn").addEventListener("click", runXrayAnalysis);
  $("clearXrayImageBtn").addEventListener("click", clearXrayImage);

  $("xrayImageInput").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      state.xrayImageDataUrl = reader.result;
      $("xrayImagePreview").src = state.xrayImageDataUrl;
      $("xrayImagePreview").classList.remove("hidden");
      $("clearXrayImageBtn").classList.remove("hidden");
      $("xrayFileLabel").textContent = `📎 Attached: ${file.name}`;

      // Native browser QR BarcodeDetector if available
      if ("BarcodeDetector" in window) {
        try {
          const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
          const img = new Image();
          img.src = state.xrayImageDataUrl;
          await img.decode();
          const codes = await detector.detect(img);
          if (codes.length && codes[0].rawValue) {
            const existing = $("xrayTextInput").value.trim();
            const qrVal = codes[0].rawValue;
            if (!existing.includes(qrVal)) {
              $("xrayTextInput").value = existing ? `${existing}\n\n[Decoded QR]: ${qrVal}` : qrVal;
            }
          }
        } catch {
          // Cerebras Vision still inspects the image
        }
      }
    };
    reader.readAsDataURL(file);
  });
}

function clearXrayImage() {
  state.xrayImageDataUrl = null;
  $("xrayImageInput").value = "";
  $("xrayImagePreview").classList.add("hidden");
  $("clearXrayImageBtn").classList.add("hidden");
  $("xrayFileLabel").textContent = "📎 Upload Screenshot, QR Code, or Fake Warrant Image (optional)";
}

async function runXrayAnalysis() {
  const text = $("xrayTextInput").value.trim();
  if (!text && !state.xrayImageDataUrl) {
    alert("Paste a message/URL or upload an image first.");
    return;
  }

  $("runXrayBtn").disabled = true;
  $("runXrayBtn").textContent = "Scanning...";
  try {
    const resp = await fetch(apiUrl("/api/xray/analyze"), {
      method: "POST",
      headers: apiHeaders(),
      body: JSON.stringify({
        text,
        image_data_url: state.xrayImageDataUrl,
        trace_network: $("traceNetworkChk").checked,
        text_model: state.textModel,
        vision_model: state.visionModel,
        language: state.language,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      alert(data.error || "X-Ray scan failed");
      return;
    }
    updateTelemetry(data.telemetry);
    renderXrayResult(data);
  } catch (err) {
    alert("Network error: " + err.message);
  } finally {
    $("runXrayBtn").disabled = false;
    $("runXrayBtn").textContent = "🔬 Run Deep X-Ray";
  }
}

function renderXrayResult(data) {
  const score = Number(data.risk_score || 0);
  $("xrayRiskScore").textContent = `${score} / 100`;
  $("xrayCategory").textContent = data.scam_category || "--";
  $("xrayHeadline").textContent = data.headline || "";
  $("xraySafeAction").textContent = data.safe_action || "--";
  if (data.telemetry) {
    $("xrayModelTag").textContent = `${data.telemetry.model} • ${data.telemetry.latency_ms} ms`;
  }

  const badge = $("xrayVerdictBadge");
  const verdict = String(data.verdict || "SAFE");
  badge.textContent = verdict.replaceAll("_", " ");
  badge.className = `verdict-pill ${score >= 70 ? "danger" : score >= 35 ? "suspicious" : "safe"}`;

  const traps = data.hidden_traps || [];
  $("xrayTrapsList").innerHTML = traps.length
    ? traps.map((t) => `<div class="fact-card ${score >= 70 ? "false" : "unverified"}">${escapeHtml(t)}</div>`).join("")
    : `<div class="muted-box">No hidden psychological or technical traps detected.</div>`;

  const det = data.deterministic || {};
  const detCards = [];
  (det.upi_findings || []).forEach((u) => {
    detCards.push(`
      <div class="det-card">
        <strong>UPI Intent Detected:</strong> <code>${escapeHtml(u.payee_vpa || "unknown")}</code>
        ${u.amount ? `• Amount: <strong>${escapeHtml(u.currency)} ${escapeHtml(u.amount)}</strong>` : ""}
        <div class="muted" style="margin-top:4px">${u.warnings.map(escapeHtml).join(" ")}</div>
      </div>
    `);
  });
  (det.url_findings || []).forEach((u) => {
    const hops = (u.redirect_chain || []).map((h) => `${h.status} → ${h.url}`).join(" | ");
    detCards.push(`
      <div class="det-card">
        <strong>URL Host:</strong> <code>${escapeHtml(u.host)}</code> (Heuristic Risk: ${u.heuristic_score}%)
        <div class="muted" style="margin-top:4px">${u.flags.length ? u.flags.map(escapeHtml).join(" • ") : "No static phishing heuristics triggered."}</div>
        ${hops ? `<div class="muted" style="margin-top:4px"><strong>Redirects:</strong> ${escapeHtml(hops)}</div>` : ""}
      </div>
    `);
  });
  $("xrayDeterministicBox").innerHTML = detCards.length
    ? detCards.join("")
    : `<div class="muted-box">No URLs or UPI payment URIs found in the text.</div>`;
}

/* ==================== TAB 3: AI DECOY & EVIDENCE VAULT ==================== */
function renderPersonas() {
  $("personaSelect").innerHTML = state.personas
    .map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)} — ${escapeHtml(p.tagline)}</option>`)
    .join("");
}

function bindDecoy() {
  $("resetDecoyBtn").addEventListener("click", () => {
    state.decoyHistory = [];
    state.decoyLatencies = [];
    state.capturedIocs = { upi_ids: [], phone_numbers: [], urls: [], emails: [], ifsc_codes: [] };
    $("decoyChatFeed").innerHTML =
      `<div class="empty-state">Type as the scammer below (or click a sample scammer turn above). Watch Cerebras respond in &lt;300ms while extracting scammer evidence!</div>`;
    renderVault();
  });

  $("decoyForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("decoyInput").value.trim();
    if (!msg) return;
    $("decoyInput").value = "";
    await sendToDecoy(msg);
  });

  document.querySelectorAll(".decoy-sample-btn").forEach((btn) => {
    btn.addEventListener("click", () => sendToDecoy(btn.dataset.msg));
  });

  $("exportReportBtn").addEventListener("click", exportCybercrimeReport);
}

async function sendToDecoy(scammerMessage) {
  state.decoyHistory.push({ role: "user", content: scammerMessage });
  renderDecoyChat();

  try {
    const resp = await fetch(apiUrl("/api/decoy/reply"), {
      method: "POST",
      headers: apiHeaders(),
      body: JSON.stringify({
        persona_id: $("personaSelect").value || "sharma_uncle",
        history: state.decoyHistory,
        model: state.textModel,
        language: state.language,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      alert(data.error || "Decoy error");
      return;
    }

    state.decoyHistory.push({ role: "assistant", content: data.reply, latency: data.telemetry?.latency_ms });
    if (data.telemetry?.latency_ms) {
      state.decoyLatencies.push(Number(data.telemetry.latency_ms));
    }
    state.capturedIocs = data.iocs || state.capturedIocs;
    updateTelemetry(data.telemetry);
    renderDecoyChat();
    renderVault();

    if ($("decoySpeakChk").checked) {
      speakText(data.reply);
    }
  } catch (err) {
    alert("Network error: " + err.message);
  }
}

function renderDecoyChat() {
  const feed = $("decoyChatFeed");
  feed.innerHTML = state.decoyHistory
    .map((m) => {
      const isScammer = m.role === "user";
      const label = isScammer ? "Suspected Scammer" : "PulseGuard AI Decoy";
      const lat = m.latency ? `<span>${m.latency} ms</span>` : "";
      return `
        <div class="msg-bubble ${isScammer ? "scammer" : "decoy"}">
          <div class="msg-meta"><span>${label}</span>${lat}</div>
          <div>${escapeHtml(m.content)}</div>
        </div>
      `;
    })
    .join("");
  feed.scrollTop = feed.scrollHeight;
}

function renderTags(elId, items) {
  const el = $(elId);
  el.innerHTML = items && items.length
    ? items.map((x) => `<span class="ioc-tag">${escapeHtml(x)}</span>`).join("")
    : `<span class="muted">None captured yet</span>`;
}

function renderVault() {
  const iocs = state.capturedIocs;
  renderTags("iocUpi", iocs.upi_ids);
  renderTags("iocPhone", iocs.phone_numbers);
  renderTags("iocUrls", iocs.urls);
  renderTags("iocOther", [...(iocs.ifsc_codes || []), ...(iocs.emails || [])]);

  const turns = state.decoyHistory.filter((m) => m.role === "user").length;
  const totalIocs =
    (iocs.upi_ids?.length || 0) +
    (iocs.phone_numbers?.length || 0) +
    (iocs.urls?.length || 0) +
    (iocs.ifsc_codes?.length || 0) +
    (iocs.emails?.length || 0);
  const avgLat = state.decoyLatencies.length
    ? Math.round(state.decoyLatencies.reduce((a, b) => a + b, 0) / state.decoyLatencies.length)
    : "--";

  $("decoyTurnCount").textContent = turns;
  $("decoyAvgLatency").textContent = avgLat === "--" ? "-- ms" : `${avgLat} ms`;
  $("decoyIocCount").textContent = totalIocs;
}

function exportCybercrimeReport() {
  const now = new Date().toISOString();
  const iocs = state.capturedIocs;
  const transcriptRows = state.decoyHistory
    .map(
      (m) =>
        `<tr><td><strong>${m.role === "user" ? "Suspected Scammer" : "AI Decoy"}</strong></td><td>${escapeHtml(m.content)}</td></tr>`
    )
    .join("");

  const html = `<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>PulseGuard Cybercrime Evidence Dossier</title>
<style>
  body { font-family: Arial, sans-serif; padding: 32px; color: #111827; max-width: 850px; margin: auto; }
  h1 { border-bottom: 2px solid #dc2626; padding-bottom: 8px; }
  .box { background: #f3f4f6; padding: 14px; border-radius: 8px; margin: 14px 0; }
  table { width: 100%; border-collapse: collapse; margin-top: 12px; }
  th, td { border: 1px solid #d1d5db; padding: 8px 10px; text-align: left; font-size: 14px; }
  th { background: #e5e7eb; }
</style></head>
<body>
  <h1>PulseGuard — Cybercrime Evidence Dossier (1930 / cybercrime.gov.in)</h1>
  <p><strong>Generated At:</strong> ${escapeHtml(now)}</p>
  <div class="box">
    <h3>Extracted Scammer Indicators of Compromise (IOCs)</h3>
    <p><strong>UPI IDs:</strong> ${escapeHtml((iocs.upi_ids || []).join(", ") || "None")}</p>
    <p><strong>Phone Numbers:</strong> ${escapeHtml((iocs.phone_numbers || []).join(", ") || "None")}</p>
    <p><strong>Phishing URLs:</strong> ${escapeHtml((iocs.urls || []).join(", ") || "None")}</p>
    <p><strong>IFSC Codes:</strong> ${escapeHtml((iocs.ifsc_codes || []).join(", ") || "None")}</p>
    <p><strong>Emails:</strong> ${escapeHtml((iocs.emails || []).join(", ") || "None")}</p>
  </div>
  <h3>Captured Conversation Transcript</h3>
  <table><thead><tr><th>Actor</th><th>Message</th></tr></thead><tbody>${transcriptRows || "<tr><td colspan='2'>No decoy transcript captured yet.</td></tr>"}</tbody></table>
</body></html>`;

  const blob = new Blob([html], { type: "text/html" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `pulseguard-evidence-${Date.now()}.html`;
  a.click();
  URL.revokeObjectURL(url);
}

document.addEventListener("DOMContentLoaded", init);
