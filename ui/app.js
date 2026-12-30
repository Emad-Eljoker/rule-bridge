/* ==========================================================================
   RULE BRIDGE 4.1 B2B + B2C + Hybrid AI & Deep Egyptian RAG
   منصة التوظيف والتأهيل الذكي + دليل الأوراق الرسمية في مصر + المستشار الذكي AI
   - واجهة عربية RTL احترافية بدون أي إيموجي (أيقونات SVG فقط)
   - محرك ذكاء اصطناعي هجين (Gemini / Groq / OpenAI / Ollama / RAG مصري مدمج)
   - مصادقة Bearer Token + لوحة تحكم تنفيذية + جرس إشعارات حي + مفضلة
   - دليل الأوراق الرسمية بالعامية المصرية + تحقق حي من المصدر عبر Python
   - جسر مسوغات التعيين الـ 8 بين الباحث وملف الوظيفة ولوحة الـ HR
   - بوابة الشركات الموثّقة + تصنيف المرشحين ATS + أسئلة مخصصة + تصدير Excel CSV
   ========================================================================== */

(function () {
  "use strict";

  const API_KEY = "rulebridge_api_base";
  const AUTH_TOKEN_KEY = "rulebridge_auth_token";
  const PROFILE_ID_KEY = "rulebridge_profile_id";
  const PROFILE_CACHE_KEY = "rulebridge_profile_cache_v1";
  const SKILL_DONE_KEY = "rulebridge_skill_progress";
  const DOC_CHECKS_KEY = "rulebridge_doc_checks";
  const AI_CHAT_STORAGE_KEY = "rulebridge_ai_chat_v41";
  const WORKSPACE_STATE_KEY = "rulebridge_workspace_v501";
  const THEME_MODE_KEY = "rulebridge_theme_mode";
  const A11Y_FONT_KEY = "rulebridge_a11y_font";
  const A11Y_CONTRAST_KEY = "rulebridge_a11y_contrast";

  // مخزن SWR السريع في الذاكرة للطلبات المتكررة (90 ثانية TTL) لتصفح فوري دون إعادة تحميل
  const rbApiCache = new Map();
  let rbProgressTimer = null;

  function loadWorkspaceState() {
    const defaults = {
      seekerIntent: "jobs",
      lastJobQuery: "",
      lastRemoteOnly: false,
      lastLiveSearch: null,
      lastCourseQuery: "",
      lastCourseLevel: "beginner",
      lastCoursePlaylist: null,
      activeCourseModIdx: 0,
      activeCourseVidIdx: 0,
      activeAiExam: null,
      recruiterIntent: "applicants",
      lastTalentQuery: "",
      lastTalentVerifiedOnly: false,
      lastTalentRes: null,
      liveJobsIndex: {},
    };
    try {
      const raw = sessionStorage.getItem(WORKSPACE_STATE_KEY);
      if (!raw) return defaults;
      const parsed = JSON.parse(raw);
      return Object.assign(defaults, parsed && typeof parsed === "object" ? parsed : {});
    } catch (e) {
      return defaults;
    }
  }

  function saveWorkspaceState() {
    try {
      const snap = Object.assign({}, state.ws);
      // نحتفظ فقط بأحدث 20 وظيفة في الفهرس لتقليل حجم التخزين
      const idxMap = {};
      if (snap.lastLiveSearch && Array.isArray(snap.lastLiveSearch.jobs)) {
        snap.lastLiveSearch.jobs.slice(0, 20).forEach((j) => { idxMap[j.id] = j; });
      }
      snap.liveJobsIndex = idxMap;
      sessionStorage.setItem(WORKSPACE_STATE_KEY, JSON.stringify(snap));
    } catch (e) {}
  }

  const DEMO_SEEKER = { email: "seeker@rulebridge.eg", password: "Seeker@123" };
  const DEMO_RECRUITER = { email: "hr@paymob-demo.eg", password: "Recruiter@123" };

  function isLocalHostName(host) {
    return !host || host === "127.0.0.1" || host === "localhost" || host === "::1";
  }

  function defaultApiBase() {
    if (location.protocol === "file:") return "http://127.0.0.1:8000";
    // وضع التطوير المحلي بسيرفرين منفصلين (UI على 8501/8510 وAPI على 8000)
    if (location.port === "8501" || location.port === "8510") {
      return location.protocol + "//" + (location.hostname || "127.0.0.1") + ":8000";
    }
    // وضع النشر الموحّد على بورت واحد أو دومين حقيقي (Render / Railway / VPS / uvicorn 8000)
    return location.origin;
  }

  function resolveApiBase() {
    try {
      const qApi = new URLSearchParams(location.search).get("api_base");
      if (qApi && /^https?:\/\/[^/\s]+$/i.test(qApi.trim())) {
        const clean = qApi.trim().replace(/\/+$/, "");
        localStorage.setItem(API_KEY, clean);
        return clean;
      }
    } catch (e) {}
    const saved = (localStorage.getItem(API_KEY) || "").trim().replace(/\/+$/, "");
    // لو المنصة مرفوعة على دومين حقيقي، نتجاهل أي عنوان 127.0.0.1 قديم محفوظ في المتصفح
    if (saved && !isLocalHostName(location.hostname) && /^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/i.test(saved)) {
      localStorage.removeItem(API_KEY);
      return defaultApiBase().replace(/\/+$/, "");
    }
    return (saved || defaultApiBase()).replace(/\/+$/, "");
  }

  let API_BASE = resolveApiBase();

  const state = {
    token: localStorage.getItem(AUTH_TOKEN_KEY) || "",
    profile: null,
    authRequired: true,
    unreadNotifications: 0,
    notifications: [],
    notifOpen: false,
    courseProgressMap: {},
    careersMeta: null,
    careersList: [],
    guideDomains: null,
    activeStudio: null,
    activeExam: null,
    activeCv: null,
    activeSmartGuide: null,
    activeServiceDetail: null,
    recruiterJobsCache: {},
    recruiterCompany: null,
    activeCustomQJobId: "",
    aiStatus: null,
    aiMode: "auto",
    aiChat: [],
    aiBusy: false,
    aiCardsCache: {},
    aiLastAutoQuery: "",
    ws: loadWorkspaceState(),
    dashboardData: null,
    recruiterCandsCache: null,
  };

  // ---------------------------------------------------------------- أيقونات SVG نظيفة

  const SVG_PATHS = {
    "layout-dashboard": '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
    "briefcase": '<rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>',
    "play-circle": '<circle cx="12" cy="12" r="10"/><polygon points="10 8 16 12 10 16 10 8"/>',
    "award": '<circle cx="12" cy="8" r="7"/><polyline points="8.21 13.89 7 23 12 20 17 23 15.79 13.88"/>',
    "graduation-cap": '<path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/>',
    "file-text": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/>',
    "building": '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4"/><path d="M8 6h.01M16 6h.01M12 6h.01M12 10h.01M12 14h.01M16 10h.01M16 14h.01M8 10h.01M8 14h.01"/>',
    "user": '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    "users": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "search": '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    "map-pin": '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>',
    "globe": '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
    "wifi": '<path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M1.42 9a16 16 0 0 1 21.16 0"/><path d="M8.53 16.11a6 6 0 0 1 6.95 0"/><line x1="12" y1="20" x2="12.01" y2="20"/>',
    "heart": '<path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>',
    "bookmark": '<path d="m19 21-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>',
    "bell": '<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/>',
    "eye": '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/>',
    "log-in": '<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><polyline points="10 17 15 12 10 7"/><line x1="15" y1="12" x2="3" y2="12"/>',
    "log-out": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
    "lock": '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "edit": '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    "archive": '<polyline points="21 8 21 21 3 21 3 8"/><rect x="1" y="3" width="22" height="5"/><line x1="10" y1="12" x2="14" y2="12"/>',
    "trending-up": '<polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/>',
    "check": '<polyline points="20 6 9 17 4 12"/>',
    "check-circle": '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
    "x": '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    "x-circle": '<circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/>',
    "plus": '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "external-link": '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
    "qr": '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><path d="M14 14h3v3h-3zM18 18h3v3h-3zM14 20h2M20 14h1"/>',
    "printer": '<polyline points="6 9 6 2 18 2 18 9"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
    "copy": '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "send": '<line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/>',
    "sliders": '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
    "sparkles": '<path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z"/>',
    "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    "layout": '<rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="9" y1="21" x2="9" y2="9"/>',
    "server": '<rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><line x1="6" y1="6" x2="6.01" y2="6"/><line x1="6" y1="18" x2="6.01" y2="18"/>',
    "smartphone": '<rect x="5" y="2" width="14" height="20" rx="2"/><line x1="12" y1="18" x2="12.01" y2="18"/>',
    "cpu": '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/>',
    "chip": '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/>',
    "bar-chart": '<line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "palette": '<circle cx="13.5" cy="6.5" r=".5" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".5" fill="currentColor"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.93 0 1.65-.75 1.65-1.69 0-.44-.18-.83-.44-1.12a1.64 1.64 0 0 1 1.23-2.79h2c3.05 0 5.56-2.5 5.56-5.55C21.97 6.01 17.46 2 12 2z"/>',
    "cloud": '<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/>',
    "megaphone": '<path d="m3 11 18-5v12L3 14v-3z"/><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    "book-open": '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
    "refresh": '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    "target": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    "calculator": '<rect x="4" y="2" width="16" height="20" rx="2"/><line x1="8" y1="6" x2="16" y2="6"/><line x1="8" y1="10" x2="8" y2="10.01"/><line x1="12" y1="10" x2="12" y2="10.01"/><line x1="16" y1="10" x2="16" y2="10.01"/><line x1="8" y1="14" x2="8" y2="14.01"/><line x1="12" y1="14" x2="12" y2="14.01"/><line x1="16" y1="14" x2="16" y2="14.01"/><line x1="8" y1="18" x2="16" y2="18"/>',
    "headphones": '<path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/>',
    "pen-tool": '<path d="m12 19 7-7 3 3-7 7-3-3z"/><path d="m18 13-1.5-7.5L2 2l3.5 14.5L13 18l5-5z"/><path d="m2 2 7.586 7.586"/><circle cx="11" cy="11" r="2"/>',
    "landmark": '<line x1="3" y1="22" x2="21" y2="22"/><line x1="6" y1="18" x2="6" y2="11"/><line x1="10" y1="18" x2="10" y2="11"/><line x1="14" y1="18" x2="14" y2="11"/><line x1="18" y1="18" x2="18" y2="11"/><polygon points="12 2 20 7 4 7"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    "phone": '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>',
    "shield-check": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    "heart-pulse": '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/><path d="M3.22 12H9.5l.5-1 2 4.5 2-7 1.5 3.5h5.27"/>',
    "wallet": '<path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"/><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"/><path d="M18 12a2 2 0 0 0 0 4h4v-4Z"/>',
    "alert-triangle": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    "trash": '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "help-circle": '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    "clipboard-check": '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="m9 14 2 2 4-4"/>',
    "key": '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>',
    "zap": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    "info": '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>',
    "mail": '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
    "moon": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    "menu": '<line x1="4" y1="6" x2="20" y2="6"/><line x1="4" y1="12" x2="20" y2="12"/><line x1="4" y1="18" x2="20" y2="18"/>',
    "panel-right": '<rect x="3" y="3" width="18" height="18" rx="2"/><line x1="15" y1="3" x2="15" y2="21"/>',
    "camera": '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/>',
    "mic": '<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/>',
  };

  function svgIcon(name, size) {
    const px = size || 17;
    const body = SVG_PATHS[name] || SVG_PATHS["briefcase"];
    return `<svg class="svg-ico" width="${px}" height="${px}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
  }

  // ---------------------------------------------------------------- أدوات مساعدة

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  function esc(val) {
    return String(val === null || val === undefined ? "" : val).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  }

  function formatOptionHtml(text) {
    const raw = String(text === null || text === undefined ? "" : text).trim();
    if (/^[A-Za-z0-9<>/{}()[\].,:;'"=+\-_#!@%*&|\s]+$/.test(raw) && /[A-Za-z<>]/.test(raw)) {
      return `<span dir="ltr" class="code-ltr">${esc(raw)}</span>`;
    }
    return esc(raw);
  }

  function safeUrl(url) {
    const raw = String(url || "").trim();
    return /^https?:\/\//i.test(raw) ? raw : "";
  }

  function safeInternalLink(link) {
    const raw = String(link || "").trim();
    return raw.startsWith("#/") ? raw : "#/dashboard";
  }

  function toast(msg, kind) {
    const wrap = $("#toast-wrap");
    if (!wrap) return;
    const node = document.createElement("div");
    node.className = "toast " + (kind || "");
    node.textContent = msg;
    wrap.appendChild(node);
    setTimeout(() => node.remove(), 4200);
  }

  // ---- شريط التحميل المتوهّج الأزرق بوميض احترافي (Glowing Blue Shimmer Progress Popout) ----

  function showProgressPopout(title, subtext, pct) {
    const root = $("#rb-progress-root");
    if (!root) return;
    const p = Math.max(8, Math.min(100, Number(pct || 22)));
    let box = $("#rb-progress-popout");
    if (!box) {
      root.innerHTML = `
        <div class="rb-progress-popout" id="rb-progress-popout" role="status">
          <div class="rb-progress-head">
            <span class="rb-progress-beacon" aria-hidden="true"></span>
            <span class="rb-progress-title" id="rb-prog-title"></span>
            <span class="rb-progress-pct" id="rb-prog-pct"></span>
          </div>
          <div class="rb-progress-sub" id="rb-prog-sub"></div>
          <div class="rb-glow-track">
            <div class="rb-glow-fill" id="rb-prog-fill" style="width:${p}%"></div>
          </div>
        </div>`;
      box = $("#rb-progress-popout");
    }
    const tEl = $("#rb-prog-title");
    const sEl = $("#rb-prog-sub");
    const pEl = $("#rb-prog-pct");
    const fEl = $("#rb-prog-fill");
    if (tEl) tEl.textContent = title || "جارٍ المعالجة بالذكاء الاصطناعي…";
    if (sEl) sEl.textContent = subtext || "";
    if (pEl) pEl.textContent = Math.round(p) + "%";
    if (fEl) fEl.style.width = p + "%";
  }

  function startProgressSequence(stages) {
    stopProgressTimer();
    const list = Array.isArray(stages) && stages.length ? stages : [
      { title: "جارٍ التحليل بالذكاء الاصطناعي…", sub: "يرجى الانتظار لحظات", pct: 28 },
    ];
    let idx = 0;
    showProgressPopout(list[0].title, list[0].sub, list[0].pct);
    rbProgressTimer = setInterval(() => {
      idx += 1;
      if (idx < list.length) {
        showProgressPopout(list[idx].title, list[idx].sub, list[idx].pct);
      } else {
        const last = list[list.length - 1];
        showProgressPopout(last.title, last.sub, Math.min(94, (last.pct || 85) + 2));
      }
    }, 1150);
  }

  function stopProgressTimer() {
    if (rbProgressTimer) {
      clearInterval(rbProgressTimer);
      rbProgressTimer = null;
    }
  }

  function hideProgressPopout(doneTitle) {
    stopProgressTimer();
    const root = $("#rb-progress-root");
    if (!root) return;
    if (doneTitle && $("#rb-progress-popout")) {
      showProgressPopout(doneTitle, "اكتملت العملية بنجاح", 100);
      setTimeout(() => {
        if (root) root.innerHTML = "";
      }, 360);
    } else {
      root.innerHTML = "";
    }
  }

  // ---- مكونات التحميل الجزئي (Partial Shimmer Skeletons) ----

  function renderSkeletonCards(count, colsClass) {
    const n = count || 4;
    const cls = colsClass || "jobs-grid";
    let cards = "";
    for (let i = 0; i < n; i += 1) {
      cards += `
        <div class="rb-skel-card" aria-hidden="true">
          <div style="display:flex;gap:12px;align-items:center">
            <div class="rb-skel" style="width:42px;height:42px;border-radius:12px;flex:0 0 42px"></div>
            <div style="flex:1;display:grid;gap:7px">
              <div class="rb-skel rb-skel-line lg"></div>
              <div class="rb-skel rb-skel-line sm"></div>
            </div>
          </div>
          <div class="rb-skel-pills">
            <div class="rb-skel rb-skel-pill"></div>
            <div class="rb-skel rb-skel-pill"></div>
          </div>
          <div class="rb-skel rb-skel-line md"></div>
          <div class="rb-skel rb-skel-line" style="width:72%"></div>
        </div>`;
    }
    return `<div class="${cls}">${cards}</div>`;
  }

  function renderPageSkeleton() {
    return `
      <div class="rb-skel-card" style="margin-bottom:18px;padding:26px" aria-hidden="true">
        <div class="rb-skel rb-skel-line sm" style="height:14px"></div>
        <div class="rb-skel rb-skel-line lg" style="height:26px;width:54%"></div>
        <div class="rb-skel rb-skel-line md"></div>
        <div style="display:grid;grid-template-columns:repeat(2,1fr);gap:12px;margin-top:8px">
          <div class="rb-skel" style="height:72px;border-radius:14px"></div>
          <div class="rb-skel" style="height:72px;border-radius:14px"></div>
        </div>
      </div>
      ${renderSkeletonCards(4, "jobs-grid")}`;
  }

  function fmtDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return esc(iso);
    return d.toLocaleDateString("ar-EG", { year: "numeric", month: "short", day: "numeric" });
  }

  function fmtDateTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return esc(iso);
    return d.toLocaleString("ar-EG", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  function initialsOf(name) {
    const cleaned = String(name || "")
      .replace(/\([^)]*\)/g, " ")
      .replace(/[^\p{L}\p{N}\s]/gu, " ")
      .trim();
    const parts = cleaned.split(/\s+/).filter(Boolean);
    if (!parts.length) return "RB";
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return ((parts[0][0] || "") + (parts[1][0] || "")).toUpperCase();
  }

  function safeAvatarSrc(raw) {
    const val = String(raw || "").trim();
    if (!val) return "";
    if (/^data:image\/(jpeg|jpg|png|webp);base64,/i.test(val) || /^https?:\/\//i.test(val)) {
      return val;
    }
    return "";
  }

  function renderAvatarBadge(fullName, avatarUrl, sizePx, extraClass) {
    const px = Number(sizePx || 32);
    const src = safeAvatarSrc(avatarUrl);
    const fontSize = Math.max(11, Math.round(px * 0.36));
    const cls = "avatar-dot" + (src ? " has-photo" : "") + (extraClass ? " " + extraClass : "");
    const style = `width:${px}px;height:${px}px;flex:0 0 ${px}px;font-size:${fontSize}px`;
    if (src) {
      return `<span class="${cls}" style="${style}"><img src="${esc(src)}" alt="${esc(fullName || "")}" /></span>`;
    }
    return `<span class="${cls}" style="${style}">${esc(initialsOf(fullName))}</span>`;
  }

  function uiOrigin() {
    return location.protocol === "file:" ? "http://127.0.0.1:8501" : location.origin;
  }

  // حفظ حالة تجهيز الأوراق الرسمية محليًا لكل خدمة أو دليل ذكي
  function getDocChecksMap() {
    try { return JSON.parse(localStorage.getItem(DOC_CHECKS_KEY) || "{}"); } catch (e) { return {}; }
  }
  function getDocCheckedSet(scopeKey) {
    const m = getDocChecksMap();
    return new Set(Array.isArray(m[scopeKey]) ? m[scopeKey] : []);
  }
  function saveDocCheckedSet(scopeKey, set) {
    const m = getDocChecksMap();
    m[scopeKey] = Array.from(set);
    try { localStorage.setItem(DOC_CHECKS_KEY, JSON.stringify(m)); } catch (e) {}
  }
  function buildDocsChecklistCopyText(title, docs, checkedSet) {
    const lines = ["قائمة الأوراق المطلوبة — " + title + " (RULE BRIDGE 4.1)", ""];
    (docs || []).forEach((d, idx) => {
      const k = d.key || ("doc_" + idx);
      const mark = checkedSet && checkedSet.has(k) ? "[جاهز]" : "[مطلوب]";
      lines.push((idx + 1) + ". " + mark + " " + d.label);
    });
    return lines.join("\n");
  }
  function copyTextToClipboard(txt, okMsg) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt)
        .then(() => toast(okMsg || "تم النسخ بنجاح!", "ok"))
        .catch(() => toast("تعذر النسخ إلى الحافظة", "err"));
    } else {
      toast("متصفحك لا يدعم النسخ التلقائي", "err");
    }
  }

  // تقدم الكورسات (قاعدة بيانات للمسجّلين + localStorage للزوار)
  function getLocalDoneSkillsMap() {
    try { return JSON.parse(localStorage.getItem(SKILL_DONE_KEY) || "{}"); } catch (e) { return {}; }
  }
  function getDoneSkills(scopeId) {
    if (state.profile && state.token) {
      const list = state.courseProgressMap[scopeId];
      return Array.isArray(list) ? list : [];
    }
    const m = getLocalDoneSkillsMap();
    return Array.isArray(m[scopeId]) ? m[scopeId] : [];
  }
  function toggleLocalDoneSkill(scopeId, skillKey) {
    const m = getLocalDoneSkillsMap();
    const set = new Set(Array.isArray(m[scopeId]) ? m[scopeId] : []);
    if (set.has(skillKey)) set.delete(skillKey);
    else set.add(skillKey);
    m[scopeId] = Array.from(set);
    try { localStorage.setItem(SKILL_DONE_KEY, JSON.stringify(m)); } catch (e) {}
    return set;
  }

  async function syncCourseProgressFromDb() {
    if (!state.token || !state.profile) {
      state.courseProgressMap = {};
      return;
    }
    try {
      const res = await api("/api/courses/progress");
      state.courseProgressMap = (res && res.progress) || {};
    } catch (e) {
      // احتفاظ بالحالة الحالية بصمت عند فشل الشبكة المؤقت
    }
  }

  async function api(path, options) {
    const opts = Object.assign({ headers: {} }, options || {});
    const method = String(opts.method || "GET").toUpperCase();
    opts.headers = Object.assign({}, opts.headers);
    if (state.token && !opts.skipAuth) {
      opts.headers["Authorization"] = "Bearer " + state.token;
    }
    if (opts.body && typeof opts.body !== "string") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    let res;
    try {
      res = await fetch(API_BASE + path, opts);
    } catch (e) {
      throw new Error("تعذر الاتصال بالسيرفر على " + API_BASE + " — تأكد من تشغيل الخادم المحلي.");
    }
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = text; }
    if (!res.ok) {
      if (
        res.status === 404 &&
        (path.startsWith("/api/dashboard") ||
          path.startsWith("/api/auth/") ||
          path.startsWith("/api/notifications") ||
          path.startsWith("/api/companies") ||
          path.startsWith("/api/recruiter/") ||
          path.startsWith("/api/ai/"))
      ) {
        const err = new Error(
          "سيرفر الـ API على " + API_BASE + " يعمل بنسخة قديمة! أغلق نافذة «RULE BRIDGE API» وأعد تشغيل START-RULE-BRIDGE.bat، أو اضغط «تغيير عنوان الـ API»."
        );
        err.status = 404;
        throw err;
      }
      const detail = data && data.detail
        ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail))
        : "حدث خطأ في الطلب (" + res.status + ")";
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    if (method !== "GET" && method !== "HEAD") {
      rbApiCache.clear();
    }
    return data;
  }

  async function apiCached(path, ttlMs) {
    const ttl = Number(ttlMs || 90000);
    const scope = (state.profile && state.profile.id) || (state.token ? state.token.slice(0, 12) : "anon");
    const key = scope + "::" + path;
    const hit = rbApiCache.get(key);
    const now = Date.now();
    if (hit && (now - hit.ts) < ttl) {
      return hit.data;
    }
    const fresh = await api(path);
    rbApiCache.set(key, { ts: now, data: fresh });
    return fresh;
  }

  // ---------------------------------------------------------------- إدارة المصادقة والإشعارات

  function setAuthSession(token, user) {
    rbApiCache.clear();
    state.dashboardData = null;
    state.recruiterCandsCache = null;
    state.token = token || "";
    state.profile = user || null;
    state.unreadNotifications = (user && Number(user.unread_notifications || 0)) || 0;
    if (state.token) {
      localStorage.setItem(AUTH_TOKEN_KEY, state.token);
      if (user && user.id) localStorage.setItem(PROFILE_ID_KEY, user.id);
      if (user) {
        try { localStorage.setItem(PROFILE_CACHE_KEY, JSON.stringify(user)); } catch (e) {}
      }
    }
    renderHeader(activeTabFor(parseHash().name));
  }

  function clearAuthSession() {
    rbApiCache.clear();
    state.dashboardData = null;
    state.recruiterCandsCache = null;
    try { sessionStorage.removeItem(WORKSPACE_STATE_KEY); } catch (e) {}
    state.ws = loadWorkspaceState();
    state.token = "";
    state.profile = null;
    state.unreadNotifications = 0;
    state.notifications = [];
    state.notifOpen = false;
    state.courseProgressMap = {};
    localStorage.removeItem(AUTH_TOKEN_KEY);
    localStorage.removeItem(PROFILE_ID_KEY);
    try { localStorage.removeItem(PROFILE_CACHE_KEY); } catch (e) {}
    const pop = $("#notif-popover");
    if (pop) pop.hidden = true;
    renderHeader(activeTabFor(parseHash().name));
  }

  async function refreshNotifications(openPopover) {
    if (!state.token || !state.profile) return;
    try {
      const data = await api("/api/notifications?limit=20");
      state.unreadNotifications = Number(data.unread_count || 0);
      state.notifications = Array.isArray(data.notifications) ? data.notifications : [];
      renderNotifBell();
      if (openPopover || state.notifOpen) {
        renderNotifPopover();
      }
    } catch (e) {}
  }

  async function loginWithCredentials(email, password, redirectHash) {
    const res = await api("/api/auth/login", {
      method: "POST",
      skipAuth: true,
      body: { email: email.trim(), password: password },
    });
    setAuthSession(res.token, res.user);
    await Promise.all([syncCourseProgressFromDb(), refreshNotifications(false)]);
    toast("أهلًا بعودتك، " + res.user.full_name.split(" ")[0] + "!", "ok");
    const defaultHome = res.user.role === "admin" ? "#/admin" : "#/dashboard";
    const target = (redirectHash && redirectHash.startsWith("#/") && redirectHash !== "#/dashboard")
      ? redirectHash
      : defaultHome;
    if (location.hash === target) {
      render();
    } else {
      location.hash = target;
    }
  }

  // ---------------------------------------------------------------- إتاحة الوصول (ذوي الهمم)

  function applyA11y() {
    const isDark = localStorage.getItem(THEME_MODE_KEY) === "dark";
    const large = localStorage.getItem(A11Y_FONT_KEY) === "1";
    const contrast = localStorage.getItem(A11Y_CONTRAST_KEY) === "1";
    document.documentElement.classList.toggle("theme-dark", isDark && !contrast);
    document.documentElement.classList.toggle("a11y-large", large);
    document.documentElement.classList.toggle("a11y-contrast", contrast);
    const tb = $("#btn-theme-toggle");
    if (tb) {
      tb.classList.toggle("active", isDark);
      tb.innerHTML = isDark
        ? `${svgIcon("sun", 14)}<span>فاتح</span>`
        : `${svgIcon("moon", 14)}<span>داكن</span>`;
    }
    const fb = $("#btn-font-scale");
    const cb = $("#btn-contrast");
    if (fb) fb.classList.toggle("active", large);
    if (cb) cb.classList.toggle("active", contrast);
    if (window.RuleBridgeNova && typeof window.RuleBridgeNova.syncTheme === "function") {
      window.RuleBridgeNova.syncTheme();
    }
  }

  function toggleThemeMode() {
    const next = localStorage.getItem(THEME_MODE_KEY) === "dark" ? "light" : "dark";
    localStorage.setItem(THEME_MODE_KEY, next);
    if (next === "dark") localStorage.setItem(A11Y_CONTRAST_KEY, "0");
    applyA11y();
    toast(next === "dark" ? "تم تفعيل الوضع الداكن (Dark Mode)" : "تم تفعيل الوضع الفاتح (Light Mode)", "ok");
  }

  // ---------------------------------------------------------------- التنقل الموحّد (7 روابط واضحة دون أي قص عند 1280px)

  const NAV = [
    { path: "dashboard", label: "لوحة التحكم", icon: "layout-dashboard" },
    { path: "jobs", label: "الوظائف", icon: "briefcase" },
    { path: "docs", label: "الأوراق الرسمية", icon: "landmark" },
    { path: "learn", label: "الكورسات", icon: "play-circle" },
    { path: "exams", label: "الاختبارات وQR", icon: "award" },
    { path: "cv", label: "الـ CV", icon: "file-text" },
    { path: "recruiter", label: "للشركات", icon: "building" },
    { path: "team", label: "Our Team", icon: "users" },
  ];

  const DOMAIN_DISPLAY_LABELS = {
    education: "التعليم",
    health: "الصحة",
    government: "الحكومة",
    employment: "العمل والتوظيف",
    finance: "البنوك والتمويل",
  };

  function domainDisplayLabel(code, fallback) {
    return DOMAIN_DISPLAY_LABELS[code] || fallback || code;
  }

  function renderNotifBell() {
    const anchor = $("#header-notif-anchor");
    const btn = $("#btn-notif-bell");
    if (!anchor || !btn) return;
    if (!state.profile) {
      anchor.style.display = "none";
      return;
    }
    anchor.style.display = "block";
    const cnt = Number(state.unreadNotifications || 0);
    btn.innerHTML = svgIcon("bell", 18) + (cnt > 0 ? `<span class="notif-badge">${cnt > 99 ? "99+" : cnt}</span>` : "");
    btn.setAttribute("aria-expanded", state.notifOpen ? "true" : "false");
  }

  function notifIconName(kind) {
    if (kind === "interview") return "calendar";
    if (kind === "application_status") return "briefcase";
    if (kind === "new_applicant") return "users";
    if (kind === "certificate") return "award";
    if (kind === "onboarding_ready") return "clipboard-check";
    if (kind === "onboarding_verified") return "shield-check";
    if (kind === "onboarding_pending") return "alert-triangle";
    return "sparkles";
  }

  function renderNotifPopover() {
    const pop = $("#notif-popover");
    if (!pop) return;
    if (!state.notifOpen || !state.profile) {
      pop.hidden = true;
      return;
    }
    pop.hidden = false;
    const list = state.notifications || [];
    const itemsHtml = list.length
      ? list.map((n) => `
          <a class="notif-item ${n.is_read ? "" : "unread"}" href="${esc(safeInternalLink(n.link))}" data-action="notif-nav">
            <span class="ico-badge sm ${n.kind === "interview" || n.kind === "certificate" ? "ok" : (n.kind === "new_applicant" ? "teal" : "")}">
              ${svgIcon(notifIconName(n.kind), 15)}
            </span>
            <div class="notif-item-body">
              <div class="notif-item-title">${esc(n.title)}</div>
              ${n.body ? `<div class="notif-item-text">${esc(n.body)}</div>` : ""}
              <div class="notif-item-time">${fmtDateTime(n.created_at)}</div>
            </div>
            ${!n.is_read ? '<span class="notif-item-dot" aria-label="غير مقروء"></span>' : ""}
          </a>`).join("")
      : '<div class="empty" style="padding:26px 14px"><b>لا توجد إشعارات حتى الآن</b>ستظهر هنا مواعيد المقابلات وتحديثات الطلبات وشهادات الـ QR فورًا.</div>';

    pop.innerHTML = `
      <div class="notif-head">
        <b>الإشعارات ${state.unreadNotifications ? `(${state.unreadNotifications})` : ""}</b>
        ${state.unreadNotifications > 0 ? '<button type="button" class="btn xs soft" data-action="notif-read-all">تحديد الكل كمقروء</button>' : '<span class="small muted">محدّث</span>'}
      </div>
      <div class="notif-list">${itemsHtml}</div>`;
  }

  const SIDEBAR_COLLAPSE_KEY = "rulebridge_sidebar_collapsed";

  const PAGE_TITLES = {
    dashboard: "لوحة القيادة الذكية",
    jobs: "سوق الوظائف الموثّقة",
    job: "تفاصيل الفرصة والتقديم",
    trainings: "التدريبات والمنح المجانية",
    docs: "دليل الأوراق الرسمية في مصر",
    service: "تفاصيل الخدمة الرسمية",
    ai: "المستشار الذكي AI",
    learn: "استوديو الكورسات المدمجة",
    exams: "الاختبارات وشهادات QR",
    "ai-exam": "الاختبار التفاعلي المولّد بالـ AI",
    verify: "التحقق الرسمي من الشهادة (QR)",
    cv: "استوديو السيرة الذاتية (Basic ATS CV)",
    recruiter: "بوابة الشركات ومسؤولي التوظيف",
    companies: "دليل الشركات المصرية الموثّقة",
    company: "ملف الشركة الموثّقة",
    profile: "الملف الشخصي وإعدادات الحساب",
    admin: "مركز الإدارة والصلاحيات",
    team: "فريق التطوير وكروت الهوية (Our Team)",
    auth: "بوابة الدخول والتسجيل",
  };

  function renderHeader(activePath) {
    const routeName = parseHash().name || "dashboard";
    const isLockedGuest = state.authRequired && !state.profile;
    const isAdmin = Boolean(state.profile && state.profile.role === "admin");
    const isRecruiter = Boolean(state.profile && state.profile.role === "recruiter");
    const hideSidebar = routeName === "auth" || (isLockedGuest && routeName !== "team" && routeName !== "verify");

    document.body.classList.toggle("no-sidebar", hideSidebar);
    document.documentElement.classList.remove("sidebar-open");

    // تحديث عنوان المسار (Breadcrumb) وأيقونات أزرار القائمة الجانبية
    const bcTitle = $("#topbar-page-title");
    if (bcTitle) bcTitle.textContent = PAGE_TITLES[routeName] || PAGE_TITLES[activePath] || "لوحة القيادة";
    const mobBtn = $("#btn-mobile-sidebar");
    if (mobBtn) mobBtn.innerHTML = svgIcon("menu", 19);
    const colBtn = $("#btn-sidebar-collapse");
    if (colBtn) colBtn.innerHTML = svgIcon("panel-right", 16);

    // بناء القائمة الجانبية المؤسسية (Enterprise Grouped Sidebar)
    const sideNav = $("#sidebar-nav");
    if (sideNav) {
      if (isLockedGuest) {
        sideNav.innerHTML = `
          <div class="ent-nav-group">
            <div class="ent-nav-group-label">الوصول العام</div>
            <a href="#/auth" class="ent-nav-link ${routeName === "auth" ? "active" : ""}" title="بوابة الدخول والتسجيل">
              ${svgIcon("lock", 17)}<span>بوابة الدخول والتسجيل</span>
            </a>
            <a href="#/team" class="ent-nav-link ${activePath === "team" ? "active" : ""}" title="Our Team">
              ${svgIcon("users", 17)}<span>فريق التطوير (Our Team)</span>
            </a>
          </div>`;
      } else {
        const groups = [
          {
            label: "مساحة العمل الرئيسية",
            items: [
              { path: "dashboard", label: "لوحة القيادة الذكية", icon: "layout-dashboard" },
              { path: "jobs", label: "سوق الوظائف الموثّقة", icon: "briefcase" },
              { path: "docs", label: "دليل الأوراق الرسمية", icon: "landmark" },
              { path: "ai", label: "المستشار الذكي AI", icon: "sparkles", badge: "AI" },
              { action: "open-nova", label: "محادثة NOVA الصوتية", icon: "mic", badge: "صوت", isNova: true },
            ],
          },
          {
            label: "التأهيل والاعتماد المهني",
            items: [
              { path: "learn", label: "استوديو الكورسات", icon: "play-circle" },
              { path: "exams", label: "الاختبارات وشهادات QR", icon: "award" },
              { path: "cv", label: "منشئ الـ Basic ATS CV", icon: "file-text" },
            ],
          },
          {
            label: "بوابة المؤسسات والشركات",
            items: [
              { path: "recruiter", label: isRecruiter ? "إدارة وظائفي والمرشحين" : "بوابة الشركات (HR / ATS)", icon: "building" },
              { path: "companies", label: "الشركات الموثّقة", icon: "shield-check" },
              { path: "trainings", label: "التدريبات المجانية", icon: "graduation-cap" },
            ],
          },
          {
            label: "الإدارة والفريق",
            items: [
              ...(isAdmin ? [{ path: "admin", label: "مركز الإدارة والصلاحيات", icon: "shield", isAdminTab: true }] : []),
              { path: "profile", label: "حسابي ومهاراتي", icon: "user" },
              { path: "team", label: "فريق التطوير (Our Team)", icon: "users" },
            ],
          },
        ];

        sideNav.innerHTML = groups.map((g) => `
          <div class="ent-nav-group">
            <div class="ent-nav-group-label">${esc(g.label)}</div>
            ${g.items.map((n) => {
              if (n.action) {
                return `
                  <button type="button" class="ent-nav-link ent-nav-nova" data-action="${esc(n.action)}" title="${esc(n.label)} (Alt+V)">
                    <img class="nova-side-ico" src="assets/nova-avatar.jpg" alt="NOVA" />
                    <span>${esc(n.label)}</span>
                    ${n.badge ? `<span class="ent-nav-badge is-nova">${esc(n.badge)}</span>` : ""}
                  </button>`;
              }
              const isAct = routeName === n.path || activePath === n.path;
              return `
                <a href="#/${n.path}" class="ent-nav-link ${isAct ? "active" : ""} ${n.isAdminTab ? "is-admin-link" : ""}" title="${esc(n.label)}" data-action="close-sidebar-nav">
                  ${svgIcon(n.icon, 17)}
                  <span>${esc(n.label)}</span>
                  ${n.badge ? `<span class="ent-nav-badge">${esc(n.badge)}</span>` : ""}
                </a>`;
            }).join("")}
          </div>`).join("");
      }
    }

    // بطاقة المستخدم أسفل القائمة الجانبية
    const sideFoot = $("#sidebar-user-foot");
    if (sideFoot) {
      if (state.profile) {
        const roleTag = isAdmin ? "مدير النظام" : (isRecruiter ? "مسؤول توظيف" : "باحث عن عمل");
        sideFoot.innerHTML = `
          <a class="ent-side-user" href="${isAdmin ? "#/admin" : "#/profile"}" title="${esc(state.profile.full_name)}">
            ${renderAvatarBadge(state.profile.full_name, state.profile.avatar_url, 36)}
            <div class="ent-side-user-meta">
              <b>${esc(state.profile.full_name)}</b>
              <span>${esc(roleTag)}</span>
            </div>
          </a>`;
      } else {
        sideFoot.innerHTML = `
          <a class="btn sm" style="width:100%" href="#/auth">
            ${svgIcon("log-in", 15)}<span>تسجيل الدخول</span>
          </a>`;
      }
    }

    renderNotifBell();

    const acc = $("#header-account-area");
    if (acc) {
      if (state.profile) {
        const firstName = (state.profile.full_name || "").split(" ")[0] || "حسابي";
        const roleTag = isAdmin ? "أدمن" : (isRecruiter ? "مسؤول توظيف" : "باحث عن عمل");
        acc.innerHTML = `
          <a class="profile-pill signed" href="${isAdmin ? "#/admin" : "#/profile"}">
            ${renderAvatarBadge(state.profile.full_name, state.profile.avatar_url, 28)}
            <span>${esc(firstName)}</span>
            <span class="role-tag ${isAdmin ? "is-admin" : ""}">${esc(roleTag)}</span>
          </a>
          <button type="button" class="logout-icon-btn" data-action="logout-auth" title="تسجيل الخروج" aria-label="تسجيل الخروج">
            ${svgIcon("log-out", 16)}
          </button>`;
      } else {
        acc.innerHTML = `
          <a class="profile-pill auth-cta" href="#/auth">
            ${svgIcon("log-in", 15)}<span>دخول / تسجيل</span>
          </a>`;
      }
    }
  }

  // ---------------------------------------------------------------- رسوم بيانية SVG (Executive Data Viz)

  const CHART_PALETTE = ["#1d4ed8", "#0f766e", "#6d28d9", "#0284c7", "#d97706", "#15803d", "#e11d48", "#475569"];

  function renderReadinessRingSvg(score) {
    const val = Math.max(0, Math.min(100, Number(score || 0)));
    const r = 58;
    const c = 2 * Math.PI * r;
    const offset = c * (1 - val / 100);
    const label = val >= 80 ? "جاهز للتوظيف" : (val >= 55 ? "تقدّم قوي" : "ابدأ التأهيل");
    return `
      <div class="readiness-ring-wrap">
        <svg width="148" height="148" viewBox="0 0 148 148" role="img" aria-label="نسبة الجاهزية ${val}%">
          <defs>
            <linearGradient id="rbReadinessGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stop-color="#1d4ed8" />
              <stop offset="100%" stop-color="#0f766e" />
            </linearGradient>
          </defs>
          <circle cx="74" cy="74" r="${r}" fill="none" stroke="#e2e8f0" stroke-width="12" />
          <circle cx="74" cy="74" r="${r}" fill="none" stroke="url(#rbReadinessGrad)" stroke-width="12"
                  stroke-linecap="round" stroke-dasharray="${c.toFixed(2)}" stroke-dashoffset="${offset.toFixed(2)}"
                  transform="rotate(-90 74 74)" />
        </svg>
        <div class="readiness-ring-center">
          <b>${val}%</b>
          <span>${esc(label)}</span>
        </div>
      </div>`;
  }

  function renderMarketCategoryChart(categories, totalJobs) {
    const items = (categories || []).slice(0, 7);
    if (!items.length) {
      return '<div class="empty"><b>لا توجد بيانات سوق للعرض</b></div>';
    }
    const maxCnt = Math.max.apply(null, items.map((x) => Number(x.count || 0)).concat([1]));
    const total = Number(totalJobs || items.reduce((a, b) => a + Number(b.count || 0), 0) || 1);

    // رسم دائري متعدد القطاعات SVG Donut
    const r = 62;
    const circ = 2 * Math.PI * r;
    let accum = 0;
    const segmentsSvg = items.map((it, idx) => {
      const share = Number(it.count || 0) / total;
      const segLen = Math.max(2, share * circ);
      const dashOffset = -accum;
      accum += segLen;
      const color = CHART_PALETTE[idx % CHART_PALETTE.length];
      return `<circle cx="82" cy="82" r="${r}" fill="none" stroke="${color}" stroke-width="18"
                      stroke-dasharray="${segLen.toFixed(2)} ${circ.toFixed(2)}"
                      stroke-dashoffset="${dashOffset.toFixed(2)}"
                      transform="rotate(-90 82 82)" />`;
    }).join("");

    // أشرطة أفقية SVG لكل تخصص
    const barsHtml = items.map((it, idx) => {
      const color = CHART_PALETTE[idx % CHART_PALETTE.length];
      const pctOfMax = Math.max(8, Math.round((Number(it.count || 0) / maxCnt) * 100));
      const barW = ((pctOfMax / 100) * 300).toFixed(1);
      return `
        <div class="chart-bar-item">
          <div class="chart-bar-meta">
            <b><span style="display:inline-block;width:9px;height:9px;border-radius:3px;background:${color};margin-inline-end:6px"></span>${esc(it.category)}</b>
            <span>${it.count} فرصة (${it.percent}%)</span>
          </div>
          <svg class="chart-bar-svg" viewBox="0 0 300 14" preserveAspectRatio="none" aria-hidden="true">
            <rect x="0" y="2" width="300" height="10" rx="5" fill="#e2e8f0" />
            <rect x="${(300 - Number(barW)).toFixed(1)}" y="2" width="${barW}" height="10" rx="5" fill="${color}" />
          </svg>
        </div>`;
    }).join("");

    return `
      <div class="chart-donut-split">
        <div class="donut-box">
          <svg width="165" height="165" viewBox="0 0 165 165" role="img" aria-label="توزيع فرص السوق المصري">
            <circle cx="82" cy="82" r="${r}" fill="none" stroke="#e2e8f0" stroke-width="18" />
            ${segmentsSvg}
          </svg>
          <div class="donut-center">
            <b class="num">${total}</b>
            <span>فرصة نشطة</span>
          </div>
        </div>
        <div class="chart-bars-list">${barsHtml}</div>
      </div>`;
  }

  function renderRecruiterFunnelChart(funnel) {
    const f = funnel || {};
    const rows = [
      { key: "submitted", label: "تم التقديم", val: Number(f.submitted || 0), color: "#1d4ed8" },
      { key: "reviewed", label: "قيد المراجعة", val: Number(f.reviewed || 0), color: "#0284c7" },
      { key: "shortlisted", label: "مرشح للمقابلة", val: Number(f.shortlisted || 0), color: "#0f766e" },
      { key: "accepted", label: "مقبول للتعيين", val: Number(f.accepted || 0), color: "#15803d" },
      { key: "rejected", label: "اعتذار / غير مناسب", val: Number(f.rejected || 0), color: "#b91c1c" },
    ];
    const maxVal = Math.max.apply(null, rows.map((r) => r.val).concat([1]));
    const total = rows.reduce((a, r) => a + r.val, 0);

    return `
      <div class="chart-bars-list">
        ${rows.map((r) => {
          const share = total ? Math.round((r.val / total) * 100) : 0;
          const barW = r.val > 0 ? Math.max(18, Math.round((r.val / maxVal) * 300)) : 4;
          return `
            <div class="chart-bar-item">
              <div class="chart-bar-meta">
                <b><span style="display:inline-block;width:9px;height:9px;border-radius:3px;background:${r.color};margin-inline-end:6px"></span>${esc(r.label)}</b>
                <span>${r.val} متقدم (${share}%)</span>
              </div>
              <svg class="chart-bar-svg" viewBox="0 0 300 14" preserveAspectRatio="none" aria-hidden="true">
                <rect x="0" y="2" width="300" height="10" rx="5" fill="#e2e8f0" />
                <rect x="${(300 - barW).toFixed(1)}" y="2" width="${barW}" height="10" rx="5" fill="${r.color}" />
              </svg>
            </div>`;
        }).join("")}
      </div>`;
  }

  // ---------------------------------------------------------------- مكونات الوظائف المشتركة

  function jobBadgesHtml(j) {
    const out = [];
    if (j.already_applied) {
      out.push(`<span class="chip ok">${svgIcon("check-circle", 13)} تم التقديم</span>`);
    }
    if (!j.is_active && j.is_active !== undefined) {
      out.push(`<span class="chip danger">مغلقة</span>`);
    }
    if (j.match_percent) {
      out.push(`<span class="chip info">${svgIcon("target", 13)} توافق ${j.match_percent}%</span>`);
    }
    if (j.is_free_training) {
      out.push(`<span class="chip purple">${svgIcon("graduation-cap", 13)} تدريب مجاني</span>`);
    }
    if (j.is_remote || j.work_mode === "remote") {
      out.push(`<span class="chip teal">${svgIcon("wifi", 13)} شغل أونلاين</span>`);
    } else if (j.work_mode_label) {
      out.push(`<span class="chip">${esc(j.work_mode_label)}</span>`);
    }
    if (j.is_student_friendly) {
      out.push(`<span class="chip info">${svgIcon("graduation-cap", 13)} للطلاب</span>`);
    }
    if (j.is_pwd_friendly) {
      out.push(`<span class="chip ok">${svgIcon("heart", 13)} ذوي الهمم</span>`);
    }
    return out.join("");
  }

  function renderJobCard(j, viewOpts) {
    const opts = viewOpts || {};
    const skillsHtml = (j.required_skills || []).slice(0, 4).map((s) =>
      `<span class="chip">${esc(s.name)}</span>`
    ).join("");
    const saved = Boolean(j.is_saved);
    const views = Number(j.views_count || 0);
    const companyHtml = j.company_id
      ? `<a class="job-card-co" href="#/company/${encodeURIComponent(j.company_id)}" style="display:inline-flex;align-items:center;gap:4px">${esc(j.company_name)} ${svgIcon("shield-check", 13)}</a>`
      : `<div class="job-card-co">${esc(j.company_name)}</div>`;
    const pwdNoteHtml = (opts.highlightPwd && j.pwd_support_note)
      ? `<div class="job-pwd-note">${svgIcon("heart", 14)}<span>${esc(j.pwd_support_note)}</span></div>`
      : "";
    return `
      <article class="job-card" data-job-card-id="${esc(j.id)}">
        <div class="job-card-top">
          <span class="ico-badge ${j.is_free_training ? "purple" : (opts.highlightPwd ? "ok" : "")}">${svgIcon(j.icon || "briefcase", 21)}</span>
          <div style="flex:1 1 auto;min-width:0">
            <h3 class="job-card-title">${esc(j.title)}</h3>
            ${companyHtml}
          </div>
          <button type="button" class="bookmark-btn ${saved ? "saved" : ""}"
                  data-action="toggle-save" data-job-id="${esc(j.id)}"
                  aria-label="${saved ? "إزالة من المفضلة" : "حفظ في المفضلة"}"
                  title="${saved ? "محفوظة في المفضلة" : "حفظ في المفضلة"}">
            ${svgIcon("heart", 17)}
          </button>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">${jobBadgesHtml(j)}</div>
        ${pwdNoteHtml}
        <div class="job-meta-row">
          <span>${svgIcon("map-pin", 14)} ${esc(j.city)}</span>
          <span>${svgIcon("eye", 14)} <span class="num">${views}</span> مشاهدة</span>
          <span>${svgIcon("shield-check", 14)} ${(j.platforms || []).length ? "بوابة رسمية موثّقة" : "تقديم مباشر على المنصة"}</span>
          <span>${svgIcon("play-circle", 14)} ${(j.required_skills || []).length} مهارات</span>
        </div>
        <p class="job-card-desc">${esc(j.description)}</p>
        <div style="display:flex;gap:6px;flex-wrap:wrap">${skillsHtml}</div>
        <div class="job-card-foot">
          <span class="salary-txt">${esc(j.salary_range || j.job_type_label)}</span>
          <a class="btn sm" href="#/job/${encodeURIComponent(j.id)}">التفاصيل والكورسات ←</a>
        </div>
      </article>`;
  }

  function renderDynamicOpportunityCard(dyn) {
    if (!dyn) return "";
    const alts = Array.isArray(dyn.alternatives) ? dyn.alternatives : [];
    const altsHtml = alts.length ? `
      <div style="margin-top:14px">
        <div style="font-weight:700;font-size:0.92rem;color:var(--ink);margin-bottom:8px;display:flex;align-items:center;gap:6px">
          ${svgIcon("sparkles", 15)} <span>مجالات بديلة قريبة متاحة حاليًا:</span>
        </div>
        <div class="alt-fields-grid">
          ${alts.map((a) => `
            <a class="alt-field-btn" href="#/jobs?q=${encodeURIComponent(a.query || a.title_en)}" style="text-decoration:none;color:inherit">
              <span class="chip info">${svgIcon("target", 12)} مجال بديل مقترح</span>
              <b style="font-size:0.94rem;color:var(--ink)">${esc(a.title_ar || a.title_en)}</b>
              <span class="small muted">${esc(a.reason_ar || "")}</span>
              <span style="margin-top:auto;font-size:0.8rem;font-weight:700;color:var(--primary)">عرض الفرص المتاحة ←</span>
            </a>`).join("")}
        </div>
      </div>` : "";

    return `
      <section class="card" style="border:1.5px solid #fde68a;background:#fffdf5">
        <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:12px;flex-wrap:wrap">
          <div style="display:flex;align-items:flex-start;gap:12px;flex:1 1 320px">
            <span class="ico-badge warn">${svgIcon("alert-triangle", 20)}</span>
            <div>
              <span class="chip warn" style="margin-bottom:6px">${esc(dyn.status_label || "غير متاح الآن")}</span>
              <h2 style="margin:0;font-size:1.18rem;font-weight:700">«${esc(dyn.title)}» — غير متاح الآن في الإعلانات الموثّقة</h2>
              <p class="small muted" style="margin:5px 0 0;line-height:1.6">${esc(dyn.note)}</p>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" class="btn sm" data-action="launch-live-from-jobs" data-query="${esc(dyn.title)}">
              ${svgIcon("search", 15)} بحث حي بالـ AI في المنصات العالمية
            </button>
            <button type="button" class="btn teal sm" data-action="launch-ai-course-for-query" data-query="${esc(dyn.title)}">
              ${svgIcon("play-circle", 15)} كورس تأهيلي بالـ AI
            </button>
          </div>
        </div>
        ${altsHtml}
      </section>`;
  }

  // مسار متابعة طلبات التوظيف في لوحة الباحث
  function renderApplicationPipelineCard(a) {
    const steps = [
      { key: "submitted", label: "1. تم التقديم" },
      { key: "reviewed", label: "2. قيد المراجعة" },
      { key: "shortlisted", label: "3. مقابلة" },
      { key: "accepted", label: "4. مقبول" },
    ];
    const order = { submitted: 0, reviewed: 1, shortlisted: 2, accepted: 3 };
    const isRejected = a.status === "rejected";
    const curIdx = order[a.status] !== undefined ? order[a.status] : 0;

    const stepsHtml = steps.map((st, idx) => {
      let cls = "";
      let ico = "clock";
      if (isRejected) {
        cls = idx === 0 ? "done" : (idx === 1 ? "rejected" : "");
        ico = idx === 0 ? "check-circle" : (idx === 1 ? "x-circle" : "clock");
      } else if (idx < curIdx || (idx === 3 && a.status === "accepted")) {
        cls = "done";
        ico = "check-circle";
      } else if (idx === curIdx) {
        cls = "current";
        ico = "target";
      }
      return `<div class="p-step ${cls}">${svgIcon(ico, 14)}<span>${esc(st.label)}</span></div>`;
    }).join("");

    const badgeCls = a.status === "accepted" || a.status === "shortlisted"
      ? "ok"
      : (isRejected ? "danger" : "info");

    return `
      <div class="pipeline-card">
        <div class="pipeline-head">
          <div>
            <a href="#/job/${encodeURIComponent(a.job_id)}" style="font-weight:700;font-size:0.98rem;color:var(--ink)">${esc(a.job_title)}</a>
            <div class="small muted">${esc(a.company_name)} · تاريخ التقديم: ${fmtDate(a.created_at)}</div>
          </div>
          <span class="chip ${badgeCls}">${esc(a.status_label)}</span>
        </div>
        <div class="pipeline-steps">${stepsHtml}</div>
        ${a.interview_date ? `
          <div class="interview-callout">
            ${svgIcon("calendar", 17)}
            <span>موعد المقابلة المحدد: ${esc(a.interview_date)}</span>
          </div>` : ""}
        ${a.recruiter_feedback ? `
          <div class="feedback-callout">
            ${svgIcon("message", 16)}
            <div><b>رسالة مسؤول التوظيف:</b> ${esc(a.recruiter_feedback)}</div>
          </div>` : ""}
        ${(a.cert_codes || []).length ? `
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
            <span class="small muted" style="font-weight:600">شهادات QR المرفقة:</span>
            ${a.cert_codes.map((cc) => `<a class="chip ok" href="#/verify/${encodeURIComponent(cc)}">${svgIcon("qr", 12)} ${esc(cc)}</a>`).join("")}
          </div>` : ""}
      </div>`;
  }

  // استوديو الكورسات المدمج
  function renderCourseStudioBlock(roadmap, jobId) {
    if (!roadmap || !(roadmap.skill_modules || []).length) {
      return '<div class="empty"><b>لا توجد مهارات محددة لهذا المسار بعد</b></div>';
    }
    const scopeId = jobId || roadmap.career_id;
    const doneSet = new Set(getDoneSkills(scopeId));
    const modules = roadmap.skill_modules;
    const firstMod = modules[0];
    const firstCourse = (firstMod.courses && firstMod.courses[0]) || null;

    state.activeStudio = {
      scopeId: scopeId,
      careerId: roadmap.career_id,
      jobId: jobId || "",
      modules: modules,
      selectedSkillIdx: 0,
      selectedCourseIdx: 0,
      liveCoursesByKey: {},
    };

    const doneCount = modules.filter((m) => doneSet.has(m.key)).length;
    const pct = Math.round((doneCount / modules.length) * 100);

    const skillStackHtml = modules.map((m, idx) => {
      const done = doneSet.has(m.key);
      return `
        <button type="button" class="skill-step-btn ${idx === 0 ? "active" : ""} ${done ? "done" : ""}"
                data-action="studio-select-skill" data-skill-idx="${idx}">
          <span class="skill-step-num">${done ? svgIcon("check", 14) : m.order}</span>
          <div style="flex:1 1 auto;min-width:0">
            <div style="font-weight:600;font-size:0.92rem;color:var(--ink)">${esc(m.name)}</div>
            <div class="small muted" style="font-size:0.78rem;line-height:1.4">${esc(m.detail)}</div>
            <div style="margin-top:5px;display:flex;gap:6px;flex-wrap:wrap">
              <span class="chip info">${svgIcon("play-circle", 12)} ${(m.courses || []).length} كورس جاهز</span>
              ${done ? '<span class="chip ok">مكتملة</span>' : ""}
            </div>
          </div>
        </button>`;
    }).join("");

    const syncNote = state.profile
      ? "محفوظ تلقائيًا في حسابك"
      : "سجّل الدخول لحفظ تقدمك عبر كل الأجهزة";

    return `
      <div id="course-studio-root">
        <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:14px">
          <div style="flex:1 1 260px">
            <div style="display:flex;justify-content:space-between;font-size:0.83rem;font-weight:600;margin-bottom:5px;gap:8px;flex-wrap:wrap">
              <span id="studio-progress-txt">تقدمك في خبرات الوظيفة: ${doneCount} من ${modules.length} مهارات <span class="muted" style="font-weight:600">(${syncNote})</span></span>
              <span id="studio-progress-pct" class="num">${pct}%</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill ${pct === 100 ? "ok" : ""}" id="studio-progress-bar" style="width:${pct}%"></div>
            </div>
          </div>
          ${roadmap.career_id && !String(roadmap.career_id).startsWith("custom:") ? `
            <a class="btn ok sm" href="#/exams/${encodeURIComponent(roadmap.career_id)}${jobId ? "?job=" + encodeURIComponent(jobId) : ""}">
              ${svgIcon("award", 15)} جاهز؟ اختبر نفسك واحصل على شهادة QR
            </a>` : ""}
        </div>

        <div class="studio-layout">
          <div>
            <div class="small muted" style="font-weight:600;margin-bottom:8px">
              اضغط على أي خبرة مطلوبة لتشغيل أقوى كورس يوتيوب لها فورًا:
            </div>
            <div class="skill-stack" id="studio-skill-stack">${skillStackHtml}</div>
          </div>

          <div class="video-stage" id="studio-player-stage">
            ${renderVideoStageInner(firstMod, firstCourse, 0, doneSet.has(firstMod.key))}
          </div>
        </div>
      </div>`;
  }

  function renderVideoStageInner(mod, activeCourse, activeCourseIdx, isDone) {
    const courses = (state.activeStudio && state.activeStudio.liveCoursesByKey[mod.key]) || mod.courses || [];
    const cur = activeCourse || courses[0] || null;
    const embedSrc = cur ? safeUrl(cur.embed_url) : "";
    const watchUrl = cur ? safeUrl(cur.watch_url) : "";

    const playerHtml = embedSrc
      ? `<div class="video-aspect">
           <iframe src="${esc(embedSrc)}" title="${esc(cur.title)}"
                   referrerpolicy="strict-origin-when-cross-origin"
                   allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                   allowfullscreen></iframe>
         </div>`
      : `<div class="empty"><b>اختر كورسًا من القائمة بالأسفل لبدء التشغيل</b></div>`;

    const variantsHtml = courses.map((c, idx) => `
      <button type="button" class="course-var-btn ${idx === activeCourseIdx ? "active" : ""}"
              data-action="studio-select-course" data-course-idx="${idx}">
        ${c.thumbnail ? `<img class="course-thumb" src="${esc(safeUrl(c.thumbnail))}" alt="" loading="lazy" />` : ""}
        <div style="flex:1 1 auto;min-width:0">
          <div style="font-weight:600;font-size:0.86rem;color:var(--ink)">${esc(c.title)}</div>
          <div class="small muted" style="font-size:0.75rem">
            ${esc(c.instructor)}${c.duration ? " · " + esc(c.duration) : ""}${c.language ? " · " + esc(c.language) : ""}
          </div>
        </div>
        <span class="chip ${idx === activeCourseIdx ? "info" : ""}">${idx === activeCourseIdx ? "يعمل الآن" : "تشغيل"}</span>
      </button>`).join("");

    return `
      ${playerHtml}
      <div class="video-body">
        <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap">
          <div>
            <span class="chip info">${svgIcon("play-circle", 13)} خبرة رقم ${mod.order}: ${esc(mod.name)}</span>
            <h3 style="margin:6px 0 3px;font-size:1.04rem">${esc(cur ? cur.title : mod.name)}</h3>
            <div class="small muted">${esc(cur ? (cur.instructor + (cur.why ? " — " + cur.why : "")) : mod.detail)}</div>
          </div>
          <div style="display:flex;gap:7px;flex-wrap:wrap">
            <button type="button" class="btn sm ${isDone ? "ok" : "soft"}" data-action="studio-toggle-done" data-skill-key="${esc(mod.key)}">
              ${svgIcon("check-circle", 15)} ${isDone ? "أنهيت هذه الخبرة" : "علّم كمكتملة"}
            </button>
            <button type="button" class="btn ghost sm" data-action="studio-live-youtube" data-query="${esc(mod.youtube_search_query || mod.name)}" data-skill-key="${esc(mod.key)}">
              ${svgIcon("refresh", 14)} جلب أحدث شروحات يوتيوب
            </button>
            ${watchUrl ? `<a class="btn ghost sm" href="${esc(watchUrl)}" target="_blank" rel="noopener noreferrer">${svgIcon("external-link", 14)} فتح على يوتيوب</a>` : ""}
          </div>
        </div>
        <div class="small muted" style="font-weight:600;margin-top:14px">أقوى الشروحات المختارة لهذه النقطة (اضغط للتبديل داخل المشغّل):</div>
        <div class="course-variants">${variantsHtml}</div>
      </div>`;
  }

  // ---------------------------------------------------------------- مكونات RULE BRIDGE 4.1 المشتركة (الأوراق الرسمية، المستشار الذكي AI، مسوغات التعيين، الشركات الموثّقة)

  function renderEcoQuickStrip(ms) {
    const docsCnt = Number((ms && ms.official_docs_count) || 0);
    const compCnt = Number((ms && ms.verified_companies_count) || 0);
    const aiIsLive = Boolean(state.aiStatus && state.aiStatus.is_live_ai);
    return `
      <section class="eco-strip eco-3">
        <a class="eco-card eco-ai" href="#/ai">
          <span class="ico-badge">${svgIcon("sparkles", 22)}</span>
          <div style="flex:1 1 auto;min-width:0">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <b style="font-size:0.98rem">المستشار الذكي AI</b>
              <span class="chip ${aiIsLive ? "ok" : "info"}">${aiIsLive ? "ذكاء حي مفعل" : "RAG مصري ذكي"}</span>
            </div>
            <div class="small muted">اسأل بالعامية المصرية عن أي ورقة رسمية، تغيير البطاقة، وظائف، كورسات، أو CV</div>
          </div>
          <span class="btn xs">اسأل الآن ←</span>
        </a>
        <a class="eco-card" href="#/docs">
          <span class="ico-badge teal">${svgIcon("landmark", 22)}</span>
          <div style="flex:1 1 auto;min-width:0">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <b style="font-size:0.98rem">دليل الأوراق الرسمية في مصر</b>
              <span class="chip teal"><span class="num">${docsCnt}</span> دليل وخدمة رسمية</span>
            </div>
            <div class="small muted">تغيير البطاقة، مسوغات التعيين، كعب عمل، ورق الجيش، فيش، برنت تأمينات، 111</div>
          </div>
          <span class="btn xs soft">افتح الدليل ←</span>
        </a>
        <a class="eco-card" href="#/companies">
          <span class="ico-badge purple">${svgIcon("shield-check", 22)}</span>
          <div style="flex:1 1 auto;min-width:0">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <b style="font-size:0.98rem">دليل الشركات المصرية الموثّقة</b>
              <span class="chip info"><span class="num">${compCnt}</span> شركة ومؤسسة موثّقة</span>
            </div>
            <div class="small muted">ملفات Paymob وVodafone وFawry وValeo وBanque Misr بالخرائط وسياسات ذوي الهمم</div>
          </div>
          <span class="btn xs soft">عرض الشركات ←</span>
        </a>
      </section>`;
  }

  function renderOnboardingChecklistHtml(chk, mode) {
    if (!chk) return "";
    const isHr = mode === "hr";
    const tasks = chk.tasks || [];
    const readyPct = Number(chk.ready_percent || 0);
    const verifiedPct = Number(chk.verified_percent || 0);

    const rowsHtml = tasks.map((t) => {
      const isVerified = t.status === "verified_by_hr";
      const isReady = t.status === "ready";
      const rowCls = isVerified ? "is-verified" : (isReady ? "is-ready" : "");
      const statusChipCls = isVerified ? "ok" : (isReady ? "info" : "warn");
      const guideHref = safeInternalLink(t.guide_link || "#/docs");

      if (isHr) {
        return `
          <div class="ob-task-row ${rowCls}">
            <span class="ico-badge sm ${isVerified ? "ok" : (isReady ? "" : "warn")}" style="width:28px;height:28px;flex-basis:28px;border-radius:8px">
              ${svgIcon(isVerified ? "shield-check" : (isReady ? "check-circle" : "clock"), 14)}
            </span>
            <span class="ob-task-title">${esc(t.doc_label)}</span>
            <span class="chip ${statusChipCls}">${esc(t.status_label)}</span>
            ${isVerified
              ? `<button type="button" class="btn xs ghost" data-action="hr-ob-update" data-task-id="${esc(t.id)}" data-app-id="${esc(chk.application_id)}" data-next-status="pending">إعادة لقيد التجهيز</button>`
              : `<button type="button" class="btn xs ok" data-action="hr-ob-update" data-task-id="${esc(t.id)}" data-app-id="${esc(chk.application_id)}" data-next-status="verified_by_hr">${svgIcon("shield-check", 13)} اعتماد استلام المستند</button>`}
          </div>`;
      }

      return `
        <div class="ob-task-row ${rowCls}">
          <input type="checkbox" class="ob-task-check"
                 data-action="seeker-ob-toggle"
                 data-task-id="${esc(t.id)}"
                 data-app-id="${esc(chk.application_id)}"
                 ${isReady || isVerified ? "checked" : ""}
                 ${isVerified ? "disabled" : ""}
                 aria-label="${esc(t.doc_label)}" />
          <span class="ob-task-title">${esc(t.doc_label)}</span>
          <span class="chip ${statusChipCls}">${isVerified ? svgIcon("shield-check", 12) + " " : ""}${esc(t.status_label)}</span>
          <a class="btn xs soft" href="${esc(guideHref)}">${svgIcon("landmark", 12)} دليل الاستخراج ←</a>
        </div>`;
    }).join("");

    return `
      <div class="onboarding-panel ${isHr ? "hr-panel" : ""}" id="${isHr ? "hr-ob-" : "seeker-ob-"}${esc(chk.application_id)}">
        <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap">
          <div>
            <div style="font-weight:700;font-size:0.95rem;display:flex;align-items:center;gap:6px">
              ${svgIcon("clipboard-check", 17)}
              <span>${isHr ? "مسوغات التعيين الرسمية (8 مستندات مصرية)" : esc(chk.company_name) + " — " + esc(chk.job_title)}</span>
            </div>
            ${!isHr ? `<div class="small muted">علّم على كل ورقة جهّزتها ليصل إشعار فوري للـ HR، واضغط «دليل الاستخراج» لأي مستند تحتاجه.</div>` : ""}
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
            <span class="chip info"><span class="num">${readyPct}%</span> جاهز</span>
            <span class="chip ok"><span class="num">${verifiedPct}%</span> معتمد من HR</span>
          </div>
        </div>
        <div class="progress-track dual" aria-label="جاهزية مسوغات التعيين ${readyPct}% ومعتمد من HR ${verifiedPct}%">
          <div class="progress-fill candidate" style="width:${readyPct}%"></div>
          <div class="progress-fill hr" style="width:${verifiedPct}%"></div>
        </div>
        <div class="ob-task-list">${rowsHtml}</div>
      </div>`;
  }

  function renderCompanyCard(c) {
    return `
      <article class="company-card">
        <div style="display:flex;align-items:flex-start;gap:12px">
          <span class="company-mark">${esc(initialsOf(c.name))}</span>
          <div style="flex:1 1 auto;min-width:0">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <h3 style="margin:0;font-size:1.02rem;font-weight:700;line-height:1.35">${esc(c.name)}</h3>
              ${c.verified ? `<span class="chip ok">${svgIcon("shield-check", 12)} موثّقة</span>` : ""}
            </div>
            <div class="small muted" style="font-weight:700;margin-top:2px">${esc(c.sector)}</div>
          </div>
        </div>
        <div class="job-meta-row">
          <span>${svgIcon("map-pin", 14)} ${esc(c.city)}</span>
          <span>${svgIcon("users", 14)} ${esc(c.company_size)}</span>
        </div>
        <p class="job-card-desc">${esc(c.description)}</p>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <span class="chip info">${svgIcon("briefcase", 12)} <span class="num">${c.open_jobs_count || 0}</span> وظائف مفتوحة</span>
          <span class="chip purple">${svgIcon("graduation-cap", 12)} <span class="num">${c.free_trainings_count || 0}</span> تدريبات مجانية</span>
          ${c.pwd_policy ? `<span class="chip ok">${svgIcon("heart", 12)} دعم ذوي الهمم</span>` : ""}
        </div>
        <div class="job-card-foot">
          ${safeUrl(c.website) ? `<a class="btn xs ghost" href="${esc(safeUrl(c.website))}" target="_blank" rel="noopener noreferrer">${svgIcon("external-link", 12)} الموقع</a>` : '<span></span>'}
          <a class="btn sm" href="#/company/${encodeURIComponent(c.id)}">ملف الشركة والفرص ←</a>
        </div>
      </article>`;
  }

  function renderSmartGuideChecklistInner(guide, scopeKey) {
    const docs = guide.required_documents || [];
    const checked = getDocCheckedSet(scopeKey);
    const doneCnt = docs.filter((d, idx) => checked.has(d.key || ("doc_" + idx))).length;
    const pct = docs.length ? Math.round((doneCnt / docs.length) * 100) : 100;

    return `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:8px">
        <div style="font-weight:700;font-size:0.93rem">
          الأوراق المطلوبة: <span class="num">${doneCnt}</span> من <span class="num">${docs.length}</span> جاهز (<span class="num">${pct}%</span>)
        </div>
        <div style="display:flex;gap:7px;flex-wrap:wrap">
          <button type="button" class="btn xs soft" data-action="copy-smart-docs">
            ${svgIcon("copy", 13)} نسخ قائمة الأوراق
          </button>
          <button type="button" class="btn xs ghost" data-action="print-page">
            ${svgIcon("printer", 13)} طباعة
          </button>
        </div>
      </div>
      <div class="progress-track" style="margin-bottom:12px">
        <div class="progress-fill ${pct === 100 ? "ok" : ""}" style="width:${pct}%"></div>
      </div>
      <div class="doc-checklist">
        ${docs.map((d, idx) => {
          const dk = d.key || ("doc_" + idx);
          const isC = checked.has(dk);
          return `
            <label class="doc-check-row ${isC ? "checked" : ""}">
              <input type="checkbox" data-action="toggle-smart-doc" data-scope-key="${esc(scopeKey)}" data-doc-key="${esc(dk)}" ${isC ? "checked" : ""} />
              <span class="doc-check-label">${esc(d.label)}</span>
              <span class="chip ${isC ? "ok" : ""}">${isC ? "جاهز" : "مطلوب"}</span>
            </label>`;
        }).join("")}
      </div>`;
  }

  function renderServiceChecklistInner(svc) {
    const docs = svc.required_documents || [];
    const checked = getDocCheckedSet(svc.rule_id);
    const doneCnt = docs.filter((d) => checked.has(d.key)).length;
    const pct = docs.length ? Math.round((doneCnt / docs.length) * 100) : 100;

    return `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:8px">
        <div style="font-weight:700;font-size:0.95rem">
          نسبة تجهيز الأوراق: <span class="num">${doneCnt}</span> من <span class="num">${docs.length}</span> (<span class="num">${pct}%</span>)
        </div>
        <div style="display:flex;gap:7px;flex-wrap:wrap">
          <button type="button" class="btn xs soft" data-action="copy-service-docs">${svgIcon("copy", 13)} نسخ قائمة الأوراق</button>
          <button type="button" class="btn xs ghost" data-action="service-check-all" data-mode="${doneCnt === docs.length ? "clear" : "all"}">
            ${svgIcon("check-circle", 13)} ${doneCnt === docs.length ? "مسح التحديد" : "تحديد الكل"}
          </button>
          <button type="button" class="btn xs ghost" data-action="print-page">${svgIcon("printer", 13)} طباعة</button>
        </div>
      </div>
      <div class="progress-track" style="margin-bottom:14px">
        <div class="progress-fill ${pct === 100 ? "ok" : ""}" style="width:${pct}%"></div>
      </div>
      <div class="doc-checklist">
        ${docs.map((d) => {
          const isC = checked.has(d.key);
          return `
            <label class="doc-check-row ${isC ? "checked" : ""}">
              <input type="checkbox" data-action="toggle-service-doc" data-rule-id="${esc(svc.rule_id)}" data-doc-key="${esc(d.key)}" ${isC ? "checked" : ""} />
              <span class="doc-check-label">${esc(d.label)}</span>
              <span class="chip ${isC ? "ok" : ""}">${isC ? "جاهز معاك" : "مطلوب"}</span>
            </label>`;
        }).join("")}
      </div>`;
  }

  // ---------------------------------------------------------------- محرك الذكاء الاصطناعي الهجين والـ RAG الحي (RULE BRIDGE 4.1)

  const AI_MODES = [
    { id: "auto", label: "تلقائي شامل", icon: "sparkles" },
    { id: "paperwork", label: "أوراق رسمية", icon: "landmark" },
    { id: "career", label: "وظائف وكورسات", icon: "play-circle" },
    { id: "jobs", label: "شركات وHR", icon: "building" },
  ];

  const AI_STARTERS = [
    { q: "تغيير بيانات البطاقة (المهنة أو العنوان)", icon: "landmark" },
    { q: "إيه مسوغات التعيين الكاملة في مصر؟", icon: "clipboard-check" },
    { q: "بطاقة الخدمات المتكاملة لذوي الإعاقة", icon: "heart" },
    { q: "نقل ملكية سيارة ومخالفات المرور", icon: "shield-check" },
    { q: "عايز أبدأ Frontend Developer — أتعلم إيه؟", icon: "play-circle" },
    { q: "إزاي أعمل CV قوي وأستعد للإنترفيو؟", icon: "file-text" },
  ];

  const DEFAULT_GEMINI_MODELS = [
    "gemini-helium",
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gemini-4-carbon",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
  ];

  function showPublicAiConfigButton() {
    const st = state.aiStatus;
    if (!st) return false;
    if (st.can_edit_config === false) return false;
    // إذا كان الذكاء الحي مدمجًا بالفعل من الخادم (.env)، نحافظ على واجهة إنتاجية نظيفة للزوار
    if (st.is_live_ai && st.config_managed_by_server) return false;
    return true;
  }

  const AI_CATEGORY_LABELS = {
    paperwork: "أوراق وإجراءات رسمية",
    career: "مسار مهني وكورسات",
    jobs: "وظائف وتدريبات",
    onboarding: "مسوغات التعيين",
    companies: "شركات موثّقة",
    general: "إرشاد عام",
  };

  function loadAiChatHistory() {
    try {
      const raw = sessionStorage.getItem(AI_CHAT_STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return [];
    }
  }

  function saveAiChatHistory() {
    try {
      sessionStorage.setItem(AI_CHAT_STORAGE_KEY, JSON.stringify((state.aiChat || []).slice(-24)));
    } catch (e) {}
  }

  function hashDocKey(str) {
    let h = 5381;
    const s = String(str || "");
    for (let i = 0; i < s.length; i++) {
      h = ((h << 5) + h) ^ s.charCodeAt(i);
    }
    return "d" + (h >>> 0).toString(36);
  }

  function normalizeAiDocs(rawDocs, smartGuide) {
    const sgDocs = (smartGuide && Array.isArray(smartGuide.required_documents)) ? smartGuide.required_documents : [];
    const list = Array.isArray(rawDocs) ? rawDocs : [];
    if (!list.length && sgDocs.length) {
      return sgDocs.map((d, idx) => ({
        key: d.key || ("doc_" + idx + "_" + hashDocKey(d.label)),
        label: String(d.label || ""),
      })).filter((d) => d.label);
    }
    return list.map((item, idx) => {
      if (item && typeof item === "object") {
        const lbl = String(item.label || item.name || "").trim();
        return { key: item.key || ("aidoc_" + idx + "_" + hashDocKey(lbl)), label: lbl };
      }
      const lbl = String(item || "").trim();
      const matchedSg = sgDocs.find((sd) => sd && sd.label === lbl);
      return {
        key: (matchedSg && matchedSg.key) || ("aidoc_" + idx + "_" + hashDocKey(lbl)),
        label: lbl,
      };
    }).filter((d) => d.label);
  }

  function renderAiChecklistInner(scopeKey) {
    const entry = state.aiCardsCache[scopeKey];
    if (!entry || !entry.docs || !entry.docs.length) return "";
    const docs = entry.docs;
    const checked = getDocCheckedSet(scopeKey);
    const doneCnt = docs.filter((d) => checked.has(d.key)).length;
    const pct = Math.round((doneCnt / docs.length) * 100);

    return `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:8px">
        <div style="font-weight:700;font-size:0.9rem">
          جاهزيتك: <span class="num">${doneCnt}</span> من <span class="num">${docs.length}</span> (<span class="num">${pct}%</span>)
        </div>
        <div style="display:flex;gap:7px;flex-wrap:wrap">
          <button type="button" class="btn xs soft" data-action="copy-ai-docs" data-scope-key="${esc(scopeKey)}">
            ${svgIcon("copy", 13)} نسخ القائمة
          </button>
          <button type="button" class="btn xs ghost" data-action="print-page">
            ${svgIcon("printer", 13)} طباعة
          </button>
        </div>
      </div>
      <div class="progress-track" style="margin-bottom:11px">
        <div class="progress-fill ${pct === 100 ? "ok" : ""}" style="width:${pct}%"></div>
      </div>
      <div class="doc-checklist">
        ${docs.map((d) => {
          const isC = checked.has(d.key);
          return `
            <label class="doc-check-row ${isC ? "checked" : ""}">
              <input type="checkbox" data-action="toggle-ai-doc" data-scope-key="${esc(scopeKey)}" data-doc-key="${esc(d.key)}" ${isC ? "checked" : ""} />
              <span class="doc-check-label">${esc(d.label)}</span>
              <span class="chip ${isC ? "ok" : ""}">${isC ? "جاهز" : "مطلوب"}</span>
            </label>`;
        }).join("")}
      </div>`;
  }

  function buildFallbackAnalysisFromSmartGuide(sg) {
    if (!sg) return null;
    const links = [];
    if (safeUrl(sg.source_url)) {
      links.push({ label: sg.source_name || "البوابة الرسمية", url: sg.source_url });
    }
    return {
      understood_question: sg.title || sg.service || "",
      category: "paperwork",
      direct_answer: sg.summary || "",
      cases_breakdown: Array.isArray(sg.cases_breakdown) ? sg.cases_breakdown : [],
      required_documents: (sg.required_documents || []).map((d) => d.label || ""),
      steps: Array.isArray(sg.steps) ? sg.steps : [],
      fees_and_timing: sg.fees_and_timing || "",
      warnings_and_tips: Array.isArray(sg.extra_tips) ? sg.extra_tips : [],
      official_links: links,
      follow_up_questions: Array.isArray(sg.follow_up_questions) ? sg.follow_up_questions : [],
      matched_rules: [],
      matched_jobs: [],
      grounding_sources: [],
      engine_used: "builtin",
      engine_label: "المحرك المصري الذكي المدمج (RAG + 25 دليل رسمي)",
      model_used: "rule-bridge-egypt-rag-4.1",
      is_live_ai: false,
      fallback_used: false,
      fallback_reason: "",
      latency_ms: 0,
      disclaimer: sg.disclaimer || "",
    };
  }

  function renderAiAnalysisCard(rawAnalysis, opts) {
    const o = opts || {};
    const sg = o.smartGuide || null;
    const analysis = rawAnalysis || buildFallbackAnalysisFromSmartGuide(sg);
    if (!analysis) return "";

    const title = analysis.understood_question || (sg && sg.title) || o.query || "تحليل المستشار الذكي";
    const isLive = Boolean(analysis.is_live_ai);
    const engineLabel = analysis.engine_label || (isLive ? "ذكاء اصطناعي حي" : "المحرك المصري الذكي المدمج");
    const scopeKey = o.scopeKey || ("ai:" + ((sg && sg.concept) || hashDocKey(title)));
    const docs = normalizeAiDocs(analysis.required_documents, sg);
    if (docs.length) {
      state.aiCardsCache[scopeKey] = { title: title, docs: docs };
    }

    const cases = Array.isArray(analysis.cases_breakdown) ? analysis.cases_breakdown : [];
    const steps = Array.isArray(analysis.steps) ? analysis.steps : [];
    const tips = Array.isArray(analysis.warnings_and_tips) ? analysis.warnings_and_tips : [];
    const followUps = Array.isArray(analysis.follow_up_questions) ? analysis.follow_up_questions : [];
    const conditions = (sg && Array.isArray(sg.conditions)) ? sg.conditions : [];

    // دمج الجهة الرسمية والخط الساخن والروابط الموثّقة بأمان (safeUrl)
    const authorityName = (sg && sg.source_name) || "";
    const hotline = (sg && sg.hotline) || "";
    const officialUrl = safeUrl(sg && sg.source_url);

    const linksClean = [];
    const seenUrls = new Set();
    const pushLink = (label, url) => {
      const u = safeUrl(url);
      if (!u || seenUrls.has(u)) return;
      seenUrls.add(u);
      linksClean.push({ label: label || u, url: u });
    };
    if (officialUrl) pushLink(authorityName || "الموقع الرسمي للجهة (.gov.eg)", officialUrl);
    (analysis.official_links || []).forEach((lk) => {
      if (lk && lk.url) pushLink(lk.label || lk.title || lk.url, lk.url);
    });
    const groundingClean = [];
    (analysis.grounding_sources || []).forEach((gs) => {
      const u = safeUrl(gs && gs.url);
      if (u) {
        groundingClean.push({ label: gs.label || gs.title || u, url: u });
        pushLink(gs.label || gs.title || u, u);
      }
    });

    const catLabel = AI_CATEGORY_LABELS[analysis.category] || "";
    const domainChip = (sg && sg.domain)
      ? `<span class="chip teal">${esc(domainDisplayLabel(sg.domain, sg.domain_label))}</span>`
      : (catLabel ? `<span class="chip">${esc(catLabel)}</span>` : "");

    const openFullChatBtn = o.context === "docs"
      ? `<a class="btn xs" href="#/ai?q=${encodeURIComponent(o.query || title)}">${svgIcon("message", 13)} افتح محادثة كاملة</a>`
      : "";

    const fallbackHtml = (analysis.fallback_used && analysis.fallback_reason)
      ? `<div class="ai-fallback-note">${svgIcon("alert-triangle", 15)}<span>تعذر الاتصال مؤقتًا بالمحرك الحي (${esc(analysis.fallback_reason)}) — أجاب المحرك المصري الذكي المدمج تلقائيًا.</span></div>`
      : "";

    const casesHtml = cases.length ? `
      <div>
        <h3 class="ai-sec-title">${svgIcon("layers", 17)} التفصيل حسب الحالة (${cases.length})</h3>
        <div class="ai-cases-grid">
          ${cases.map((c) => `
            <div class="ai-case-card">
              <h4>${svgIcon("check-circle", 15)} <span>${esc(c.title)}</span></h4>
              <p>${esc(c.details)}</p>
            </div>`).join("")}
        </div>
      </div>` : "";

    const checklistHtml = docs.length ? `
      <div>
        <h3 class="ai-sec-title">${svgIcon("clipboard-check", 17)} الأوراق المطلوبة (قائمة تفاعلية محفوظة)</h3>
        <div data-ai-checklist-root="${esc(scopeKey)}">${renderAiChecklistInner(scopeKey)}</div>
      </div>` : "";

    const stepsHtml = steps.length ? `
      <div>
        <h3 class="ai-sec-title">${svgIcon("target", 17)} الخطوات العملية بالترتيب</h3>
        <div class="ai-steps-list">
          ${steps.map((st, idx) => `
            <div class="ai-step-row">
              <span class="ai-step-num">${idx + 1}</span>
              <span>${esc(st)}</span>
            </div>`).join("")}
        </div>
      </div>` : "";

    const feesHtml = analysis.fees_and_timing ? `
      <div class="ai-fees-box">
        <span class="ico-badge sm teal">${svgIcon("wallet", 17)}</span>
        <div>
          <b>الرسوم والمدة والغرامات</b>
          <p>${esc(analysis.fees_and_timing)}</p>
        </div>
      </div>` : "";

    const condsHtml = conditions.length ? `
      <div>
        <h3 class="ai-sec-title">${svgIcon("shield", 17)} شروط مهمة</h3>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          ${conditions.map((c) => `<span class="chip warn">${esc(c.display || c.label)}</span>`).join("")}
        </div>
      </div>` : "";

    const tipsHtml = tips.length ? `
      <div class="tips-box" style="margin-top:0">
        <h4>${svgIcon("alert-triangle", 15)} تنبيهات ونصائح مهمة</h4>
        <ul>${tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
      </div>` : "";

    const authorityHtml = (authorityName || hotline || linksClean.length) ? `
      <div>
        <h3 class="ai-sec-title">${svgIcon("landmark", 17)} الجهة الرسمية والخط الساخن والروابط الموثّقة (.gov.eg)</h3>
        ${(authorityName || hotline || officialUrl) ? `
          <div class="authority-bar" style="margin:0 0 10px">
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
              <span class="ico-badge sm teal">${svgIcon("shield-check", 16)}</span>
              <div>
                ${authorityName ? `<div class="small muted" style="font-size:0.73rem;font-weight:700">الجهة الرسمية المختصة</div><b style="font-size:0.92rem">${esc(authorityName)}</b>` : `<b style="font-size:0.9rem">بوابات رسمية موثّقة</b>`}
              </div>
              ${hotline ? `<span class="chip teal">${svgIcon("phone", 13)} الخط الساخن: <b dir="ltr">${esc(hotline)}</b></span>` : ""}
            </div>
            ${officialUrl ? `<a class="btn sm teal" href="${esc(officialUrl)}" target="_blank" rel="noopener noreferrer">${svgIcon("external-link", 14)} فتح الموقع الرسمي</a>` : ""}
          </div>` : ""}
        ${linksClean.length ? `
          <div class="ai-links-row">
            ${linksClean.map((lk) => `
              <a class="ai-official-link" href="${esc(lk.url)}" target="_blank" rel="noopener noreferrer">
                ${svgIcon("external-link", 13)} <span>${esc(lk.label)}</span>
              </a>`).join("")}
          </div>` : ""}
        ${groundingClean.length ? `
          <div style="margin-top:10px;display:flex;align-items:center;gap:6px;flex-wrap:wrap">
            <span class="chip ok">${svgIcon("globe", 12)} موثّق ببحث جوجل الحي (${groundingClean.length})</span>
          </div>` : ""}
      </div>` : "";

    // العناصر المرتبطة الحية من قاعدة البيانات (وظائف، مسارات كورسات، خدمات رسمية)
    const matchedJobs = Array.isArray(analysis.matched_jobs) ? analysis.matched_jobs : [];
    const matchedRules = Array.isArray(analysis.matched_rules) ? analysis.matched_rules : [];
    const careersList = Array.isArray(o.careersList) && o.careersList.length ? o.careersList : state.careersList;
    const relatedCareerIds = [];
    matchedJobs.forEach((mj) => {
      if (mj.career_id && relatedCareerIds.indexOf(mj.career_id) === -1) {
        relatedCareerIds.push(mj.career_id);
      }
    });
    const relatedCareers = relatedCareerIds.slice(0, 3).map((cid) => {
      const found = (careersList || []).find((c) => c.id === cid);
      return {
        id: cid,
        title: found ? found.title : cid,
        subtitle: found ? (found.category || found.title_en || "مسار وكورسات يوتيوب") : "استوديو الكورسات واختبار QR",
      };
    });

    let relatedHtml = "";
    const showRulesHere = o.context === "chat" && matchedRules.length > 0;
    const showJobsHere = matchedJobs.length > 0;
    const showCareersHere = o.context === "chat" && relatedCareers.length > 0;

    if (showJobsHere || showCareersHere || showRulesHere) {
      relatedHtml = `
        <div style="display:flex;flex-direction:column;gap:12px">
          ${showJobsHere ? `
            <div>
              <h3 class="ai-sec-title">${svgIcon("briefcase", 17)} وظائف وتدريبات متاحة الآن على المنصة (${matchedJobs.length})</h3>
              <div class="ai-related-grid">
                ${matchedJobs.map((mj) => `
                  <a class="ai-related-item" href="#/job/${encodeURIComponent(mj.id)}">
                    <span class="ico-badge sm ${mj.is_free_training ? "purple" : ""}">${svgIcon(mj.is_free_training ? "graduation-cap" : "briefcase", 15)}</span>
                    <div style="flex:1 1 auto;min-width:0">
                      <b>${esc(mj.title)}</b>
                      <span>${esc(mj.company_name)} · ${esc(mj.city)}${mj.salary_range ? " · " + esc(mj.salary_range) : ""}</span>
                    </div>
                  </a>`).join("")}
              </div>
            </div>` : ""}
          ${showCareersHere ? `
            <div>
              <h3 class="ai-sec-title">${svgIcon("book-open", 17)} مسارات التعلم والكورسات المرتبطة</h3>
              <div class="ai-related-grid">
                ${relatedCareers.map((rc) => `
                  <a class="ai-related-item" href="#/learn/${encodeURIComponent(rc.id)}">
                    <span class="ico-badge sm teal">${svgIcon("play-circle", 15)}</span>
                    <div style="flex:1 1 auto;min-width:0">
                      <b>${esc(rc.title)}</b>
                      <span>${esc(rc.subtitle)} — افتح الكورسات واختبار QR</span>
                    </div>
                  </a>`).join("")}
              </div>
            </div>` : ""}
          ${showRulesHere ? `
            <div>
              <h3 class="ai-sec-title">${svgIcon("landmark", 17)} خدمات رسمية مسجلة في المنصة (${matchedRules.length})</h3>
              <div class="ai-related-grid">
                ${matchedRules.map((mr) => `
                  <a class="ai-related-item" href="#/service/${encodeURIComponent(mr.rule_id)}">
                    <span class="ico-badge sm ok">${svgIcon("shield-check", 15)}</span>
                    <div style="flex:1 1 auto;min-width:0">
                      <b>${esc(mr.title)}</b>
                      <span>${esc(mr.rule_id)} · ${esc(domainDisplayLabel(mr.domain, mr.domain_label))} · ${esc(mr.source_name)}</span>
                    </div>
                  </a>`).join("")}
              </div>
            </div>` : ""}
        </div>`;
    }

    const followUpsHtml = followUps.length ? `
      <div class="ai-followups-wrap">
        <div class="small muted" style="font-weight:600;margin-bottom:8px">${svgIcon("sparkles", 14)} أسئلة متابعة مقترحة (اضغط للسؤال فورًا):</div>
        <div class="ai-followups">
          ${followUps.map((fq) => o.context === "docs"
            ? `<a class="ai-followup-chip" href="#/docs?q=${encodeURIComponent(fq)}">${svgIcon("search", 13)}<span>${esc(fq)}</span></a>`
            : `<button type="button" class="ai-followup-chip" data-action="ai-ask-followup" data-q="${esc(fq)}">${svgIcon("sparkles", 13)}<span>${esc(fq)}</span></button>`
          ).join("")}
        </div>
      </div>` : "";

    const disclaimerHtml = analysis.disclaimer ? `
      <p class="ai-disclaimer">${svgIcon("info", 14)}<span>${esc(analysis.disclaimer)}</span></p>` : "";

    return `
      <section class="ai-analysis-card">
        <div class="ai-card-header">
          <div style="flex:1 1 320px;min-width:0">
            <div class="ai-card-kicker">${svgIcon("sparkles", 14)}<span>تحليل المستشار الذكي — RULE BRIDGE AI</span></div>
            <h2 class="ai-card-title">${esc(title)}</h2>
            <div class="ai-card-meta-row">
              <span class="chip ${isLive ? "ok" : "info"}">
                ${svgIcon(isLive ? "zap" : "cpu", 12)} <span>${esc(engineLabel)}</span>
              </span>
              ${domainChip}
              ${analysis.latency_ms ? `<span class="chip num" dir="ltr">${esc(analysis.latency_ms)} ms</span>` : ""}
            </div>
          </div>
          <div class="ai-card-actions no-print">
            ${showPublicAiConfigButton()
              ? `<button type="button" class="btn xs ghost" data-action="open-ai-settings">
                   ${svgIcon("sliders", 13)} إعدادات محرك الـ AI
                 </button>`
              : ""}
            ${openFullChatBtn}
          </div>
        </div>

        <div class="ai-card-body">
          ${fallbackHtml}
          ${analysis.direct_answer ? `
            <div class="ai-direct-answer">
              <div class="ai-direct-answer-label">${svgIcon("sparkles", 14)} الإجابة المباشرة</div>
              <div>${esc(analysis.direct_answer)}</div>
            </div>` : ""}
          ${casesHtml}
          ${checklistHtml}
          ${stepsHtml}
          ${feesHtml}
          ${condsHtml}
          ${tipsHtml}
          ${authorityHtml}
          ${relatedHtml}
          ${followUpsHtml}
          ${disclaimerHtml}
        </div>
      </section>`;
  }

  function renderAiFooterStatus() {
    const el = $("#ai-footer-status");
    if (!el) return;
    const st = state.aiStatus;
    if (!st) {
      el.innerHTML = `<button type="button" class="footer-ai-btn" data-action="open-ai-settings">${svgIcon("cpu", 13)}<span>محرك الـ AI</span></button>`;
      return;
    }
    const isLive = Boolean(st.is_live_ai);
    const shortLbl = isLive ? (st.active_engine_label || "Gemini AI الحي") : "RAG مصري مدمج";
    if (st.can_edit_config === false) {
      el.innerHTML = `
        <span class="footer-ai-btn ${isLive ? "live" : ""}" style="cursor:default">
          ${svgIcon(isLive ? "zap" : "cpu", 13)}
          <span>محرك الـ AI: ${esc(shortLbl)}</span>
        </span>`;
      return;
    }
    el.innerHTML = `
      <button type="button" class="footer-ai-btn ${isLive ? "live" : ""}" data-action="open-ai-settings" title="إعدادات محرك الذكاء الاصطناعي">
        ${svgIcon(isLive ? "zap" : "cpu", 13)}
        <span>محرك الـ AI: ${esc(shortLbl)}</span>
      </button>`;
  }

  function updateAiFab(viewName) {
    const fab = $("#ai-fab");
    if (!fab) return;
    const isLive = Boolean(state.aiStatus && state.aiStatus.is_live_ai);
    const isLockedGuest = state.authRequired && !state.profile;
    fab.innerHTML = `${svgIcon("sparkles", 17)}<span>اسأل الـ AI</span>${isLive ? '<span class="ai-fab-dot" aria-hidden="true"></span>' : ""}`;
    fab.hidden = isLockedGuest || viewName === "ai" || viewName === "cv" || viewName === "verify" || viewName === "auth" || viewName === "admin" || viewName === "team";
  }

  async function fetchAiStatus(force) {
    if (state.aiStatus && !force) return state.aiStatus;
    try {
      state.aiStatus = await api("/api/ai/status", { skipAuth: true });
    } catch (e) {
      // احتفاظ بالوضع المدمج بصمت عند انقطاع الاتصال
    }
    renderAiFooterStatus();
    updateAiFab(parseHash().name);
    const heroBadge = $("#ai-hero-engine-badge");
    if (heroBadge && state.aiStatus) {
      const isLive = Boolean(state.aiStatus.is_live_ai);
      heroBadge.className = "chip " + (isLive ? "ok" : "info");
      heroBadge.innerHTML = `${svgIcon(isLive ? "zap" : "cpu", 13)} <span>${esc(state.aiStatus.active_engine_label || "المحرك الذكي المدمج")}</span>`;
    }
    return state.aiStatus;
  }

  function renderAiChatThreadHtml() {
    const turns = state.aiChat || [];
    if (!turns.length && !state.aiBusy) {
      return `
        <div class="card" style="text-align:center;padding:28px 20px;background:var(--surface-2)">
          <span class="ico-badge" style="width:52px;height:52px;margin:0 auto 10px">${svgIcon("sparkles", 24)}</span>
          <b style="display:block;font-size:1.05rem;margin-bottom:5px">مرحبًا بك في المستشار الذكي RULE BRIDGE AI</b>
          <p class="small muted" style="max-width:600px;margin:0 auto">
            اسأل بالعامية المصرية أو العربية الفصحى عن أي إجراء أو ورقة رسمية في مصر (مثل تغيير بيانات البطاقة أو بطاقة الخدمات المتكاملة أو نقل ملكية سيارة) أو عن الوظائف والتدريبات المجانية والكورسات والـ CV.
          </p>
        </div>`;
    }

    const modeLabelMap = {};
    AI_MODES.forEach((m) => { modeLabelMap[m.id] = m.label; });

    let html = turns.map((turn) => {
      if (turn.role === "user") {
        return `
          <div class="ai-msg-user-row">
            <div class="ai-msg-user">
              <div class="ai-msg-user-text">${esc(turn.text)}</div>
              <div class="ai-msg-user-meta">
                <span>${esc(modeLabelMap[turn.mode] || "تلقائي شامل")}</span>
                ${turn.ts ? `<span>${fmtDateTime(turn.ts)}</span>` : ""}
              </div>
            </div>
          </div>`;
      }
      if (turn.error) {
        return `
          <div class="ai-fallback-note">
            ${svgIcon("alert-triangle", 16)}
            <span>${esc(turn.error)}</span>
          </div>`;
      }
      return renderAiAnalysisCard(turn.data, {
        context: "chat",
        query: turn.query || "",
        scopeKey: "ai-turn-" + turn.id,
        careersList: state.careersList,
      });
    }).join("");

    if (state.aiBusy) {
      html += `
        <div class="ai-loading-card" aria-live="polite">
          <div style="display:flex;align-items:center;gap:10px;font-weight:700;color:var(--primary)">
            <div class="spinner"></div>
            <span>جارٍ التحليل عبر محرك RULE BRIDGE AI والبحث في قاعدة البيانات الحية…</span>
          </div>
          <div class="ai-skeleton-line" style="width:72%"></div>
          <div class="ai-skeleton-line" style="width:94%"></div>
          <div class="ai-skeleton-line" style="width:58%"></div>
        </div>`;
    }
    return html;
  }

  async function sendAiChatMessage(rawQuestion) {
    const q = String(rawQuestion || "").trim();
    if (!q || state.aiBusy) return;

    // بناء سجل آخر 6 أدوار مكتملة قبل إضافة السؤال الجديد
    const history = (state.aiChat || [])
      .filter((t) => !t.error)
      .slice(-6)
      .map((t) => {
        if (t.role === "user") {
          return { role: "user", content: String(t.text || "").slice(0, 2000) };
        }
        const summary = t.data
          ? ((t.data.understood_question ? t.data.understood_question + ": " : "") + (t.data.direct_answer || ""))
          : (t.text || "");
        return { role: "assistant", content: String(summary || "تمت الإجابة").slice(0, 2000) };
      })
      .filter((h) => h.content.trim().length > 0);

    const userTurn = {
      id: "u_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6),
      role: "user",
      text: q,
      mode: state.aiMode,
      ts: new Date().toISOString(),
    };
    state.aiChat.push(userTurn);
    state.aiBusy = true;
    saveAiChatHistory();

    const thread = $("#ai-chat-thread");
    const submitBtn = $("#ai-chat-submit");
    const inputEl = $("#ai-chat-input");
    if (submitBtn) submitBtn.disabled = true;
    if (inputEl) {
      inputEl.value = "";
      inputEl.disabled = true;
    }
    if (thread) {
      thread.innerHTML = renderAiChatThreadHtml();
      thread.lastElementChild && thread.lastElementChild.scrollIntoView({ behavior: "smooth", block: "end" });
    }

    try {
      const res = await api("/api/ai/ask", {
        method: "POST",
        body: {
          question: q,
          history: history,
          mode: state.aiMode,
        },
      });
      state.aiChat.push({
        id: "a_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6),
        role: "assistant",
        query: q,
        text: res.direct_answer || "",
        data: res,
        ts: new Date().toISOString(),
      });
    } catch (err) {
      state.aiChat.push({
        id: "e_" + Date.now(),
        role: "assistant",
        error: "تعذر إتمام التحليل الآن: " + err.message,
        ts: new Date().toISOString(),
      });
      toast(err.message, "err");
    } finally {
      state.aiBusy = false;
      saveAiChatHistory();
      if (submitBtn) submitBtn.disabled = false;
      if (inputEl) {
        inputEl.disabled = false;
        inputEl.focus();
      }
      const liveThread = $("#ai-chat-thread");
      if (liveThread) {
        liveThread.innerHTML = renderAiChatThreadHtml();
        const lastEl = liveThread.lastElementChild;
        if (lastEl) lastEl.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    }
  }

  async function openAiSettingsModal() {
    $("#modal-root").innerHTML = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal modal-lg">
          <div class="loading" style="padding:28px"><div class="spinner"></div>جارٍ قراءة حالة محرك الذكاء الاصطناعي…</div>
        </div>
      </div>`;

    let st;
    try {
      st = await api("/api/ai/status", { skipAuth: true });
      state.aiStatus = st;
      renderAiFooterStatus();
      updateAiFab(parseHash().name);
    } catch (err) {
      $("#modal-root").innerHTML = `
        <div class="modal-back" data-modal-backdrop="1">
          <div class="modal">
            <h3>إعدادات محرك الذكاء الاصطناعي</h3>
            <div class="ai-test-banner err">${svgIcon("alert-triangle", 17)}<span>${esc(err.message)}</span></div>
            <button type="button" class="btn ghost sm" data-action="close-modal">إغلاق</button>
          </div>
        </div>`;
      return;
    }

    const allowedModels = (Array.isArray(st.allowed_gemini_models) && st.allowed_gemini_models.length)
      ? st.allowed_gemini_models
      : DEFAULT_GEMINI_MODELS;
    const presets = Array.isArray(st.openai_presets) && st.openai_presets.length
      ? st.openai_presets
      : [
          { id: "groq", label: "Groq المجاني", base_url: "https://api.groq.com/openai/v1", default_model: "llama-3.3-70b-versatile" },
          { id: "openai", label: "OpenAI", base_url: "https://api.openai.com/v1", default_model: "gpt-4o-mini" },
          { id: "openrouter", label: "OpenRouter", base_url: "https://openrouter.ai/api/v1", default_model: "meta-llama/llama-3.3-70b-instruct:free" },
          { id: "deepseek", label: "DeepSeek", base_url: "https://api.deepseek.com/v1", default_model: "deepseek-chat" },
        ];
    const ollamaModels = Array.isArray(st.ollama_models) ? st.ollama_models : [];

    const providerOpts = [
      { id: "auto", title: "تلقائي ذكي (Auto)", desc: "يختار تلقائيًا: Gemini ثم OpenAI/Groq ثم Ollama المحلي ثم المحرك المصري المدمج." },
      { id: "gemini", title: "Google Gemini (الأفضل — مجاني عبر Google AI Studio)", desc: "يدعم الإخراج المهيكل وبحث جوجل الحي (Google Search Grounding) عبر موديلات Gemini الحالية." },
      { id: "openai_compat", title: "Groq / OpenAI / OpenRouter (متوافق مع OpenAI)", desc: "يدعم مفاتيح Groq المجانية السريعة أو OpenAI أو OpenRouter أو DeepSeek عبر HTTPS." },
      { id: "ollama", title: "Ollama محلي مجاني بدون إنترنت (127.0.0.1:11434)", desc: "تشغيل نماذج لغوية محليًا على جهازك بدون إرسال أي بيانات للخارج." },
      { id: "builtin", title: "المحرك الذكي المدمج (بدون مفتاح)", desc: "يعمل فورًا بدون أي مفتاح API اعتمادًا على 25+ دليلًا رسميًا مصريًا وSQLite RAG الحي." },
    ];

    const gemModelLabel = (m) => m === "gemini-helium" ? "gemini-helium (الافتراضي الأسرع)" : m;

    const modalHtml = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal modal-lg">
          <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;margin-bottom:12px">
            <div>
              <h3 style="display:flex;align-items:center;gap:7px">${svgIcon("sliders", 19)}<span>إعدادات محرك الذكاء الاصطناعي — RULE BRIDGE 4.1</span></h3>
              <p class="small muted" style="margin:2px 0 0">لا يتم عرض أي مفتاح API خام في الواجهة أبدًا (معاينة مقنّعة فقط)، وتُحفظ الإعدادات محليًا على الخادم.</p>
            </div>
            <button type="button" class="btn xs ghost" data-action="close-modal">إغلاق</button>
          </div>

          <div class="ai-status-summary">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
              <span class="small" style="font-weight:700">المحرك النشط حاليًا:</span>
              <span class="chip ${st.is_live_ai ? "ok" : "info"}">
                ${svgIcon(st.is_live_ai ? "zap" : "cpu", 13)} <span>${esc(st.active_engine_label)}</span>
              </span>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
              <span class="chip ${st.gemini_configured ? "ok" : ""}">
                ${svgIcon("key", 12)} Gemini: ${st.gemini_configured ? `<span dir="ltr">${esc(st.gemini_key_preview || "محفوظ")}</span>` : "غير مضبوط"}
              </span>
              <span class="chip ${st.openai_configured ? "ok" : ""}">
                ${svgIcon("key", 12)} OpenAI/Groq: ${st.openai_configured ? `<span dir="ltr">${esc(st.openai_key_preview || "محفوظ")}</span>` : "غير مضبوط"}
              </span>
              <span class="chip ${st.ollama_available ? "ok" : ""}">
                ${svgIcon("server", 12)} Ollama المحلي: ${st.ollama_available ? "متصل (" + ollamaModels.length + " موديلات)" : "غير مشغّل"}
              </span>
            </div>
          </div>

          <form id="ai-settings-form" autocomplete="off">
            <div class="small muted" style="font-weight:700;margin-bottom:7px">اختر مزود الذكاء الاصطناعي:</div>
            <div class="ai-provider-grid">
              ${providerOpts.map((po) => `
                <label class="ai-provider-opt ${st.provider === po.id ? "active" : ""}" data-ai-prov-card="${esc(po.id)}">
                  <input type="radio" name="ai_provider" value="${esc(po.id)}" ${st.provider === po.id ? "checked" : ""} />
                  <div>
                    <b style="display:block;font-size:0.88rem">${esc(po.title)}</b>
                    <span class="small muted" style="font-size:0.77rem">${esc(po.desc)}</span>
                  </div>
                </label>`).join("")}
            </div>

            <!-- إعدادات Google Gemini -->
            <div class="ai-cfg-section" id="ai-sec-gemini">
              <h4>
                <span>${svgIcon("sparkles", 15)} إعدادات Google Gemini</span>
                <a class="btn xs soft" href="https://aistudio.google.com/apikey" target="_blank" rel="noopener noreferrer">
                  ${svgIcon("external-link", 12)} احصل على مفتاح مجاني
                </a>
              </h4>
              <div class="form-grid">
                <div class="field">
                  <label for="ai-gemini-model">الموديل المعتمد (Gemini الحالي)</label>
                  <select id="ai-gemini-model">
                    ${allowedModels.map((m) => `<option value="${esc(m)}" ${st.gemini_model === m ? "selected" : ""}>${esc(gemModelLabel(m))}</option>`).join("")}
                  </select>
                </div>
                <div class="field">
                  <label for="ai-gemini-key">مفتاح Gemini API</label>
                  <input id="ai-gemini-key" type="password" dir="ltr" value="" autocomplete="new-password"
                         placeholder="${st.gemini_configured ? "محفوظ (" + esc(st.gemini_key_preview) + ") — اتركه فارغًا للإبقاء عليه" : "أدخل مفتاح Gemini المجاني (AIza...)"}" />
                </div>
                <div class="field full" style="flex-direction:row;gap:18px;flex-wrap:wrap;align-items:center">
                  <label class="switch-row">
                    <input type="checkbox" id="ai-use-search" ${st.use_google_search ? "checked" : ""} />
                    <span>تفعيل بحث جوجل الحي (Google Search Grounding) لتوثيق الإجابات</span>
                  </label>
                  ${st.gemini_key_source === "config" ? `
                    <label class="switch-row" style="color:var(--danger)">
                      <input type="checkbox" id="ai-clear-gemini" />
                      <span>مسح المفتاح المحفوظ</span>
                    </label>` : ""}
                </div>
              </div>
            </div>

            <!-- إعدادات المزود المتوافق مع OpenAI -->
            <div class="ai-cfg-section" id="ai-sec-openai">
              <h4><span>${svgIcon("globe", 15)} إعدادات Groq / OpenAI / OpenRouter</span></h4>
              <div class="ai-preset-row">
                <span class="small muted" style="font-weight:600;align-self:center">تعبئة سريعة:</span>
                ${presets.map((pr) => `
                  <button type="button" class="btn xs soft" data-ai-preset-url="${esc(pr.base_url)}" data-ai-preset-model="${esc(pr.default_model)}">
                    ${esc(pr.label)}
                  </button>`).join("")}
              </div>
              <div class="form-grid">
                <div class="field">
                  <label for="ai-openai-url">Base URL (HTTPS فقط)</label>
                  <input id="ai-openai-url" dir="ltr" value="${esc(st.openai_base_url || "https://api.groq.com/openai/v1")}" placeholder="https://api.groq.com/openai/v1" />
                </div>
                <div class="field">
                  <label for="ai-openai-model">اسم الموديل (Model)</label>
                  <input id="ai-openai-model" dir="ltr" value="${esc(st.openai_model || "llama-3.3-70b-versatile")}" placeholder="llama-3.3-70b-versatile" />
                </div>
                <div class="field full">
                  <label for="ai-openai-key">مفتاح API للمزود</label>
                  <input id="ai-openai-key" type="password" dir="ltr" value="" autocomplete="new-password"
                         placeholder="${st.openai_configured ? "محفوظ (" + esc(st.openai_key_preview) + ") — اتركه فارغًا للإبقاء عليه" : "gsk_... أو sk-..."}" />
                </div>
                ${st.openai_key_source === "config" ? `
                  <div class="field full">
                    <label class="switch-row" style="color:var(--danger)">
                      <input type="checkbox" id="ai-clear-openai" />
                      <span>مسح مفتاح المزود المحفوظ</span>
                    </label>
                  </div>` : ""}
              </div>
            </div>

            <!-- إعدادات Ollama المحلي -->
            <div class="ai-cfg-section" id="ai-sec-ollama">
              <h4>
                <span>${svgIcon("server", 15)} إعدادات Ollama المحلي (بدون إنترنت)</span>
                <span class="chip ${st.ollama_available ? "ok" : ""}">${st.ollama_available ? "متصل الآن" : "غير مشغّل حاليًا"}</span>
              </h4>
              <div class="form-grid">
                <div class="field">
                  <label for="ai-ollama-url">رابط Ollama المحلي (127.0.0.1 / localhost)</label>
                  <input id="ai-ollama-url" dir="ltr" value="${esc(st.ollama_url || "http://127.0.0.1:11434")}" placeholder="http://127.0.0.1:11434" />
                </div>
                <div class="field">
                  <label for="ai-ollama-model">موديل Ollama</label>
                  <input id="ai-ollama-model" dir="ltr" value="${esc(st.ollama_model || "qwen2.5:7b")}" placeholder="qwen2.5:7b" />
                </div>
              </div>
              ${ollamaModels.length ? `
                <div class="ai-preset-row" style="margin-top:10px;margin-bottom:0">
                  <span class="small muted" style="font-weight:600;align-self:center">موديلات مكتشفة على جهازك:</span>
                  ${ollamaModels.slice(0, 6).map((om) => `
                    <button type="button" class="btn xs ghost" data-ai-ollama-pick="${esc(om)}">${esc(om)}</button>`).join("")}
                </div>` : ""}
            </div>

            <!-- توضيح المحرك المدمج -->
            <div class="ai-cfg-section" id="ai-sec-builtin" style="background:var(--primary-soft);border-color:#bfdbfe">
              <div class="small" style="font-weight:700;color:var(--ink)">
                ${svgIcon("cpu", 15)} <b>المحرك المصري الذكي المدمج:</b> يعمل فورًا بدون أي مفتاح API اعتمادًا على 25+ دليلًا تفصيليًا للأوراق الرسمية في مصر والبحث الحي في قاعدة بيانات SQLite (القواعد، الوظائف، التدريبات، الشركات الموثّقة).
              </div>
            </div>

            <div id="ai-test-result"></div>

            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:14px">
              <button type="button" class="btn teal sm" id="btn-ai-test">
                ${svgIcon("zap", 15)} اختبار الاتصال الآن
              </button>
              <button type="submit" class="btn ok sm" id="btn-ai-save">
                ${svgIcon("check-circle", 15)} حفظ الإعدادات
              </button>
              <button type="button" class="btn ghost sm" data-action="close-modal">إغلاق</button>
            </div>
          </form>
        </div>
      </div>`;

    $("#modal-root").innerHTML = modalHtml;

    const form = $("#ai-settings-form");
    const syncSectionVisibility = () => {
      const checked = $("input[name='ai_provider']:checked", form);
      const prov = checked ? checked.value : "auto";
      $$("[data-ai-prov-card]", form).forEach((el) => {
        el.classList.toggle("active", el.dataset.aiProvCard === prov);
      });
      const showAllLive = prov === "auto";
      $("#ai-sec-gemini").style.display = (showAllLive || prov === "gemini") ? "block" : "none";
      $("#ai-sec-openai").style.display = (showAllLive || prov === "openai_compat") ? "block" : "none";
      $("#ai-sec-ollama").style.display = (showAllLive || prov === "ollama") ? "block" : "none";
      $("#ai-sec-builtin").style.display = (prov === "builtin") ? "block" : "none";
    };

    $$("input[name='ai_provider']", form).forEach((r) => r.addEventListener("change", syncSectionVisibility));
    syncSectionVisibility();

    $$("[data-ai-preset-url]", form).forEach((btn) => {
      btn.addEventListener("click", () => {
        $("#ai-openai-url").value = btn.dataset.aiPresetUrl || "";
        $("#ai-openai-model").value = btn.dataset.aiPresetModel || "";
        toast("تمت تعبئة إعدادات " + btn.textContent.trim(), "ok");
      });
    });

    $$("[data-ai-ollama-pick]", form).forEach((btn) => {
      btn.addEventListener("click", () => {
        $("#ai-ollama-model").value = btn.dataset.aiOllamaPick || "";
      });
    });

    const collectPayload = (forTest) => {
      const checked = $("input[name='ai_provider']:checked", form);
      const prov = checked ? checked.value : "auto";
      const payload = { provider: prov };

      if (prov === "auto" || prov === "gemini") {
        payload.gemini_model = $("#ai-gemini-model").value;
        const gKey = $("#ai-gemini-key").value.trim();
        if (gKey) payload.gemini_api_key = gKey;
        if (!forTest) {
          payload.use_google_search = $("#ai-use-search").checked;
          const clearG = $("#ai-clear-gemini");
          if (clearG && clearG.checked) payload.clear_gemini_key = true;
        }
      }

      if (prov === "auto" || prov === "openai_compat") {
        const oUrl = $("#ai-openai-url").value.trim();
        const oMod = $("#ai-openai-model").value.trim();
        if (oUrl) payload.openai_base_url = oUrl;
        if (oMod) payload.openai_model = oMod;
        const oKey = $("#ai-openai-key").value.trim();
        if (oKey) payload.openai_api_key = oKey;
        if (!forTest) {
          const clearO = $("#ai-clear-openai");
          if (clearO && clearO.checked) payload.clear_openai_key = true;
        }
      }

      if (prov === "auto" || prov === "ollama") {
        const olUrl = $("#ai-ollama-url").value.trim();
        const olMod = $("#ai-ollama-model").value.trim();
        if (olUrl) payload.ollama_url = olUrl;
        if (olMod) payload.ollama_model = olMod;
      }

      return payload;
    };

    const testBtn = $("#btn-ai-test");
    if (testBtn) {
      testBtn.addEventListener("click", async () => {
        const resWrap = $("#ai-test-result");
        testBtn.disabled = true;
        if (resWrap) {
          resWrap.innerHTML = '<div class="ai-test-banner" style="background:var(--surface-2);border:1px solid var(--line)"><div class="spinner" style="width:18px;height:18px"></div><span>جارٍ اختبار الاتصال الحي بمحرك الذكاء الاصطناعي…</span></div>';
        }
        try {
          const res = await api("/api/ai/test", {
            method: "POST",
            body: collectPayload(true),
          });
          if (resWrap) {
            resWrap.innerHTML = `
              <div class="ai-test-banner ${res.ok ? "ok" : "err"}">
                ${svgIcon(res.ok ? "check-circle" : "x-circle", 18)}
                <div>
                  <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:3px">
                    <b>${res.ok ? "نجح الاتصال بالمحرك" : "تعذر الاتصال بالمحرك"}</b>
                    <span class="chip num" dir="ltr">${esc(res.latency_ms)} ms</span>
                    ${res.model ? `<span class="chip" dir="ltr">${esc(res.model)}</span>` : ""}
                  </div>
                  <div>${esc(res.message)}</div>
                </div>
              </div>`;
          }
        } catch (err) {
          if (resWrap) {
            resWrap.innerHTML = `<div class="ai-test-banner err">${svgIcon("alert-triangle", 18)}<span>${esc(err.message)}</span></div>`;
          }
        } finally {
          testBtn.disabled = false;
        }
      });
    }

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const saveBtn = $("#btn-ai-save");
      if (saveBtn) saveBtn.disabled = true;
      try {
        const updated = await api("/api/ai/config", {
          method: "PUT",
          body: collectPayload(false),
        });
        state.aiStatus = updated;
        renderAiFooterStatus();
        updateAiFab(parseHash().name);
        const heroBadge = $("#ai-hero-engine-badge");
        if (heroBadge) {
          const isLive = Boolean(updated.is_live_ai);
          heroBadge.className = "chip " + (isLive ? "ok" : "info");
          heroBadge.innerHTML = `${svgIcon(isLive ? "zap" : "cpu", 13)} <span>${esc(updated.active_engine_label)}</span>`;
        }
        $("#modal-root").innerHTML = "";
        toast(updated.notice ? ("تم حفظ الإعدادات — " + updated.notice) : "تم حفظ إعدادات محرك الـ AI بنجاح!", "ok");
        const curRoute = parseHash();
        if (curRoute.name === "docs" && (curRoute.query.q || "").trim()) {
          render();
        }
      } catch (err) {
        if (saveBtn) saveBtn.disabled = false;
        toast(err.message, "err");
      }
    });
  }

  // =========================================================================
  // RULE BRIDGE v5.0 — المحرك الذكي الموحّد (Guided Progressive Workspace)
  // =========================================================================

  function renderVerifiedLiveJobCard(j) {
    const isExt = Boolean(j.is_external);
    const sourceCls = isExt ? "ext" : "local";
    const skills = (j.skills || []).slice(0, 5);
    return `
      <article class="live-job-card" data-live-job-id="${esc(j.id)}">
        <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap">
          <div style="flex:1 1 220px;min-width:0">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:6px">
              <span class="live-source-pill ${sourceCls}">
                ${svgIcon(isExt ? "globe" : "shield-check", 12)}
                <span>${esc(j.source_label || (isExt ? j.source : "موثّقة على RULE BRIDGE"))}</span>
              </span>
              ${j.work_mode_label ? `<span class="chip">${esc(j.work_mode_label)}</span>` : ""}
              ${j.already_applied ? `<span class="chip ok">${svgIcon("check-circle", 12)} تم التقديم</span>` : ""}
            </div>
            <h3 style="margin:0;font-size:1.05rem;font-weight:700;color:var(--ink);line-height:1.38">${esc(j.title)}</h3>
            <div class="small muted" style="font-weight:600;margin-top:3px">
              ${esc(j.company_name)} · ${esc(j.location || "عن بُعد / مصر")}
            </div>
          </div>
          ${j.salary_range ? `<span class="chip ok" style="font-weight:700">${esc(j.salary_range)}</span>` : ""}
        </div>

        ${j.description ? `<p class="job-card-desc" style="margin:0">${esc(j.description)}</p>` : ""}

        ${skills.length ? `
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            ${skills.map((sk) => `<span class="chip">${esc(sk)}</span>`).join("")}
          </div>` : ""}

        <div class="live-job-actions">
          <button type="button" class="btn sm" data-action="live-direct-apply" data-job-id="${esc(j.id)}">
            ${svgIcon("external-link", 14)} <span>تقديم مباشر</span>
          </button>
          <button type="button" class="btn ok sm" data-action="live-start-ai-exam" data-job-id="${esc(j.id)}">
            ${svgIcon("award", 14)} <span>اختبار بالـ AI</span>
          </button>
          <button type="button" class="btn soft sm" data-action="live-open-ai-course" data-job-id="${esc(j.id)}">
            ${svgIcon("play-circle", 14)} <span>كورس التأهيل</span>
          </button>
        </div>
      </article>`;
  }

  function renderSeekerJobsStageHtml() {
    const ws = state.ws;
    const res = ws.lastLiveSearch;
    const quickRoles = ["Frontend Developer", "Backend Python", "Data Analyst", "Flutter Developer", "محاسب مالي", "UI/UX Designer", "QA Engineer"];

    let resultsHtml = "";
    if (!res) {
      resultsHtml = `
        <div class="card nova-empty-stage-card" style="background:var(--surface-2);border-style:dashed;text-align:center;padding:28px 22px;position:relative">
          <div class="nova-corner-anchor">
            <button type="button" class="nova-launch-btn" data-action="open-nova" aria-label="محادثة صوتية مع مسؤول التوظيف الذكي نوفا (اختصار Alt+V)">
              <span class="nova-mini-orb">
                <img src="assets/nova-avatar.jpg" alt="NOVA" />
                <span class="nova-mini-dot"></span>
              </span>
              <span class="nova-launch-copy">
                <b>محادثة مع مسؤول التوظيف الذكي</b>
                <span>NOVA · صوت تفاعلي مباشر (Alt+V)</span>
              </span>
              <span class="nova-launch-mic">${svgIcon("mic", 15)}</span>
            </button>
          </div>
          <span class="ico-badge" style="width:52px;height:52px;margin:0 auto 10px">${svgIcon("search", 24)}</span>
          <b style="display:block;font-size:1.05rem;margin-bottom:6px">اكتب اسم الوظيفة التي تبحث عنها الآن</b>
          <p class="small muted" style="max-width:560px;margin:0 auto 14px">
            سيقوم محرك الذكاء الاصطناعي بفحص الإعلانات الحقيقية المنشورة فعليًا على RULE BRIDGE (شركات مصر) و4 منصات توظيف عالمية حية — بدون أي روابط عشوائية.
          </p>
          <div style="display:flex;gap:7px;flex-wrap:wrap;justify-content:center">
            ${quickRoles.map((r) => `
              <button type="button" class="btn xs soft" data-action="pick-alt-job-query" data-query="${esc(r)}">
                ${svgIcon("search", 12)} ${esc(r)}
              </button>`).join("")}
          </div>
        </div>`;
    } else if (res.found_exact && (res.jobs || []).length) {
      const insight = res.analysis && res.analysis.market_insight_ar;
      resultsHtml = `
        <div class="card" style="padding:14px 18px;margin-bottom:16px;background:linear-gradient(135deg,#f8fbff,#f0fdfa);border-color:#bfdbfe">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <span class="chip ok">${svgIcon("check-circle", 13)} <span class="num">${res.total_count}</span> إعلان حقيقي منشور لـ «${esc(res.query)}»</span>
              ${res.local_count ? `<span class="chip info">${res.local_count} في شركات مصر</span>` : ""}
              ${res.external_count ? `<span class="chip teal">${res.external_count} على منصات عالمية حية</span>` : ""}
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
              <button type="button" class="btn xs soft" data-action="launch-ai-course-for-query" data-query="${esc(res.query)}">
                ${svgIcon("play-circle", 13)} أعدّ لي كورس تأهيلي لهذا المجال
              </button>
              <button type="button" class="btn xs ok" data-action="launch-ai-exam-for-query" data-query="${esc(res.query)}">
                ${svgIcon("award", 13)} اختبرني الآن بالـ AI
              </button>
            </div>
          </div>
          ${insight ? `<div class="small muted" style="margin-top:8px">${svgIcon("sparkles", 13)} ${esc(insight)}</div>` : ""}
          <div class="small muted" style="margin-top:6px;font-size:0.74rem">
            المصادر التي تم فحصها حيًا: ${(res.sources_checked || []).map(esc).join(" · ")}
          </div>
        </div>

        <div class="jobs-grid">
          ${res.jobs.map(renderVerifiedLiveJobCard).join("")}
        </div>`;
    } else {
      const alts = res.alternatives || [];
      resultsHtml = `
        <section class="card" style="border:1.5px solid #fde68a;background:#fffdf5">
          <div style="display:flex;align-items:flex-start;gap:12px;margin-bottom:14px">
            <span class="ico-badge warn">${svgIcon("alert-triangle", 20)}</span>
            <div>
              <h3 style="margin:0 0 4px;font-size:1.08rem;color:var(--ink)">لا توجد إعلانات نشطة مطابقة حاليًا لـ «${esc(res.query)}»</h3>
              <p class="small muted" style="margin:0;line-height:1.65">${esc(res.no_results_message || "لم نجد إعلانًا فعليًا منشورًا لهذا التخصص الآن — لا نعرض روابط عشوائية غير حقيقية.")}</p>
            </div>
          </div>

          <div style="font-weight:700;font-size:0.93rem;color:var(--ink);display:flex;align-items:center;gap:6px">
            ${svgIcon("sparkles", 16)}
            <span>هل تحب أن أجلب لك فرصًا حقيقية في أحد هذه المجالات البديلة القريبة؟</span>
          </div>

          <div class="alt-fields-grid">
            ${alts.map((alt) => `
              <button type="button" class="alt-field-btn" data-action="pick-alt-job-query" data-query="${esc(alt.query || alt.title_en)}">
                <span class="chip info">${svgIcon("target", 12)} مجال بديل مقترح بالـ AI</span>
                <b style="font-size:0.95rem;color:var(--ink)">${esc(alt.title_ar || alt.title_en)}</b>
                <span class="small muted" style="line-height:1.5">${esc(alt.reason_ar || "")}</span>
                <span style="margin-top:auto;font-size:0.8rem;font-weight:700;color:var(--primary)">ابحث في هذا المجال ←</span>
              </button>`).join("")}
          </div>

          <div style="margin-top:16px;padding-top:14px;border-top:1px solid #fde68a;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
            <span class="small muted">أو ابدأ بتجهيز نفسك لهذا المجال الآن:</span>
            <button type="button" class="btn xs teal" data-action="launch-ai-course-for-query" data-query="${esc(res.query)}">
              ${svgIcon("play-circle", 13)} إنشاء كورس تأهيلي بالـ AI لـ «${esc(res.query)}»
            </button>
            <button type="button" class="btn xs ok" data-action="launch-ai-exam-for-query" data-query="${esc(res.query)}">
              ${svgIcon("award", 13)} إجراء اختبار بالـ AI لـ «${esc(res.query)}»
            </button>
          </div>
        </section>`;
    }

    return `
      <section class="focused-stage-card">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:12px">
          <div>
            <h2 style="margin:0;font-size:1.15rem;font-weight:700;display:flex;align-items:center;gap:8px">
              ${svgIcon("briefcase", 19)} <span>ابحث عن وظيفة منشورة فعليًا الآن</span>
            </h2>
            <div class="small muted">يعرض فقط الوظائف المفتوحة حاليًا مع 3 خيارات فورية: تقديم مباشر، اختبار AI، أو كورس تأهيلي.</div>
          </div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            ${res ? `
              <button type="button" class="nova-launch-btn is-compact" data-action="open-nova" title="محادثة صوتية مع NOVA">
                <span class="nova-mini-orb"><img src="assets/nova-avatar.jpg" alt="NOVA" /><span class="nova-mini-dot"></span></span>
                <span class="nova-launch-copy"><b>محادثة مع NOVA</b></span>
                <span class="nova-launch-mic">${svgIcon("mic", 14)}</span>
              </button>
              <button type="button" class="btn xs ghost" data-action="clear-live-search">بحث جديد</button>` : ""}
          </div>
        </div>

        <form id="live-job-search-form">
          <div class="focused-search-row">
            <input id="live-job-query-input" type="search" required value="${esc(ws.lastJobQuery || "")}"
                   placeholder="اكتب المسمى الوظيفي المطلوب… مثل: Frontend Developer، محاسب، Flutter، Data Analyst، QA" />
            <button class="btn" type="submit" id="btn-live-job-submit">
              ${svgIcon("search", 17)} <span>بحث حي وموثّق بالـ AI</span>
            </button>
          </div>
          <div style="margin-top:10px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
            <label class="switch-row" style="font-size:0.84rem">
              <input type="checkbox" id="live-job-remote-only" ${ws.lastRemoteOnly ? "checked" : ""} />
              <span>وظائف أونلاين (عن بُعد / Remote) فقط</span>
            </label>
            <a class="small" href="#/jobs" style="font-weight:600">تصفح دليل الوظائف والتدريبات المصرية الكامل ←</a>
          </div>
        </form>
      </section>

      <div id="live-jobs-results-root">${resultsHtml}</div>`;
  }

  function renderSeekerCourseStageHtml() {
    const ws = state.ws;
    const pl = ws.lastCoursePlaylist;
    const quickCourses = ["Frontend Developer", "Full Stack Developer", "Flutter Mobile", "Data Analyst", "UI/UX Designer", "Cybersecurity", "Digital Marketing"];

    let bodyHtml = "";
    if (!pl || !(pl.modules || []).length) {
      bodyHtml = `
        <div class="card" style="background:var(--surface-2);border-style:dashed;text-align:center;padding:30px 20px">
          <span class="ico-badge teal" style="width:52px;height:52px;margin:0 auto 10px">${svgIcon("play-circle", 24)}</span>
          <b style="display:block;font-size:1.05rem;margin-bottom:6px">ابنِ كورس تأهيلي كامل (Roadmap + Playlist) بالـ AI</b>
          <p class="small muted" style="max-width:580px;margin:0 auto 14px">
            اكتب الوظيفة التي تستهدفها ليقوم الذكاء الاصطناعي ببناء خارطة طريق مرتّبة وتجميع أفضل فيديوهات الشرح في قائمة تشغيل جاهزة للمشاهدة داخل المنصة، يتبعها اختبار AI معتمد!
          </p>
          <div style="display:flex;gap:7px;flex-wrap:wrap;justify-content:center">
            ${quickCourses.map((c) => `
              <button type="button" class="btn xs soft" data-action="launch-ai-course-for-query" data-query="${esc(c)}">
                ${svgIcon("play-circle", 12)} ${esc(c)}
              </button>`).join("")}
          </div>
        </div>`;
    } else {
      const mods = pl.modules;
      const activeModIdx = Math.max(0, Math.min(mods.length - 1, Number(ws.activeCourseModIdx || 0)));
      const curMod = mods[activeModIdx];
      const modVids = curMod.videos || [];
      const activeVidIdx = Math.max(0, Math.min(Math.max(0, modVids.length - 1), Number(ws.activeCourseVidIdx || 0)));
      const curVid = modVids[activeVidIdx] || null;
      const doneSet = new Set(getDoneSkills(pl.playlist_id));
      const doneCnt = mods.filter((m) => doneSet.has(m.key)).length;
      const pct = Math.round((doneCnt / mods.length) * 100);
      const embedSrc = curVid ? safeUrl(curVid.embed_url) : "";
      const watchUrl = curVid ? safeUrl(curVid.watch_url) : "";

      const playlistItemsHtml = mods.map((m, idx) => {
        const isDone = doneSet.has(m.key);
        const isAct = idx === activeModIdx;
        return `
          <button type="button" class="ai-pl-item ${isAct ? "active" : ""} ${isDone ? "done" : ""}"
                  data-action="ai-pl-select-mod" data-mod-idx="${idx}">
            <span class="skill-step-num" style="${isAct ? "background:var(--primary);color:#fff" : (isDone ? "background:var(--ok);color:#fff" : "")}">
              ${isDone ? svgIcon("check", 13) : m.order}
            </span>
            <div style="flex:1 1 auto;min-width:0">
              <div style="font-weight:700;font-size:0.89rem;color:var(--ink)">${esc(m.title_ar)}</div>
              <div class="small muted" style="font-size:0.76rem;line-height:1.45">${esc(m.why_needed_ar)}</div>
              <div style="margin-top:5px;display:flex;gap:5px;flex-wrap:wrap">
                <span class="chip info">${svgIcon("clock", 11)} ${m.estimated_hours} ساعات</span>
                <span class="chip">${svgIcon("play-circle", 11)} ${(m.videos || []).length} فيديو</span>
                ${isDone ? '<span class="chip ok">مكتمل</span>' : ""}
              </div>
            </div>
          </button>`;
      }).join("");

      bodyHtml = `
        <section class="card" style="padding:20px 22px">
          <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px">
            <div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:5px">
                <span class="chip ${pl.ai_powered ? "ok" : "info"}">${svgIcon("sparkles", 12)} ${pl.ai_powered ? "خارطة طريق مولّدة بـ Gemini AI" : "خارطة تأهيل منظّمة"}</span>
                <span class="chip">${svgIcon("layers", 12)} ${pl.modules_count} مراحل مرتّبة</span>
                <span class="chip">${svgIcon("clock", 12)} ${pl.total_hours} ساعة (~${pl.estimated_weeks} أسابيع)</span>
              </div>
              <h2 style="margin:0;font-size:1.22rem;font-weight:700">${esc(pl.role_title_ar)}</h2>
              ${pl.overview_ar ? `<p class="small muted" style="margin:4px 0 0">${esc(pl.overview_ar)}</p>` : ""}
            </div>
            <button type="button" class="btn ok" data-action="launch-ai-exam-from-course">
              ${svgIcon("award", 16)} <span>إجراء اختبار التأهيل بالـ AI</span>
            </button>
          </div>

          <div style="margin-bottom:16px">
            <div style="display:flex;justify-content:space-between;font-size:0.82rem;font-weight:700;margin-bottom:5px">
              <span>تقدمك في خطة الكورس: ${doneCnt} من ${mods.length} مراحل</span>
              <span class="num">${pct}%</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill ${pct === 100 ? "ok" : ""}" style="width:${pct}%"></div>
            </div>
          </div>

          <div class="ai-playlist-layout">
            <!-- مشغّل الفيديو المدمج -->
            <div class="video-stage">
              ${embedSrc
                ? `<div class="video-aspect">
                     <iframe src="${esc(embedSrc)}" title="${esc(curVid.title)}"
                             referrerpolicy="strict-origin-when-cross-origin"
                             allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                             allowfullscreen></iframe>
                   </div>`
                : '<div class="empty"><b>لا يوجد فيديو مدمج لهذه المرحلة حاليًا</b></div>'}
              <div class="video-body">
                <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap">
                  <div>
                    <span class="chip info">المرحلة ${curMod.order} من ${mods.length} · ${esc(curMod.title_ar)}</span>
                    <h3 style="margin:6px 0 3px;font-size:1rem">${esc(curVid ? curVid.title : curMod.title_ar)}</h3>
                    <div class="small muted">${esc(curVid ? (curVid.instructor + (curVid.duration ? " · " + curVid.duration : "")) : curMod.why_needed_ar)}</div>
                  </div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap">
                    <button type="button" class="btn xs ${doneSet.has(curMod.key) ? "ok" : "soft"}" data-action="ai-pl-toggle-done" data-skill-key="${esc(curMod.key)}">
                      ${svgIcon("check-circle", 13)} ${doneSet.has(curMod.key) ? "أنهيت المرحلة" : "علّم كمكتملة"}
                    </button>
                    ${watchUrl ? `<a class="btn xs ghost" href="${esc(watchUrl)}" target="_blank" rel="noopener noreferrer">${svgIcon("external-link", 13)} يوتيوب</a>` : ""}
                  </div>
                </div>

                ${(curMod.topics || []).length ? `
                  <div style="margin-top:12px;display:flex;gap:6px;flex-wrap:wrap;align-items:center">
                    <span class="small muted" style="font-weight:700">ما ستتعلمه هنا:</span>
                    ${curMod.topics.map((t) => `<span class="chip">${esc(t)}</span>`).join("")}
                  </div>` : ""}

                ${modVids.length > 1 ? `
                  <div style="margin-top:12px;display:flex;gap:7px;flex-wrap:wrap">
                    ${modVids.map((v, vi) => `
                      <button type="button" class="btn xs ${vi === activeVidIdx ? "" : "ghost"}" data-action="ai-pl-select-vid" data-vid-idx="${vi}">
                        ${svgIcon("play-circle", 12)} شرح #${vi + 1}: ${esc((v.instructor || "يوتيوب").slice(0, 22))}
                      </button>`).join("")}
                  </div>` : ""}

                <div style="margin-top:14px;padding-top:12px;border-top:1px solid var(--line);display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap">
                  <button type="button" class="btn xs ghost" data-action="ai-pl-step" data-dir="-1" ${activeModIdx === 0 ? "disabled" : ""}>← المرحلة السابقة</button>
                  <button type="button" class="btn xs soft" data-action="ai-pl-step" data-dir="1" ${activeModIdx >= mods.length - 1 ? "disabled" : ""}>المرحلة التالية →</button>
                </div>
              </div>
            </div>

            <!-- قائمة التشغيل المرتّبة (Playlist Sidebar) -->
            <div>
              <div class="small muted" style="font-weight:700;margin-bottom:8px;display:flex;align-items:center;gap:6px">
                ${svgIcon("layers", 15)} <span>قائمة التشغيل المرتّبة (Roadmap Playlist)</span>
              </div>
              <div class="ai-playlist-sidebar">${playlistItemsHtml}</div>
            </div>
          </div>

          <div class="ai-pl-cta-bar">
            <div>
              <b style="display:block;font-size:0.98rem;color:var(--ink)">جاهز لاختبار مستواك بعد الكورس؟</b>
              <span class="small muted">سيولّد الـ AI اختبارًا عمليًا مبنيًا تحديدًا على وحدات هذا الكورس، وبمجرد اجتيازه يمكنك بناء Basic ATS CV تلقائيًا بالنتيجة!</span>
            </div>
            <button type="button" class="btn ok" data-action="launch-ai-exam-from-course">
              ${svgIcon("award", 16)} <span>ابدأ الاختبار المولّد بالـ AI الآن ←</span>
            </button>
          </div>
        </section>`;
    }

    return `
      <section class="focused-stage-card">
        <div style="margin-bottom:12px">
          <h2 style="margin:0;font-size:1.15rem;font-weight:700;display:flex;align-items:center;gap:8px">
            ${svgIcon("play-circle", 19)} <span>مسار الكورسات التأهيلية (AI Roadmap &amp; Playlist)</span>
          </h2>
          <div class="small muted">اكتب الوظيفة التي تريد التأهيل لها وسيقوم المساعد الذكي بترتيب الكورس في Playlist متسلسلة داخل المنصة.</div>
        </div>
        <form id="ai-course-form">
          <div class="focused-search-row">
            <input id="ai-course-query-input" type="search" required value="${esc(ws.lastCourseQuery || "")}"
                   placeholder="اكتب اسم الوظيفة للتأهيل… مثل: Frontend Developer، Data Analyst، محاسب، Flutter" />
            <select id="ai-course-level" class="ats-select" style="min-height:48px;border-radius:13px;padding:0 14px">
              <option value="beginner" ${ws.lastCourseLevel === "beginner" ? "selected" : ""}>المستوى: من الصفر</option>
              <option value="intermediate" ${ws.lastCourseLevel === "intermediate" ? "selected" : ""}>المستوى: متوسط</option>
              <option value="advanced" ${ws.lastCourseLevel === "advanced" ? "selected" : ""}>المستوى: متقدم</option>
            </select>
            <button class="btn teal" type="submit" id="btn-ai-course-submit">
              ${svgIcon("sparkles", 17)} <span>إعداد الكورس والـ Playlist بالـ AI</span>
            </button>
          </div>
        </form>
      </section>

      <div id="ai-course-results-root">${bodyHtml}</div>`;
  }

  function renderSeekerOverviewInner(data) {
    if (!data || !data.personal) {
      return renderSkeletonCards(4, "kpi-grid") + '<div style="height:16px"></div>' + renderSkeletonCards(2, "jobs-grid");
    }
    const p = data.personal;
    const ms = data.market_stats || {};
    const apps = p.applications || [];
    const savedJobs = p.saved_jobs || [];
    const certs = p.certificates || [];
    const obChecklists = p.onboarding_checklists || [];
    const tipText = p.readiness_score >= 80
      ? "ملفك قوي ومؤهل — استمر في التقديم وتابع مواعيد المقابلات."
      : (p.passed_certs_count === 0
        ? "اجتز اختبار AI واحد لرفع جاهزيتك فورًا وتوثيق ملفك بشهادة QR."
        : "أكمل مراحل الكورس وحدّث الـ CV بنظام Basic ATS لرفع فرص القبول.");

    return `
      <section class="dash-command-row">
        <div class="readiness-card">
          <div style="font-weight:700;font-size:0.96rem;display:flex;align-items:center;gap:6px">
            ${svgIcon("trending-up", 17)}<span>مؤشر جاهزية مسارك المهني</span>
          </div>
          ${renderReadinessRingSvg(p.readiness_score)}
          <div class="small muted" style="line-height:1.5">${esc(tipText)}</div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center">
            <a class="btn sm soft" href="#/cv?tpl=basic_ats">${svgIcon("file-text", 14)} Basic ATS CV</a>
            <a class="btn sm ok" href="#/exams">${svgIcon("award", 14)} شهادات QR</a>
          </div>
        </div>
        <div class="kpi-grid">
          <div class="kpi-card">
            <div class="kpi-top"><span class="kpi-label">طلبات التوظيف</span><span class="ico-badge sm">${svgIcon("send", 17)}</span></div>
            <div class="kpi-val">${p.applied_count}</div>
            <div class="kpi-sub">${p.shortlisted_count} مرشح للمقابلة أو مقبول</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-top"><span class="kpi-label">الوظائف المحفوظة</span><span class="ico-badge sm rose">${svgIcon("heart", 17)}</span></div>
            <div class="kpi-val">${p.saved_jobs_count}</div>
            <div class="kpi-sub">في مفضلة حسابك للرجوع السريع</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-top"><span class="kpi-label">مراحل الكورسات المنجزة</span><span class="ico-badge sm teal">${svgIcon("play-circle", 17)}</span></div>
            <div class="kpi-val">${p.completed_skills_count}</div>
            <div class="kpi-sub">محفوظة تلقائيًا في حسابك</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-top"><span class="kpi-label">شهادات QR موثّقة</span><span class="ico-badge sm ok">${svgIcon("award", 17)}</span></div>
            <div class="kpi-val">${p.passed_certs_count}</div>
            <div class="kpi-sub">تُدرج تلقائيًا في Basic ATS CV</div>
          </div>
        </div>
      </section>

      <section class="card" id="seeker-onboarding-section">
        <div class="card-head">
          <h2>${svgIcon("landmark", 19)} مسوغات التعيين الرسمية الـ 8 (${obChecklists.length})</h2>
          <span class="spacer"></span>
          <a class="btn soft sm" href="#/docs?q=${encodeURIComponent("مسوغات التعيين")}">${svgIcon("landmark", 14)} دليل مسوغات التعيين الكامل</a>
        </div>
        ${obChecklists.length
          ? `<div class="grid" style="gap:14px">${obChecklists.map((chk) => renderOnboardingChecklistHtml(chk, "seeker")).join("")}</div>`
          : `<div class="empty" style="padding:20px 14px">
               <b>تظهر هنا قائمة الـ 8 مسوغات تعيين تلقائيًا عند ترشيحك أو قبولك في شركة</b>
               <div style="margin-top:10px"><a class="btn teal sm" href="#/docs?q=${encodeURIComponent("مسوغات التعيين")}">${svgIcon("landmark", 14)} استعرض دليل الأوراق الرسمية</a></div>
             </div>`}
      </section>

      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("briefcase", 19)} تتبع طلبات التوظيف ومواعيد المقابلات (${apps.length})</h2>
          <span class="spacer"></span>
          <a class="btn soft sm" href="#/jobs">${svgIcon("search", 14)} كل وظائف مصر</a>
        </div>
        ${apps.length
          ? `<div class="pipeline-list">${apps.map(renderApplicationPipelineCard).join("")}</div>`
          : '<div class="empty" style="padding:18px"><b>لم تتقدم على وظيفة بعد</b>ابدأ بالبحث في تبويب «أبحث عن وظيفة الآن».</div>'}
      </section>

      <div class="grid cols-2">
        <section class="card" style="margin-bottom:0">
          <div class="card-head">
            <h3>${svgIcon("qr", 18)} شهادات الـ QR الموثّقة (${certs.length})</h3>
            <span class="spacer"></span>
            <a class="btn ghost sm" href="#/exams">كل الاختبارات</a>
          </div>
          ${certs.length
            ? `<div class="grid" style="gap:10px">
                ${certs.slice(0, 5).map((c) => `
                  <a class="platform-card" href="#/verify/${encodeURIComponent(c.cert_code)}">
                    <div style="display:flex;justify-content:space-between;gap:8px;align-items:center">
                      <b>${svgIcon("award", 15)} ${esc(c.job_title)}</b>
                      <span class="chip ${c.passed ? "ok" : "warn"}">${c.percentage}% ${c.passed ? "ناجح" : "إعادة"}</span>
                    </div>
                    <span dir="ltr" style="font-family:monospace">${esc(c.cert_code)} · ${fmtDate(c.issued_at)}</span>
                  </a>`).join("")}
              </div>`
            : '<div class="empty" style="padding:16px"><b>لا توجد شهادات QR بعد</b></div>'}
        </section>

        <section class="card" style="margin-bottom:0">
          <div class="card-head">
            <h3>${svgIcon("heart", 18)} الوظائف المحفوظة (${savedJobs.length})</h3>
            <span class="spacer"></span>
            <span class="chip info">${ms.total_jobs || 0} فرصة بالسوق</span>
          </div>
          ${savedJobs.length
            ? `<div class="grid" style="gap:10px">${savedJobs.slice(0, 4).map((j) => `
                <a class="platform-card" href="#/job/${encodeURIComponent(j.id)}">
                  <b>${esc(j.title)}</b>
                  <span class="small muted">${esc(j.company_name)} · ${esc(j.city)}</span>
                </a>`).join("")}</div>`
            : '<div class="empty" style="padding:16px"><b>لا توجد وظائف محفوظة بعد</b></div>'}
        </section>
      </div>`;
  }

  function renderTalentCardHtml(t) {
    const lk = safeUrl(t.linkedin_url);
    const gh = safeUrl(t.github_url);
    const pf = safeUrl(t.portfolio_url);
    const scoreCls = t.talent_score >= 75 ? "high" : (t.talent_score >= 55 ? "mid" : "low");
    return `
      <article class="talent-card">
        <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap">
          <div style="display:flex;align-items:center;gap:11px;min-width:0">
            ${renderAvatarBadge(t.full_name, t.avatar_url, 46)}
            <div style="min-width:0">
              <h3 style="margin:0;font-size:1.02rem;font-weight:700">${esc(t.full_name)}</h3>
              <div class="small muted" style="font-weight:600">${esc(t.headline)}</div>
            </div>
          </div>
          <span class="fit-score-badge ${scoreCls}">جاهزية ${t.talent_score}%</span>
        </div>

        <div class="job-meta-row">
          <span>${svgIcon("map-pin", 13)} ${esc(t.city)}</span>
          <span>${svgIcon("graduation-cap", 13)} ${esc(t.education_label || "")}</span>
          ${t.courses_completed ? `<span>${svgIcon("play-circle", 13)} ${t.courses_completed} مراحل كورسات</span>` : ""}
        </div>

        ${(t.skills || []).length ? `
          <div style="display:flex;gap:5px;flex-wrap:wrap">
            ${t.skills.slice(0, 6).map((s) => `<span class="chip">${esc(s)}</span>`).join("")}
          </div>` : ""}

        ${(t.verified_certs || []).length ? `
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
            <span class="small muted" style="font-weight:700">شهادات QR موثّقة:</span>
            ${t.verified_certs.map((c) => `
              <a class="chip ok" href="#/verify/${encodeURIComponent(c.cert_code)}">
                ${svgIcon("qr", 12)} ${esc(c.job_title)} (${c.percentage}%)
              </a>`).join("")}
          </div>` : '<div class="small muted">لم يصدر شهادة QR بعد</div>'}

        <div style="margin-top:auto;padding-top:10px;border-top:1px solid var(--line);display:flex;gap:7px;flex-wrap:wrap;align-items:center">
          ${lk ? `<a class="btn xs soft" href="${esc(lk)}" target="_blank" rel="noopener noreferrer">${svgIcon("external-link", 12)} LinkedIn</a>` : ""}
          ${gh ? `<a class="btn xs soft" href="${esc(gh)}" target="_blank" rel="noopener noreferrer">${svgIcon("globe", 12)} GitHub</a>` : ""}
          ${pf ? `<a class="btn xs soft" href="${esc(pf)}" target="_blank" rel="noopener noreferrer">${svgIcon("link", 12)} Portfolio</a>` : ""}
          <button type="button" class="btn xs ghost" style="margin-inline-start:auto" data-action="copy-text" data-copy="${esc(t.email)}">
            ${svgIcon("mail", 12)} نسخ الإيميل للتواصل
          </button>
        </div>
      </article>`;
  }

  function renderRecruiterGuidedStageHtml() {
    const intent = state.ws.recruiterIntent || "applicants";
    if (intent === "talents") {
      const ws = state.ws;
      const tRes = ws.lastTalentRes;
      const body = !tRes
        ? renderSkeletonCards(4, "talents-grid")
        : ((tRes.talents || []).length
          ? `<div class="talents-grid">${tRes.talents.map(renderTalentCardHtml).join("")}</div>`
          : '<div class="card"><div class="empty"><b>لا توجد مواهب مطابقة لفلتر البحث الحالي</b>جرّب كلمة بحث أوسع أو ألغِ فلتر الشهادات.</div></div>');

      return `
        <section class="focused-stage-card">
          <div style="margin-bottom:12px">
            <h2 style="margin:0;font-size:1.12rem;font-weight:700;display:flex;align-items:center;gap:8px">
              ${svgIcon("sparkles", 19)} <span>استكشاف مواهب جاهزة للعمل (Smart Talent Discovery)</span>
            </h2>
            <div class="small muted">مواهب نشطة بشهادات QR موثّقة وروابط LinkedIn وGitHub جاهزة للاستقطاب المباشر.</div>
          </div>
          <form id="recruiter-talent-form">
            <div class="focused-search-row">
              <input id="recruiter-talent-q" type="search" value="${esc(ws.lastTalentQuery || "")}"
                     placeholder="ابحث بالمهارة أو التخصص… مثل: React، Python، محاسب، Frontend، القاهرة" />
              <button class="btn teal" type="submit">${svgIcon("search", 16)} تصفية المواهب</button>
            </div>
            <label class="switch-row" style="margin-top:10px;font-size:0.84rem">
              <input type="checkbox" id="recruiter-talent-verified" ${ws.lastTalentVerifiedOnly ? "checked" : ""} />
              <span>إظهار حاملي شهادات الـ QR الموثّقة فقط</span>
            </label>
          </form>
        </section>
        <div id="recruiter-talents-body">${body}</div>`;
    }

    if (intent === "applicants") {
      const cands = state.recruiterCandsCache;
      if (!cands) {
        return `<div id="recruiter-applicants-body">${renderSkeletonCards(3, "grid")}</div>`;
      }
      const list = cands.candidates || [];
      return `
        <section class="card" id="recruiter-applicants-body">
          <div class="card-head">
            <h2>${svgIcon("users", 19)} المرشحون المتقدمون لوظائفك مرتّبون بالذكاء الاصطناعي (${list.length})</h2>
            <span class="spacer"></span>
            <button type="button" class="btn xs soft" data-action="export-candidates-csv">${svgIcon("download", 13)} تصدير Excel CSV</button>
            <a class="btn xs" href="#/recruiter?tab=applicants">إدارة المقابلات والمسوغات ←</a>
          </div>
          ${list.length
            ? `<div class="grid cols-2">
                ${list.slice(0, 8).map((c) => `
                  <div class="pipeline-card">
                    <div class="pipeline-head">
                      <div>
                        <b style="font-size:0.98rem">${esc(c.applicant_name)}</b>
                        <div class="small muted">${esc(c.job_title)} · ${fmtDate(c.created_at)}</div>
                      </div>
                      <span class="fit-score-badge ${c.hiring_fit_score >= 75 ? "high" : (c.hiring_fit_score >= 50 ? "mid" : "low")}">ملاءمة ${c.hiring_fit_score}%</span>
                    </div>
                    <div style="display:flex;gap:6px;flex-wrap:wrap">
                      <span class="chip info">${esc(c.status_label)}</span>
                      <span class="chip">مهارات ${c.skill_match_percent}%</span>
                      ${c.best_cert_code ? `<a class="chip ok" href="#/verify/${encodeURIComponent(c.best_cert_code)}">${svgIcon("qr", 12)} QR ${c.best_exam_percent}%</a>` : ""}
                    </div>
                    <div style="display:flex;gap:7px;flex-wrap:wrap">
                      <a class="btn xs soft" href="#/recruiter?tab=applicants&job=${encodeURIComponent(c.job_id)}">تحديد مقابلة / مسوغات ←</a>
                    </div>
                  </div>`).join("")}
              </div>`
            : '<div class="empty" style="padding:24px"><b>لا يوجد متقدمون لوظائفك حتى الآن</b>جرّب تبويب «استكشاف مواهب قوية» للوصول لمرشحين جاهزين فورًا!</div>'}
        </section>`;
    }

    if (intent === "post") {
      return `
        <section class="focused-stage-card" style="text-align:center;padding:30px 24px">
          <span class="ico-badge teal" style="width:56px;height:56px;margin:0 auto 12px">${svgIcon("plus", 26)}</span>
          <h2 style="margin:0 0 6px;font-size:1.2rem">نشر وظيفة أو تدريب مجاني باسم شركتك</h2>
          <p class="small muted" style="max-width:520px;margin:0 auto 18px">
            أضف وظيفة جديدة مع تحديد موقع الشركة على الخريطة، المهارات المطلوبة، وإمكانية إضافة أسئلة اختبار تقنية مخصصة باسم شركتك!
          </p>
          <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap">
            <a class="btn" href="#/recruiter?tab=post">${svgIcon("plus", 16)} فتح نموذج نشر وظيفة / تدريب ←</a>
            <a class="btn soft" href="#/recruiter?tab=company">${svgIcon("building", 16)} تحديث ملف الشركة الموثّق</a>
          </div>
        </section>`;
    }

    // intent === "overview" (lazy loaded)
    const data = state.dashboardData;
    if (!data || !data.recruiter_stats) {
      return renderSkeletonCards(4, "kpi-grid") + '<div style="height:16px"></div>' + renderSkeletonCards(2, "grid cols-2");
    }
    const rs = data.recruiter_stats;
    const ms = data.market_stats || {};
    const f = rs.funnel || {};
    const myJobs = rs.my_jobs || [];
    const shortlistedTotal = Number(f.shortlisted || 0) + Number(f.accepted || 0);
    const conv = rs.total_applicants ? Math.round((shortlistedTotal / rs.total_applicants) * 100) : 0;
    state.recruiterJobsCache = {};
    myJobs.forEach((j) => { state.recruiterJobsCache[j.id] = j; });

    return `
      <section class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">وظائفك المنشورة</span><span class="ico-badge sm">${svgIcon("briefcase", 17)}</span></div>
          <div class="kpi-val">${rs.posted_jobs_count}</div>
          <div class="kpi-sub">${rs.active_jobs_count} وظيفة نشطة حاليًا</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">إجمالي المشاهدات</span><span class="ico-badge sm teal">${svgIcon("eye", 17)}</span></div>
          <div class="kpi-val">${rs.total_views}</div>
          <div class="kpi-sub">مشاهدات فعلية لصفحات وظائفك</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">إجمالي المتقدمين</span><span class="ico-badge sm purple">${svgIcon("users", 17)}</span></div>
          <div class="kpi-val">${rs.total_applicants}</div>
          <div class="kpi-sub">عبر جميع إعلاناتك</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">المرشحون والمقبولون</span><span class="ico-badge sm ok">${svgIcon("check-circle", 17)}</span></div>
          <div class="kpi-val">${shortlistedTotal}</div>
          <div class="kpi-sub">معدل التحويل للمقابلة ${conv}%</div>
        </div>
      </section>
      <div class="grid cols-2">
        <section class="card" style="margin-bottom:0">
          <div class="card-head"><h3>${svgIcon("trending-up", 18)} قمع التوظيف (Recruitment Funnel)</h3></div>
          ${renderRecruiterFunnelChart(f)}
        </section>
        <section class="card" style="margin-bottom:0">
          <div class="card-head"><h3>${svgIcon("bar-chart", 18)} توزيع السوق المصري</h3></div>
          ${renderMarketCategoryChart(ms.jobs_by_category, ms.total_jobs)}
        </section>
      </div>
      <div style="height:16px"></div>
      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("building", 19)} وظائفك المنشورة (${myJobs.length})</h2>
          <span class="spacer"></span>
          <a class="btn sm" href="#/recruiter?tab=post">${svgIcon("plus", 15)} نشر وظيفة جديدة</a>
        </div>
        ${myJobs.length ? `<div class="grid" style="gap:10px">${myJobs.map(renderRecruiterJobRow).join("")}</div>` : '<div class="empty"><b>لم تنشر وظائف بعد</b></div>'}
      </section>`;
  }

  function openDirectApplyHelperModal(job) {
    if (!job) return;
    if (!job.is_external) {
      openApplyModal(job.id, job.title);
      return;
    }
    const u = state.profile || {};
    const coverMsg = `Hello Hiring Team at ${job.company_name},\nI am applying for the ${job.title} role. I have verified skills in ${(job.skills || []).slice(0, 4).join(", ") || job.title} and a verified RULE BRIDGE credential.\nBest regards,\n${u.full_name || "Candidate"}`;
    const applyHref = safeUrl(job.apply_url);
    const cvHref = `#/cv?tpl=basic_ats&lang=en&role=${encodeURIComponent(job.title)}`;

    const rows = [
      { label: "الاسم الكامل (Full Name)", val: u.full_name || "" },
      { label: "البريد الإلكتروني (Email)", val: u.email || "" },
      { label: "رقم الهاتف (Phone)", val: u.phone || "" },
      { label: "LinkedIn", val: u.linkedin_url || "" },
      { label: "GitHub / Portfolio", val: u.github_url || u.portfolio_url || "" },
    ].filter((r) => r.val);

    $("#modal-root").innerHTML = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal" style="max-width:640px">
          <div class="modal-head">
            <h3>${svgIcon("external-link", 19)} <span>تقديم مباشر + مساعد الاستكمال التلقائي ورفع الـ CV</span></h3>
            <button type="button" class="modal-close-btn" data-action="close-modal" aria-label="إغلاق">${svgIcon("x", 18)}</button>
          </div>
          <div class="modal-body">
            <div style="padding:12px 14px;border-radius:13px;background:#eff6ff;border:1px solid #bfdbfe;margin-bottom:14px">
              <div style="font-weight:700;font-size:0.98rem;color:var(--ink)">${esc(job.title)}</div>
              <div class="small muted">${esc(job.company_name)} · ${esc(job.source_label)} · ${esc(job.location || "عن بُعد")}</div>
            </div>

            <div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:16px">
              ${applyHref ? `<a class="btn" href="${esc(applyHref)}" target="_blank" rel="noopener noreferrer">${svgIcon("external-link", 16)} فتح رابط التقديم الفعلي للوظيفة ↗</a>` : ""}
              <a class="btn ok" href="${esc(cvHref)}" data-action="close-modal-nav">${svgIcon("file-text", 16)} تجهيز ورفع Basic ATS CV</a>
            </div>

            <div style="font-weight:700;font-size:0.88rem;margin-bottom:6px;display:flex;align-items:center;gap:6px">
              ${svgIcon("sparkles", 15)} <span>بياناتك الجاهزة للاستكمال التلقائي (اضغط نسخ للصق السريع في استمارة التقديم):</span>
            </div>
            <div class="autofill-grid">
              ${rows.map((r) => `
                <div class="autofill-row">
                  <div><b>${esc(r.label)}</b><span dir="auto">${esc(r.val)}</span></div>
                  <button type="button" class="btn xs soft" data-action="copy-text" data-copy="${esc(r.val)}">${svgIcon("copy", 12)} نسخ</button>
                </div>`).join("")}
              <div class="autofill-row" style="align-items:flex-start">
                <div style="flex:1"><b>رسالة تقديم مقترحة بالذكاء الاصطناعي (Cover Note)</b><span dir="ltr" style="display:block;white-space:pre-line;font-size:0.8rem">${esc(coverMsg)}</span></div>
                <button type="button" class="btn xs soft" data-action="copy-text" data-copy="${esc(coverMsg)}">${svgIcon("copy", 12)} نسخ</button>
              </div>
            </div>
          </div>
          <div class="modal-foot">
            <button type="button" class="btn ghost sm" data-action="close-modal">إغلاق</button>
          </div>
        </div>
      </div>`;
  }

  async function runLiveVerifiedJobSearch(query, remoteOnly) {
    const q = (query || "").trim();
    if (!q) {
      toast("اكتب المسمى الوظيفي المطلوب أولًا", "err");
      return;
    }
    state.ws.seekerIntent = "jobs";
    state.ws.lastJobQuery = q;
    state.ws.lastRemoteOnly = Boolean(remoteOnly);
    saveWorkspaceState();

    const resultsRoot = $("#live-jobs-results-root");
    if (resultsRoot) {
      resultsRoot.innerHTML = renderSkeletonCards(4, "jobs-grid");
    }

    startProgressSequence([
      { title: "جارٍ تحليل الوظيفة عبر Gemini AI…", sub: "فهم المسمى الوظيفي «" + q + "» واستخراج المهارات المطلوبة", pct: 26 },
      { title: "جارٍ البحث الحي في المنصات الموثّقة…", sub: "فحص شركات مصر + Remotive + Jobicy + Himalayas + Arbeitnow بالتوازي", pct: 62 },
      { title: "جارٍ التحقق من الإعلانات المنشورة فعليًا…", sub: "استبعاد الروابط العشوائية وتجهيز أزرار التقديم والاختبار والكورس", pct: 86 },
    ]);

    try {
      const res = await api("/api/jobs/live-search", {
        method: "POST",
        body: { query: q, remote_only: Boolean(remoteOnly), include_external: true },
      });
      state.ws.lastLiveSearch = res;
      state.ws.liveJobsIndex = {};
      (res.jobs || []).forEach((j) => { state.ws.liveJobsIndex[j.id] = j; });
      saveWorkspaceState();
      hideProgressPopout(res.found_exact ? ("تم العثور على " + res.total_count + " إعلان حقيقي!") : "اكتمل الفحص الحي للمنصات");
      refreshSeekerStage();
    } catch (err) {
      hideProgressPopout();
      if (resultsRoot) {
        resultsRoot.innerHTML = `<div class="card"><div class="empty"><b>تعذر إتمام البحث الحي</b>${esc(err.message)}</div></div>`;
      }
      toast(err.message, "err");
    }
  }

  async function runAiCourseRoadmap(jobTitle, requiredSkills, level) {
    const title = (jobTitle || "").trim();
    if (!title) {
      toast("اكتب الوظيفة المطلوبة لإعداد الكورس التأهيلي", "err");
      return;
    }
    state.ws.seekerIntent = "courses";
    state.ws.lastCourseQuery = title;
    state.ws.lastCourseLevel = level || state.ws.lastCourseLevel || "beginner";
    saveWorkspaceState();

    if (parseHash().name !== "dashboard") {
      location.hash = "#/dashboard";
    } else {
      refreshSeekerStage();
    }

    const root = $("#ai-course-results-root");
    if (root) {
      root.innerHTML = renderSkeletonCards(3, "grid");
    }

    startProgressSequence([
      { title: "جاري إعداد خارطة الكورس التأهيلي بالـ AI…", sub: "تحليل خبرات «" + title + "» وترتيب المراحل من الصفر للاحتراف", pct: 28 },
      { title: "جاري تجميع قائمة التشغيل (YouTube Playlist)…", sub: "اختيار أقوى شروحات يوتيوب لكل مرحلة لفتحها مباشرة داخل المنصة", pct: 68 },
      { title: "جاري تجهيز المشغّل وخطة الاختبار…", sub: "تنسيق الـ Roadmap وربطها بمولّد الاختبارات الذكي", pct: 90 },
    ]);

    try {
      const pl = await api("/api/ai/course-roadmap", {
        method: "POST",
        body: {
          job_title: title,
          required_skills: Array.isArray(requiredSkills) ? requiredSkills : [],
          level: state.ws.lastCourseLevel,
          fetch_live_youtube: true,
        },
      });
      state.ws.lastCoursePlaylist = pl;
      state.ws.activeCourseModIdx = 0;
      state.ws.activeCourseVidIdx = 0;
      saveWorkspaceState();
      hideProgressPopout("تم إعداد الكورس وقائمة التشغيل بنجاح!");
      refreshSeekerStage();
    } catch (err) {
      hideProgressPopout();
      toast(err.message, "err");
    }
  }

  async function launchAiGeneratedExam(opts) {
    const o = opts || {};
    const title = (o.jobTitle || "").trim();
    if (!title) return;

    startProgressSequence([
      { title: "جاري بناء اختبار واقعي للوظيفة بالـ AI…", sub: "صياغة أسئلة عملية بمستوى مقابلات التوظيف لـ «" + title + "»", pct: 32 },
      { title: "جاري مراجعة المهارات وتأمين نموذج التصحيح…", sub: "حفظ الاختبار على الخادم ليكون موثّقًا بشهادة QR فورية", pct: 78 },
    ]);

    try {
      const exam = await api("/api/ai/generate-exam", {
        method: "POST",
        body: {
          job_title: title,
          company_name: o.companyName || "",
          required_skills: Array.isArray(o.requiredSkills) ? o.requiredSkills : [],
          course_modules: Array.isArray(o.courseModules) ? o.courseModules : [],
          num_questions: 6,
        },
      });
      state.ws.activeAiExam = exam;
      saveWorkspaceState();
      hideProgressPopout("الاختبار الذكي جاهز للبدء!");
      location.hash = "#/ai-exam";
    } catch (err) {
      hideProgressPopout();
      toast(err.message, "err");
    }
  }

  function refreshSeekerStage() {
    const root = $("#seeker-stage-root");
    if (!root) return;
    const intent = state.ws.seekerIntent || "jobs";
    $$("[data-action='set-seeker-intent']").forEach((b) => {
      b.classList.toggle("active", b.dataset.intent === intent);
    });
    if (intent === "jobs") {
      root.innerHTML = renderSeekerJobsStageHtml();
    } else if (intent === "courses") {
      root.innerHTML = renderSeekerCourseStageHtml();
    } else {
      root.innerHTML = renderSeekerOverviewInner(state.dashboardData);
      if (!state.dashboardData) {
        apiCached("/api/dashboard?verify_origin=" + encodeURIComponent(uiOrigin()), 60000).then((d) => {
          state.dashboardData = d;
          if (state.ws.seekerIntent === "overview" && $("#seeker-stage-root")) {
            $("#seeker-stage-root").innerHTML = renderSeekerOverviewInner(d);
          }
        }).catch(() => {});
      }
    }
    bindDashboardDynamicForms();
  }

  async function loadRecruiterTalentsPanel(q, verifiedOnly) {
    state.ws.lastTalentQuery = (q || "").trim();
    state.ws.lastTalentVerifiedOnly = Boolean(verifiedOnly);
    saveWorkspaceState();
    const body = $("#recruiter-talents-body");
    if (body) body.innerHTML = renderSkeletonCards(4, "talents-grid");
    try {
      const p = new URLSearchParams();
      if (state.ws.lastTalentQuery) p.set("q", state.ws.lastTalentQuery);
      if (state.ws.lastTalentVerifiedOnly) p.set("verified_only", "true");
      const res = await apiCached("/api/recruiter/talents?" + p.toString(), 60000);
      state.ws.lastTalentRes = res;
      saveWorkspaceState();
      if ($("#recruiter-talents-body")) {
        $("#recruiter-talents-body").innerHTML = (res.talents || []).length
          ? `<div class="talents-grid">${res.talents.map(renderTalentCardHtml).join("")}</div>`
          : '<div class="card"><div class="empty"><b>لا توجد مواهب مطابقة لفلتر البحث الحالي</b></div></div>';
      }
    } catch (err) {
      if (body) body.innerHTML = `<div class="card"><div class="empty"><b>تعذر تحميل المواهب</b>${esc(err.message)}</div></div>`;
    }
  }

  async function refreshRecruiterStage() {
    const root = $("#recruiter-stage-root");
    if (!root) return;
    const intent = state.ws.recruiterIntent || "applicants";
    $$("[data-action='set-recruiter-intent']").forEach((b) => {
      b.classList.toggle("active", b.dataset.intent === intent);
    });
    root.innerHTML = renderRecruiterGuidedStageHtml();
    bindDashboardDynamicForms();

    if (intent === "applicants" && !state.recruiterCandsCache) {
      try {
        state.recruiterCandsCache = await apiCached("/api/recruiter/candidates", 60000);
        if (state.ws.recruiterIntent === "applicants" && $("#recruiter-stage-root")) {
          $("#recruiter-stage-root").innerHTML = renderRecruiterGuidedStageHtml();
        }
      } catch (e) {}
    } else if (intent === "talents" && !state.ws.lastTalentRes) {
      loadRecruiterTalentsPanel(state.ws.lastTalentQuery, state.ws.lastTalentVerifiedOnly);
    } else if (intent === "overview" && !state.dashboardData) {
      try {
        state.dashboardData = await apiCached("/api/dashboard?verify_origin=" + encodeURIComponent(uiOrigin()), 60000);
        if (state.ws.recruiterIntent === "overview" && $("#recruiter-stage-root")) {
          $("#recruiter-stage-root").innerHTML = renderRecruiterGuidedStageHtml();
        }
      } catch (e) {}
    }
  }

  function bindDashboardDynamicForms() {
    const liveForm = $("#live-job-search-form");
    if (liveForm && !liveForm.dataset.bound) {
      liveForm.dataset.bound = "1";
      liveForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = ($("#live-job-query-input") && $("#live-job-query-input").value) || "";
        const rem = Boolean($("#live-job-remote-only") && $("#live-job-remote-only").checked);
        runLiveVerifiedJobSearch(q, rem);
      });
    }

    const courseForm = $("#ai-course-form");
    if (courseForm && !courseForm.dataset.bound) {
      courseForm.dataset.bound = "1";
      courseForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = ($("#ai-course-query-input") && $("#ai-course-query-input").value) || "";
        const lvl = ($("#ai-course-level") && $("#ai-course-level").value) || "beginner";
        runAiCourseRoadmap(q, [], lvl);
      });
    }

    const talForm = $("#recruiter-talent-form");
    if (talForm && !talForm.dataset.bound) {
      talForm.dataset.bound = "1";
      talForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = ($("#recruiter-talent-q") && $("#recruiter-talent-q").value) || "";
        const ver = Boolean($("#recruiter-talent-verified") && $("#recruiter-talent-verified").checked);
        loadRecruiterTalentsPanel(q, ver);
      });
      const vChk = $("#recruiter-talent-verified");
      if (vChk) {
        vChk.addEventListener("change", () => {
          const q = ($("#recruiter-talent-q") && $("#recruiter-talent-q").value) || "";
          loadRecruiterTalentsPanel(q, vChk.checked);
        });
      }
    }
  }

  // ---------------------------------------------------------------- الصفحات

  const views = {};

  // ---- 1) المساحة الذكية الموجهة حسب نية المستخدم (#/dashboard) -----------

  views.dashboard = async function () {
    const user = state.profile;
    const role = user ? user.role : "guest";

    // ---- وضع الباحث عن عمل (Intent-First Guided Workspace — 0ms instant paint!) ----
    if (role === "job_seeker" && user) {
      const firstName = (user.full_name || "").split(" ")[0];
      const intent = state.ws.seekerIntent || "jobs";

      // تحديث الإحصائيات والإشعارات في الخلفية بدون حجب الشاشة نهائيًا (Partial Streaming)
      apiCached("/api/dashboard?verify_origin=" + encodeURIComponent(uiOrigin()), 60000).then((d) => {
        state.dashboardData = d;
        if (d && d.personal) {
          state.unreadNotifications = Number(d.personal.unread_notifications || 0);
          state.notifications = d.personal.notifications || state.notifications;
          state.courseProgressMap = d.personal.course_progress || state.courseProgressMap;
          renderNotifBell();
          if (state.ws.seekerIntent === "overview" && $("#seeker-stage-root")) {
            $("#seeker-stage-root").innerHTML = renderSeekerOverviewInner(d);
          }
        }
      }).catch(() => {});

      const initialStage = intent === "jobs"
        ? renderSeekerJobsStageHtml()
        : (intent === "courses" ? renderSeekerCourseStageHtml() : renderSeekerOverviewInner(state.dashboardData));

      return `
        <section class="guided-hero">
          <div class="guided-hero-top">
            <div>
              <div class="hero-kicker">${svgIcon("sparkles", 13)} RULE BRIDGE 5.0 — واجهة التوظيف والتأهيل الذكية</div>
              <h1>أهلًا ${esc(firstName)} — ما الذي تبحث عنه الآن؟</h1>
              <p>اختر هدفك بضغطة واحدة لتظهر لك فقط الأدوات والنتائج التي تحتاجها بدون أي تشتيت.</p>
            </div>
            <a class="hero-btn-light" href="#/cv?tpl=basic_ats">${svgIcon("file-text", 15)} بناء Basic ATS CV</a>
          </div>

          <div class="intent-toggle-grid" role="tablist" aria-label="اختر هدفك الآن">
            <button type="button" class="intent-card-btn ${intent === "jobs" ? "active" : ""}" data-action="set-seeker-intent" data-intent="jobs" role="tab">
              <span class="intent-card-ico">${svgIcon("briefcase", 22)}</span>
              <div>
                <span class="intent-card-title">أبحث عن وظيفة الآن</span>
                <span class="intent-card-sub">بحث حي بالـ AI في الإعلانات المنشورة فعليًا مع تقديم مباشر أو اختبار أو كورس</span>
              </div>
            </button>
            <button type="button" class="intent-card-btn ${intent === "courses" ? "active" : ""}" data-action="set-seeker-intent" data-intent="courses" role="tab">
              <span class="intent-card-ico">${svgIcon("play-circle", 22)}</span>
              <div>
                <span class="intent-card-title">أبحث عن كورسات للتأهيل للوظيفة</span>
                <span class="intent-card-sub">خارطة طريق (Roadmap) + قائمة تشغيل يوتيوب مرتّبة بالـ AI ثم اختبار شهادة QR</span>
              </div>
            </button>
          </div>

          <div class="guided-secondary-bar">
            <button type="button" class="guided-sec-pill ${intent === "overview" ? "active" : ""}" data-action="set-seeker-intent" data-intent="overview">
              ${svgIcon("layout-dashboard", 14)} <span>ملخص حسابي، طلباتي ومسوغات التعيين</span>
            </button>
            <a class="guided-sec-pill" href="#/docs">
              ${svgIcon("landmark", 14)} <span>دليل الأوراق الرسمية</span>
            </a>
            <a class="guided-sec-pill" href="#/ai">
              ${svgIcon("sparkles", 14)} <span>المستشار الذكي AI</span>
            </a>
            <a class="guided-sec-pill" href="#/exams">
              ${svgIcon("award", 14)} <span>شهاداتي والاختبارات</span>
            </a>
          </div>
        </section>

        <div id="seeker-stage-root">${initialStage}</div>`;
    }

    // ---- وضع مسؤول التوظيف / الأدمن (Recruiter Progressive Disclosure — 0ms instant paint!) ----
    if ((role === "recruiter" || role === "admin") && user) {
      const firstName = (user.full_name || "").split(" ")[0];
      const isPlatformAdmin = user.role === "admin";
      const rIntent = state.ws.recruiterIntent || "applicants";

      // تحميل جزئي في الخلفية بدون تجميد الشاشة
      setTimeout(() => {
        if (parseHash().name === "dashboard") {
          if (rIntent === "applicants" && !state.recruiterCandsCache) refreshRecruiterStage();
          else if (rIntent === "talents" && !state.ws.lastTalentRes) loadRecruiterTalentsPanel(state.ws.lastTalentQuery, state.ws.lastTalentVerifiedOnly);
          else if (rIntent === "overview" && !state.dashboardData) refreshRecruiterStage();
        }
      }, 0);

      return `
        <section class="guided-hero">
          <div class="guided-hero-top">
            <div>
              <div class="hero-kicker">${svgIcon("building", 13)} ${isPlatformAdmin ? "صلاحية مدير النظام — رؤية شاملة" : ("بوابة التوظيف الذكية — " + esc(user.company_name || "حساب شركة"))}</div>
              <h1>أهلًا ${esc(firstName)} — ماذا تريد أن تستعرض الآن؟</h1>
              <p>اختر القسم المطلوب فقط ليتم تحميله فورًا دون ازدحام الشاشة.</p>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              ${isPlatformAdmin ? `<a class="hero-btn-white" href="#/admin">${svgIcon("shield", 15)} مركز الإدارة والصلاحيات</a>` : ""}
              <a class="hero-btn-light" href="#/recruiter">${svgIcon("sliders", 15)} بوابة الشركات الكاملة</a>
            </div>
          </div>

          <div class="intent-toggle-grid cols-4" role="tablist">
            <button type="button" class="intent-card-btn ${rIntent === "applicants" ? "active" : ""}" data-action="set-recruiter-intent" data-intent="applicants">
              <span class="intent-card-ico">${svgIcon("users", 20)}</span>
              <div>
                <span class="intent-card-title">المرشحون المتقدمون</span>
                <span class="intent-card-sub">ترتيب آلي ATS + شهادات QR</span>
              </div>
            </button>
            <button type="button" class="intent-card-btn ${rIntent === "talents" ? "active" : ""}" data-action="set-recruiter-intent" data-intent="talents">
              <span class="intent-card-ico">${svgIcon("sparkles", 20)}</span>
              <div>
                <span class="intent-card-title">استكشاف مواهب قوية</span>
                <span class="intent-card-sub">ملفات LinkedIn وGitHub وQR</span>
              </div>
            </button>
            <button type="button" class="intent-card-btn ${rIntent === "post" ? "active" : ""}" data-action="set-recruiter-intent" data-intent="post">
              <span class="intent-card-ico">${svgIcon("plus", 20)}</span>
              <div>
                <span class="intent-card-title">نشر وظيفة / تدريب</span>
                <span class="intent-card-sub">مع أسئلة اختبار مخصصة</span>
              </div>
            </button>
            <button type="button" class="intent-card-btn ${rIntent === "overview" ? "active" : ""}" data-action="set-recruiter-intent" data-intent="overview">
              <span class="intent-card-ico">${svgIcon("bar-chart", 20)}</span>
              <div>
                <span class="intent-card-title">إحصائيات ووظائفي</span>
                <span class="intent-card-sub">قمع التوظيف والمشاهدات</span>
              </div>
            </button>
          </div>
        </section>

        <div id="recruiter-stage-root">${renderRecruiterGuidedStageHtml()}</div>`;
    }

    // ---- وضع الزائر (guest) عند تعطيل بوابة الدخول ----
    const data = await apiCached("/api/dashboard?verify_origin=" + encodeURIComponent(uiOrigin()), 60000);
    const ms = data.market_stats || {};
    const quickTags = ["Frontend Dev", "محاسب مالي", "مصمم جرافيك", "Flutter", "HR", "خدمة عملاء", "تدريب مجاني"];
    const heroHtml = `
      <section class="hero-box">
        <div class="hero-top-row">
          <div>
            <div class="hero-kicker">${svgIcon("sparkles", 13)} RULE BRIDGE 5.0 — بوابة التوظيف الذكي والأوراق الرسمية والمستشار الذكي AI</div>
            <h1>ابحث عن وظيفتك، جهّز أوراقك الرسمية في مصر، واسأل المستشار الذكي AI</h1>
            <p>سوق وظائف مصري حقيقي للشركات الموثّقة، مستشار ذكي هجين بالعامية المصرية للأوراق ومسوغات التعيين، كورسات يوتيوب مدمجة، وشهادات QR.</p>
          </div>
          <div class="hero-actions">
            <a class="hero-btn-white" href="#/ai">${svgIcon("sparkles", 15)} المستشار الذكي AI</a>
            <a class="hero-btn-light" href="#/docs">${svgIcon("landmark", 15)} دليل الأوراق الرسمية</a>
            <a class="hero-btn-light" href="#/auth">${svgIcon("log-in", 15)} دخول / تسجيل</a>
            <button type="button" class="hero-btn-light" data-action="demo-login" data-demo-role="job_seeker">${svgIcon("user", 15)} تجربة: باحث</button>
            <button type="button" class="hero-btn-light" data-action="demo-login" data-demo-role="recruiter">${svgIcon("building", 15)} تجربة: شركة</button>
          </div>
        </div>
        <form class="hero-search" id="dash-search-form">
          <input id="dash-search-input" type="search"
                 placeholder="ابحث عن أي وظيفة فورًا… مثال: Frontend dev، محاسب، مصمم جرافيك، مهندس مدني، شغل أونلاين" />
          <button class="btn teal" type="submit">${svgIcon("search", 17)} ابحث الآن</button>
        </form>
        <div class="quick-tags">
          <span style="font-size:0.78rem;color:#bfdbfe;font-weight:700">بحث سريع:</span>
          ${quickTags.map((t) => `<a class="quick-tag" href="#/jobs?q=${encodeURIComponent(t)}">${esc(t)}</a>`).join("")}
        </div>
      </section>`;
    const go = data.guest_overview || {};
    const featuredJobs = go.featured_jobs || [];
    const featuredTrainings = go.featured_trainings || [];

    return `
      ${heroHtml}

      ${renderEcoQuickStrip(ms)}

      <section class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">إجمالي الفرص النشطة</span>
            <span class="ico-badge sm">${svgIcon("briefcase", 17)}</span>
          </div>
          <div class="kpi-val">${ms.total_jobs || 0}</div>
          <div class="kpi-sub">${ms.student_jobs || 0} فرصة مناسبة للطلاب</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">دليل الأوراق الرسمية</span>
            <span class="ico-badge sm teal">${svgIcon("landmark", 17)}</span>
          </div>
          <div class="kpi-val">${ms.official_docs_count || 0}</div>
          <div class="kpi-sub">خدمة ودليل رسمي بالعامية المصرية</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">الشركات الموثّقة</span>
            <span class="ico-badge sm purple">${svgIcon("shield-check", 17)}</span>
          </div>
          <div class="kpi-val">${ms.verified_companies_count || 0}</div>
          <div class="kpi-sub">${ms.free_trainings || 0} تدريبات مجانية · ${ms.remote_jobs || 0} أونلاين</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">شهادات QR الموثّقة</span>
            <span class="ico-badge sm ok">${svgIcon("qr", 17)}</span>
          </div>
          <div class="kpi-val">${ms.total_certificates_issued || 0}</div>
          <div class="kpi-sub">عبر ${ms.total_careers || 16} مسارًا مهنيًا واختبارًا</div>
        </div>
      </section>

      <div class="grid cols-2">
        <section class="card" style="margin-bottom:0">
          <div class="card-head">
            <h3>${svgIcon("bar-chart", 18)} توزيع فرص السوق المصري حسب التخصص</h3>
            <span class="spacer"></span>
            <span class="chip info">تحديث مباشر</span>
          </div>
          ${renderMarketCategoryChart(ms.jobs_by_category, ms.total_jobs)}
        </section>

        <section class="card" style="margin-bottom:0;display:flex;flex-direction:column;justify-content:space-between">
          <div>
            <div class="card-head">
              <h3>${svgIcon("lock", 18)} جرّب المنصة بالكامل بحساب حقيقي</h3>
              <span class="spacer"></span>
              <span class="chip ok">${ms.pwd_jobs || 0} فرصة لذوي الهمم</span>
            </div>
            <p class="small muted" style="margin-top:0">
              سجّل حسابك المجاني لحفظ الوظائف في المفضلة، تتبع طلباتك ومواعيد المقابلات، حفظ تقدم الكورسات، وإصدار شهادات الـ QR — أو جرّب بضغطة واحدة الآن:
            </p>
            <div class="demo-login-grid">
              <button type="button" class="demo-btn" data-action="demo-login" data-demo-role="job_seeker">
                <span class="ico-badge sm">${svgIcon("user", 17)}</span>
                <div>
                  <b>تجربة: باحث عن عمل</b>
                  <span>أحمد طارق · seeker@rulebridge.eg</span>
                </div>
              </button>
              <button type="button" class="demo-btn" data-action="demo-login" data-demo-role="recruiter">
                <span class="ico-badge sm teal">${svgIcon("building", 17)}</span>
                <div>
                  <b>تجربة: مسؤول توظيف</b>
                  <span>Paymob Egypt · hr@paymob-demo.eg</span>
                </div>
              </button>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:16px">
            <a class="btn sm" href="#/auth?mode=register">${svgIcon("plus", 15)} إنشاء حساب مجاني جديد</a>
            <a class="btn ghost sm" href="#/jobs">${svgIcon("briefcase", 15)} استعراض كل الوظائف (${ms.total_jobs || 0})</a>
          </div>
        </section>
      </div>

      <div style="height:18px"></div>

      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("briefcase", 19)} أبرز الوظائف المتاحة الآن في مصر</h2>
          <span class="spacer"></span>
          <a class="btn soft sm" href="#/jobs">عرض كل الوظائف ←</a>
        </div>
        <div class="jobs-grid">${featuredJobs.map(renderJobCard).join("")}</div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("graduation-cap", 19)} أبرز التدريبات والمنح المجانية</h2>
          <span class="spacer"></span>
          <a class="btn soft sm" href="#/trainings">عرض كل التدريبات ←</a>
        </div>
        <div class="jobs-grid">${featuredTrainings.map(renderJobCard).join("")}</div>
      </section>`;
  };

  function renderRecruiterJobRow(j) {
    const cqCnt = Number(j.custom_questions_count || 0);
    return `
      <div class="rec-job-row ${j.is_active ? "" : "closed"}">
        <div style="flex:1 1 320px;min-width:0">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px">
            <span class="chip ${j.is_active ? "ok" : "danger"}">${j.is_active ? "نشطة" : "مغلقة"}</span>
            <span class="chip">${esc(j.work_mode_label || j.work_mode)}</span>
            ${j.is_free_training ? '<span class="chip purple">تدريب مجاني</span>' : ""}
            ${cqCnt > 0 ? `<span class="chip purple">${svgIcon("help-circle", 12)} <span class="num">${cqCnt}</span> أسئلة مخصصة</span>` : ""}
          </div>
          <a href="#/job/${encodeURIComponent(j.id)}" style="font-weight:700;font-size:1rem;color:var(--ink)">${esc(j.title)}</a>
          <div class="rec-job-stats">
            <span>${svgIcon("eye", 14)} <b class="num">${j.views_count || 0}</b> مشاهدة</span>
            <span>${svgIcon("users", 14)} <b class="num">${j.applicants_count || 0}</b> متقدم</span>
            <span>${svgIcon("check-circle", 14)} <b class="num">${j.shortlisted_count || 0}</b> مرشح/مقبول</span>
            <span>${svgIcon("map-pin", 14)} ${esc(j.city)}</span>
            <span class="salary-txt">${esc(j.salary_range || "")}</span>
          </div>
        </div>
        <div style="display:flex;gap:7px;flex-wrap:wrap;align-items:center">
          <button type="button" class="btn soft sm" data-action="open-custom-questions" data-job-id="${esc(j.id)}">
            ${svgIcon("help-circle", 14)} أسئلة الاختبار المخصصة ${cqCnt ? `(${cqCnt})` : ""}
          </button>
          <button type="button" class="btn ghost sm" data-action="recruiter-edit-job" data-job-id="${esc(j.id)}">
            ${svgIcon("edit", 14)} تعديل
          </button>
          <button type="button" class="btn ${j.is_active ? "danger-soft" : "ok"} sm"
                  data-action="recruiter-toggle-active" data-job-id="${esc(j.id)}" data-active="${j.is_active ? "1" : "0"}">
            ${svgIcon(j.is_active ? "archive" : "check-circle", 14)} ${j.is_active ? "إغلاق" : "إعادة فتح"}
          </button>
          <a class="btn ghost sm" href="#/recruiter?tab=applicants&job=${encodeURIComponent(j.id)}">
            ${svgIcon("users", 14)} المتقدمون
          </a>
        </div>
      </div>`;
  }

  // ---- 2) صفحة المصادقة: تسجيل الدخول وإنشاء حساب جديد (#/auth) -----------

  views.auth = async function (route) {
    const mode = route.query.mode === "register" ? "register" : "login";
    const defaultRole = route.query.role === "recruiter" ? "recruiter" : "job_seeker";
    const nextHash = route.query.next || "#/dashboard";
    const meta = await ensureMeta();

    const eduOpts = (meta.education_options || []).filter((e) => e.code).map((o) =>
      `<option value="${esc(o.code)}">${esc(o.label)}</option>`
    ).join("");
    const skillBtns = (meta.quick_skills || []).map((sk) =>
      `<button type="button" class="skill-toggle" data-auth-skill="${esc(sk.key)}">
        ${svgIcon("plus", 13)}<span>${esc(sk.label)}</span>
      </button>`
    ).join("");

    const loginHtml = `
      <form id="auth-login-form" data-next="${esc(nextHash)}">
        <div class="form-grid">
          <div class="field full">
            <label for="al-email">البريد الإلكتروني *</label>
            <input id="al-email" type="email" dir="ltr" required autocomplete="email" placeholder="name@example.com" />
          </div>
          <div class="field full">
            <label for="al-pass">كلمة المرور *</label>
            <div class="pass-input-wrap">
              <input id="al-pass" type="password" dir="ltr" required minlength="6" autocomplete="current-password" placeholder="••••••••" data-pass-watch="1" />
              <button type="button" class="pass-toggle-btn" data-action="toggle-pass-vis" data-target-id="al-pass" aria-label="إظهار كلمة المرور" title="إظهار / إخفاء كلمة المرور">${svgIcon("eye", 16)}</button>
            </div>
            <div class="pass-kbd-warn" data-pass-warn="al-pass" hidden></div>
          </div>
        </div>
        <div style="margin-top:16px">
          <button class="btn" style="width:100%" type="submit">${svgIcon("log-in", 17)} تسجيل الدخول إلى حسابك</button>
        </div>
      </form>

      ${state.authRequired ? `
        <div class="demo-box">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
            <div class="small muted" style="font-weight:700">ليس لديك حساب بعد؟ أنشئ حسابك المجاني خلال ثوانٍ للوصول لكل خدمات المنصة.</div>
            <a class="btn sm soft" href="#/auth?mode=register">${svgIcon("plus", 15)} إنشاء حساب مجاني الآن</a>
          </div>
        </div>` : `
        <div class="demo-box">
          <div class="small muted" style="font-weight:600">تجربة فورية بضغطة واحدة (وضع المعاينة فقط):</div>
          <div class="demo-login-grid">
            <button type="button" class="demo-btn" data-action="demo-login" data-demo-role="job_seeker" data-next="${esc(nextHash)}">
              <span class="ico-badge sm">${svgIcon("user", 17)}</span>
              <div>
                <b>تجربة سريعة: باحث عن عمل</b>
                <span dir="ltr">seeker@rulebridge.eg</span>
              </div>
            </button>
            <button type="button" class="demo-btn" data-action="demo-login" data-demo-role="recruiter" data-next="#/recruiter">
              <span class="ico-badge sm teal">${svgIcon("building", 17)}</span>
              <div>
                <b>تجربة سريعة: مسؤول توظيف Paymob</b>
                <span dir="ltr">hr@paymob-demo.eg</span>
              </div>
            </button>
          </div>
        </div>`}`;

    const registerHtml = `
      <form id="auth-register-form" data-next="${esc(nextHash)}">
        <div class="small muted" style="font-weight:600;margin-bottom:8px">اختر نوع الحساب:</div>
        <div class="role-cards">
          <label class="role-card ${defaultRole === "job_seeker" ? "active" : ""}" data-role-card="job_seeker">
            <input type="radio" name="reg_role" value="job_seeker" ${defaultRole === "job_seeker" ? "checked" : ""} />
            <div>
              <b style="display:block">باحث عن عمل / طالب</b>
              <span class="small muted">ترشيحات ذكية، حفظ المفضلة، حفظ تقدم الكورسات، اختبارات QR، وتتبع المقابلات.</span>
            </div>
          </label>
          <label class="role-card ${defaultRole === "recruiter" ? "active" : ""}" data-role-card="recruiter">
            <input type="radio" name="reg_role" value="recruiter" ${defaultRole === "recruiter" ? "checked" : ""} />
            <div>
              <b style="display:block">مسؤول توظيف / شركة</b>
              <span class="small muted">نشر وتعديل الوظائف، قياس المشاهدات، إدارة قمع المتقدمين وتحديد المقابلات.</span>
            </div>
          </label>
        </div>

        <div class="form-grid">
          <div class="field">
            <label for="ar-name">الاسم الكامل *</label>
            <input id="ar-name" required minlength="2" placeholder="الاسم الثلاثي" />
          </div>
          <div class="field">
            <label for="ar-email">البريد الإلكتروني *</label>
            <input id="ar-email" type="email" dir="ltr" required placeholder="name@example.com" />
          </div>
          <div class="field">
            <label for="ar-pass">كلمة المرور (6 أحرف على الأقل) *</label>
            <div class="pass-input-wrap">
              <input id="ar-pass" type="password" dir="ltr" required minlength="6" autocomplete="new-password" placeholder="اختر كلمة مرور قوية" data-pass-watch="1" />
              <button type="button" class="pass-toggle-btn" data-action="toggle-pass-vis" data-target-id="ar-pass" aria-label="إظهار كلمة المرور" title="إظهار / إخفاء كلمة المرور">${svgIcon("eye", 16)}</button>
            </div>
            <div class="pass-kbd-warn" data-pass-warn="ar-pass" hidden></div>
          </div>
          <div class="field">
            <label for="ar-phone">رقم الهاتف</label>
            <input id="ar-phone" dir="ltr" placeholder="010xxxxxxxx" />
          </div>
          <div class="field">
            <label for="ar-city">المدينة / المحافظة</label>
            <input id="ar-city" value="القاهرة" />
          </div>
          <div class="field" id="ar-company-field">
            <label for="ar-company">اسم الشركة أو الجهة (لمسؤول التوظيف)</label>
            <input id="ar-company" placeholder="مثال: شركة التقنية المصرية" />
          </div>
          <div class="field">
            <label for="ar-edu">المؤهل الدراسي</label>
            <select id="ar-edu">${eduOpts}</select>
          </div>
          <div class="field">
            <label for="ar-exp">مستوى الخبرة</label>
            <select id="ar-exp">
              <option value="student">طالب جامعي / ثانوي تكنولوجي</option>
              <option value="fresh">حديث التخرج (0 - 1 سنة)</option>
              <option value="junior">مبتدئ (1 - 2 سنة)</option>
              <option value="mid">متوسط الخبرة (3 - 5 سنوات)</option>
              <option value="senior">خبير (5+ سنوات)</option>
            </select>
          </div>
          <div class="field full">
            <label>مهاراتك الحالية (اختياري — لتحسين ترشيح الوظائف فورًا)</label>
            <div class="skill-picker" id="ar-skills">${skillBtns}</div>
          </div>
          <div class="field full" style="flex-direction:row;gap:20px;flex-wrap:wrap">
            <label class="switch-row"><input type="checkbox" id="ar-student" /><span>أنا طالب (وظائف طلاب وتدريبات)</span></label>
            <label class="switch-row"><input type="checkbox" id="ar-pwd" /><span>من ذوي الهمم</span></label>
          </div>
          <div class="field full" id="ar-pwd-needs-wrap" style="display:none">
            <label for="ar-pwd-needs">تسهيلات العمل المناسبة لك (اختياري)</label>
            <input id="ar-pwd-needs" placeholder="مثال: عمل أونلاين بالكامل أو تواصل كتابي" />
          </div>
        </div>
        <div style="margin-top:18px">
          <button class="btn ok" style="width:100%" type="submit">${svgIcon("check-circle", 17)} إنشاء الحساب والدخول فورًا</button>
        </div>
      </form>`;

    const signedRoleLabel = state.profile
      ? (state.profile.role === "admin"
        ? "مدير النظام (Admin)"
        : (state.profile.role === "recruiter" ? "مسؤول توظيف" : "باحث عن عمل"))
      : "";
    const signedInNotice = state.profile ? `
      <div class="card" style="background:var(--primary-soft);border-color:#bfdbfe;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
        <div class="small" style="font-weight:700">
          أنت مسجّل الدخول حاليًا باسم <b>${esc(state.profile.full_name)}</b> (${esc(signedRoleLabel)}) — يمكنك التبديل لحساب آخر أدناه.
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          ${state.profile.role === "admin" ? `<a class="btn xs" href="#/admin">${svgIcon("shield", 13)} مركز الإدارة</a>` : ""}
          <a class="btn xs soft" href="#/dashboard">لوحة التحكم</a>
          <button type="button" class="btn xs danger-soft" data-action="logout-auth">تسجيل الخروج</button>
        </div>
      </div>` : "";

    const gateBannerHtml = (!state.profile && (route.query.gated === "1" || state.authRequired)) ? `
      <div class="auth-gate-banner">
        <span class="ico-badge sm">${svgIcon("lock", 17)}</span>
        <div style="flex:1 1 200px">
          <b>تسجيل الدخول مطلوب للوصول للمنصة</b>
          <div class="small muted">سجّل دخولك أو أنشئ حسابًا مجانيًا في ثوانٍ لحفظ طلباتك وكورساتك وشهاداتك.</div>
        </div>
      </div>` : "";

    return `
      <div class="auth-split ${mode === "register" ? "is-register" : ""}">
        <div class="auth-main-col">
          <div class="auth-brand-head">
            <div class="auth-kicker">${svgIcon("shield-check", 13)} بوابة موثّقة وآمنة — RULE BRIDGE</div>
            <h1>${mode === "register" ? "إنشاء حساب جديد" : "تسجيل الدخول إلى حسابك"}</h1>
            <p>${mode === "register"
              ? "اختر دورك (باحث عن عمل أو شركة) وابدأ رحلتك المهنية والخدمية فورًا."
              : "أدخل بريدك الإلكتروني وكلمة المرور للوصول إلى لوحة التحكم وجميع الخدمات."}</p>
          </div>

          ${gateBannerHtml}
          ${signedInNotice}

          <div class="seg-tabs auth-seg-tabs">
            <a class="seg-tab ${mode === "login" ? "active" : ""}" href="#/auth?mode=login">
              ${svgIcon("log-in", 15)}<span>تسجيل الدخول</span>
            </a>
            <a class="seg-tab ${mode === "register" ? "active" : ""}" href="#/auth?mode=register">
              ${svgIcon("user", 15)}<span>إنشاء حساب جديد</span>
            </a>
          </div>

          <div class="auth-card">
            ${mode === "register" ? registerHtml : loginHtml}
          </div>
        </div>

        <aside class="auth-showcase" aria-label="مميزات المنصة">
          <div class="auth-showcase-top">
            <div class="auth-showcase-brand">
              <div class="brand-mark">RB</div>
              <div>
                <b>RULE BRIDGE</b>
                <span>منصة التوظيف والأوراق الرسمية في مصر</span>
              </div>
            </div>
            <h2>كل ما تحتاجه من أول مهارة حتى استلام الوظيفة</h2>
            <p>منصة مصرية متكاملة تجمع بين سوق العمل الحقيقي، الكورسات المدمجة، اختبارات الكفاءة الموثّقة بـ QR، ودليل الأوراق ومسوغات التعيين الرسمية.</p>
          </div>

          <div class="auth-feature-list">
            <div class="auth-feature-item">
              <span class="auth-feature-ico">${svgIcon("briefcase", 17)}</span>
              <div>
                <b>وظائف وتدريبات مجانية بالخريطة</b>
                <span>فرص حقيقية للطلاب، عمل أونلاين، ذوي الهمم، وترشيح ذكي حسب مهاراتك.</span>
              </div>
            </div>
            <div class="auth-feature-item">
              <span class="auth-feature-ico">${svgIcon("award", 17)}</span>
              <div>
                <b>شهادات كفاءة A4 برمز QR فوري</b>
                <span>اختبارات عملية وCV احترافي متوافق مع ATS يمكن للشركات التحقق منه بمسحة واحدة.</span>
              </div>
            </div>
            <div class="auth-feature-item">
              <span class="auth-feature-ico">${svgIcon("landmark", 17)}</span>
              <div>
                <b>دليل الأوراق الرسمية ومسوغات التعيين</b>
                <span>أكثر من 25 دليلًا مصريًا بالعامية مع تحقق حي من البوابات الحكومية (.gov.eg).</span>
              </div>
            </div>
            <div class="auth-feature-item">
              <span class="auth-feature-ico">${svgIcon("sparkles", 17)}</span>
              <div>
                <b>المستشار الذكي المدعوم بـ Gemini AI</b>
                <span>تحليل فوري لأسئلتك المهنية والإدارية بخطة عملية واضحة خطوة بخطوة.</span>
              </div>
            </div>
          </div>

          <div class="auth-qr-panel">
            <div class="auth-qr-title">${svgIcon("qr", 15)} تحقق فوري من شهادة QR (للشركات دون تسجيل)</div>
            <form id="auth-qr-verify-form" class="auth-qr-form">
              <input id="auth-qr-code-input" dir="ltr" placeholder="RB-CERT-XXXXXX" />
              <button type="submit" class="btn sm">${svgIcon("search", 14)} فحص</button>
            </form>
          </div>
        </aside>
      </div>`;
  };

  // ---- 2B) مركز قيادة مدير النظام والصلاحيات (#/admin) ---------------------

  function adminActionChipClass(action) {
    if (action === "user_registered" || action === "user_logged_in") return "ok";
    if (action === "admin_user_created" || action === "admin_user_updated") return "purple";
    if (action === "ai_question_asked" || action === "docs_searched") return "info";
    if (action === "job_applied" || action === "job_posted" || action === "exam_submitted" || action === "cv_generated") return "teal";
    if (action === "user_logged_out") return "warn";
    return "";
  }

  function renderAdminRoleChip(role, roleLabel) {
    if (role === "admin") {
      return `<span class="chip purple">${svgIcon("shield", 12)} ${esc(roleLabel || "مدير النظام (Admin)")}</span>`;
    }
    if (role === "recruiter") {
      return `<span class="chip teal">${svgIcon("building", 12)} ${esc(roleLabel || "مسؤول توظيف")}</span>`;
    }
    return `<span class="chip info">${svgIcon("user", 12)} ${esc(roleLabel || "باحث عن عمل")}</span>`;
  }

  function renderAdminBreakdownChart(rows) {
    const items = (rows || []).slice(0, 10);
    if (!items.length) {
      return '<div class="empty" style="padding:22px 12px"><b>لا توجد أنشطة مسجّلة للتحليل بعد</b></div>';
    }
    const maxCnt = Math.max.apply(null, items.map((x) => Number(x.count || 0)).concat([1]));
    const total = items.reduce((a, b) => a + Number(b.count || 0), 0) || 1;
    return `
      <div class="chart-bars-list">
        ${items.map((it, idx) => {
          const color = CHART_PALETTE[idx % CHART_PALETTE.length];
          const cnt = Number(it.count || 0);
          const share = Math.round((cnt / total) * 100);
          const barW = Math.max(16, Math.round((cnt / maxCnt) * 300));
          return `
            <div class="chart-bar-item">
              <div class="chart-bar-meta">
                <b><span style="display:inline-block;width:9px;height:9px;border-radius:3px;background:${color};margin-inline-end:6px"></span>${esc(it.label)}</b>
                <span><b class="num">${cnt}</b> حدث (${share}%)</span>
              </div>
              <svg class="chart-bar-svg" viewBox="0 0 300 14" preserveAspectRatio="none" aria-hidden="true">
                <rect x="0" y="2" width="300" height="10" rx="5" fill="#e2e8f0" />
                <rect x="${(300 - barW).toFixed(1)}" y="2" width="${barW}" height="10" rx="5" fill="${color}" />
              </svg>
            </div>`;
        }).join("")}
      </div>`;
  }

  views.admin = async function (route) {
    if (!state.profile || state.profile.role !== "admin") {
      return `
        <div class="auth-shell">
          <div class="auth-card" style="text-align:center">
            <span class="ico-badge rose" style="width:58px;height:58px;margin:0 auto 12px">${svgIcon("shield", 28)}</span>
            <h1 style="margin:0 0 8px;font-size:1.4rem;font-weight:700">منطقة مخصصة لمدير النظام فقط (Admin)</h1>
            <p class="muted" style="max-width:500px;margin:0 auto 18px">
              حسابك الحالي لا يملك صلاحية مدير النظام العام لعرض الحسابات وسجل الأنشطة وإدارة الصلاحيات.
            </p>
            <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap">
              <a class="btn" href="#/dashboard">${svgIcon("layout-dashboard", 15)} العودة للوحة التحكم</a>
              <a class="btn ghost" href="#/auth?mode=login">${svgIcon("log-in", 15)} تسجيل الدخول بحساب آخر</a>
            </div>
          </div>
        </div>`;
    }

    const tab = route.query.tab === "activity" || route.query.tab === "analytics" ? route.query.tab : "users";
    const uq = (route.query.q || "").trim();
    const uRole = (route.query.role || "").trim();
    const uStatus = (route.query.status || "").trim();
    const aq = (route.query.aq || "").trim();
    const aAction = (route.query.action || "").trim();

    const userQs = new URLSearchParams();
    if (uq) userQs.set("q", uq);
    if (uRole) userQs.set("role", uRole);
    if (uStatus) userQs.set("status", uStatus);

    const actQs = new URLSearchParams({ limit: "150" });
    if (aq) actQs.set("q", aq);
    if (aAction) actQs.set("action", aAction);

    const [overview, usersRes, actRes] = await Promise.all([
      api("/api/admin/overview"),
      api("/api/admin/users" + (userQs.toString() ? "?" + userQs.toString() : "")),
      api("/api/admin/activity?" + actQs.toString()),
    ]);

    const k = overview.kpis || {};
    const users = usersRes.users || [];
    const events = actRes.events || [];
    const availActions = actRes.available_actions || [];
    const meId = state.profile.id;

    const tabHref = (t) => `#/admin?tab=${encodeURIComponent(t)}`;

    let tabBodyHtml = "";

    if (tab === "users") {
      const userCardsHtml = users.length
        ? users.map((u) => {
            const isMe = u.id === meId;
            const lastAct = u.last_action || null;
            return `
              <article class="admin-user-card ${u.is_active ? "" : "is-suspended"}">
                <div class="admin-user-top">
                  <div class="admin-avatar-wrap">
                    ${renderAvatarBadge(u.full_name, u.avatar_url, 42)}
                    ${u.has_active_session ? '<span class="admin-online-dot" title="جلسة نشطة الآن"></span>' : ""}
                  </div>
                  <div style="flex:1 1 260px;min-width:0">
                    <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;margin-bottom:4px">
                      <b style="font-size:1rem;color:var(--ink)">${esc(u.full_name)}</b>
                      ${renderAdminRoleChip(u.role, u.role_label)}
                      <span class="chip ${u.is_active ? "ok" : "danger"}">${u.is_active ? "نشط" : "موقوف"}</span>
                      ${u.has_active_session ? `<span class="chip ok">${svgIcon("zap", 11)} جلسة نشطة الآن</span>` : ""}
                      ${isMe ? '<span class="chip info">حسابك الحالي</span>' : ""}
                    </div>
                    <div class="admin-user-meta">
                      <span dir="ltr">${svgIcon("mail", 13)} ${esc(u.email)}</span>
                      ${u.phone ? `<span dir="ltr">${svgIcon("phone", 13)} ${esc(u.phone)}</span>` : ""}
                      <span>${svgIcon("map-pin", 13)} ${esc(u.city || "القاهرة")}</span>
                      ${u.company_name ? `<span>${svgIcon("building", 13)} ${esc(u.company_name)}</span>` : ""}
                    </div>
                  </div>
                  <div class="admin-user-stats">
                    <span>${svgIcon("calendar", 13)} تسجيل: <b>${fmtDate(u.created_at)}</b></span>
                    <span>${svgIcon("log-in", 13)} مرات الدخول: <b class="num">${u.login_count || 0}</b></span>
                    <span>${svgIcon("clock", 13)} آخر دخول: <b>${u.last_login_at ? fmtDateTime(u.last_login_at) : "لم يدخل بعد"}</b></span>
                    <span>${svgIcon("trending-up", 13)} الأنشطة: <b class="num">${u.activity_count || 0}</b></span>
                    <span>${svgIcon("briefcase", 13)} تقديمات: <b class="num">${u.applications_count || 0}</b></span>
                    <span>${svgIcon("award", 13)} اختبارات: <b class="num">${u.exams_count || 0}</b></span>
                  </div>
                </div>

                ${lastAct ? `
                  <div class="admin-last-action">
                    <span class="chip">${esc(lastAct.action_label)}</span>
                    <span style="flex:1 1 200px">${esc(lastAct.summary)}</span>
                    <span class="small muted">${fmtDateTime(lastAct.ts)}</span>
                  </div>` : ""}

                <div class="admin-user-actions">
                  <button type="button" class="btn soft sm" data-action="admin-view-activity" data-user-id="${esc(u.id)}">
                    ${svgIcon("eye", 14)} سجل نشاطه الكامل (${u.activity_count || 0})
                  </button>
                  ${!isMe ? `
                    <div class="admin-role-inline">
                      <select aria-label="تغيير الصلاحية" data-admin-role-select="${esc(u.id)}">
                        <option value="job_seeker" ${u.role === "job_seeker" ? "selected" : ""}>باحث عن عمل</option>
                        <option value="recruiter" ${u.role === "recruiter" ? "selected" : ""}>مسؤول توظيف / شركة</option>
                        <option value="admin" ${u.role === "admin" ? "selected" : ""}>مدير النظام (Admin)</option>
                      </select>
                      <button type="button" class="btn sm" data-action="admin-save-role" data-user-id="${esc(u.id)}">
                        ${svgIcon("check", 14)} حفظ الصلاحية
                      </button>
                    </div>
                    <button type="button" class="btn ghost sm" data-action="admin-reset-password"
                            data-user-id="${esc(u.id)}" data-user-name="${esc(u.full_name)}" data-user-email="${esc(u.email)}">
                      ${svgIcon("key", 14)} تغيير كلمة المرور
                    </button>
                    <button type="button" class="btn ${u.is_active ? "danger-soft" : "ok"} sm"
                            data-action="admin-toggle-active" data-user-id="${esc(u.id)}" data-active="${u.is_active ? "1" : "0"}">
                      ${svgIcon(u.is_active ? "x-circle" : "check-circle", 14)} ${u.is_active ? "إيقاف الحساب" : "تفعيل الحساب"}
                    </button>` : `
                    <button type="button" class="btn ghost sm" data-action="admin-reset-password"
                            data-user-id="${esc(u.id)}" data-user-name="${esc(u.full_name)}" data-user-email="${esc(u.email)}">
                      ${svgIcon("key", 14)} تغيير كلمة مروري
                    </button>`}
                </div>
              </article>`;
          }).join("")
        : '<div class="empty"><b>لا يوجد مستخدمون مطابقون لخيارات البحث الحالية</b>جرّب مسح الفلاتر لعرض جميع الحسابات المسجلة.</div>';

      tabBodyHtml = `
        <section class="card">
          <form class="admin-filter-bar" id="admin-users-filter-form">
            <input id="admin-u-q" type="search" value="${esc(uq)}" placeholder="ابحث بالاسم، البريد، الهاتف، المدينة، أو الشركة…" />
            <select id="admin-u-role" aria-label="تصفية حسب الصلاحية">
              <option value="" ${!uRole ? "selected" : ""}>كل الصلاحيات</option>
              <option value="job_seeker" ${uRole === "job_seeker" ? "selected" : ""}>باحث عن عمل</option>
              <option value="recruiter" ${uRole === "recruiter" ? "selected" : ""}>مسؤول توظيف / شركة</option>
              <option value="admin" ${uRole === "admin" ? "selected" : ""}>مدير النظام (Admin)</option>
            </select>
            <select id="admin-u-status" aria-label="تصفية حسب الحالة">
              <option value="" ${!uStatus ? "selected" : ""}>كل الحالات</option>
              <option value="active" ${uStatus === "active" ? "selected" : ""}>نشط فقط</option>
              <option value="suspended" ${uStatus === "suspended" ? "selected" : ""}>موقوف فقط</option>
            </select>
            <button type="submit" class="btn sm">${svgIcon("search", 14)} تصفية</button>
            ${(uq || uRole || uStatus) ? '<a class="btn ghost sm" href="#/admin?tab=users">إعادة ضبط</a>' : ""}
          </form>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:12px">
            <div style="font-weight:700;font-size:0.98rem">المستخدمون المسجّلون (${users.length})</div>
            <span class="small muted">النقطة الخضراء تعني وجود جلسة دخول نشطة حاليًا</span>
          </div>
          <div class="grid" style="gap:12px">${userCardsHtml}</div>
        </section>`;
    } else if (tab === "activity") {
      const actRowsHtml = events.length
        ? events.map((ev) => `
            <div class="admin-activity-row">
              <div class="admin-activity-head">
                <span class="chip ${adminActionChipClass(ev.action)}">${esc(ev.action_label)}</span>
                <b style="font-size:0.9rem;color:var(--ink)">${esc(ev.summary)}</b>
                <span class="spacer"></span>
                <span class="small muted">${fmtDateTime(ev.ts)}</span>
              </div>
              <div class="admin-activity-meta">
                <span>${svgIcon("user", 13)} ${esc(ev.actor)}</span>
                ${ev.entity_id ? `<span dir="ltr" class="code-ltr">${esc(ev.entity_type)}:${esc(ev.entity_id)}</span>` : ""}
              </div>
            </div>`).join("")
        : '<div class="empty"><b>لا توجد أنشطة مطابقة لهذا البحث</b></div>';

      tabBodyHtml = `
        <section class="card">
          <form class="admin-filter-bar" id="admin-activity-filter-form">
            <input id="admin-a-q" type="search" value="${esc(aq)}" placeholder="ابحث باسم المستخدم، البريد، الوظيفة، أو السؤال…" />
            <select id="admin-a-action" aria-label="نوع النشاط">
              <option value="" ${!aAction ? "selected" : ""}>كل أنواع الأنشطة</option>
              ${availActions.map((a) => `<option value="${esc(a.code)}" ${aAction === a.code ? "selected" : ""}>${esc(a.label)}</option>`).join("")}
            </select>
            <button type="submit" class="btn sm">${svgIcon("search", 14)} بحث في السجل</button>
            ${(aq || aAction) ? '<a class="btn ghost sm" href="#/admin?tab=activity">مسح الفلتر</a>' : ""}
          </form>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:12px">
            <div style="font-weight:700;font-size:0.98rem">سجل الأنشطة الحي — مين دخل وعمل إيه؟ (${events.length})</div>
            <span class="chip info">مرتّب من الأحدث إلى الأقدم</span>
          </div>
          <div class="grid" style="gap:9px">${actRowsHtml}</div>
        </section>`;
    } else {
      const topActors = overview.top_active_users || [];
      tabBodyHtml = `
        <div class="grid cols-2">
          <section class="card" style="margin-bottom:0">
            <div class="card-head">
              <h3>${svgIcon("bar-chart", 18)} توزيع الأنشطة على المنصة</h3>
              <span class="spacer"></span>
              <span class="chip info"><span class="num">${k.total_audit_events || 0}</span> إجمالي</span>
            </div>
            ${renderAdminBreakdownChart(overview.activity_breakdown)}
          </section>

          <section class="card" style="margin-bottom:0">
            <div class="card-head">
              <h3>${svgIcon("trending-up", 18)} الأعضاء الأكثر تفاعلًا</h3>
              <span class="spacer"></span>
              <span class="chip ok">تحديث مباشر</span>
            </div>
            ${topActors.length
              ? `<div class="grid" style="gap:9px">
                  ${topActors.map((a, idx) => `
                    <div class="admin-top-actor">
                      <span class="admin-rank-num">${idx + 1}</span>
                      <span style="flex:1 1 auto;font-weight:600;font-size:0.88rem;min-width:0;overflow-wrap:anywhere">${esc(a.actor)}</span>
                      <span class="chip info"><b class="num">${a.events_count}</b> نشاط</span>
                    </div>`).join("")}
                </div>`
              : '<div class="empty" style="padding:20px"><b>لا توجد أنشطة مسجّلة بعد</b></div>'}

            <div style="margin-top:16px;padding-top:14px;border-top:1px solid var(--line);display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;text-align:center">
              <div class="admin-mini-stat">
                <b class="num">${k.job_seekers_count || 0}</b>
                <span>باحث عن عمل</span>
              </div>
              <div class="admin-mini-stat">
                <b class="num">${k.recruiters_count || 0}</b>
                <span>شركة / HR</span>
              </div>
              <div class="admin-mini-stat">
                <b class="num">${k.admins_count || 0}</b>
                <span>مدير نظام</span>
              </div>
            </div>
          </section>
        </div>`;
    }

    return `
      <section class="hero-box admin-hero">
        <div class="hero-top-row">
          <div>
            <div class="hero-kicker">${svgIcon("shield", 13)} RULE BRIDGE 4.2 — مركز قيادة مدير النظام (Admin Command Center)</div>
            <h1>نظام الإدارة الشامل والصلاحيات ومراقبة الأنشطة</h1>
            <p>تحكم كامل في الحسابات المسجّلة، صلاحيات المستخدمين، إيقاف وتفعيل الحسابات، وسجل حي يوضح كل من دخل المنصة وماذا فعل بالضبط.</p>
          </div>
          <div class="hero-actions">
            <button type="button" class="hero-btn-white" data-action="admin-open-create-user">
              ${svgIcon("plus", 15)} إضافة مستخدم / أدمن
            </button>
            <a class="hero-btn-light" href="#/team">
              ${svgIcon("users", 15)} إدارة Our Team
            </a>
            <button type="button" class="hero-btn-light" data-action="admin-export-users-csv">
              ${svgIcon("download", 15)} تصدير المستخدمين Excel (CSV)
            </button>
            <button type="button" class="hero-btn-light" data-action="admin-refresh">
              ${svgIcon("refresh", 15)} تحديث
            </button>
          </div>
        </div>
      </section>

      <section class="admin-kpi-grid">
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">إجمالي الحسابات المسجّلة</span>
            <span class="ico-badge sm">${svgIcon("users", 17)}</span>
          </div>
          <div class="kpi-val">${k.total_users || 0}</div>
          <div class="kpi-sub">باحث: ${k.job_seekers_count || 0} · شركات: ${k.recruiters_count || 0} · أدمن: ${k.admins_count || 0}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">حسابات نشطة / مسجّلون اليوم</span>
            <span class="ico-badge sm ok">${svgIcon("check-circle", 17)}</span>
          </div>
          <div class="kpi-val">${k.active_users_count || 0}</div>
          <div class="kpi-sub">موقوف: ${k.suspended_users_count || 0} · جدد اليوم: +${k.new_today_count || 0}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">دخول اليوم والجلسات النشطة</span>
            <span class="ico-badge sm teal">${svgIcon("log-in", 17)}</span>
          </div>
          <div class="kpi-val">${k.logged_in_today_count || 0}</div>
          <div class="kpi-sub">جلسات متصلة حاليًا: ${k.active_sessions_count || 0}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">إجمالي الأنشطة المسجّلة</span>
            <span class="ico-badge sm purple">${svgIcon("trending-up", 17)}</span>
          </div>
          <div class="kpi-val">${k.total_audit_events || 0}</div>
          <div class="kpi-sub">أنشطة اليوم: +${k.events_today || 0}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">أسئلة المستشار الذكي AI</span>
            <span class="ico-badge sm">${svgIcon("sparkles", 17)}</span>
          </div>
          <div class="kpi-val">${k.ai_questions_count || 0}</div>
          <div class="kpi-sub">استفسارات محلّلة عبر Gemini AI</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">الوظائف والتقديمات والشهادات</span>
            <span class="ico-badge sm warn">${svgIcon("award", 17)}</span>
          </div>
          <div class="kpi-val">${k.total_jobs || 0}</div>
          <div class="kpi-sub">تقديمات: ${k.total_applications || 0} · شهادات QR ناجحة: ${k.passed_exams || 0}</div>
        </div>
      </section>

      <div class="seg-tabs">
        <a class="seg-tab ${tab === "users" ? "active" : ""}" href="${tabHref("users")}">
          ${svgIcon("users", 16)}<span>المستخدمون والصلاحيات (${k.total_users || users.length})</span>
        </a>
        <a class="seg-tab ${tab === "activity" ? "active" : ""}" href="${tabHref("activity")}">
          ${svgIcon("clock", 16)}<span>سجل الأنشطة الحي (${events.length})</span>
        </a>
        <a class="seg-tab ${tab === "analytics" ? "active" : ""}" href="${tabHref("analytics")}">
          ${svgIcon("bar-chart", 16)}<span>التقارير والإحصائيات</span>
        </a>
      </div>

      ${tabBodyHtml}`;
  };

  async function openAdminUserActivityModal(userId) {
    $("#modal-root").innerHTML = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal modal-lg">
          <div class="loading" style="padding:28px"><div class="spinner"></div>جارٍ تحميل سجل نشاط المستخدم…</div>
        </div>
      </div>`;
    try {
      const data = await api(`/api/admin/users/${encodeURIComponent(userId)}/activity?limit=80`);
      const u = data.user;
      const evs = data.events || [];
      const apps = data.applications || [];
      const exams = data.exams || [];

      $("#modal-root").innerHTML = `
        <div class="modal-back" data-modal-backdrop="1">
          <div class="modal modal-lg modal-pro">
            <div class="modal-head">
              <div class="modal-head-title">
                <span class="avatar-dot" style="width:42px;height:42px;font-size:0.9rem">${esc(initialsOf(u.full_name))}</span>
                <div>
                  <h3>${esc(u.full_name)}</h3>
                  <div class="modal-sub email-ltr">${esc(u.email)} ${u.phone ? "· " + esc(u.phone) : ""}</div>
                </div>
              </div>
              <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                ${renderAdminRoleChip(u.role, u.role_label)}
                <span class="chip ${u.is_active ? "ok" : "danger"}">${u.is_active ? "نشط" : "موقوف"}</span>
                <button type="button" class="modal-close-btn" data-action="close-modal" aria-label="إغلاق">${svgIcon("x", 18)}</button>
              </div>
            </div>

            <div class="modal-body">
              <div class="admin-modal-summary">
                <span><b>مرات الدخول:</b> <span class="num">${u.login_count || 0}</span></span>
                <span><b>آخر دخول:</b> ${u.last_login_at ? fmtDateTime(u.last_login_at) : "لم يدخل بعد"}</span>
                <span><b>تاريخ التسجيل:</b> ${fmtDate(u.created_at)}</span>
                <span><b>المدينة:</b> ${esc(u.city || "—")}</span>
              </div>

              ${apps.length ? `
                <div style="margin:16px 0">
                  <div class="modal-section-lbl">${svgIcon("briefcase", 15)} الوظائف التي تقدّم لها (${apps.length})</div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap">
                    ${apps.map((a) => `<span class="chip info">${esc(a.job_title)} — ${esc(a.company_name)} (${esc(a.status)})</span>`).join("")}
                  </div>
                </div>` : ""}

              ${exams.length ? `
                <div style="margin:16px 0">
                  <div class="modal-section-lbl">${svgIcon("award", 15)} الاختبارات وشهادات QR (${exams.length})</div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap">
                    ${exams.map((ex) => `<a class="chip ${ex.passed ? "ok" : "warn"}" href="#/verify/${encodeURIComponent(ex.cert_code)}" data-action="close-modal">${svgIcon("qr", 12)} ${esc(ex.job_title)} (${ex.percentage}%)</a>`).join("")}
                  </div>
                </div>` : ""}

              <div style="margin-top:16px">
                <div class="modal-section-lbl">${svgIcon("clock", 15)} التسلسل الزمني الكامل لأنشطة الحساب (${evs.length})</div>
                ${evs.length
                  ? `<div class="grid" style="gap:8px;max-height:360px;overflow-y:auto;padding-inline-end:4px">
                      ${evs.map((ev) => `
                        <div class="admin-activity-row">
                          <div class="admin-activity-head">
                            <span class="chip ${adminActionChipClass(ev.action)}">${esc(ev.action_label)}</span>
                            <span style="font-weight:600;font-size:0.86rem;color:var(--ink)">${esc(ev.summary)}</span>
                            <span class="spacer"></span>
                            <span class="small muted">${fmtDateTime(ev.ts)}</span>
                          </div>
                        </div>`).join("")}
                    </div>`
                  : '<div class="empty" style="padding:18px"><b>لا توجد أنشطة مسجّلة لهذا الحساب حتى الآن</b></div>'}
              </div>
            </div>
          </div>
        </div>`;
    } catch (err) {
      $("#modal-root").innerHTML = "";
      toast(err.message, "err");
    }
  }

  function openAdminCreateUserModal() {
    $("#modal-root").innerHTML = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal modal-pro">
          <div class="modal-head">
            <div class="modal-head-title">
              <span class="ico-badge sm">${svgIcon("plus", 18)}</span>
              <div>
                <h3>إنشاء مستخدم أو مدير نظام جديد</h3>
                <div class="modal-sub">أضف حسابًا جديدًا بأي صلاحية مباشرة في قاعدة البيانات</div>
              </div>
            </div>
            <button type="button" class="modal-close-btn" data-action="close-modal" aria-label="إغلاق">${svgIcon("x", 18)}</button>
          </div>
          <form id="admin-create-user-form">
            <div class="modal-body">
              <div class="form-grid">
                <div class="field">
                  <label for="acu-name">الاسم الكامل *</label>
                  <input id="acu-name" required minlength="2" placeholder="الاسم الثلاثي" />
                </div>
                <div class="field">
                  <label for="acu-email">البريد الإلكتروني *</label>
                  <input id="acu-email" type="email" dir="ltr" required placeholder="user@example.com" />
                </div>
                <div class="field">
                  <label for="acu-pass">كلمة المرور (6 أحرف فأكثر) *</label>
                  <div class="pass-input-wrap">
                    <input id="acu-pass" type="password" dir="ltr" required minlength="6" autocomplete="new-password" placeholder="كلمة مرور قوية" data-pass-watch="1" />
                    <button type="button" class="pass-toggle-btn" data-action="toggle-pass-vis" data-target-id="acu-pass" aria-label="إظهار كلمة المرور" title="إظهار / إخفاء كلمة المرور">${svgIcon("eye", 16)}</button>
                  </div>
                  <div class="pass-kbd-warn" data-pass-warn="acu-pass" hidden></div>
                </div>
                <div class="field">
                  <label for="acu-role">الصلاحية *</label>
                  <select id="acu-role">
                    <option value="job_seeker">باحث عن عمل / طالب</option>
                    <option value="recruiter">مسؤول توظيف / شركة</option>
                    <option value="admin">مدير النظام (Admin)</option>
                  </select>
                </div>
                <div class="field">
                  <label for="acu-phone">رقم الهاتف</label>
                  <input id="acu-phone" dir="ltr" placeholder="010xxxxxxxx" />
                </div>
                <div class="field">
                  <label for="acu-city">المدينة</label>
                  <input id="acu-city" value="القاهرة" />
                </div>
                <div class="field full">
                  <label for="acu-company">اسم الشركة أو الجهة (اختياري)</label>
                  <input id="acu-company" placeholder="مثال: إدارة RULE BRIDGE أو اسم الشركة" />
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn ok" type="submit">${svgIcon("check-circle", 16)} إنشاء الحساب الآن</button>
              <button class="btn ghost" type="button" data-action="close-modal">إلغاء</button>
            </div>
          </form>
        </div>
      </div>`;

    const form = $("#admin-create-user-form");
    if (form) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = $("button[type='submit']", form);
        btn.disabled = true;
        try {
          await api("/api/admin/users", {
            method: "POST",
            body: {
              full_name: $("#acu-name").value.trim(),
              email: $("#acu-email").value.trim(),
              password: $("#acu-pass").value,
              role: $("#acu-role").value,
              phone: $("#acu-phone").value.trim(),
              city: $("#acu-city").value.trim() || "القاهرة",
              company_name: $("#acu-company").value.trim(),
            },
          });
          $("#modal-root").innerHTML = "";
          toast("تم إنشاء الحساب الجديد بنجاح!", "ok");
          render();
        } catch (err) {
          btn.disabled = false;
          toast(err.message, "err");
        }
      });
    }
  }

  function openAdminResetPasswordModal(userId, userName, userEmail) {
    $("#modal-root").innerHTML = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal modal-pro">
          <div class="modal-head">
            <div class="modal-head-title">
              <span class="ico-badge sm">${svgIcon("key", 18)}</span>
              <div>
                <h3>تحديث كلمة المرور</h3>
                <div class="modal-sub">الحساب: ${esc(userName || userId)}</div>
              </div>
            </div>
            <button type="button" class="modal-close-btn" data-action="close-modal" aria-label="إغلاق">${svgIcon("x", 18)}</button>
          </div>

          <form id="admin-reset-pass-form" autocomplete="off">
            <div class="modal-body">
              ${userEmail ? `
                <div class="modal-email-card">
                  <div>
                    <span class="modal-email-lbl">البريد الإلكتروني المستخدم للدخول</span>
                    <div class="modal-email-val email-ltr">${esc(userEmail)}</div>
                  </div>
                  <button type="button" class="btn xs soft" data-action="copy-text" data-copy="${esc(userEmail)}">${svgIcon("copy", 13)} نسخ البريد</button>
                </div>` : ""}

              <p class="small muted" style="margin:0 0 16px">أدخل كلمة المرور الجديدة (6 أحرف إنجليزية على الأقل). يمكنك إخفاؤها أو إظهارها عبر زر العين.</p>

              <div class="form-grid">
                <div class="field full">
                  <label for="arp-pass">كلمة المرور الجديدة *</label>
                  <div class="pass-input-wrap">
                    <input id="arp-pass" type="text" dir="ltr" required minlength="6" autocomplete="off" spellcheck="false" placeholder="مثال: Emad@2026" data-pass-watch="1" />
                    <button type="button" class="pass-toggle-btn" data-action="toggle-pass-vis" data-target-id="arp-pass" aria-label="إخفاء كلمة المرور" title="إظهار / إخفاء كلمة المرور">${svgIcon("eye-off", 16)}</button>
                  </div>
                  <div class="pass-kbd-warn" data-pass-warn="arp-pass" hidden></div>
                </div>
                <div class="field full">
                  <label for="arp-pass-confirm">تأكيد كلمة المرور الجديدة *</label>
                  <div class="pass-input-wrap">
                    <input id="arp-pass-confirm" type="text" dir="ltr" required minlength="6" autocomplete="off" spellcheck="false" placeholder="أعد كتابة كلمة المرور للتأكيد" data-pass-watch="1" />
                    <button type="button" class="pass-toggle-btn" data-action="toggle-pass-vis" data-target-id="arp-pass-confirm" aria-label="إخفاء تأكيد كلمة المرور" title="إظهار / إخفاء كلمة المرور">${svgIcon("eye-off", 16)}</button>
                  </div>
                  <div class="pass-kbd-warn" data-pass-warn="arp-pass-confirm" hidden></div>
                </div>
              </div>
            </div>

            <div class="modal-foot">
              <button class="btn" type="submit">${svgIcon("check", 16)} حفظ كلمة المرور الجديدة</button>
              <button class="btn ghost" type="button" data-action="close-modal">إلغاء</button>
            </div>
          </form>
        </div>
      </div>`;

    const form = $("#admin-reset-pass-form");
    if (form) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const p1 = $("#arp-pass").value;
        const p2 = $("#arp-pass-confirm").value;
        if (p1 !== p2) {
          toast("كلمتا المرور غير متطابقتين — يرجى التأكد من تطابقهما.", "err");
          return;
        }
        if (p1.trim().length < 6) {
          toast("كلمة المرور يجب أن تكون 6 أحرف حقيقية على الأقل بدون مسافات فارغة.", "err");
          return;
        }
        const btn = $("button[type='submit']", form);
        btn.disabled = true;
        try {
          await api(`/api/admin/users/${encodeURIComponent(userId)}`, {
            method: "PATCH",
            body: { new_password: p1 },
          });
          $("#modal-root").innerHTML = "";
          toast("تم تحديث كلمة المرور وحفظها بنجاح! يمكنك تسجيل الدخول بها الآن.", "ok");
          render();
        } catch (err) {
          btn.disabled = false;
          toast(err.message, "err");
        }
      });
    }
  };

  // ---- 2C) صفحة فريق التطوير وكروت الهوية الرسمية (#/team و #/team/{slug}) --

  function safeTeamPhoto(url) {
    const raw = String(url || "").trim();
    if (!raw) return "";
    if (raw.startsWith("team/") || raw.startsWith("data:image/") || /^https?:\/\//i.test(raw)) {
      return raw;
    }
    return "";
  }

  function renderTeamIdCard(m, extraClass) {
    const photoSrc = safeTeamPhoto(m.photo_url);
    const skills = (m.skills && m.skills.length ? m.skills : ["Software Development", "Web Solutions", "Mobile Apps", "System Automation"]).slice(0, 4);
    const nameEnLen = String(m.name_en || "").length;
    const titleEnLen = String(m.title_en || "").length;
    const nameEnCls = nameEnLen > 15 ? "is-compact" : "";
    const titleEnCls = titleEnLen > 22 ? "is-compact" : "";

    return `
      <div class="id-card-canvas ${extraClass || ""}" dir="ltr">
        <img class="id-card-bg" src="team/id-template.jpg" alt="Easy Way ID Card" />

        <div class="id-card-photo">
          ${photoSrc
            ? `<img src="${esc(photoSrc)}" alt="${esc(m.name_en)}" />`
            : `<div class="id-card-photo-fallback">${esc(initialsOf(m.name_ar || m.name_en))}</div>`}
        </div>

        <div class="id-card-name-box">
          <div class="id-card-name-en ${nameEnCls}">${esc(m.name_en)}</div>
          <div class="id-card-name-ar" dir="rtl">${esc(m.name_ar)}</div>
        </div>

        <div class="id-card-role-en ${titleEnCls}">${esc(m.title_en)}</div>
        <div class="id-card-role-ar" dir="rtl">${esc(m.title_ar)}</div>

        <div class="id-card-skills-row">
          ${skills.map((sk) => `<div class="id-card-skill-lbl">${esc(sk)}</div>`).join("")}
        </div>

        <div class="id-card-qr" title="${esc(m.profile_url || "")}">
          ${m.qr_svg || ""}
        </div>
      </div>`;
  }

  function renderTeamIdBackCard(m) {
    const shortUrl = String(m.profile_url || "").replace(/^https?:\/\//i, "");
    const roleShort = String(m.project_role || "").slice(0, 155);
    return `
      <div class="id-card-back" dir="rtl">
        <div class="id-back-top">
          <div class="id-back-top-row" dir="ltr">
            <span>Easy Way</span>
            <span class="id-back-code">${esc(m.member_code)}</span>
          </div>
          <div class="id-back-sub" dir="ltr">DEVELOPMENT TEAM · RULE BRIDGE</div>
        </div>
        <div class="id-back-body">
          <div>
            <div class="id-back-name-en" dir="ltr">${esc(m.name_en)}</div>
            <div class="id-back-name-ar">${esc(m.name_ar)} · ${esc(m.title_ar)}</div>
          </div>
          <div class="id-back-role">
            <b style="display:block;color:#1d4ed8;margin-bottom:0.6mm">الدور في مشروع RULE BRIDGE</b>
            ${esc(roleShort)}
          </div>
          <div class="id-back-qr">${m.qr_svg || ""}</div>
          <div class="id-back-url" dir="ltr">${esc(shortUrl)}</div>
        </div>
        <div class="id-back-foot">مدرسة الأورمان الثانوية لتكنولوجيا الحاسبات والإلكترونيات بالمعادي</div>
      </div>`;
  }

  function renderDuplexBatchPages(members) {
    const pages = [];
    for (let i = 0; i < members.length; i += 6) {
      const chunk = members.slice(i, i + 6);
      const frontSlots = [0, 1, 2, 3, 4, 5].map((idx) => chunk[idx] || null);
      // قلب أفقي لكل صف علشان الظهر يطابق الوش بالملّي عند الطباعة Double-Sided (Flip on Long Edge)
      const backSlots = [
        frontSlots[2], frontSlots[1], frontSlots[0],
        frontSlots[5], frontSlots[4], frontSlots[3],
      ];
      pages.push(`
        <div class="id-duplex-page">
          <div class="id-batch-head">الوجه الأمامي (Front) · Easy Way Development Team · مقاس الكارنيه 54×86mm (طباعة Scale 100% — وش وظهر Flip on Long Edge)</div>
          <div class="id-batch-grid">
            ${frontSlots.map((m) => m ? `
              <div class="id-crop-frame is-batch">
                <span class="crop-mark tl"></span><span class="crop-mark tr"></span>
                <span class="crop-mark bl"></span><span class="crop-mark br"></span>
                ${renderTeamIdCard(m, "id-card-batch")}
              </div>` : '<div class="id-crop-frame is-batch is-empty"></div>').join("")}
          </div>
        </div>
        <div class="id-duplex-page">
          <div class="id-batch-head">الوجه الخلفي (Back · معكوس أفقيًا تلقائيًا لتطابق الطباعة وش وظهر بالملّي مع الوجه الأمامي)</div>
          <div class="id-batch-grid">
            ${backSlots.map((m) => m ? `
              <div class="id-crop-frame is-batch">
                <span class="crop-mark tl"></span><span class="crop-mark tr"></span>
                <span class="crop-mark bl"></span><span class="crop-mark br"></span>
                ${renderTeamIdBackCard(m)}
              </div>` : '<div class="id-crop-frame is-batch is-empty"></div>').join("")}
          </div>
        </div>`);
    }
    return pages.join("");
  }

  function openAdminTeamMemberModal(member) {
    const isEdit = Boolean(member && member.slug);
    const m = member || {
      slug: "",
      member_code: "",
      name_en: "",
      name_ar: "",
      title_en: "",
      title_ar: "",
      department: "Easy Way Development Team",
      project_role: "",
      highlights: [],
      skills: ["Software Development", "Web Solutions", "Mobile Apps", "System Automation"],
      photo_url: "",
      sort_order: 10,
    };

    $("#modal-root").innerHTML = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal modal-lg modal-pro">
          <div class="modal-head">
            <div class="modal-head-title">
              <span class="ico-badge sm">${svgIcon(isEdit ? "edit" : "plus", 18)}</span>
              <div>
                <h3>${isEdit ? "تعديل بيانات عضو الفريق" : "إضافة عضو جديد إلى Our Team"}</h3>
                <div class="modal-sub">يتحدث الكارنيه والـ QR وصفحة العضو فورًا على الموقع</div>
              </div>
            </div>
            <button type="button" class="modal-close-btn" data-action="close-modal" aria-label="إغلاق">${svgIcon("x", 18)}</button>
          </div>
          <form id="admin-team-form">
            <div class="modal-body">
              <div class="form-grid">
                <div class="field">
                  <label for="tm-name-en">الاسم بالإنجليزية (يظهر أعلى الكارنيه) *</label>
                  <input id="tm-name-en" dir="ltr" required minlength="2" value="${esc(m.name_en)}" placeholder="ENG. EMAD NAGY" />
                </div>
                <div class="field">
                  <label for="tm-name-ar">الاسم بالعربية (يظهر تحته مباشرة) *</label>
                  <input id="tm-name-ar" required minlength="2" value="${esc(m.name_ar)}" placeholder="م. عماد ناجي" />
                </div>
                <div class="field">
                  <label for="tm-title-en">المسمى الوظيفي بالإنجليزية *</label>
                  <input id="tm-title-en" dir="ltr" required minlength="2" value="${esc(m.title_en)}" placeholder="QA & Testing Engineer" />
                </div>
                <div class="field">
                  <label for="tm-title-ar">المسمى الوظيفي بالعربية *</label>
                  <input id="tm-title-ar" required minlength="2" value="${esc(m.title_ar)}" placeholder="مهندسة اختبار وضمان الجودة" />
                </div>
                <div class="field">
                  <label for="tm-slug">رابط العضو المختصر (Slug للـ QR)</label>
                  <input id="tm-slug" dir="ltr" value="${esc(m.slug)}" ${isEdit ? "readonly" : ""} placeholder="يُولّد تلقائيًا مثل shaza-mohamed" />
                </div>
                <div class="field">
                  <label for="tm-order">الترتيب في الصفحة</label>
                  <input id="tm-order" type="number" min="1" max="999" value="${esc(m.sort_order || 10)}" />
                </div>
                <div class="field full">
                  <label for="tm-skills">الـ 4 مهارات أسفل أيقونات الكارنيه (مفصولة بفاصلة بالإنجليزية)</label>
                  <input id="tm-skills" dir="ltr" value="${esc((m.skills || []).join(", "))}" placeholder="Software Testing, Bug Tracking, Quality Assurance, Test Automation" />
                </div>
                <div class="field full">
                  <label for="tm-role">دور العضو في مشروع RULE BRIDGE</label>
                  <textarea id="tm-role" rows="3" placeholder="اكتب وصفًا واضحًا لمسؤوليات العضو ودوره في بناء المشروع…">${esc(m.project_role || "")}</textarea>
                </div>
                <div class="field full">
                  <label for="tm-highlights">أبرز المهام والإنجازات (سطر لكل نقطة)</label>
                  <textarea id="tm-highlights" rows="4" placeholder="نقطة 1&#10;نقطة 2&#10;نقطة 3">${esc((m.highlights || []).join("\n"))}</textarea>
                </div>
                <div class="field full">
                  <label for="tm-photo-file">تغيير / رفع صورة العضو الشخصية (اختياري — تُضغط تلقائيًا)</label>
                  <input id="tm-photo-file" type="file" accept="image/*" />
                  <input type="hidden" id="tm-photo-url" value="${esc(m.photo_url || "")}" />
                  <div class="small muted" id="tm-photo-status">${m.photo_url ? "توجد صورة محفوظة حاليًا — اختر ملفًا جديدًا فقط إذا أردت تغييرها." : "اختر صورة واضحة للوجه."}</div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn" type="submit">${svgIcon("check", 16)} حفظ بيانات العضو</button>
              ${isEdit ? `<button class="btn danger-soft" type="button" data-action="admin-delete-team" data-slug="${esc(m.slug)}">${svgIcon("trash", 15)} حذف العضو</button>` : ""}
              <button class="btn ghost" type="button" data-action="close-modal">إلغاء</button>
            </div>
          </form>
        </div>
      </div>`;

    const fileInp = $("#tm-photo-file");
    if (fileInp) {
      fileInp.addEventListener("change", () => {
        const file = fileInp.files && fileInp.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = () => {
          const img = new Image();
          img.onload = () => {
            const size = 480;
            const canvas = document.createElement("canvas");
            canvas.width = size;
            canvas.height = size;
            const ctx = canvas.getContext("2d");
            const minSide = Math.min(img.width, img.height);
            const sx = (img.width - minSide) / 2;
            const sy = (img.height - minSide) * 0.15;
            ctx.drawImage(img, sx, sy, minSide, minSide, 0, 0, size, size);
            const dataUrl = canvas.toDataURL("image/jpeg", 0.86);
            $("#tm-photo-url").value = dataUrl;
            const st = $("#tm-photo-status");
            if (st) st.textContent = "تم تجهيز الصورة الجديدة بنجاح — اضغط «حفظ بيانات العضو».";
          };
          img.src = String(reader.result || "");
        };
        reader.readAsDataURL(file);
      });
    }

    const form = $("#admin-team-form");
    if (form) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = $("button[type='submit']", form);
        btn.disabled = true;
        try {
          const skillsArr = ($("#tm-skills").value || "").split(",").map((x) => x.trim()).filter(Boolean).slice(0, 4);
          const highlightsArr = ($("#tm-highlights").value || "").split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
          const saved = await api("/api/admin/team?origin=" + encodeURIComponent(uiOrigin()), {
            method: "POST",
            body: {
              slug: ($("#tm-slug").value || "").trim() || null,
              name_en: $("#tm-name-en").value.trim(),
              name_ar: $("#tm-name-ar").value.trim(),
              title_en: $("#tm-title-en").value.trim(),
              title_ar: $("#tm-title-ar").value.trim(),
              project_role: $("#tm-role").value.trim(),
              skills: skillsArr,
              highlights: highlightsArr,
              photo_url: ($("#tm-photo-url").value || "").trim() || null,
              sort_order: Number($("#tm-order").value || 10),
              is_active: true,
            },
          });
          $("#modal-root").innerHTML = "";
          toast("تم حفظ بيانات عضو الفريق وتحديث الكارنيه بنجاح!", "ok");
          if (parseHash().name === "team") {
            location.hash = "#/team/" + encodeURIComponent(saved.slug);
          } else {
            render();
          }
        } catch (err) {
          btn.disabled = false;
          toast(err.message, "err");
        }
      });
    }
  }

  views.team = async function (route) {
    const slug = (route.params[0] || "").trim();
    const isAdmin = Boolean(state.profile && state.profile.role === "admin");
    const originQs = "?origin=" + encodeURIComponent(uiOrigin());

    // 1) صفحة عضو محدد (#/team/{slug}) — الملف الكامل + كارت الـ ID الحقيقي + طباعة PDF
    if (slug) {
      const m = await api("/api/team/" + encodeURIComponent(slug) + originQs, { skipAuth: true });
      state.activeTeamMember = m;
      const photoSrc = safeTeamPhoto(m.photo_url);

      return `
        <div class="no-print" style="margin-bottom:14px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
          <a class="btn ghost sm" href="#/team">← كل أعضاء فريق Our Team</a>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
            <span class="chip info email-ltr">${esc(m.member_code)}</span>
            <span class="chip ok">${svgIcon("shield-check", 13)} بطاقة موثّقة بـ QR حقيقي</span>
            ${isAdmin ? `<button type="button" class="btn soft sm" data-action="admin-edit-active-member">${svgIcon("edit", 14)} تعديل بيانات العضو</button>` : ""}
          </div>
        </div>

        <div class="team-detail-layout">
          <!-- عمود بيانات العضو ودوره في المشروع -->
          <section class="team-profile-col no-print">
            <div class="card team-profile-card">
              <div class="team-profile-top">
                <div class="team-profile-avatar">
                  ${photoSrc
                    ? `<img src="${esc(photoSrc)}" alt="${esc(m.name_en)}" />`
                    : `<div class="id-card-photo-fallback">${esc(initialsOf(m.name_ar))}</div>`}
                </div>
                <div style="flex:1 1 240px;min-width:0">
                  <div class="team-school-pill">${svgIcon("graduation-cap", 14)} مدرسة الأورمان الثانوية لتكنولوجيا الحاسبات والإلكترونيات بالمعادي</div>
                  <h1 class="team-member-en email-ltr">${esc(m.name_en)}</h1>
                  <div class="team-member-ar">${esc(m.name_ar)}</div>
                  <div class="team-role-badges">
                    <span class="chip info email-ltr">${esc(m.title_en)}</span>
                    <span class="chip teal">${esc(m.title_ar)}</span>
                  </div>
                </div>
              </div>

              <div class="team-section-block">
                <h2>${svgIcon("briefcase", 17)} الدور في مشروع RULE BRIDGE</h2>
                <p class="team-role-desc">${esc(m.project_role)}</p>
              </div>

              ${(m.highlights || []).length ? `
                <div class="team-section-block">
                  <h2>${svgIcon("check-circle", 17)} أبرز المهام والمسؤوليات التنفيذية</h2>
                  <ul class="team-highlights-list">
                    ${m.highlights.map((h) => `<li>${svgIcon("check", 14)}<span>${esc(h)}</span></li>`).join("")}
                  </ul>
                </div>` : ""}

              <div class="team-section-block">
                <h2>${svgIcon("layers", 17)} مجالات التخصص الأساسية</h2>
                <div style="display:flex;gap:8px;flex-wrap:wrap">
                  ${(m.skills || []).map((sk) => `<span class="chip email-ltr" style="padding:5px 12px">${esc(sk)}</span>`).join("")}
                </div>
              </div>

              <div class="team-verify-strip">
                <div class="team-verify-qr">${m.qr_svg || ""}</div>
                <div style="flex:1 1 200px;min-width:0">
                  <div style="font-weight:700;font-size:0.9rem;color:var(--ink)">التحقق الفوري عبر كود الـ QR الحقيقي</div>
                  <div class="small muted">عند مسح كود الـ QR المطبوع على الكارنيه بكاميرا أي هاتف، يفتح هذا الملف التعريفي مباشرة بدون تسجيل دخول.</div>
                  <div class="team-verify-url email-ltr">${esc(m.profile_url)}</div>
                </div>
                <button type="button" class="btn soft sm" data-action="copy-text" data-copy="${esc(m.profile_url)}">
                  ${svgIcon("copy", 14)} نسخ رابط الصفحة
                </button>
              </div>
            </div>
          </section>

          <!-- عمود معاينة وطباعة الـ ID Card بالمقاس الرسمي -->
          <aside class="team-id-col">
            <div class="card id-studio-card">
              <div class="card-head no-print" style="margin-bottom:12px">
                <h3>${svgIcon("award", 18)} بطاقة الهوية الرسمية (ID Card)</h3>
                <span class="spacer"></span>
                <span class="chip info email-ltr">54 × 86 mm</span>
              </div>

              <div class="id-print-sheet" id="id-card-print-root">
                <div class="id-crop-frame">
                  <span class="crop-mark tl"></span>
                  <span class="crop-mark tr"></span>
                  <span class="crop-mark bl"></span>
                  <span class="crop-mark br"></span>
                  ${renderTeamIdCard(m, "id-card-primary")}
                </div>
                <div class="id-a4-caption">Easy Way Development Team · مقاس الكارنيه القياسي CR80 (54×86mm) — قصّ على العلامات</div>
              </div>

              <div class="id-print-actions no-print">
                <button type="button" class="btn" style="width:100%" data-action="print-id-card" data-mode="cr80">
                  ${svgIcon("printer", 16)} طباعة ID (PDF بمقاس الكارنيه 54×86mm)
                </button>
                <button type="button" class="btn soft" style="width:100%" data-action="print-id-card" data-mode="a4">
                  ${svgIcon("download", 16)} طباعة ID على ورقة A4 للمكتبة (مع علامات القص)
                </button>
                <div class="small muted" style="text-align:center;line-height:1.55;margin-top:2px">
                  من نافذة الطباعة اختر <b>Save as PDF</b> ثم سلّم الملف للمكتبة للطباعة فورًا بالمقاس الحقيقي.
                </div>
              </div>
            </div>
          </aside>
        </div>`;
    }

    // 2) صفحة فريق العمل الكاملة (#/team — Our Team)
    const data = await api("/api/team" + originQs, { skipAuth: true });
    const members = data.members || [];
    state.teamMembersCache = {};
    members.forEach((m) => { state.teamMembersCache[m.slug] = m; });

    const cardsHtml = members.map((m) => {
      const photoSrc = safeTeamPhoto(m.photo_url);
      return `
        <article class="team-card">
          <div class="team-card-head">
            <a class="team-card-avatar" href="#/team/${encodeURIComponent(m.slug)}">
              ${photoSrc
                ? `<img src="${esc(photoSrc)}" alt="${esc(m.name_en)}" />`
                : `<div class="id-card-photo-fallback">${esc(initialsOf(m.name_ar))}</div>`}
            </a>
            <div style="flex:1 1 auto;min-width:0">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:4px">
                <span class="chip info email-ltr">${esc(m.member_code)}</span>
                <span class="chip ok">${svgIcon("qr", 12)} QR</span>
              </div>
              <a href="#/team/${encodeURIComponent(m.slug)}" class="team-card-name-en email-ltr">${esc(m.name_en)}</a>
              <div class="team-card-name-ar">${esc(m.name_ar)}</div>
            </div>
          </div>

          <div class="team-card-titles">
            <span class="team-title-en-pill email-ltr">${esc(m.title_en)}</span>
            <span class="team-title-ar-txt">${esc(m.title_ar)}</span>
          </div>

          <p class="team-card-bio">${esc(m.project_role)}</p>

          <div style="display:flex;gap:5px;flex-wrap:wrap">
            ${(m.skills || []).slice(0, 4).map((sk) => `<span class="chip email-ltr" style="font-size:0.71rem">${esc(sk)}</span>`).join("")}
          </div>

          <div class="team-card-foot">
            <div class="team-card-qr" title="امسح للانتقال لصفحة ${esc(m.name_ar)}">${m.qr_svg || ""}</div>
            <div class="team-card-btns">
              <a class="btn sm" href="#/team/${encodeURIComponent(m.slug)}">
                ${svgIcon("user", 14)} صفحة العضو والكارنيه
              </a>
              <a class="btn soft sm" href="#/team/${encodeURIComponent(m.slug)}?autoprint=cr80">
                ${svgIcon("printer", 14)} طباعة ID
              </a>
              ${isAdmin ? `<button type="button" class="btn ghost xs" data-action="admin-edit-team" data-slug="${esc(m.slug)}">${svgIcon("edit", 13)} تعديل</button>` : ""}
            </div>
          </div>
        </article>`;
    }).join("");

    return `
      <section class="hero-box team-hero no-print">
        <div class="hero-top-row">
          <div>
            <div class="hero-kicker">${svgIcon("users", 13)} ${esc(data.school_name)}</div>
            <h1>Our Team — Easy Way Development Team</h1>
            <p>فريق تطوير منصة RULE BRIDGE — «${esc(data.tagline)}». لكل عضو صفحة تعريفية مستقلة بدوره في المشروع، ورمز QR حقيقي قابل للمسح، وبطاقة ID جاهزة للطباعة PDF بمقاس الكارنيه القياسي للمكتبة.</p>
          </div>
          <div class="hero-actions">
            <button type="button" class="hero-btn-white" data-action="print-all-ids-a4">
              ${svgIcon("printer", 15)} طباعة كل الكروت وش وظهر (ورقة A4 واحدة)
            </button>
            ${isAdmin ? `
              <button type="button" class="hero-btn-light" data-action="admin-add-team">
                ${svgIcon("plus", 15)} إضافة عضو جديد
              </button>` : ""}
            ${!state.profile ? `<a class="hero-btn-light" href="#/auth">${svgIcon("log-in", 15)} تسجيل الدخول</a>` : ""}
          </div>
        </div>
      </section>

      <div class="team-grid no-print">
        ${cardsHtml}
      </div>

      <!-- ورقة الطباعة الجماعية وش وظهر A4 (صفحة أمامية + صفحة خلفية معكوسة تلقائيًا بمقاس 54×86mm) -->
      <section class="id-batch-sheet" id="id-batch-print-root" aria-hidden="true">
        ${renderDuplexBatchPages(members)}
      </section>`;
  };

  // ---- 3) الوظائف المتاحة (#/jobs) -----------------------------------------

  views.jobs = async function (route) {
    const q = (route.query.q || "").trim();
    const filter = route.query.filter || "all";
    const edu = route.query.edu || "";
    const skills = (route.query.skills || "").split(",").map((s) => s.trim()).filter(Boolean);
    const showQual = route.query.qual === "1" || Boolean(edu) || skills.length > 0;

    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (filter === "students") params.set("student_only", "true");
    if (filter === "remote") params.set("remote_only", "true");
    if (filter === "pwd") params.set("pwd_only", "true");
    if (filter === "trainings") params.set("free_training_only", "true");
    if (edu) params.set("education", edu);
    if (skills.length) params.set("skills", skills.join(","));
    if (state.profile) params.set("profile_id", state.profile.id);

    const [res, meta] = await Promise.all([
      api("/api/jobs" + (params.toString() ? "?" + params.toString() : "")),
      ensureMeta(),
    ]);

    const counts = res.counts || {};
    const quickJobs = ["Frontend Dev", "محاسب مالي", "مصمم جرافيك", "Flutter", "HR", "خدمة عملاء", "Data Analyst", "Cybersecurity"];

    const pillHref = (f) => {
      const p = new URLSearchParams();
      if (q) p.set("q", q);
      if (f !== "all") p.set("filter", f);
      if (edu) p.set("edu", edu);
      if (skills.length) p.set("skills", skills.join(","));
      return "#/jobs" + (p.toString() ? "?" + p.toString() : "");
    };

    const eduOpts = (meta.education_options || []).map((o) =>
      `<option value="${esc(o.code)}" ${o.code === edu ? "selected" : ""}>${esc(o.label)}</option>`
    ).join("");
    const skillSet = new Set(skills);
    const skillBtns = (meta.quick_skills || []).map((sk) => {
      const active = skillSet.has(sk.key);
      return `<button type="button" class="skill-toggle ${active ? "active" : ""}" data-qual-skill="${esc(sk.key)}">
        ${active ? svgIcon("check", 13) : svgIcon("plus", 13)}<span>${esc(sk.label)}</span>
      </button>`;
    }).join("");

    const qualPanel = showQual ? `
      <div class="card" style="border-color:#bfdbfe;background:#fbfdff">
        <div class="card-head">
          <h3>${svgIcon("graduation-cap", 18)} ابحث عن الوظيفة المناسبة بمؤهلاتك ومهاراتك</h3>
          <span class="spacer"></span>
          <a class="btn ghost sm" href="#/jobs${q ? "?q=" + encodeURIComponent(q) : ""}">إغلاق</a>
        </div>
        <form id="jobs-qual-form">
          <div class="form-grid">
            <div class="field">
              <label for="jq-edu">المؤهل الدراسي</label>
              <select id="jq-edu">${eduOpts}</select>
            </div>
            <div class="field">
              <label for="jq-text">اكتب مؤهلك أو مهاراتك بحرية</label>
              <input id="jq-text" value="${esc(q)}" placeholder="مثال: خريج تجارة وأعرف Excel ومحاسبة" />
            </div>
            <div class="field full">
              <label>اختر المهارات التي تتقنها حاليًا</label>
              <div class="skill-picker" id="jq-skills">${skillBtns}</div>
            </div>
          </div>
          <div style="display:flex;gap:8px;margin-top:14px;flex-wrap:wrap">
            <button class="btn" type="submit">${svgIcon("target", 16)} اعرض الوظائف المطابقة لمؤهلاتي</button>
            <a class="btn ghost" href="#/jobs">إعادة ضبط</a>
          </div>
        </form>
      </div>` : "";

    const dynHtml = renderDynamicOpportunityCard(res.dynamic_opportunity);

    return `
      <section class="hero-box">
        <h1>سوق الوظائف والتدريبات الموثّقة في مصر</h1>
        <p>نعرض فقط الوظائف والتدريبات المنشورة والموثّقة فعليًا — وإذا لم يتوفر إعلان لمسمى معين نوضح بصدق أنه «غير متاح الآن» ونقترح لك بدائل قريبة أو كورس تأهيلي بالـ AI.</p>
        <form class="hero-search" id="jobs-search-form">
          <input id="jobs-search-input" type="search" value="${esc(q)}"
                 placeholder="ابحث عن أي وظيفة… Frontend dev، محاسب، مصمم جرافيك، مهندس مدني، Video Editor، شغل أونلاين" />
          <button class="btn teal" type="submit">${svgIcon("search", 18)} بحث عن الوظائف</button>
        </form>
        <div class="quick-tags">
          <span style="font-size:0.78rem;color:#bfdbfe;font-weight:700">تخصصات مطلوبة:</span>
          ${quickJobs.map((j) => `<a class="quick-tag" href="#/jobs?q=${encodeURIComponent(j)}">${esc(j)}</a>`).join("")}
        </div>
      </section>

      <div class="filter-bar">
        <a class="filter-pill ${filter === "all" ? "active" : ""}" href="${pillHref("all")}">
          ${svgIcon("briefcase", 15)}<span>كل الفرص</span><span class="pill-count">${counts.all || 0}</span>
        </a>
        <a class="filter-pill ${filter === "students" ? "active" : ""}" href="${pillHref("students")}">
          ${svgIcon("graduation-cap", 15)}<span>وظائف للطلاب</span><span class="pill-count">${counts.students || 0}</span>
        </a>
        <a class="filter-pill ${filter === "remote" ? "active" : ""}" href="${pillHref("remote")}">
          ${svgIcon("wifi", 15)}<span>شغل أونلاين</span><span class="pill-count">${counts.remote || 0}</span>
        </a>
        <a class="filter-pill ${filter === "pwd" ? "active" : ""}" href="${pillHref("pwd")}">
          ${svgIcon("heart", 15)}<span>ذوي الهمم</span><span class="pill-count">${counts.pwd || 0}</span>
        </a>
        <a class="filter-pill ${filter === "trainings" ? "active" : ""}" href="${pillHref("trainings")}">
          ${svgIcon("award", 15)}<span>تدريبات مجانية</span><span class="pill-count">${counts.free_trainings || 0}</span>
        </a>
        <a class="filter-pill ${showQual ? "active" : ""}" style="margin-inline-start:auto" href="#/jobs?qual=${showQual ? "0" : "1"}${q ? "&q=" + encodeURIComponent(q) : ""}">
          ${svgIcon("sliders", 15)}<span>ابحث بمؤهلاتك</span>
        </a>
      </div>

      ${qualPanel}
      ${dynHtml}

      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:14px">
        <div style="font-weight:700;font-size:1.05rem">
          ${q
            ? `نتائج المنصة لـ «${esc(q)}» (${res.count})`
            : (filter === "pwd"
              ? `وظائف مخصصة ومجهّزة لذوي الهمم فقط (${res.count})`
              : (filter === "students"
                ? `وظائف مدفوعة مناسبة للطلاب بدوام مرن فقط (${res.count})`
                : (filter === "remote"
                  ? `وظائف شغل أونلاين 100% عن بُعد فقط (${res.count})`
                  : (filter === "trainings"
                    ? `التدريبات والمنح المجانية المعتمدة فقط (${res.count})`
                    : `كل الوظائف والتدريبات المتاحة الآن (${res.count})`))))}
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          ${(q || filter !== "all" || edu || skills.length) ? '<a class="btn ghost sm" href="#/jobs">عرض كل الوظائف</a>' : ""}
          <a class="btn soft sm" href="#/trainings">${svgIcon("graduation-cap", 15)} دليل التدريبات المجانية</a>
          <a class="btn soft sm" href="#/companies">${svgIcon("shield-check", 15)} الشركات الموثّقة</a>
          <a class="btn ghost sm" href="#/recruiter">${svgIcon("plus", 15)} للشركات: انشر وظيفة</a>
        </div>
      </div>

      <div class="jobs-grid">
        ${res.jobs.map((j) => renderJobCard(j, { highlightPwd: filter === "pwd" })).join("") || (res.dynamic_opportunity ? "" : `
          <div class="card" style="grid-column:1/-1">
            <div class="empty">
              <b>لم نجد وظيفة مطابقة تمامًا لهذه الفلاتر الآن</b>
              جرّب مسح الفلاتر أو افتح استوديو الكورسات المدمج.
              <div style="margin-top:14px;display:flex;gap:8px;justify-content:center;flex-wrap:wrap">
                <a class="btn" href="#/jobs">عرض كل الوظائف المتاحة</a>
                <a class="btn soft" href="#/learn">فتح استوديو الكورسات</a>
              </div>
            </div>
          </div>`)}
      </div>`;
  };

  // ---- 4) تفاصيل الوظيفة (#/job/{id}) --------------------------------------

  views.job = async function (route) {
    const jobId = route.params[0];
    if (!jobId) { location.hash = "#/jobs"; return ""; }
    const qs = state.profile ? "?profile_id=" + encodeURIComponent(state.profile.id) : "";
    const j = await api("/api/jobs/" + encodeURIComponent(jobId) + qs);

    const verifiedPlatforms = (j.platforms || []).filter((p) => p && safeUrl(p.url));
    const platformsHtml = verifiedPlatforms.map((p) => `
      <a class="platform-card" href="${esc(safeUrl(p.url))}" target="_blank" rel="noopener noreferrer">
        <b>${svgIcon("shield-check", 16)} ${esc(p.name)}</b>
        <span>${esc(p.kind || "رابط رسمي مباشر وموثّق")}</span>
        <span style="color:var(--ink-2);font-weight:600">${esc(p.label)}</span>
        <span class="p-cta">${svgIcon("external-link", 14)} فتح البوابة الرسمية للتقديم</span>
      </a>`).join("");

    const pwdBanner = j.is_pwd_friendly && j.pwd_support_note ? `
      <div style="margin-top:12px;padding:11px 14px;border-radius:12px;background:var(--ok-soft);color:var(--ok);font-size:0.85rem;font-weight:700;display:flex;align-items:center;gap:8px">
        ${svgIcon("heart", 17)}<span>دعم ذوي الهمم: ${esc(j.pwd_support_note)}</span>
      </div>` : "";

    const closedBanner = !j.is_active ? `
      <div style="margin-top:12px;padding:11px 14px;border-radius:12px;background:var(--danger-soft);color:var(--danger);font-size:0.85rem;font-weight:600;display:flex;align-items:center;gap:8px">
        ${svgIcon("archive", 17)}<span>هذه الوظيفة مغلقة حاليًا من قِبل مسؤول التوظيف، لكن يمكنك استعراض مهاراتها وكورساتها للتجهيز لفرص مماثلة.</span>
      </div>` : "";

    let applyActionHtml = "";
    if (j.already_applied) {
      applyActionHtml = `
        <a class="btn ok" id="job-apply-cta" href="#/dashboard">
          ${svgIcon("check-circle", 16)} تم التقديم مسبقًا — تابع من لوحة التحكم
        </a>`;
    } else if (!j.is_active) {
      applyActionHtml = `
        <button type="button" class="btn ghost" disabled>
          ${svgIcon("archive", 16)} التقديم مغلق لهذه الوظيفة
        </button>`;
    } else {
      applyActionHtml = `
        <button type="button" class="btn ok" id="job-apply-cta" data-action="open-apply-modal" data-job-id="${esc(j.id)}" data-job-title="${esc(j.title)}">
          ${svgIcon("send", 16)} ${state.profile ? "تقديم سريع ببياناتي المسجلة" : "تقديم على الوظيفة"}
        </button>`;
    }

    const companyTitleRow = j.company_id
      ? `<a href="#/company/${encodeURIComponent(j.company_id)}" style="display:inline-flex;align-items:center;gap:6px;font-weight:700;color:var(--primary)">
           <span>${esc(j.company_name)}</span>
           <span class="chip ok">${svgIcon("shield-check", 12)} شركة موثّقة</span>
         </a> · <span class="muted" style="font-weight:600">${esc(j.company_sector)}</span>`
      : `${esc(j.company_name)} · <span class="muted" style="font-weight:600">${esc(j.company_sector)}</span>`;

    const customQCount = Number(j.custom_questions_count || 0);
    const examBtnLabel = customQCount > 0
      ? `اختبار الوظيفة (+ ${customQCount} أسئلة خاصة بالشركة) + شهادة QR`
      : "اختبر نفسك واحصل على شهادة QR";

    const onboardingItems = Array.isArray(j.onboarding_preview) ? j.onboarding_preview : [];
    const onboardingPreviewHtml = onboardingItems.length
      ? `<div class="onboarding-preview-grid">
          ${onboardingItems.map((doc, idx) => `
            <div class="onboarding-preview-item">
              <span class="onboarding-num">${idx + 1}</span>
              <div style="flex:1 1 auto;min-width:0;font-size:0.86rem;font-weight:700;color:var(--ink)">${esc(doc.doc_label)}</div>
              <a class="btn xs soft" href="${esc(safeInternalLink(doc.guide_link || "#/docs?q=" + encodeURIComponent(doc.doc_guide_query || "")))}">
                ${svgIcon("landmark", 12)} كيف أستخرجه؟
              </a>
            </div>`).join("")}
        </div>`
      : '<div class="small muted">يمكنك تصفح دليل الأوراق الرسمية في مصر لمعرفة مسوغات التعيين المطلوبة.</div>';

    return `
      <div style="margin-bottom:12px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <a class="btn ghost sm" href="#/jobs">← الرجوع لكل الوظائف المتاحة</a>
        <span class="chip">${svgIcon("eye", 14)} <span class="num">${j.views_count || 0}</span> مشاهدة</span>
      </div>

      <section class="job-hero">
        <div style="display:flex;align-items:flex-start;gap:14px;flex-wrap:wrap">
          <span class="ico-badge ${j.is_free_training ? "purple" : ""}" style="width:54px;height:54px;flex-basis:54px">
            ${svgIcon(j.icon || "briefcase", 26)}
          </span>
          <div style="flex:1 1 280px">
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px">${jobBadgesHtml(j)}</div>
            <h1 style="margin:0;font-size:1.45rem;font-weight:700">${esc(j.title)}</h1>
            <div style="margin-top:4px;font-weight:600;color:var(--primary);font-size:0.95rem;display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              ${companyTitleRow}
            </div>
            <div class="job-meta-row" style="margin-top:8px">
              <span>${svgIcon("map-pin", 15)} ${esc(j.address || j.city)}</span>
              <span>${svgIcon("briefcase", 15)} ${esc(j.job_type_label)}</span>
              <span class="salary-txt">${esc(j.salary_range)}</span>
            </div>
          </div>
          <button type="button" class="btn ${j.is_saved ? "danger-soft" : "ghost"} sm"
                  data-action="toggle-save" data-job-id="${esc(j.id)}" data-save-mode="label">
            ${svgIcon("heart", 15)}<span>${j.is_saved ? "محفوظة في المفضلة" : "حفظ في المفضلة"}</span>
          </button>
        </div>
        <p style="margin:14px 0 0;color:var(--ink-2);font-size:0.93rem">${esc(j.description)}</p>
        ${pwdBanner}
        ${closedBanner}

        <div class="job-hero-actions">
          ${applyActionHtml}
          <a class="btn" href="#/exams/${encodeURIComponent(j.career_id)}?job=${encodeURIComponent(j.id)}">
            ${svgIcon("award", 16)} ${esc(examBtnLabel)}
          </a>
          <a class="btn teal" href="#/cv?career=${encodeURIComponent(j.career_id)}&job=${encodeURIComponent(j.id)}">
            ${svgIcon("file-text", 16)} أنشئ CV مخصص لهذه الوظيفة
          </a>
          <button type="button" class="btn soft" data-action="scroll-to-courses">
            ${svgIcon("play-circle", 16)} افتح الكورسات داخل المنصة
          </button>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("shield-check", 19)} 1) بوابة التقديم الرسمية الموثّقة لهذه الفرصة</h2>
          <span class="spacer"></span>
          <span class="chip ok">متوفرة فعليًا فقط (بدون روابط بحث عشوائية)</span>
        </div>
        <div class="platforms-grid">
          <div class="platform-card" style="border-color:#93c5fd;background:#f8fbff">
            <b>${svgIcon("briefcase", 16)} RULE BRIDGE — تقديم مباشر داخل المنصة</b>
            <span>إعلان موثّق ونشط حاليًا</span>
            <span style="color:var(--ink-2);font-weight:600">تقديم فوري ببياناتك مع إرفاق شهادة الـ QR ومتابعة حالة الطلب ومسوغات التعيين</span>
            ${j.is_active && !j.already_applied
              ? `<button type="button" class="btn xs ok" style="margin-top:6px;align-self:flex-start" data-action="open-apply-modal" data-job-id="${esc(j.id)}" data-job-title="${esc(j.title)}">${svgIcon("send", 13)} تقديم الآن</button>`
              : `<span class="p-cta">${j.already_applied ? "تم التقديم بالفعل" : "التقديم مغلق حاليًا"}</span>`}
          </div>
          ${platformsHtml}
        </div>
        <div class="small muted" style="margin-top:10px">
          ${svgIcon("info", 13)} نعرض فقط البوابات الرسمية والمنصات التي يتوفر عليها هذا الإعلان فعليًا — لا نعرض كروت Wuzzuf أو LinkedIn أو غيرها ما لم يكن الإعلان منشورًا عليها بالفعل.
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("map-pin", 19)} 2) لوكيشن مكان التوظيف والشركة على الخريطة</h2>
          <span class="spacer"></span>
          <span class="chip">${esc(j.city)}</span>
        </div>
        <div class="map-split">
          <iframe class="map-frame" src="${esc(safeUrl(j.map_embed_url))}" loading="lazy" title="خريطة موقع الوظيفة"></iframe>
          <div class="map-info">
            <div style="font-weight:700;font-size:1rem">${esc(j.company_name)}</div>
            <div class="small muted">${esc(j.address)}</div>
            <div class="chip">${esc(j.work_mode_label)}</div>
            <div class="small muted" dir="ltr" style="text-align:right">GPS: ${Number(j.lat).toFixed(4)}, ${Number(j.lng).toFixed(4)}</div>
            ${j.company_id ? `<a class="btn soft sm" href="#/company/${encodeURIComponent(j.company_id)}">${svgIcon("shield-check", 14)} عرض ملف الشركة الموثّق</a>` : ""}
            <a class="btn sm" style="margin-top:auto" href="${esc(safeUrl(j.google_maps_url))}" target="_blank" rel="noopener noreferrer">
              ${svgIcon("external-link", 15)} فتح الاتجاهات في Google Maps
            </a>
          </div>
        </div>
      </section>

      <section class="card" id="job-courses-section">
        <div class="card-head">
          <h2>${svgIcon("play-circle", 19)} 3) الخبرات المطلوبة وخارطة الكورسات (تعمل مباشرة من المنصة)</h2>
          <span class="spacer"></span>
          <span class="chip ok">أقوى شروحات يوتيوب داخل المنصة</span>
        </div>
        ${renderCourseStudioBlock(j.learning_roadmap, j.id)}
      </section>

      <section class="card" id="job-onboarding-section">
        <div class="card-head">
          <h2>${svgIcon("landmark", 19)} 4) الأوراق الرسمية ومسوغات التعيين المطلوبة عند القبول</h2>
          <span class="spacer"></span>
          <a class="btn soft sm" href="#/docs?q=${encodeURIComponent("مسوغات التعيين")}">${svgIcon("landmark", 14)} الدليل الكامل لمسوغات التعيين</a>
        </div>
        <p class="small muted" style="margin:0 0 14px">
          عند ترشيحك أو قبولك في هذه الوظيفة، يمكنك متابعة تجهيز هذه الـ 8 مستندات المصرية الرسمية حيًا مع قسم الـ HR من لوحة التحكم — واضغط «كيف أستخرجه؟» لمعرفة خطوات وأوراق أي مستند فورًا:
        </p>
        ${onboardingPreviewHtml}
      </section>`;
  };

  // ---- 4B) دليل الأوراق والخدمات الرسمية في مصر (#/docs و #/docs/{domain}) --

  views.docs = async function (route) {
    const domain = (route.params[0] || route.query.domain || "").trim();
    const q = (route.query.q || "").trim();
    const domains = await ensureGuideDomains();

    const quickDocChips = [
      "تغيير بيانات البطاقة",
      "مسوغات التعيين",
      "كعب عمل",
      "فيش وتشبيه",
      "ورق الجيش",
      "برنت تأمينات",
      "نموذج 111",
      "بطاقة الخدمات المتكاملة",
      "جواز سفر",
      "نقل ملكية سيارة",
    ];

    const heroHtml = `
      <section class="hero-box docs-hero">
        <div class="hero-top-row">
          <div>
            <div class="hero-kicker">${svgIcon("landmark", 13)} RULE BRIDGE 4.1 — دليل الأوراق الرسمية + المستشار الذكي AI</div>
            <h1>دليل الأوراق الرسمية وإجراءات الاستخراج في مصر</h1>
            <p>اكتب بالعامية المصرية أو المسمى الرسمي لتعرف فورًا التحليل الذكي المفصّل حسب حالتك، الأوراق المطلوبة التفاعلية، الخطوات، الرسوم، الجهة الحكومية (.gov.eg)، والخط الساخن.</p>
          </div>
          <div class="hero-actions">
            <a class="hero-btn-white" href="#/ai${q ? "?q=" + encodeURIComponent(q) : ""}">${svgIcon("sparkles", 15)} المستشار الذكي AI</a>
            ${(q || domain) ? `<a class="hero-btn-light" href="#/docs">${svgIcon("landmark", 15)} كل المجالات الخمسة</a>` : ""}
            ${showPublicAiConfigButton() ? `<button type="button" class="hero-btn-light" data-action="open-ai-settings">${svgIcon("sliders", 15)} إعدادات الـ AI</button>` : ""}
          </div>
        </div>
        <form class="hero-search" id="docs-search-form" data-domain="${esc(domain)}">
          <input id="docs-search-input" type="search" value="${esc(q)}"
                 placeholder="اكتب أي إجراء أو ورقة بالعامية المصرية… مثل: تغيير بيانات البطاقة، بطاقة الخدمات المتكاملة، نقل ملكية عربية، بدل فاقد بطاقة، تأسيس شركة، كعب عمل" />
          <button class="btn teal" type="submit">${svgIcon("search", 18)} ابحث وحلّل بالـ AI</button>
        </form>
        <div class="quick-tags">
          <span style="font-size:0.78rem;color:#bfdbfe;font-weight:700">الأكثر بحثًا في مصر:</span>
          ${quickDocChips.map((chip) => `<a class="quick-tag" href="#/docs?q=${encodeURIComponent(chip)}">${esc(chip)}</a>`).join("")}
        </div>
      </section>`;

    // وضع الصفحة الرئيسية للدليل (لا يوجد بحث ولا مجال محدد)
    if (!q && !domain) {
      state.activeSmartGuide = null;
      const portals = await api("/api/sources/portals").catch(() => []);
      const domainCardsHtml = domains.map((d) => {
        const clr = d.color || "#1d4ed8";
        const dispLabel = domainDisplayLabel(d.code, d.label);
        return `
          <a class="domain-card" href="#/docs/${encodeURIComponent(d.code)}">
            <div class="domain-card-top">
              <span class="ico-badge" style="background:${esc(clr)}18;color:${esc(clr)}">${svgIcon(d.icon || "landmark", 22)}</span>
              <span class="chip"><span class="num">${d.services_count || 0}</span> خدمات</span>
            </div>
            <h3>${esc(dispLabel)}</h3>
            <p>${esc(d.description)}</p>
            <div class="domain-card-cta">
              <span>عرض الخدمات والأوراق ←</span>
            </div>
          </a>`;
      }).join("");

      const topPortalsHtml = (portals || []).slice(0, 6).map((p) => `
        <a class="portal-card" href="${esc(safeUrl(p.url))}" target="_blank" rel="noopener noreferrer">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <b style="font-size:0.93rem">${svgIcon("shield-check", 15)} ${esc(p.name)}</b>
            ${p.hotline ? `<span class="chip teal">${svgIcon("phone", 12)} <span dir="ltr">${esc(p.hotline)}</span></span>` : ""}
          </div>
          <span class="small muted">${esc(p.description)}</span>
          <span class="small" style="color:var(--primary);font-weight:600;margin-top:auto">${svgIcon("external-link", 13)} ${esc(p.host || p.url)}</span>
        </a>`).join("");

      return `
        ${heroHtml}

        <section class="card" style="border-color:#93c5fd;background:linear-gradient(135deg,#eff6ff 0%,#f0fdfa 100%)">
          <div class="card-head" style="margin-bottom:8px">
            <h2>${svgIcon("sparkles", 19)} اسأل المستشار الذكي AI مباشرة عن أي إجراء مصري معقّد</h2>
            <span class="spacer"></span>
            <a class="btn sm" href="#/ai">${svgIcon("message", 14)} افتح المحادثة الكاملة ←</a>
            ${showPublicAiConfigButton() ? `<button type="button" class="btn xs ghost" data-action="open-ai-settings">${svgIcon("sliders", 13)} إعدادات محرك الـ AI</button>` : ""}
          </div>
          <p class="small muted" style="margin:0 0 12px">
            ${state.aiStatus && state.aiStatus.is_live_ai
              ? "مدعوم مباشرة بـ Gemini AI الحي + 25 دليلًا رسميًا وقاعدة بيانات المنصة للإجابة الفورية على أي سؤال مفتوح بدقة وخطوات عملية."
              : "يغطي المستشار الذكي 25+ دليلًا رسميًا تفصيليًا في مصر مع إمكانية ربط Google Gemini للإجابة الحية على أي سؤال مفتوح."}
          </p>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            ${["تغيير بيانات البطاقة", "بدل فاقد بطاقة", "بطاقة الخدمات المتكاملة", "نقل ملكية سيارة", "تأسيس شركة", "شهادة تحركات وتصريح عمل"].map((item) => `
              <a class="ai-followup-chip" href="#/docs?q=${encodeURIComponent(item)}">${svgIcon("sparkles", 13)}<span>${esc(item)}</span></a>`
            ).join("")}
          </div>
        </section>

        <div class="page-head" style="margin-bottom:12px">
          <div>
            <h2 style="margin:0;font-size:1.2rem;font-weight:700">المجالات الرسمية الخمسة في مصر</h2>
            <p class="small muted">اختر المجال لتصفح جميع الخدمات المعتمدة وقوائم الأوراق الرسمية مع التحقق الحي من المصدر.</p>
          </div>
        </div>

        <section class="domains-grid">${domainCardsHtml}</section>

        <section class="card">
          <div class="card-head">
            <h3>${svgIcon("clipboard-check", 18)} جاهز لاستلام وظيفة جديدة؟ جهّز مسوغات التعيين الـ 8</h3>
            <span class="spacer"></span>
            <a class="btn sm teal" href="#/docs?q=${encodeURIComponent("مسوغات التعيين")}">افتح الدليل التفاعلي لمسوغات التعيين ←</a>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            ${["تجديد بطاقة الرقم القومي", "شهادة ميلاد", "قيد جامعي", "فيش وتشبيه", "كعب عمل", "برنت تأمينات", "ورق الجيش", "نموذج 111"].map((item) => `
              <a class="filter-pill" href="#/docs?q=${encodeURIComponent(item)}">${svgIcon("landmark", 14)}<span>${esc(item)}</span></a>`
            ).join("")}
          </div>
        </section>

        ${topPortalsHtml ? `
          <section class="card">
            <div class="card-head">
              <h3>${svgIcon("globe", 18)} البوابات الحكومية المصرية الرسمية الموثّقة (.gov.eg)</h3>
            </div>
            <div class="portal-grid">${topPortalsHtml}</div>
          </section>` : ""}`;
    }

    // وضع البحث الذكي بالعامية المصرية أو تصفح مجال محدد
    const qs = new URLSearchParams();
    if (q) qs.set("q", q);
    if (domain) qs.set("domain", domain);
    const res = await api("/api/guide/smart-search?" + qs.toString());

    const domainPillsHtml = `
      <div class="filter-bar">
        <a class="filter-pill ${!domain ? "active" : ""}" href="#/docs${q ? "?q=" + encodeURIComponent(q) : ""}">
          ${svgIcon("landmark", 14)}<span>كل المجالات</span>
        </a>
        ${domains.map((d) => `
          <a class="filter-pill ${domain === d.code ? "active" : ""}" href="#/docs/${encodeURIComponent(d.code)}${q ? "?q=" + encodeURIComponent(q) : ""}">
            ${svgIcon(d.icon || "landmark", 14)}<span>${esc(domainDisplayLabel(d.code, d.label))}</span>
            <span class="pill-count">${d.services_count || 0}</span>
          </a>`).join("")}
      </div>`;

    // بطاقة التحليل الذكي الموحدة (تجمع ai_analysis + smart_guide بدون أي تكرار!)
    let unifiedAiHtml = "";
    if (res.ai_analysis || res.smart_guide) {
      const sg = res.smart_guide || null;
      const scopeKey = "docs:" + ((sg && sg.concept) || hashDocKey(q || (sg && sg.title) || "guide"));
      state.activeSmartGuide = sg ? { guide: sg, scopeKey: scopeKey } : null;
      unifiedAiHtml = renderAiAnalysisCard(res.ai_analysis, {
        context: "docs",
        query: q,
        smartGuide: sg,
        scopeKey: scopeKey,
      });
    } else {
      state.activeSmartGuide = null;
    }

    const understoodBanner = q && res.understood_label && !unifiedAiHtml ? `
      <div class="card" style="padding:13px 16px;background:var(--primary-soft);border-color:#bfdbfe;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
        <div style="display:flex;align-items:center;gap:8px;font-weight:600;font-size:0.9rem;color:var(--ink)">
          ${svgIcon("sparkles", 17)}
          <span>فهمنا بحثك: ${esc(res.understood_label)}</span>
          ${res.inferred_domain_label ? `<span class="chip info">${esc(domainDisplayLabel(res.inferred_domain, res.inferred_domain_label))}</span>` : ""}
        </div>
        <a class="btn xs ghost" href="#/docs">بحث جديد</a>
      </div>` : "";

    // جسر سلس لو المستخدم بحث عن مسار وظيفي داخل دليل الأوراق
    const careerBridgeHtml = res.career_guide ? `
      <div class="card" style="border-color:#93c5fd;background:var(--primary-soft)">
        <div class="card-head" style="margin-bottom:6px">
          <h3>${svgIcon("briefcase", 18)} هل تبحث عن وظائف وكورسات «${esc(res.career_guide.title)}»؟</h3>
          <span class="spacer"></span>
          <a class="btn sm" href="#/jobs?q=${encodeURIComponent(res.career_guide.title_en || res.career_guide.title)}">عرض الوظائف ←</a>
          <a class="btn sm teal" href="#/learn/${encodeURIComponent(res.career_guide.id)}">افتح استوديو الكورسات</a>
        </div>
        <div class="small muted">وإذا قُبلت في الوظيفة، يمكنك تصفح <a href="#/docs?q=${encodeURIComponent("مسوغات التعيين")}">قائمة مسوغات التعيين الرسمية الـ 8</a>.</div>
      </div>` : "";

    const servicesList = res.services || [];
    const servicesHtml = servicesList.length ? `
      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("clipboard-check", 19)} الخدمات الرسمية المسجلة والمعتمدة (${servicesList.length})</h2>
          <span class="spacer"></span>
          <span class="chip ok">اضغط على أي خدمة لقائمة الأوراق والتحقق الحي</span>
        </div>
        <div class="jobs-grid">
          ${servicesList.map((s) => `
            <a class="service-card" href="#/service/${encodeURIComponent(s.rule_id)}">
              <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:8px">
                <span class="ico-badge sm">${svgIcon(s.domain_icon || "landmark", 17)}</span>
                <div style="flex:1 1 auto;min-width:0">
                  <div style="display:flex;gap:5px;flex-wrap:wrap;margin-bottom:4px">
                    <span class="chip info" dir="ltr">${esc(s.rule_id)}</span>
                    <span class="chip">${esc(domainDisplayLabel(s.domain, s.domain_label))}</span>
                    ${s.has_conflict ? `<span class="chip warn">${svgIcon("alert-triangle", 12)} تعارض مصادر</span>` : ""}
                  </div>
                  <h3 style="margin:0;font-size:0.98rem;font-weight:700;color:var(--ink)">${esc(s.title)}</h3>
                </div>
              </div>
              <p class="job-card-desc">${esc(s.summary || s.service)}</p>
              <div class="job-meta-row">
                <span>${svgIcon("file-text", 13)} <b class="num">${s.required_docs_count || 0}</b> أوراق مطلوبة</span>
                <span>${svgIcon("shield", 13)} <b class="num">${s.conditions_count || 0}</b> شروط</span>
                ${s.prerequisites_count ? `<span>${svgIcon("layers", 13)} <b class="num">${s.prerequisites_count}</b> خطوات سابقة</span>` : ""}
              </div>
              <div class="job-card-foot" style="padding-top:10px">
                <span class="small muted">${esc(s.source_name)}</span>
                <span style="font-size:0.81rem;font-weight:600;color:var(--primary)">عرض الأوراق والتحقق ←</span>
              </div>
            </a>`).join("")}
        </div>
      </section>` : (!unifiedAiHtml ? `
        <div class="card">
          <div class="empty">
            <b>لم نجد خدمة مسجلة مطابقة تمامًا لهذا البحث</b>
            استخدم البوابات الحكومية الرسمية وروابط البحث المباشر في (.gov.eg) أدناه أو جرّب إحدى الكلمات السريعة بالأعلى.
          </div>
        </div>` : "");

    const portals = res.official_portals || [];
    const directSearches = res.direct_official_searches || [];
    const portalsSectionHtml = (portals.length || directSearches.length) ? `
      <section class="card">
        <div class="card-head">
          <h3>${svgIcon("globe", 18)} البوابات الحكومية المصرية الرسمية المرتبطة</h3>
        </div>
        ${portals.length ? `
          <div class="portal-grid">
            ${portals.map((p) => `
              <a class="portal-card" href="${esc(safeUrl(p.url))}" target="_blank" rel="noopener noreferrer">
                <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
                  <b style="font-size:0.93rem">${svgIcon("shield-check", 15)} ${esc(p.name)}</b>
                  ${p.hotline ? `<span class="chip teal">${svgIcon("phone", 12)} <span dir="ltr">${esc(p.hotline)}</span></span>` : ""}
                </div>
                <span class="small muted">${esc(p.description)}</span>
                <span class="small" style="color:var(--primary);font-weight:600;margin-top:auto">${svgIcon("external-link", 13)} فتح البوابة الرسمية</span>
              </a>`).join("")}
          </div>` : ""}
        ${directSearches.length ? `
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:14px">
            ${directSearches.map((ds) => `
              <a class="btn soft sm" href="${esc(safeUrl(ds.url))}" target="_blank" rel="noopener noreferrer">
                ${svgIcon("search", 14)} ${esc(ds.label)}
              </a>`).join("")}
          </div>` : ""}
      </section>` : "";

    return `
      ${heroHtml}
      ${domainPillsHtml}
      ${understoodBanner}
      ${unifiedAiHtml}
      ${careerBridgeHtml}
      ${servicesHtml}
      ${portalsSectionHtml}`;
  };

  // ---- 4B-AI) صفحة المحادثة الذكية الكاملة (#/ai و #/ai?q=...) ---------------

  views.ai = async function (route) {
    const [st] = await Promise.all([
      fetchAiStatus(true),
      ensureCareers().catch(() => []),
    ]);

    const isLive = Boolean(st && st.is_live_ai);
    const engineLabel = (st && st.active_engine_label) || "المحرك المصري الذكي المدمج (RAG + 25 دليل رسمي)";
    const autoQ = (route.query.q || "").trim();

    if (autoQ) {
      state.aiPendingAutoQuery = autoQ;
    } else {
      state.aiPendingAutoQuery = "";
    }

    const modePillsHtml = AI_MODES.map((m) => `
      <button type="button" class="ai-mode-pill ${state.aiMode === m.id ? "active" : ""}" data-action="ai-set-mode" data-mode="${esc(m.id)}">
        ${svgIcon(m.icon, 14)} <span>${esc(m.label)}</span>
      </button>`).join("");

    const startersHtml = AI_STARTERS.map((s) => `
      <button type="button" class="ai-starter-btn" data-action="ai-starter" data-q="${esc(s.q)}">
        <span class="ico-badge sm">${svgIcon(s.icon, 16)}</span>
        <span>${esc(s.q)}</span>
      </button>`).join("");

    return `
      <section class="hero-box ai-hero">
        <div class="hero-top-row">
          <div>
            <div class="hero-kicker">${svgIcon("sparkles", 13)} RULE BRIDGE 4.1 — الذكاء الاصطناعي الهجين + Live SQLite RAG</div>
            <h1>المستشار الذكي للأوراق الرسمية والتوظيف في مصر</h1>
            <p>محادثة متعددة الأدوار تفهم العامية المصرية وتجيبك بخطة عملية مقسّمة حسب حالتك مع قوائم أوراق تفاعلية وروابط الوظائف والكورسات والبوابات الرسمية (.gov.eg).</p>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:8px">
              <span id="ai-hero-engine-badge" class="chip ${isLive ? "ok" : "info"}">
                ${svgIcon(isLive ? "zap" : "cpu", 13)} <span>${esc(engineLabel)}</span>
              </span>
              ${st && st.use_google_search && st.active_engine === "gemini" ? `<span class="chip ok">${svgIcon("globe", 12)} Google Search Grounding مفعل</span>` : ""}
            </div>
          </div>
          <div class="hero-actions">
            ${showPublicAiConfigButton()
              ? `<button type="button" class="hero-btn-white" data-action="open-ai-settings">
                   ${svgIcon("sliders", 15)} إعدادات محرك الـ AI
                 </button>`
              : `<a class="hero-btn-white" href="#/docs">${svgIcon("landmark", 15)} دليل الأوراق الرسمية</a>`}
            <button type="button" class="hero-btn-light" data-action="ai-clear-chat">
              ${svgIcon("trash", 15)} مسح المحادثة
            </button>
          </div>
        </div>
        <div class="ai-mode-bar" role="group" aria-label="نطاق التحليل">
          ${modePillsHtml}
        </div>
      </section>

      <div style="margin-bottom:8px;font-weight:700;font-size:0.9rem;color:var(--ink-2);display:flex;align-items:center;gap:6px">
        ${svgIcon("sparkles", 15)} <span>أسئلة مقترحة شائعة في مصر (اضغط للإرسال فورًا):</span>
      </div>
      <div class="ai-starters-grid">${startersHtml}</div>

      <div class="ai-chat-thread" id="ai-chat-thread" aria-live="polite">
        ${renderAiChatThreadHtml()}
      </div>

      <div class="ai-composer-sticky no-print">
        <form class="ai-composer-form" id="ai-chat-form">
          <textarea id="ai-chat-input" rows="1" placeholder="اكتب سؤالك بالعامية المصرية… مثال: عايز أغير المهنة والعنوان في البطاقة، أو إيه الوظائف المتاحة لخريج تجارة؟" aria-label="سؤال للمستشار الذكي"></textarea>
          <button class="btn" type="submit" id="ai-chat-submit">
            ${svgIcon("send", 16)} <span>اسأل المستشار الذكي</span>
          </button>
        </form>
        <div class="small muted" style="margin-top:6px;display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:0.74rem">
          <span>اضغط Enter للإرسال (أو Shift+Enter لسطر جديد) · تُحفظ المحادثة تلقائيًا أثناء تصفحك للوظائف والخدمات.</span>
          <a href="#/docs" style="font-weight:600">الانتقال لدليل الأوراق الرسمية ←</a>
        </div>
      </div>`;
  };

  // ---- 4C) صفحة تفاصيل خدمة رسمية وقائمة الأوراق والتحقق الحي (#/service/{rule_id}) --

  views.service = async function (route) {
    const ruleId = (route.params[0] || "").trim();
    if (!ruleId) { location.hash = "#/docs"; return ""; }
    const svc = await api("/api/guide/services/" + encodeURIComponent(ruleId));
    state.activeServiceDetail = svc;

    const hasAgeCond = (svc.conditions || []).some((c) => c.is_age);
    const srcUrl = safeUrl(svc.source_url);

    const conflictsHtml = (svc.conflicts || []).length ? `
      <div class="conflict-box">
        <div style="font-weight:700;display:flex;align-items:center;gap:7px">
          ${svgIcon("alert-triangle", 18)}<span>تنبيه شفافية: يوجد اختلاف بين مصدرين رسميين بخصوص هذه الخدمة</span>
        </div>
        ${svc.conflicts.map((cf) => `
          <div class="small">
            <b>${esc(cf.title)}:</b> ${esc(cf.explanation)}
            ${(cf.sources || []).length ? `<div class="muted">المصادر: ${cf.sources.map(esc).join(" · ")}</div>` : ""}
          </div>`).join("")}
      </div>` : "";

    const notReqHtml = (svc.not_required_documents || []).length ? `
      <div style="margin-top:14px;padding:12px 14px;border-radius:12px;background:var(--surface-2);border:1px solid var(--line)">
        <div style="font-weight:700;font-size:0.86rem;margin-bottom:6px;color:var(--ok)">${svgIcon("check-circle", 15)} مستندات غير مطلوبة لهذه الخدمة (توفيرًا لوقتك):</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          ${svc.not_required_documents.map((d) => `<span class="chip ok">${esc(d.label)}</span>`).join("")}
        </div>
      </div>` : "";

    const conditionsCardHtml = (svc.conditions || []).length ? `
      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("shield", 19)} الشروط المطلوبة للخدمة</h2>
        </div>
        <div style="display:grid;gap:8px">
          ${svc.conditions.map((c) => `
            <div style="padding:10px 14px;border-radius:11px;border:1px solid var(--line);background:var(--surface-2);font-weight:700;font-size:0.89rem;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
              <span>${esc(c.display)}</span>
              ${c.is_age ? '<span class="chip info">قابل للفحص الفوري بالسن</span>' : '<span class="chip">يراجعه الموظف المختص</span>'}
            </div>`).join("")}
        </div>
        ${hasAgeCond ? `
          <form class="age-checker-bar" id="service-age-check-form" data-rule-id="${esc(svc.rule_id)}">
            <label for="service-age-input" style="font-weight:600;font-size:0.86rem">${svgIcon("target", 15)} فحص فوري لشرط السن:</label>
            <input id="service-age-input" type="number" min="1" max="120" required placeholder="مثال: 22" />
            <button type="submit" class="btn sm">${svgIcon("check-circle", 14)} فحص الشرط والأوراق</button>
            <div id="service-age-result" style="flex:1 1 220px"></div>
          </form>` : ""}
      </section>` : "";

    const prereqsHtml = (svc.prerequisites || []).length || (svc.dependent_services || []).length ? `
      <div class="grid cols-2">
        ${(svc.prerequisites || []).length ? `
          <section class="card" style="margin-bottom:0">
            <div class="card-head"><h3>${svgIcon("layers", 18)} خطوات سابقة لازم تخلصها الأول</h3></div>
            <div style="display:grid;gap:9px">
              ${svc.prerequisites.map((pr) => `
                <a class="platform-card" href="#/service/${encodeURIComponent(pr.rule_id)}">
                  <b>${svgIcon("landmark", 15)} ${esc(pr.title)}</b>
                  <span>${esc(pr.note || pr.service)}</span>
                  <span class="p-cta">عرض أوراق الخطوة السابقة ←</span>
                </a>`).join("")}
            </div>
          </section>` : ""}
        ${(svc.dependent_services || []).length ? `
          <section class="card" style="margin-bottom:0">
            <div class="card-head"><h3>${svgIcon("sparkles", 18)} خدمات أخرى تعتمد على هذه الورقة</h3></div>
            <div style="display:grid;gap:9px">
              ${svc.dependent_services.map((dp) => `
                <a class="platform-card" href="#/service/${encodeURIComponent(dp.rule_id)}">
                  <b>${svgIcon("file-text", 15)} ${esc(dp.title)}</b>
                  <span>${esc(dp.note || dp.service)}</span>
                  <span class="p-cta">عرض تفاصيل الخدمة ←</span>
                </a>`).join("")}
            </div>
          </section>` : ""}
      </div>
      <div style="height:18px"></div>` : "";

    return `
      <div style="margin-bottom:12px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <a class="btn ghost sm" href="#/docs">← دليل الأوراق الرسمية</a>
          <a class="btn soft sm" href="#/docs/${encodeURIComponent(svc.domain)}">${esc(domainDisplayLabel(svc.domain, svc.domain_label))}</a>
        </div>
        <span class="chip info" dir="ltr">${esc(svc.rule_id)} · v${svc.version_no}</span>
      </div>

      ${conflictsHtml}

      <section class="job-hero">
        <div style="display:flex;align-items:flex-start;gap:14px;flex-wrap:wrap">
          <span class="ico-badge teal" style="width:54px;height:54px;flex-basis:54px">${svgIcon(svc.domain_icon || "landmark", 26)}</span>
          <div style="flex:1 1 280px">
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px">
              <span class="chip info">${esc(domainDisplayLabel(svc.domain, svc.domain_label))}</span>
              <span class="chip ok">${svgIcon("check-circle", 12)} ${esc(svc.effective_state || "ساري")}</span>
              <span class="chip">أهمية المراجعة: ${esc(svc.risk_label)}</span>
              ${svc.source_is_official ? `<span class="chip teal">${svgIcon("shield-check", 12)} مصدر رسمي موثّق</span>` : ""}
            </div>
            <h1 style="margin:0;font-size:1.45rem;font-weight:700">${esc(svc.title)}</h1>
            <p style="margin:6px 0 0;color:var(--ink-2);font-size:0.93rem">${esc(svc.summary)}</p>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("clipboard-check", 19)} قائمة الأوراق الرسمية المطلوبة (علّم على الجاهز معاك)</h2>
        </div>
        <div id="service-checklist-root">${renderServiceChecklistInner(svc)}</div>
        ${notReqHtml}
        <p class="small muted" style="margin:12px 0 0;font-size:0.78rem">${esc(svc.disclaimer)}</p>
      </section>

      ${conditionsCardHtml}
      ${prereqsHtml}

      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("shield-check", 19)} المصدر الرسمي والتحقق الحي عبر Python</h2>
          <span class="spacer"></span>
          <button type="button" class="btn teal sm" data-action="verify-rule-source" data-rule-id="${esc(svc.rule_id)}">
            ${svgIcon("refresh", 14)} تحقق حي من المصدر الرسمي عبر Python
          </button>
        </div>

        <div class="authority-bar" style="margin-top:0">
          <div>
            <div style="font-weight:700;font-size:0.95rem">${esc(svc.source_name)}</div>
            <div class="small muted" style="display:flex;gap:12px;flex-wrap:wrap;margin-top:3px">
              ${svc.source_authority_name ? `<span>${svgIcon("shield-check", 13)} ${esc(svc.source_authority_name)}</span>` : ""}
              ${svc.source_hotline ? `<span>${svgIcon("phone", 13)} الخط الساخن: <b dir="ltr">${esc(svc.source_hotline)}</b></span>` : ""}
              <span>تاريخ المصدر: ${esc(svc.source_date)}</span>
              <span>تاريخ السريان: ${esc(svc.effective_date)}</span>
            </div>
          </div>
          ${srcUrl ? `<a class="btn soft sm" href="${esc(srcUrl)}" target="_blank" rel="noopener noreferrer">${svgIcon("external-link", 14)} فتح رابط المصدر الرسمي</a>` : ""}
        </div>

        <div id="service-verify-result"></div>
      </section>`;
  };

  // ---- 4D) دليل الشركات المصرية الموثّقة (#/companies) ----------------------

  views.companies = async function (route) {
    const q = (route.query.q || "").trim();
    const res = await api("/api/companies" + (q ? "?q=" + encodeURIComponent(q) : ""));
    const companies = res.companies || [];

    return `
      <section class="hero-box">
        <div class="hero-top-row">
          <div>
            <div class="hero-kicker">${svgIcon("shield-check", 13)} بوابة الشركات الموثّقة B2B — RULE BRIDGE 4.1</div>
            <h1>دليل الشركات والمؤسسات المصرية الموثّقة</h1>
            <p>تعرّف على أبرز الشركات والمؤسسات التقنية والمصرفية في مصر، مواقعها على الخريطة، سياسات تمكين ذوي الهمم، والوظائف والتدريبات المفتوحة بها.</p>
          </div>
          <div class="hero-actions">
            <a class="hero-btn-white" href="#/recruiter?tab=company">${svgIcon("building", 15)} سجّل أو حدّث ملف شركتك</a>
            <a class="hero-btn-light" href="#/jobs">${svgIcon("briefcase", 15)} كل الوظائف</a>
          </div>
        </div>
        <form class="hero-search" id="companies-search-form">
          <input id="companies-search-input" type="search" value="${esc(q)}"
                 placeholder="ابحث باسم الشركة أو القطاع أو المدينة… مثل: Paymob، Vodafone، Fawry، بنك مصر، Fintech، القرية الذكية" />
          <button class="btn teal" type="submit">${svgIcon("search", 17)} بحث في الشركات</button>
        </form>
      </section>

      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:14px">
        <div style="font-weight:700;font-size:1.05rem">
          ${q ? `نتائج البحث عن «${esc(q)}» (${companies.length})` : `الشركات والمؤسسات الموثّقة (${companies.length})`}
        </div>
        ${q ? '<a class="btn ghost sm" href="#/companies">عرض كل الشركات</a>' : ""}
      </div>

      <div class="companies-grid">
        ${companies.map(renderCompanyCard).join("") || '<div class="card" style="grid-column:1/-1"><div class="empty"><b>لم نجد شركة مطابقة لهذا البحث</b><a class="btn sm" href="#/companies">عرض كل الشركات الموثّقة</a></div></div>'}
      </div>`;
  };

  // ---- 4E) الصفحة العامة للشركة الموثّقة (#/company/{id}) ------------------

  views.company = async function (route) {
    const cid = (route.params[0] || "").trim();
    if (!cid) { location.hash = "#/companies"; return ""; }
    const c = await api("/api/companies/" + encodeURIComponent(cid));
    const webUrl = safeUrl(c.website);
    const openJobs = c.open_jobs || [];
    const freeTrainings = c.free_trainings || [];

    return `
      <div style="margin-bottom:12px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <a class="btn ghost sm" href="#/companies">← الرجوع لدليل الشركات الموثّقة</a>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <span class="chip info">${svgIcon("briefcase", 13)} <span class="num">${openJobs.length}</span> وظائف مفتوحة</span>
          <span class="chip purple">${svgIcon("graduation-cap", 13)} <span class="num">${freeTrainings.length}</span> تدريبات مجانية</span>
        </div>
      </div>

      <section class="job-hero">
        <div style="display:flex;align-items:flex-start;gap:16px;flex-wrap:wrap">
          <span class="company-mark" style="width:60px;height:60px;flex-basis:60px;font-size:1.15rem">${esc(initialsOf(c.name))}</span>
          <div style="flex:1 1 300px">
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px">
              ${c.verified ? `<span class="chip ok">${svgIcon("shield-check", 13)} شركة موثّقة على RULE BRIDGE</span>` : ""}
              <span class="chip">${esc(c.sector)}</span>
              <span class="chip">${svgIcon("users", 13)} ${esc(c.company_size)}</span>
            </div>
            <h1 style="margin:0;font-size:1.52rem;font-weight:700">${esc(c.name)}</h1>
            <div class="job-meta-row" style="margin-top:6px">
              <span>${svgIcon("map-pin", 15)} ${esc(c.address || c.city)}</span>
            </div>
          </div>
          ${webUrl ? `<a class="btn sm soft" href="${esc(webUrl)}" target="_blank" rel="noopener noreferrer">${svgIcon("external-link", 15)} الموقع الرسمي للشركة</a>` : ""}
        </div>
        <p style="margin:14px 0 0;color:var(--ink-2);font-size:0.94rem">${esc(c.description)}</p>
      </section>

      ${c.pwd_policy ? `
        <div class="pwd-banner">
          ${svgIcon("heart", 20)}
          <div>
            <b style="display:block;margin-bottom:2px">سياسة الشمول وتمكين ذوي الهمم في ${esc(c.name)}</b>
            <span>${esc(c.pwd_policy)}</span>
          </div>
        </div>` : ""}

      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("map-pin", 19)} مقر الشركة على الخريطة التفاعلية</h2>
          <span class="spacer"></span>
          <span class="chip">${esc(c.city)}</span>
        </div>
        <div class="map-split">
          <iframe class="map-frame" src="${esc(safeUrl(c.map_embed_url))}" loading="lazy" title="خريطة موقع الشركة"></iframe>
          <div class="map-info">
            <div style="font-weight:700;font-size:1rem">${esc(c.name)}</div>
            <div class="small muted">${esc(c.address || c.city)}</div>
            <div class="small muted" dir="ltr" style="text-align:right">GPS: ${Number(c.lat).toFixed(4)}, ${Number(c.lng).toFixed(4)}</div>
            <a class="btn sm" style="margin-top:auto" href="${esc(safeUrl(c.google_maps_url))}" target="_blank" rel="noopener noreferrer">
              ${svgIcon("external-link", 15)} فتح الاتجاهات في Google Maps
            </a>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2>${svgIcon("briefcase", 19)} الوظائف المتاحة الآن في ${esc(c.name)} (${openJobs.length})</h2>
        </div>
        ${openJobs.length
          ? `<div class="jobs-grid">${openJobs.map(renderJobCard).join("")}</div>`
          : '<div class="empty" style="padding:20px"><b>لا توجد وظائف مفتوحة حاليًا لهذه الشركة</b></div>'}
      </section>

      ${freeTrainings.length ? `
        <section class="card">
          <div class="card-head">
            <h2>${svgIcon("graduation-cap", 19)} التدريبات والمنح المجانية في ${esc(c.name)} (${freeTrainings.length})</h2>
          </div>
          <div class="jobs-grid">${freeTrainings.map(renderJobCard).join("")}</div>
        </section>` : ""}`;
  };

  // ---- 5) استوديو الكورسات المدمج + البحث الحر في يوتيوب (#/learn) ----------

  views.learn = async function (route) {
    const customQ = (route.query.custom || "").trim();
    const careers = await ensureCareers();
    const careerId = route.params[0] || route.query.career || (careers[0] && careers[0].id) || "frontend";

    let studioCardHtml = "";
    let roadmapStepsHtml = "";

    if (customQ) {
      const liveRes = await api("/api/courses/live?q=" + encodeURIComponent(customQ) + "&limit=6");
      const customKey = "custom_skill";
      const customScope = "custom:" + customQ.slice(0, 48);
      const customRoadmap = {
        career_id: customScope,
        title: "كورسات يوتيوب مباشرة لـ: " + customQ,
        skill_modules: [
          {
            order: 1,
            key: customKey,
            name: customQ,
            detail: "أحدث وأقوى شروحات يوتيوب التي تم جلبها حيًا للتشغيل المباشر داخل المنصة.",
            courses: liveRes.courses || [],
            youtube_search_query: customQ + " كورس كامل بالعربي",
          },
        ],
      };
      studioCardHtml = `
        <div class="card" style="border-color:#93c5fd">
          <div class="card-head">
            <h2>${svgIcon("sparkles", 19)} كورسات يوتيوب حية لـ «${esc(customQ)}»</h2>
            <span class="spacer"></span>
            <span class="chip ok">${(liveRes.courses || []).length} شروحات جاهزة للتشغيل</span>
            <a class="btn ghost sm" href="#/learn/${encodeURIComponent(careerId)}">العودة للمسارات المنسّقة</a>
          </div>
          ${renderCourseStudioBlock(customRoadmap, customScope)}
        </div>`;
    } else {
      const roadmap = await api("/api/courses/roadmap/" + encodeURIComponent(careerId));
      studioCardHtml = `
        <div class="card">
          <div class="card-head">
            <h2>${svgIcon("play-circle", 19)} ${esc(roadmap.title)}</h2>
            <span class="spacer"></span>
            <span class="chip info">${(roadmap.skill_modules || []).length} خبرات أساسية</span>
            <a class="btn soft sm" href="#/jobs?q=${encodeURIComponent(roadmap.title_en || roadmap.title)}">${svgIcon("briefcase", 14)} وظائف هذا المسار</a>
          </div>
          ${renderCourseStudioBlock(roadmap, "")}
        </div>`;

      const stepsHtml = (roadmap.roadmap || []).map((s) => `
        <div style="padding:13px 15px;border-radius:14px;border:1px solid var(--line);background:var(--surface-2);display:flex;gap:11px;align-items:flex-start">
          <span class="skill-step-num" style="background:var(--primary);color:#fff">${s.step}</span>
          <div>
            <b style="display:block;font-size:0.92rem">${esc(s.title)}</b>
            <span class="small muted">${esc(s.detail)}</span>
          </div>
        </div>`).join("");

      roadmapStepsHtml = `
        <div class="card">
          <div class="card-head">
            <h3>${svgIcon("target", 18)} خارطة الطريق الزمنية (Roadmap)</h3>
          </div>
          <div class="grid cols-2">${stepsHtml}</div>
        </div>`;
    }

    const chipsHtml = careers.map((c) => `
      <a class="filter-pill ${!customQ && c.id === careerId ? "active" : ""}" href="#/learn/${encodeURIComponent(c.id)}">
        ${svgIcon(c.icon || "briefcase", 15)}<span>${esc(c.title_en || c.title)}</span>
      </a>`).join("");

    return `
      <div class="page-head">
        <div>
          <h1>استوديو الكورسات ومسارات التعلم المدمجة</h1>
          <p>شغّل أقوى كورسات يوتيوب مباشرة من داخل المنصة، ويُحفظ تقدمك تلقائيًا في حسابك على الخادم.</p>
        </div>
        <div class="page-actions">
          <a class="btn ok sm" href="#/exams/${encodeURIComponent(careerId)}">${svgIcon("award", 15)} اختبر نفسك في المسار</a>
        </div>
      </div>

      <form class="custom-course-bar" id="learn-custom-form">
        <span class="ico-badge sm teal">${svgIcon("search", 16)}</span>
        <input id="learn-custom-input" type="search" value="${esc(customQ)}"
               placeholder="ابحث وشغّل كورس يوتيوب لأي تخصص أو مهارة… مثال: مهندس مدني، Video Editor، محاسبة مالية، Excel" />
        <button class="btn teal sm" type="submit">${svgIcon("play-circle", 15)} شغّل الكورسات على المنصة</button>
      </form>

      <div class="filter-bar">${chipsHtml}</div>

      ${studioCardHtml}
      ${roadmapStepsHtml}`;
  };

  // ---- 6) الاختبارات وشهادات الـ QR (#/exams) -------------------------------

  views.exams = async function (route) {
    const careerId = route.params[0] || "";
    if (careerId) {
      const jobId = route.query.job || "";
      const exam = await api(`/api/exams/${encodeURIComponent(careerId)}${jobId ? "?job_id=" + encodeURIComponent(jobId) : ""}`);
      state.activeExam = exam;

      const qHtml = exam.questions.map((q, idx) => `
        <div class="exam-q-card" data-qid="${esc(q.id)}">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px">
            <span class="chip info">سؤال ${idx + 1} من ${exam.questions_count}</span>
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
              ${q.is_custom === true ? `<span class="chip purple">${svgIcon("building", 13)} سؤال مخصص من الشركة</span>` : ""}
              <span class="chip">${esc(q.skill_label)}</span>
            </div>
          </div>
          <div style="font-weight:600;font-size:1rem">${esc(q.question)}</div>
          <div class="exam-options">
            ${q.options.map((opt, oi) => `
              <label class="exam-opt">
                <input type="radio" name="q_${esc(q.id)}" value="${oi}" required />
                <span>${formatOptionHtml(opt)}</span>
              </label>`).join("")}
          </div>
        </div>`).join("");

      return `
        <div class="page-head">
          <div>
            <h1>اختبار تقييم مهارات: ${esc(exam.job_title)}</h1>
            <p>اختبار عملي مبني على متطلبات الوظيفة · درجة الاجتياز ${exam.pass_threshold}%${exam.custom_questions_count ? ` · يتضمن ${exam.custom_questions_count} أسئلة مخصصة من الشركة` : ""} · شهادة وتقرير موثّق برمز QR فورًا.</p>
          </div>
          <div class="page-actions">
            <a class="btn ghost sm" href="#/exams">← كل الاختبارات</a>
          </div>
        </div>

        <form id="exam-submit-form" data-career-id="${esc(exam.career_id)}" data-job-id="${esc(jobId)}" data-job-title="${esc(exam.job_title)}">
          <div class="card">
            <div class="card-head">
              <h3>${svgIcon("user", 18)} بيانات الشهادة (تُطبع على تقرير الاجتياز ورمز QR)</h3>
            </div>
            <div class="form-grid">
              <div class="field">
                <label for="exam-name">الاسم الكامل على الشهادة *</label>
                <input id="exam-name" required minlength="2" value="${esc(state.profile ? state.profile.full_name : "")}" placeholder="اكتب اسمك الثلاثي" />
              </div>
              <div class="field">
                <label for="exam-email">البريد الإلكتروني (لربط الشهادة بحسابك والـ CV)</label>
                <input id="exam-email" type="email" dir="ltr" value="${esc(state.profile ? state.profile.email : "")}" placeholder="name@example.com" />
              </div>
            </div>
          </div>

          ${qHtml}

          <div class="card" style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
            <div class="small muted">عند التسليم يتم تصحيح الاختبار فورًا وإصدار تقرير الاجتياز ورمز QR للتحقق.</div>
            <button class="btn ok" type="submit">${svgIcon("check-circle", 18)} تسليم الاختبار وإصدار شهادة QR</button>
          </div>
        </form>`;
    }

    const catFilter = (route.query.cat || "").trim();
    const qs = new URLSearchParams({ verify_origin: uiOrigin() });
    if (state.profile) qs.set("profile_id", state.profile.id);
    const [catalog, certs] = await Promise.all([
      api("/api/exams/catalog"),
      api("/api/certificates?" + qs.toString()),
    ]);

    const categories = Array.from(new Set(catalog.map((x) => x.category).filter(Boolean)));
    const visibleCatalog = catFilter ? catalog.filter((x) => x.category === catFilter) : catalog;

    const catPills = `
      <div class="filter-bar">
        <a class="filter-pill ${!catFilter ? "active" : ""}" href="#/exams">كل الاختبارات <span class="pill-count">${catalog.length}</span></a>
        ${categories.map((cat) => `
          <a class="filter-pill ${catFilter === cat ? "active" : ""}" href="#/exams?cat=${encodeURIComponent(cat)}">${esc(cat)}</a>`
        ).join("")}
      </div>`;

    const cards = visibleCatalog.map((ex) => `
      <div class="job-card">
        <div class="job-card-top">
          <span class="ico-badge">${svgIcon(ex.icon || "award", 21)}</span>
          <div style="flex:1 1 auto">
            <h3 class="job-card-title">${esc(ex.title)}</h3>
            <div class="small muted">${esc(ex.category)}</div>
          </div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <span class="chip info">${ex.questions_count} أسئلة عملية</span>
          <span class="chip">${svgIcon("clock", 13)} ${ex.duration_minutes} دقيقة</span>
          <span class="chip ok">شهادة QR فورية</span>
        </div>
        <div style="display:flex;gap:5px;flex-wrap:wrap">
          ${(ex.skills_tested || []).map((s) => `<span class="chip">${esc(s)}</span>`).join("")}
        </div>
        <div class="job-card-foot">
          <a class="btn ghost sm" href="#/learn/${encodeURIComponent(ex.career_id)}">${svgIcon("play-circle", 14)} راجع الكورسات</a>
          <a class="btn sm" href="#/exams/${encodeURIComponent(ex.career_id)}">${svgIcon("award", 14)} ابدأ الاختبار ←</a>
        </div>
      </div>`).join("");

    const certsHtml = certs.length ? `
      <div class="card">
        <div class="card-head">
          <h3>${svgIcon("qr", 18)} الشهادات والتقارير الصادرة (${certs.length})</h3>
        </div>
        <div class="grid cols-2">
          ${certs.map((c) => `
            <a class="platform-card" href="#/verify/${encodeURIComponent(c.cert_code)}">
              <div style="display:flex;justify-content:space-between;gap:8px;align-items:center">
                <b>${svgIcon("award", 16)} ${esc(c.candidate_name)}</b>
                <span class="chip ${c.passed ? "ok" : "warn"}">${c.percentage}% ${c.passed ? "ناجح" : "إعادة"}</span>
              </div>
              <span style="color:var(--ink-2);font-weight:700">${esc(c.job_title)}</span>
              <span dir="ltr" style="font-family:monospace">${esc(c.cert_code)} · ${fmtDate(c.issued_at)}</span>
              <span class="p-cta">${svgIcon("qr", 14)} عرض تقرير الاجتياز ورمز QR</span>
            </a>`).join("")}
        </div>
      </div>` : "";

    return `
      <div class="page-head">
        <div>
          <h1>الاختبارات المهنية وشهادات الـ QR الموثّقة (${catalog.length} تخصصًا)</h1>
          <p>تغطي التخصصات التقنية، المحاسبة، التصميم الجرافيكي، الموارد البشرية، وخدمة العملاء بشهادة فورية موثّقة برمز QR.</p>
        </div>
      </div>

      <div class="card" style="background:linear-gradient(135deg,#eff6ff,#ecfdf5);border-color:#bfdbfe">
        <form id="verify-qr-form" style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
          <span class="ico-badge">${svgIcon("qr", 22)}</span>
          <div style="flex:1 1 220px">
            <b style="display:block;font-size:0.95rem">التحقق من شهادة أو مسح رمز QR</b>
            <span class="small muted">أدخل رمز الشهادة (مثل RB-CERT-XXXXXX) لعرض تقرير الاختبار والدرجة فورًا:</span>
          </div>
          <input id="verify-code-input" dir="ltr" style="min-height:42px;padding:8px 14px;border-radius:10px;border:1.5px solid var(--line-strong);background:#fff;width:210px" placeholder="RB-CERT-XXXXXX" />
          <button class="btn sm" type="submit">${svgIcon("search", 15)} تحقق الآن</button>
        </form>
      </div>

      ${certsHtml}
      ${catPills}
      <div class="jobs-grid">${cards}</div>`;
  };

  // ---- 6B) صفحة الاختبار الفني المولّد حيًا بالـ AI (#/ai-exam) ------------

  views["ai-exam"] = async function () {
    const exam = state.ws.activeAiExam;
    if (!exam || !(exam.questions || []).length) {
      return `
        <div class="card" style="text-align:center;padding:34px 20px">
          <span class="ico-badge" style="width:54px;height:54px;margin:0 auto 12px">${svgIcon("award", 26)}</span>
          <h2 style="margin:0 0 8px">لم يتم توليد اختبار AI نشط بعد</h2>
          <p class="small muted" style="max-width:480px;margin:0 auto 16px">
            ابحث عن أي وظيفة أو أنشئ كورس تأهيلي من الرئيسية ثم اضغط «اختبار بالـ AI» ليتم توليد اختبار واقعي مخصص لك فورًا.
          </p>
          <a class="btn" href="#/dashboard">${svgIcon("sparkles", 15)} العودة للبحث الذكي</a>
        </div>`;
    }

    const qHtml = exam.questions.map((q, idx) => `
      <div class="exam-q-card" data-qid="${esc(q.qid)}">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px">
          <span class="chip info">سؤال ${idx + 1} من ${exam.total_questions}</span>
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
            <span class="chip ok">${svgIcon("sparkles", 12)} ${exam.ai_powered ? "مولّد حيًا بـ Gemini AI" : "اختبار عملي موثّق"}</span>
            <span class="chip">${esc(q.skill_label)}</span>
          </div>
        </div>
        <div style="font-weight:600;font-size:1rem;line-height:1.55">${esc(q.question)}</div>
        <div class="exam-options">
          ${(q.options || []).map((opt, oi) => `
            <label class="exam-opt">
              <input type="radio" name="aiq_${esc(q.qid)}" value="${oi}" required />
              <span>${formatOptionHtml(opt)}</span>
            </label>`).join("")}
        </div>
      </div>`).join("");

    return `
      <div class="page-head">
        <div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px">
            <span class="chip ok">${svgIcon("sparkles", 12)} ${exam.source_type === "course" ? "اختبار مبني على محتوى الكورس التأهيلي" : "اختبار مولّد وفق متطلبات الوظيفة"}</span>
            ${exam.company_name ? `<span class="chip info">${esc(exam.company_name)}</span>` : ""}
          </div>
          <h1>${esc(exam.exam_title_ar || ("اختبار الكفاءة المهنية — " + exam.job_title))}</h1>
          <p>درجة الاجتياز ${exam.passing_score || 60}% · تصحيح فوري موثّق على الخادم -> شهادة QR رسمية + بناء Basic ATS CV تلقائيًا بالنتيجة.</p>
        </div>
        <div class="page-actions">
          <a class="btn ghost sm" href="#/dashboard">← العودة للمساحة الذكية</a>
        </div>
      </div>

      <form id="ai-exam-submit-form" data-exam-id="${esc(exam.exam_id)}">
        <div class="card">
          <div class="card-head">
            <h3>${svgIcon("user", 18)} بيانات الشهادة الموثّقة بالـ QR</h3>
          </div>
          <div class="form-grid">
            <div class="field">
              <label for="ai-exam-name">الاسم الكامل على الشهادة *</label>
              <input id="ai-exam-name" required minlength="2" value="${esc(state.profile ? state.profile.full_name : "")}" placeholder="اكتب اسمك الكامل" />
            </div>
            <div class="field">
              <label for="ai-exam-email">البريد الإلكتروني (لربط النتيجة تلقائيًا بالـ CV)</label>
              <input id="ai-exam-email" type="email" dir="ltr" value="${esc(state.profile ? state.profile.email : "")}" placeholder="name@example.com" />
            </div>
          </div>
        </div>

        ${qHtml}

        <div class="card" style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
          <div class="small muted">عند التسليم يتم تصحيح الإجابات وإصدار شهادة QR وتفعيل زر بناء الـ CV بنظام Basic ATS تلقائيًا.</div>
          <button class="btn ok" type="submit" id="btn-ai-exam-submit">${svgIcon("check-circle", 18)} تسليم اختبار الـ AI وإصدار شهادة QR</button>
        </div>
      </form>`;
  };

  // ---- 7) صفحة تقرير الاجتياز والتحقق من الـ QR (#/verify/{code}) ----------

  views.verify = async function (route) {
    const code = (route.params[0] || "").trim().toUpperCase();
    if (!code) { location.hash = "#/exams"; return ""; }
    const cert = await api(`/api/certificates/${encodeURIComponent(code)}?verify_origin=${encodeURIComponent(uiOrigin())}`);

    const skillPills = (cert.skill_breakdown || []).map((s) => `
      <div class="cert-skill-row">
        <div class="cert-skill-top">
          <b>${esc(s.skill_label)}</b>
          <span class="cert-skill-pct ${s.percent >= 60 ? "ok" : "warn"}">${s.percent}% (${s.correct}/${s.total})</span>
        </div>
        <div class="cert-skill-track">
          <div class="cert-skill-fill ${s.percent >= 60 ? "ok" : "warn"}" style="width:${s.percent}%"></div>
        </div>
      </div>`).join("");

    const reviewRows = (cert.answers_review || []).map((r, i) => `
      <div class="cert-review-item ${r.is_correct ? "is-ok" : "is-err"}">
        <div class="cert-review-head">
          <span class="cert-review-ico">${r.is_correct ? svgIcon("check-circle", 16) : svgIcon("x-circle", 16)}</span>
          <b>س${i + 1}: ${esc(r.question)}</b>
          <span class="chip" style="margin-inline-start:auto">${esc(r.skill_label)}</span>
        </div>
        <div class="small"><b>إجابتك:</b> ${formatOptionHtml(r.selected_answer)}</div>
        ${!r.is_correct ? `<div class="small" style="color:var(--ok);margin-top:2px"><b>الإجابة الصحيحة:</b> ${formatOptionHtml(r.correct_answer)}</div>` : ""}
        <div class="small muted" style="margin-top:4px">${esc(r.explanation)}</div>
      </div>`).join("");

    const shortVerifyDisplay = String(cert.verify_url || "").replace(/^https?:\/\//i, "");
    const statusBadgeText = cert.passed ? "شهادة اجتياز معتمدة وموثّقة · VERIFIED" : "تقرير تقييم مهارات (تحتاج إعادة للاجتياز)";
    const orient = route.query.orient === "portrait" ? "portrait" : "landscape";

    return `
      <div class="page-head no-print">
        <div>
          <h1>الشهادة الموثّقة وتقرير التقييم بالـ QR</h1>
          <p>اختر اتجاه الشهادة (بالعرض Landscape الكلاسيكي أو بالطول Portrait) واحفظها كـ PDF فاخر من صفحة A4 واحدة.</p>
        </div>
        <div class="page-actions">
          <div class="cert-orient-toggle" role="group" aria-label="اتجاه الشهادة">
            <button type="button" class="cv-seg-btn ${orient === "landscape" ? "active" : ""}" data-action="cert-set-orient" data-orient="landscape">
              بالعرض (Landscape)
            </button>
            <button type="button" class="cv-seg-btn ${orient === "portrait" ? "active" : ""}" data-action="cert-set-orient" data-orient="portrait">
              بالطول (Portrait)
            </button>
          </div>
          <button type="button" class="btn ok" data-action="print-cert-only">${svgIcon("award", 16)} تحميل الشهادة فقط (PDF صفحة واحدة)</button>
          <a class="btn" href="#/cv?tpl=basic_ats&lang=en&career=${encodeURIComponent(cert.career_id === "ai_custom" ? "frontend" : cert.career_id)}&role=${encodeURIComponent(cert.job_title)}">${svgIcon("file-text", 16)} بناء Basic ATS CV تلقائيًا بالنتيجة</a>
          <button type="button" class="btn soft" data-action="print-page">${svgIcon("printer", 16)} التقرير الكامل</button>
          <button type="button" class="btn ghost" data-action="copy-text" data-copy="${esc(cert.verify_url)}">${svgIcon("copy", 16)} نسخ رابط التحقق</button>
        </div>
      </div>

      <div class="ai-pl-cta-bar no-print" style="margin-top:0;margin-bottom:16px">
        <div>
          <b style="display:block;font-size:0.98rem;color:var(--ink)">الخطوة التالية: بناء سيرتك الذاتية بنظام Basic ATS (بدون مؤثرات)</b>
          <span class="small muted">تم ربط نتيجة اختبار «${esc(cert.job_title)}» (${cert.percentage}% · ${esc(cert.cert_code)}) بحسابك ليتم إدراجها تلقائيًا داخل الـ CV النصي المتوافق مع أنظمة الفرز العالمية.</span>
        </div>
        <a class="btn ok" href="#/cv?tpl=basic_ats&lang=en&career=${encodeURIComponent(cert.career_id === "ai_custom" ? "frontend" : cert.career_id)}&role=${encodeURIComponent(cert.job_title)}">
          ${svgIcon("file-text", 16)} <span>بناء Basic ATS CV الآن ←</span>
        </a>
      </div>

      <!-- الصفحة الأولى: الشهادة التنفيذية الفاخرة (A4 Luxury Official Certificate) -->
      <section class="cert-diploma ${cert.passed ? "is-passed" : "is-retry"} is-${orient}" id="cert-diploma-el" data-orient="${orient}">
        <div class="cert-gold-frame">
          <span class="cert-corner tl" aria-hidden="true"></span>
          <span class="cert-corner tr" aria-hidden="true"></span>
          <span class="cert-corner bl" aria-hidden="true"></span>
          <span class="cert-corner br" aria-hidden="true"></span>

          <header class="cert-diploma-banner">
            <div class="cert-brand-crest">
              <div class="cert-emblem">RB</div>
              <div>
                <div class="cert-org-en" dir="ltr">RULE BRIDGE · OFFICIAL VERIFICATION AUTHORITY</div>
                <div class="cert-org-ar">منصة التوظيف والتأهيل المهني الموثّق — جمهورية مصر العربية</div>
              </div>
            </div>
            <div class="cert-status-pill ${cert.passed ? "ok" : "warn"}">
              ${svgIcon(cert.passed ? "shield-check" : "alert-triangle", 15)}
              <span>${esc(statusBadgeText)}</span>
            </div>
          </header>

          <div class="cert-diploma-body">
            <div class="cert-eyebrow-en" dir="ltr">CERTIFICATE OF VERIFIED PROFESSIONAL COMPETENCY</div>
            <div class="cert-eyebrow-ar">تشهد منصة RULE BRIDGE رسميًا بأن</div>

            <h2 class="cert-recipient">${esc(cert.candidate_name)}</h2>
            <div class="cert-gold-rule" aria-hidden="true"></div>

            <p class="cert-statement">
              ${cert.passed
                ? "قد أتمّ بنجاح اختبارات الكفاءة التقنية والعملية واستوفى متطلبات الجاهزية المهنية في مسار:"
                : "قد أتمّ تقييم الكفاءة التقنية في المسار المهني التالي (يمكن إعادة الاختبار بعد مراجعة الكورسات):"}
            </p>
            <div class="cert-track-pill">${esc(cert.job_title)}</div>

            <div class="cert-kpi-strip">
              <div class="cert-kpi-box">
                <span class="cert-kpi-lbl">الدرجة النهائية / Score</span>
                <strong class="cert-kpi-val ${cert.passed ? "ok" : "warn"}" dir="ltr">${cert.percentage}%</strong>
                <span class="cert-kpi-sub">${cert.score} من ${cert.total_questions} إجابة صحيحة</span>
              </div>
              <div class="cert-kpi-box">
                <span class="cert-kpi-lbl">تاريخ الإصدار / Issued</span>
                <strong class="cert-kpi-val">${fmtDate(cert.issued_at)}</strong>
                <span class="cert-kpi-sub">سجل إلكتروني دائم وموثّق</span>
              </div>
              <div class="cert-kpi-box">
                <span class="cert-kpi-lbl">رقم التوثيق / Credential ID</span>
                <strong class="cert-kpi-val mono" dir="ltr">${esc(cert.cert_code)}</strong>
                <span class="cert-kpi-sub">قابل للتحقق الفوري عبر QR</span>
              </div>
            </div>

            ${skillPills ? `
              <div class="cert-skills-panel">
                <div class="cert-skills-head">
                  ${svgIcon("bar-chart", 15)}
                  <span>توزيع إتقان المهارات المُختبرة (Skill Mastery Breakdown)</span>
                </div>
                <div class="cert-skills-grid">${skillPills}</div>
              </div>` : ""}
          </div>

          <footer class="cert-diploma-footer">
            <div class="cert-sign-block">
              <div class="cert-seal-badge ${cert.passed ? "ok" : "warn"}">
                ${svgIcon("shield-check", 26)}
              </div>
              <div>
                <div class="cert-sign-title">إدارة التقييم والتوثيق المهني — RULE BRIDGE</div>
                <div class="cert-sign-sub">اعتماد تقني ومهني · مدرسة الأورمان حاسبات بالمعادي</div>
                <div class="cert-sign-sub">إدارة م. خالد سعد · إشراف م. عماد ناجي</div>
                <div class="cert-verify-url" dir="ltr">${esc(shortVerifyDisplay)}</div>
              </div>
            </div>

            <div class="qr-box">
              <div class="qr-svg-wrap">${cert.qr_svg}</div>
              <div class="qr-code-txt" dir="ltr">${esc(cert.cert_code)}</div>
              <div class="qr-caption">امسح الرمز للتحقق المباشر</div>
            </div>
          </footer>
        </div>
      </section>

      <!-- الصفحة الثانية: مراجعة أسئلة الاختبار بالتفصيل -->
      <section class="cert-review-sheet" id="cert-review-sheet">
        <div class="card-head" style="margin-bottom:14px">
          <h3>${svgIcon("book-open", 18)} التقرير الفني التفصيلي ومراجعة الأسئلة (${(cert.answers_review || []).length} أسئلة)</h3>
          <span class="spacer"></span>
          <span class="chip ${cert.passed ? "ok" : "warn"}">${cert.score}/${cert.total_questions} (${cert.percentage}%)</span>
        </div>
        <div class="grid" style="gap:10px">${reviewRows}</div>
      </section>`;
  };

  // ---- 8) شركات ومبادرات التدريبات المجانية (#/trainings) -----------------

  views.trainings = async function (route) {
    const f = route.query.filter || "all";
    const p = new URLSearchParams();
    if (f === "students") p.set("student_only", "true");
    if (f === "remote") p.set("remote_only", "true");
    if (f === "pwd") p.set("pwd_only", "true");
    if (state.profile) p.set("profile_id", state.profile.id);

    const res = await api("/api/trainings" + (p.toString() ? "?" + p.toString() : ""));

    return `
      <div class="page-head">
        <div>
          <h1>شركات ومبادرات تعرض تدريبات مجانية في مصر</h1>
          <p>منح وتدريبات مجانية 100% للطلاب والخريجين (ITI، رواد مصر الرقمية DEPI، NTI، Orange، Vodafone، بنك مصر، مهارة تك، المعهد المصرفي) بشهادات معتمدة.</p>
        </div>
        <div class="page-actions">
          <a class="btn soft sm" href="#/recruiter?tab=post">${svgIcon("plus", 15)} أضف تدريبًا مجانيًا كشركة</a>
        </div>
      </div>

      <div class="filter-bar">
        <a class="filter-pill ${f === "all" ? "active" : ""}" href="#/trainings">كل التدريبات المجانية (${res.count})</a>
        <a class="filter-pill ${f === "students" ? "active" : ""}" href="#/trainings?filter=students">${svgIcon("graduation-cap", 15)} للطلاب</a>
        <a class="filter-pill ${f === "remote" ? "active" : ""}" href="#/trainings?filter=remote">${svgIcon("wifi", 15)} أونلاين بالكامل</a>
        <a class="filter-pill ${f === "pwd" ? "active" : ""}" href="#/trainings?filter=pwd">${svgIcon("heart", 15)} متاح لذوي الهمم</a>
      </div>

      <div class="jobs-grid">
        ${res.jobs.map(renderJobCard).join("") || '<div class="empty"><b>لا توجد تدريبات مطابقة حاليًا</b></div>'}
      </div>`;
  };

  // ---- 9) استوديو السيرة الذاتية التنفيذي الذكي (#/cv) ---------------------

  function cvCleanLinkLabel(url) {
    return String(url || "").replace(/^https?:\/\/(www\.)?/i, "").replace(/\/+$/, "");
  }

  function cvStructProjToLines(list) {
    return (list || []).map((p) => {
      if (typeof p === "string") return p;
      const b = (p.bullets && p.bullets[0]) ? p.bullets[0] : "";
      return [p.name || "", p.tech || "", b].filter(Boolean).join(" | ");
    }).join("\n");
  }

  function cvStructExpToLines(list) {
    return (list || []).map((e) => {
      if (typeof e === "string") return e;
      const b = (e.bullets && e.bullets[0]) ? e.bullets[0] : "";
      return [e.role || "", e.org || "", e.period || "", b].filter(Boolean).join(" | ");
    }).join("\n");
  }

  function collectCvPayload(enhanceAi) {
    const skills = ($("#cv-skills") && $("#cv-skills").value || "").split(/[،,]/).map((s) => s.trim()).filter(Boolean);
    const projects = ($("#cv-projects") && $("#cv-projects").value || "").split("\n").map((s) => s.trim()).filter(Boolean);
    const expItems = ($("#cv-experience") && $("#cv-experience").value || "").split("\n").map((s) => s.trim()).filter(Boolean);
    const spoken = ($("#cv-languages") && $("#cv-languages").value || "").split(/[،,\n]/).map((s) => s.trim()).filter(Boolean);
    const activeLang = (state.activeCv && state.activeCv.language) || "en";
    const activeTpl = (state.activeCv && state.activeCv.template) || "basic_ats";
    return {
      profile_id: state.profile ? state.profile.id : null,
      career_id: ($("#cv-career") && $("#cv-career").value) || "frontend",
      custom_job_title: ($("#cv-custom-role") && $("#cv-custom-role").value.trim()) || "",
      language: activeLang,
      template: activeTpl,
      enhance_with_ai: Boolean(enhanceAi),
      full_name: ($("#cv-name") && $("#cv-name").value) || "",
      email: ($("#cv-email") && $("#cv-email").value) || "",
      phone: ($("#cv-phone") && $("#cv-phone").value) || "",
      city: ($("#cv-city") && $("#cv-city").value) || "",
      education: ($("#cv-edu") && $("#cv-edu").value) || "",
      education_institution: ($("#cv-edu-inst") && $("#cv-edu-inst").value) || "",
      graduation_year: ($("#cv-grad-year") && $("#cv-grad-year").value) || "",
      summary: ($("#cv-summary") && $("#cv-summary").value) || "",
      skills: skills,
      projects: projects,
      experience_items: expItems,
      languages_spoken: spoken,
      linkedin_url: ($("#cv-linkedin") && $("#cv-linkedin").value) || "",
      github_url: ($("#cv-github") && $("#cv-github").value) || "",
      portfolio_url: ($("#cv-portfolio") && $("#cv-portfolio").value) || "",
      verify_origin: uiOrigin(),
    };
  }

  function syncCvFormFromGenerated(gen) {
    const cv = gen.cv || {};
    const setVal = (sel, val) => { const el = $(sel); if (el && val !== undefined) el.value = val; };
    setVal("#cv-name", cv.full_name || "");
    setVal("#cv-city", cv.city || "");
    setVal("#cv-edu", cv.education || "");
    setVal("#cv-edu-inst", cv.education_institution || "");
    setVal("#cv-grad-year", cv.graduation_year || "");
    setVal("#cv-summary", cv.summary || "");
    setVal("#cv-skills", (cv.skills || []).join(", "));
    setVal("#cv-experience", cvStructExpToLines(cv.structured_experience || cv.experience));
    setVal("#cv-projects", cvStructProjToLines(cv.structured_projects || cv.projects));
    setVal("#cv-languages", (cv.languages_spoken || []).join(", "));
    const badge = $("#cv-ats-badge");
    if (badge) badge.textContent = "جاهزية ATS: " + gen.ats_score + "%";
    const bar = $("#cv-ats-bar");
    if (bar) bar.style.width = gen.ats_score + "%";
    const tipsEl = $("#cv-ats-tips");
    if (tipsEl && Array.isArray(gen.ats_tips)) {
      tipsEl.innerHTML = gen.ats_tips.map((t) => `<li>${esc(t)}</li>`).join("");
    }
    const prev = $("#cv-preview-root");
    if (prev) prev.innerHTML = renderCvPaperHtml(gen);
  }

  views.cv = async function (route) {
    const careers = await ensureCareers();
    const careerId = route.query.career || (careers[0] && careers[0].id) || "frontend";
    const customRole = (route.query.role || "").trim();
    const jobId = route.query.job || "";
    const initLang = route.query.lang === "ar" ? "ar" : "en";
    const initTpl = ["basic_ats", "executive", "harvard", "modern_split"].includes(route.query.tpl) ? route.query.tpl : "basic_ats";

    const generated = await api("/api/cv/generate", {
      method: "POST",
      body: {
        profile_id: state.profile ? state.profile.id : null,
        career_id: careerId,
        custom_job_title: customRole,
        job_id: jobId || null,
        language: initLang,
        template: initTpl,
        verify_origin: uiOrigin(),
      },
    });
    state.activeCv = generated;

    const careerOpts = careers.map((c) =>
      `<option value="${esc(c.id)}" ${c.id === generated.target_career_id ? "selected" : ""}>${esc(c.title)}</option>`
    ).join("");

    const cv = generated.cv;

    return `
      <div class="page-head no-print">
        <div>
          <h1>استوديو السيرة الذاتية التنفيذي (AI ATS CV Studio)</h1>
          <p>4 قوالب A4 احترافية (أولها Basic ATS النصي الخالص بدون مؤثرات)، دعم كامل للإنجليزية أو العربية، صياغة ذكية عبر Gemini AI، وإدراج تلقائي لنتائج اختباراتك.</p>
        </div>
        <div class="page-actions">
          <button type="button" class="btn ok" data-action="print-page">${svgIcon("printer", 16)} طباعة / حفظ الـ CV كـ PDF</button>
          ${!state.profile ? '<a class="btn soft" href="#/auth">سجّل الدخول للتعبئة التلقائية</a>' : ""}
        </div>
      </div>

      <div class="cv-layout">
        <div class="card no-print">
          <div class="card-head">
            <h3>${svgIcon("sliders", 18)} إعداد وتخصيص السيرة الذاتية</h3>
            <span class="spacer"></span>
            <span class="chip ok" id="cv-ats-badge">جاهزية ATS: ${generated.ats_score}%</span>
          </div>

          <div class="cv-ats-card">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px">
              <span class="small" style="font-weight:700;color:var(--ink)">تقييم التوافق مع أنظمة الفرز ATS</span>
              <span class="small muted">${generated.ats_breakdown ? `تطابق المهارات ${generated.ats_breakdown.keyword_match_pct}%` : ""}</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill ok" id="cv-ats-bar" style="width:${generated.ats_score}%"></div>
            </div>
            <ul class="cv-ats-tips" id="cv-ats-tips">
              ${(generated.ats_tips || []).map((t) => `<li>${esc(t)}</li>`).join("")}
            </ul>
          </div>

          <div class="cv-studio-controls">
            <div>
              <div class="cv-ctrl-label">${svgIcon("globe", 14)} لغة واتجاه السيرة الذاتية</div>
              <div class="cv-seg-group">
                <button type="button" class="cv-seg-btn ${generated.language === "en" ? "active" : ""}" data-action="cv-set-lang" data-lang="en">
                  English ATS (موصى به للشركات)
                </button>
                <button type="button" class="cv-seg-btn ${generated.language === "ar" ? "active" : ""}" data-action="cv-set-lang" data-lang="ar">
                  عربي تنفيذي (RTL)
                </button>
              </div>
            </div>
            <div>
              <div class="cv-ctrl-label">${svgIcon("layout", 14)} قالب التصميم الاحترافي (A4)</div>
              <div class="cv-seg-group">
                <button type="button" class="cv-seg-btn ${generated.template === "basic_ats" ? "active" : ""}" data-action="cv-set-tpl" data-tpl="basic_ats">
                  Basic ATS (نصوص فقط — موصى به)
                </button>
                <button type="button" class="cv-seg-btn ${generated.template === "executive" ? "active" : ""}" data-action="cv-set-tpl" data-tpl="executive">
                  Executive Navy
                </button>
                <button type="button" class="cv-seg-btn ${generated.template === "harvard" ? "active" : ""}" data-action="cv-set-tpl" data-tpl="harvard">
                  Harvard ATS
                </button>
                <button type="button" class="cv-seg-btn ${generated.template === "modern_split" ? "active" : ""}" data-action="cv-set-tpl" data-tpl="modern_split">
                  Modern Split
                </button>
              </div>
            </div>
            <button type="button" class="btn cv-ai-btn" id="btn-cv-ai-enhance" data-action="cv-ai-enhance">
              ${svgIcon("sparkles", 16)} صياغة وتحسين احترافي بالذكاء الاصطناعي (Gemini AI)
            </button>
          </div>

          <form id="cv-builder-form">
            <div class="form-grid">
              <div class="field full">
                <label for="cv-career">الوظيفة المستهدفة (تخصيص المهارات والكلمات المفتاحية تلقائيًا)</label>
                <select id="cv-career">${careerOpts}</select>
              </div>
              <div class="field full">
                <label for="cv-custom-role">مسمى وظيفي مخصص للـ CV (اختياري — يُملأ تلقائيًا بعد اختبار الـ AI)</label>
                <input id="cv-custom-role" value="${esc(customRole || "")}" placeholder="مثال: Senior Frontend Engineer أو Product Designer" />
              </div>
              <div class="field">
                <label for="cv-name">الاسم الكامل</label>
                <input id="cv-name" value="${esc(cv.full_name)}" />
              </div>
              <div class="field">
                <label for="cv-city">المدينة / الدولة</label>
                <input id="cv-city" value="${esc(cv.city)}" />
              </div>
              <div class="field">
                <label for="cv-email">البريد الإلكتروني</label>
                <input id="cv-email" dir="ltr" value="${esc(cv.email)}" />
              </div>
              <div class="field">
                <label for="cv-phone">رقم الهاتف</label>
                <input id="cv-phone" dir="ltr" value="${esc(cv.phone)}" />
              </div>
              <div class="field full">
                <label for="cv-edu">الدرجة العلمية / المؤهل الدراسي</label>
                <input id="cv-edu" value="${esc(cv.education)}" />
              </div>
              <div class="field">
                <label for="cv-edu-inst">الجامعة / المعهد</label>
                <input id="cv-edu-inst" value="${esc(cv.education_institution || "")}" />
              </div>
              <div class="field">
                <label for="cv-grad-year">سنة التخرج</label>
                <input id="cv-grad-year" value="${esc(cv.graduation_year || "")}" placeholder="2025" />
              </div>
              <div class="field full">
                <label for="cv-summary">الملخص التنفيذي (Executive Summary)</label>
                <textarea id="cv-summary" rows="3">${esc(cv.summary)}</textarea>
              </div>
              <div class="field full">
                <label for="cv-skills">المهارات الأساسية (مفصولة بفاصلة)</label>
                <input id="cv-skills" value="${esc((cv.skills || []).join(", "))}" />
              </div>
              <div class="field full">
                <label for="cv-experience">الخبرات والتدريب (سطر لكل خبرة: المسمى | الشركة | الفترة | الإنجاز)</label>
                <textarea id="cv-experience" rows="3">${esc(cvStructExpToLines(cv.structured_experience || cv.experience))}</textarea>
              </div>
              <div class="field full">
                <label for="cv-projects">أهم المشاريع العملية (سطر لكل مشروع: اسم المشروع | التقنيات | الأثر والنتيجة)</label>
                <textarea id="cv-projects" rows="3">${esc(cvStructProjToLines(cv.structured_projects || cv.projects))}</textarea>
              </div>
              <div class="field full">
                <label for="cv-languages">اللغات (مفصولة بفاصلة)</label>
                <input id="cv-languages" value="${esc((cv.languages_spoken || []).join(", "))}" />
              </div>
              <div class="field">
                <label for="cv-linkedin">LinkedIn (اختياري)</label>
                <input id="cv-linkedin" dir="ltr" value="${esc(cv.linkedin_url)}" placeholder="https://linkedin.com/in/..." />
              </div>
              <div class="field">
                <label for="cv-github">GitHub (اختياري)</label>
                <input id="cv-github" dir="ltr" value="${esc(cv.github_url)}" placeholder="https://github.com/..." />
              </div>
              <div class="field full">
                <label for="cv-portfolio">معرض الأعمال / الموقع الشخصي (اختياري)</label>
                <input id="cv-portfolio" dir="ltr" value="${esc(cv.portfolio_url || "")}" placeholder="https://..." />
              </div>
            </div>

            ${(generated.recommended_keywords || []).length ? `
              <div style="margin-top:14px">
                <div class="small muted" style="font-weight:600;margin-bottom:6px">كلمات مفتاحية مطلوبة في الوظيفة (اضغط لإضافتها فورًا للـ CV):</div>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  ${generated.recommended_keywords.map((kw) =>
                    `<button type="button" class="skill-toggle" data-action="cv-add-kw" data-kw="${esc(kw)}">${svgIcon("plus", 13)} ${esc(kw)}</button>`
                  ).join("")}
                </div>
              </div>` : ""}

            <div style="margin-top:16px;display:flex;gap:8px;flex-wrap:wrap">
              <button class="btn" type="submit">${svgIcon("check-circle", 16)} تحديث المعاينة وحساب ATS</button>
              <button class="btn ok" type="button" data-action="print-page">${svgIcon("printer", 16)} تصدير PDF للطباعة</button>
            </div>
          </form>
        </div>

        <div class="cv-preview-frame" id="cv-preview-root">${renderCvPaperHtml(generated)}</div>
      </div>`;
  };

  function renderCvPaperHtml(generated) {
    const cv = generated.cv || {};
    const lang = generated.language === "ar" ? "ar" : "en";
    const dir = lang === "ar" ? "rtl" : "ltr";
    const tpl = ["basic_ats", "executive", "harvard", "modern_split"].includes(generated.template) ? generated.template : "basic_ats";
    const certs = cv.verified_certificates || [];
    const profileQr = cv.profile_qr || null;
    const sProjects = cv.structured_projects || (cv.projects || []).map((p) => ({ name: lang === "en" ? "Project" : "مشروع", tech: "", bullets: [p] }));
    const sExp = cv.structured_experience || (cv.experience || []).map((e) => ({ role: cv.headline, org: "", period: "", bullets: [e] }));
    const skillGroups = cv.skill_groups || [{ group: lang === "en" ? "Skills" : "المهارات", items: cv.skills || [] }];
    const spoken = cv.languages_spoken || [];

    // ---- القالب الافتراضي #1: Basic ATS (نصوص وعناوين فقط بدون أي مؤثرات بصرية) ----
    if (tpl === "basic_ats") {
      const plainContacts = [
        cv.city,
        cv.phone,
        cv.email,
        cv.linkedin_url ? cvCleanLinkLabel(cv.linkedin_url) : "",
        cv.github_url ? cvCleanLinkLabel(cv.github_url) : "",
        cv.portfolio_url ? cvCleanLinkLabel(cv.portfolio_url) : "",
      ].filter(Boolean);

      const BA = lang === "en" ? {
        summary: "PROFESSIONAL SUMMARY",
        skills: "SKILLS",
        experience: "EXPERIENCE & TRAINING",
        projects: "PROJECTS",
        education: "EDUCATION",
        certs: "VERIFIED TECHNICAL ASSESSMENTS & CERTIFICATIONS",
        languages: "LANGUAGES",
      } : {
        summary: "الملخص المهني",
        skills: "المهارات",
        experience: "الخبرات العملية والتدريب",
        projects: "المشاريع العملية",
        education: "التعليم",
        certs: "نتائج الاختبارات المهنية والشهادات الموثّقة",
        languages: "اللغات",
      };

      return `
        <div class="cv-paper tpl-basic_ats" dir="${dir}">
          <header class="basic-ats-header">
            <h2 class="basic-ats-name">${esc(cv.full_name)}</h2>
            <div class="basic-ats-role">${esc(cv.headline)}</div>
            <div class="basic-ats-contact">${plainContacts.map(esc).join(" | ")}</div>
          </header>

          ${cv.summary ? `
            <section class="basic-ats-sec">
              <h4 class="basic-ats-sec-title">${esc(BA.summary)}</h4>
              <p class="basic-ats-p">${esc(cv.summary)}</p>
            </section>` : ""}

          <section class="basic-ats-sec">
            <h4 class="basic-ats-sec-title">${esc(BA.skills)}</h4>
            ${skillGroups.map((g) => (g.items && g.items.length) ? `
              <p class="basic-ats-p" style="margin-bottom:4px"><b>${esc(g.group)}:</b> ${g.items.map(esc).join(", ")}</p>` : "").join("")}
          </section>

          ${sExp.length ? `
            <section class="basic-ats-sec">
              <h4 class="basic-ats-sec-title">${esc(BA.experience)}</h4>
              ${sExp.map((e) => `
                <div class="basic-ats-entry">
                  <div class="basic-ats-entry-top">
                    <b>${esc(e.role || "")}${e.org ? " — " + esc(e.org) : ""}</b>
                    <span>${esc(e.period || "")}</span>
                  </div>
                  ${(e.bullets || []).length ? `<ul class="basic-ats-list">${e.bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}
                </div>`).join("")}
            </section>` : ""}

          ${sProjects.length ? `
            <section class="basic-ats-sec">
              <h4 class="basic-ats-sec-title">${esc(BA.projects)}</h4>
              ${sProjects.map((p) => `
                <div class="basic-ats-entry">
                  <div class="basic-ats-entry-top">
                    <b>${esc(p.name || "")}</b>
                    <span>${esc(p.tech || "")}</span>
                  </div>
                  ${(p.bullets || []).length ? `<ul class="basic-ats-list">${p.bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}
                </div>`).join("")}
            </section>` : ""}

          <section class="basic-ats-sec">
            <h4 class="basic-ats-sec-title">${esc(BA.education)}</h4>
            <div class="basic-ats-entry-top">
              <b>${esc(cv.education || "")}${cv.education_institution ? " — " + esc(cv.education_institution) : ""}</b>
              <span>${esc(cv.graduation_year || "")}</span>
            </div>
          </section>

          <div class="basic-ats-footer-row">
            <div class="basic-ats-footer-left">
              ${spoken.length ? `
                <section class="basic-ats-sec" style="margin-bottom:${certs.length ? "10px" : "0"}">
                  <h4 class="basic-ats-sec-title">${esc(BA.languages)}</h4>
                  <p class="basic-ats-p">${spoken.map(esc).join(" | ")}</p>
                </section>` : ""}

              ${certs.length ? `
                <section class="basic-ats-sec" style="margin-bottom:0">
                  <h4 class="basic-ats-sec-title">${esc(BA.certs)}</h4>
                  <div class="basic-ats-certs-grid">
                    ${certs.map((c) => `
                      <div class="basic-ats-cert-row">
                        <div class="basic-ats-cert-info">
                          <b>${esc(c.title)}</b>
                          <div class="basic-ats-p">${lang === "en" ? "Score:" : "النتيجة:"} ${esc(c.percentage)}%${c.score !== undefined && c.total_questions ? ` (${c.score}/${c.total_questions})` : ""} · ${esc(c.issued_at || "")}</div>
                          <div class="basic-ats-cert-code" dir="ltr">ID: ${esc(c.cert_code)}${c.verify_url ? ` · ${esc(cvCleanLinkLabel(c.verify_url))}` : ""}</div>
                        </div>
                        ${c.qr_svg ? `<div class="basic-ats-qr-box" title="${esc(c.cert_code)}">${c.qr_svg}</div>` : ""}
                      </div>`).join("")}
                  </div>
                </section>` : ""}
            </div>

            ${(!certs.length && profileQr && profileQr.qr_svg) ? `
              <div class="basic-ats-profile-qr">
                <div class="basic-ats-qr-box">${profileQr.qr_svg}</div>
                <div class="basic-ats-qr-caption">
                  <b>${esc(profileQr.label)}</b>
                  <span>${esc(profileQr.hint || "")}</span>
                </div>
              </div>` : ""}
          </div>
        </div>`;
    }

    const L = lang === "en" ? {
      summary: "Professional Summary",
      experience: "Experience & Training",
      projects: "Key Projects",
      skills: "Technical & Core Skills",
      education: "Education",
      languages: "Languages",
      certs: "Verified Credentials (QR)",
      contact: "Contact",
      score: "Score",
    } : {
      summary: "الملخص المهني التنفيذي",
      experience: "الخبرات العملية والتدريب",
      projects: "المشاريع والتطبيقات العملية",
      skills: "المهارات التقنية والمهنية",
      education: "التعليم والمؤهل الدراسي",
      languages: "اللغات",
      certs: "شهادات موثّقة برمز QR",
      contact: "بيانات التواصل",
      score: "النتيجة",
    };

    const contactItems = [
      cv.city ? `<span class="cv-contact-item">${svgIcon("map-pin", 12)} <span>${esc(cv.city)}</span></span>` : "",
      cv.phone ? `<span class="cv-contact-item">${svgIcon("phone", 12)} <span dir="ltr">${esc(cv.phone)}</span></span>` : "",
      cv.email ? `<span class="cv-contact-item">${svgIcon("mail", 12)} <span dir="ltr">${esc(cv.email)}</span></span>` : "",
      cv.linkedin_url ? `<span class="cv-contact-item">${svgIcon("link", 12)} <span dir="ltr">${esc(cvCleanLinkLabel(cv.linkedin_url))}</span></span>` : "",
      cv.github_url ? `<span class="cv-contact-item">${svgIcon("globe", 12)} <span dir="ltr">${esc(cvCleanLinkLabel(cv.github_url))}</span></span>` : "",
      cv.portfolio_url ? `<span class="cv-contact-item">${svgIcon("external-link", 12)} <span dir="ltr">${esc(cvCleanLinkLabel(cv.portfolio_url))}</span></span>` : "",
    ].filter(Boolean);

    const summarySec = `
      <section class="cv-sec">
        <h4 class="cv-sec-title">${esc(L.summary)}</h4>
        <p class="cv-summary-text">${esc(cv.summary || "")}</p>
      </section>`;

    const expSec = sExp.length ? `
      <section class="cv-sec">
        <h4 class="cv-sec-title">${esc(L.experience)}</h4>
        ${sExp.map((e) => `
          <div class="cv-entry">
            <div class="cv-entry-head">
              <span class="cv-entry-title">${esc(e.role || "")}</span>
              ${e.period ? `<span class="cv-entry-period">${esc(e.period)}</span>` : ""}
            </div>
            ${e.org ? `<div class="cv-entry-sub">${esc(e.org)}</div>` : ""}
            ${(e.bullets || []).length ? `<ul class="cv-bullets">${e.bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}
          </div>`).join("")}
      </section>` : "";

    const projSec = sProjects.length ? `
      <section class="cv-sec">
        <h4 class="cv-sec-title">${esc(L.projects)}</h4>
        ${sProjects.map((p) => `
          <div class="cv-entry">
            <div class="cv-entry-head">
              <span class="cv-entry-title">${esc(p.name || "")}</span>
            </div>
            ${p.tech ? `<div class="cv-tech-line">${esc(p.tech)}</div>` : ""}
            ${(p.bullets || []).length ? `<ul class="cv-bullets">${p.bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}
          </div>`).join("")}
      </section>` : "";

    const skillsSec = `
      <section class="cv-sec">
        <h4 class="cv-sec-title">${esc(L.skills)}</h4>
        ${skillGroups.map((g) => (g.items && g.items.length) ? `
          <div class="cv-skill-group">
            <div class="cv-skill-group-name">${esc(g.group)}</div>
            <div class="cv-skills-wrap">
              ${g.items.map((s) => `<span class="cv-skill-tag">${esc(s)}</span>`).join("")}
            </div>
          </div>` : "").join("")}
      </section>`;

    const eduSec = `
      <section class="cv-sec">
        <h4 class="cv-sec-title">${esc(L.education)}</h4>
        <div class="cv-edu-deg">${esc(cv.education || "")}</div>
        ${cv.education_institution ? `<div class="cv-edu-inst">${esc(cv.education_institution)}</div>` : ""}
        ${cv.graduation_year ? `<div class="cv-edu-year">${esc(cv.graduation_year)}</div>` : ""}
      </section>`;

    const langSec = spoken.length ? `
      <section class="cv-sec">
        <h4 class="cv-sec-title">${esc(L.languages)}</h4>
        <ul class="cv-lang-list">${spoken.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      </section>` : "";

    const certsSec = certs.length ? `
      <section class="cv-sec">
        <h4 class="cv-sec-title">${esc(L.certs)}</h4>
        ${certs.map((c) => `
          <div class="cv-qr-card">
            ${c.qr_svg ? `<div class="cv-qr-mini">${c.qr_svg}</div>` : ""}
            <div class="cv-qr-meta">
              <b>${esc(c.title)}</b>
              <span>${esc(L.score)}: ${esc(c.percentage)}% · ${esc(c.issued_at || "")}</span>
              <div class="cv-qr-code" dir="ltr">${esc(c.cert_code)}</div>
            </div>
          </div>`).join("")}
      </section>` : ((profileQr && profileQr.qr_svg) ? `
      <section class="cv-sec">
        <h4 class="cv-sec-title">${esc(L.certs)}</h4>
        <div class="cv-qr-card">
          <div class="cv-qr-mini">${profileQr.qr_svg}</div>
          <div class="cv-qr-meta">
            <b>${esc(profileQr.label)}</b>
            <span>${esc(profileQr.hint || "")}</span>
          </div>
        </div>
      </section>` : "");

    if (tpl === "harvard") {
      return `
        <div class="cv-paper tpl-harvard" dir="${dir}">
          <header class="cv-harvard-head">
            <h2>${esc(cv.full_name)}</h2>
            <div class="cv-role">${esc(cv.headline)}</div>
            <div class="cv-harvard-contacts">${contactItems.join('<span style="opacity:0.4">|</span>')}</div>
          </header>
          <div class="cv-harvard-body">
            ${summarySec}
            ${expSec}
            ${projSec}
            ${skillsSec}
            <div style="display:grid;grid-template-columns:1.2fr 0.8fr;gap:16px">
              ${eduSec}
              ${langSec}
            </div>
            ${certsSec}
          </div>
        </div>`;
    }

    if (tpl === "modern_split") {
      return `
        <div class="cv-paper tpl-modern_split" dir="${dir}">
          <aside class="cv-split-aside">
            <div>
              <h2>${esc(cv.full_name)}</h2>
              <div class="cv-role">${esc(cv.headline)}</div>
            </div>
            <section class="cv-sec">
              <h4 class="cv-sec-title">${esc(L.contact)}</h4>
              <div style="display:grid;gap:7px;font-size:0.75rem">${contactItems.join("")}</div>
            </section>
            ${skillsSec}
            ${eduSec}
            ${langSec}
            ${certsSec}
          </aside>
          <div class="cv-split-main">
            ${summarySec}
            ${expSec}
            ${projSec}
          </div>
        </div>`;
    }

    // الافتراضي: Executive Navy
    return `
      <div class="cv-paper tpl-executive" dir="${dir}">
        <header class="cv-exec-banner">
          <h2>${esc(cv.full_name)}</h2>
          <div class="cv-role">${esc(cv.headline)}</div>
          <div class="cv-exec-contacts">${contactItems.join("")}</div>
        </header>
        <div class="cv-exec-body">
          <div class="cv-exec-main">
            ${summarySec}
            ${expSec}
            ${projSec}
          </div>
          <aside class="cv-exec-side">
            ${skillsSec}
            ${eduSec}
            ${langSec}
            ${certsSec}
          </aside>
        </div>
      </div>`;
  }

  // ---- 10) لوحة مسؤول التوظيف المتكاملة (#/recruiter) ----------------------

  const EGYPT_LOCATIONS = [
    { label: "القرية الذكية — الجيزة", city: "الجيزة — القرية الذكية", lat: 30.0715, lng: 31.0170 },
    { label: "القرية التكنولوجية — المعادي", city: "القاهرة — المعادي", lat: 29.9692, lng: 31.2784 },
    { label: "التجمع الخامس — القاهرة الجديدة", city: "القاهرة الجديدة", lat: 30.0250, lng: 31.4913 },
    { label: "وسط البلد — القاهرة", city: "القاهرة — وسط البلد", lat: 30.0497, lng: 31.2422 },
    { label: "مدينة نصر — القاهرة", city: "القاهرة — مدينة نصر", lat: 30.0626, lng: 31.3340 },
    { label: "سموحة — الإسكندرية", city: "الإسكندرية", lat: 31.2156, lng: 29.9553 },
    { label: "أونلاين (جميع المحافظات)", city: "أونلاين (مصر كلها)", lat: 30.0444, lng: 31.2357 },
  ];

  views.recruiter = async function (route) {
    // حماية صلاحيات مسؤول التوظيف والمدير العام (RBAC) بتجربة سلسة
    if (!state.profile || (state.profile.role !== "recruiter" && state.profile.role !== "admin")) {
      const isSeeker = state.profile && state.profile.role === "job_seeker";
      return `
        <div class="auth-shell">
          <div class="auth-card" style="text-align:center">
            <span class="ico-badge teal" style="width:58px;height:58px;margin:0 auto 12px">${svgIcon("building", 28)}</span>
            <h1 style="margin:0 0 8px;font-size:1.42rem;font-weight:700">بوابة مسؤولي التوظيف والشركات</h1>
            <p class="muted" style="max-width:520px;margin:0 auto 20px">
              ${isSeeker
                ? "أنت مسجّل حاليًا بحساب باحث عن عمل. لنشر الوظائف وتعديلها وإدارة المتقدمين وتحديد مواعيد المقابلات، سجّل الدخول بحساب مسؤول توظيف أو جرّب حساب Paymob التجريبي فورًا."
                : "هذه اللوحة مخصصة للشركات ومسؤولي التوظيف لنشر الوظائف والتدريبات، تتبع المشاهدات، إدارة قمع المتقدمين، والتحقق من شهادات الـ QR."}
            </p>
            <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap">
              <button type="button" class="btn teal" data-action="demo-login" data-demo-role="recruiter" data-next="#/recruiter">
                ${svgIcon("building", 16)} دخول سريع: مسؤول توظيف تجريبي (Paymob)
              </button>
              <a class="btn soft" href="#/auth?mode=register&role=recruiter">
                ${svgIcon("plus", 16)} إنشاء حساب مسؤول توظيف
              </a>
              ${!isSeeker ? '<a class="btn ghost" href="#/auth?mode=login&next=%23%2Frecruiter">تسجيل الدخول</a>' : ""}
            </div>
          </div>
        </div>`;
    }

    const tab = route.query.tab || "overview";
    const filterJobId = (route.query.job || "").trim();
    const filterStatus = (route.query.status || "").trim();

    const candQs = new URLSearchParams();
    if (filterJobId) candQs.set("job_id", filterJobId);
    if (filterStatus) candQs.set("status", filterStatus);

    const [careers, dash, candRes] = await Promise.all([
      ensureCareers(),
      api("/api/dashboard?verify_origin=" + encodeURIComponent(uiOrigin())),
      api("/api/recruiter/candidates" + (candQs.toString() ? "?" + candQs.toString() : "")),
    ]);

    const rs = dash.recruiter_stats || { my_jobs: [], funnel: {}, posted_jobs_count: 0, active_jobs_count: 0, total_views: 0, total_applicants: 0, my_company: null };
    const myJobs = rs.my_jobs || [];
    const myCompany = rs.my_company || null;
    const candidates = (candRes && candRes.candidates) || [];
    state.recruiterCompany = myCompany;
    state.recruiterJobsCache = {};
    myJobs.forEach((j) => { state.recruiterJobsCache[j.id] = j; });

    const tabsHtml = `
      <div class="seg-tabs">
        <a class="seg-tab ${tab === "overview" ? "active" : ""}" href="#/recruiter?tab=overview">
          ${svgIcon("bar-chart", 15)}<span>إحصائياتي ووظائفي (${myJobs.length})</span>
        </a>
        <a class="seg-tab ${tab === "applicants" ? "active" : ""}" href="#/recruiter?tab=applicants">
          ${svgIcon("users", 15)}<span>المرشحون المرتّبون ATS (${rs.total_applicants || candidates.length})</span>
        </a>
        <a class="seg-tab ${tab === "company" ? "active" : ""}" href="#/recruiter?tab=company">
          ${svgIcon("shield-check", 15)}<span>ملف شركتي الموثّق</span>
        </a>
        <a class="seg-tab ${tab === "post" ? "active" : ""}" href="#/recruiter?tab=post">
          ${svgIcon("plus", 15)}<span>نشر وظيفة / تدريب</span>
        </a>
        <a class="seg-tab ${tab === "verify" ? "active" : ""}" href="#/recruiter?tab=verify">
          ${svgIcon("qr", 15)}<span>فحص شهادة QR</span>
        </a>
      </div>`;

    let bodyHtml = "";
    if (tab === "overview") {
      bodyHtml = `
        <section class="kpi-grid">
          <div class="kpi-card">
            <div class="kpi-top"><span class="kpi-label">وظائفك النشطة</span><span class="ico-badge sm">${svgIcon("briefcase", 17)}</span></div>
            <div class="kpi-val">${rs.active_jobs_count} / ${rs.posted_jobs_count}</div>
            <div class="kpi-sub">إعلانات مفتوحة للتقديم الآن</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-top"><span class="kpi-label">مشاهدات الوظائف</span><span class="ico-badge sm teal">${svgIcon("eye", 17)}</span></div>
            <div class="kpi-val">${rs.total_views}</div>
            <div class="kpi-sub">عدد زيارات الباحثين لفرصك</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-top"><span class="kpi-label">إجمالي المتقدمين</span><span class="ico-badge sm purple">${svgIcon("users", 17)}</span></div>
            <div class="kpi-val">${rs.total_applicants}</div>
            <div class="kpi-sub">مرتبون آليًا بدرجة الملاءمة ATS</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-top"><span class="kpi-label">مرشحون ومقبولون</span><span class="ico-badge sm ok">${svgIcon("check-circle", 17)}</span></div>
            <div class="kpi-val">${Number((rs.funnel || {}).shortlisted || 0) + Number((rs.funnel || {}).accepted || 0)}</div>
            <div class="kpi-sub">في مراحل المقابلة ومسوغات التعيين</div>
          </div>
        </section>

        <div class="card">
          <div class="card-head">
            <h3>${svgIcon("trending-up", 18)} قمع المتقدمين عبر وظائفك</h3>
            <span class="spacer"></span>
            ${myCompany ? `<a class="btn xs soft" href="#/company/${encodeURIComponent(myCompany.id)}">${svgIcon("shield-check", 13)} الصفحة العامة لشركتي</a>` : `<a class="btn xs soft" href="#/recruiter?tab=company">${svgIcon("shield-check", 13)} وثّق ملف شركتك</a>`}
          </div>
          ${renderRecruiterFunnelChart(rs.funnel)}
        </div>

        <div class="card">
          <div class="card-head">
            <h3>${svgIcon("building", 18)} إدارة وظائفك وتدريباتك وأسئلة الاختبار المخصصة (${myJobs.length})</h3>
            <span class="spacer"></span>
            <a class="btn sm" href="#/recruiter?tab=post">${svgIcon("plus", 15)} نشر وظيفة جديدة</a>
          </div>
          ${myJobs.length
            ? `<div class="grid" style="gap:10px">${myJobs.map(renderRecruiterJobRow).join("")}</div>`
            : '<div class="empty"><b>لم تنشر أي وظيفة بعد</b>اضغط «نشر وظيفة جديدة» لبدء استقبال المتقدمين.</div>'}
        </div>`;
    } else if (tab === "applicants") {
      const atsToolbar = `
        <div class="ats-toolbar">
          <div class="ats-filter-group">
            <label for="ats-job-filter" class="small muted" style="font-weight:600">الوظيفة:</label>
            <select id="ats-job-filter" class="ats-select">
              <option value="">كل وظائفي (${rs.total_applicants || 0})</option>
              ${myJobs.map((mj) => `<option value="${esc(mj.id)}" ${filterJobId === mj.id ? "selected" : ""}>${esc(mj.title)} (${mj.applicants_count || 0})</option>`).join("")}
            </select>
            <label for="ats-status-filter" class="small muted" style="font-weight:600">الحالة:</label>
            <select id="ats-status-filter" class="ats-select">
              <option value="" ${!filterStatus ? "selected" : ""}>كل الحالات</option>
              <option value="submitted" ${filterStatus === "submitted" ? "selected" : ""}>تم التقديم</option>
              <option value="reviewed" ${filterStatus === "reviewed" ? "selected" : ""}>قيد المراجعة</option>
              <option value="shortlisted" ${filterStatus === "shortlisted" ? "selected" : ""}>مرشح للمقابلة</option>
              <option value="accepted" ${filterStatus === "accepted" ? "selected" : ""}>مقبول</option>
              <option value="rejected" ${filterStatus === "rejected" ? "selected" : ""}>اعتذار</option>
            </select>
            ${(filterJobId || filterStatus) ? '<a class="btn xs ghost" href="#/recruiter?tab=applicants">إعادة ضبط</a>' : ""}
          </div>
          <button type="button" class="btn sm ok" data-action="export-candidates-csv" data-job-id="${esc(filterJobId)}">
            ${svgIcon("download", 15)} تصدير لـ Excel (CSV)
          </button>
        </div>`;

      bodyHtml = `
        ${atsToolbar}
        ${candidates.length ? `<div class="grid">
          ${candidates.map((a) => {
            const fit = Number(a.hiring_fit_score || 0);
            const fitCls = fit >= 75 ? "high" : (fit >= 50 ? "mid" : "low");
            const obTasks = a.onboarding_tasks || [];
            const obPanelHtml = a.onboarding_initialized && obTasks.length
              ? renderOnboardingChecklistHtml({
                  application_id: a.id,
                  job_id: a.job_id,
                  job_title: a.job_title,
                  company_name: a.company_name,
                  total: obTasks.length,
                  ready_count: obTasks.filter((t) => t.status === "ready" || t.status === "verified_by_hr").length,
                  verified_count: obTasks.filter((t) => t.status === "verified_by_hr").length,
                  ready_percent: a.onboarding_ready_percent || 0,
                  verified_percent: a.onboarding_verified_percent || 0,
                  tasks: obTasks,
                }, "hr")
              : `<div style="margin-top:12px;padding-top:12px;border-top:1px dashed var(--line-strong);display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap" id="hr-ob-init-wrap-${esc(a.id)}">
                   <span class="small muted">${svgIcon("landmark", 14)} يمكنك تفعيل قائمة مسوغات التعيين الرسمية الـ 8 ليتابعها المرشح ويتم اعتمادها هنا.</span>
                   <button type="button" class="btn xs teal" data-action="init-onboarding" data-app-id="${esc(a.id)}">
                     ${svgIcon("clipboard-check", 13)} تفعيل متابعة مسوغات التعيين
                   </button>
                 </div>`;

            return `
              <div class="card" style="margin-bottom:0">
                <div class="card-head">
                  <div>
                    <h3 style="margin:0">${esc(a.applicant_name)}</h3>
                    <div class="small muted">${esc(a.job_title)} — ${esc(a.company_name)} · ${fmtDate(a.created_at)}</div>
                  </div>
                  <span class="spacer"></span>
                  <span class="fit-score-badge ${fitCls}">${svgIcon("target", 14)} ملاءمة ${fit}%</span>
                  <span class="chip ${a.status === "accepted" || a.status === "shortlisted" ? "ok" : (a.status === "rejected" ? "danger" : "info")}">${esc(a.status_label)}</span>
                </div>

                <div class="candidate-metrics-row">
                  <span class="chip info">${svgIcon("sparkles", 13)} تطابق المهارات: <b class="num">${a.skill_match_percent || 0}%</b></span>
                  ${a.best_cert_code
                    ? `<a class="chip ok" href="#/verify/${encodeURIComponent(a.best_cert_code)}">${svgIcon("qr", 13)} اختبار QR: <b class="num">${a.best_exam_percent || 0}%</b> (<span dir="ltr">${esc(a.best_cert_code)}</span>)</a>`
                    : `<span class="chip">${svgIcon("award", 13)} اختبار QR: لم يختبر بعد</span>`}
                  ${a.onboarding_initialized
                    ? `<span class="chip teal">${svgIcon("clipboard-check", 13)} مسوغات التعيين: <b class="num">${a.onboarding_ready_percent || 0}%</b> جاهز · <b class="num">${a.onboarding_verified_percent || 0}%</b> معتمد</span>`
                    : ""}
                </div>

                <div class="job-meta-row" style="margin-bottom:10px">
                  ${a.applicant_email ? `<span dir="ltr">${esc(a.applicant_email)}</span>` : ""}
                  ${a.applicant_phone ? `<span dir="ltr">${esc(a.applicant_phone)}</span>` : ""}
                  ${a.education ? `<span>${svgIcon("graduation-cap", 14)} ${esc(a.education)}</span>` : ""}
                  ${a.is_student ? '<span class="chip info">طالب</span>' : ""}
                  ${a.is_pwd ? '<span class="chip ok">ذوي همم</span>' : ""}
                </div>
                ${a.note ? `<p class="small" style="margin:0 0 10px"><b>رسالة المتقدم:</b> ${esc(a.note)}</p>` : ""}
                ${(a.cert_codes || []).length ? `
                  <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;align-items:center">
                    <span class="small muted" style="font-weight:600">شهادات QR المرفقة:</span>
                    ${a.cert_codes.map((cc) => `<a class="chip ok" href="#/verify/${encodeURIComponent(cc)}">${svgIcon("qr", 13)} ${esc(cc)}</a>`).join("")}
                  </div>` : ""}

                <form class="app-review-form" data-recruiter-review-form="${esc(a.id)}">
                  <div class="app-review-grid">
                    <div class="field">
                      <label>الحالة</label>
                      <select name="status">
                        <option value="submitted" ${a.status === "submitted" ? "selected" : ""}>تم التقديم</option>
                        <option value="reviewed" ${a.status === "reviewed" ? "selected" : ""}>قيد المراجعة</option>
                        <option value="shortlisted" ${a.status === "shortlisted" ? "selected" : ""}>مرشح للمقابلة</option>
                        <option value="accepted" ${a.status === "accepted" ? "selected" : ""}>مقبول</option>
                        <option value="rejected" ${a.status === "rejected" ? "selected" : ""}>اعتذار</option>
                      </select>
                    </div>
                    <div class="field">
                      <label>موعد المقابلة (يُرسل للمتقدم في إشعار)</label>
                      <input name="interview_date" value="${esc(a.interview_date || "")}" placeholder="مثال: الأحد 18 مايو — 11:00 صباحًا أونلاين" />
                    </div>
                    <div class="field">
                      <label>رسالة أو ملاحظات للمتقدم</label>
                      <input name="recruiter_feedback" value="${esc(a.recruiter_feedback || "")}" placeholder="مثال: أعجبنا بشهادتك الموثّقة، ننتظرك في المقابلة" />
                    </div>
                  </div>
                  <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
                    <button type="submit" class="btn sm ok">${svgIcon("send", 14)} حفظ التحديث وإرسال إشعار</button>
                    <button type="button" class="btn soft sm" data-action="recruiter-quick-status" data-app-id="${esc(a.id)}" data-status="shortlisted">ترشيح سريع للمقابلة</button>
                    <button type="button" class="btn teal sm" data-action="recruiter-quick-status" data-app-id="${esc(a.id)}" data-status="accepted">قبول سريع</button>
                  </div>
                </form>

                ${obPanelHtml}
              </div>`;
          }).join("")}
        </div>` : '<div class="card"><div class="empty"><b>لا توجد طلبات توظيف مطابقة للفلاتر الحالية</b>بمجرد تقديم أي باحث عن عمل على وظائفك، سيتم ترتيبه تلقائيًا بدرجة الملاءمة ATS هنا.</div></div>'}`;
    } else if (tab === "company") {
      const comp = myCompany || {};
      const sizes = ["1 - 50 موظف", "50 - 200 موظف", "200 - 500 موظف", "500 - 1,000 موظف", "1,000 - 5,000 موظف", "5,000+ موظف", "10,000+ موظف"];
      const curSize = comp.company_size || "50 - 200 موظف";
      if (sizes.indexOf(curSize) === -1) sizes.unshift(curSize);

      bodyHtml = `
        <div class="card">
          <div class="card-head">
            <h3>${svgIcon("shield-check", 19)} ملف شركتي الموثّق على RULE BRIDGE 4.1</h3>
            <span class="spacer"></span>
            ${comp.id ? `<a class="btn soft sm" href="#/company/${encodeURIComponent(comp.id)}">${svgIcon("external-link", 14)} عرض الصفحة العامة لشركتي</a>` : '<span class="chip info">يُربط تلقائيًا بجميع وظائفك</span>'}
          </div>
          <p class="small muted" style="margin-top:0">
            حدّث بيانات شركتك، موقعها على الخريطة، وسياسة تمكين ذوي الهمم لتظهر بشارة «شركة موثّقة» في دليل الشركات وعلى جميع إعلاناتك.
          </p>
          <form id="recruiter-company-form">
            <div class="form-grid">
              <div class="field">
                <label for="rc-name">اسم الشركة أو المؤسسة *</label>
                <input id="rc-name" required minlength="2" value="${esc(comp.name || state.profile.company_name || "")}" placeholder="مثال: Paymob (باي موب)" />
              </div>
              <div class="field">
                <label for="rc-sector">القطاع / مجال العمل</label>
                <input id="rc-sector" value="${esc(comp.sector || "")}" placeholder="مثال: التكنولوجيا المالية (Fintech)" />
              </div>
              <div class="field">
                <label for="rc-size">حجم الشركة</label>
                <select id="rc-size">
                  ${sizes.map((sz) => `<option value="${esc(sz)}" ${sz === curSize ? "selected" : ""}>${esc(sz)}</option>`).join("")}
                </select>
              </div>
              <div class="field">
                <label for="rc-city">المدينة / المحافظة</label>
                <input id="rc-city" value="${esc(comp.city || "القاهرة الجديدة")}" />
              </div>
              <div class="field">
                <label for="rc-loc-preset">تحديث إحداثيات الخريطة السريع (اختياري)</label>
                <select id="rc-loc-preset">
                  <option value="">الاحتفاظ بالإحداثيات الحالية</option>
                  ${EGYPT_LOCATIONS.map((l, i) => `<option value="${i}">${esc(l.label)}</option>`).join("")}
                </select>
              </div>
              <div class="field">
                <label for="rc-address">العنوان التفصيلي للمقر</label>
                <input id="rc-address" value="${esc(comp.address || "")}" placeholder="مثال: التجمع الخامس، القاهرة الجديدة، مصر" />
              </div>
              <div class="field full">
                <label for="rc-website">الموقع الإلكتروني الرسمي أو صفحة الوظائف</label>
                <input id="rc-website" dir="ltr" value="${esc(comp.website || "")}" placeholder="https://company.com/careers" />
              </div>
              <div class="field full">
                <label for="rc-desc">نبذة عن الشركة وبيئة العمل</label>
                <textarea id="rc-desc" placeholder="اكتب نبذة احترافية تجذب أفضل الكفاءات والطلاب…">${esc(comp.description || "")}</textarea>
              </div>
              <div class="field full">
                <label for="rc-pwd">سياسة الشمول وتمكين ذوي الهمم (PWD Inclusion Policy)</label>
                <input id="rc-pwd" value="${esc(comp.pwd_policy || "")}" placeholder="مثال: بيئة عمل دامجة ومجهزة بالكامل مع خيارات عمل أونلاين مرن" />
              </div>
            </div>
            <input type="hidden" id="rc-lat" value="${esc(comp.lat !== undefined ? comp.lat : 30.0444)}" />
            <input type="hidden" id="rc-lng" value="${esc(comp.lng !== undefined ? comp.lng : 31.2357)}" />
            <div style="margin-top:16px;display:flex;gap:10px;flex-wrap:wrap">
              <button class="btn ok" type="submit">${svgIcon("shield-check", 16)} حفظ وتحديث ملف الشركة الموثّق</button>
              ${comp.id ? `<a class="btn soft" href="#/company/${encodeURIComponent(comp.id)}">عرض الصفحة العامة لشركتي ←</a>` : ""}
            </div>
          </form>
        </div>`;
    } else if (tab === "verify") {
      bodyHtml = `
        <div class="card">
          <div class="card-head"><h3>${svgIcon("qr", 18)} التحقق الفوري من شهادة متقدم عبر رمز الـ QR</h3></div>
          <p class="small muted" style="margin-top:0">أدخل الرمز المكتوب أسفل رمز الـ QR في الـ CV أو الشهادة للتأكد من اجتياز المتقدم للاختبار ومشاهدة درجاته التفصيلية في كل مهارة.</p>
          <form id="verify-qr-form" style="display:flex;gap:10px;flex-wrap:wrap">
            <input id="verify-code-input" dir="ltr" style="flex:1 1 220px;min-height:44px;padding:8px 14px;border-radius:11px;border:1.5px solid var(--line-strong)" placeholder="RB-CERT-XXXXXX" required />
            <button class="btn" type="submit">${svgIcon("search", 16)} عرض تقرير الاجتياز</button>
          </form>
        </div>`;
    } else {
      bodyHtml = `
        <div class="card">
          <div class="card-head">
            <h3>${svgIcon("building", 18)} نشر وظيفة أو تدريب مجاني جديد</h3>
            <span class="spacer"></span>
            <span class="chip info">تظهر فورًا في البحث والخريطة والكورسات</span>
          </div>
          <form id="recruiter-post-form">
            <div class="form-grid">
              <div class="field">
                <label for="rp-title">المسمى الوظيفي أو عنوان التدريب *</label>
                <input id="rp-title" required minlength="3" placeholder="مثال: مطور Frontend للطلاب — أونلاين" />
              </div>
              <div class="field">
                <label for="rp-company">اسم الشركة أو الجهة *</label>
                <input id="rp-company" required minlength="2" value="${esc(state.profile.company_name || "")}" placeholder="مثال: Paymob Egypt" />
              </div>
              <div class="field">
                <label for="rp-career">التخصص المرتبط (لتوليد الكورسات والاختبار تلقائيًا)</label>
                <select id="rp-career">
                  ${careers.map((c) => `<option value="${esc(c.id)}">${esc(c.title)}</option>`).join("")}
                </select>
              </div>
              <div class="field">
                <label for="rp-type">نوع الفرصة</label>
                <select id="rp-type">
                  <option value="full_time">دوام كامل</option>
                  <option value="part_time">دوام جزئي</option>
                  <option value="internship">تدريب عملي (Internship)</option>
                  <option value="free_training">تدريب مجاني بشهادة</option>
                </select>
              </div>
              <div class="field">
                <label for="rp-mode">نظام العمل</label>
                <select id="rp-mode">
                  <option value="hybrid">هجين (أونلاين + مقر)</option>
                  <option value="remote">شغل أونلاين بالكامل</option>
                  <option value="onsite">حضوري بالمقر</option>
                </select>
              </div>
              <div class="field">
                <label for="rp-salary">الراتب أو ميزة التدريب</label>
                <input id="rp-salary" placeholder="مثال: 14,000 - 20,000 ج.م أو مجاني بشهادة" />
              </div>
              <div class="field">
                <label for="rp-loc-preset">موقع التوظيف (لوكيشن الخريطة)</label>
                <select id="rp-loc-preset">
                  ${EGYPT_LOCATIONS.map((l, i) => `<option value="${i}">${esc(l.label)}</option>`).join("")}
                </select>
              </div>
              <div class="field">
                <label for="rp-address">العنوان التفصيلي</label>
                <input id="rp-address" value="${esc(EGYPT_LOCATIONS[0].label)}" />
              </div>
              <div class="field full">
                <label for="rp-skills">المهارات والخبرات المطلوبة (مفصولة بفاصلة — سيجلب النظام كورساتها تلقائيًا)</label>
                <input id="rp-skills" placeholder="مثال: HTML & CSS, JavaScript, React, Git" />
              </div>
              <div class="field full">
                <label for="rp-desc">وصف الوظيفة أو التدريب</label>
                <textarea id="rp-desc" placeholder="اكتب تفاصيل المهام ومتطلبات التقديم…"></textarea>
              </div>
              <div class="field full" style="flex-direction:row;gap:18px;flex-wrap:wrap">
                <label class="switch-row"><input type="checkbox" id="rp-student" /><span>مناسبة للطلاب</span></label>
                <label class="switch-row"><input type="checkbox" id="rp-pwd" /><span>مناسبة لذوي الهمم</span></label>
                <label class="switch-row"><input type="checkbox" id="rp-free" /><span>تدريب مجاني</span></label>
              </div>
              <div class="field full">
                <label for="rp-pwd-note">تسهيلات ذوي الهمم (اختياري)</label>
                <input id="rp-pwd-note" placeholder="مثال: عمل أونلاين مرن بالكامل أو مقر مجهز" />
              </div>
            </div>
            <div style="margin-top:16px">
              <button class="btn" type="submit">${svgIcon("send", 16)} نشر الفرصة على المنصة الآن</button>
            </div>
          </form>
        </div>`;
    }

    return `
      <div class="page-head">
        <div>
          <h1>لوحة مسؤول التوظيف — ${esc(state.profile.company_name || state.profile.full_name)}</h1>
          <p>إدارة وظائفك وتعديلها وإغلاقها، متابعة المشاهدات، إرسال مواعيد المقابلات، والتحقق من شهادات الـ QR.</p>
        </div>
        <div class="page-actions">
          <a class="btn ghost sm" href="#/dashboard">${svgIcon("layout-dashboard", 15)} العودة للوحة التحكم</a>
        </div>
      </div>
      ${tabsHtml}
      ${bodyHtml}`;
  };

  // ---- 11) إعدادات الحساب الشخصي (#/profile) -------------------------------

  views.profile = async function () {
    if (!state.profile) {
      return `
        <div class="auth-shell">
          <div class="auth-card" style="text-align:center">
            <span class="ico-badge" style="width:56px;height:56px;margin:0 auto 12px">${svgIcon("user", 26)}</span>
            <h1 style="margin:0 0 8px;font-size:1.4rem;font-weight:700">سجّل الدخول لإدارة ملفك المهني</h1>
            <p class="muted" style="margin:0 0 18px">احفظ مهاراتك، مؤهلك الدراسي، مفضلتك، وتقدم كورساتك في حساب محمي بكلمة مرور.</p>
            <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap">
              <a class="btn" href="#/auth?mode=login">${svgIcon("log-in", 16)} تسجيل الدخول</a>
              <a class="btn soft" href="#/auth?mode=register">${svgIcon("plus", 16)} إنشاء حساب جديد</a>
            </div>
          </div>
        </div>`;
    }

    const meta = await ensureMeta();
    const p = state.profile;
    const skillSet = new Set(p.skills || []);

    const eduOpts = (meta.education_options || []).filter((e) => e.code).map((o) =>
      `<option value="${esc(o.code)}" ${p.education_code === o.code ? "selected" : ""}>${esc(o.label)}</option>`
    ).join("");

    const skillBtns = (meta.quick_skills || []).map((sk) => {
      const active = skillSet.has(sk.key);
      return `<button type="button" class="skill-toggle ${active ? "active" : ""}" data-prof-skill="${esc(sk.key)}">
        ${active ? svgIcon("check", 13) : svgIcon("plus", 13)}<span>${esc(sk.label)}</span>
      </button>`;
    }).join("");

    return `
      <div class="page-head">
        <div>
          <h1>إعدادات حسابك وملفك المهني</h1>
          <p>يُستخدم ملفك تلقائيًا في حساب نسبة التوافق، تعبئة الـ CV، وإرفاق شهادات الـ QR عند التقديم.</p>
        </div>
        <div class="page-actions">
          <a class="btn soft sm" href="#/dashboard">${svgIcon("layout-dashboard", 15)} لوحة التحكم</a>
          <button type="button" class="btn danger-soft sm" data-action="logout-auth">${svgIcon("log-out", 15)} تسجيل الخروج</button>
        </div>
      </div>

      <div class="card">
        <div class="profile-avatar-header">
          <div class="profile-avatar-picker" id="pf-avatar-preview-wrap">
            ${renderAvatarBadge(p.full_name, p.avatar_url, 76, "profile-avatar-lg")}
            <label for="pf-avatar-input" class="profile-avatar-cam" title="تغيير الصورة الشخصية">
              ${svgIcon("camera", 15)}
            </label>
          </div>
          <div style="flex:1 1 220px;min-width:0">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <b style="font-size:1.12rem">${esc(p.full_name)}</b>
              <span class="chip info">${esc(p.role_label || (p.role === "recruiter" ? "مسؤول توظيف" : "باحث عن عمل"))}</span>
            </div>
            <div class="small muted email-ltr" style="margin-top:2px">${esc(p.email)}</div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px">
              <label for="pf-avatar-input" class="btn xs soft" style="cursor:pointer">
                ${svgIcon("camera", 14)} <span id="pf-avatar-btn-lbl">${safeAvatarSrc(p.avatar_url) ? "تغيير الصورة الشخصية" : "رفع صورة شخصية"}</span>
              </label>
              <input id="pf-avatar-input" type="file" accept="image/png,image/jpeg,image/webp" hidden />
              ${safeAvatarSrc(p.avatar_url)
                ? `<button type="button" class="btn xs ghost" id="btn-pf-avatar-remove" data-action="remove-my-avatar">${svgIcon("trash", 13)} إزالة الصورة</button>`
                : ""}
              <span class="small muted" id="pf-avatar-hint" style="font-size:0.78rem">JPG / PNG / WebP — تُقص وتُضغط تلقائيًا</span>
            </div>
          </div>
        </div>

        <form id="profile-save-form">
          <div class="form-grid">
            <div class="field">
              <label for="pf-name">الاسم الكامل *</label>
              <input id="pf-name" required minlength="2" value="${esc(p.full_name)}" />
            </div>
            <div class="field">
              <label for="pf-email">البريد الإلكتروني *</label>
              <input id="pf-email" type="email" dir="ltr" required value="${esc(p.email)}" />
            </div>
            <div class="field">
              <label for="pf-phone">رقم الهاتف</label>
              <input id="pf-phone" dir="ltr" value="${esc(p.phone || "")}" placeholder="010xxxxxxxx" />
            </div>
            <div class="field">
              <label for="pf-city">المحافظة / المدينة</label>
              <input id="pf-city" value="${esc(p.city || "القاهرة")}" />
            </div>
            <div class="field">
              <label for="pf-edu">المؤهل الدراسي</label>
              <select id="pf-edu">${eduOpts}</select>
            </div>
            <div class="field">
              <label for="pf-exp">مستوى الخبرة</label>
              <select id="pf-exp">
                <option value="student" ${p.experience_level === "student" ? "selected" : ""}>طالب جامعي / ثانوي تكنولوجي</option>
                <option value="fresh" ${p.experience_level === "fresh" ? "selected" : ""}>حديث التخرج (0 - 1 سنة)</option>
                <option value="junior" ${p.experience_level === "junior" ? "selected" : ""}>مبتدئ (1 - 2 سنة)</option>
                <option value="mid" ${p.experience_level === "mid" ? "selected" : ""}>متوسط الخبرة (3 - 5 سنوات)</option>
                <option value="senior" ${p.experience_level === "senior" ? "selected" : ""}>خبير (5+ سنوات)</option>
              </select>
            </div>
            <div class="field full">
              <label for="pf-company">اسم الشركة (لمسؤول التوظيف أو جهة التدريب)</label>
              <input id="pf-company" value="${esc(p.company_name || "")}" placeholder="مثال: Paymob Egypt" />
            </div>
            <div class="field full">
              <label for="pf-headline">المسمى التعريفي المختصر (Headline)</label>
              <input id="pf-headline" value="${esc(p.headline || "")}" placeholder="مثال: مطور واجهات أمامية (React / TypeScript)" />
            </div>
            <div class="field full">
              <label>مهاراتك الحالية</label>
              <div class="skill-picker" id="pf-skills">${skillBtns}</div>
            </div>
            <div class="field full" style="flex-direction:row;gap:20px;flex-wrap:wrap">
              <label class="switch-row"><input type="checkbox" id="pf-student" ${p.is_student ? "checked" : ""} /><span>أنا طالب</span></label>
              <label class="switch-row"><input type="checkbox" id="pf-pwd" ${p.is_pwd ? "checked" : ""} /><span>من ذوي الهمم</span></label>
            </div>
            <div class="field full">
              <label for="pf-pwd-needs">تسهيلات العمل المناسبة لذوي الهمم (اختياري)</label>
              <input id="pf-pwd-needs" value="${esc(p.pwd_needs || "")}" placeholder="مثال: عمل عن بُعد مرن" />
            </div>
            <div class="field">
              <label for="pf-linkedin">LinkedIn</label>
              <input id="pf-linkedin" dir="ltr" value="${esc(p.linkedin_url || "")}" placeholder="https://linkedin.com/in/..." />
            </div>
            <div class="field">
              <label for="pf-github">GitHub</label>
              <input id="pf-github" dir="ltr" value="${esc(p.github_url || "")}" placeholder="https://github.com/..." />
            </div>
          </div>

          <div style="margin-top:18px;display:flex;gap:10px;flex-wrap:wrap">
            <button class="btn" type="submit">${svgIcon("check-circle", 17)} حفظ التعديلات</button>
            <a class="btn soft" href="#/dashboard">العودة للوحة التحكم</a>
          </div>
        </form>
      </div>`;
  };

  // ---------------------------------------------------------------- النوافذ المنبثقة (التقديم السريع + تعديل وظيفة)

  function openApplyModal(jobId, jobTitle) {
    const p = state.profile;
    $("#modal-root").innerHTML = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal modal-pro">
          <div class="modal-head">
            <div class="modal-head-title">
              <span class="ico-badge sm ok">${svgIcon("send", 17)}</span>
              <div>
                <h3>التقديم السريع على الوظيفة</h3>
                <div class="modal-sub">${esc(jobTitle)}${p ? " · تُرفق بياناتك وشهادات QR تلقائيًا" : ""}</div>
              </div>
            </div>
            <button type="button" class="modal-close-btn" data-action="close-modal" aria-label="إغلاق">${svgIcon("x", 18)}</button>
          </div>
          <form id="quick-job-apply-form" data-job-id="${esc(jobId)}">
            <div class="modal-body">
              <div class="form-grid">
                <div class="field full">
                  <label>الاسم الكامل *</label>
                  <input name="applicant_name" required minlength="2" value="${esc(p ? p.full_name : "")}" placeholder="اكتب اسمك" />
                </div>
                <div class="field">
                  <label>البريد الإلكتروني</label>
                  <input name="applicant_email" type="email" dir="ltr" value="${esc(p ? p.email : "")}" />
                </div>
                <div class="field">
                  <label>رقم الهاتف</label>
                  <input name="applicant_phone" dir="ltr" value="${esc(p ? p.phone : "")}" />
                </div>
                <div class="field full">
                  <label>رسالة سريعة لمسؤول التوظيف (اختياري)</label>
                  <textarea name="note" placeholder="مثال: أنهيت المسار العملي على المنصة وأرفقت شهادة الـ QR وجاهز للمقابلة…"></textarea>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn ok" type="submit">${svgIcon("send", 15)} إرسال الطلب الآن</button>
              <button class="btn ghost" type="button" data-action="close-modal">إلغاء</button>
            </div>
          </form>
        </div>
      </div>`;

    $("#quick-job-apply-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const btn = $("button[type='submit']", e.target);
      btn.disabled = true;
      try {
        const res = await api(`/api/jobs/${encodeURIComponent(jobId)}/apply`, {
          method: "POST",
          body: {
            profile_id: p ? p.id : null,
            applicant_name: fd.get("applicant_name"),
            applicant_email: fd.get("applicant_email") || "",
            applicant_phone: fd.get("applicant_phone") || "",
            note: fd.get("note") || "",
          },
        });
        $("#modal-root").innerHTML = "";
        toast(`تم إرسال طلبك بنجاح (${res.id})${res.cert_codes.length ? " مع إرفاق " + res.cert_codes.length + " شهادة QR موثّقة" : ""}!`, "ok");
        const cta = $("#job-apply-cta");
        if (cta) {
          cta.outerHTML = `<a class="btn ok" id="job-apply-cta" href="#/dashboard">${svgIcon("check-circle", 16)} تم التقديم مسبقًا — تابع من لوحة التحكم</a>`;
        }
        refreshNotifications(false);
      } catch (err) {
        btn.disabled = false;
        if (err.status === 409) {
          $("#modal-root").innerHTML = "";
          const cta = $("#job-apply-cta");
          if (cta) {
            cta.outerHTML = `<a class="btn ok" id="job-apply-cta" href="#/dashboard">${svgIcon("check-circle", 16)} تم التقديم مسبقًا — تابع من لوحة التحكم</a>`;
          }
        }
        toast(err.message, "err");
      }
    });
  }

  function openEditJobModal(job) {
    if (!job) return;
    $("#modal-root").innerHTML = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal modal-pro">
          <div class="modal-head">
            <div class="modal-head-title">
              <span class="ico-badge sm">${svgIcon("edit", 17)}</span>
              <div>
                <h3>تعديل تفاصيل الوظيفة</h3>
                <div class="modal-sub">${esc(job.id)} · ${esc(job.company_name)}</div>
              </div>
            </div>
            <button type="button" class="modal-close-btn" data-action="close-modal" aria-label="إغلاق">${svgIcon("x", 18)}</button>
          </div>
          <form id="recruiter-edit-job-form" data-job-id="${esc(job.id)}">
            <div class="modal-body">
              <div class="form-grid">
                <div class="field full">
                  <label>المسمى الوظيفي *</label>
                  <input name="title" required minlength="3" value="${esc(job.title)}" />
                </div>
                <div class="field">
                  <label>الراتب / ميزة التدريب</label>
                  <input name="salary_range" value="${esc(job.salary_range || "")}" />
                </div>
                <div class="field">
                  <label>نظام العمل</label>
                  <select name="work_mode">
                    <option value="hybrid" ${job.work_mode === "hybrid" ? "selected" : ""}>هجين (أونلاين + مقر)</option>
                    <option value="remote" ${job.work_mode === "remote" ? "selected" : ""}>شغل أونلاين بالكامل</option>
                    <option value="onsite" ${job.work_mode === "onsite" ? "selected" : ""}>حضوري بالمقر</option>
                  </select>
                </div>
                <div class="field">
                  <label>المدينة</label>
                  <input name="city" value="${esc(job.city || "")}" />
                </div>
                <div class="field">
                  <label>العنوان التفصيلي</label>
                  <input name="address" value="${esc(job.address || "")}" />
                </div>
                <div class="field full">
                  <label>وصف الوظيفة</label>
                  <textarea name="description">${esc(job.description || "")}</textarea>
                </div>
                <div class="field full">
                  <label class="switch-row">
                    <input type="checkbox" name="is_active" ${job.is_active ? "checked" : ""} />
                    <span>الوظيفة نشطة ومتاحة لاستقبال المتقدمين</span>
                  </label>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn ok" type="submit">${svgIcon("check-circle", 15)} حفظ التعديلات</button>
              <button class="btn ghost" type="button" data-action="close-modal">إلغاء</button>
            </div>
          </form>
        </div>
      </div>`;

    $("#recruiter-edit-job-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const isAct = $("input[name='is_active']", e.target).checked;
      try {
        await api(`/api/jobs/${encodeURIComponent(job.id)}`, {
          method: "PATCH",
          body: {
            title: String(fd.get("title") || "").trim(),
            salary_range: String(fd.get("salary_range") || "").trim(),
            work_mode: fd.get("work_mode"),
            city: String(fd.get("city") || "").trim(),
            address: String(fd.get("address") || "").trim(),
            description: String(fd.get("description") || "").trim(),
            is_active: isAct,
          },
        });
        $("#modal-root").innerHTML = "";
        toast("تم تحديث بيانات الوظيفة بنجاح!", "ok");
        render();
      } catch (err) {
        toast(err.message, "err");
      }
    });
  }

  async function openCustomQuestionsModal(jobId) {
    const job = state.recruiterJobsCache[jobId];
    state.activeCustomQJobId = jobId;
    $("#modal-root").innerHTML = `
      <div class="modal-back" data-modal-backdrop="1">
        <div class="modal modal-lg">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:8px">
            <div>
              <h3>${svgIcon("help-circle", 18)} أسئلة الاختبار المخصصة للشركة</h3>
              <p class="small muted" style="margin:0">${esc(job ? job.title : jobId)} — تُدمج تلقائيًا داخل اختبار الـ QR الخاص بهذه الوظيفة.</p>
            </div>
            <button type="button" class="btn xs ghost" data-action="close-modal">إغلاق</button>
          </div>
          <div id="custom-q-list-wrap" style="margin-bottom:16px">
            <div class="loading" style="padding:20px"><div class="spinner"></div>جارٍ تحميل الأسئلة…</div>
          </div>
          <div style="border-top:1px solid var(--line);padding-top:14px">
            <b style="display:block;font-size:0.94rem;margin-bottom:10px">${svgIcon("plus", 15)} إضافة سؤال فني جديد لهذه الوظيفة</b>
            <form id="custom-q-add-form" data-job-id="${esc(jobId)}">
              <div class="form-grid">
                <div class="field">
                  <label>اسم المهارة / التصنيف</label>
                  <input name="skill_label" value="اختبار مخصص من الشركة" placeholder="مثال: React Performance أو Python APIs" />
                </div>
                <div class="field">
                  <label>الإجابة الصحيحة *</label>
                  <select name="correct_idx">
                    <option value="0">الاختيار رقم 1</option>
                    <option value="1">الاختيار رقم 2</option>
                    <option value="2">الاختيار رقم 3</option>
                    <option value="3">الاختيار رقم 4</option>
                  </select>
                </div>
                <div class="field full">
                  <label>نص السؤال *</label>
                  <input name="question" required minlength="5" placeholder="اكتب سؤال الفرز التقني الذي تريده من المتقدمين…" />
                </div>
                <div class="field">
                  <label>الاختيار 1 *</label>
                  <input name="opt0" required placeholder="الاختيار الأول" />
                </div>
                <div class="field">
                  <label>الاختيار 2 *</label>
                  <input name="opt1" required placeholder="الاختيار الثاني" />
                </div>
                <div class="field">
                  <label>الاختيار 3 *</label>
                  <input name="opt2" required placeholder="الاختيار الثالث" />
                </div>
                <div class="field">
                  <label>الاختيار 4 *</label>
                  <input name="opt3" required placeholder="الاختيار الرابع" />
                </div>
                <div class="field full">
                  <label>توضيح الإجابة (اختياري — يظهر في تقرير الـ QR)</label>
                  <input name="explanation" placeholder="شرح مختصر لسبب صحة هذه الإجابة" />
                </div>
              </div>
              <div style="display:flex;gap:8px;margin-top:14px">
                <button class="btn ok sm" type="submit">${svgIcon("plus", 15)} إضافة السؤال للوظيفة</button>
                <button class="btn ghost sm" type="button" data-action="close-modal">إغلاق</button>
              </div>
            </form>
          </div>
        </div>
      </div>`;

    await refreshCustomQuestionsInModal(jobId);

    const form = $("#custom-q-add-form");
    if (form) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(form);
        const btn = $("button[type='submit']", form);
        btn.disabled = true;
        try {
          await api(`/api/jobs/${encodeURIComponent(jobId)}/custom-questions`, {
            method: "POST",
            body: {
              skill_label: String(fd.get("skill_label") || "").trim() || "اختبار مخصص من الشركة",
              question: String(fd.get("question") || "").trim(),
              options: [
                String(fd.get("opt0") || "").trim(),
                String(fd.get("opt1") || "").trim(),
                String(fd.get("opt2") || "").trim(),
                String(fd.get("opt3") || "").trim(),
              ],
              correct_idx: Number(fd.get("correct_idx") || 0),
              explanation: String(fd.get("explanation") || "").trim(),
            },
          });
          form.reset();
          toast("تمت إضافة السؤال المخصص ودمجه في اختبار الوظيفة!", "ok");
          await refreshCustomQuestionsInModal(jobId);
          render();
        } catch (err) {
          toast(err.message, "err");
        } finally {
          btn.disabled = false;
        }
      });
    }
  }

  async function refreshCustomQuestionsInModal(jobId) {
    const wrap = $("#custom-q-list-wrap");
    if (!wrap) return;
    try {
      const data = await api(`/api/jobs/${encodeURIComponent(jobId)}/custom-questions`);
      const qs = data.questions || [];
      if (!qs.length) {
        wrap.innerHTML = '<div class="empty" style="padding:18px 10px"><b>لا توجد أسئلة مخصصة مضافة لهذه الوظيفة بعد</b>أضف أول سؤال تقني من النموذج أدناه ليظهر بشارة «سؤال مخصص من الشركة» داخل اختبار الـ QR.</div>';
        return;
      }
      wrap.innerHTML = `<div class="grid" style="gap:10px">
        ${qs.map((q, idx) => `
          <div class="custom-q-item">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                <span class="chip purple">سؤال مخصص #${idx + 1}</span>
                <span class="chip">${esc(q.skill_label)}</span>
              </div>
              <button type="button" class="btn xs danger-soft" data-action="delete-custom-question" data-job-id="${esc(jobId)}" data-q-id="${esc(q.id)}">
                ${svgIcon("trash", 12)} حذف
              </button>
            </div>
            <div style="font-weight:600;font-size:0.9rem">${esc(q.question)}</div>
            <div class="custom-q-opts">
              ${(q.options || []).map((opt, oi) => `
                <div class="custom-q-opt ${oi === q.correct_idx ? "correct" : ""}">
                  ${oi + 1}) ${formatOptionHtml(opt)} ${oi === q.correct_idx ? "(صحيحة)" : ""}
                </div>`).join("")}
            </div>
            ${q.explanation ? `<div class="small muted"><b>التوضيح:</b> ${esc(q.explanation)}</div>` : ""}
          </div>`).join("")}
      </div>`;
    } catch (err) {
      wrap.innerHTML = `<div class="empty" style="padding:16px"><b>تعذر تحميل الأسئلة</b>${esc(err.message)}</div>`;
    }
  }

  // ---------------------------------------------------------------- تحميل البيانات والتوجيه

  async function ensureMeta() {
    if (!state.careersMeta) state.careersMeta = await api("/api/careers/meta");
    return state.careersMeta;
  }

  async function ensureCareers() {
    if (!state.careersList.length) state.careersList = await api("/api/careers");
    return state.careersList;
  }

  async function ensureGuideDomains() {
    if (!state.guideDomains) state.guideDomains = await api("/api/guide/domains");
    return state.guideDomains;
  }

  function parseHash() {
    const raw = location.hash.replace(/^#\/?/, "");
    const [pathPart, queryPart] = raw.split("?");
    const parts = pathPart.split("/").filter(Boolean);
    const query = {};
    if (queryPart) new URLSearchParams(queryPart).forEach((v, k) => { query[k] = v; });
    return { name: parts[0] || "dashboard", params: parts.slice(1), query };
  }

  function activeTabFor(name) {
    if (name === "job") return "jobs";
    if (name === "company") return "companies";
    if (name === "service") return "docs";
    if (name === "verify" || name === "ai-exam") return "exams";
    return views[name] ? name : "dashboard";
  }

  async function render() {
    const route = parseHash();
    let viewName = views[route.name] ? route.name : "dashboard";
    let effectiveRoute = route;

    // بوابة الإلزام بتسجيل الدخول: لا يمكن استخدام أي خدمة بدون حساب (باستثناء الدخول، التحقق من QR، وصفحة Our Team)
    if (state.authRequired && !state.profile && viewName !== "auth" && viewName !== "verify" && viewName !== "team") {
      const intended = (location.hash && location.hash.startsWith("#/") && !location.hash.startsWith("#/auth"))
        ? location.hash
        : "#/dashboard";
      viewName = "auth";
      effectiveRoute = { name: "auth", params: [], query: { mode: "login", next: intended, gated: "1" } };
    }

    state.notifOpen = false;
    renderHeader(activeTabFor(viewName));
    updateAiFab(viewName);
    const pop = $("#notif-popover");
    if (pop) pop.hidden = true;

    const view = $("#view");
    // عرض هيكل تحميل جزئي أنيق (Skeleton) بدلًا من تجميد الصفحة بدائرة فارغة؛ ولو الصفحة فورية (dashboard / ai-exam) ترسم في 0ms
    const isInstantView = (viewName === "dashboard" && Boolean(state.profile)) || viewName === "ai-exam";
    if (!isInstantView) {
      view.innerHTML = renderPageSkeleton();
    }
    try {
      view.innerHTML = await views[viewName](effectiveRoute);
      bindCurrentView(viewName);
      if (!$("#modal-root") || !$("#modal-root").innerHTML.trim()) {
        window.scrollTo({ top: 0, behavior: "instant" });
      }
    } catch (err) {
      if (err && /401|تسجيل الدخول|منتهية/.test(String(err.message || "")) && state.authRequired) {
        clearAuthSession();
        location.hash = "#/auth";
        return;
      }
      view.innerHTML = `<div class="card"><div class="empty">
        <b>مشكلة في التحميل</b>${esc(err.message)}
        <div style="margin-top:14px;display:flex;gap:8px;justify-content:center;flex-wrap:wrap">
          <button class="btn" data-action="reload">إعادة المحاولة</button>
          <button class="btn soft" data-action="open-api-config">تغيير عنوان الـ API</button>
        </div>
      </div></div>`;
    }
  }

  function bindCurrentView() {
    // ربط نماذج الواجهة الذكية الموجهة v5.0 (البحث الحي + الكورس بالـ AI + استكشاف المواهب)
    bindDashboardDynamicForms();

    // تسليم الاختبار الفني المولّد بالـ AI (#/ai-exam)
    const aiExamForm = $("#ai-exam-submit-form");
    if (aiExamForm) {
      aiExamForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const examId = aiExamForm.dataset.examId;
        const exam = state.ws.activeAiExam;
        if (!examId || !exam) return;
        const answers = {};
        (exam.questions || []).forEach((q) => {
          const checked = $(`input[name="aiq_${q.qid}"]:checked`, aiExamForm);
          if (checked) answers[q.qid] = Number(checked.value);
        });
        const btn = $("#btn-ai-exam-submit");
        if (btn) btn.disabled = true;
        startProgressSequence([
          { title: "جارٍ تصحيح اختبار الـ AI على الخادم…", sub: "حساب الدرجة النهائية وتقييم كل مهارة", pct: 45 },
          { title: "جارٍ إصدار الشهادة الموثّقة برمز QR…", sub: "ربط النتيجة بحسابك لإدراجها تلقائيًا في Basic ATS CV", pct: 85 },
        ]);
        try {
          const cert = await api(`/api/ai/exams/${encodeURIComponent(examId)}/submit`, {
            method: "POST",
            body: {
              candidate_name: ($("#ai-exam-name") && $("#ai-exam-name").value.trim()) || "",
              candidate_email: ($("#ai-exam-email") && $("#ai-exam-email").value.trim()) || "",
              profile_id: state.profile ? state.profile.id : null,
              answers: answers,
              verify_origin: uiOrigin(),
            },
          });
          state.dashboardData = null;
          hideProgressPopout("تم إصدار شهادة الـ QR بنجاح!");
          toast(cert.passed ? ("مبروك! اجتزت الاختبار بنسبة " + cert.percentage + "%") : ("تم التصحيح (" + cert.percentage + "%)"), cert.passed ? "ok" : "");
          location.hash = "#/verify/" + encodeURIComponent(cert.cert_code);
        } catch (err) {
          hideProgressPopout();
          if (btn) btn.disabled = false;
          toast(err.message, "err");
        }
      });
    }
    // محادثة المستشار الذكي AI (#/ai)
    const aiForm = $("#ai-chat-form");
    if (aiForm) {
      const aiInput = $("#ai-chat-input");
      if (aiInput) {
        aiInput.addEventListener("keydown", (e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            const q = aiInput.value.trim();
            if (q && !state.aiBusy) sendAiChatMessage(q);
          }
        });
      }
      aiForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = (aiInput ? aiInput.value : "").trim();
        if (!q) { toast("اكتب سؤالك للمستشار الذكي أولًا", "err"); return; }
        sendAiChatMessage(q);
      });
      if (state.aiPendingAutoQuery) {
        const autoQ = state.aiPendingAutoQuery;
        state.aiPendingAutoQuery = "";
        try {
          if (history.replaceState) history.replaceState(null, "", "#/ai");
        } catch (e) {}
        const lastUserTurn = (state.aiChat || []).slice().reverse().find((t) => t.role === "user");
        if (!lastUserTurn || lastUserTurn.text !== autoQ) {
          sendAiChatMessage(autoQ);
        }
      }
    }

    // طباعة تلقائية لكارت الـ ID عند الضغط مباشرة على «طباعة ID» من بطاقة العضو
    const curTeamRoute = parseHash();
    if (curTeamRoute.name === "team" && curTeamRoute.params[0] && curTeamRoute.query.autoprint) {
      const mode = curTeamRoute.query.autoprint === "a4" ? "a4" : "cr80";
      try {
        if (history.replaceState) history.replaceState(null, "", "#/team/" + encodeURIComponent(curTeamRoute.params[0]));
      } catch (e) {}
      setTimeout(() => {
        const printBtn = $(`[data-action="print-id-card"][data-mode="${mode}"]`);
        if (printBtn) printBtn.click();
      }, 450);
    }

    // البحث من لوحة التحكم -> يقفز فورًا لصفحة الوظائف بالنتائج
    const dForm = $("#dash-search-form");
    if (dForm) {
      dForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = ($("#dash-search-input").value || "").trim();
        location.hash = q ? "#/jobs?q=" + encodeURIComponent(q) : "#/jobs";
      });
    }

    // البحث عن الوظائف
    const jForm = $("#jobs-search-form");
    if (jForm) {
      jForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = ($("#jobs-search-input").value || "").trim();
        location.hash = q ? "#/jobs?q=" + encodeURIComponent(q) : "#/jobs";
      });
    }

    // البحث في دليل الأوراق الرسمية (#/docs)
    const docsForm = $("#docs-search-form");
    if (docsForm) {
      docsForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = ($("#docs-search-input").value || "").trim();
        const dom = docsForm.dataset.domain || "";
        if (dom) {
          location.hash = "#/docs/" + encodeURIComponent(dom) + (q ? "?q=" + encodeURIComponent(q) : "");
        } else {
          location.hash = q ? "#/docs?q=" + encodeURIComponent(q) : "#/docs";
        }
      });
    }

    // البحث في دليل الشركات الموثّقة (#/companies)
    const compForm = $("#companies-search-form");
    if (compForm) {
      compForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = ($("#companies-search-input").value || "").trim();
        location.hash = q ? "#/companies?q=" + encodeURIComponent(q) : "#/companies";
      });
    }

    // فحص شرط السن الفوري في صفحة الخدمة الرسمية (#/service/{rule_id})
    const ageForm = $("#service-age-check-form");
    if (ageForm) {
      ageForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const ruleId = ageForm.dataset.ruleId;
        const ageVal = Number($("#service-age-input").value);
        const resBox = $("#service-age-result");
        if (!ageVal || isNaN(ageVal)) { toast("أدخل عمرًا صحيحًا أولًا", "err"); return; }
        const checkedKeys = Array.from(getDocCheckedSet(ruleId));
        try {
          const check = await api("/api/guide/self-check", {
            method: "POST",
            body: { rule_id: ruleId, checked_doc_keys: checkedKeys, applicant_age: ageVal },
          });
          const ageItems = (check.conditions || []).filter((c) => c.is_age);
          const allOk = ageItems.every((c) => c.status === "مستوفى");
          if (resBox) {
            resBox.innerHTML = `
              <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
                <span class="chip ${allOk ? "ok" : "danger"}">${allOk ? svgIcon("check-circle", 13) : svgIcon("x-circle", 13)} ${esc(ageItems.map((x) => x.detail).join(" · ") || check.status_label)}</span>
                <span class="small muted">${esc(check.status_label)}</span>
              </div>`;
          }
        } catch (err) {
          toast(err.message, "err");
        }
      });
    }

    // فلاتر المرشحين المرتّبين ATS (الوظيفة + الحالة)
    const atsJobSel = $("#ats-job-filter");
    const atsStatusSel = $("#ats-status-filter");
    if (atsJobSel || atsStatusSel) {
      const applyAtsFilters = () => {
        const p = new URLSearchParams({ tab: "applicants" });
        if (atsJobSel && atsJobSel.value) p.set("job", atsJobSel.value);
        if (atsStatusSel && atsStatusSel.value) p.set("status", atsStatusSel.value);
        location.hash = "#/recruiter?" + p.toString();
      };
      if (atsJobSel) atsJobSel.addEventListener("change", applyAtsFilters);
      if (atsStatusSel) atsStatusSel.addEventListener("change", applyAtsFilters);
    }

    // حفظ وتحديث ملف الشركة الموثّق (PUT /api/companies/me)
    const rcForm = $("#recruiter-company-form");
    if (rcForm) {
      const rcLoc = $("#rc-loc-preset");
      if (rcLoc) {
        rcLoc.addEventListener("change", () => {
          if (rcLoc.value === "") return;
          const loc = EGYPT_LOCATIONS[Number(rcLoc.value)];
          if (loc) {
            $("#rc-city").value = loc.city;
            $("#rc-address").value = loc.label;
            $("#rc-lat").value = loc.lat;
            $("#rc-lng").value = loc.lng;
          }
        });
      }
      rcForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = $("button[type='submit']", rcForm);
        btn.disabled = true;
        try {
          const updated = await api("/api/companies/me", {
            method: "PUT",
            body: {
              name: $("#rc-name").value.trim(),
              sector: $("#rc-sector").value.trim(),
              company_size: $("#rc-size").value,
              city: $("#rc-city").value.trim() || "القاهرة",
              address: $("#rc-address").value.trim(),
              lat: Number($("#rc-lat").value || 30.0444),
              lng: Number($("#rc-lng").value || 31.2357),
              website: $("#rc-website").value.trim(),
              description: $("#rc-desc").value.trim(),
              pwd_policy: $("#rc-pwd").value.trim(),
            },
          });
          state.recruiterCompany = updated;
          if (state.profile) state.profile.company_name = updated.name;
          toast("تم حفظ وتوثيق ملف شركتك وربط جميع وظائفك تلقائيًا!", "ok");
          render();
        } catch (err) {
          btn.disabled = false;
          toast(err.message, "err");
        }
      });
    }

    // البحث بالمؤهلات داخل الوظائف
    const jqForm = $("#jobs-qual-form");
    if (jqForm) {
      $$("#jq-skills .skill-toggle").forEach((btn) => {
        btn.addEventListener("click", () => {
          btn.classList.toggle("active");
          const active = btn.classList.contains("active");
          const txt = btn.querySelector("span").textContent;
          btn.innerHTML = `${active ? svgIcon("check", 13) : svgIcon("plus", 13)}<span>${esc(txt)}</span>`;
        });
      });
      jqForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const edu = $("#jq-edu").value;
        const text = ($("#jq-text").value || "").trim();
        const sk = $$("#jq-skills .skill-toggle.active").map((b) => b.dataset.qualSkill);
        const p = new URLSearchParams({ qual: "1" });
        if (text) p.set("q", text);
        if (edu) p.set("edu", edu);
        if (sk.length) p.set("skills", sk.join(","));
        location.hash = "#/jobs?" + p.toString();
      });
    }

    // البحث الحر في يوتيوب داخل استوديو الكورسات
    const lcForm = $("#learn-custom-form");
    if (lcForm) {
      lcForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = ($("#learn-custom-input").value || "").trim();
        if (!q) { location.hash = "#/learn"; return; }
        location.hash = "#/learn?custom=" + encodeURIComponent(q);
      });
    }

    // تسجيل الدخول الحقيقي
    const loginForm = $("#auth-login-form");
    if (loginForm) {
      loginForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = $("button[type='submit']", loginForm);
        btn.disabled = true;
        try {
          await loginWithCredentials(
            $("#al-email").value,
            $("#al-pass").value,
            loginForm.dataset.next || "#/dashboard"
          );
        } catch (err) {
          btn.disabled = false;
          toast(err.message, "err");
        }
      });
    }

    // إنشاء حساب جديد حقيقي
    const regForm = $("#auth-register-form");
    if (regForm) {
      $$("input[name='reg_role']", regForm).forEach((r) => {
        r.addEventListener("change", () => {
          $$(".role-card", regForm).forEach((c) => c.classList.toggle("active", c.dataset.roleCard === r.value));
          const compLabel = $("#ar-company-field label");
          if (compLabel) {
            compLabel.textContent = r.value === "recruiter"
              ? "اسم الشركة أو الجهة (مطلوب لمسؤول التوظيف)"
              : "اسم الشركة أو الجهة (اختياري للباحث)";
          }
        });
      });
      $$("#ar-skills .skill-toggle").forEach((btn) => {
        btn.addEventListener("click", () => {
          btn.classList.toggle("active");
          const active = btn.classList.contains("active");
          const txt = btn.querySelector("span").textContent;
          btn.innerHTML = `${active ? svgIcon("check", 13) : svgIcon("plus", 13)}<span>${esc(txt)}</span>`;
        });
      });
      const pwdCheck = $("#ar-pwd");
      if (pwdCheck) {
        pwdCheck.addEventListener("change", () => {
          const wrap = $("#ar-pwd-needs-wrap");
          if (wrap) wrap.style.display = pwdCheck.checked ? "flex" : "none";
        });
      }
      regForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const role = $("input[name='reg_role']:checked", regForm).value;
        const skills = $$("#ar-skills .skill-toggle.active").map((b) => b.dataset.authSkill);
        const btn = $("button[type='submit']", regForm);
        btn.disabled = true;
        try {
          const res = await api("/api/auth/register", {
            method: "POST",
            skipAuth: true,
            body: {
              full_name: $("#ar-name").value.trim(),
              email: $("#ar-email").value.trim(),
              password: $("#ar-pass").value,
              role: role,
              phone: $("#ar-phone").value.trim(),
              city: $("#ar-city").value.trim() || "القاهرة",
              education_code: $("#ar-edu").value,
              experience_level: $("#ar-exp").value,
              company_name: $("#ar-company").value.trim(),
              skills: skills,
              is_student: $("#ar-student").checked,
              is_pwd: $("#ar-pwd").checked,
              pwd_needs: ($("#ar-pwd-needs") ? $("#ar-pwd-needs").value.trim() : ""),
            },
          });
          setAuthSession(res.token, res.user);
          await Promise.all([syncCourseProgressFromDb(), refreshNotifications(false)]);
          toast("تم إنشاء حسابك بنجاح! مرحبًا بك في RULE BRIDGE 4.1.", "ok");
          location.hash = role === "recruiter" ? "#/recruiter" : "#/dashboard";
        } catch (err) {
          btn.disabled = false;
          toast(err.message, "err");
        }
      });
    }

    // التحقق السريع من شهادة QR من صفحة تسجيل الدخول
    const authQrForm = $("#auth-qr-verify-form");
    if (authQrForm) {
      authQrForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const code = ($("#auth-qr-code-input").value || "").trim().toUpperCase();
        if (!code) { toast("أدخل رمز الشهادة أولًا (مثل RB-CERT-XXXXXX)", "err"); return; }
        location.hash = "#/verify/" + encodeURIComponent(code);
      });
    }

    // فلاتر المستخدمين في لوحة الإدارة (#/admin?tab=users)
    const adminUsersForm = $("#admin-users-filter-form");
    if (adminUsersForm) {
      adminUsersForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const p = new URLSearchParams({ tab: "users" });
        const qv = ($("#admin-u-q").value || "").trim();
        const rv = ($("#admin-u-role").value || "").trim();
        const sv = ($("#admin-u-status").value || "").trim();
        if (qv) p.set("q", qv);
        if (rv) p.set("role", rv);
        if (sv) p.set("status", sv);
        location.hash = "#/admin?" + p.toString();
      });
    }

    // فلاتر سجل الأنشطة في لوحة الإدارة (#/admin?tab=activity)
    const adminActForm = $("#admin-activity-filter-form");
    if (adminActForm) {
      adminActForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const p = new URLSearchParams({ tab: "activity" });
        const qv = ($("#admin-a-q").value || "").trim();
        const av = ($("#admin-a-action").value || "").trim();
        if (qv) p.set("aq", qv);
        if (av) p.set("action", av);
        location.hash = "#/admin?" + p.toString();
      });
    }

    // التحقق من شهادة QR
    const vForm = $("#verify-qr-form");
    if (vForm) {
      vForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const code = ($("#verify-code-input").value || "").trim().toUpperCase();
        if (!code) { toast("أدخل رمز الشهادة أولًا", "err"); return; }
        location.hash = "#/verify/" + encodeURIComponent(code);
      });
    }

    // تسليم الاختبار
    const exForm = $("#exam-submit-form");
    if (exForm) {
      $$(".exam-opt input", exForm).forEach((inp) => {
        inp.addEventListener("change", () => {
          const card = inp.closest(".exam-q-card");
          $$(".exam-opt", card).forEach((lbl) => lbl.classList.remove("selected"));
          inp.closest(".exam-opt").classList.add("selected");
        });
      });
      exForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const cid = exForm.dataset.careerId;
        const answers = {};
        $$(".exam-q-card", exForm).forEach((card) => {
          const qid = card.dataset.qid;
          const checked = $(`input[name="q_${qid}"]:checked`, card);
          if (checked) answers[qid] = Number(checked.value);
        });
        const btn = $("button[type='submit']", exForm);
        btn.disabled = true;
        try {
          const cert = await api(`/api/exams/${encodeURIComponent(cid)}/submit`, {
            method: "POST",
            body: {
              candidate_name: $("#exam-name").value.trim(),
              candidate_email: $("#exam-email").value.trim(),
              profile_id: state.profile ? state.profile.id : null,
              job_id: exForm.dataset.jobId || null,
              job_title: exForm.dataset.jobTitle || null,
              answers: answers,
              verify_origin: uiOrigin(),
            },
          });
          refreshNotifications(false);
          toast(cert.passed ? "مبروك! اجتزت الاختبار وصدر تقريرك ورمز الـ QR." : "تم تصحيح الاختبار — راجع التقرير والمهارات التي تحتاج مراجعة.", cert.passed ? "ok" : "");
          location.hash = "#/verify/" + encodeURIComponent(cert.cert_code);
        } catch (err) {
          btn.disabled = false;
          toast(err.message, "err");
        }
      });
    }

    // استوديو الـ CV التنفيذي
    const cvForm = $("#cv-builder-form");
    if (cvForm) {
      $("#cv-career").addEventListener("change", (e) => {
        const curLang = (state.activeCv && state.activeCv.language) || "en";
        const curTpl = (state.activeCv && state.activeCv.template) || "executive";
        location.hash = `#/cv?career=${encodeURIComponent(e.target.value)}&lang=${encodeURIComponent(curLang)}&tpl=${encodeURIComponent(curTpl)}`;
      });
      cvForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const gen = await api("/api/cv/generate", {
            method: "POST",
            body: collectCvPayload(false),
          });
          state.activeCv = gen;
          syncCvFormFromGenerated(gen);
          toast("تم تحديث السيرة الذاتية وحساب توافق ATS بنجاح!", "ok");
        } catch (err) {
          toast(err.message, "err");
        }
      });
    }

    // نشر وظيفة (مسؤول التوظيف)
    const rpForm = $("#recruiter-post-form");
    if (rpForm) {
      $("#rp-loc-preset").addEventListener("change", (e) => {
        const loc = EGYPT_LOCATIONS[Number(e.target.value)] || EGYPT_LOCATIONS[0];
        $("#rp-address").value = loc.label;
      });
      rpForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const loc = EGYPT_LOCATIONS[Number($("#rp-loc-preset").value)] || EGYPT_LOCATIONS[0];
        const reqSkills = ($("#rp-skills").value || "").split(/[،,]/).map((s) => s.trim()).filter(Boolean);
        try {
          const created = await api("/api/jobs", {
            method: "POST",
            body: {
              career_id: $("#rp-career").value,
              title: $("#rp-title").value.trim(),
              company_name: $("#rp-company").value.trim(),
              job_type: $("#rp-type").value,
              work_mode: $("#rp-mode").value,
              salary_range: $("#rp-salary").value.trim(),
              city: loc.city,
              address: $("#rp-address").value.trim() || loc.label,
              lat: loc.lat,
              lng: loc.lng,
              required_skills: reqSkills,
              description: $("#rp-desc").value.trim(),
              is_student_friendly: $("#rp-student").checked,
              is_remote: $("#rp-mode").value === "remote",
              is_pwd_friendly: $("#rp-pwd").checked,
              pwd_support_note: $("#rp-pwd-note").value.trim(),
              is_free_training: $("#rp-free").checked || $("#rp-type").value === "free_training",
              posted_by_profile_id: state.profile ? state.profile.id : null,
              posted_by_name: state.profile ? state.profile.full_name : "مسؤول توظيف",
            },
          });
          toast("تم نشر الفرصة بنجاح وظهرت الآن في قائمة الوظائف!", "ok");
          location.hash = "#/job/" + encodeURIComponent(created.id);
        } catch (err) {
          toast(err.message, "err");
        }
      });
    }

    // نماذج تحديث حالة المتقدم وموعد المقابلة والرسالة (مسؤول التوظيف)
    $$("form[data-recruiter-review-form]").forEach((form) => {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const appId = form.dataset.recruiterReviewForm;
        const fd = new FormData(form);
        const btn = $("button[type='submit']", form);
        btn.disabled = true;
        try {
          await api(`/api/job-applications/${encodeURIComponent(appId)}/status`, {
            method: "PATCH",
            body: {
              status: fd.get("status"),
              interview_date: String(fd.get("interview_date") || "").trim(),
              recruiter_feedback: String(fd.get("recruiter_feedback") || "").trim(),
            },
          });
          toast("تم تحديث حالة المتقدم وإرسال إشعار فوري إليه!", "ok");
          render();
        } catch (err) {
          btn.disabled = false;
          toast(err.message, "err");
        }
      });
    });

    // رفع الصورة الشخصية مع قص وضغط تلقائي 256x256 وحفظ فوري
    const avInp = $("#pf-avatar-input");
    if (avInp) {
      avInp.addEventListener("change", () => {
        const file = avInp.files && avInp.files[0];
        if (!file) return;
        if (!/^image\/(jpeg|jpg|png|webp)$/i.test(file.type)) {
          toast("يرجى اختيار صورة بصيغة JPG أو PNG أو WebP", "err");
          return;
        }
        const hint = $("#pf-avatar-hint");
        if (hint) hint.textContent = "جارٍ تجهيز وحفظ الصورة…";
        const reader = new FileReader();
        reader.onload = () => {
          const img = new Image();
          img.onload = async () => {
            try {
              const size = 256;
              const canvas = document.createElement("canvas");
              canvas.width = size;
              canvas.height = size;
              const ctx = canvas.getContext("2d");
              const minSide = Math.min(img.width, img.height);
              const sx = (img.width - minSide) / 2;
              const sy = (img.height - minSide) * 0.2;
              ctx.drawImage(img, sx, sy, minSide, minSide, 0, 0, size, size);
              const dataUrl = canvas.toDataURL("image/jpeg", 0.84);
              const updated = await api("/api/profiles/me/avatar", {
                method: "POST",
                body: { avatar_url: dataUrl },
              });
              updated.unread_notifications = state.unreadNotifications;
              state.profile = updated;
              renderHeader("profile");
              toast("تم رفع وحفظ صورتك الشخصية بنجاح!", "ok");
              render();
            } catch (err) {
              if (hint) hint.textContent = "تعذر رفع الصورة";
              toast(err.message, "err");
            }
          };
          img.onerror = () => toast("ملف الصورة غير صالح", "err");
          img.src = String(reader.result || "");
        };
        reader.readAsDataURL(file);
      });
    }

    // حفظ إعدادات الحساب
    const pfForm = $("#profile-save-form");
    if (pfForm) {
      $$("#pf-skills .skill-toggle").forEach((btn) => {
        btn.addEventListener("click", () => {
          btn.classList.toggle("active");
          const active = btn.classList.contains("active");
          const txt = btn.querySelector("span").textContent;
          btn.innerHTML = `${active ? svgIcon("check", 13) : svgIcon("plus", 13)}<span>${esc(txt)}</span>`;
        });
      });
      pfForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const skills = $$("#pf-skills .skill-toggle.active").map((b) => b.dataset.profSkill);
        try {
          const saved = await api("/api/profiles", {
            method: "POST",
            body: {
              profile_id: state.profile ? state.profile.id : null,
              role: state.profile ? state.profile.role : "job_seeker",
              full_name: $("#pf-name").value.trim(),
              email: $("#pf-email").value.trim(),
              phone: $("#pf-phone").value.trim(),
              city: $("#pf-city").value.trim(),
              education_code: $("#pf-edu").value,
              experience_level: $("#pf-exp").value,
              company_name: $("#pf-company").value.trim(),
              headline: $("#pf-headline").value.trim(),
              skills: skills,
              is_student: $("#pf-student").checked,
              is_pwd: $("#pf-pwd").checked,
              pwd_needs: $("#pf-pwd-needs").value.trim(),
              linkedin_url: $("#pf-linkedin").value.trim(),
              github_url: $("#pf-github").value.trim(),
            },
          });
          saved.unread_notifications = state.unreadNotifications;
          state.profile = saved;
          renderHeader("profile");
          toast("تم حفظ تعديلات ملفك المهني بنجاح!", "ok");
        } catch (err) {
          toast(err.message, "err");
        }
      });
    }
  }

  // ---------------------------------------------------------------- الأحداث العامة

  document.addEventListener("click", async (event) => {
    // إغلاق قائمة الإشعارات عند الضغط خارجها
    if (state.notifOpen && !event.target.closest("#header-notif-anchor")) {
      state.notifOpen = false;
      renderNotifBell();
      renderNotifPopover();
    }

    // إغلاق النافذة المنبثقة عند الضغط على الخلفية
    if (event.target.matches("[data-modal-backdrop]")) {
      $("#modal-root").innerHTML = "";
      return;
    }

    const target = event.target.closest("[data-action]");
    if (!target) return;
    const action = target.dataset.action;

    if (action === "reload") { render(); return; }
    if (action === "open-api-config") {
      $("#modal-root").innerHTML = `
        <div class="modal-back">
          <div class="modal">
            <h3>تغيير عنوان سيرفر الـ API</h3>
            <p class="small muted" style="margin:0 0 12px">العنوان الافتراضي هو http://127.0.0.1:8000 — يمكنك تغييره إذا شغّلت الخادم على منفذ مختلف.</p>
            <form id="api-cfg-form">
              <div class="field">
                <label for="api-cfg-input">عنوان الخادم (API URL)</label>
                <input id="api-cfg-input" dir="ltr" required value="${esc(API_BASE)}" placeholder="http://127.0.0.1:8000" />
              </div>
              <div style="display:flex;gap:8px;margin-top:14px;flex-wrap:wrap">
                <button class="btn" type="submit">حفظ وإعادة الاتصال</button>
                <button class="btn soft" type="button" data-action="reset-api-base">الافتراضي</button>
                <button class="btn ghost" type="button" data-action="close-modal">إلغاء</button>
              </div>
            </form>
          </div>
        </div>`;
      $("#api-cfg-form").addEventListener("submit", (e) => {
        e.preventDefault();
        const val = ($("#api-cfg-input").value || "").trim().replace(/\/+$/, "");
        if (!/^https?:\/\//i.test(val)) { toast("العنوان يجب أن يبدأ بـ http:// أو https://", "err"); return; }
        API_BASE = val;
        localStorage.setItem(API_KEY, val);
        $("#modal-root").innerHTML = "";
        boot();
      });
      return;
    }
    if (action === "reset-api-base") {
      localStorage.removeItem(API_KEY);
      API_BASE = defaultApiBase();
      $("#modal-root").innerHTML = "";
      boot();
      return;
    }
    if (action === "close-modal") { $("#modal-root").innerHTML = ""; return; }
    function applyDynamicPrintPageRule(orient) {
      let styleEl = $("#rb-dynamic-print-page");
      if (!styleEl) {
        styleEl = document.createElement("style");
        styleEl.id = "rb-dynamic-print-page";
        document.head.appendChild(styleEl);
      }
      if (orient === "landscape") {
        styleEl.textContent = "@media print { @page { size: A4 landscape; margin: 0; } }";
      } else if (orient === "portrait") {
        styleEl.textContent = "@media print { @page { size: A4 portrait; margin: 0; } }";
      } else if (orient === "id-cr80") {
        styleEl.textContent = "@media print { @page { size: 54mm 86mm; margin: 0; } }";
      } else {
        styleEl.textContent = "";
      }
    }

    function triggerIdCardPrint(mode) {
      document.body.classList.remove("print-cert-only", "print-id-cr80", "print-id-a4", "print-id-batch");
      if (mode === "cr80") {
        applyDynamicPrintPageRule("id-cr80");
        document.body.classList.add("print-id-cr80");
      } else if (mode === "batch") {
        applyDynamicPrintPageRule("portrait");
        document.body.classList.add("print-id-batch");
      } else {
        applyDynamicPrintPageRule("portrait");
        document.body.classList.add("print-id-a4");
      }
      const cleanup = () => {
        document.body.classList.remove("print-id-cr80", "print-id-a4", "print-id-batch");
        window.removeEventListener("afterprint", cleanup);
      };
      window.addEventListener("afterprint", cleanup);
      window.print();
      setTimeout(cleanup, 1800);
    }

    if (action === "print-id-card") {
      triggerIdCardPrint(target.dataset.mode === "a4" ? "a4" : "cr80");
      return;
    }

    if (action === "print-all-ids-a4") {
      triggerIdCardPrint("batch");
      return;
    }

    if (action === "admin-add-team") {
      openAdminTeamMemberModal(null);
      return;
    }

    if (action === "admin-edit-team") {
      const sl = target.dataset.slug;
      const member = sl && state.teamMembersCache ? state.teamMembersCache[sl] : null;
      openAdminTeamMemberModal(member);
      return;
    }

    if (action === "admin-edit-active-member") {
      openAdminTeamMemberModal(state.activeTeamMember || null);
      return;
    }

    if (action === "admin-delete-team") {
      const sl = target.dataset.slug;
      if (!sl) return;
      target.disabled = true;
      try {
        await api(`/api/admin/team/${encodeURIComponent(sl)}`, { method: "DELETE" });
        $("#modal-root").innerHTML = "";
        toast("تم حذف العضو من فريق العمل بنجاح", "ok");
        location.hash = "#/team";
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "cert-set-orient") {
      const nextOrient = target.dataset.orient === "portrait" ? "portrait" : "landscape";
      const dip = $("#cert-diploma-el");
      if (dip) {
        dip.classList.toggle("is-landscape", nextOrient === "landscape");
        dip.classList.toggle("is-portrait", nextOrient === "portrait");
        dip.dataset.orient = nextOrient;
      }
      $$('[data-action="cert-set-orient"]').forEach((b) =>
        b.classList.toggle("active", b.dataset.orient === nextOrient)
      );
      toast(nextOrient === "landscape" ? "تم ضبط الشهادة بالعرض (A4 Landscape)" : "تم ضبط الشهادة بالطول (A4 Portrait)", "ok");
      return;
    }

    if (action === "print-page") {
      document.body.classList.remove("print-cert-only");
      const dip = $("#cert-diploma-el");
      applyDynamicPrintPageRule(dip ? (dip.dataset.orient || "landscape") : "");
      window.print();
      return;
    }
    if (action === "print-cert-only") {
      const dip = $("#cert-diploma-el");
      const orient = dip ? (dip.dataset.orient || "landscape") : "landscape";
      applyDynamicPrintPageRule(orient);
      document.body.classList.add("print-cert-only");
      const cleanup = () => {
        document.body.classList.remove("print-cert-only");
        window.removeEventListener("afterprint", cleanup);
      };
      window.addEventListener("afterprint", cleanup);
      window.print();
      setTimeout(cleanup, 1500);
      return;
    }

    if (action === "remove-my-avatar") {
      target.disabled = true;
      try {
        const updated = await api("/api/profiles/me/avatar", {
          method: "POST",
          body: { avatar_url: "" },
        });
        updated.unread_notifications = state.unreadNotifications;
        state.profile = updated;
        renderHeader("profile");
        toast("تمت إزالة الصورة الشخصية بنجاح", "ok");
        render();
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "open-nova") {
      document.documentElement.classList.remove("sidebar-open");
      if (window.RuleBridgeNova && typeof window.RuleBridgeNova.open === "function") {
        window.RuleBridgeNova.open();
      } else {
        toast("جارٍ تحميل استوديو NOVA الصوتي…", "info");
      }
      return;
    }

    if (action === "toggle-sidebar") {
      document.documentElement.classList.toggle("sidebar-open");
      return;
    }

    if (action === "close-sidebar" || action === "close-sidebar-nav") {
      document.documentElement.classList.remove("sidebar-open");
      return;
    }

    if (action === "toggle-sidebar-collapse") {
      const next = document.documentElement.classList.toggle("sidebar-collapsed");
      try { localStorage.setItem(SIDEBAR_COLLAPSE_KEY, next ? "1" : "0"); } catch (e) {}
      return;
    }

    if (action === "toggle-theme") {
      toggleThemeMode();
      return;
    }

    if (action === "toggle-font") {
      const next = localStorage.getItem(A11Y_FONT_KEY) === "1" ? "0" : "1";
      localStorage.setItem(A11Y_FONT_KEY, next);
      applyA11y();
      toast(next === "1" ? "تم تكبير الخط للعرض على البروجكتور" : "تمت العودة للحجم الافتراضي", "ok");
      return;
    }

    if (action === "toggle-contrast") {
      const next = localStorage.getItem(A11Y_CONTRAST_KEY) === "1" ? "0" : "1";
      localStorage.setItem(A11Y_CONTRAST_KEY, next);
      applyA11y();
      return;
    }

    if (action === "toggle-notif") {
      state.notifOpen = !state.notifOpen;
      renderNotifBell();
      if (state.notifOpen) {
        renderNotifPopover();
        await refreshNotifications(true);
      } else {
        renderNotifPopover();
      }
      return;
    }

    if (action === "notif-nav") {
      state.notifOpen = false;
      renderNotifBell();
      renderNotifPopover();
      return;
    }

    if (action === "notif-read-all") {
      try {
        await api("/api/notifications/read-all", { method: "POST" });
        state.unreadNotifications = 0;
        state.notifications = (state.notifications || []).map((n) => Object.assign({}, n, { is_read: true }));
        renderNotifBell();
        renderNotifPopover();
        toast("تم تحديد جميع الإشعارات كمقروءة", "ok");
      } catch (err) {
        toast(err.message, "err");
      }
      return;
    }

    if (action === "demo-login") {
      const role = target.dataset.demoRole === "recruiter" ? "recruiter" : "job_seeker";
      const creds = role === "recruiter" ? DEMO_RECRUITER : DEMO_SEEKER;
      const next = target.dataset.next || (role === "recruiter" ? "#/dashboard" : "#/dashboard");
      target.disabled = true;
      try {
        await loginWithCredentials(creds.email, creds.password, next);
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "logout-auth") {
      try {
        if (state.token) await api("/api/auth/logout", { method: "POST" });
      } catch (e) {}
      clearAuthSession();
      toast("تم تسجيل الخروج بنجاح", "ok");
      const targetAfterLogout = state.authRequired ? "#/auth" : "#/dashboard";
      if (location.hash === targetAfterLogout) render();
      else location.hash = targetAfterLogout;
      return;
    }

    if (action === "toggle-save") {
      event.preventDefault();
      event.stopPropagation();
      if (!state.profile || !state.token) {
        toast("سجّل الدخول أولًا لحفظ الوظائف في مفضلتك", "err");
        location.hash = "#/auth?mode=login";
        return;
      }
      const jobId = target.dataset.jobId;
      target.disabled = true;
      try {
        const res = await api(`/api/saved-jobs/${encodeURIComponent(jobId)}`, { method: "POST" });
        const saved = Boolean(res.saved);
        $$(`[data-action="toggle-save"][data-job-id="${CSS.escape ? CSS.escape(jobId) : jobId}"]`).forEach((el) => {
          if (el.dataset.saveMode === "label") {
            el.className = "btn " + (saved ? "danger-soft" : "ghost") + " sm";
            el.innerHTML = `${svgIcon("heart", 15)}<span>${saved ? "محفوظة في المفضلة" : "حفظ في المفضلة"}</span>`;
          } else {
            el.classList.toggle("saved", saved);
            el.setAttribute("aria-label", saved ? "إزالة من المفضلة" : "حفظ في المفضلة");
            el.title = saved ? "محفوظة في المفضلة" : "حفظ في المفضلة";
          }
        });
        toast(saved ? "تم حفظ الوظيفة في مفضلتك" : "تمت إزالة الوظيفة من المفضلة", saved ? "ok" : "");
        if (parseHash().name === "dashboard") {
          render();
        }
      } catch (err) {
        toast(err.message, "err");
      } finally {
        target.disabled = false;
      }
      return;
    }

    if (action === "copy-text") {
      const txt = target.dataset.copy || "";
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(() => toast("تم النسخ بنجاح!", "ok")).catch(() => toast("تعذر النسخ", "err"));
      }
      return;
    }

    if (action === "scroll-to-courses") {
      const el = $("#job-courses-section");
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }

    if (action === "open-apply-modal") {
      openApplyModal(target.dataset.jobId, target.dataset.jobTitle);
      return;
    }

    if (action === "studio-select-skill") {
      const st = state.activeStudio;
      if (!st) return;
      const idx = Number(target.dataset.skillIdx);
      st.selectedSkillIdx = idx;
      st.selectedCourseIdx = 0;
      const mod = st.modules[idx];
      const doneSet = new Set(getDoneSkills(st.scopeId));
      $$("#studio-skill-stack .skill-step-btn").forEach((b, i) => b.classList.toggle("active", i === idx));
      const courses = st.liveCoursesByKey[mod.key] || mod.courses || [];
      $("#studio-player-stage").innerHTML = renderVideoStageInner(mod, courses[0], 0, doneSet.has(mod.key));
      return;
    }

    if (action === "studio-select-course") {
      const st = state.activeStudio;
      if (!st) return;
      const cidx = Number(target.dataset.courseIdx);
      st.selectedCourseIdx = cidx;
      const mod = st.modules[st.selectedSkillIdx];
      const courses = st.liveCoursesByKey[mod.key] || mod.courses || [];
      const doneSet = new Set(getDoneSkills(st.scopeId));
      $("#studio-player-stage").innerHTML = renderVideoStageInner(mod, courses[cidx], cidx, doneSet.has(mod.key));
      return;
    }

    if (action === "studio-toggle-done") {
      const st = state.activeStudio;
      if (!st) return;
      const sk = target.dataset.skillKey;
      let doneSet;
      if (state.profile && state.token) {
        target.disabled = true;
        try {
          const res = await api("/api/courses/progress/toggle", {
            method: "POST",
            body: { scope_id: st.scopeId, skill_key: sk },
          });
          state.courseProgressMap = res.progress || state.courseProgressMap;
          doneSet = new Set(res.completed_skills || []);
          toast(res.completed ? "تم حفظ إنجاز المهارة في حسابك!" : "تم إلغاء علامة الإنجاز", res.completed ? "ok" : "");
        } catch (err) {
          target.disabled = false;
          toast(err.message, "err");
          return;
        }
      } else {
        doneSet = toggleLocalDoneSkill(st.scopeId, sk);
      }

      const mod = st.modules[st.selectedSkillIdx];
      const courses = st.liveCoursesByKey[mod.key] || mod.courses || [];
      $("#studio-player-stage").innerHTML = renderVideoStageInner(mod, courses[st.selectedCourseIdx], st.selectedCourseIdx, doneSet.has(mod.key));

      $$("#studio-skill-stack .skill-step-btn").forEach((b, i) => {
        const m = st.modules[i];
        const isD = doneSet.has(m.key);
        b.classList.toggle("done", isD);
        const num = $(".skill-step-num", b);
        if (num) num.innerHTML = isD ? svgIcon("check", 14) : String(m.order);
      });
      const doneCount = st.modules.filter((m) => doneSet.has(m.key)).length;
      const pct = Math.round((doneCount / st.modules.length) * 100);
      const syncNote = state.profile ? "محفوظ تلقائيًا في حسابك" : "سجّل الدخول لحفظ تقدمك عبر كل الأجهزة";
      $("#studio-progress-txt").innerHTML = `تقدمك في خبرات الوظيفة: ${doneCount} من ${st.modules.length} مهارات <span class="muted" style="font-weight:600">(${syncNote})</span>`;
      $("#studio-progress-pct").textContent = pct + "%";
      const bar = $("#studio-progress-bar");
      bar.style.width = pct + "%";
      bar.classList.toggle("ok", pct === 100);
      return;
    }

    if (action === "studio-live-youtube") {
      const st = state.activeStudio;
      if (!st) return;
      const q = target.dataset.query || "";
      const sk = target.dataset.skillKey || "";
      target.disabled = true;
      toast("جارٍ جلب أقوى شروحات يوتيوب لهذه الخبرة…");
      try {
        const res = await api("/api/courses/live?q=" + encodeURIComponent(q) + "&limit=5");
        if (res.courses && res.courses.length) {
          st.liveCoursesByKey[sk] = res.courses;
          st.selectedCourseIdx = 0;
          const mod = st.modules[st.selectedSkillIdx];
          const doneSet = new Set(getDoneSkills(st.scopeId));
          $("#studio-player-stage").innerHTML = renderVideoStageInner(mod, res.courses[0], 0, doneSet.has(mod.key));
          toast("تم تحديث المشغّل بأحدث وأقوى شروحات يوتيوب!", "ok");
        } else {
          toast("لم نجد فيديوهات إضافية حاليًا.", "err");
        }
      } catch (err) {
        toast(err.message, "err");
      } finally {
        target.disabled = false;
      }
      return;
    }

    if (action === "cv-set-lang") {
      const nextLang = target.dataset.lang === "ar" ? "ar" : "en";
      const curCareer = ($("#cv-career") && $("#cv-career").value) || (state.activeCv && state.activeCv.target_career_id) || "frontend";
      const curTpl = (state.activeCv && state.activeCv.template) || "basic_ats";
      const curRole = ($("#cv-custom-role") && $("#cv-custom-role").value.trim()) || "";
      location.hash = `#/cv?career=${encodeURIComponent(curCareer)}&lang=${encodeURIComponent(nextLang)}&tpl=${encodeURIComponent(curTpl)}${curRole ? "&role=" + encodeURIComponent(curRole) : ""}`;
      return;
    }

    if (action === "cv-set-tpl") {
      const nextTpl = target.dataset.tpl || "basic_ats";
      if (state.activeCv) {
        state.activeCv.template = nextTpl;
        $$('[data-action="cv-set-tpl"]').forEach((b) => b.classList.toggle("active", b.dataset.tpl === nextTpl));
        const prev = $("#cv-preview-root");
        if (prev) prev.innerHTML = renderCvPaperHtml(state.activeCv);
        toast(nextTpl === "basic_ats" ? "تم التبديل لقالب Basic ATS النصي الخالص!" : "تم تبديل قالب السيرة الذاتية فورًا!", "ok");
      }
      return;
    }

    if (action === "cv-ai-enhance") {
      const btn = $("#btn-cv-ai-enhance");
      if (btn) {
        btn.disabled = true;
        btn.innerHTML = `${svgIcon("sparkles", 16)} جارٍ الصياغة الاحترافية عبر Gemini AI…`;
      }
      startProgressSequence([
        { title: "جاري صياغة السيرة الذاتية عبر Gemini AI…", sub: "تحسين الملخص التنفيذي والمشاريع وفق معايير ATS", pct: 40 },
        { title: "جاري دمج نتائج الاختبارات والشهادات…", sub: "تجهيز المعاينة النهائية للطباعة", pct: 85 },
      ]);
      try {
        const gen = await api("/api/cv/generate", {
          method: "POST",
          body: collectCvPayload(true),
        });
        state.activeCv = gen;
        syncCvFormFromGenerated(gen);
        hideProgressPopout("تم تحسين السيرة الذاتية بنجاح!");
        toast(
          gen.ai_enhanced
            ? "تمت إعادة صياغة السيرة الذاتية باحترافية ATS عبر Gemini AI!"
            : "تم تحديث السيرة الذاتية بأفضل صياغة تنفيذية جاهزة للطباعة!",
          "ok"
        );
      } catch (err) {
        hideProgressPopout();
        toast(err.message, "err");
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.innerHTML = `${svgIcon("sparkles", 16)} صياغة وتحسين احترافي بالذكاء الاصطناعي (Gemini AI)`;
        }
      }
      return;
    }

    // ---- أحداث RULE BRIDGE v5.0 (الواجهة الموجهة، البحث الحي، Playlist الكورس، الاختبار الذكي) ----

    if (action === "close-modal-nav") {
      $("#modal-root").innerHTML = "";
      return;
    }

    if (action === "set-seeker-intent") {
      const nextIntent = target.dataset.intent || "jobs";
      state.ws.seekerIntent = nextIntent;
      saveWorkspaceState();
      refreshSeekerStage();
      return;
    }

    if (action === "set-recruiter-intent") {
      const nextIntent = target.dataset.intent || "applicants";
      state.ws.recruiterIntent = nextIntent;
      saveWorkspaceState();
      refreshRecruiterStage();
      return;
    }

    if (action === "clear-live-search") {
      state.ws.lastJobQuery = "";
      state.ws.lastLiveSearch = null;
      state.ws.liveJobsIndex = {};
      saveWorkspaceState();
      refreshSeekerStage();
      return;
    }

    if (action === "pick-alt-job-query") {
      const q = (target.dataset.query || "").trim();
      if (q) {
        const inp = $("#live-job-query-input");
        if (inp) inp.value = q;
        runLiveVerifiedJobSearch(q, state.ws.lastRemoteOnly);
      }
      return;
    }

    if (action === "live-direct-apply") {
      const jid = target.dataset.jobId;
      const job = (state.ws.liveJobsIndex && state.ws.liveJobsIndex[jid])
        || ((state.ws.lastLiveSearch && state.ws.lastLiveSearch.jobs) || []).find((x) => x.id === jid);
      if (job) openDirectApplyHelperModal(job);
      return;
    }

    if (action === "live-start-ai-exam") {
      const jid = target.dataset.jobId;
      const job = (state.ws.liveJobsIndex && state.ws.liveJobsIndex[jid])
        || ((state.ws.lastLiveSearch && state.ws.lastLiveSearch.jobs) || []).find((x) => x.id === jid);
      if (job) {
        launchAiGeneratedExam({
          jobTitle: job.title,
          companyName: job.company_name || "",
          requiredSkills: job.skills || [],
        });
      }
      return;
    }

    if (action === "live-open-ai-course") {
      const jid = target.dataset.jobId;
      const job = (state.ws.liveJobsIndex && state.ws.liveJobsIndex[jid])
        || ((state.ws.lastLiveSearch && state.ws.lastLiveSearch.jobs) || []).find((x) => x.id === jid);
      if (job) {
        runAiCourseRoadmap(job.title, job.skills || [], state.ws.lastCourseLevel);
      }
      return;
    }

    if (action === "launch-ai-course-for-query") {
      const q = (target.dataset.query || "").trim();
      if (q) runAiCourseRoadmap(q, [], state.ws.lastCourseLevel);
      return;
    }

    if (action === "launch-live-from-jobs") {
      const q = (target.dataset.query || "").trim();
      if (q) {
        state.ws.seekerIntent = "jobs";
        state.ws.lastJobQuery = q;
        saveWorkspaceState();
        location.hash = "#/dashboard";
        setTimeout(() => runLiveVerifiedJobSearch(q, false), 60);
      }
      return;
    }

    if (action === "launch-ai-exam-for-query") {
      const q = (target.dataset.query || "").trim();
      if (q) launchAiGeneratedExam({ jobTitle: q });
      return;
    }

    if (action === "launch-ai-exam-from-course") {
      const pl = state.ws.lastCoursePlaylist;
      if (!pl) return;
      const modTitles = (pl.modules || []).map((m) => m.title_ar || m.title_en).filter(Boolean);
      launchAiGeneratedExam({
        jobTitle: pl.role_title_ar || pl.job_title,
        courseModules: modTitles,
      });
      return;
    }

    if (action === "ai-pl-select-mod") {
      state.ws.activeCourseModIdx = Number(target.dataset.modIdx || 0);
      state.ws.activeCourseVidIdx = 0;
      saveWorkspaceState();
      refreshSeekerStage();
      return;
    }

    if (action === "ai-pl-select-vid") {
      state.ws.activeCourseVidIdx = Number(target.dataset.vidIdx || 0);
      saveWorkspaceState();
      refreshSeekerStage();
      return;
    }

    if (action === "ai-pl-step") {
      const pl = state.ws.lastCoursePlaylist;
      if (!pl || !(pl.modules || []).length) return;
      const dir = Number(target.dataset.dir || 1);
      const next = Math.max(0, Math.min(pl.modules.length - 1, Number(state.ws.activeCourseModIdx || 0) + dir));
      state.ws.activeCourseModIdx = next;
      state.ws.activeCourseVidIdx = 0;
      saveWorkspaceState();
      refreshSeekerStage();
      return;
    }

    if (action === "ai-pl-toggle-done") {
      const pl = state.ws.lastCoursePlaylist;
      const sk = target.dataset.skillKey;
      if (!pl || !sk) return;
      if (state.profile && state.token) {
        target.disabled = true;
        try {
          const res = await api("/api/courses/progress/toggle", {
            method: "POST",
            body: { scope_id: pl.playlist_id, skill_key: sk },
          });
          state.courseProgressMap = res.progress || state.courseProgressMap;
          toast(res.completed ? "تم حفظ إنجاز المرحلة في حسابك!" : "تم إلغاء علامة الإنجاز", res.completed ? "ok" : "");
        } catch (err) {
          toast(err.message, "err");
        } finally {
          target.disabled = false;
        }
      } else {
        toggleLocalDoneSkill(pl.playlist_id, sk);
      }
      refreshSeekerStage();
      return;
    }

    if (action === "cv-add-kw") {
      const kw = target.dataset.kw || "";
      const inp = $("#cv-skills");
      if (inp && kw) {
        const cur = inp.value.trim();
        if (!cur.toLowerCase().includes(kw.toLowerCase())) {
          inp.value = cur ? cur + ", " + kw : kw;
          toast("تمت إضافة «" + kw + "» — اضغط تحديث المعاينة!", "ok");
        }
      }
      return;
    }

    if (action === "recruiter-edit-job") {
      const job = state.recruiterJobsCache[target.dataset.jobId];
      if (job) openEditJobModal(job);
      return;
    }

    if (action === "recruiter-toggle-active") {
      const jobId = target.dataset.jobId;
      const currentlyActive = target.dataset.active === "1";
      target.disabled = true;
      try {
        if (currentlyActive) {
          await api(`/api/jobs/${encodeURIComponent(jobId)}`, { method: "DELETE" });
          toast("تم إغلاق الوظيفة بنجاح", "ok");
        } else {
          await api(`/api/jobs/${encodeURIComponent(jobId)}`, {
            method: "PATCH",
            body: { is_active: true },
          });
          toast("تمت إعادة فتح الوظيفة بنجاح", "ok");
        }
        render();
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "recruiter-quick-status") {
      const appId = target.dataset.appId;
      const status = target.dataset.status;
      const parentForm = target.closest("form[data-recruiter-review-form]");
      const payload = { status: status };
      if (parentForm) {
        const dt = $("input[name='interview_date']", parentForm);
        const fb = $("input[name='recruiter_feedback']", parentForm);
        if (dt && dt.value.trim()) payload.interview_date = dt.value.trim();
        if (fb && fb.value.trim()) payload.recruiter_feedback = fb.value.trim();
      }
      target.disabled = true;
      try {
        await api(`/api/job-applications/${encodeURIComponent(appId)}/status`, {
          method: "PATCH",
          body: payload,
        });
        toast("تم تحديث حالة المتقدم وإرسال إشعار إليه!", "ok");
        render();
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "copy-smart-docs") {
      if (state.activeSmartGuide && state.activeSmartGuide.guide) {
        const sg = state.activeSmartGuide.guide;
        const checked = getDocCheckedSet(state.activeSmartGuide.scopeKey);
        copyTextToClipboard(
          buildDocsChecklistCopyText(sg.title, sg.required_documents, checked),
          "تم نسخ قائمة الأوراق المطلوبة!"
        );
      }
      return;
    }

    if (action === "copy-service-docs") {
      if (state.activeServiceDetail) {
        const svc = state.activeServiceDetail;
        const checked = getDocCheckedSet(svc.rule_id);
        copyTextToClipboard(
          buildDocsChecklistCopyText(svc.title, svc.required_documents, checked),
          "تم نسخ قائمة أوراق الخدمة!"
        );
      }
      return;
    }

    if (action === "service-check-all") {
      if (!state.activeServiceDetail) return;
      const svc = state.activeServiceDetail;
      const mode = target.dataset.mode;
      const next = mode === "all" ? new Set((svc.required_documents || []).map((d) => d.key)) : new Set();
      saveDocCheckedSet(svc.rule_id, next);
      const root = $("#service-checklist-root");
      if (root) root.innerHTML = renderServiceChecklistInner(svc);
      return;
    }

    if (action === "verify-rule-source") {
      const ruleId = target.dataset.ruleId;
      const out = $("#service-verify-result");
      if (!ruleId || !out) return;
      target.disabled = true;
      out.innerHTML = '<div class="verify-result-box"><div class="loading" style="padding:12px"><div class="spinner"></div>جارٍ التحقق الحي من المصدر الرسمي عبر Python…</div></div>';
      try {
        const res = await api(`/api/rules/${encodeURIComponent(ruleId)}/verify-source`);
        const boxCls = res.trust_level === "official_verified" ? "ok" : (res.reachable ? "warn" : "err");
        out.innerHTML = `
          <div class="verify-result-box ${boxCls}">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:8px">
              <b style="font-size:0.93rem;display:inline-flex;align-items:center;gap:6px">
                ${svgIcon(res.reachable ? "shield-check" : "alert-triangle", 17)} ${esc(res.trust_label)}
              </b>
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                ${res.http_status ? `<span class="chip ${res.reachable ? "ok" : "danger"}" dir="ltr">HTTP ${esc(res.http_status)}</span>` : ""}
                ${res.authority && res.authority.name ? `<span class="chip teal">${esc(res.authority.name)}</span>` : ""}
                ${res.content_hash ? `<span class="chip" dir="ltr">SHA: ${esc(res.content_hash)}</span>` : ""}
              </div>
            </div>
            <div class="small muted" style="display:grid;gap:4px">
              ${res.page_title ? `<div><b>عنوان الصفحة الرسمية:</b> ${esc(res.page_title)}</div>` : ""}
              ${res.final_url ? `<div><b>الرابط المفحوص:</b> <span dir="ltr">${esc(res.final_url)}</span></div>` : ""}
              ${res.ssl_note ? `<div><b>ملاحظة الاتصال:</b> ${esc(res.ssl_note)}</div>` : ""}
              <div><b>وقت الفحص الحي:</b> ${fmtDateTime(res.checked_at)}</div>
            </div>
          </div>`;
        toast("تم إتمام التحقق الحي من المصدر الرسمي!", res.reachable ? "ok" : "");
      } catch (err) {
        out.innerHTML = `<div class="verify-result-box err"><b>تعذر إتمام التحقق الحي:</b> ${esc(err.message)}</div>`;
        toast(err.message, "err");
      } finally {
        target.disabled = false;
      }
      return;
    }

    if (action === "hr-ob-update") {
      const taskId = target.dataset.taskId;
      const appId = target.dataset.appId;
      const nextStatus = target.dataset.nextStatus;
      target.disabled = true;
      try {
        const res = await api(`/api/onboarding/${encodeURIComponent(taskId)}`, {
          method: "PATCH",
          body: { status: nextStatus },
        });
        const panel = $("#hr-ob-" + appId);
        if (panel && res.checklist) {
          panel.outerHTML = renderOnboardingChecklistHtml(res.checklist, "hr");
        }
        toast(nextStatus === "verified_by_hr" ? "تم اعتماد استلام المستند وإشعار المرشح!" : "تمت إعادة المستند إلى قيد التجهيز", "ok");
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "init-onboarding") {
      const appId = target.dataset.appId;
      target.disabled = true;
      try {
        const checklist = await api(`/api/job-applications/${encodeURIComponent(appId)}/onboarding/init`, {
          method: "POST",
        });
        const wrap = $("#hr-ob-init-wrap-" + appId);
        if (wrap) {
          wrap.outerHTML = renderOnboardingChecklistHtml(checklist, "hr");
        }
        toast("تم تفعيل قائمة مسوغات التعيين الـ 8 للمرشح بنجاح!", "ok");
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "export-candidates-csv") {
      const jobId = target.dataset.jobId || "";
      const qs = new URLSearchParams();
      if (jobId) qs.set("job_id", jobId);
      if (state.token) qs.set("token", state.token);
      const url = `${API_BASE}/api/recruiter/export-csv?${qs.toString()}`;
      target.disabled = true;
      try {
        const resp = await fetch(url, {
          headers: state.token ? { Authorization: "Bearer " + state.token } : {},
        });
        if (!resp.ok) throw new Error("تعذر تصدير ملف المرشحين (" + resp.status + ")");
        const blob = await resp.blob();
        const dlUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = dlUrl;
        link.download = "candidates.csv";
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(dlUrl), 1500);
        toast("تم تصدير ملف candidates.csv بنجاح وجاهز للفتح في Excel!", "ok");
      } catch (err) {
        toast(err.message, "err");
      } finally {
        target.disabled = false;
      }
      return;
    }

    if (action === "open-custom-questions") {
      const jobId = target.dataset.jobId;
      if (jobId) openCustomQuestionsModal(jobId);
      return;
    }

    if (action === "delete-custom-question") {
      const jobId = target.dataset.jobId;
      const qId = target.dataset.qId;
      target.disabled = true;
      try {
        await api(`/api/jobs/${encodeURIComponent(jobId)}/custom-questions/${encodeURIComponent(qId)}`, {
          method: "DELETE",
        });
        toast("تم حذف السؤال المخصص بنجاح", "ok");
        await refreshCustomQuestionsInModal(jobId);
        render();
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "admin-refresh") {
      render();
      return;
    }

    if (action === "admin-open-create-user") {
      openAdminCreateUserModal();
      return;
    }

    if (action === "admin-view-activity") {
      const uid = target.dataset.userId;
      if (uid) openAdminUserActivityModal(uid);
      return;
    }

    if (action === "toggle-pass-vis") {
      const tid = target.dataset.targetId;
      const inp = tid ? $("#" + tid) : null;
      if (!inp) return;
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      target.innerHTML = svgIcon(show ? "eye-off" : "eye", 16);
      target.setAttribute("aria-label", show ? "إخفاء كلمة المرور" : "إظهار كلمة المرور");
      return;
    }

    if (action === "admin-reset-password") {
      const uid = target.dataset.userId;
      if (uid) openAdminResetPasswordModal(uid, target.dataset.userName || "", target.dataset.userEmail || "");
      return;
    }

    if (action === "admin-save-role") {
      const uid = target.dataset.userId;
      const sel = $(`select[data-admin-role-select="${uid}"]`);
      if (!uid || !sel) return;
      target.disabled = true;
      try {
        await api(`/api/admin/users/${encodeURIComponent(uid)}`, {
          method: "PATCH",
          body: { role: sel.value },
        });
        toast("تم تحديث صلاحية الحساب بنجاح!", "ok");
        render();
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "admin-toggle-active") {
      const uid = target.dataset.userId;
      const currentlyActive = target.dataset.active === "1";
      if (!uid) return;
      target.disabled = true;
      try {
        await api(`/api/admin/users/${encodeURIComponent(uid)}`, {
          method: "PATCH",
          body: { is_active: !currentlyActive },
        });
        toast(currentlyActive ? "تم إيقاف الحساب وإلغاء جميع جلساته فورًا" : "تمت إعادة تفعيل الحساب بنجاح!", "ok");
        render();
      } catch (err) {
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }

    if (action === "admin-export-users-csv") {
      const qs = new URLSearchParams();
      if (state.token) qs.set("token", state.token);
      const url = `${API_BASE}/api/admin/export-users-csv?${qs.toString()}`;
      target.disabled = true;
      try {
        const resp = await fetch(url, {
          headers: state.token ? { Authorization: "Bearer " + state.token } : {},
        });
        if (!resp.ok) throw new Error("تعذر تصدير قائمة المستخدمين (" + resp.status + ")");
        const blob = await resp.blob();
        const dlUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = dlUrl;
        link.download = "rule-bridge-users.csv";
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(dlUrl), 1500);
        toast("تم تصدير ملف rule-bridge-users.csv بنجاح!", "ok");
      } catch (err) {
        toast(err.message, "err");
      } finally {
        target.disabled = false;
      }
      return;
    }

    if (action === "open-ai-settings") {
      openAiSettingsModal();
      return;
    }

    if (action === "ai-set-mode") {
      const m = target.dataset.mode || "auto";
      state.aiMode = m;
      $$(".ai-mode-pill").forEach((el) => el.classList.toggle("active", el.dataset.mode === m));
      return;
    }

    if (action === "ai-starter" || action === "ai-ask-followup") {
      const q = (target.dataset.q || "").trim();
      if (q) sendAiChatMessage(q);
      return;
    }

    if (action === "ai-clear-chat") {
      state.aiChat = [];
      saveAiChatHistory();
      const thread = $("#ai-chat-thread");
      if (thread) thread.innerHTML = renderAiChatThreadHtml();
      toast("تم مسح المحادثة وبدء جلسة جديدة", "ok");
      return;
    }

    if (action === "copy-ai-docs") {
      const sk = target.dataset.scopeKey || "";
      const entry = state.aiCardsCache[sk];
      if (entry && entry.docs) {
        const checked = getDocCheckedSet(sk);
        copyTextToClipboard(
          buildDocsChecklistCopyText(entry.title, entry.docs, checked),
          "تم نسخ قائمة الأوراق المطلوبة!"
        );
      }
      return;
    }
  });

  // أحداث صناديق الاختيار التفاعلية (قوائم الأوراق الرسمية + التحليل الذكي + مسوغات التعيين للباحث)
  document.addEventListener("change", async (event) => {
    const target = event.target;
    if (!target || !target.dataset) return;
    const action = target.dataset.action;

    if (action === "toggle-ai-doc") {
      const scopeKey = target.dataset.scopeKey;
      const docKey = target.dataset.docKey;
      if (!scopeKey || !docKey) return;
      const set = getDocCheckedSet(scopeKey);
      if (target.checked) set.add(docKey);
      else set.delete(docKey);
      saveDocCheckedSet(scopeKey, set);
      $$("[data-ai-checklist-root]").forEach((el) => {
        if (el.dataset.aiChecklistRoot === scopeKey) {
          el.innerHTML = renderAiChecklistInner(scopeKey);
        }
      });
      return;
    }

    if (action === "toggle-smart-doc") {
      if (!state.activeSmartGuide) return;
      const scopeKey = target.dataset.scopeKey;
      const docKey = target.dataset.docKey;
      const set = getDocCheckedSet(scopeKey);
      if (target.checked) set.add(docKey);
      else set.delete(docKey);
      saveDocCheckedSet(scopeKey, set);
      const root = $("#smart-guide-checklist-root");
      if (root) root.innerHTML = renderSmartGuideChecklistInner(state.activeSmartGuide.guide, scopeKey);
      return;
    }

    if (action === "toggle-service-doc") {
      if (!state.activeServiceDetail) return;
      const ruleId = target.dataset.ruleId;
      const docKey = target.dataset.docKey;
      const set = getDocCheckedSet(ruleId);
      if (target.checked) set.add(docKey);
      else set.delete(docKey);
      saveDocCheckedSet(ruleId, set);
      const root = $("#service-checklist-root");
      if (root) root.innerHTML = renderServiceChecklistInner(state.activeServiceDetail);
      return;
    }

    if (action === "seeker-ob-toggle") {
      const taskId = target.dataset.taskId;
      const appId = target.dataset.appId;
      const nextStatus = target.checked ? "ready" : "pending";
      target.disabled = true;
      try {
        const res = await api(`/api/onboarding/${encodeURIComponent(taskId)}`, {
          method: "PATCH",
          body: { status: nextStatus },
        });
        const panel = $("#seeker-ob-" + appId);
        if (panel && res.checklist) {
          panel.outerHTML = renderOnboardingChecklistHtml(res.checklist, "seeker");
        }
        toast(nextStatus === "ready" ? "تم تحديث المستند كجاهز وإشعار مسؤول التوظيف!" : "تمت إعادة المستند إلى قيد التجهيز", nextStatus === "ready" ? "ok" : "");
      } catch (err) {
        target.checked = !target.checked;
        target.disabled = false;
        toast(err.message, "err");
      }
      return;
    }
  });

  // تنبيه فوري عند الكتابة بالعربية أو بمسافات غير مقصودة داخل حقول كلمة المرور
  document.addEventListener("input", (event) => {
    const inp = event.target;
    if (!inp || !inp.dataset || inp.dataset.passWatch !== "1" || !inp.id) return;
    const warn = $(`[data-pass-warn="${inp.id}"]`);
    if (!warn) return;
    const val = inp.value || "";
    const hasArabic = /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]/.test(val);
    const hasEdgeSpace = val.length > 0 && (val !== val.trim());
    if (hasArabic) {
      warn.hidden = false;
      warn.textContent = "تنبيه: لوحة المفاتيح بالعربية حاليًا — تأكد من التحويل للإنجليزية (Alt+Shift) أو اضغط أيقونة العين لرؤية ما تكتبه.";
    } else if (hasEdgeSpace) {
      warn.hidden = false;
      warn.textContent = "تنبيه: توجد مسافة في بداية أو نهاية كلمة المرور — تأكد منها قبل الحفظ أو الدخول.";
    } else {
      warn.hidden = true;
      warn.textContent = "";
    }
  });

  // ---------------------------------------------------------------- الإقلاع السريع (Instant Paint Boot)

  async function boot() {
    applyA11y();
    state.aiChat = loadAiChatHistory();
    renderAiFooterStatus();
    updateAiFab(parseHash().name);

    // تهيئة NOVA فورًا قبل أي طلب شبكي بحيث يكون جاهزًا لحظيًا
    if (window.RuleBridgeNova && typeof window.RuleBridgeNova.init === "function") {
      window.RuleBridgeNova.init({
        getProfile: () => state.profile,
        api: api,
        apiBase: () => API_BASE,
        getToken: () => state.token,
        toast: toast,
        toggleTheme: toggleThemeMode,
        navigateAction: (act) => {
          if (!act || !act.type) return;
          if (act.type === "open_course") {
            state.ws.seekerIntent = "courses";
            saveWorkspaceState();
            location.hash = "#/dashboard";
            setTimeout(() => runAiCourseRoadmap(act.job_title || "Frontend Developer", [], "beginner"), 120);
          } else if (act.type === "open_exam") {
            launchAiGeneratedExam({ jobTitle: act.job_title || "Frontend Developer" });
          } else if (act.type === "open_cv") {
            location.hash = "#/cv";
          } else if (act.type === "open_docs") {
            location.hash = act.query ? `#/docs?q=${encodeURIComponent(act.query)}` : "#/docs";
          } else if (act.type === "open_verify" && act.cert_code) {
            location.hash = `#/verify/${encodeURIComponent(act.cert_code)}`;
          } else if (act.type === "open_team") {
            location.hash = "#/team";
          } else if (act.type === "open_auth") {
            location.hash = "#/auth";
          } else if (act.type === "open_dashboard" || act.type === "application_created") {
            if (typeof invalidateSwr === "function") invalidateSwr("/api/dashboard");
            state.ws.showFullDashboard = true;
            saveWorkspaceState();
            location.hash = "#/dashboard";
            render();
          }
        },
      });
    }

    // 1) استعادة فورية لنسخة ملف المستخدم من الكاش (Instant Paint < 50ms بدون انتظار الخادم!)
    let paintedFromCache = false;
    if (state.token) {
      try {
        const cachedRaw = localStorage.getItem(PROFILE_CACHE_KEY);
        if (cachedRaw) {
          const parsed = JSON.parse(cachedRaw);
          if (parsed && parsed.id) {
            state.profile = parsed;
            state.unreadNotifications = Number(parsed.unread_notifications || 0);
            paintedFromCache = true;
          }
        }
      } catch (e) {}
    }

    // رسم الواجهة فورًا لو كان زائرًا أو له كاش محفوظ (بدل انتظار 3 طلبات متسلسلة!)
    if (!state.token || paintedFromCache) {
      render();
    }

    // 2) تشغيل فحص الخادم + حالة الـ AI + تحديث ملف المستخدم بالتوازي في الخلفية
    const healthMetaPromise = Promise.all([
      api("/api/health", { skipAuth: true }),
      api("/api/meta", { skipAuth: true }).catch(() => null),
    ]).then(([h, m]) => {
      if (m && typeof m.auth_required === "boolean") {
        state.authRequired = m.auth_required;
      }
      const ver = h && h.version ? " v" + h.version : "";
      const apiEl = $("#api-status");
      if (apiEl) {
        apiEl.innerHTML = `<span class="status-dot"></span><span>متصل بالخادم (${esc(API_BASE)}${esc(ver)})</span> · <button type="button" class="btn xs ghost" data-action="open-api-config">تغيير</button>`;
      }
    }).catch(() => {
      const apiEl = $("#api-status");
      if (apiEl) {
        apiEl.innerHTML = `<span class="status-dot err"></span><span>الخادم غير متصل (${esc(API_BASE)})</span> · <button type="button" class="btn xs soft" data-action="open-api-config">تغيير</button>`;
      }
    });

    fetchAiStatus(true);

    if (state.token) {
      try {
        const me = await api("/api/auth/me");
        state.profile = me;
        state.unreadNotifications = Number(me.unread_notifications || 0);
        try { localStorage.setItem(PROFILE_CACHE_KEY, JSON.stringify(me)); } catch (e) {}
        renderHeader(activeTabFor(parseHash().name));
        if (!paintedFromCache) {
          render();
        }
        // تحديث تقدم الكورسات في الخلفية بدون حجب الرسم الأولي
        syncCourseProgressFromDb().catch(() => {});
      } catch (e) {
        clearAuthSession();
        render();
      }
    }

    await healthMetaPromise;
  }

  window.addEventListener("hashchange", render);

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("sw.js").catch(() => {});
    });
  }

  boot();
})();
