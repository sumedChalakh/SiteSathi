// SiteSaathi Stage 3 frontend: tap-to-talk Web Speech, text fallback, review card, safe retry.

const SpeechRecognitionCtor =
  window.SpeechRecognition || window.webkitSpeechRecognition || null;

const els = {
  stateBadge: document.getElementById("stateBadge"),
  langSelect: document.getElementById("langSelect"),
  ttsToggleBtn: document.getElementById("ttsToggleBtn"),
  newSessionBtn: document.getElementById("newSessionBtn"),
  statusBanner: document.getElementById("statusBanner"),
  statusMessage: document.getElementById("statusMessage"),
  retryBtn: document.getElementById("retryBtn"),
  chatLog: document.getElementById("chatLog"),
  transcriptBox: document.getElementById("transcriptBox"),
  transcriptText: document.getElementById("transcriptText"),
  reviewStatusText: document.getElementById("reviewStatusText"),
  fieldDate: document.getElementById("fieldDate"),
  fieldSite: document.getElementById("fieldSite"),
  fieldWork: document.getElementById("fieldWork"),
  fieldManpower: document.getElementById("fieldManpower"),
  fieldMaterials: document.getElementById("fieldMaterials"),
  fieldBlockers: document.getElementById("fieldBlockers"),
  savedBanner: document.getElementById("savedBanner"),
  verificationFooter: document.getElementById("verificationFooter"),
  confirmActions: document.getElementById("confirmActions"),
  confirmBtn: document.getElementById("confirmBtn"),
  correctBtn: document.getElementById("correctBtn"),
  pttBtn: document.getElementById("pttBtn"),
  textForm: document.getElementById("textForm"),
  textInput: document.getElementById("textInput"),
  sendBtn: document.getElementById("sendBtn"),
};

const appState = {
  sessionId: null,
  state: "gathering",
  report: null,
  persistedTurnCount: 0,
  ttsEnabled: true,
  isBusy: false,
  isListening: false,
  speechSupported: Boolean(SpeechRecognitionCtor),
  recognition: null,
  finalTranscript: "",
  interimTranscript: "",
  speechErrorShown: false,
  pendingAction: null,
};

function showBanner(message, { isError = false, allowRetry = false } = {}) {
  els.statusMessage.textContent = message;
  els.statusBanner.classList.toggle("is-error", isError);
  els.retryBtn.hidden = !allowRetry;
  els.statusBanner.hidden = false;
}

function clearBanner() {
  els.statusMessage.textContent = "";
  els.retryBtn.hidden = true;
  els.statusBanner.hidden = true;
}

function appendBubble(role, text) {
  const wrapper = document.createElement("div");
  wrapper.className = `bubble ${role === "user" ? "bubble-user" : "bubble-assistant"}`;

  const label = document.createElement("span");
  label.className = "bubble-role";
  label.textContent = role === "user" ? "You" : "SiteSaathi";

  const body = document.createElement("span");
  body.textContent = text;

  wrapper.append(label, body);
  els.chatLog.appendChild(wrapper);
  wrapper.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function setFieldMuted(el, label) {
  el.textContent = "";
  const span = document.createElement("span");
  span.className = "value-muted";
  span.textContent = label;
  el.appendChild(span);
}

function formatNumber(val) {
  return val === null || val === undefined ? "Not stated" : String(val);
}

function formatText(val) {
  return val === null || val === undefined || val === "" ? "Not stated" : String(val);
}

function renderReport(report) {
  if (!report) {
    setFieldMuted(els.fieldDate, "Not stated");
    setFieldMuted(els.fieldSite, "Not stated");
    setFieldMuted(els.fieldWork, "Not stated");
    setFieldMuted(els.fieldManpower, "Not stated");
    setFieldMuted(els.fieldMaterials, "Not stated");
    setFieldMuted(els.fieldBlockers, "Not stated");
    return;
  }

  if (report.report_date) {
    els.fieldDate.textContent = report.report_date;
  } else {
    setFieldMuted(els.fieldDate, "Not stated");
  }

  if (report.site_name) {
    els.fieldSite.textContent = report.site_name;
  } else {
    setFieldMuted(els.fieldSite, "Not stated");
  }

  if (Array.isArray(report.work_done) && report.work_done.length > 0) {
    const lines = report.work_done.map((w) => {
      const loc = formatText(w.location);
      const qty =
        w.quantity === null || w.quantity === undefined
          ? "qty: Not stated"
          : `${w.quantity} ${formatText(w.unit)}`;
      return `${w.activity} (location: ${loc}, ${qty})`;
    });
    els.fieldWork.textContent = lines.join("; ");
  } else {
    setFieldMuted(els.fieldWork, "Not stated");
  }

  if (report.manpower_status === "none") {
    els.fieldManpower.textContent = "None reported";
  } else if (
    report.manpower_status === "reported" &&
    Array.isArray(report.manpower) &&
    report.manpower.length > 0
  ) {
    const lines = report.manpower.map(
      (m) => `${m.trade}: ${formatNumber(m.count)}`
    );
    els.fieldManpower.textContent = lines.join(", ");
  } else {
    setFieldMuted(els.fieldManpower, "Not stated");
  }

  if (report.materials_status === "none") {
    els.fieldMaterials.textContent = "None reported";
  } else if (
    report.materials_status === "reported" &&
    Array.isArray(report.materials) &&
    report.materials.length > 0
  ) {
    const lines = report.materials.map(
      (m) =>
        `${m.name}: ${formatNumber(m.quantity)} ${formatText(m.unit)} (${formatText(m.movement)})`
    );
    els.fieldMaterials.textContent = lines.join("; ");
  } else {
    setFieldMuted(els.fieldMaterials, "Not stated");
  }

  if (Array.isArray(report.blockers) && report.blockers.length > 0) {
    els.fieldBlockers.textContent = report.blockers.join("; ");
  } else {
    setFieldMuted(els.fieldBlockers, "Not stated");
  }
}

function updateControls() {
  els.stateBadge.textContent = appState.state;
  els.stateBadge.className = `state-badge state-${appState.state}`;
  els.reviewStatusText.textContent =
    appState.state === "saved"
      ? "Saved"
      : appState.state === "confirming"
      ? "Ready to confirm"
      : "Draft";

  const isConfirming = appState.state === "confirming";
  const isSaved = appState.state === "saved";

  // Confirm and Correct appear ONLY in confirming state.
  els.confirmActions.hidden = !isConfirming;
  els.confirmBtn.disabled = appState.isBusy || !isConfirming;
  els.correctBtn.disabled = appState.isBusy || !isConfirming;

  // Text fallback stays permanently usable until the report is saved (or request in flight).
  els.textInput.disabled = appState.isBusy || isSaved;
  els.sendBtn.disabled = appState.isBusy || isSaved;

  if (!appState.speechSupported) {
    els.pttBtn.disabled = true;
    els.pttBtn.textContent = "Voice Not Supported Here";
    els.pttBtn.classList.remove("is-listening");
  } else if (appState.isListening) {
    els.pttBtn.disabled = false;
    els.pttBtn.textContent = "Listening... Tap to stop";
    els.pttBtn.classList.add("is-listening");
  } else {
    els.pttBtn.disabled = appState.isBusy || isSaved || !appState.sessionId;
    els.pttBtn.textContent = "Tap to Speak";
    els.pttBtn.classList.remove("is-listening");
  }
}

function speakReply(text) {
  if (!appState.ttsEnabled || !("speechSynthesis" in window) || !text) {
    return;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    const targetLang = els.langSelect.value;
    utterance.lang = targetLang;
    const voices = window.speechSynthesis.getVoices();
    const match = voices.find((v) =>
      v.lang.toLowerCase().startsWith(targetLang.split("-")[0].toLowerCase())
    );
    if (match) {
      utterance.voice = match;
    }
    window.speechSynthesis.speak(utterance);
  } catch {
    // Spoken reply failure must never break the text UI.
  }
}

async function startNewSession() {
  appState.isBusy = true;
  appState.pendingAction = null;
  els.savedBanner.hidden = true;
  els.savedBanner.textContent = "";
  els.chatLog.innerHTML = "";
  els.textInput.placeholder = "Type progress or correction...";
  clearBanner();
  updateControls();

  try {
    const res = await fetch("/api/session", { method: "POST" });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const data = await res.json();
    appState.sessionId = data.session_id;
    appState.state = data.state;
    appState.report = data.report;
    appState.persistedTurnCount = 0;

    renderReport(appState.report);
    appendBubble("assistant", data.greeting);
    speakReply(data.greeting);

    if (!appState.speechSupported) {
      showBanner(
        "Voice input is not supported in this browser. Use the text box below.",
        { isError: false }
      );
    }
  } catch {
    appState.pendingAction = { type: "session" };
    showBanner("Could not connect to start a session. Tap Retry.", {
      isError: true,
      allowRetry: true,
    });
  } finally {
    appState.isBusy = false;
    updateControls();
  }
}

async function submitChatTurn(message, { appendUserBubble = true, expectedTurnCountBeforeSend = null } = {}) {
  const trimmed = message.trim();
  if (!trimmed || !appState.sessionId || appState.state === "saved" || appState.isBusy) {
    return;
  }

  const expectedCount =
    expectedTurnCountBeforeSend !== null
      ? expectedTurnCountBeforeSend
      : appState.persistedTurnCount;

  if (appendUserBubble) {
    appendBubble("user", trimmed);
  }

  appState.isBusy = true;
  appState.pendingAction = null;
  clearBanner();
  updateControls();

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: appState.sessionId, message: trimmed }),
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      showBanner(errData.detail || `Server error (${res.status}).`, { isError: true });
      return;
    }

    const data = await res.json();
    appState.state = data.state;
    appState.report = data.report;
    appState.persistedTurnCount = expectedCount + 2;
    els.textInput.value = "";
    els.textInput.placeholder = "Type progress or correction...";

    renderReport(appState.report);
    appendBubble("assistant", data.reply);
    speakReply(data.reply);
  } catch {
    appState.pendingAction = {
      type: "chat",
      message: trimmed,
      expectedTurnCountBeforeSend: expectedCount,
    };
    showBanner("Network error sending your message. Tap Retry to check and recover safely.", {
      isError: true,
      allowRetry: true,
    });
  } finally {
    appState.isBusy = false;
    updateControls();
  }
}

async function retryPendingAction() {
  const pending = appState.pendingAction;
  if (!pending || appState.isBusy) {
    return;
  }

  if (pending.type === "session") {
    await startNewSession();
    return;
  }

  if (pending.type === "confirm") {
    await confirmCurrentReport();
    return;
  }

  if (pending.type === "chat") {
    appState.isBusy = true;
    clearBanner();
    updateControls();

    try {
      // Check backend session turns before replaying POST /api/chat to avoid duplicate turns.
      const checkRes = await fetch(`/api/session/${encodeURIComponent(appState.sessionId)}`);
      if (!checkRes.ok) {
        throw new Error(`HTTP ${checkRes.status}`);
      }
      const sessionData = await checkRes.json();

      if (sessionData.turns.length > pending.expectedTurnCountBeforeSend) {
        appState.state = sessionData.state;
        appState.report = sessionData.report;
        appState.persistedTurnCount = sessionData.turns.length;
        appState.pendingAction = null;

        const lastTurn = sessionData.turns[sessionData.turns.length - 1];
        renderReport(appState.report);
        if (lastTurn && lastTurn.role === "assistant") {
          appendBubble("assistant", lastTurn.text);
          speakReply(lastTurn.text);
        }
        els.textInput.value = "";
        return;
      }
    } catch {
      appState.isBusy = false;
      updateControls();
      showBanner("Still offline. Check connection and tap Retry.", {
        isError: true,
        allowRetry: true,
      });
      return;
    }

    appState.isBusy = false;
    await submitChatTurn(pending.message, {
      appendUserBubble: false,
      expectedTurnCountBeforeSend: pending.expectedTurnCountBeforeSend,
    });
  }
}

async function confirmCurrentReport() {
  if (!appState.sessionId || appState.state !== "confirming" || appState.isBusy) {
    return;
  }

  appState.isBusy = true;
  appState.pendingAction = null;
  clearBanner();
  updateControls();

  try {
    const res = await fetch("/api/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: appState.sessionId }),
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      showBanner(errData.detail || `Could not confirm (${res.status}).`, { isError: true });
      return;
    }

    const data = await res.json();
    appState.state = data.state;
    appState.report = data.report;
    renderReport(appState.report);

    els.savedBanner.textContent = `Saved Report #${data.report_id}. ${data.verification_note}`;
    els.savedBanner.hidden = false;
    els.verificationFooter.textContent = data.verification_note;

    const savedMsg = "Report confirm aur save ho gaya hai.";
    appendBubble("assistant", savedMsg);
    speakReply(savedMsg);
  } catch {
    appState.pendingAction = { type: "confirm" };
    showBanner("Network error while confirming. Tap Retry to safely confirm.", {
      isError: true,
      allowRetry: true,
    });
  } finally {
    appState.isBusy = false;
    updateControls();
  }
}

function setupSpeechRecognition() {
  if (!SpeechRecognitionCtor) {
    showBanner(
      "Voice input is not supported in this browser. Use the text box below.",
      { isError: false }
    );
    updateControls();
    return;
  }

  const recognition = new SpeechRecognitionCtor();
  recognition.interimResults = true;
  recognition.continuous = true;

  recognition.onresult = (event) => {
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const result = event.results[i];
      const text = result[0]?.transcript || "";
      if (result.isFinal) {
        appState.finalTranscript = `${appState.finalTranscript} ${text}`.trim();
      } else {
        interim = `${interim} ${text}`.trim();
      }
    }
    appState.interimTranscript = interim;
    const preview = [appState.finalTranscript, appState.interimTranscript]
      .filter(Boolean)
      .join(" ");
    els.transcriptText.textContent = preview;
    els.transcriptBox.hidden = !preview;
  };

  recognition.onerror = (event) => {
    appState.speechErrorShown = true;
    if (event.error === "not-allowed" || event.error === "service-not-allowed") {
      showBanner(
        "Microphone permission denied. Allow mic access or type your update below.",
        { isError: true }
      );
    } else if (event.error === "no-speech") {
      showBanner("No speech detected. Tap to speak again or type below.", {
        isError: false,
      });
    } else if (event.error === "network") {
      showBanner(
        "Browser speech service unavailable (network error). You can type your update below.",
        { isError: false }
      );
    } else if (event.error !== "aborted") {
      showBanner(
        `Voice error (${event.error}). Use the text box below to continue.`,
        { isError: true }
      );
    }
  };

  recognition.onend = () => {
    appState.isListening = false;
    updateControls();

    const spoken = [appState.finalTranscript, appState.interimTranscript]
      .filter(Boolean)
      .join(" ")
      .trim();
    appState.finalTranscript = "";
    appState.interimTranscript = "";
    els.transcriptBox.hidden = true;
    els.transcriptText.textContent = "";

    if (spoken) {
      submitChatTurn(spoken);
    } else if (!appState.speechErrorShown) {
      showBanner("No speech detected. Tap to speak again or type below.", {
        isError: false,
      });
    }
    appState.speechErrorShown = false;
  };

  appState.recognition = recognition;
}

els.pttBtn.addEventListener("click", () => {
  if (!appState.recognition || appState.isBusy || appState.state === "saved") {
    return;
  }

  if (appState.isListening) {
    appState.recognition.stop();
    return;
  }

  clearBanner();
  appState.finalTranscript = "";
  appState.interimTranscript = "";
  appState.speechErrorShown = false;
  appState.recognition.lang = els.langSelect.value;

  try {
    appState.isListening = true;
    els.transcriptBox.hidden = false;
    els.transcriptText.textContent = "Listening...";
    updateControls();
    appState.recognition.start();
  } catch {
    appState.isListening = false;
    els.transcriptBox.hidden = true;
    updateControls();
    showBanner("Could not start microphone. Type your update below.", {
      isError: true,
    });
  }
});

els.textForm.addEventListener("submit", (event) => {
  event.preventDefault();
  submitChatTurn(els.textInput.value);
});

els.confirmBtn.addEventListener("click", confirmCurrentReport);

els.correctBtn.addEventListener("click", () => {
  els.textInput.placeholder = "Tell or type what to change (e.g. Nahi, 60 bag tha)";
  els.textInput.focus();
  showBanner("Speak or type your correction and send it.", { isError: false });
});

els.retryBtn.addEventListener("click", retryPendingAction);

els.newSessionBtn.addEventListener("click", () => {
  if (appState.isListening && appState.recognition) {
    appState.recognition.stop();
  }
  startNewSession();
});

els.ttsToggleBtn.addEventListener("click", () => {
  appState.ttsEnabled = !appState.ttsEnabled;
  els.ttsToggleBtn.textContent = appState.ttsEnabled ? "Voice: On" : "Voice: Off";
  els.ttsToggleBtn.setAttribute("aria-pressed", String(appState.ttsEnabled));
  if (!appState.ttsEnabled && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
});

setupSpeechRecognition();
startNewSession();
