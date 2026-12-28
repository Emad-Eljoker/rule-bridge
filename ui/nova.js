/* ==========================================================================
   NOVA — RULE BRIDGE Living AI Voice Recruiter & Accessibility Studio (v6.1)
   فريق التطوير: Easy Way Development Team
   ==========================================================================
   - محرك تحريك حي 60 FPS مركّب بدقة البكسل فوق شخصية NOVA (/assets/nova-avatar.jpg):
     * رمش عين طبيعي متغير التوقيت + تتبع خفيف للمعة العين
     * تحريك فم بـ 6 أشكال نطق (Lip-Sync Visemes) متزامنة مع الصوت لحظيًا
     * تنفّس وإيماءات رأس تعبيرية + 5 حالات حية (Idle / Listening / Thinking / Speaking / Happy)
     * هالة ضوئية ومؤشر موجات صوتية يتفاعل مع الميكروفون الحقيقي (Web Audio API)
   - محادثة صوتية ونصية ثنائية الاتجاه (عربي مصري + إنجليزي) مع اختيار أنقى صوت Neural
   - دعم شامل للمكفوفين (وضع الاستماع التلقائي المتواصل + اختصار Alt+V + Space للتحدث)
   ========================================================================== */

(function () {
  "use strict";

  const AVATAR_SRC = "assets/nova-avatar.jpg";
  const VOICE_PREF_KEY = "rulebridge_nova_voice_gender";
  const HANDSFREE_KEY = "rulebridge_nova_handsfree";
  const MUTE_KEY = "rulebridge_nova_muted";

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

  // ---- أيقونات SVG نقية داخل نافذة NOVA (صفر إيموجي) ----
  const ICONS = {
    mic: '<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/>',
    micOff: '<line x1="1" y1="1" x2="23" y2="23"/><path d="M9 9v3a3 3 0 0 0 5.12 2.12M15 9.34V4a3 3 0 0 0-5.94-.6"/><path d="M17 16.95A7 7 0 0 1 5 12v-2m14 0v2a7 7 0 0 1-.11 1.23"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/>',
    volOn: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>',
    volOff: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/>',
    send: '<line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/>',
    close: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    sparkles: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/>',
    accessibility: '<circle cx="12" cy="4.5" r="2"/><path d="M5 8.5h14"/><path d="M12 8.5v5.5"/><path d="M9 21l3-7 3 7"/>',
    check: '<polyline points="20 6 9 17 4 12"/>',
    briefcase: '<rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2"/>',
    play: '<circle cx="12" cy="12" r="10"/><polygon points="10 8 16 12 10 16 10 8"/>',
    award: '<circle cx="12" cy="8" r="6"/><path d="M15.477 12.89 17 22l-5-3-5 3 1.523-9.11"/>',
    external: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
    refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
  };

  function ico(name, size) {
    const s = size || 16;
    return `<svg class="ico" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
  }

  // ---- حالة استوديو NOVA ----
  const nova = {
    open: false,
    ctx: null, // { getProfile, api, toast, navigateAction }
    state: "idle", // idle | listening | thinking | speaking | happy
    messages: [],
    lastJobs: [],
    suggestions: ["وظائف ذوي الهمم", "شغل أونلاين", "وظائف Frontend", "ورق كعب العمل"],
    voiceGender: (function () {
      try { return localStorage.getItem(VOICE_PREF_KEY) || "male"; } catch (e) { return "male"; }
    })(),
    handsFree: (function () {
      try { return localStorage.getItem(HANDSFREE_KEY) === "1"; } catch (e) { return false; }
    })(),
    muted: (function () {
      try { return localStorage.getItem(MUTE_KEY) === "1"; } catch (e) { return false; }
    })(),
    voices: [],
    recognition: null,
    isListening: false,
    isSpeaking: false,
    interimTranscript: "",
    // متغيرات محرك التحريك 60 FPS
    rafId: 0,
    startTime: 0,
    nextBlinkAt: 0,
    blinkStart: -1,
    speechEnergy: 0,
    speechTarget: 0,
    mouthOpacity: 0,
    wordPulseUntil: 0,
    gazeX: 0,
    gazeY: 0,
    targetGazeX: 0,
    targetGazeY: 0,
    micLevel: 0,
    audioCtx: null,
    micStream: null,
    analyser: null,
    analyserData: null,
    happyTimer: 0,
    busySending: false,
    greetedOnce: false,
  };

  // ---- اختيار أنقى صوت عربي Neural متاح على الجهاز ----
  function refreshVoices() {
    if (!("speechSynthesis" in window)) return;
    const list = window.speechSynthesis.getVoices() || [];
    if (list.length) nova.voices = list;
  }

  if ("speechSynthesis" in window) {
    refreshVoices();
    try {
      window.speechSynthesis.addEventListener("voiceschanged", refreshVoices);
    } catch (e) {
      window.speechSynthesis.onvoiceschanged = refreshVoices;
    }
  }

  function pickBestArabicVoice(gender) {
    refreshVoices();
    const all = nova.voices || [];
    if (!all.length) return null;
    const arVoices = all.filter((v) => /^ar\b/i.test(v.lang || "") || /arabic|عربي/i.test(v.name || ""));
    if (!arVoices.length) return null;

    const femaleRx = /salma|zariyah|laila|amira|rana|fatima|hoda|mariam|female|woman|سلمى|هدى|مريم|ليلى/i;
    const maleRx = /shakir|hamed|majed|maged|tarik|naayf|bassel|male|man|شاكر|حامد|ماجد|طارق/i;

    function scoreVoice(v) {
      let sc = 0;
      const nm = String(v.name || "");
      const lg = String(v.lang || "").toLowerCase();
      if (/natural|neural|online/i.test(nm)) sc += 60;
      if (/google/i.test(nm)) sc += 35;
      if (/microsoft/i.test(nm)) sc += 30;
      if (lg === "ar-eg") sc += 40;
      else if (lg === "ar-sa") sc += 25;
      else if (lg.startsWith("ar")) sc += 15;
      if (gender === "female") {
        if (femaleRx.test(nm)) sc += 45;
        else if (maleRx.test(nm)) sc -= 20;
      } else {
        if (maleRx.test(nm)) sc += 45;
        else if (femaleRx.test(nm)) sc -= 20;
      }
      return sc;
    }

    const sorted = arVoices.slice().sort((a, b) => scoreVoice(b) - scoreVoice(a));
    return sorted[0] || null;
  }

  // ---- تحكم في الحالات التعبيرية لـ NOVA ----
  function setNovaState(nextState) {
    nova.state = nextState;
    const stage = document.getElementById("nova-stage-box");
    const pill = document.getElementById("nova-live-status");
    if (stage) {
      stage.setAttribute("data-state", nextState);
    }
    if (pill) {
      const labels = {
        idle: "مستعد للاستماع إليك",
        listening: "أستمع إليك الآن — تكلّم بحرية…",
        thinking: "أبحث وأحلّل الفرص الحقيقية بالـ AI…",
        speaking: "نوفا يتحدث إليك الآن…",
        happy: "تم بنجاح — جاهز لخطوتك التالية!",
      };
      pill.textContent = labels[nextState] || labels.idle;
      pill.setAttribute("data-state", nextState);
    }
    const micBtn = document.getElementById("nova-mic-btn");
    if (micBtn) {
      micBtn.classList.toggle("is-listening", nextState === "listening");
      micBtn.setAttribute("aria-pressed", nextState === "listening" ? "true" : "false");
    }
  }

  // ---- إيقاف الصوت والاستماع بأمان ----
  function stopSpeaking() {
    nova.isSpeaking = false;
    nova.speechTarget = 0;
    if ("speechSynthesis" in window) {
      try { window.speechSynthesis.cancel(); } catch (e) {}
    }
    if (nova.state === "speaking") {
      setNovaState("idle");
    }
  }

  function stopMicAnalyser() {
    nova.micLevel = 0;
    if (nova.micStream) {
      try { nova.micStream.getTracks().forEach((t) => t.stop()); } catch (e) {}
      nova.micStream = null;
    }
    if (nova.audioCtx) {
      try { nova.audioCtx.close(); } catch (e) {}
      nova.audioCtx = null;
    }
    nova.analyser = null;
    nova.analyserData = null;
  }

  function stopListening() {
    nova.isListening = false;
    nova.interimTranscript = "";
    updateInterimBar("");
    stopMicAnalyser();
    if (nova.recognition) {
      try { nova.recognition.onend = null; nova.recognition.stop(); } catch (e) {}
      nova.recognition = null;
    }
    if (nova.state === "listening") {
      setNovaState("idle");
    }
  }

  // ---- تفعيل محلل الموجات الصوتية للميكروفون الحقيقي (Web Audio API) ----
  async function startMicAnalyser() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      if (!nova.isListening) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      nova.micStream = stream;
      nova.audioCtx = new AC();
      const src = nova.audioCtx.createMediaStreamSource(stream);
      nova.analyser = nova.audioCtx.createAnalyser();
      nova.analyser.fftSize = 64;
      nova.analyser.smoothingTimeConstant = 0.7;
      src.connect(nova.analyser);
      nova.analyserData = new Uint8Array(nova.analyser.frequencyBinCount);
    } catch (e) {
      // لو الميكروفون محجوز بـ SpeechRecognition فقط نكمل بسلاسة بدون خطأ
    }
  }

  // ---- نطق كلام NOVA مع تزامن كامل لحركة الفم والشفاه ----
  function speakText(text, afterMood) {
    const clean = String(text || "").trim();
    if (!clean) return;
    if (nova.muted || !("speechSynthesis" in window)) {
      if (afterMood === "happy") {
        triggerHappyBrief();
      }
      return;
    }

    stopListening();
    try { window.speechSynthesis.cancel(); } catch (e) {}

    // تقسيم النصوص الطويلة لجمل متتالية لتجنب انقطاع الصوت في بعض متصفحات Chrome
    const chunks = clean
      .split(/(?<=[.!؟?،\n])\s+/)
      .map((s) => s.trim())
      .filter(Boolean);
    const sentences = chunks.length ? chunks : [clean];
    const voice = pickBestArabicVoice(nova.voiceGender);

    let idx = 0;
    nova.isSpeaking = true;
    setNovaState("speaking");

    function speakNext() {
      if (!nova.open || !nova.isSpeaking || idx >= sentences.length) {
        nova.isSpeaking = false;
        nova.speechTarget = 0;
        if (!nova.open) return;
        if (afterMood === "happy") {
          triggerHappyBrief();
        } else {
          setNovaState("idle");
        }
        // وضع المكفوفين (الاستماع التلقائي المتواصل): يفتح المايك تلقائيًا فور انتهاء نوفا من الكلام!
        if (nova.handsFree && nova.open && !nova.busySending) {
          setTimeout(() => {
            if (nova.open && nova.handsFree && !nova.isSpeaking && !nova.isListening && !nova.busySending) {
              startListening();
            }
          }, 550);
        }
        return;
      }

      const utt = new SpeechSynthesisUtterance(sentences[idx]);
      idx += 1;
      utt.lang = (voice && voice.lang) ? voice.lang : "ar-EG";
      if (voice) utt.voice = voice;
      utt.rate = 1.03;
      utt.pitch = nova.voiceGender === "female" ? 1.08 : 0.96;
      utt.volume = 1.0;

      utt.onstart = () => {
        nova.isSpeaking = true;
        nova.wordPulseUntil = performance.now() + 260;
        setNovaState("speaking");
      };
      utt.onboundary = () => {
        // نبضة حقيقية عند كل كلمة لتحريك فم NOVA بتزامن طبيعي
        nova.wordPulseUntil = performance.now() + 240;
      };
      utt.onend = () => {
        nova.speechTarget = 0;
        setTimeout(speakNext, 70);
      };
      utt.onerror = () => {
        nova.isSpeaking = false;
        nova.speechTarget = 0;
        if (nova.open) setNovaState("idle");
      };

      try {
        window.speechSynthesis.speak(utt);
      } catch (e) {
        nova.isSpeaking = false;
        setNovaState("idle");
      }
    }

    speakNext();
  }

  function triggerHappyBrief() {
    clearTimeout(nova.happyTimer);
    setNovaState("happy");
    nova.happyTimer = setTimeout(() => {
      if (nova.open && nova.state === "happy") {
        setNovaState("idle");
      }
    }, 2600);
  }

  function updateInterimBar(text) {
    const el = document.getElementById("nova-interim-bar");
    if (!el) return;
    if (text) {
      el.textContent = "أسمعك تقول: «" + text + "»";
      el.hidden = false;
    } else {
      el.textContent = "";
      el.hidden = true;
    }
  }

  // ---- بدء الاستماع الصوتي (Web Speech Recognition — عربي مصري) ----
  function startListening() {
    if (!nova.open) return;
    if (nova.isListening) {
      stopListening();
      return;
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      if (nova.ctx && nova.ctx.toast) {
        nova.ctx.toast("متصفحك الحالي لا يدعم المايك الصوتي — يمكنك الكتابة لنوفا مباشرة وسيرد عليك بالصوت!", "info");
      }
      const inp = document.getElementById("nova-text-input");
      if (inp) inp.focus();
      return;
    }

    stopSpeaking();
    const rec = new SR();
    rec.lang = "ar-EG";
    rec.continuous = false;
    rec.interimResults = true;
    rec.maxAlternatives = 1;

    let finalText = "";
    nova.recognition = rec;
    nova.isListening = true;
    nova.interimTranscript = "";
    setNovaState("listening");
    startMicAnalyser();

    rec.onresult = (ev) => {
      let interim = "";
      for (let i = ev.resultIndex; i < ev.results.length; i += 1) {
        const transcript = ev.results[i][0] ? ev.results[i][0].transcript : "";
        if (ev.results[i].isFinal) {
          finalText += (finalText ? " " : "") + transcript;
        } else {
          interim += transcript;
        }
      }
      nova.interimTranscript = (finalText + " " + interim).trim();
      updateInterimBar(nova.interimTranscript);
    };

    rec.onerror = (ev) => {
      const errCode = ev && ev.error ? ev.error : "";
      stopListening();
      if (errCode === "not-allowed" || errCode === "service-not-allowed") {
        if (nova.ctx && nova.ctx.toast) {
          nova.ctx.toast("يرجى السماح بصلاحية الميكروفون في المتصفح للتحدث مع NOVA.", "err");
        }
      } else if (errCode === "no-speech") {
        updateInterimBar("لم أسمع صوتًا واضحًا — اضغط الميكروفون وحاول مرة أخرى.");
        setTimeout(() => updateInterimBar(""), 2600);
      }
    };

    rec.onend = () => {
      const captured = (finalText || nova.interimTranscript || "").trim();
      stopListening();
      if (captured && nova.open) {
        sendToNova(captured);
      }
    };

    try {
      rec.start();
    } catch (e) {
      stopListening();
    }
  }

  // ---- إرسال رسالة المستخدم إلى عقل NOVA في الخادم ----
  async function sendToNova(rawText) {
    const text = String(rawText || "").trim();
    if (!text || nova.busySending || !nova.ctx) return;

    stopSpeaking();
    stopListening();
    nova.busySending = true;

    nova.messages.push({ role: "user", content: text });
    renderMessages();
    setNovaState("thinking");

    const historyPayload = nova.messages
      .slice(-8, -1)
      .map((m) => ({ role: m.role, content: String(m.content || "").slice(0, 600) }));

    try {
      const res = await nova.ctx.api("/api/ai/nova/chat", {
        method: "POST",
        body: {
          message: text,
          history: historyPayload,
          last_jobs: nova.lastJobs || [],
        },
      });

      if (Array.isArray(res.jobs) && res.jobs.length) {
        nova.lastJobs = res.jobs;
      }
      if (Array.isArray(res.suggestions) && res.suggestions.length) {
        nova.suggestions = res.suggestions;
      }

      nova.messages.push({
        role: "assistant",
        content: res.reply_text || "تم استلام رسالتك بنجاح.",
        speech: res.speech_text || res.reply_text || "",
        jobs: res.jobs || [],
        official_doc: res.official_doc || null,
        action: res.action || null,
        applied_application: res.applied_application || null,
      });

      renderMessages();
      renderSuggestions();

      const moodAfter = res.mood === "happy" ? "happy" : "idle";
      speakText(res.speech_text || res.reply_text, moodAfter);
    } catch (err) {
      const errMsg = "عذرًا، واجهت مشكلة مؤقتة في الاتصال. حاول مرة أخرى بعد ثوانٍ.";
      nova.messages.push({ role: "assistant", content: errMsg, speech: errMsg });
      renderMessages();
      setNovaState("idle");
      if (nova.ctx && nova.ctx.toast) nova.ctx.toast(err.message || errMsg, "err");
    } finally {
      nova.busySending = false;
    }
  }

  // ---- محرك التحريك الحي 60 FPS (Lip-Sync + Eyelid Blink + Breathing + Mic Waves) ----
  function buildLivingAvatarSvg() {
    return `
      <svg id="nova-living-svg" class="nova-living-svg" viewBox="0 0 1024 1024" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="شخصية نوفا التفاعلية الحية">
        <defs>
          <!-- قناع دائرى ناعم يدمج الحواف السوداء في الاستوديو -->
          <radialGradient id="nova-vignette" cx="50%" cy="46%" r="52%">
            <stop offset="76%" stop-color="#000000" stop-opacity="0"/>
            <stop offset="100%" stop-color="#030916" stop-opacity="0.95"/>
          </radialGradient>

          <!-- تدرج معدني مطابق بدقة لبشرة وجه نوفا حول الفم لإخفاء الابتسامة الثابتة لحظة الكلام فقط -->
          <radialGradient id="nova-mouth-patch-grad" cx="50%" cy="22%" r="68%">
            <stop offset="0%" stop-color="#316796"/>
            <stop offset="48%" stop-color="#245584"/>
            <stop offset="86%" stop-color="#15416E"/>
            <stop offset="100%" stop-color="#113A66" stop-opacity="0"/>
          </radialGradient>

          <!-- تدرج الجفون المعدنية الزرقاء للرمش الطبيعي -->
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

          <!-- وهج الصوت الداخلي الأزرق السماوي داخل الفم أثناء الكلام -->
          <radialGradient id="nova-voice-core" cx="50%" cy="62%" r="58%">
            <stop offset="0%" stop-color="#7DD3FC" stop-opacity="0.92"/>
            <stop offset="45%" stop-color="#0EA5E9" stop-opacity="0.72"/>
            <stop offset="100%" stop-color="#030B1D" stop-opacity="0.96"/>
          </radialGradient>

          <!-- توهج ناعم لحواف الرقعة والهالة -->
          <filter id="nova-soft-feather" x="-25%" y="-25%" width="150%" height="150%">
            <feGaussianBlur stdDeviation="5.5"/>
          </filter>
          <filter id="nova-cyan-glow" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="8" result="b"/>
            <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
          </filter>

          <!-- قصاصات الجفون بدقة داخل تجويف العينين -->
          <clipPath id="nova-clip-eye-l">
            <ellipse cx="357" cy="422" rx="87" ry="91"/>
          </clipPath>
          <clipPath id="nova-clip-eye-r">
            <ellipse cx="629" cy="422" rx="95" ry="91"/>
          </clipPath>
        </defs>

        <!-- مجموعة الرأس والجسم المتحركة (تنفس + إيماءة أثناء الكلام) -->
        <g id="nova-body-rig" style="transform-origin:512px 620px">
          <!-- الصورة الأصلية عالية الدقة لشخصية NOVA -->
          <image href="${AVATAR_SRC}" x="0" y="0" width="1024" height="1024" preserveAspectRatio="xMidYMid slice"/>

          <!-- هالة ضوئية حية فوق قوس الرأس تتفاعل مع الصوت والتفكير -->
          <path id="nova-halo-arc" d="M 206 322 A 318 265 0 0 1 818 322"
                fill="none" stroke="#38BDF8" stroke-width="11" stroke-linecap="round"
                opacity="0.28" filter="url(#nova-cyan-glow)"/>
          <path id="nova-think-arc" d="M 206 322 A 318 265 0 0 1 818 322"
                fill="none" stroke="#7DD3FC" stroke-width="10" stroke-linecap="round"
                stroke-dasharray="140 620" stroke-dashoffset="0"
                opacity="0" filter="url(#nova-cyan-glow)"/>

          <!-- لمعان حي داخل العينين (يتتبع النظرة ويلمع عند الاستماع/التفكير) -->
          <g clip-path="url(#nova-clip-eye-l)">
            <circle id="nova-gaze-l" cx="357" cy="415" r="34" fill="#38BDF8" opacity="0.09" filter="url(#nova-cyan-glow)"/>
            <!-- الجفن العلوي الأيسر (مخفي عندما العين مفتوحة) -->
            <rect id="nova-lid-top-l" x="260" y="324" width="198" height="0" rx="22" fill="url(#nova-lid-grad-l)"/>
            <path id="nova-lid-rim-l" d="M 268 326 Q 357 346 446 326" fill="none" stroke="#38BDF8" stroke-width="4" opacity="0"/>
            <!-- هلال الفرح السفلي للعين اليسرى -->
            <path id="nova-happy-l" d="M 262 522 Q 357 446 452 522 L 452 536 L 262 536 Z" fill="url(#nova-lid-grad-l)" opacity="0"/>
          </g>

          <g clip-path="url(#nova-clip-eye-r)">
            <circle id="nova-gaze-r" cx="629" cy="415" r="36" fill="#38BDF8" opacity="0.09" filter="url(#nova-cyan-glow)"/>
            <!-- الجفن العلوي الأيمن -->
            <rect id="nova-lid-top-r" x="526" y="324" width="212" height="0" rx="22" fill="url(#nova-lid-grad-r)"/>
            <path id="nova-lid-rim-r" d="M 534 326 Q 629 346 724 326" fill="none" stroke="#38BDF8" stroke-width="4" opacity="0"/>
            <!-- هلال الفرح السفلي للعين اليمنى -->
            <path id="nova-happy-r" d="M 526 522 Q 629 446 732 522 L 732 536 L 526 536 Z" fill="url(#nova-lid-grad-r)" opacity="0"/>
          </g>

          <!-- طبقة الفم الناطق المتزامن مع الكلام (تظهر بنعومة لحظة النطق فقط وتختفي تمامًا وقت السكون) -->
          <g id="nova-mouth-layer" opacity="0">
            <!-- رقعة معدنية ناعمة الحواف تغطي الابتسامة الثابتة بدون أي خط فاصل -->
            <ellipse cx="487" cy="548" rx="82" ry="34" fill="url(#nova-mouth-patch-grad)" filter="url(#nova-soft-feather)"/>
            <!-- تجويف الفم المتحرك -->
            <path id="nova-mouth-cavity"
                  d="M 432 544 Q 487 564 542 544 Q 487 570 432 544 Z"
                  fill="#03091B" stroke="#081C38" stroke-width="5" stroke-linejoin="round"/>
            <!-- موجة الصوت السماوية المضيئة داخل الفم أثناء النطق -->
            <ellipse id="nova-mouth-glow" cx="487" cy="552" rx="34" ry="8" fill="url(#nova-voice-core)" opacity="0.78"/>
            <!-- لمعة الشفة السفلية المعدنية المطابقة لإضاءة الوجه -->
            <path id="nova-mouth-lip" d="M 438 558 Q 487 578 536 558" fill="none" stroke="#6CA2C7" stroke-width="4.5" stroke-linecap="round" opacity="0.72"/>
          </g>
        </g>

        <!-- تدرج حواف ناعم للإطار -->
        <rect x="0" y="0" width="1024" height="1024" fill="url(#nova-vignette)" pointer-events="none"/>
      </svg>
    `;
  }

  function startAnimationLoop() {
    stopAnimationLoop();
    nova.startTime = performance.now();
    nova.nextBlinkAt = nova.startTime + 2200 + Math.random() * 2400;
    nova.blinkStart = -1;

    function tick(now) {
      if (!nova.open) return;
      const t = (now - nova.startTime) / 1000;

      // 1) قراءة مستوى الميكروفون الحقيقي إن كان نشطًا
      if (nova.isListening && nova.analyser && nova.analyserData) {
        nova.analyser.getByteFrequencyData(nova.analyserData);
        let sum = 0;
        for (let i = 0; i < nova.analyserData.length; i += 1) sum += nova.analyserData[i];
        const avg = sum / (nova.analyserData.length * 255);
        nova.micLevel += (Math.min(1, avg * 2.8) - nova.micLevel) * 0.28;
      } else if (nova.isListening) {
        // حركة استماع حية لطيفة حتى لو لم تتوفر قناة WebAudio
        nova.micLevel = 0.25 + 0.18 * Math.sin(t * 7.2) * Math.sin(t * 2.9);
      } else {
        nova.micLevel *= 0.85;
      }

      // 2) حركة الرأس والتنفس والإيماءات البشرية
      const bodyRig = document.getElementById("nova-body-rig");
      if (bodyRig) {
        let dy = Math.sin(t * 1.9) * 5.2;
        let rot = Math.sin(t * 0.85) * 0.9;
        let sc = 1.0 + Math.sin(t * 1.9) * 0.006;

        if (nova.state === "speaking") {
          dy += Math.sin(t * 6.4) * 3.8 * nova.speechEnergy;
          rot += Math.sin(t * 2.8) * 1.85;
          sc += 0.012 * nova.speechEnergy;
        } else if (nova.state === "listening") {
          dy -= 5.0;
          rot = -1.6 + Math.sin(t * 2.1) * 0.8;
          sc = 1.028 + nova.micLevel * 0.018;
        } else if (nova.state === "thinking") {
          rot = 2.6 + Math.sin(t * 1.6) * 0.9;
          dy -= 2.5;
        } else if (nova.state === "happy") {
          dy = -Math.abs(Math.sin(t * 5.5)) * 10;
          rot = Math.sin(t * 4.5) * 2.0;
          sc = 1.025;
        }
        bodyRig.style.transform = `translateY(${dy.toFixed(2)}px) rotate(${rot.toFixed(2)}deg) scale(${sc.toFixed(4)})`;
      }

      // 3) رمش العين الطبيعي + هلال السعادة
      let blinkAmt = 0;
      if (nova.blinkStart < 0 && now >= nova.nextBlinkAt) {
        nova.blinkStart = now;
      }
      if (nova.blinkStart >= 0) {
        const dt = now - nova.blinkStart;
        if (dt < 110) {
          blinkAmt = dt / 110;
        } else if (dt < 155) {
          blinkAmt = 1;
        } else if (dt < 285) {
          blinkAmt = 1 - (dt - 155) / 130;
        } else {
          blinkAmt = 0;
          nova.blinkStart = -1;
          // أحيانًا رمشة مزدوجة طبيعية
          const doubleBlink = Math.random() < 0.16;
          nova.nextBlinkAt = now + (doubleBlink ? 260 : 2800 + Math.random() * 3200);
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

      // 4) حركة لمعان النظرة داخل العينين
      if (nova.state === "thinking") {
        nova.targetGazeX = 18 * Math.sin(t * 2.1);
        nova.targetGazeY = -18;
      } else if (nova.state === "listening") {
        nova.targetGazeX = 0;
        nova.targetGazeY = 4;
      }
      nova.gazeX += (nova.targetGazeX - nova.gazeX) * 0.1;
      nova.gazeY += (nova.targetGazeY - nova.gazeY) * 0.1;
      const gL = document.getElementById("nova-gaze-l");
      const gR = document.getElementById("nova-gaze-r");
      if (gL && gR) {
        const gOp = nova.state === "listening" ? (0.22 + nova.micLevel * 0.25) : (nova.state === "speaking" ? 0.18 : 0.1);
        gL.setAttribute("cx", (357 + nova.gazeX).toFixed(1));
        gL.setAttribute("cy", (415 + nova.gazeY).toFixed(1));
        gL.setAttribute("opacity", gOp.toFixed(2));
        gR.setAttribute("cx", (629 + nova.gazeX).toFixed(1));
        gR.setAttribute("cy", (415 + nova.gazeY).toFixed(1));
        gR.setAttribute("opacity", gOp.toFixed(2));
      }

      // 5) تحريك الفم المتزامن مع الكلام (6-Viseme Dynamic Lip-Sync)
      if (nova.isSpeaking && nova.state === "speaking") {
        const pulseBoost = now < nova.wordPulseUntil ? 0.42 : 0.0;
        const syllableWave =
          0.36 +
          0.32 * Math.sin(t * 14.5) +
          0.22 * Math.sin(t * 23.1 + 1.1) +
          0.14 * Math.cos(t * 9.3);
        nova.speechTarget = Math.max(0.08, Math.min(1.0, syllableWave + pulseBoost));
        nova.mouthOpacity += (1.0 - nova.mouthOpacity) * 0.28;
      } else {
        nova.speechTarget = 0;
        nova.mouthOpacity += (0.0 - nova.mouthOpacity) * 0.22;
      }
      nova.speechEnergy += (nova.speechTarget - nova.speechEnergy) * 0.34;

      const mouthLayer = document.getElementById("nova-mouth-layer");
      const mouthCav = document.getElementById("nova-mouth-cavity");
      const mouthGlow = document.getElementById("nova-mouth-glow");
      const mouthLip = document.getElementById("nova-mouth-lip");
      if (mouthLayer && mouthCav && mouthGlow && mouthLip) {
        mouthLayer.setAttribute("opacity", nova.mouthOpacity.toFixed(3));
        if (nova.mouthOpacity > 0.02) {
          const e = nova.speechEnergy;
          // تنويع عرض الفم واستدارته تلقائيًا (أ، إ، أو، م) لإحساس نطق بشري حي
          const roundFactor = 0.5 + 0.5 * Math.sin(t * 8.2 + 0.7);
          const halfW = 46 + (1 - roundFactor) * 18 + e * 6; // 46..70
          const xL = 487 - halfW;
          const xR = 487 + halfW;
          const topY = 537 - e * 4;
          const midTopY = 543 - e * 7;
          const botY = 551 + e * 29;
          mouthCav.setAttribute(
            "d",
            `M ${xL.toFixed(1)} ${topY.toFixed(1)} Q 487 ${midTopY.toFixed(1)} ${xR.toFixed(1)} ${topY.toFixed(1)} Q 487 ${botY.toFixed(1)} ${xL.toFixed(1)} ${topY.toFixed(1)} Z`
          );
          mouthGlow.setAttribute("rx", (halfW * 0.62).toFixed(1));
          mouthGlow.setAttribute("ry", Math.max(2.5, e * 12.5).toFixed(1));
          mouthGlow.setAttribute("cy", (topY + (botY - topY) * 0.44).toFixed(1));
          mouthGlow.setAttribute("opacity", (0.22 + e * 0.72).toFixed(2));
          mouthLip.setAttribute(
            "d",
            `M ${(xL + 8).toFixed(1)} ${(topY + 10).toFixed(1)} Q 487 ${(botY + 5).toFixed(1)} ${(xR - 8).toFixed(1)} ${(topY + 10).toFixed(1)}`
          );
        }
      }

      // 6) هالة قوس الرأس وحلقة التفكير + شريط الموجات الصوتية أسفل NOVA
      const halo = document.getElementById("nova-halo-arc");
      const thinkArc = document.getElementById("nova-think-arc");
      if (halo) {
        let haloOp = 0.24 + 0.12 * Math.sin(t * 2.4);
        let haloW = 10;
        let haloStroke = "#38BDF8";
        if (nova.state === "listening") {
          haloOp = 0.55 + nova.micLevel * 0.45;
          haloW = 12 + nova.micLevel * 10;
          haloStroke = "#38BDF8";
        } else if (nova.state === "speaking") {
          haloOp = 0.42 + nova.speechEnergy * 0.52;
          haloW = 11 + nova.speechEnergy * 8;
        } else if (nova.state === "happy") {
          haloOp = 0.85;
          haloW = 14;
          haloStroke = "#34D399";
        }
        halo.setAttribute("opacity", haloOp.toFixed(2));
        halo.setAttribute("stroke-width", haloW.toFixed(1));
        halo.setAttribute("stroke", haloStroke);
      }
      if (thinkArc) {
        if (nova.state === "thinking") {
          thinkArc.setAttribute("opacity", "0.95");
          thinkArc.setAttribute("stroke-dashoffset", String((-(t * 420) % 760).toFixed(1)));
        } else {
          thinkArc.setAttribute("opacity", "0");
        }
      }

      // تحديث أشرطة الموجات الصوتية الحية (12 بار)
      const bars = document.querySelectorAll("#nova-eq-bars span");
      if (bars.length) {
        const energy =
          nova.state === "speaking" ? nova.speechEnergy
          : nova.state === "listening" ? Math.max(0.22, nova.micLevel)
          : nova.state === "thinking" ? 0.35
          : 0.08;
        bars.forEach((b, i) => {
          const wave = Math.abs(Math.sin(t * (nova.state === "thinking" ? 6 : 11) + i * 0.65));
          const hPx = Math.round(5 + energy * wave * 28);
          b.style.height = hPx + "px";
        });
      }

      // تحديث الحلقة الخارجية المتفاعلة مع الصوت حول دائرة NOVA
      const ring = document.getElementById("nova-audio-ring");
      if (ring) {
        const ringScale =
          nova.state === "listening" ? (1.02 + nova.micLevel * 0.14)
          : nova.state === "speaking" ? (1.01 + nova.speechEnergy * 0.1)
          : 1.0;
        ring.style.transform = `scale(${ringScale.toFixed(3)})`;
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

  // ---- عرض المحادثة وكروت الوظائف والإجراءات الحقيقية ----
  function renderMessages() {
    const box = document.getElementById("nova-messages");
    if (!box) return;

    box.innerHTML = nova.messages.map((m, mIdx) => {
      const isUser = m.role === "user";
      let extras = "";

      // كروت الوظائف الحقيقية التي وجدها نوفا
      if (Array.isArray(m.jobs) && m.jobs.length) {
        extras += `
          <div class="nova-jobs-list">
            ${m.jobs.map((j, jIdx) => `
              <div class="nova-job-card">
                <div class="nova-job-top">
                  <span class="nova-job-rank">#${j.rank || (jIdx + 1)}</span>
                  <div style="min-width:0;flex:1">
                    <b>${escHtml(j.title)}</b>
                    <div class="nova-job-sub">${escHtml(j.company_name)} · ${escHtml(j.work_mode_label || j.city || "")}</div>
                  </div>
                  ${j.is_pwd_friendly ? '<span class="nova-tag-pwd">ذوي الهمم</span>' : ""}
                </div>
                ${j.salary_range ? `<div class="nova-job-sal">${escHtml(j.salary_range)}</div>` : ""}
                <div class="nova-job-btns">
                  ${j.already_applied
                    ? `<span class="nova-applied-pill">${ico("check", 13)} تم التقديم بالفعل</span>`
                    : (j.is_external && safeExternalUrl(j.apply_url)
                      ? `<a class="nova-mini-btn primary" href="${escHtml(safeExternalUrl(j.apply_url))}" target="_blank" rel="noopener">${ico("external", 13)} تقديم مباشر</a>`
                      : `<button type="button" class="nova-mini-btn primary" data-nova-act="quick-apply" data-job-rank="${jIdx}">${ico("check", 13)} تقديم فوري الآن</button>`)
                  }
                  <button type="button" class="nova-mini-btn" data-nova-act="open-course" data-title="${escHtml(j.title)}" data-career="${escHtml(j.career_id || "frontend")}">
                    ${ico("play", 13)} كورس تأهيلي
                  </button>
                  <button type="button" class="nova-mini-btn" data-nova-act="open-exam" data-title="${escHtml(j.title)}" data-career="${escHtml(j.career_id || "frontend")}">
                    ${ico("award", 13)} اختبار AI
                  </button>
                </div>
              </div>`).join("")}
          </div>`;
      }

      // بطاقة الأوراق الرسمية المصرية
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

      // زر إجراء مباشر (فتح كورس / اختبار / CV / لوحة التحكم / تسجيل الدخول)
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
                      data-query="${escHtml(a.query || "")}">
                ${ico("sparkles", 13)} ${escHtml(a.label || "تنفيذ الآن")}
              </button>
            </div>`;
        }
      }

      return `
        <div class="nova-msg ${isUser ? "is-user" : "is-bot"}">
          ${!isUser ? `<img class="nova-msg-ico" src="${AVATAR_SRC}" alt="NOVA" />` : ""}
          <div class="nova-msg-bubble">
            <div class="nova-msg-meta">
              <b>${isUser ? "أنت" : "NOVA · Easy Way"}</b>
              ${!isUser && m.speech ? `<button type="button" class="nova-replay-btn" data-nova-act="replay" data-msg-idx="${mIdx}" title="إعادة قراءة الرسالة صوتيًا">${ico("volOn", 12)}</button>` : ""}
            </div>
            <div class="nova-msg-text">${escHtml(m.content).replace(/\n/g, "<br/>")}</div>
            ${extras}
          </div>
        </div>`;
    }).join("");

    const lastEl = box.lastElementChild;
    if (lastEl && lastEl.classList.contains("is-bot") && lastEl.querySelector(".nova-job-card")) {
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

  // ---- فتح نافذة NOVA Living Studio ----
  function openNovaModal(ctx) {
    nova.ctx = ctx || nova.ctx;
    if (nova.open) return;
    nova.open = true;

    const existing = document.getElementById("nova-studio-backdrop");
    if (existing) existing.remove();

    const profile = nova.ctx && nova.ctx.getProfile ? nova.ctx.getProfile() : null;
    const fname = firstNameOf(profile);
    const greetingText = fname
      ? `أهلاً يا ${fname}! أنا نوفا (NOVA)، مسؤول التوظيف الذكي من فريق Easy Way. قولي أقدر أساعدك إزاي النهارده؟`
      : `أهلاً بيك! أنا نوفا (NOVA)، مسؤول التوظيف الذكي من فريق Easy Way. قولي أقدر أساعدك إزاي النهارده؟`;

    if (!nova.messages.length) {
      nova.messages.push({
        role: "assistant",
        content: greetingText + "\nتقدر تتكلم معايا بالصوت أو تكتبلي — أقدر أدورلك على وظائف حقيقية، أقدّم لك عليها فورًا، أعملك كورس تأهيلي، أو أشرحلك الأوراق الرسمية.",
        speech: greetingText,
      });
    }

    const host = document.createElement("div");
    host.id = "nova-studio-backdrop";
    host.className = "nova-backdrop no-print";
    host.setAttribute("role", "dialog");
    host.setAttribute("aria-modal", "true");
    host.setAttribute("aria-label", "محادثة صوتية مع نوفا مسؤول التوظيف الذكي");
    host.innerHTML = `
      <div class="nova-studio-modal">
        <!-- الشريط العلوي لاستوديو NOVA -->
        <header class="nova-studio-head">
          <div class="nova-brand-row">
            <span class="nova-online-pulse"></span>
            <div>
              <b class="nova-brand-title">NOVA — مسؤول التوظيف الذكي</b>
              <span class="nova-brand-sub">مساعدك الصوتي الحي للفرص المهنية · Easy Way Development Team</span>
            </div>
          </div>

          <div class="nova-head-controls">
            <button type="button" class="nova-ctrl-btn ${nova.handsFree ? "is-on" : ""}" id="nova-btn-handsfree" data-nova-act="toggle-handsfree"
                    title="وضع المكفوفين: يفتح الميكروفون تلقائيًا بعد انتهاء نوفا من الكلام لمحادثة متواصلة بدون لمس">
              ${ico("accessibility", 15)} <span>وضع المكفوفين</span>
            </button>
            <button type="button" class="nova-ctrl-btn" id="nova-btn-gender" data-nova-act="toggle-gender" title="تبديل نبرة صوت نوفا">
              ${ico("user", 15)} <span>${nova.voiceGender === "female" ? "صوت نسائي" : "صوت رجالي"}</span>
            </button>
            <button type="button" class="nova-ctrl-btn ${nova.muted ? "is-muted" : ""}" id="nova-btn-mute" data-nova-act="toggle-mute" title="كتم أو تشغيل الصوت">
              ${ico(nova.muted ? "volOff" : "volOn", 15)}
            </button>
            <button type="button" class="nova-ctrl-btn" data-nova-act="reset-chat" title="محادثة جديدة">
              ${ico("refresh", 14)}
            </button>
            <button type="button" class="nova-close-btn" data-nova-act="close" aria-label="إغلاق نافذة نوفا">
              ${ico("close", 18)}
            </button>
          </div>
        </header>

        <!-- جسم الاستوديو: يمين شخصية NOVA الحية، يسار المحادثة والنتائج الحقيقية -->
        <div class="nova-studio-body">
          <!-- مسرح الشخصية الحية -->
          <section class="nova-stage-pane" id="nova-stage-box" data-state="idle">
            <div class="nova-avatar-orbit">
              <div class="nova-audio-ring" id="nova-audio-ring"></div>
              <div class="nova-avatar-frame" id="nova-avatar-frame">
                ${buildLivingAvatarSvg()}
              </div>
            </div>

            <div class="nova-identity-plate">
              <div class="nova-name-badge">
                <span dir="ltr">NOVA</span>
                <span class="nova-team-pill">Easy Way AI</span>
              </div>
              <div class="nova-live-status" id="nova-live-status" data-state="idle" aria-live="polite">مستعد للاستماع إليك</div>
            </div>

            <!-- موجات الصوت الحية -->
            <div class="nova-eq-bars" id="nova-eq-bars" aria-hidden="true">
              <span></span><span></span><span></span><span></span><span></span><span></span>
              <span></span><span></span><span></span><span></span><span></span><span></span>
            </div>

            <!-- زر الميكروفون الرئيسي الضخم -->
            <div class="nova-mic-dock">
              <button type="button" class="nova-mic-btn" id="nova-mic-btn" data-nova-act="toggle-mic"
                      aria-label="اضغط للتحدث مع نوفا بالصوت" aria-pressed="false">
                ${ico("mic", 24)}
                <span>اضغط وتكلّم مع نوفا</span>
              </button>
              <div class="nova-hotkey-hint">اختصار سريع للمكفوفين: اضغط <kbd>Space</kbd> للتحدث · <kbd>Alt+V</kbd> لفتح نوفا</div>
            </div>
          </section>

          <!-- لوحة المحادثة الحية والكروت التفاعلية -->
          <section class="nova-chat-pane">
            <div class="nova-messages" id="nova-messages" aria-live="polite"></div>
            <div class="nova-interim-bar" id="nova-interim-bar" hidden></div>

            <div class="nova-sugs" id="nova-sugs"></div>

            <form class="nova-input-row" id="nova-chat-form">
              <input type="text" id="nova-text-input" autocomplete="off"
                     placeholder="تكلّم بالمايك أو اكتب لنوفا… مثل: وظائف ذوي الهمم، أو قدّم لي على الأولى" />
              <button type="submit" class="nova-send-btn" aria-label="إرسال رسالة لنوفا">
                ${ico("send", 17)}
              </button>
            </form>
          </section>
        </div>
      </div>
    `;

    document.body.appendChild(host);
    document.body.classList.add("nova-open");

    renderMessages();
    renderSuggestions();
    startAnimationLoop();

    // تتبع خفيف لحركة الماوس بعيون NOVA لإحساس حي إضافي
    host.addEventListener("mousemove", (e) => {
      const frame = document.getElementById("nova-avatar-frame");
      if (!frame || nova.state === "thinking") return;
      const r = frame.getBoundingClientRect();
      const nx = ((e.clientX - (r.left + r.width / 2)) / Math.max(180, window.innerWidth / 2));
      const ny = ((e.clientY - (r.top + r.height / 2)) / Math.max(180, window.innerHeight / 2));
      nova.targetGazeX = Math.max(-16, Math.min(16, nx * 16));
      nova.targetGazeY = Math.max(-14, Math.min(14, ny * 14));
    });

    // إغلاق عند الضغط على الخلفية
    host.addEventListener("click", (e) => {
      if (e.target === host) closeNovaModal();
    });

    // معالجة كل أزرار NOVA
    host.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-nova-act]");
      if (!btn) return;
      const act = btn.getAttribute("data-nova-act");

      if (act === "close") {
        closeNovaModal();
      } else if (act === "toggle-mic") {
        startListening();
      } else if (act === "toggle-mute") {
        nova.muted = !nova.muted;
        try { localStorage.setItem(MUTE_KEY, nova.muted ? "1" : "0"); } catch (err) {}
        if (nova.muted) stopSpeaking();
        btn.classList.toggle("is-muted", nova.muted);
        btn.innerHTML = ico(nova.muted ? "volOff" : "volOn", 15);
      } else if (act === "toggle-gender") {
        nova.voiceGender = nova.voiceGender === "female" ? "male" : "female";
        try { localStorage.setItem(VOICE_PREF_KEY, nova.voiceGender); } catch (err) {}
        btn.innerHTML = `${ico("user", 15)} <span>${nova.voiceGender === "female" ? "صوت نسائي" : "صوت رجالي"}</span>`;
        speakText(nova.voiceGender === "female" ? "تم التبديل للصوت النسائي، كيف أساعدك الآن؟" : "تم التبديل للصوت الرجالي، قولي أقدر أساعدك إزاي؟");
      } else if (act === "toggle-handsfree") {
        nova.handsFree = !nova.handsFree;
        try { localStorage.setItem(HANDSFREE_KEY, nova.handsFree ? "1" : "0"); } catch (err) {}
        btn.classList.toggle("is-on", nova.handsFree);
        speakText(
          nova.handsFree
            ? "تم تفعيل وضع المكفوفين والمحادثة الصوتية المتواصلة. سأستمع إليك تلقائيًا بعد كل إجابة!"
            : "تم إيقاف الاستماع التلقائي المتواصل."
        );
      } else if (act === "reset-chat") {
        stopSpeaking();
        stopListening();
        nova.messages = [{
          role: "assistant",
          content: greetingText,
          speech: greetingText,
        }];
        nova.lastJobs = [];
        nova.suggestions = ["وظائف ذوي الهمم", "شغل أونلاين", "وظائف Frontend", "ورق كعب العمل"];
        renderMessages();
        renderSuggestions();
        speakText(greetingText, "happy");
      } else if (act === "pick-sug") {
        const txt = btn.getAttribute("data-text");
        if (txt) sendToNova(txt);
      } else if (act === "replay") {
        const mIdx = Number(btn.getAttribute("data-msg-idx"));
        const msg = nova.messages[mIdx];
        if (msg && (msg.speech || msg.content)) speakText(msg.speech || msg.content);
      } else if (act === "quick-apply") {
        const rankIdx = Number(btn.getAttribute("data-job-rank"));
        const ordNames = ["الأولى", "الثانية", "الثالثة", "الرابعة"];
        sendToNova("قدّم لي على الوظيفة " + (ordNames[rankIdx] || "الأولى"));
      } else if (act === "open-course" || act === "open-exam" || act === "exec-action") {
        const type = act === "open-course" ? "open_course"
          : act === "open-exam" ? "open_exam"
          : btn.getAttribute("data-act-type");
        const payload = {
          type: type,
          job_title: btn.getAttribute("data-title") || "",
          career_id: btn.getAttribute("data-career") || "frontend",
          query: btn.getAttribute("data-query") || "",
        };
        closeNovaModal();
        if (nova.ctx && nova.ctx.navigateAction) {
          nova.ctx.navigateAction(payload);
        }
      }
    });

    // إرسال بالكتابة الاحتياطية
    const form = document.getElementById("nova-chat-form");
    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const inp = document.getElementById("nova-text-input");
        if (!inp) return;
        const val = inp.value.trim();
        if (!val) return;
        inp.value = "";
        sendToNova(val);
      });
    }

    // الترحيب الصوتي الفوري باسم المستخدم فور فتح NOVA!
    setTimeout(() => {
      if (nova.open) {
        speakText(greetingText, "happy");
      }
    }, 240);
  }

  function closeNovaModal() {
    if (!nova.open) return;
    nova.open = false;
    clearTimeout(nova.happyTimer);
    stopSpeaking();
    stopListening();
    stopAnimationLoop();
    const el = document.getElementById("nova-studio-backdrop");
    if (el) el.remove();
    document.body.classList.remove("nova-open");
  }

  // اختصارات الكيبورد العالمية للمكفوفين (Alt+V لفتح NOVA، Space للتحدث، Escape للإغلاق)
  document.addEventListener("keydown", (e) => {
    if (e.altKey && (e.key === "v" || e.key === "V" || e.key === "ر")) {
      e.preventDefault();
      if (nova.open) {
        startListening();
      } else if (window.RuleBridgeNova && window.RuleBridgeNova._defaultCtx) {
        openNovaModal(window.RuleBridgeNova._defaultCtx);
      }
      return;
    }
    if (!nova.open) return;
    if (e.key === "Escape") {
      e.preventDefault();
      closeNovaModal();
      return;
    }
    if (e.code === "Space") {
      const tag = (document.activeElement && document.activeElement.tagName || "").toLowerCase();
      if (tag !== "input" && tag !== "textarea") {
        e.preventDefault();
        startListening();
      }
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
    isOpen: function () {
      return nova.open;
    },
  };
})();
