/* ==========================================================================
   NOVA 2.0 — Gemini Live WebRTC Voice Call + Direct Gemini Agent + Studio TTS
   RULE BRIDGE Enterprise v6.2 · Easy Way Development Team
   ==========================================================================
   1) مكالمة صوتية حية حقيقية مباشرة مع Gemini Live 1 (Native Browser WebRTC):
      - تكلّم بطبيعتك بالعربي المصري أو الإنجليزي (زي ChatGPT Voice Mode)
      - صوت مصري بشري 100% من Google Gemini (ar-eg-techagent-12 / ar-eg-techagent-6)
      - تنفيذ حقيقي للأدوات عبر DataChannel "events" (بحث وظائف، تقديم فوري، أوراق رسمية)
      - مزامنة حقيقية 60 FPS لحركة فم NOVA مع موجة الصوت الفعلية (Web Audio AnalyserNode)
      - مقاطعة فورية للكلام (Barge-In) وترجمة حية للكلام على الشاشة (Live Captions)
   2) محادثة مباشرة ذكية مع Gemini + صوت Gemini 3.8 Neural TTS للكتابة أو الأجهزة بلا مايك
   3) تصميم Mobile-First بشاشة كاملة 100dvh وتبويب واضح (مكالمة صوتية | المحادثة والوظائف)
   ========================================================================== */

(function () {
  "use strict";

  const AVATAR_SRC = "assets/nova-avatar.jpg";
  const VOICE_PREF_KEY = "rulebridge_nova_voice_gender";
  const MUTE_KEY = "rulebridge_nova_muted";
  const BOOST_KEY = "rulebridge_nova_boost";
  const THEME_MODE_KEY = "rulebridge_theme_mode";

  function escHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeExternalUrl(raw) {
    const u = String(raw || "").trim();
    return /^https?:\/\//i.test(u) ? u : "";
  }

  function firstNameOf(profile) {
    const full = String((profile && profile.full_name) || "").trim();
    if (!full) return "";
    return full.split(/\s+/)[0] || "";
  }

  // ---- أيقونات SVG نقية (صفر إيموجي) ----
  const ICONS = {
    mic: '<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/>',
    micOff: '<line x1="1" y1="1" x2="23" y2="23"/><path d="M9 9v3a3 3 0 0 0 5.12 2.12M15 9.34V4a3 3 0 0 0-5.94-.6"/><path d="M17 16.95A7 7 0 0 1 5 12v-2m14 0v2a7 7 0 0 1-.11 1.23"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/>',
    phone: '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>',
    phoneOff: '<path d="M10.68 13.31a16 16 0 0 0 3.41 2.6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7 2 2 0 0 1 1.72 2v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.42 19.42 0 0 1-3.33-2.67m-2.67-3.34a19.79 19.79 0 0 1-3.07-8.63A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91"/><line x1="23" y1="1" x2="1" y2="23"/>',
    volOn: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>',
    volOff: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/>',
    send: '<line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/>',
    close: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    sparkles: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/>',
    chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    check: '<polyline points="20 6 9 17 4 12"/>',
    play: '<circle cx="12" cy="12" r="10"/><polygon points="10 8 16 12 10 16 10 8"/>',
    award: '<circle cx="12" cy="8" r="6"/><path d="M15.477 12.89 17 22l-5-3-5 3 1.523-9.11"/>',
    external: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
    refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    waves: '<path d="M2 12h2"/><path d="M6 8v8"/><path d="M10 4v16"/><path d="M14 7v10"/><path d="M18 9v6"/><path d="M22 12h-2"/>',
    pause: '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>',
    playFlat: '<polygon points="6 4 20 12 6 20 6 4"/>',
    sun: '<circle cx="12" cy="12" r="4"/><line x1="12" y1="2" x2="12" y2="5"/><line x1="12" y1="19" x2="12" y2="22"/><line x1="4.22" y1="4.22" x2="6.34" y2="6.34"/><line x1="17.66" y1="17.66" x2="19.78" y2="19.78"/><line x1="2" y1="12" x2="5" y2="12"/><line x1="19" y1="12" x2="22" y2="12"/><line x1="4.22" y1="19.78" x2="6.34" y2="17.66"/><line x1="17.66" y1="6.34" x2="19.78" y2="4.22"/>',
    moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    boost: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><line x1="19" y1="9" x2="19" y2="15"/><line x1="16" y1="12" x2="22" y2="12"/>',
    brain: '<path d="M9.5 2A2.5 2.5 0 0 1 12 4.5v15a2.5 2.5 0 0 1-4.96.44 2.5 2.5 0 0 1-2.96-3.08 3 3 0 0 1-.34-5.58 2.5 2.5 0 0 1 1.32-4.24 2.5 2.5 0 0 1 1.98-3A2.5 2.5 0 0 1 9.5 2Z"/><path d="M14.5 2A2.5 2.5 0 0 0 12 4.5v15a2.5 2.5 0 0 0 4.96.44 2.5 2.5 0 0 0 2.96-3.08 3 3 0 0 0 .34-5.58 2.5 2.5 0 0 0-1.32-4.24 2.5 2.5 0 0 0-1.98-3A2.5 2.5 0 0 0 14.5 2Z"/>',
    trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
    zap: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
  };

  function ico(name, size) {
    const s = size || 16;
    return `<svg class="ico" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
  }

  // ---- حالة استوديو NOVA 2.0 ----
  const nova = {
    open: false,
    ctx: null, // { getProfile, api, apiBase, getToken, toast, navigateAction }
    mobileTab: "voice", // "voice" | "chat"
    unreadChatBadge: 0,
    state: "idle", // idle | connecting | listening | thinking | speaking | happy
    messages: [],
    lastJobs: [],
    activeExamId: "",
    lastUserSpoken: "",
    suggestions: ["اظهرلي الوظائف المناسبة لي", "اعمل لي اختبار صوتي", "شغل أونلاين", "ورق كعب العمل"],
    voiceGender: (function () {
      try { return localStorage.getItem(VOICE_PREF_KEY) || "male"; } catch (e) { return "male"; }
    })(),
    speakerMuted: (function () {
      try { return localStorage.getItem(MUTE_KEY) === "1"; } catch (e) { return false; }
    })(),
    boostLevel: (function () {
      try {
        const saved = localStorage.getItem(BOOST_KEY);
        return (saved === "normal" || saved === "high" || saved === "max") ? saved : "high";
      } catch (e) {
        return "high";
      }
    })(),
    // ---- حالة مكالمة Gemini Live WebRTC الحية ----
    liveActive: false,
    liveConnecting: false,
    micMuted: false,
    callPaused: false,
    pc: null,
    dc: null,
    localStream: null,
    remoteAudioEl: null,
    liveAudioCtx: null,
    liveGainNode: null,
    liveCompNode: null,
    liveMasterActive: false,
    remoteAnalyser: null,
    remoteData: null,
    micAnalyser: null,
    micData: null,
    liveInteractionId: "",
    activeTranscripts: {}, // { [transcriptId]: { source, msgIdx, text } }
    pendingSteps: {}, // تجميع خطوات function_call لو وصلت عبر step.start/delta
    handledCallIds: {},
    captionRole: "",
    captionText: "",
    // ---- حالة الذكاء متعدد الموديلات والذاكرة الدائمة (NOVA 4.0 Core) ----
    reasoningMode: "auto", // "auto" | "deep" | "fast"
    memoryOpen: false,
    memories: [],
    memoryCount: 0,
    // ---- حالة المتابعة الصوتية أثناء البحث + حماية المايك أثناء الكتابة ----
    toolFillerTimer: 0,
    fillerAudioEl: null,
    fillerSourceNode: null,
    fillerPlaying: false,
    fillerCache: {},
    fillerRawCache: {},
    typingMicGuard: false,
    typingGuardTimer: 0,
    // ---- حالة صوت Gemini 3.8 Neural TTS للرسائل النصية ----
    ttsAudioEl: null,
    ttsAudioCtx: null,
    ttsGainNode: null,
    ttsCompNode: null,
    ttsAnalyser: null,
    ttsData: null,
    ttsAbort: null,
    ttsPlaying: false,
    ttsPaused: false,
    // ---- متغيرات محرك التحريك الحي 60 FPS ----
    rafId: 0,
    startTime: 0,
    nextBlinkAt: 0,
    blinkStart: -1,
    speechEnergy: 0,
    mouthOpacity: 0,
    micLevel: 0,
    gazeX: 0,
    gazeY: 0,
    targetGazeX: 0,
    targetGazeY: 0,
    happyTimer: 0,
    busySending: false,
  };

  function isPlatformDark() {
    return document.documentElement.classList.contains("theme-dark");
  }

  function syncNovaThemeUI() {
    const dark = isPlatformDark();
    const modal = document.getElementById("nova-studio-modal");
    const backdrop = document.getElementById("nova-studio-backdrop");
    if (modal) modal.setAttribute("data-theme", dark ? "dark" : "light");
    if (backdrop) backdrop.setAttribute("data-theme", dark ? "dark" : "light");
    const btn = document.getElementById("nova-btn-theme");
    if (btn) {
      btn.setAttribute("title", dark ? "التبديل للوضع الفاتح (Light Mode)" : "التبديل للوضع الداكن (Dark Mode)");
      btn.innerHTML = `${ico(dark ? "sun" : "moon", 15)} <span>${dark ? "فاتح" : "داكن"}</span>`;
    }
  }

  function computeVoiceGain() {
    if (nova.speakerMuted || nova.callPaused) return 0;
    const base = nova.voiceGender === "male" ? 1.65 : 1.15;
    const boost = nova.boostLevel === "max" ? 1.75 : (nova.boostLevel === "high" ? 1.35 : 1.0);
    return Math.min(3.2, base * boost);
  }

  function syncAudioGain() {
    const g = computeVoiceGain();
    if (nova.liveGainNode && nova.liveAudioCtx) {
      try {
        nova.liveGainNode.gain.setTargetAtTime(g, nova.liveAudioCtx.currentTime, 0.025);
      } catch (e) {
        nova.liveGainNode.gain.value = g;
      }
    }
    if (nova.remoteAudioEl) {
      // في وضع الماسترنج عبر Web Audio نُبقي العنصر muted=true لمنع الازدواج مع بقاء فك التشفير نشطًا في Chromium
      nova.remoteAudioEl.muted = nova.liveMasterActive ? true : (nova.speakerMuted || nova.callPaused);
    }
    if (nova.ttsGainNode && nova.ttsAudioCtx) {
      try {
        nova.ttsGainNode.gain.setTargetAtTime(g, nova.ttsAudioCtx.currentTime, 0.025);
      } catch (e) {
        nova.ttsGainNode.gain.value = g;
      }
    }
    if (nova.fillerAudioEl) {
      nova.fillerAudioEl.muted = nova.speakerMuted || nova.callPaused;
    }
  }

  function playAcousticCue(kind) {
    if (nova.speakerMuted) return;
    try {
      const ctx = nova.liveAudioCtx || nova.ttsAudioCtx;
      if (!ctx || ctx.state !== "running") return;
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      if (kind === "working") {
        osc.frequency.setValueAtTime(520, now);
        osc.frequency.exponentialRampToValueAtTime(680, now + 0.11);
      } else if (kind === "ready") {
        osc.frequency.setValueAtTime(660, now);
        osc.frequency.exponentialRampToValueAtTime(880, now + 0.11);
      } else if (kind === "pause") {
        osc.frequency.setValueAtTime(520, now);
        osc.frequency.exponentialRampToValueAtTime(360, now + 0.12);
      } else {
        osc.frequency.setValueAtTime(420, now);
        osc.frequency.exponentialRampToValueAtTime(640, now + 0.12);
      }
      gain.gain.setValueAtTime(0.001, now);
      gain.gain.exponentialRampToValueAtTime(0.055, now + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0008, now + 0.14);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.15);
    } catch (e) {}
  }

  function stopToolFiller() {
    if (nova.toolFillerTimer) {
      clearTimeout(nova.toolFillerTimer);
      nova.toolFillerTimer = 0;
    }
    nova.fillerPlaying = false;
    if (nova.fillerSourceNode) {
      try { nova.fillerSourceNode.onended = null; nova.fillerSourceNode.stop(); } catch (e) {}
      nova.fillerSourceNode = null;
    }
    if (nova.fillerAudioEl) {
      try {
        nova.fillerAudioEl.pause();
        nova.fillerAudioEl.currentTime = 0;
      } catch (e) {}
    }
  }

  function applyEffectiveMicEnabled() {
    if (!nova.localStream) return;
    const shouldEnable = Boolean(nova.liveActive && !nova.callPaused && !nova.micMuted && !nova.typingMicGuard);
    nova.localStream.getAudioTracks().forEach((t) => {
      t.enabled = shouldEnable;
    });
  }

  function engageTypingMicGuard(durationMs) {
    if (!nova.liveActive || nova.callPaused || nova.micMuted) return;
    nova.typingMicGuard = true;
    applyEffectiveMicEnabled();
    if (nova.typingGuardTimer) clearTimeout(nova.typingGuardTimer);
    nova.typingGuardTimer = setTimeout(() => {
      nova.typingGuardTimer = 0;
      nova.typingMicGuard = false;
      applyEffectiveMicEnabled();
    }, durationMs || 2200);
  }

  function releaseTypingMicGuard() {
    if (nova.typingGuardTimer) {
      clearTimeout(nova.typingGuardTimer);
      nova.typingGuardTimer = 0;
    }
    if (nova.typingMicGuard) {
      nova.typingMicGuard = false;
      applyEffectiveMicEnabled();
    }
  }

  async function prewarmEgyptianFillerClip() {
    const gender = nova.voiceGender || "male";
    if ((nova.fillerRawCache[gender] && nova.fillerCache[gender]) || !nova.ctx) return;
    try {
      const base = nova.ctx.apiBase ? nova.ctx.apiBase() : "";
      const tok = nova.ctx.getToken ? nova.ctx.getToken() : "";
      const hdrs = { "Content-Type": "application/json" };
      if (tok) hdrs["Authorization"] = "Bearer " + tok;
      const resp = await fetch(base + "/api/ai/nova/tts", {
        method: "POST",
        headers: hdrs,
        body: JSON.stringify({
          text: "طيب خليك معايا، أنا بدوّرلك أهو.",
          voice_gender: gender,
        }),
      });
      if (!resp.ok) return;
      const arrBuf = await resp.arrayBuffer();
      nova.fillerRawCache[gender] = arrBuf;
      nova.fillerCache[gender] = URL.createObjectURL(new Blob([arrBuf], { type: resp.headers.get("content-type") || "audio/wav" }));
    } catch (e) {}
  }

  async function playFillerBufferNow() {
    if (!nova.open || !nova.liveActive || nova.callPaused || nova.speakerMuted) return;
    // لا نتداخل لو كان Gemini نفسه يتحدث بالفعل
    if (nova.speechEnergy > 0.08) return;
    const gender = nova.voiceGender || "male";
    const rawBuf = nova.fillerRawCache[gender];

    // المسار الأسرع والأضمن: تشغيل AudioBuffer مباشرة عبر سياق Web Audio المفتوح والماسترنج الجهوري!
    if (rawBuf && nova.liveAudioCtx) {
      try {
        if (nova.liveAudioCtx.state === "suspended") {
          await nova.liveAudioCtx.resume().catch(() => {});
        }
        const decoded = await nova.liveAudioCtx.decodeAudioData(rawBuf.slice(0));
        if (!nova.open || !nova.liveActive || nova.callPaused || nova.speakerMuted) return;
        const src = nova.liveAudioCtx.createBufferSource();
        src.buffer = decoded;
        const targetNode = nova.liveGainNode || nova.liveAudioCtx.destination;
        src.connect(targetNode);
        nova.fillerSourceNode = src;
        nova.fillerPlaying = true;
        src.onended = () => {
          if (nova.fillerSourceNode === src) {
            nova.fillerSourceNode = null;
            nova.fillerPlaying = false;
          }
        };
        src.start(0);
        return;
      } catch (e) {}
    }

    // احتياطي عبر عنصر audio لو لم يتوفر AudioBuffer
    const url = nova.fillerCache[gender];
    if (url) {
      if (!nova.fillerAudioEl) {
        nova.fillerAudioEl = document.createElement("audio");
        nova.fillerAudioEl.setAttribute("playsinline", "");
      }
      nova.fillerAudioEl.src = url;
      nova.fillerAudioEl.volume = 1.0;
      nova.fillerAudioEl.muted = false;
      nova.fillerPlaying = true;
      nova.fillerAudioEl.onended = () => { nova.fillerPlaying = false; };
      nova.fillerAudioEl.play().catch(() => { nova.fillerPlaying = false; });
    }
  }

  function scheduleToolSpokenFiller(toolName) {
    stopToolFiller();
    if (nova.speakerMuted || nova.callPaused || !nova.liveActive) return;
    // ننتظر 100ms فقط لنتأكد أن Gemini لم يبدأ كلامه فورًا، ثم ننطق «طيب خليك معايا، أنا بدوّرلك أهو» فورًا!
    nova.toolFillerTimer = setTimeout(() => {
      nova.toolFillerTimer = 0;
      playFillerBufferNow();
    }, toolName === "answer_voice_exam_question" ? 260 : 100);
  }

  // ---- تحديث الحالة التعبيرية لـ NOVA ----
  function setNovaState(nextState, customLabel) {
    // قفل صارم لحالة الإيقاف المؤقت: لا تسمح لأحداث الخادم بإرجاع الحالة إلى "أستمع" أثناء الإيقاف المؤقت!
    if (nova.liveActive && nova.callPaused && nextState !== "paused" && nextState !== "idle") {
      syncCallControlsUI();
      return;
    }
    nova.state = nextState;
    const stage = document.getElementById("nova-stage-box");
    const pill = document.getElementById("nova-live-status");
    const miniPill = document.getElementById("nova-mini-status");

    if (stage) stage.setAttribute("data-state", nextState);

    const labels = {
      idle: nova.liveActive
        ? (nova.micMuted ? "المكالمة متصلة — الميكروفون مكتوم" : "المكالمة الحية متصلة — تكلّم بطبيعتك الآن")
        : "جاهز للمكالمة الصوتية الحية أو المحادثة",
      connecting: "جارٍ الاتصال السريع بـ Gemini Live…",
      listening: "أستمع إليك حيًا الآن…",
      thinking: "خليك معايا… بدوّرلك في البيانات الحقيقية أهو",
      speaking: "نوفا يتحدث معك الآن…",
      paused: "المكالمة متوقفة مؤقتًا — اضغط «استئناف» للمتابعة",
      happy: "تم بنجاح — جاهز لخطوتك التالية!",
    };
    const txt = customLabel || labels[nextState] || labels.idle;
    if (pill) {
      pill.textContent = txt;
      pill.setAttribute("data-state", nextState);
    }
    if (miniPill) {
      miniPill.textContent = txt;
      miniPill.setAttribute("data-state", nextState);
    }
    syncCallControlsUI();
  }

  function triggerHappyBrief() {
    if (nova.liveActive && nova.callPaused) return;
    clearTimeout(nova.happyTimer);
    setNovaState("happy");
    nova.happyTimer = setTimeout(() => {
      if (nova.open && nova.state === "happy" && !nova.callPaused) {
        setNovaState(nova.liveActive ? (nova.micMuted ? "idle" : "listening") : "idle");
      }
    }, 2400);
  }

  function updateLiveCaption(role, text) {
    nova.captionRole = role || "";
    nova.captionText = String(text || "").trim();
    const box = document.getElementById("nova-live-caption");
    if (!box) return;
    if (!nova.captionText) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    box.hidden = false;
    const badge = role === "user" ? "أنت" : "NOVA";
    box.innerHTML = `<span class="nova-cap-tag ${role === "user" ? "is-user" : "is-bot"}">${badge}</span><span>${escHtml(nova.captionText)}</span>`;
  }

  function syncCallControlsUI() {
    const callBtn = document.getElementById("nova-call-btn");
    const muteMicBtn = document.getElementById("nova-mic-mute-btn");
    const pauseBtn = document.getElementById("nova-pause-btn");
    const boostBtn = document.getElementById("nova-btn-boost");
    const liveBadge = document.getElementById("nova-engine-badge");
    const chatDot = document.getElementById("nova-chat-tab-badge");

    if (callBtn) {
      callBtn.disabled = nova.liveConnecting;
      callBtn.classList.toggle("is-live", nova.liveActive);
      callBtn.classList.toggle("is-connecting", nova.liveConnecting);
      if (nova.liveConnecting) {
        callBtn.innerHTML = `${ico("waves", 20)}<span>جارٍ الاتصال…</span>`;
      } else if (nova.liveActive) {
        callBtn.innerHTML = `${ico("phoneOff", 20)}<span>إنهاء</span>`;
      } else {
        callBtn.innerHTML = `${ico("phone", 20)}<span>ابدأ مكالمة صوتية حية</span>`;
      }
    }

    if (muteMicBtn) {
      muteMicBtn.hidden = !nova.liveActive;
      muteMicBtn.classList.toggle("is-muted", nova.micMuted);
      muteMicBtn.innerHTML = `${ico(nova.micMuted ? "micOff" : "mic", 19)}<span>${nova.micMuted ? "فتح المايك" : "كتم"}</span>`;
    }

    if (pauseBtn) {
      const canPause = nova.liveActive || nova.ttsPlaying || nova.ttsPaused;
      const isPaused = nova.liveActive ? nova.callPaused : nova.ttsPaused;
      pauseBtn.hidden = !canPause;
      pauseBtn.classList.toggle("is-paused", isPaused);
      pauseBtn.innerHTML = `${ico(isPaused ? "playFlat" : "pause", 18)}<span>${isPaused ? "استئناف" : "إيقاف مؤقت"}</span>`;
    }

    if (boostBtn) {
      const boostLabels = { normal: "صوت عادي", high: "صوت عالي +", max: "صوت مرتفع ++" };
      boostBtn.classList.toggle("is-boosted", nova.boostLevel !== "normal");
      boostBtn.innerHTML = `${ico("boost", 15)} <span>${boostLabels[nova.boostLevel] || "صوت عالي +"}</span>`;
    }

    const miniCallBtn = document.getElementById("nova-mini-call-btn");
    if (miniCallBtn) {
      miniCallBtn.classList.toggle("is-live", nova.liveActive && !nova.callPaused);
      miniCallBtn.innerHTML = nova.liveActive
        ? `${ico(nova.callPaused ? "pause" : "waves", 13)} <span>${nova.callPaused ? "متوقف مؤقتًا" : "المكالمة نشطة"}</span>`
        : `${ico("phone", 13)} <span>صوت حي</span>`;
    }

    const miniPauseBtn = document.getElementById("nova-mini-pause-btn");
    if (miniPauseBtn) {
      miniPauseBtn.hidden = !nova.liveActive;
      miniPauseBtn.classList.toggle("is-paused", nova.callPaused);
      miniPauseBtn.setAttribute("aria-label", nova.callPaused ? "استئناف المكالمة" : "إيقاف مؤقت");
      miniPauseBtn.innerHTML = ico(nova.callPaused ? "playFlat" : "pause", 14);
    }

    const miniMicBtn = document.getElementById("nova-mini-mic-btn");
    if (miniMicBtn) {
      miniMicBtn.hidden = !nova.liveActive;
      miniMicBtn.classList.toggle("is-muted", nova.micMuted);
      miniMicBtn.setAttribute("aria-label", nova.micMuted ? "فتح المايك" : "كتم المايك");
      miniMicBtn.innerHTML = ico(nova.micMuted ? "micOff" : "mic", 14);
    }

    if (liveBadge) {
      liveBadge.textContent = nova.liveActive
        ? (nova.callPaused ? "Gemini Live · موقوف مؤقتًا" : "Gemini Live · متصل")
        : "Gemini AI · مباشر";
      liveBadge.classList.toggle("is-live", nova.liveActive && !nova.callPaused);
      liveBadge.classList.toggle("is-paused", nova.liveActive && nova.callPaused);
    }

    if (chatDot) {
      chatDot.hidden = nova.unreadChatBadge <= 0;
      chatDot.textContent = String(nova.unreadChatBadge);
    }

    const memCountEl = document.getElementById("nova-mem-count");
    if (memCountEl) {
      memCountEl.hidden = nova.memoryCount <= 0;
      memCountEl.textContent = String(nova.memoryCount);
    }
    const modeBtn = document.getElementById("nova-btn-mode");
    if (modeBtn) {
      const mLabels = { auto: "ذكي تلقائي", deep: "تفكير عميق", fast: "رد سريع" };
      modeBtn.classList.toggle("is-deep", nova.reasoningMode === "deep");
      modeBtn.innerHTML = `${ico(nova.reasoningMode === "deep" ? "brain" : "zap", 13)} <span>${mLabels[nova.reasoningMode] || "ذكي تلقائي"}</span>`;
    }
  }

  // ---- إدارة الذاكرة المهنية الدائمة (NOVA 4.0 Persistent Career Memory) ----
  async function loadNovaMemories() {
    if (!nova.ctx) return;
    try {
      const data = await nova.ctx.api("/api/ai/nova/memories");
      nova.memories = Array.isArray(data.items) ? data.items : [];
      nova.memoryCount = Number(data.count || nova.memories.length || 0);
      syncCallControlsUI();
      if (nova.memoryOpen) renderMemoryPanel();
    } catch (e) {}
  }

  function renderMemoryPanel() {
    const panel = document.getElementById("nova-memory-panel");
    if (!panel) return;
    panel.hidden = !nova.memoryOpen;
    if (!nova.memoryOpen) return;

    const signedIn = Boolean(nova.ctx && nova.ctx.getProfile && nova.ctx.getProfile());
    if (!signedIn) {
      panel.innerHTML = `
        <div class="nova-mem-head">
          <b>${ico("brain", 15)} الذاكرة المهنية الدائمة (NOVA 4.0)</b>
          <button type="button" class="nova-mini-btn" data-nova-act="toggle-memory">${ico("close", 13)}</button>
        </div>
        <div class="nova-mem-empty">سجّل دخولك لحسابك حتى يتذكّر نوفا أهدافك المهنية وراتبك المستهدف ونتائج اختباراتك في كل مرة تعود فيها.</div>`;
      return;
    }

    const listHtml = nova.memories.length
      ? nova.memories.map((m) => `
          <div class="nova-mem-item">
            <div style="min-width:0;flex:1">
              <span class="nova-mem-cat">${escHtml(m.category_label || m.category)}</span>
              <div class="nova-mem-txt">${escHtml(m.content)}</div>
            </div>
            <button type="button" class="nova-mem-del" data-nova-act="delete-memory" data-mem-id="${m.id}" title="حذف من الذاكرة" aria-label="حذف من الذاكرة">
              ${ico("trash", 13)}
            </button>
          </div>`).join("")
      : `<div class="nova-mem-empty">لا توجد معلومات محفوظة بعد — اذكر هدفك المهني أو راتبك المستهدف في المحادثة، أو أضف ملاحظة هنا وسيتذكّرها نوفا دائمًا!</div>`;

    panel.innerHTML = `
      <div class="nova-mem-head">
        <b>${ico("brain", 15)} الذاكرة المهنية الدائمة (${nova.memories.length})</b>
        <button type="button" class="nova-mini-btn" data-nova-act="toggle-memory">${ico("close", 13)}</button>
      </div>
      <div class="nova-mem-list">${listHtml}</div>
      <form class="nova-mem-form" id="nova-mem-add-form">
        <input type="text" id="nova-mem-input" maxlength="240" placeholder="أضف معلومة يتذكّرها نوفا عنك دائمًا (مثل: أفضّل شغل أونلاين بـ React)…" />
        <button type="submit" class="nova-mini-btn primary">حفظ</button>
      </form>`;

    const mForm = document.getElementById("nova-mem-add-form");
    if (mForm) {
      mForm.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const inp = document.getElementById("nova-mem-input");
        const val = inp ? inp.value.trim() : "";
        if (val.length < 4) return;
        inp.disabled = true;
        try {
          const out = await nova.ctx.api("/api/ai/nova/memories", {
            method: "POST",
            body: { category: "fact", content: val },
          });
          nova.memories = Array.isArray(out.items) ? out.items : nova.memories;
          nova.memoryCount = Number(out.count || nova.memories.length);
          syncCallControlsUI();
          renderMemoryPanel();
          if (nova.ctx.toast) nova.ctx.toast("تم الحفظ في ذاكرة نوفا الدائمة!", "ok");
        } catch (err) {
          if (nova.ctx.toast) nova.ctx.toast(err.message || "تعذر حفظ المعلومة", "err");
          inp.disabled = false;
        }
      });
    }
  }

  function setMobileTab(tab) {
    nova.mobileTab = tab === "chat" ? "chat" : "voice";
    if (nova.mobileTab === "chat") {
      nova.unreadChatBadge = 0;
    }
    const modal = document.getElementById("nova-studio-modal");
    if (modal) modal.setAttribute("data-mobile-tab", nova.mobileTab);
    document.querySelectorAll("[data-nova-tab]").forEach((el) => {
      el.classList.toggle("active", el.getAttribute("data-nova-tab") === nova.mobileTab);
    });
    syncCallControlsUI();
    if (nova.mobileTab === "chat") {
      const box = document.getElementById("nova-messages");
      if (box) setTimeout(() => { box.scrollTop = box.scrollHeight; }, 40);
    }
  }

  // ---- إيقاف صوت TTS للرسائل النصية ----
  function stopTtsAudio() {
    nova.ttsPlaying = false;
    nova.ttsPaused = false;
    stopToolFiller();
    if (nova.ttsAbort) {
      try { nova.ttsAbort.abort(); } catch (e) {}
      nova.ttsAbort = null;
    }
    if (nova.ttsAudioEl) {
      try {
        nova.ttsAudioEl.pause();
        if (nova.ttsAudioEl.src && nova.ttsAudioEl.src.startsWith("blob:")) {
          URL.revokeObjectURL(nova.ttsAudioEl.src);
        }
        nova.ttsAudioEl.removeAttribute("src");
      } catch (e) {}
    }
    if ("speechSynthesis" in window) {
      try { window.speechSynthesis.cancel(); } catch (e) {}
    }
    if (!nova.liveActive && (nova.state === "speaking" || nova.state === "paused")) {
      setNovaState("idle");
    }
  }

  // ---- تشغيل صوت مصري بشري طبيعي عبر Gemini 3.8 Flash-Lite TTS (للرسائل النصية) ----
  async function speakWithGeminiTts(text, afterMood) {
    const clean = String(text || "").trim();
    if (!clean || nova.speakerMuted || nova.liveActive) {
      if (afterMood === "happy") triggerHappyBrief();
      return;
    }

    stopTtsAudio();
    const ctrl = new AbortController();
    nova.ttsAbort = ctrl;

    try {
      const base = (nova.ctx && nova.ctx.apiBase) ? nova.ctx.apiBase() : "";
      const tok = (nova.ctx && nova.ctx.getToken) ? nova.ctx.getToken() : "";
      const hdrs = { "Content-Type": "application/json" };
      if (tok) hdrs["Authorization"] = "Bearer " + tok;

      const resp = await fetch(base + "/api/ai/nova/tts", {
        method: "POST",
        headers: hdrs,
        body: JSON.stringify({
          text: clean.slice(0, 720),
          voice_gender: nova.voiceGender,
        }),
        signal: ctrl.signal,
      });

      if (!resp.ok || !nova.open || nova.liveActive || nova.speakerMuted) {
        if (!resp.ok) fallbackBrowserSpeech(clean, afterMood);
        return;
      }

      const blob = await resp.blob();
      if (!nova.open || nova.liveActive || nova.speakerMuted) return;

      const url = URL.createObjectURL(blob);
      if (!nova.ttsAudioEl) {
        nova.ttsAudioEl = document.createElement("audio");
        nova.ttsAudioEl.setAttribute("playsinline", "");
        nova.ttsAudioEl.crossOrigin = "anonymous";
      }

      // ربط الصوت بسلسلة الماسترنج (GainNode + DynamicsCompressor + AnalyserNode) لصوت واضح وجهوري ومزامنة 100% للفم!
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (AC && !nova.ttsAudioCtx) {
          nova.ttsAudioCtx = new AC();
          const srcNode = nova.ttsAudioCtx.createMediaElementSource(nova.ttsAudioEl);
          nova.ttsGainNode = nova.ttsAudioCtx.createGain();
          nova.ttsCompNode = nova.ttsAudioCtx.createDynamicsCompressor();
          nova.ttsCompNode.threshold.value = -18;
          nova.ttsCompNode.knee.value = 12;
          nova.ttsCompNode.ratio.value = 5.5;
          nova.ttsCompNode.attack.value = 0.005;
          nova.ttsCompNode.release.value = 0.16;
          nova.ttsAnalyser = nova.ttsAudioCtx.createAnalyser();
          nova.ttsAnalyser.fftSize = 128;
          nova.ttsAnalyser.smoothingTimeConstant = 0.65;
          srcNode.connect(nova.ttsGainNode);
          nova.ttsGainNode.connect(nova.ttsCompNode);
          nova.ttsCompNode.connect(nova.ttsAnalyser);
          nova.ttsAnalyser.connect(nova.ttsAudioCtx.destination);
          nova.ttsData = new Uint8Array(nova.ttsAnalyser.frequencyBinCount);
        }
        if (nova.ttsAudioCtx && nova.ttsAudioCtx.state === "suspended") {
          nova.ttsAudioCtx.resume().catch(() => {});
        }
        syncAudioGain();
      } catch (e) {}

      nova.ttsAudioEl.src = url;
      nova.ttsAudioEl.onplay = () => {
        nova.ttsPlaying = true;
        nova.ttsPaused = false;
        setNovaState("speaking");
      };
      nova.ttsAudioEl.onended = () => {
        nova.ttsPlaying = false;
        nova.ttsPaused = false;
        try { URL.revokeObjectURL(url); } catch (e) {}
        if (!nova.open) return;
        if (afterMood === "happy") triggerHappyBrief();
        else setNovaState("idle");
      };
      nova.ttsAudioEl.onerror = () => {
        nova.ttsPlaying = false;
        nova.ttsPaused = false;
        try { URL.revokeObjectURL(url); } catch (e) {}
        if (nova.open && !nova.liveActive) setNovaState("idle");
      };

      await nova.ttsAudioEl.play();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (nova.open && !nova.liveActive && !nova.speakerMuted) {
        fallbackBrowserSpeech(clean, afterMood);
      }
    }
  }

  function fallbackBrowserSpeech(text, afterMood) {
    if (!("speechSynthesis" in window) || nova.speakerMuted || nova.liveActive) return;
    try {
      window.speechSynthesis.cancel();
      const utt = new SpeechSynthesisUtterance(text.slice(0, 420));
      utt.lang = "ar-EG";
      utt.rate = 1.03;
      utt.onstart = () => { nova.ttsPlaying = true; setNovaState("speaking"); };
      utt.onend = () => {
        nova.ttsPlaying = false;
        if (!nova.open) return;
        if (afterMood === "happy") triggerHappyBrief();
        else setNovaState("idle");
      };
      utt.onerror = () => { nova.ttsPlaying = false; if (nova.open) setNovaState("idle"); };
      window.speechSynthesis.speak(utt);
    } catch (e) {}
  }

  // =========================================================================
  // مكالمة Gemini Live 1 الصوتية الحية (Native Browser WebRTC + DataChannel)
  // =========================================================================

  function waitForIceGathering(pc, maxMs) {
    return new Promise((resolve) => {
      if (pc.iceGatheringState === "complete") {
        resolve();
        return;
      }
      let settled = false;
      let srflxTimer = 0;
      const done = () => {
        if (settled) return;
        settled = true;
        if (srflxTimer) clearTimeout(srflxTimer);
        pc.removeEventListener("icegatheringstatechange", onChange);
        pc.removeEventListener("icecandidate", onCand);
        resolve();
      };
      const onChange = () => {
        if (pc.iceGatheringState === "complete") done();
      };
      const onCand = (ev) => {
        if (!ev || !ev.candidate) {
          done();
          return;
        }
        const candStr = String(ev.candidate.candidate || "");
        // فور وصول أول مرشح عام (srflx) ننتظر 130ms فقط لباقي المرشحين بدل الانتظار 2.2 ثانية كاملة!
        if (candStr.indexOf("typ srflx") !== -1 && !srflxTimer) {
          srflxTimer = setTimeout(done, 130);
        }
      };
      pc.addEventListener("icegatheringstatechange", onChange);
      pc.addEventListener("icecandidate", onCand);
      setTimeout(done, maxMs || 820);
    });
  }

  async function decodeDataChannelPayload(data) {
    if (typeof data === "string") return data;
    if (data instanceof ArrayBuffer) {
      return new TextDecoder("utf-8").decode(new Uint8Array(data));
    }
    if (ArrayBuffer.isView(data)) {
      return new TextDecoder("utf-8").decode(new Uint8Array(data.buffer, data.byteOffset, data.byteLength));
    }
    if (typeof Blob !== "undefined" && data instanceof Blob) {
      return await data.text();
    }
    return "";
  }

  function sendLiveEvent(obj) {
    if (!nova.dc || nova.dc.readyState !== "open") return false;
    try {
      nova.dc.send(JSON.stringify(obj));
      return true;
    } catch (e) {
      return false;
    }
  }

  async function startLiveVoiceCall() {
    if (!nova.open || nova.liveConnecting || nova.liveActive || !nova.ctx) return;

    if (!window.RTCPeerConnection || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      if (nova.ctx.toast) {
        nova.ctx.toast("متصفحك لا يدعم المكالمة الصوتية المباشرة — يمكنك التحدث مع NOVA بالكتابة وسيرد عليك بصوت Gemini البشري!", "info");
      }
      setMobileTab("chat");
      return;
    }

    stopTtsAudio();
    nova.liveConnecting = true;
    nova.micMuted = false;
    nova.callPaused = false;
    nova.liveMasterActive = false;
    nova.activeTranscripts = {};
    nova.pendingSteps = {};
    nova.handledCallIds = {};
    setNovaState("connecting", "1/2 جارٍ تجهيز الميكروفون والاتصال السريع…");

    // تجهيز عنصر الصوت الوارد داخل ضغطة المستخدم مباشرة (لفك قفل الصوت على iOS Safari وAndroid WebView)
    if (!nova.remoteAudioEl) {
      const aud = document.createElement("audio");
      aud.autoplay = true;
      aud.setAttribute("autoplay", "");
      aud.setAttribute("playsinline", "");
      aud.muted = nova.speakerMuted;
      aud.style.display = "none";
      document.body.appendChild(aud);
      nova.remoteAudioEl = aud;
    }

    // 1) تشغيل فتح الميكروفون + إنشاء جلسة Gemini Live بالتوازي (يسرّع الاتصال ~3 أضعاف!)
    const micPromise = navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
      video: false,
    });
    const sessPromise = nova.ctx.api("/api/ai/nova/live-session", {
      method: "POST",
      body: {
        voice_gender: nova.voiceGender,
        last_jobs: nova.lastJobs || [],
        active_exam_id: nova.activeExamId || null,
      },
    });

    const [micRes, sessRes] = await Promise.allSettled([micPromise, sessPromise]);

    if (micRes.status !== "fulfilled") {
      nova.liveConnecting = false;
      setNovaState("idle", "لم يتم منح صلاحية الميكروفون");
      if (nova.ctx.toast) {
        nova.ctx.toast("يرجى السماح بصلاحية الميكروفون من المتصفح لبدء المكالمة الحية مع NOVA.", "err");
      }
      return;
    }

    const stream = micRes.value;
    if (!nova.open) {
      stream.getTracks().forEach((t) => t.stop());
      nova.liveConnecting = false;
      return;
    }

    nova.localStream = stream;

    if (sessRes.status !== "fulfilled" || !sessRes.value) {
      endLiveVoiceCall(true);
      setNovaState("idle", "تعذر بدء المكالمة الحية — جرّب المحادثة الذكية");
      if (nova.ctx.toast) {
        const msg = sessRes.reason && sessRes.reason.message;
        nova.ctx.toast(msg || "تعذر الاتصال بـ Gemini Live الآن — يمكنك التحدث مع NOVA كتابةً فورًا.", "err");
      }
      return;
    }

    const sess = sessRes.value;
    setNovaState("connecting", "2/2 جارٍ ربط الصوت المصري المباشر…");

    // إنشاء AudioContext داخل سياق المكالمة لفك القفل الصوتي + الماسترنج الاحترافي
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        nova.liveAudioCtx = new AC();
        if (nova.liveAudioCtx.state === "suspended") {
          await nova.liveAudioCtx.resume().catch(() => {});
        }
        const micSrc = nova.liveAudioCtx.createMediaStreamSource(stream);
        nova.micAnalyser = nova.liveAudioCtx.createAnalyser();
        nova.micAnalyser.fftSize = 64;
        nova.micAnalyser.smoothingTimeConstant = 0.65;
        micSrc.connect(nova.micAnalyser);
        nova.micData = new Uint8Array(nova.micAnalyser.frequencyBinCount);
      }
    } catch (e) {}

    nova.liveInteractionId = sess.interaction_id || "";

    // 2) تأسيس اتصال WebRTC مباشر مع Google Gemini Live + ماسترنج الصوت الجهوري
    try {
      const pc = new RTCPeerConnection({
        iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
      });
      nova.pc = pc;

      stream.getAudioTracks().forEach((track) => pc.addTrack(track, stream));

      // استقبال صوت Gemini الحي ورفعه بوضوح عبر GainNode + DynamicsCompressorNode (يحل انخفاض الصوت الرجالي 100%!)
      pc.ontrack = (ev) => {
        const remoteStream = (ev.streams && ev.streams[0]) ? ev.streams[0] : new MediaStream([ev.track]);
        let mastered = false;
        try {
          if (nova.liveAudioCtx && ev.track.kind === "audio") {
            if (nova.liveAudioCtx.state === "suspended") {
              nova.liveAudioCtx.resume().catch(() => {});
            }
            const remSrc = nova.liveAudioCtx.createMediaStreamSource(remoteStream);
            nova.liveGainNode = nova.liveAudioCtx.createGain();
            nova.liveCompNode = nova.liveAudioCtx.createDynamicsCompressor();
            nova.liveCompNode.threshold.value = -18;
            nova.liveCompNode.knee.value = 12;
            nova.liveCompNode.ratio.value = 6.0;
            nova.liveCompNode.attack.value = 0.005;
            nova.liveCompNode.release.value = 0.16;
            nova.remoteAnalyser = nova.liveAudioCtx.createAnalyser();
            nova.remoteAnalyser.fftSize = 128;
            nova.remoteAnalyser.smoothingTimeConstant = 0.6;

            remSrc.connect(nova.liveGainNode);
            nova.liveGainNode.connect(nova.liveCompNode);
            nova.liveCompNode.connect(nova.remoteAnalyser);
            nova.remoteAnalyser.connect(nova.liveAudioCtx.destination);
            nova.remoteData = new Uint8Array(nova.remoteAnalyser.frequencyBinCount);
            mastered = (nova.liveAudioCtx.state === "running");
          }
        } catch (e) {
          mastered = false;
        }
        nova.liveMasterActive = mastered;
        if (nova.remoteAudioEl) {
          nova.remoteAudioEl.srcObject = remoteStream;
          nova.remoteAudioEl.muted = mastered ? true : (nova.speakerMuted || nova.callPaused);
          nova.remoteAudioEl.play().catch(() => {});
        }
        syncAudioGain();
      };

      pc.onconnectionstatechange = () => {
        const st = pc.connectionState;
        if (st === "failed" || st === "disconnected" || st === "closed") {
          if (nova.liveActive) {
            endLiveVoiceCall(true);
            setNovaState("idle", "انقطعت المكالمة — اضغط لإعادة الاتصال");
          }
        }
      };

      // قناة البيانات "events" — مطابقة تمامًا لـ @google/genai الرسمي
      let greetingSent = false;
      const attachedChannels = new Set();

      const attachDataChannel = (channel) => {
        if (!channel || attachedChannels.has(channel)) return;
        attachedChannels.add(channel);
        try { channel.binaryType = "arraybuffer"; } catch (e) {}
        if (!nova.dc || nova.dc.readyState !== "open") {
          nova.dc = channel;
        }

        const onChOpen = () => {
          nova.dc = channel;
          nova.liveConnecting = false;
          nova.liveActive = true;
          nova.callPaused = false;
          setNovaState("listening", "متصل بـ Gemini Live — تكلّم بطبيعتك الآن!");
          prewarmEgyptianFillerClip();
          if (!greetingSent && sess.greeting_trigger) {
            greetingSent = true;
            sendLiveEvent({
              event_type: "input",
              content: [{ type: "text", text: sess.greeting_trigger }],
              mode: "immediate",
            });
          }
        };

        channel.onopen = onChOpen;
        channel.onmessage = async (ev) => {
          try {
            const rawText = await decodeDataChannelPayload(ev.data);
            if (!rawText) return;
            const decoded = JSON.parse(rawText);
            const eventsList = (decoded && typeof decoded === "object" && Array.isArray(decoded.events))
              ? decoded.events
              : [decoded];
            for (let i = 0; i < eventsList.length; i += 1) {
              handleLiveServerEvent(eventsList[i]);
            }
          } catch (e) {}
        };
        channel.onclose = () => {
          attachedChannels.delete(channel);
          if (nova.liveActive && attachedChannels.size === 0) {
            endLiveVoiceCall(true);
          }
        };
        if (channel.readyState === "open") {
          onChOpen();
        }
      };

      pc.addEventListener("datachannel", (ev) => {
        if (ev && ev.channel) attachDataChannel(ev.channel);
      });

      const dc = pc.createDataChannel("events");
      attachDataChannel(dc);

      // إنشاء عرض SDP وانتظار ICE السريع ثم المبادلة مع Google
      const offer = await pc.createOffer({ offerToReceiveAudio: true });
      await pc.setLocalDescription(offer);
      await waitForIceGathering(pc, 820);

      const sdpResp = await fetch(sess.webrtc_url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-goog-api-key": sess.auth_token,
        },
        body: JSON.stringify({
          offer_sdp: pc.localDescription.sdp,
        }),
      });

      if (!sdpResp.ok) {
        throw new Error("WebRTC HTTP " + sdpResp.status);
      }

      const sdpData = await sdpResp.json();
      if (!sdpData || !sdpData.answer_sdp) {
        throw new Error("Missing answer_sdp");
      }

      await pc.setRemoteDescription({
        type: "answer",
        sdp: sdpData.answer_sdp,
      });

      // في حال فُتحت القناة أو كانت تنتظر التفاوض
      setTimeout(() => {
        if (nova.liveConnecting && pc.connectionState === "connected") {
          nova.liveConnecting = false;
          nova.liveActive = true;
          setNovaState("listening");
        }
      }, 1600);
    } catch (err) {
      endLiveVoiceCall(true);
      setNovaState("idle", "تعذر إتمام اتصال WebRTC — يمكنك التحدث كتابةً بصوت Gemini!");
      if (nova.ctx && nova.ctx.toast) {
        nova.ctx.toast("تعذر فتح المكالمة الحية على هذه الشبكة — المحادثة النصية مع صوت Gemini البشري جاهزة فورًا.", "info");
      }
    }
  }

  function endLiveVoiceCall(silent) {
    stopToolFiller();
    releaseTypingMicGuard();
    if (nova.dc && nova.dc.readyState === "open") {
      sendLiveEvent({ event_type: "interaction.complete" });
    }
    nova.liveActive = false;
    nova.liveConnecting = false;
    nova.micMuted = false;
    nova.callPaused = false;
    nova.liveMasterActive = false;

    if (nova.dc) {
      try { nova.dc.onclose = null; nova.dc.close(); } catch (e) {}
      nova.dc = null;
    }
    if (nova.pc) {
      try { nova.pc.onconnectionstatechange = null; nova.pc.close(); } catch (e) {}
      nova.pc = null;
    }
    if (nova.localStream) {
      try { nova.localStream.getTracks().forEach((t) => t.stop()); } catch (e) {}
      nova.localStream = null;
    }
    if (nova.remoteAudioEl) {
      try { nova.remoteAudioEl.pause(); nova.remoteAudioEl.srcObject = null; } catch (e) {}
    }
    if (nova.liveAudioCtx) {
      try { nova.liveAudioCtx.close(); } catch (e) {}
      nova.liveAudioCtx = null;
    }
    nova.liveGainNode = null;
    nova.liveCompNode = null;
    nova.remoteAnalyser = null;
    nova.remoteData = null;
    nova.micAnalyser = null;
    nova.micData = null;
    nova.micLevel = 0;

    if (!silent && nova.open) {
      setNovaState("idle", "تم إنهاء المكالمة — اضغط للاتصال مجددًا");
    } else {
      syncCallControlsUI();
    }
  }

  function toggleLiveMicMute() {
    if (!nova.liveActive || !nova.localStream) return;
    nova.micMuted = !nova.micMuted;
    applyEffectiveMicEnabled();
    if (!nova.callPaused) {
      setNovaState(nova.micMuted ? "idle" : "listening");
    } else {
      syncCallControlsUI();
    }
  }

  function togglePauseCall() {
    // 1) إيقاف مؤقت / استئناف لمكالمة Gemini Live بدون قطع الاتصال!
    if (nova.liveActive) {
      nova.callPaused = !nova.callPaused;
      stopToolFiller();
      applyEffectiveMicEnabled();
      syncAudioGain();
      playAcousticCue(nova.callPaused ? "pause" : "resume");
      if (nova.callPaused) {
        setNovaState("paused", "المكالمة متوقفة مؤقتًا — اضغط «استئناف» للمتابعة فورًا");
      } else {
        setNovaState(nova.micMuted ? "idle" : "listening", "تم الاستئناف — أستمع إليك الآن!");
      }
      return;
    }

    // 2) إيقاف مؤقت / استئناف لصوت Gemini TTS في المحادثة النصية
    if (nova.ttsAudioEl && nova.ttsAudioEl.src) {
      if (nova.ttsPlaying && !nova.ttsPaused) {
        nova.ttsAudioEl.pause();
        nova.ttsPlaying = false;
        nova.ttsPaused = true;
        setNovaState("paused", "الصوت متوقف مؤقتًا — اضغط «استئناف»");
      } else if (nova.ttsPaused) {
        nova.ttsPaused = false;
        nova.ttsAudioEl.play().catch(() => {});
      }
    }
  }

  // ---- معالجة أحداث Gemini Live الواردة عبر DataChannel "events" ----
  function handleLiveServerEvent(ev) {
    if (!ev || typeof ev !== "object") return;
    const et = String(ev.event_type || "");

    // 1) الترجمة النصية الحية لكلام المستخدم وكلام نوفا (تجميع تراكمي صحيح لكل الدلتا بدون مسح!)
    if (et === "output.transcript.start" || et === "output.transcript.delta" || et === "output.transcript.stop") {
      const tid = String(ev.transcript_id || (ev.source || "model"));
      const src = ev.source === "user" ? "user" : "model";
      if (src === "model" && nova.fillerPlaying) stopToolFiller();
      const piece = String(ev.text || "");
      let entry = nova.activeTranscripts[tid];
      if (!entry) {
        entry = { source: src, msgIdx: -1, finalText: "", interimText: "" };
        nova.activeTranscripts[tid] = entry;
      }

      if (piece) {
        if (ev.transcription_type === "interim") {
          entry.interimText = piece;
        } else {
          // gemini-live-1 يرسل كل مقطع بـ transcription_type="final" بشكل تراكمي متتابع!
          if (entry.finalText && piece.startsWith(entry.finalText)) {
            entry.finalText = piece;
          } else {
            entry.finalText = entry.finalText + piece;
          }
          entry.interimText = "";
        }
      }

      const display = (entry.finalText + entry.interimText).replace(/\s{2,}/g, " ").trim();
      if (display) {
        if (src === "user") nova.lastUserSpoken = display;
        updateLiveCaption(src === "user" ? "user" : "bot", display);
        if (entry.msgIdx < 0) {
          nova.messages.push({
            role: src === "user" ? "user" : "assistant",
            content: display,
            speech: src === "user" ? "" : display,
            fromLive: true,
          });
          entry.msgIdx = nova.messages.length - 1;
        } else if (nova.messages[entry.msgIdx]) {
          nova.messages[entry.msgIdx].content = display;
          if (src !== "user") nova.messages[entry.msgIdx].speech = display;
        }
        renderMessages(true);
      }

      if (et === "output.transcript.stop") {
        delete nova.activeTranscripts[tid];
      }
      return;
    }

    // 2) مقاطعة الكلام الفورية (Barge-In): المستخدم قاطع نوفا أثناء كلامه
    if (et === "output.interrupted") {
      stopToolFiller();
      if (!nova.callPaused) {
        setNovaState("listening", "سمعتك — اتفضل كمّل كلامك…");
      }
      return;
    }

    // 3) استدعاء أداة حقيقية من Gemini Live (بحث وظائف، تقديم، أوراق رسمية...)
    if (et === "function_call") {
      const callId = String(ev.call_id || ev.id || "");
      const name = String(ev.name || "");
      let args = ev.arguments || {};
      if (typeof args === "string") {
        try { args = JSON.parse(args); } catch (e) { args = {}; }
      }
      executeLiveToolCall(callId, name, args);
      return;
    }

    // دعم بديل لو وصلت function_call داخل أحداث step.start / step.delta / step.stop
    if (et === "step.start" && ev.step && ev.step.type === "function_call") {
      const sid = String(ev.step_index != null ? ev.step_index : (ev.step.id || "fc"));
      nova.pendingSteps[sid] = {
        call_id: String(ev.step.id || ev.step.call_id || ""),
        name: String(ev.step.name || ""),
        arguments: ev.step.arguments || {},
        rawArgs: "",
      };
      return;
    }
    if (et === "step.delta" && ev.delta) {
      const sid = String(ev.step_index != null ? ev.step_index : "fc");
      const st = nova.pendingSteps[sid];
      if (st) {
        if (ev.delta.name) st.name = ev.delta.name;
        if (ev.delta.call_id || ev.delta.id) st.call_id = ev.delta.call_id || ev.delta.id;
        if (typeof ev.delta.arguments === "string") st.rawArgs += ev.delta.arguments;
        else if (ev.delta.arguments && typeof ev.delta.arguments === "object") st.arguments = ev.delta.arguments;
      }
      return;
    }
    if (et === "step.stop") {
      const sid = String(ev.step_index != null ? ev.step_index : "fc");
      const st = nova.pendingSteps[sid];
      if (st && st.name) {
        delete nova.pendingSteps[sid];
        let parsedArgs = st.arguments || {};
        if (st.rawArgs) {
          try { parsedArgs = JSON.parse(st.rawArgs); } catch (e) {}
        }
        executeLiveToolCall(st.call_id, st.name, parsedArgs);
      }
      return;
    }

    // 4) تحديثات حالة الجلسة الحية
    if (et === "interaction.status_update") {
      if (nova.callPaused) return;
      const st = String(ev.status || "");
      if (st === "in_progress") {
        if (nova.state !== "speaking") setNovaState("thinking");
      } else if (st === "idle") {
        if (nova.liveActive && nova.state !== "happy") {
          setNovaState(nova.micMuted ? "idle" : "listening");
        }
      }
      return;
    }

    if (et === "interaction.requires_reconnection") {
      if (nova.ctx && nova.ctx.toast) {
        nova.ctx.toast("جارٍ تجديد الاتصال الصوتي الحي مع NOVA…", "info");
      }
      endLiveVoiceCall(true);
      setTimeout(() => { if (nova.open) startLiveVoiceCall(); }, 400);
      return;
    }

    if (et === "error" && ev.error) {
      const msg = String(ev.error.message || ev.error.code || "خطأ في الجلسة الحية");
      if (nova.ctx && nova.ctx.toast) nova.ctx.toast("تنبيه Gemini Live: " + msg, "err");
    }
  }

  async function executeLiveToolCall(callId, toolName, args) {
    if (!toolName || !nova.ctx) return;
    if (callId && nova.handledCallIds[callId]) return;
    if (callId) nova.handledCallIds[callId] = true;

    const toolStatusMap = {
      search_real_jobs: "خليك معايا… بدوّرلك في الوظائف الحقيقية المفتوحة أهو",
      start_voice_exam: "ثواني خليك معايا… بجهّزلك أسئلة الاختبار الصوتي أهو",
      answer_voice_exam_question: "لحظة… بسجّل إجابتك وبحضرلك السؤال اللي بعده",
      apply_to_job: "خليك معايا… بقدملك على الوظيفة وبيرفق شهاداتك أهو",
      get_official_docs: "ثواني… بطلّعلك الأوراق الرسمية والخطوات أهو",
      get_my_status: "ثواني… براجع طلباتك وشهاداتك على المنصة أهو",
      get_team_members: "ثواني… بعرضلك فريق Easy Way أهو",
    };
    const busyText = toolStatusMap[toolName] || "خليك معايا… بجهّزلك البيانات الحقيقية أهو";
    if (!nova.callPaused) {
      setNovaState("thinking", busyText);
      updateLiveCaption("bot", busyText);
      playAcousticCue("working");
      scheduleToolSpokenFiller(toolName);
    }

    try {
      const out = await nova.ctx.api("/api/ai/nova/tool", {
        method: "POST",
        body: {
          tool_name: toolName,
          arguments: args || {},
          last_jobs: nova.lastJobs || [],
          active_exam_id: nova.activeExamId || null,
          verify_origin: location.origin,
        },
      });
      // لو لم يكن الـ Filler الصوتي قد بدأ بعد نلغي التايمر؛ أما لو بدأ ينطق «خليك معايا» نتركه يكمل ثانية بسلاسة حتى يبدأ صوت Gemini
      if (nova.toolFillerTimer) {
        clearTimeout(nova.toolFillerTimer);
        nova.toolFillerTimer = 0;
      }
      if (!nova.callPaused && !nova.fillerPlaying) playAcousticCue("ready");

      const uiP = out.ui_payload || {};
      if (Array.isArray(uiP.jobs) && uiP.jobs.length) {
        nova.lastJobs = uiP.jobs;
      }
      if ("active_exam_id" in uiP) {
        nova.activeExamId = uiP.active_exam_id || "";
      }
      if (Array.isArray(uiP.suggestions) && uiP.suggestions.length) {
        nova.suggestions = uiP.suggestions;
        renderSuggestions();
      }

      // عرض الكروت الحقيقية (الوظائف / الاختبار الصوتي / شهادة QR / فريق التطوير / الأوراق الرسمية) في الواجهة فورًا!
      const hasVisualCard = Boolean(
        (uiP.jobs && uiP.jobs.length)
        || uiP.voice_exam
        || (uiP.team_members && uiP.team_members.length)
        || uiP.official_doc
        || (uiP.action && uiP.action.type && !["jobs_found", "no_exact_jobs"].includes(uiP.action.type))
      );
      if (hasVisualCard) {
        let cardHeading = "نتيجة جاهزة لك:";
        if (uiP.voice_exam) {
          cardHeading = uiP.voice_exam.status === "completed"
            ? `نتيجة الاختبار الصوتي — ${uiP.voice_exam.job_title}`
            : `الاختبار الصوتي المباشر (${uiP.voice_exam.current_question ? uiP.voice_exam.current_question.question_number : 1} من ${uiP.voice_exam.total_questions}) — ${uiP.voice_exam.job_title}`;
        } else if (uiP.team_members && uiP.team_members.length) {
          cardHeading = `فريق تطوير RULE BRIDGE — Easy Way Development Team (${uiP.team_members.length} أعضاء):`;
        } else if (uiP.applied_application) {
          cardHeading = `تم التقديم الفعلي بنجاح — رقم الطلب: ${uiP.applied_application.id}`;
        } else if (uiP.jobs && uiP.jobs.length) {
          cardHeading = `الفرص الحقيقية المفتوحة الآن (${uiP.jobs.length}):`;
        }
        nova.messages.push({
          role: "assistant",
          content: cardHeading,
          jobs: uiP.jobs || [],
          voice_exam: uiP.voice_exam || null,
          team_members: uiP.team_members || null,
          official_doc: uiP.official_doc || null,
          action: uiP.action || null,
          applied_application: uiP.applied_application || null,
          isCardOnly: true,
        });
        renderMessages();
        renderVoiceStagePeek(uiP);

        // لو المستخدم على الموبايل وطلب صراحةً إظهار الوظائف "في الشات" نفتح له تبويب الشات فورًا والمكالمة تظل شغالة!
        const askedForChat = /شات|محادث|المحادث|اظهر|أظهر|وريني|شاشة/.test(nova.lastUserSpoken || "");
        if (nova.mobileTab === "voice") {
          if (askedForChat && uiP.jobs && uiP.jobs.length) {
            setMobileTab("chat");
          } else {
            nova.unreadChatBadge += 1;
            syncCallControlsUI();
          }
        }
      }

      sendLiveEvent({
        event_type: "function_result",
        call_id: callId,
        name: toolName,
        is_error: false,
        result: JSON.stringify(out.tool_result || {}),
      });

      if (uiP.mood === "happy") triggerHappyBrief();
    } catch (err) {
      stopToolFiller();
      sendLiveEvent({
        event_type: "function_result",
        call_id: callId,
        name: toolName,
        is_error: true,
        result: JSON.stringify({ error: err.message || "Tool execution failed" }),
      });
    }
  }

  // بطاقة معاينة تفاعلية حية على شاشة المكالمة الصوتية (الوظائف / الاختبار الصوتي / شهادة QR)
  function renderVoiceStagePeek(uiP) {
    const slot = document.getElementById("nova-stage-peek");
    const stage = document.getElementById("nova-stage-box");
    if (!slot || !uiP) return;
    const setPeekVisible = (visible) => {
      slot.hidden = !visible;
      if (stage) stage.classList.toggle("has-peek", Boolean(visible));
    };

    if (uiP.voice_exam) {
      const ve = uiP.voice_exam;
      setPeekVisible(true);
      if (ve.status === "completed" && ve.certificate) {
        const c = ve.certificate;
        slot.innerHTML = `
          <div class="nova-peek-card is-success is-stack">
            <div>
              <b>${c.passed ? "مبروك! نجحت في الاختبار الصوتي" : "تم تصحيح الاختبار الصوتي"} (${c.percentage}%)</b>
              <span>شهادة QR معتمدة: <b dir="ltr">${escHtml(c.cert_code)}</b> · ${c.score}/${c.total_questions}</span>
            </div>
            <div class="nova-peek-actions">
              <button type="button" class="nova-mini-btn primary" data-nova-act="quick-apply" data-job-rank="0">${ico("check", 13)} تقديم بالشهادة</button>
              <button type="button" class="nova-mini-btn" data-nova-act="switch-tab" data-tab="chat">عرض الـ QR</button>
            </div>
          </div>`;
        return;
      }
      const cq = ve.current_question;
      if (cq) {
        const fbHtml = ve.last_feedback
          ? `<div class="nova-peek-fb ${ve.last_feedback.is_correct ? "is-ok" : "is-warn"}">${ve.last_feedback.is_correct ? `${ico("check", 12)} السؤال السابق صحيح` : `الصحيح كان (${escHtml(ve.last_feedback.correct_letter)})`}</div>`
          : "";
        slot.innerHTML = `
          <div class="nova-peek-card is-exam is-stack">
            <div class="nova-peek-exam-head">
              <b>اختبار صوتي: سؤال ${cq.question_number} من ${cq.total_questions}</b>
              ${fbHtml}
            </div>
            <div class="nova-peek-q">${escHtml(cq.question)}</div>
            <div class="nova-peek-opts">
              ${(cq.options || []).map((o) => `
                <button type="button" class="nova-peek-opt-btn" data-nova-act="voice-exam-pick" data-opt-idx="${o.index}" data-opt-letter="${escHtml(o.letter)}">
                  <b>${escHtml(o.letter)}</b><span>${escHtml(o.text)}</span>
                </button>`).join("")}
            </div>
          </div>`;
        return;
      }
    }

    if (uiP.applied_application) {
      const ap = uiP.applied_application;
      setPeekVisible(true);
      slot.innerHTML = `
        <div class="nova-peek-card is-success">
          <div><b>تم التقديم بنجاح!</b><span>${escHtml(ap.job_title)} · ${escHtml(ap.id)}</span></div>
          <button type="button" class="nova-mini-btn primary" data-nova-act="switch-tab" data-tab="chat">التفاصيل</button>
        </div>`;
      return;
    }
    if (Array.isArray(uiP.jobs) && uiP.jobs.length) {
      const top = uiP.jobs[0];
      setPeekVisible(true);
      slot.innerHTML = `
        <div class="nova-peek-card is-stack">
          <div>
            <b>${escHtml(top.title)}</b>
            <span>${escHtml(top.company_name)} · ${escHtml(top.platform_label || top.source_name || "")}</span>
          </div>
          <div class="nova-peek-actions">
            <button type="button" class="nova-mini-btn primary" data-nova-act="start-voice-exam-now" data-job-rank="1">${ico("award", 13)} اختبار صوتي</button>
            <button type="button" class="nova-mini-btn" data-nova-act="quick-apply" data-job-rank="0">${ico("check", 13)} تقديم فوري</button>
            <button type="button" class="nova-mini-btn" data-nova-act="switch-tab" data-tab="chat">كل الوظائف (${uiP.jobs.length})</button>
          </div>
        </div>`;
      return;
    }
    if (uiP.action && uiP.action.label) {
      setPeekVisible(true);
      slot.innerHTML = `
        <div class="nova-peek-card">
          <div><b>إجراء جاهز لك</b><span>${escHtml(uiP.action.label)}</span></div>
          <button type="button" class="nova-mini-btn primary"
                  data-nova-act="exec-action"
                  data-act-type="${escHtml(uiP.action.type)}"
                  data-title="${escHtml(uiP.action.job_title || "")}"
                  data-career="${escHtml(uiP.action.career_id || "frontend")}"
                  data-cert="${escHtml(uiP.action.cert_code || "")}"
                  data-query="${escHtml(uiP.action.query || "")}">فتح الآن</button>
        </div>`;
    }
  }

  // =========================================================================
  // إرسال رسالة نصية مع بث حي كلمة بكلمة (SSE Token Streaming + Smart Router)
  // =========================================================================

  function finalizeAssistantPayload(res, streamIdx) {
    if (Array.isArray(res.jobs) && res.jobs.length) {
      nova.lastJobs = res.jobs;
    }
    if ("active_exam_id" in res) {
      nova.activeExamId = res.active_exam_id || "";
    }
    if (Array.isArray(res.suggestions) && res.suggestions.length) {
      nova.suggestions = res.suggestions;
    }
    if (typeof res.memory_count === "number") {
      nova.memoryCount = res.memory_count;
      if (nova.memoryOpen) loadNovaMemories();
    }

    const replyTxt = res.reply_text || "تم استلام رسالتك بنجاح.";
    const finalMsg = {
      role: "assistant",
      content: replyTxt,
      speech: res.speech_text || replyTxt,
      jobs: res.jobs || [],
      voice_exam: res.voice_exam || null,
      team_members: res.team_members || null,
      official_doc: res.official_doc || null,
      action: res.action || null,
      applied_application: res.applied_application || null,
      saved_memories: res.saved_memories || [],
      model: res.model || "",
      model_badge: res.model_badge || "",
      reasoning_tier: res.reasoning_tier || "",
      streaming: false,
    };

    if (typeof streamIdx === "number" && streamIdx >= 0 && nova.messages[streamIdx]) {
      nova.messages[streamIdx] = finalMsg;
    } else {
      nova.messages.push(finalMsg);
    }

    renderMessages();
    renderSuggestions();
    syncCallControlsUI();
    updateLiveCaption("bot", replyTxt);
    renderVoiceStagePeek(res);

    const moodAfter = res.mood === "happy" ? "happy" : "idle";
    if (!nova.speakerMuted) {
      speakWithGeminiTts(res.speech_text || replyTxt, moodAfter);
    } else if (moodAfter === "happy") {
      triggerHappyBrief();
    } else {
      setNovaState("idle");
    }
  }

  async function sendToNova(rawText) {
    const text = String(rawText || "").trim();
    if (!text || nova.busySending || !nova.ctx) return;

    // لو المكالمة الحية متصلة -> ابعتها فورًا كـ text barge-in لنفس جلسة Gemini Live!
    if (nova.liveActive && nova.dc && nova.dc.readyState === "open") {
      nova.messages.push({ role: "user", content: text });
      renderMessages();
      updateLiveCaption("user", text);
      setNovaState("thinking");
      sendLiveEvent({
        event_type: "input",
        content: [{ type: "text", text: text }],
        mode: "immediate",
      });
      return;
    }

    stopTtsAudio();
    nova.busySending = true;
    nova.messages.push({ role: "user", content: text });
    const historyPayload = nova.messages
      .filter((m) => !m.isCardOnly && m.content)
      .slice(-9, -1)
      .map((m) => ({ role: m.role, content: String(m.content || "").slice(0, 600) }));

    // إنشاء فقاعة بث حي فورية لعرض الكلمات لحظيًا فور وصولها
    const streamMsg = {
      role: "assistant",
      content: "",
      streaming: true,
      model_badge: nova.reasoningMode === "deep" ? "تفكير عميق…" : "NOVA 4.0…",
    };
    nova.messages.push(streamMsg);
    const streamIdx = nova.messages.length - 1;
    renderMessages();
    updateLiveCaption("user", text);
    setNovaState("thinking");

    const reqBody = {
      message: text,
      history: historyPayload,
      last_jobs: nova.lastJobs || [],
      active_exam_id: nova.activeExamId || null,
      verify_origin: location.origin,
      reasoning_mode: nova.reasoningMode || "auto",
    };

    try {
      const base = nova.ctx.apiBase ? nova.ctx.apiBase() : "";
      const tok = nova.ctx.getToken ? nova.ctx.getToken() : "";
      const hdrs = { "Content-Type": "application/json", "Accept": "text/event-stream" };
      if (tok) hdrs["Authorization"] = "Bearer " + tok;

      const resp = await fetch(base + "/api/ai/nova/chat-stream", {
        method: "POST",
        headers: hdrs,
        body: JSON.stringify(reqBody),
      });

      if (!resp.ok || !resp.body || typeof resp.body.getReader !== "function") {
        // احتياطي تلقائي للمسار غير المتدفق
        const res = await nova.ctx.api("/api/ai/nova/chat", { method: "POST", body: reqBody });
        finalizeAssistantPayload(res, streamIdx);
        return;
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buf = "";
      let curEvent = "message";
      let donePayload = null;

      while (true) {
        const chunk = await reader.read();
        if (chunk.done) break;
        buf += decoder.decode(chunk.value, { stream: true });
        const lines = buf.split(/\r?\n/);
        buf = lines.pop() || "";

        for (let i = 0; i < lines.length; i += 1) {
          const ln = lines[i];
          if (!ln) {
            curEvent = "message";
            continue;
          }
          if (ln.startsWith("event:")) {
            curEvent = ln.slice(6).trim();
          } else if (ln.startsWith("data:")) {
            const rawData = ln.slice(5).trim();
            if (!rawData) continue;
            try {
              const evData = JSON.parse(rawData);
              if (curEvent === "meta") {
                if (evData.model_badge) streamMsg.model_badge = evData.model_badge;
                if (evData.reasoning_tier) streamMsg.reasoning_tier = evData.reasoning_tier;
                if (Array.isArray(evData.saved_memories) && evData.saved_memories.length) {
                  streamMsg.saved_memories = evData.saved_memories;
                }
                renderMessages(true);
              } else if (curEvent === "status" && evData.text) {
                setNovaState("thinking", evData.text);
                updateLiveCaption("bot", evData.text);
              } else if (curEvent === "delta" && evData.text) {
                streamMsg.content += evData.text;
                renderMessages(true);
                updateLiveCaption("bot", streamMsg.content);
              } else if (curEvent === "done") {
                donePayload = evData;
              }
            } catch (parseErr) {}
          }
        }
      }

      if (donePayload) {
        finalizeAssistantPayload(donePayload, streamIdx);
      } else {
        finalizeAssistantPayload({ reply_text: streamMsg.content || "تم استلام رسالتك بنجاح." }, streamIdx);
      }
    } catch (err) {
      const errMsg = "عذرًا، حصلت مشكلة مؤقتة في الاتصال. جرّب تبعت تاني بعد ثواني.";
      nova.messages[streamIdx] = { role: "assistant", content: errMsg, speech: errMsg, streaming: false };
      renderMessages();
      setNovaState("idle");
      if (nova.ctx && nova.ctx.toast) nova.ctx.toast(err.message || errMsg, "err");
    } finally {
      nova.busySending = false;
    }
  }

  // =========================================================================
  // محرك التحريك الحي 60 FPS مع Real Audio Waveform Lip-Sync
  // =========================================================================

  function buildLivingAvatarSvg() {
    return `
      <svg id="nova-living-svg" class="nova-living-svg" viewBox="0 0 1024 1024" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="شخصية نوفا التفاعلية الحية">
        <defs>
          <radialGradient id="nova-vignette" cx="50%" cy="46%" r="52%">
            <stop offset="76%" stop-color="#000000" stop-opacity="0"/>
            <stop offset="100%" stop-color="#030916" stop-opacity="0.95"/>
          </radialGradient>
          <radialGradient id="nova-mouth-patch-grad" cx="50%" cy="22%" r="68%">
            <stop offset="0%" stop-color="#316796"/>
            <stop offset="48%" stop-color="#245584"/>
            <stop offset="86%" stop-color="#15416E"/>
            <stop offset="100%" stop-color="#113A66" stop-opacity="0"/>
          </radialGradient>
          <linearGradient id="nova-lid-grad-l" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="#4882B0"/>
            <stop offset="55%" stop-color="#265988"/>
            <stop offset="100%" stop-color="#133A63"/>
          </linearGradient>
          <linearGradient id="nova-lid-grad-r" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="#6199C2"/>
            <stop offset="55%" stop-color="#2F6493"/>
            <stop offset="100%" stop-color="#17416B"/>
          </linearGradient>
          <radialGradient id="nova-voice-core" cx="50%" cy="62%" r="58%">
            <stop offset="0%" stop-color="#7DD3FC" stop-opacity="0.92"/>
            <stop offset="45%" stop-color="#0EA5E9" stop-opacity="0.72"/>
            <stop offset="100%" stop-color="#030B1D" stop-opacity="0.96"/>
          </radialGradient>
          <filter id="nova-soft-feather" x="-25%" y="-25%" width="150%" height="150%">
            <feGaussianBlur stdDeviation="5.5"/>
          </filter>
          <filter id="nova-cyan-glow" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="8" result="b"/>
            <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
          </filter>
          <clipPath id="nova-clip-eye-l"><ellipse cx="357" cy="422" rx="87" ry="91"/></clipPath>
          <clipPath id="nova-clip-eye-r"><ellipse cx="629" cy="422" rx="95" ry="91"/></clipPath>
        </defs>

        <g id="nova-body-rig" style="transform-origin:512px 620px">
          <image href="${AVATAR_SRC}" x="0" y="0" width="1024" height="1024" preserveAspectRatio="xMidYMid slice"/>
          <path id="nova-halo-arc" d="M 206 322 A 318 265 0 0 1 818 322"
                fill="none" stroke="#38BDF8" stroke-width="11" stroke-linecap="round"
                opacity="0.28" filter="url(#nova-cyan-glow)"/>
          <path id="nova-think-arc" d="M 206 322 A 318 265 0 0 1 818 322"
                fill="none" stroke="#7DD3FC" stroke-width="10" stroke-linecap="round"
                stroke-dasharray="140 620" stroke-dashoffset="0"
                opacity="0" filter="url(#nova-cyan-glow)"/>

          <g clip-path="url(#nova-clip-eye-l)">
            <circle id="nova-gaze-l" cx="357" cy="415" r="34" fill="#38BDF8" opacity="0.09" filter="url(#nova-cyan-glow)"/>
            <rect id="nova-lid-top-l" x="260" y="324" width="198" height="0" rx="22" fill="url(#nova-lid-grad-l)"/>
            <path id="nova-lid-rim-l" d="M 268 326 Q 357 346 446 326" fill="none" stroke="#38BDF8" stroke-width="4" opacity="0"/>
            <path id="nova-happy-l" d="M 262 522 Q 357 446 452 522 L 452 536 L 262 536 Z" fill="url(#nova-lid-grad-l)" opacity="0"/>
          </g>

          <g clip-path="url(#nova-clip-eye-r)">
            <circle id="nova-gaze-r" cx="629" cy="415" r="36" fill="#38BDF8" opacity="0.09" filter="url(#nova-cyan-glow)"/>
            <rect id="nova-lid-top-r" x="526" y="324" width="212" height="0" rx="22" fill="url(#nova-lid-grad-r)"/>
            <path id="nova-lid-rim-r" d="M 534 326 Q 629 346 724 326" fill="none" stroke="#38BDF8" stroke-width="4" opacity="0"/>
            <path id="nova-happy-r" d="M 526 522 Q 629 446 732 522 L 732 536 L 526 536 Z" fill="url(#nova-lid-grad-r)" opacity="0"/>
          </g>

          <g id="nova-mouth-layer" opacity="0">
            <ellipse cx="487" cy="548" rx="82" ry="34" fill="url(#nova-mouth-patch-grad)" filter="url(#nova-soft-feather)"/>
            <path id="nova-mouth-cavity"
                  d="M 432 544 Q 487 564 542 544 Q 487 570 432 544 Z"
                  fill="#03091B" stroke="#081C38" stroke-width="5" stroke-linejoin="round"/>
            <ellipse id="nova-mouth-glow" cx="487" cy="552" rx="34" ry="8" fill="url(#nova-voice-core)" opacity="0.78"/>
            <path id="nova-mouth-lip" d="M 438 558 Q 487 578 536 558" fill="none" stroke="#6CA2C7" stroke-width="4.5" stroke-linecap="round" opacity="0.72"/>
          </g>
        </g>
        <rect x="0" y="0" width="1024" height="1024" fill="url(#nova-vignette)" pointer-events="none"/>
      </svg>`;
  }

  function sampleAnalyserLevel(analyser, buf) {
    if (!analyser || !buf) return 0;
    analyser.getByteFrequencyData(buf);
    let sum = 0;
    const len = Math.min(24, buf.length);
    for (let i = 0; i < len; i += 1) sum += buf[i];
    return Math.min(1, (sum / (len * 255)) * 2.7);
  }

  function startAnimationLoop() {
    stopAnimationLoop();
    nova.startTime = performance.now();
    nova.nextBlinkAt = nova.startTime + 2000 + Math.random() * 2400;
    nova.blinkStart = -1;

    function tick(now) {
      if (!nova.open) return;
      const t = (now - nova.startTime) / 1000;

      // 1) قياس مستوى الصوت الحقيقي من Gemini Live أو Gemini TTS ومن ميكروفون المستخدم!
      let outAudioLevel = 0;
      if (nova.liveActive && !nova.callPaused && nova.remoteAnalyser && nova.remoteData) {
        outAudioLevel = sampleAnalyserLevel(nova.remoteAnalyser, nova.remoteData);
        if (outAudioLevel > 0.06 && nova.state !== "speaking") {
          if (!nova.fillerPlaying) {
            setNovaState("speaking");
          }
        } else if (outAudioLevel <= 0.035 && nova.state === "speaking" && !nova.fillerPlaying) {
          setNovaState(nova.micMuted ? "idle" : "listening");
        }
      } else if (nova.ttsPlaying && !nova.ttsPaused && nova.ttsAnalyser && nova.ttsData) {
        outAudioLevel = sampleAnalyserLevel(nova.ttsAnalyser, nova.ttsData);
      } else if (nova.ttsPlaying && !nova.ttsPaused) {
        outAudioLevel = 0.35 + 0.3 * Math.sin(t * 14.5) + 0.2 * Math.sin(t * 22.3);
      }
      if (nova.fillerPlaying && outAudioLevel < 0.15) {
        outAudioLevel = 0.32 + 0.25 * Math.sin(t * 13.5);
      }

      if (nova.liveActive && !nova.callPaused && !nova.micMuted && nova.micAnalyser && nova.micData) {
        const rawMic = sampleAnalyserLevel(nova.micAnalyser, nova.micData);
        nova.micLevel += (rawMic - nova.micLevel) * 0.32;
      } else {
        nova.micLevel *= 0.84;
      }

      const isActivelySpeaking = outAudioLevel > 0.055 || (nova.ttsPlaying && nova.state === "speaking");
      const targetMouth = isActivelySpeaking ? Math.min(1, Math.max(0.12, outAudioLevel * 1.25)) : 0;
      nova.speechEnergy += (targetMouth - nova.speechEnergy) * 0.38;
      nova.mouthOpacity += ((isActivelySpeaking ? 1.0 : 0.0) - nova.mouthOpacity) * 0.28;

      // 2) حركة الرأس والتنفس والإيماءات البشرية
      const bodyRig = document.getElementById("nova-body-rig");
      if (bodyRig) {
        let dy = Math.sin(t * 1.9) * 5.0;
        let rot = Math.sin(t * 0.85) * 0.85;
        let sc = 1.0 + Math.sin(t * 1.9) * 0.005;

        if (isActivelySpeaking) {
          dy += Math.sin(t * 6.2) * 3.8 * nova.speechEnergy;
          rot += Math.sin(t * 2.6) * 1.7;
          sc += 0.012 * nova.speechEnergy;
        } else if (nova.liveActive && !nova.micMuted) {
          dy -= 4.0;
          rot = -1.3 + Math.sin(t * 2.0) * 0.8;
          sc = 1.02 + nova.micLevel * 0.02;
        } else if (nova.state === "thinking" || nova.state === "connecting") {
          rot = 2.4 + Math.sin(t * 1.7) * 0.9;
          dy -= 2.5;
        } else if (nova.state === "happy") {
          dy = -Math.abs(Math.sin(t * 5.2)) * 9;
          rot = Math.sin(t * 4.2) * 1.9;
          sc = 1.022;
        }
        bodyRig.style.transform = `translateY(${dy.toFixed(2)}px) rotate(${rot.toFixed(2)}deg) scale(${sc.toFixed(4)})`;
      }

      // 3) رمش العين الطبيعي + وضع الاستراحة عند الإيقاف المؤقت
      let blinkAmt = 0;
      if (nova.state === "paused") {
        blinkAmt = 0.56;
      } else {
        if (nova.blinkStart < 0 && now >= nova.nextBlinkAt) nova.blinkStart = now;
        if (nova.blinkStart >= 0) {
          const dt = now - nova.blinkStart;
          if (dt < 105) blinkAmt = dt / 105;
          else if (dt < 145) blinkAmt = 1;
          else if (dt < 270) blinkAmt = 1 - (dt - 145) / 125;
          else {
            blinkAmt = 0;
            nova.blinkStart = -1;
            nova.nextBlinkAt = now + (Math.random() < 0.16 ? 250 : 2700 + Math.random() * 3200);
          }
        }
      }

      const lidH = Math.round(blinkAmt * 188);
      const lidL = document.getElementById("nova-lid-top-l");
      const lidR = document.getElementById("nova-lid-top-r");
      const rimL = document.getElementById("nova-lid-rim-l");
      const rimR = document.getElementById("nova-lid-rim-r");
      if (lidL && lidR) {
        lidL.setAttribute("height", String(lidH));
        lidR.setAttribute("height", String(lidH));
      }
      if (rimL && rimR) {
        const rimOp = blinkAmt > 0.08 ? Math.min(0.85, blinkAmt * 0.9) : 0;
        const yRim = 326 + lidH;
        rimL.setAttribute("d", `M 268 ${yRim} Q 357 ${yRim + 22} 446 ${yRim}`);
        rimR.setAttribute("d", `M 534 ${yRim} Q 629 ${yRim + 22} 724 ${yRim}`);
        rimL.setAttribute("opacity", rimOp.toFixed(2));
        rimR.setAttribute("opacity", rimOp.toFixed(2));
      }

      const happyL = document.getElementById("nova-happy-l");
      const happyR = document.getElementById("nova-happy-r");
      if (happyL && happyR) {
        const hOp = nova.state === "happy" ? "0.94" : "0";
        happyL.setAttribute("opacity", hOp);
        happyR.setAttribute("opacity", hOp);
      }

      // 4) حركة النظرة
      if (nova.state === "thinking" || nova.state === "connecting") {
        nova.targetGazeX = 18 * Math.sin(t * 2.1);
        nova.targetGazeY = -18;
      } else if (nova.liveActive) {
        nova.targetGazeX = 0;
        nova.targetGazeY = 3;
      }
      nova.gazeX += (nova.targetGazeX - nova.gazeX) * 0.1;
      nova.gazeY += (nova.targetGazeY - nova.gazeY) * 0.1;
      const gL = document.getElementById("nova-gaze-l");
      const gR = document.getElementById("nova-gaze-r");
      if (gL && gR) {
        const gOp = nova.liveActive ? (0.18 + Math.max(nova.micLevel, nova.speechEnergy) * 0.28) : 0.12;
        gL.setAttribute("cx", (357 + nova.gazeX).toFixed(1));
        gL.setAttribute("cy", (415 + nova.gazeY).toFixed(1));
        gL.setAttribute("opacity", gOp.toFixed(2));
        gR.setAttribute("cx", (629 + nova.gazeX).toFixed(1));
        gR.setAttribute("cy", (415 + nova.gazeY).toFixed(1));
        gR.setAttribute("opacity", gOp.toFixed(2));
      }

      // 5) تحريك الفم المتزامن 100% مع الصوت الفعلي لـ Gemini
      const mouthLayer = document.getElementById("nova-mouth-layer");
      const mouthCav = document.getElementById("nova-mouth-cavity");
      const mouthGlow = document.getElementById("nova-mouth-glow");
      const mouthLip = document.getElementById("nova-mouth-lip");
      if (mouthLayer && mouthCav && mouthGlow && mouthLip) {
        mouthLayer.setAttribute("opacity", nova.mouthOpacity.toFixed(3));
        if (nova.mouthOpacity > 0.02) {
          const e = nova.speechEnergy;
          const roundFactor = 0.5 + 0.5 * Math.sin(t * 9.5 + 0.6);
          const halfW = 45 + (1 - roundFactor) * 18 + e * 7;
          const xL = 487 - halfW;
          const xR = 487 + halfW;
          const topY = 537 - e * 4;
          const midTopY = 543 - e * 7;
          const botY = 550 + e * 32;
          mouthCav.setAttribute(
            "d",
            `M ${xL.toFixed(1)} ${topY.toFixed(1)} Q 487 ${midTopY.toFixed(1)} ${xR.toFixed(1)} ${topY.toFixed(1)} Q 487 ${botY.toFixed(1)} ${xL.toFixed(1)} ${topY.toFixed(1)} Z`
          );
          mouthGlow.setAttribute("rx", (halfW * 0.62).toFixed(1));
          mouthGlow.setAttribute("ry", Math.max(2.5, e * 13).toFixed(1));
          mouthGlow.setAttribute("cy", (topY + (botY - topY) * 0.44).toFixed(1));
          mouthGlow.setAttribute("opacity", (0.24 + e * 0.72).toFixed(2));
          mouthLip.setAttribute(
            "d",
            `M ${(xL + 8).toFixed(1)} ${(topY + 10).toFixed(1)} Q 487 ${(botY + 5).toFixed(1)} ${(xR - 8).toFixed(1)} ${(topY + 10).toFixed(1)}`
          );
        }
      }

      // 6) الهالة والموجات الصوتية
      const halo = document.getElementById("nova-halo-arc");
      const thinkArc = document.getElementById("nova-think-arc");
      if (halo) {
        let haloOp = 0.25 + 0.12 * Math.sin(t * 2.4);
        let haloW = 10;
        let haloStroke = "#38BDF8";
        if (isActivelySpeaking) {
          haloOp = 0.48 + nova.speechEnergy * 0.5;
          haloW = 12 + nova.speechEnergy * 9;
        } else if (nova.liveActive && !nova.micMuted) {
          haloOp = 0.45 + nova.micLevel * 0.5;
          haloW = 11 + nova.micLevel * 10;
          haloStroke = "#34D399";
        } else if (nova.state === "happy") {
          haloOp = 0.86;
          haloW = 14;
          haloStroke = "#34D399";
        }
        halo.setAttribute("opacity", haloOp.toFixed(2));
        halo.setAttribute("stroke-width", haloW.toFixed(1));
        halo.setAttribute("stroke", haloStroke);
      }
      if (thinkArc) {
        if (nova.state === "thinking" || nova.state === "connecting") {
          thinkArc.setAttribute("opacity", "0.95");
          thinkArc.setAttribute("stroke-dashoffset", String((-(t * 420) % 760).toFixed(1)));
        } else {
          thinkArc.setAttribute("opacity", "0");
        }
      }

      const bars = document.querySelectorAll("#nova-eq-bars span");
      if (bars.length) {
        const energy = isActivelySpeaking
          ? Math.max(0.25, nova.speechEnergy)
          : (nova.liveActive && !nova.micMuted ? Math.max(0.16, nova.micLevel) : (nova.state === "thinking" || nova.state === "connecting" ? 0.32 : 0.07));
        bars.forEach((b, i) => {
          const wave = Math.abs(Math.sin(t * 11 + i * 0.68));
          b.style.height = Math.round(5 + energy * wave * 28) + "px";
        });
      }

      const ring = document.getElementById("nova-audio-ring");
      if (ring) {
        const pulse = isActivelySpeaking ? nova.speechEnergy * 0.13 : (nova.liveActive ? nova.micLevel * 0.14 : 0);
        ring.style.transform = `scale(${(1 + pulse).toFixed(3)})`;
      }

      nova.rafId = requestAnimationFrame(tick);
    }

    nova.rafId = requestAnimationFrame(tick);
  }

  function stopAnimationLoop() {
    if (nova.rafId) {
      cancelAnimationFrame(nova.rafId);
      nova.rafId = 0;
    }
  }

  // =========================================================================
  // عرض المحادثة والكروت التفاعلية
  // =========================================================================

  function renderMessages(keepAtBottom) {
    const box = document.getElementById("nova-messages");
    if (!box) return;

    box.innerHTML = nova.messages.map((m, mIdx) => {
      const isUser = m.role === "user";
      let extras = "";

      if (Array.isArray(m.jobs) && m.jobs.length) {
        extras += `
          <div class="nova-jobs-list">
            ${m.jobs.map((j, jIdx) => `
              <div class="nova-job-card">
                <div class="nova-job-top">
                  <span class="nova-job-rank">#${j.rank || (jIdx + 1)}</span>
                  <div style="min-width:0;flex:1">
                    <b>${escHtml(j.title)}</b>
                    <div class="nova-job-sub">${escHtml(j.company_name)} · ${escHtml(j.platform_label || j.source_name || "")}</div>
                    <div class="nova-job-sub">${escHtml(j.work_mode_label || j.city || "")}</div>
                  </div>
                  ${j.is_pwd_friendly ? '<span class="nova-tag-pwd">ذوي الهمم</span>' : ""}
                </div>
                ${j.salary_range ? `<div class="nova-job-sal">${escHtml(j.salary_range)}</div>` : ""}
                <div class="nova-job-btns">
                  ${j.already_applied
                    ? `<span class="nova-applied-pill">${ico("check", 13)} تم التقديم بالفعل</span>`
                    : (j.is_external && safeExternalUrl(j.apply_url)
                      ? `<a class="nova-mini-btn primary" href="${escHtml(safeExternalUrl(j.apply_url))}" target="_blank" rel="noopener">${ico("external", 13)} تقديم مباشر</a>`
                      : `<button type="button" class="nova-mini-btn primary" data-nova-act="quick-apply" data-job-rank="${jIdx}">${ico("check", 13)} تقديم فوري</button>`)
                  }
                  <button type="button" class="nova-mini-btn" data-nova-act="start-voice-exam-now" data-job-rank="${jIdx + 1}">
                    ${ico("award", 13)} اختبار صوتي QR
                  </button>
                  <button type="button" class="nova-mini-btn" data-nova-act="open-course" data-title="${escHtml(j.title)}" data-career="${escHtml(j.career_id || "frontend")}">
                    ${ico("play", 13)} كورس
                  </button>
                </div>
              </div>`).join("")}
          </div>`;
      }

      if (m.voice_exam) {
        const ve = m.voice_exam;
        if (ve.status === "completed" && ve.certificate) {
          const c = ve.certificate;
          extras += `
            <div class="nova-cert-card ${c.passed ? "is-passed" : ""}">
              <div class="nova-cert-top">
                <div>
                  <span class="nova-cert-badge">${c.passed ? "شهادة QR معتمدة" : "تقرير الاختبار الصوتي"}</span>
                  <b>${escHtml(ve.job_title)}</b>
                  <div class="nova-job-sub">${escHtml(ve.company_name || "")} · النتيجة: ${c.score}/${c.total_questions} (${c.percentage}%)</div>
                  <div class="nova-cert-code" dir="ltr">${escHtml(c.cert_code)}</div>
                </div>
                ${c.qr_svg ? `<div class="nova-cert-qr">${c.qr_svg}</div>` : ""}
              </div>
              <div class="nova-job-btns">
                ${c.passed ? `<button type="button" class="nova-mini-btn primary" data-nova-act="quick-apply" data-job-rank="0">${ico("check", 13)} قدّم الآن بالشهادة</button>` : ""}
                <button type="button" class="nova-mini-btn" data-nova-act="exec-action" data-act-type="open_verify" data-cert="${escHtml(c.cert_code)}">
                  ${ico("award", 13)} عرض الشهادة الكاملة
                </button>
              </div>
            </div>`;
        } else if (ve.current_question) {
          const cq = ve.current_question;
          const pct = Math.round(((cq.question_number - 1) / Math.max(1, cq.total_questions)) * 100);
          extras += `
            <div class="nova-exam-card">
              <div class="nova-exam-head">
                <span>سؤال ${cq.question_number} من ${cq.total_questions}</span>
                <span>${escHtml(cq.skill_label || "")}</span>
              </div>
              <div class="nova-exam-bar"><i style="width:${pct}%"></i></div>
              ${ve.last_feedback ? `<div class="nova-peek-fb ${ve.last_feedback.is_correct ? "is-ok" : "is-warn"}">${ve.last_feedback.is_correct ? `${ico("check", 12)} إجابتك السابقة صحيحة` : `الصحيح للسؤال السابق كان (${escHtml(ve.last_feedback.correct_letter)})`}</div>` : ""}
              <div class="nova-exam-q">${escHtml(cq.question)}</div>
              <div class="nova-exam-opts">
                ${(cq.options || []).map((o) => `
                  <button type="button" class="nova-exam-opt-btn" data-nova-act="voice-exam-pick" data-opt-idx="${o.index}" data-opt-letter="${escHtml(o.letter)}">
                    <b>${escHtml(o.letter)}</b><span>${escHtml(o.text)}</span>
                  </button>`).join("")}
              </div>
            </div>`;
        }
      }

      if (Array.isArray(m.team_members) && m.team_members.length) {
        extras += `
          <div class="nova-team-list">
            ${m.team_members.map((tm) => `
              <div class="nova-team-card">
                ${tm.photo_url ? `<img src="${escHtml(tm.photo_url)}" alt="${escHtml(tm.name_ar)}" />` : ""}
                <div style="min-width:0;flex:1">
                  <b>${escHtml(tm.name_ar)}</b>
                  <div class="nova-job-sub">${escHtml(tm.title_ar)} · ${escHtml(tm.title_en || "")}</div>
                </div>
              </div>`).join("")}
          </div>`;
      }

      if (m.official_doc) {
        const od = m.official_doc;
        extras += `
          <div class="nova-doc-card">
            <div class="nova-doc-title">${escHtml(od.title)} · <span>${escHtml(od.source_name || "")}</span></div>
            ${od.hotline ? `<div class="nova-doc-hot">الخط الساخن الرسمي: <b dir="ltr">${escHtml(od.hotline)}</b></div>` : ""}
            <ul class="nova-doc-ul">
              ${(od.required_documents || []).map((d) => `<li>${escHtml(d)}</li>`).join("")}
            </ul>
          </div>`;
      }

      if (m.action && m.action.type && !["jobs_found", "no_exact_jobs"].includes(m.action.type)) {
        const a = m.action;
        if (a.type === "open_external" && safeExternalUrl(a.url)) {
          extras += `<div class="nova-action-bar"><a class="nova-mini-btn primary" href="${escHtml(safeExternalUrl(a.url))}" target="_blank" rel="noopener">${ico("external", 13)} ${escHtml(a.label || "فتح الرابط")}</a></div>`;
        } else {
          extras += `
            <div class="nova-action-bar">
              <button type="button" class="nova-mini-btn primary"
                      data-nova-act="exec-action"
                      data-act-type="${escHtml(a.type)}"
                      data-title="${escHtml(a.job_title || "")}"
                      data-career="${escHtml(a.career_id || "frontend")}"
                      data-cert="${escHtml(a.cert_code || "")}"
                      data-query="${escHtml(a.query || "")}">
                ${ico("sparkles", 13)} ${escHtml(a.label || "تنفيذ الآن")}
              </button>
            </div>`;
        }
      }

      if (Array.isArray(m.saved_memories) && m.saved_memories.length) {
        extras += `
          <div class="nova-mem-saved-pill" data-nova-act="toggle-memory">
            ${ico("brain", 12)} <span>تم الحفظ في ذاكرة نوفا: ${escHtml(m.saved_memories[0].content || "")}</span>
          </div>`;
      }

      const botHeaderLabel = isUser
        ? "أنت"
        : (m.model_badge ? `NOVA · ${m.model_badge}` : "NOVA · Gemini");
      const contentHtml = m.content
        ? escHtml(m.content).replace(/\n/g, "<br/>") + (m.streaming ? '<span class="nova-stream-caret"></span>' : "")
        : (m.streaming ? '<span class="nova-stream-dots">جارٍ الصياغة…</span>' : "");

      return `
        <div class="nova-msg ${isUser ? "is-user" : "is-bot"}">
          ${!isUser ? `<img class="nova-msg-ico" src="${AVATAR_SRC}" alt="NOVA" />` : ""}
          <div class="nova-msg-bubble">
            <div class="nova-msg-meta">
              <b>${escHtml(botHeaderLabel)}</b>
              ${!isUser && m.speech && !nova.liveActive && !m.streaming ? `<button type="button" class="nova-replay-btn" data-nova-act="replay" data-msg-idx="${mIdx}" title="استمع بصوت Gemini المصري">${ico("volOn", 12)}</button>` : ""}
            </div>
            <div class="nova-msg-text">${contentHtml}</div>
            ${extras}
          </div>
        </div>`;
    }).join("");

    const lastEl = box.lastElementChild;
    if (!keepAtBottom && lastEl && lastEl.classList.contains("is-bot") && lastEl.querySelector(".nova-job-card")) {
      lastEl.scrollIntoView({ behavior: "smooth", block: "start" });
    } else {
      box.scrollTop = box.scrollHeight;
    }
  }

  function renderSuggestions() {
    const wrap = document.getElementById("nova-sugs");
    if (!wrap) return;
    wrap.innerHTML = (nova.suggestions || []).slice(0, 4).map((s) => `
      <button type="button" class="nova-sug-chip" data-nova-act="pick-sug" data-text="${escHtml(s)}">${escHtml(s)}</button>
    `).join("");
  }

  // =========================================================================
  // فتح وإغلاق استوديو NOVA 2.0 (Mobile-First 100dvh + Desktop Dual-Pane)
  // =========================================================================

  function openNovaModal(ctx) {
    nova.ctx = ctx || nova.ctx;
    if (nova.open) return;
    nova.open = true;
    nova.mobileTab = "voice";
    nova.unreadChatBadge = 0;

    const existing = document.getElementById("nova-studio-backdrop");
    if (existing) existing.remove();

    const profile = nova.ctx && nova.ctx.getProfile ? nova.ctx.getProfile() : null;
    const fname = firstNameOf(profile);
    const welcomeShort = fname
      ? `أهلاً يا ${fname}! أنا نوفا، مسؤول التوظيف الذكي من فريق Easy Way. اضغط «ابدأ مكالمة صوتية حية» عشان نتكلم سوا زي التليفون، أو اكتبلي أي سؤال هنا!`
      : `أهلاً بيك! أنا نوفا، مسؤول التوظيف الذكي من فريق Easy Way. اضغط «ابدأ مكالمة صوتية حية» عشان نتكلم سوا بصوت طبيعي، أو اكتبلي هنا!`;

    if (!nova.messages.length) {
      nova.messages.push({
        role: "assistant",
        content: welcomeShort,
        speech: welcomeShort,
      });
    }

    const host = document.createElement("div");
    host.id = "nova-studio-backdrop";
    host.className = "nova-backdrop no-print";
    host.setAttribute("role", "dialog");
    host.setAttribute("aria-modal", "true");
    host.setAttribute("aria-label", "استوديو نوفا الصوتي المباشر على Gemini Live");
    host.innerHTML = `
      <div class="nova-studio-modal" id="nova-studio-modal" data-mobile-tab="voice">
        <!-- الهيدر العلوي الأنيق (مضغوط ونظيف للموبايل والديسكتوب) -->
        <header class="nova-studio-head">
          <div class="nova-brand-row">
            <span class="nova-online-pulse"></span>
            <div class="nova-brand-copy">
              <div class="nova-brand-line">
                <b class="nova-brand-title">NOVA</b>
                <span class="nova-engine-badge" id="nova-engine-badge">Gemini AI · مباشر</span>
              </div>
              <span class="nova-brand-sub">مسؤول التوظيف الذكي · Easy Way Team</span>
            </div>
          </div>

          <div class="nova-head-controls">
            <button type="button" class="nova-ctrl-btn" id="nova-btn-memory" data-nova-act="toggle-memory" title="الذاكرة المهنية الدائمة لنوفا">
              ${ico("brain", 15)} <span>الذاكرة</span><em class="nova-mem-badge" id="nova-mem-count" hidden>0</em>
            </button>
            <button type="button" class="nova-ctrl-btn" id="nova-btn-theme" data-nova-act="toggle-theme" title="تبديل الوضع الفاتح والداكن">
              ${ico(isPlatformDark() ? "sun" : "moon", 15)} <span>${isPlatformDark() ? "فاتح" : "داكن"}</span>
            </button>
            <button type="button" class="nova-ctrl-btn" id="nova-btn-boost" data-nova-act="cycle-boost" title="رفع مستوى الصوت (عادي / عالي + / مرتفع ++ للمعرض)">
              ${ico("boost", 15)} <span>صوت عالي +</span>
            </button>
            <button type="button" class="nova-ctrl-btn" id="nova-btn-gender" data-nova-act="toggle-gender" title="تبديل الصوت المصري (رجالي جهوري / نسائي)">
              ${ico("user", 15)} <span>${nova.voiceGender === "female" ? "مصري نسائي" : "مصري رجالي"}</span>
            </button>
            <button type="button" class="nova-ctrl-btn ${nova.speakerMuted ? "is-muted" : ""}" id="nova-btn-mute" data-nova-act="toggle-mute" title="كتم أو تشغيل صوت نوفا">
              ${ico(nova.speakerMuted ? "volOff" : "volOn", 15)}
            </button>
            <button type="button" class="nova-ctrl-btn" data-nova-act="reset-chat" title="محادثة جديدة">
              ${ico("refresh", 14)}
            </button>
            <button type="button" class="nova-close-btn" data-nova-act="close" aria-label="إغلاق نافذة نوفا">
              ${ico("close", 18)}
            </button>
          </div>
        </header>

        <!-- تبويبات الموبايل الذكية (مكالمة صوتية حية | المحادثة والوظائف) -->
        <div class="nova-mobile-tabs" role="tablist">
          <button type="button" class="nova-mob-tab active" data-nova-tab="voice" data-nova-act="switch-tab" data-tab="voice" role="tab">
            ${ico("waves", 16)} <span>مكالمة صوتية حية</span>
          </button>
          <button type="button" class="nova-mob-tab" data-nova-tab="chat" data-nova-act="switch-tab" data-tab="chat" role="tab">
            ${ico("chat", 16)} <span>المحادثة والوظائف</span>
            <span class="nova-tab-badge" id="nova-chat-tab-badge" hidden>0</span>
          </button>
        </div>

        <!-- جسم الاستوديو: على الديسكتوب عمودين، على الموبايل شاشة كاملة لكل تبويب -->
        <div class="nova-studio-body">
          <!-- مسرح المكالمة الصوتية الحية مع NOVA -->
          <section class="nova-stage-pane" id="nova-stage-box" data-state="idle">
            <div class="nova-stage-center">
              <div class="nova-avatar-orbit">
                <div class="nova-audio-ring" id="nova-audio-ring"></div>
                <div class="nova-avatar-frame" id="nova-avatar-frame">
                  ${buildLivingAvatarSvg()}
                </div>
              </div>

              <div class="nova-identity-plate">
                <div class="nova-name-badge">
                  <span dir="ltr">NOVA</span>
                  <span class="nova-team-pill">Gemini Live · ar-EG</span>
                </div>
                <div class="nova-live-status" id="nova-live-status" data-state="idle" aria-live="polite">
                  جاهز للمكالمة الصوتية الحية أو المحادثة
                </div>
              </div>

              <!-- موجات الصوت الحية -->
              <div class="nova-eq-bars" id="nova-eq-bars" aria-hidden="true">
                <span></span><span></span><span></span><span></span><span></span><span></span>
                <span></span><span></span><span></span><span></span><span></span><span></span>
              </div>

              <!-- ترجمة فورية حية لما يتحدث به المستخدم ونوفا -->
              <div class="nova-live-caption" id="nova-live-caption" hidden aria-live="polite"></div>

              <!-- معاينة سريعة لأحدث وظيفة أو إجراء أثناء المكالمة -->
              <div class="nova-stage-peek" id="nova-stage-peek" hidden></div>
            </div>

            <!-- شريط التحكم السفلي للمكالمة (مصمم لراحة الإبهام على الموبايل مع إيقاف مؤقت وكتم) -->
            <div class="nova-call-dock">
              <button type="button" class="nova-call-secondary" id="nova-pause-btn" data-nova-act="toggle-pause" hidden>
                ${ico("pause", 18)}<span>إيقاف مؤقت</span>
              </button>
              <button type="button" class="nova-call-secondary" id="nova-mic-mute-btn" data-nova-act="toggle-mic-mute" hidden>
                ${ico("mic", 19)}<span>كتم</span>
              </button>
              <button type="button" class="nova-call-primary" id="nova-call-btn" data-nova-act="toggle-live-call">
                ${ico("phone", 20)}<span>ابدأ مكالمة صوتية حية</span>
              </button>
            </div>
            <div class="nova-hotkey-hint">محادثة طبيعية مباشرة بالعامية المصرية · يمكنك مقاطعته أو إيقافه مؤقتًا في أي لحظة</div>
          </section>

          <!-- لوحة المحادثة الحية وكروت الوظائف -->
          <section class="nova-chat-pane">
            <!-- شريط مصغر يظهر على الموبايل في تبويب المحادثة لسرعة بدء/إيقاف/العودة للمكالمة -->
            <div class="nova-chat-mini-bar">
              <img src="${AVATAR_SRC}" alt="NOVA" />
              <div style="min-width:0;flex:1">
                <b>NOVA · Gemini AI</b>
                <span id="nova-mini-status">جاهز للمكالمة الصوتية أو الكتابة</span>
              </div>
              <div class="nova-mini-bar-actions">
                <button type="button" class="nova-mini-btn" id="nova-mini-pause-btn" data-nova-act="toggle-pause" hidden aria-label="إيقاف مؤقت">
                  ${ico("pause", 14)}
                </button>
                <button type="button" class="nova-mini-btn" id="nova-mini-mic-btn" data-nova-act="toggle-mic-mute" hidden aria-label="كتم المايك">
                  ${ico("mic", 14)}
                </button>
                <button type="button" class="nova-mini-btn primary" id="nova-mini-call-btn" data-nova-act="switch-tab" data-tab="voice">
                  ${ico("phone", 13)} <span>صوت حي</span>
                </button>
              </div>
            </div>

            <!-- لوحة الذاكرة المهنية الدائمة (NOVA 4.0 Persistent Memory Drawer) -->
            <div class="nova-memory-panel" id="nova-memory-panel" hidden></div>

            <div class="nova-messages" id="nova-messages" aria-live="polite"></div>

            <div class="nova-sugs-bar">
              <button type="button" class="nova-mode-pill" id="nova-btn-mode" data-nova-act="cycle-mode" title="تبديل مستوى الذكاء: تلقائي / تفكير عميق / رد سريع">
                ${ico("zap", 13)} <span>ذكي تلقائي</span>
              </button>
              <div class="nova-sugs" id="nova-sugs"></div>
            </div>

            <form class="nova-input-row" id="nova-chat-form">
              <input type="text" id="nova-text-input" autocomplete="off"
                     placeholder="اسأل نوفا أي حاجة… وظائف، إنترفيو، CV، أو أوراق رسمية" />
              <button type="submit" class="nova-send-btn" aria-label="إرسال رسالة لنوفا">
                ${ico("send", 18)}
              </button>
            </form>
          </section>
        </div>
      </div>`;

    document.body.appendChild(host);
    document.body.classList.add("nova-open");

    syncNovaThemeUI();
    renderMessages();
    renderSuggestions();
    syncCallControlsUI();
    startAnimationLoop();
    // تجهيز مقطع «طيب خليك معايا، أنا بدوّرلك أهو» مسبقًا + تحميل الذاكرة المهنية الدائمة!
    prewarmEgyptianFillerClip();
    loadNovaMemories();

    // تتبع خفيف لحركة الماوس على الديسكتوب
    host.addEventListener("mousemove", (e) => {
      const frame = document.getElementById("nova-avatar-frame");
      if (!frame || nova.state === "thinking") return;
      const r = frame.getBoundingClientRect();
      if (!r.width) return;
      const nx = ((e.clientX - (r.left + r.width / 2)) / Math.max(180, window.innerWidth / 2));
      const ny = ((e.clientY - (r.top + r.height / 2)) / Math.max(180, window.innerHeight / 2));
      nova.targetGazeX = Math.max(-16, Math.min(16, nx * 16));
      nova.targetGazeY = Math.max(-14, Math.min(14, ny * 14));
    });

    host.addEventListener("click", (e) => {
      if (e.target === host) closeNovaModal();
    });

    host.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-nova-act]");
      if (!btn) return;
      const act = btn.getAttribute("data-nova-act");

      if (act === "close") {
        closeNovaModal();
      } else if (act === "switch-tab") {
        setMobileTab(btn.getAttribute("data-tab") || "voice");
      } else if (act === "toggle-live-call") {
        if (nova.liveActive) endLiveVoiceCall(false);
        else startLiveVoiceCall();
      } else if (act === "toggle-mic-mute") {
        toggleLiveMicMute();
      } else if (act === "toggle-pause") {
        togglePauseCall();
      } else if (act === "toggle-memory") {
        nova.memoryOpen = !nova.memoryOpen;
        if (nova.memoryOpen) {
          setMobileTab("chat");
          loadNovaMemories();
        }
        renderMemoryPanel();
      } else if (act === "delete-memory") {
        const mid = Number(btn.getAttribute("data-mem-id"));
        if (mid && nova.ctx) {
          nova.ctx.api(`/api/ai/nova/memories/${mid}`, { method: "DELETE" }).then((out) => {
            nova.memories = Array.isArray(out.items) ? out.items : nova.memories.filter((x) => x.id !== mid);
            nova.memoryCount = Number(out.count != null ? out.count : nova.memories.length);
            syncCallControlsUI();
            renderMemoryPanel();
          }).catch(() => {});
        }
      } else if (act === "cycle-mode") {
        const order = ["auto", "deep", "fast"];
        nova.reasoningMode = order[(order.indexOf(nova.reasoningMode) + 1) % order.length];
        syncCallControlsUI();
        if (nova.ctx && nova.ctx.toast) {
          const labels = {
            auto: "موجّه الذكاء التلقائي: يختار تلقائيًا بين الرد الفوري والتفكير العميق",
            deep: "وضع التفكير العميق (Gemini 4 / Deep Thinking): للخطط المهنية والمقابلات والـ CV",
            fast: "وضع السرعة الفائقة: إجابات فورية سريعة",
          };
          nova.ctx.toast(labels[nova.reasoningMode], "ok");
        }
      } else if (act === "toggle-theme") {
        if (nova.ctx && typeof nova.ctx.toggleTheme === "function") {
          nova.ctx.toggleTheme();
        } else {
          const nextDark = !isPlatformDark();
          try { localStorage.setItem(THEME_MODE_KEY, nextDark ? "dark" : "light"); } catch (err) {}
          document.documentElement.classList.toggle("theme-dark", nextDark);
        }
        syncNovaThemeUI();
      } else if (act === "cycle-boost") {
        const order = ["normal", "high", "max"];
        const nextIdx = (order.indexOf(nova.boostLevel) + 1) % order.length;
        nova.boostLevel = order[nextIdx];
        try { localStorage.setItem(BOOST_KEY, nova.boostLevel); } catch (err) {}
        syncAudioGain();
        syncCallControlsUI();
        if (nova.ctx && nova.ctx.toast) {
          const msgMap = {
            normal: "مستوى صوت نوفا: عادي",
            high: "مستوى صوت نوفا: عالي وواضح (+)",
            max: "مستوى صوت نوفا: مرتفع جدًا للمعرض (++)",
          };
          nova.ctx.toast(msgMap[nova.boostLevel], "ok");
        }
      } else if (act === "toggle-mute") {
        nova.speakerMuted = !nova.speakerMuted;
        try { localStorage.setItem(MUTE_KEY, nova.speakerMuted ? "1" : "0"); } catch (err) {}
        syncAudioGain();
        if (nova.speakerMuted) stopTtsAudio();
        btn.classList.toggle("is-muted", nova.speakerMuted);
        btn.innerHTML = ico(nova.speakerMuted ? "volOff" : "volOn", 15);
      } else if (act === "toggle-gender") {
        nova.voiceGender = nova.voiceGender === "female" ? "male" : "female";
        try { localStorage.setItem(VOICE_PREF_KEY, nova.voiceGender); } catch (err) {}
        syncAudioGain();
        btn.innerHTML = `${ico("user", 15)} <span>${nova.voiceGender === "female" ? "مصري نسائي" : "مصري رجالي"}</span>`;
        if (nova.liveActive) {
          endLiveVoiceCall(true);
          startLiveVoiceCall();
        } else if (nova.ctx && nova.ctx.toast) {
          nova.ctx.toast(nova.voiceGender === "female" ? "تم اختيار صوت Gemini المصري النسائي" : "تم اختيار صوت Gemini المصري الرجالي الجهوري", "ok");
        }
      } else if (act === "reset-chat") {
        endLiveVoiceCall(true);
        stopTtsAudio();
        nova.messages = [{ role: "assistant", content: welcomeShort, speech: welcomeShort }];
        nova.lastJobs = [];
        nova.activeExamId = "";
        nova.lastUserSpoken = "";
        nova.suggestions = ["اظهرلي الوظائف المناسبة لي", "اعمل لي اختبار صوتي", "شغل أونلاين", "ورق كعب العمل"];
        updateLiveCaption("", "");
        const peek = document.getElementById("nova-stage-peek");
        if (peek) { peek.hidden = true; peek.innerHTML = ""; }
        const stageBox = document.getElementById("nova-stage-box");
        if (stageBox) stageBox.classList.remove("has-peek");
        renderMessages();
        renderSuggestions();
        setNovaState("idle");
      } else if (act === "pick-sug") {
        const txt = btn.getAttribute("data-text");
        if (txt) {
          setMobileTab("chat");
          sendToNova(txt);
        }
      } else if (act === "replay") {
        const mIdx = Number(btn.getAttribute("data-msg-idx"));
        const msg = nova.messages[mIdx];
        if (msg && (msg.speech || msg.content)) speakWithGeminiTts(msg.speech || msg.content);
      } else if (act === "quick-apply") {
        const rankIdx = Number(btn.getAttribute("data-job-rank"));
        const ordNames = ["الأولى", "الثانية", "الثالثة"];
        sendToNova("قدّم لي على الوظيفة " + (ordNames[rankIdx] || "الأولى"));
      } else if (act === "start-voice-exam-now") {
        const rank = Number(btn.getAttribute("data-job-rank") || 1);
        const ordNames = ["الأولى", "الثانية", "الثالثة"];
        sendToNova("اعمل لي الاختبار الصوتي للوظيفة " + (ordNames[rank - 1] || "الأولى"));
      } else if (act === "voice-exam-pick") {
        const letter = btn.getAttribute("data-opt-letter") || "أ";
        sendToNova("الإجابة " + letter);
      } else if (act === "open-course" || act === "open-exam" || act === "exec-action") {
        const type = act === "open-course" ? "open_course"
          : act === "open-exam" ? "open_exam"
          : btn.getAttribute("data-act-type");
        const payload = {
          type: type,
          job_title: btn.getAttribute("data-title") || "",
          career_id: btn.getAttribute("data-career") || "frontend",
          cert_code: btn.getAttribute("data-cert") || "",
          query: btn.getAttribute("data-query") || "",
        };
        closeNovaModal();
        if (nova.ctx && nova.ctx.navigateAction) {
          nova.ctx.navigateAction(payload);
        }
      }
    });

    const textInp = document.getElementById("nova-text-input");
    if (textInp) {
      // حماية الميكروفون تلقائيًا أثناء الكتابة على الكيبورد لمنع التقاط صوت المفاتيح ككلام!
      textInp.addEventListener("input", () => engageTypingMicGuard(2200));
      textInp.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") engageTypingMicGuard(2200);
      });
    }

    const form = document.getElementById("nova-chat-form");
    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const inp = document.getElementById("nova-text-input");
        if (!inp) return;
        const val = inp.value.trim();
        if (!val) return;
        inp.value = "";
        releaseTypingMicGuard();
        if (nova.liveActive && nova.callPaused) {
          togglePauseCall();
        }
        sendToNova(val);
      });
    }
  }

  function closeNovaModal() {
    if (!nova.open) return;
    nova.open = false;
    clearTimeout(nova.happyTimer);
    endLiveVoiceCall(true);
    stopTtsAudio();
    stopAnimationLoop();
    const el = document.getElementById("nova-studio-backdrop");
    if (el) el.remove();
    document.body.classList.remove("nova-open");
  }

  // اختصارات الكيبورد (Alt+V لفتح NOVA، Esc للإغلاق)
  document.addEventListener("keydown", (e) => {
    if (e.altKey && (e.key === "v" || e.key === "V" || e.key === "ر")) {
      e.preventDefault();
      if (!nova.open && window.RuleBridgeNova && window.RuleBridgeNova._defaultCtx) {
        openNovaModal(window.RuleBridgeNova._defaultCtx);
      } else if (nova.open && !nova.liveActive) {
        startLiveVoiceCall();
      }
      return;
    }
    if (nova.open && e.key === "Escape") {
      e.preventDefault();
      closeNovaModal();
    }
  });

  window.RuleBridgeNova = {
    AVATAR_SRC: AVATAR_SRC,
    _defaultCtx: null,
    init: function (ctx) {
      this._defaultCtx = ctx;
    },
    open: function (ctx) {
      openNovaModal(ctx || this._defaultCtx);
    },
    close: closeNovaModal,
    syncTheme: syncNovaThemeUI,
    isOpen: function () {
      return nova.open;
    },
  };
})();
