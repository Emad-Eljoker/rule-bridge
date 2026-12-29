"""
محرك الذكاء الاصطناعي الهجين والـ RAG المصري الحي لمنصة RULE BRIDGE 4.1.

بنية ذكاء من 3 مستويات متكاملة:
  1) Gemini Interactions REST API (POST https://generativelanguage.googleapis.com/v1/interactions)
     بموديل gemini-helium الافتراضي، مخرجات JSON منظمة (response_format)، وتوثيق بحث جوجل
     الاختياري (google_search grounding) بدون أي معاملات قديمة أو موديلات منتهية.
  2) مزودون متوافقون مع OpenAI (Groq / OpenAI / OpenRouter / DeepSeek / Together) مع حماية SSRF
     صارمة، أو Ollama المحلي على 127.0.0.1 / localhost.
  3) محرك مصري ذكي مدمج (Deep Egyptian RAG Brain) يعمل بكفاءة عالية حتى بدون أي مفتاح API
     اعتمادًا على 25+ دليلًا رسميًا تفصيليًا وقاعدة بيانات SQLite الحية (القواعد، الوظائف،
     التدريبات المجانية، المسارات المهنية، الشركات الموثّقة، وملف المستخدم المسجّل).

ضوابط الأمان والالتزام:
  - لا يتم إرجاع أي مفتاح API خام في أي استجابة (معاينة مقنّعة فقط).
  - حماية صارمة ضد SSRF وضد الروابط الوهمية (example.com / example.edu).
  - لا يُصدر النظام قرارات أهلية رسمية — كل الإجابات استرشادية مع تنبيه شفاف.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import socket
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Set, Tuple
from urllib.parse import quote_plus, urlparse

import httpx
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

try:
    from dotenv import load_dotenv as _load_dotenv
except ImportError:
    _load_dotenv = None

from ..constants import DOMAIN_LABELS
from ..models import CompanyProfile, ExamAttempt, JobApplication, JobPosting, OnboardingTask, UserProfile
from .smart_search import (
    CONCEPT_GROUPS,
    SMART_BLUEPRINTS,
    detect_intents,
    extract_keywords,
    normalize_ar,
)
from .sources import OFFICIAL_PORTALS, PLACEHOLDER_HOSTS, is_placeholder_url

# ---------------------------------------------------------------------------
# الثوابت والإعدادات المسموحة
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent.parent
CONFIG_PATH = BASE_DIR / "data" / "ai_config.json"

if _load_dotenv is not None and os.environ.get("RULEBRIDGE_DISABLE_DOTENV") != "1" and (BASE_DIR / ".env").exists():
    _load_dotenv(BASE_DIR / ".env", override=False)

GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1/interactions"
DEFAULT_GEMINI_MODEL = "gemini-helium"
ALLOWED_GEMINI_MODELS: List[str] = [
    "gemini-helium",
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gemini-4-carbon",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]
GEMINI_FAILOVER_ORDER: List[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-helium",
]

ALLOWED_PROVIDERS: Set[str] = {"auto", "gemini", "openai_compat", "ollama", "builtin"}

OPENAI_PRESETS: List[Dict[str, str]] = [
    {
        "id": "groq",
        "label": "Groq (سريع ومجاني)",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
    },
    {
        "id": "openai",
        "label": "OpenAI (GPT)",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
    },
    {
        "id": "openrouter",
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
    },
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
    },
    {
        "id": "together",
        "label": "Together AI",
        "base_url": "https://api.together.xyz/v1",
        "default_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    },
]

_TRUSTED_OPENAI_HOSTS: Set[str] = {
    (urlparse(p["base_url"]).hostname or "").lower() for p in OPENAI_PRESETS
}

DEFAULT_CONFIG: Dict[str, Any] = {
    "provider": "auto",
    "gemini_api_key": "",
    "gemini_model": DEFAULT_GEMINI_MODEL,
    "use_google_search": True,
    "openai_base_url": "https://api.groq.com/openai/v1",
    "openai_api_key": "",
    "openai_model": "llama-3.3-70b-versatile",
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "qwen2.5:7b",
}

ADVISORY_DISCLAIMER = (
    "هذه الإجابة استرشادية مبنية على دليل RULE BRIDGE والمصادر الرسمية المصرية، "
    "ولا تُعد قرار أهلية رسمي — القرار النهائي للجهة المختصة. يُنصح بمراجعة البوابة الرسمية قبل التوجه."
)

# مخطط JSON الصارم للاستجابة المهيكلة
AI_RESPONSE_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "understood_question": {"type": "string"},
        "category": {
            "type": "string",
            "enum": ["paperwork", "career", "jobs", "onboarding", "companies", "general"],
        },
        "direct_answer": {"type": "string"},
        "cases_breakdown": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "details": {"type": "string"},
                },
                "required": ["title", "details"],
            },
        },
        "required_documents": {
            "type": "array",
            "items": {"type": "string"},
        },
        "steps": {
            "type": "array",
            "items": {"type": "string"},
        },
        "fees_and_timing": {"type": "string"},
        "warnings_and_tips": {
            "type": "array",
            "items": {"type": "string"},
        },
        "official_links": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "url": {"type": "string"},
                },
                "required": ["label", "url"],
            },
        },
        "follow_up_questions": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": [
        "understood_question",
        "category",
        "direct_answer",
        "cases_breakdown",
        "required_documents",
        "steps",
        "fees_and_timing",
        "warnings_and_tips",
        "official_links",
        "follow_up_questions",
    ],
}

# كاش خفيف لفحص توفر Ollama المحلي (15 ثانية) لتجنب أي بطء في الاستجابات
_OLLAMA_PROBE_CACHE: Dict[str, Tuple[float, bool, List[str]]] = {}

# كاش TTL للاستجابات الحية (30 دقيقة، حد أقصى 256 استعلامًا) لتوفير الحصة وتسريع التكرار
_AI_RESPONSE_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_AI_CACHE_TTL_SECONDS = 1800.0
_AI_CACHE_MAX_ITEMS = 256

# تهدئة مؤقتة لأداة google_search والموديلات والمفاتيح عند تجاوز الحصة (429/503)
_SEARCH_TOOL_COOLDOWN_UNTIL: float = 0.0
_MODEL_COOLDOWN_UNTIL: Dict[str, float] = {}
_KEY_COOLDOWN_UNTIL: Dict[str, float] = {}

# محدد سرعة خفيف لكل IP لحماية مفتاح الـ AI بعد النشر (30 طلبًا حيًا / دقيقة)
_IP_RATE_BUCKETS: Dict[str, Deque[float]] = {}
_RATE_LIMIT_WINDOW_SEC = 60.0
_RATE_LIMIT_MAX_CALLS = 30


def _key_fingerprint(api_key: str) -> str:
    return hashlib.sha256((api_key or "").strip().encode("utf-8")).hexdigest()[:12]


def parse_gemini_api_keys(*raw_values: Any) -> List[str]:
    """يستخرج قائمة مفاتيح Gemini API مرتّبة بالأولوية بدون تكرار (يدعم الفاصلة أو السطر الجديد)."""
    keys: List[str] = []
    seen: Set[str] = set()
    for val in raw_values:
        if not val:
            continue
        if isinstance(val, (list, tuple)):
            parts = [str(x) for x in val]
        else:
            parts = re.split(r"[\s,;]+", str(val).strip())
        for part in parts:
            cleaned = part.strip().strip('"').strip("'")
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                keys.append(cleaned)
    return keys


def clear_ai_runtime_caches() -> None:
    """يمسح الكاش المؤقت للاستجابات والمفاتيح وأداة البحث عند تغيير الإعدادات."""
    global _SEARCH_TOOL_COOLDOWN_UNTIL
    _AI_RESPONSE_CACHE.clear()
    _MODEL_COOLDOWN_UNTIL.clear()
    _KEY_COOLDOWN_UNTIL.clear()
    _SEARCH_TOOL_COOLDOWN_UNTIL = 0.0


def mark_gemini_model_cooldown(model_name: str, seconds: float = 120.0) -> None:
    """يؤجل مؤقتًا أي موديل يرد بـ 503/500 لتجنب التعليق والانتقال فورًا للموديل الأسرع."""
    if model_name:
        _MODEL_COOLDOWN_UNTIL[model_name] = time.monotonic() + float(seconds)


def mark_gemini_key_cooldown(api_key: str, seconds: float = 90.0) -> None:
    """يؤجل مؤقتًا أي مفتاح Gemini واجه 429/401/403/503 لينتقل النظام فورًا للمفتاح البديل."""
    k = (api_key or "").strip()
    if k:
        _KEY_COOLDOWN_UNTIL[_key_fingerprint(k)] = time.monotonic() + float(seconds)


def get_ordered_gemini_keys(keys: List[str]) -> List[str]:
    """يرتّب المفاتيح بحيث تبدأ بالمفاتيح السليمة (الـ Pro أولًا) ثم المهدّأة كخيار أخير."""
    if not keys:
        return []
    now = time.monotonic()
    healthy = [k for k in keys if now >= _KEY_COOLDOWN_UNTIL.get(_key_fingerprint(k), 0.0)]
    cooled = [k for k in keys if k not in healthy]
    return healthy + cooled


def get_gemini_runtime_key_pool() -> Tuple[List[str], List[str]]:
    """يرجع (قائمة مفاتيح Gemini المرتّبة بالجاهزية والأولوية، سلسلة الموديلات السريعة)."""
    eff, _ = _effective_config()
    if eff.get("provider") == "builtin":
        return [], []
    raw_keys = eff.get("gemini_api_keys") or parse_gemini_api_keys(eff.get("gemini_api_key"))
    pool = get_ordered_gemini_keys(raw_keys)
    if not pool:
        return [], []
    return pool, _build_gemini_cascade(eff.get("gemini_model") or DEFAULT_GEMINI_MODEL)


def get_gemini_runtime_credentials() -> Tuple[str, List[str]]:
    """يرجع (مفتاح Gemini الفعّال ذو الأولوية، سلسلة الموديلات السريعة المرتبة بالجاهزية الحالية)."""
    pool, cascade = get_gemini_runtime_key_pool()
    if not pool:
        return "", []
    return pool[0], cascade


def _check_rate_limit(client_ip: str) -> bool:
    """يرجع True إذا كان الطلب مسموحًا به ضمن الحد الأقصى للـ IP."""
    ip = (client_ip or "").strip()
    if not ip:
        return True
    now = time.monotonic()
    bucket = _IP_RATE_BUCKETS.get(ip)
    if bucket is None:
        bucket = deque()
        _IP_RATE_BUCKETS[ip] = bucket
    while bucket and (now - bucket[0]) > _RATE_LIMIT_WINDOW_SEC:
        bucket.popleft()
    if len(bucket) >= _RATE_LIMIT_MAX_CALLS:
        return False
    bucket.append(now)
    return True


# ---------------------------------------------------------------------------
# 1) التطهير الصارم للمخرجات والتحقق الأمني ضد SSRF والموديلات المنتهية
# ---------------------------------------------------------------------------


def _is_forbidden_emoji_char(ch: str) -> bool:
    code = ord(ch)
    if code in (0xFE0F, 0x200D, 0x20E3):
        return True
    if code >= 0x2600:
        # السماح فقط بنطاقات أشكال العرض العربية
        if (0xFB50 <= code <= 0xFDFF) or (0xFE70 <= code <= 0xFEFF):
            return False
        return True
    return False


def strip_emojis(text: Any) -> str:
    if text is None:
        return ""
    raw = str(text)
    cleaned = "".join(ch for ch in raw if not _is_forbidden_emoji_char(ch))
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def mask_api_key(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if len(val) <= 8:
        return "****"
    return f"{val[:4]}...{val[-4:]}"


def normalize_gemini_model(model_name: Optional[str]) -> Tuple[str, str]:
    """
    يضمن استخدام موديلات Gemini الحالية المعتمدة فقط، ويرقّي تلقائيًا أي موديل قديم
    أو منتهي الصلاحية إلى gemini-helium.
    """
    raw = (model_name or "").strip()
    if not raw:
        return DEFAULT_GEMINI_MODEL, ""
    if raw in ALLOWED_GEMINI_MODELS:
        return raw, ""
    return (
        DEFAULT_GEMINI_MODEL,
        f"تمت ترقية الموديل غير المعتمد أو القديم ({raw}) تلقائيًا إلى {DEFAULT_GEMINI_MODEL}.",
    )


def _is_blocked_ip(ip_obj: Any) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
    )


def validate_openai_base_url(url: str) -> str:
    """
    تحقق صارم ضد SSRF لعناوين مزودي OpenAI-compatible:
      - يجب أن يبدأ بـ https:// فقط
      - يمنع العناوين المحلية أو الشبكات الخاصة أو عناوين Metadata السحابية أو الروابط الوهمية
    """
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        return DEFAULT_CONFIG["openai_base_url"]

    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.hostname:
        raise HTTPException(
            status_code=422,
            detail="رابط مزود الذكاء الاصطناعي الخارجي يجب أن يبدأ بـ https:// ويحتوي على نطاق صحيح.",
        )
    if parsed.username or parsed.password:
        raise HTTPException(
            status_code=422,
            detail="غير مسموح بتضمين بيانات دخول داخل رابط مزود الذكاء الاصطناعي.",
        )

    host = parsed.hostname.lower().strip(".")
    if (
        host in PLACEHOLDER_HOSTS
        or host in {"metadata.google.internal", "metadata.goog", "metadata"}
        or host.endswith((".local", ".internal", ".localhost", ".invalid", ".test"))
        or is_placeholder_url(cleaned)
    ):
        raise HTTPException(
            status_code=422,
            detail="الرابط غير مسموح به أمنيًا (نطاق محلي أو داخلي أو تجريبي وهمي).",
        )

    try:
        ip_literal = ipaddress.ip_address(host)
        if _is_blocked_ip(ip_literal):
            raise HTTPException(
                status_code=422,
                detail="غير مسموح بالاتصال بعناوين IP خاصة أو محلية أو Metadata (حماية SSRF).",
            )
    except ValueError:
        # النطاق اسم مضيف وليس رقم IP
        if host not in _TRUSTED_OPENAI_HOSTS:
            try:
                infos = socket.getaddrinfo(host, None)
                for info in infos:
                    addr = ipaddress.ip_address(info[4][0])
                    if _is_blocked_ip(addr):
                        raise HTTPException(
                            status_code=422,
                            detail="النطاق يشير إلى عنوان شبكة خاصة أو محلية غير مسموح به (حماية SSRF).",
                        )
            except HTTPException:
                raise
            except OSError:
                # نسمح بالتحقق النحوي في البيئات المعزولة عن الإنترنت ما دام النطاق عامًا وغير محظور
                pass

    return cleaned


def validate_ollama_url(url: str) -> str:
    """يسمح فقط بتشغيل Ollama على الجهاز المحلي (127.0.0.1 أو localhost) لمنع SSRF."""
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        return DEFAULT_CONFIG["ollama_url"]
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(
            status_code=422,
            detail="رابط Ollama غير صالح — مثال صحيح: http://127.0.0.1:11434",
        )
    if parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail="رابط Ollama غير صالح.")
    host = parsed.hostname.lower().strip("[]")
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise HTTPException(
            status_code=422,
            detail="رابط Ollama مسموح فقط على الجهاز المحلي (127.0.0.1 أو localhost) لحماية الأمان.",
        )
    try:
        _ = parsed.port
    except ValueError:
        raise HTTPException(status_code=422, detail="رقم المنفذ (Port) في رابط Ollama غير صحيح.")
    return cleaned


def is_safe_output_url(url: str) -> bool:
    cleaned = (url or "").strip()
    if not cleaned:
        return False
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    if is_placeholder_url(cleaned):
        return False
    host = parsed.hostname.lower().strip(".")
    if host.endswith((".local", ".internal", ".localhost", ".invalid", ".test")):
        return False
    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_blocked_ip(ip_obj):
            return False
    except ValueError:
        pass
    return True


# ---------------------------------------------------------------------------
# 2) إدارة الإعدادات وتخزينها بأمان (data/ai_config.json)
# ---------------------------------------------------------------------------


def _load_saved_config() -> Dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key in DEFAULT_CONFIG:
                    if key in raw and raw[key] is not None:
                        cfg[key] = raw[key]
        except Exception:
            pass
    if cfg.get("provider") not in ALLOWED_PROVIDERS:
        cfg["provider"] = "auto"
    norm_model, _ = normalize_gemini_model(cfg.get("gemini_model"))
    cfg["gemini_model"] = norm_model
    cfg["use_google_search"] = bool(cfg.get("use_google_search", True))
    return cfg


def _save_config_file(cfg: Dict[str, Any]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def _effective_config() -> Tuple[Dict[str, Any], Dict[str, str]]:
    """يدمج الإعدادات المحفوظة مع متغيرات البيئة دون تعديل الملف المحفوظ."""
    saved = _load_saved_config()
    has_saved_file = CONFIG_PATH.exists()
    eff = dict(saved)
    sources = {"gemini": "none", "openai": "none"}

    env_provider = (os.environ.get("RULEBRIDGE_AI_PROVIDER") or "").strip().lower()
    if not has_saved_file and env_provider in ALLOWED_PROVIDERS:
        eff["provider"] = env_provider

    saved_gemini_keys = parse_gemini_api_keys(saved.get("gemini_api_key"))
    if saved_gemini_keys:
        eff["gemini_api_keys"] = saved_gemini_keys
        eff["gemini_api_key"] = saved_gemini_keys[0]
        sources["gemini"] = "config"
    else:
        env_gemini_keys = parse_gemini_api_keys(
            os.environ.get("GEMINI_API_KEYS"),
            os.environ.get("GEMINI_API_KEY"),
            os.environ.get("GEMINI_API_KEY_2"),
            os.environ.get("GEMINI_API_KEY_BACKUP"),
            os.environ.get("GOOGLE_API_KEY"),
        )
        eff["gemini_api_keys"] = env_gemini_keys
        if env_gemini_keys:
            eff["gemini_api_key"] = env_gemini_keys[0]
            sources["gemini"] = "env"

    env_gemini_model = (os.environ.get("GEMINI_MODEL") or "").strip()
    if env_gemini_model and (not has_saved_file or sources["gemini"] == "env"):
        norm_m, _ = normalize_gemini_model(env_gemini_model)
        eff["gemini_model"] = norm_m

    env_use_search = (os.environ.get("GEMINI_USE_GOOGLE_SEARCH") or "").strip().lower()
    if env_use_search in {"0", "false", "no", "off"} and (not has_saved_file or sources["gemini"] == "env"):
        eff["use_google_search"] = False
    elif env_use_search in {"1", "true", "yes", "on"} and (not has_saved_file or sources["gemini"] == "env"):
        eff["use_google_search"] = True

    if (saved.get("openai_api_key") or "").strip():
        eff["openai_api_key"] = saved["openai_api_key"].strip()
        sources["openai"] = "config"
    else:
        env_groq = (os.environ.get("GROQ_API_KEY") or "").strip()
        env_openai = (os.environ.get("OPENAI_API_KEY") or "").strip()
        if env_groq:
            eff["openai_api_key"] = env_groq
            eff["openai_base_url"] = "https://api.groq.com/openai/v1"
            eff["openai_model"] = eff.get("openai_model") or "llama-3.3-70b-versatile"
            sources["openai"] = "env"
        elif env_openai:
            eff["openai_api_key"] = env_openai
            eff["openai_base_url"] = "https://api.openai.com/v1"
            if eff.get("openai_model") == "llama-3.3-70b-versatile":
                eff["openai_model"] = "gpt-4o-mini"
            sources["openai"] = "env"

    env_ollama = (os.environ.get("OLLAMA_HOST") or "").strip()
    if env_ollama and saved.get("ollama_url") == DEFAULT_CONFIG["ollama_url"]:
        try:
            eff["ollama_url"] = validate_ollama_url(env_ollama)
        except HTTPException:
            pass

    return eff, sources


def _probe_ollama(ollama_url: str, force: bool = False) -> Tuple[bool, List[str]]:
    now = time.monotonic()
    cached = _OLLAMA_PROBE_CACHE.get(ollama_url)
    if not force and cached and (now - cached[0]) < 15.0:
        return cached[1], list(cached[2])

    try:
        with httpx.Client(timeout=0.45) as client:
            resp = client.get(f"{ollama_url}/api/tags")
            if resp.status_code == 200:
                data = resp.json()
                models = [
                    str(m.get("name", "")).strip()
                    for m in (data.get("models") or [])
                    if isinstance(m, dict) and m.get("name")
                ]
                _OLLAMA_PROBE_CACHE[ollama_url] = (now, True, models)
                return True, models
    except Exception:
        pass

    _OLLAMA_PROBE_CACHE[ollama_url] = (now, False, [])
    return False, []


def _resolve_active_engine(
    eff: Dict[str, Any],
    ollama_available: bool = False,
) -> Tuple[str, str, str, bool]:
    provider = eff.get("provider", "auto")
    has_gemini = bool((eff.get("gemini_api_key") or "").strip())
    has_openai = bool((eff.get("openai_api_key") or "").strip())

    def _gemini_tuple() -> Tuple[str, str, str, bool]:
        m = eff.get("gemini_model") or DEFAULT_GEMINI_MODEL
        return ("gemini", f"Gemini AI ({m})", m, True)

    def _openai_tuple() -> Tuple[str, str, str, bool]:
        m = eff.get("openai_model") or "llama-3.3-70b-versatile"
        host = (urlparse(eff.get("openai_base_url", "")).hostname or "OpenAI-API").lower()
        return ("openai_compat", f"Live LLM ({host} / {m})", m, True)

    def _ollama_tuple() -> Tuple[str, str, str, bool]:
        m = eff.get("ollama_model") or "qwen2.5:7b"
        return ("ollama", f"Ollama المحلي ({m})", m, True)

    def _builtin_tuple() -> Tuple[str, str, str, bool]:
        return ("builtin", "المحرك المصري الذكي المدمج (RAG + 25 دليل رسمي)", "rule-bridge-egypt-rag-4.1", False)

    if provider == "builtin":
        return _builtin_tuple()
    if provider == "gemini":
        return _gemini_tuple() if has_gemini else _builtin_tuple()
    if provider == "openai_compat":
        return _openai_tuple() if has_openai else _builtin_tuple()
    if provider == "ollama":
        return _ollama_tuple() if ollama_available else _builtin_tuple()

    # auto priority: Gemini -> OpenAI-compat -> Ollama -> Built-in Egyptian RAG
    if has_gemini:
        return _gemini_tuple()
    if has_openai:
        return _openai_tuple()
    if ollama_available:
        return _ollama_tuple()
    return _builtin_tuple()


def get_ai_status(check_ollama: bool = True, notice: str = "") -> Dict[str, Any]:
    """يعيد حالة محرك الذكاء الاصطناعي بشكل آمن تمامًا (بدون كشف أي مفاتيح API خام)."""
    eff, sources = _effective_config()
    ollama_available = False
    ollama_models: List[str] = []
    if check_ollama and eff.get("provider") in {"auto", "ollama"}:
        ollama_available, ollama_models = _probe_ollama(eff["ollama_url"])

    active_engine, active_label, active_model, is_live_ai = _resolve_active_engine(
        eff, ollama_available=ollama_available
    )

    gemini_keys = eff.get("gemini_api_keys") or parse_gemini_api_keys(eff.get("gemini_api_key"))

    return {
        "provider": eff["provider"],
        "active_engine": active_engine,
        "active_engine_label": active_label,
        "active_model": active_model,
        "is_live_ai": is_live_ai,
        "gemini_configured": bool(gemini_keys),
        "gemini_key_preview": mask_api_key(gemini_keys[0]) if gemini_keys else "",
        "gemini_key_count": len(gemini_keys),
        "gemini_multi_key_enabled": len(gemini_keys) > 1,
        "gemini_key_source": sources["gemini"],
        "gemini_model": eff["gemini_model"],
        "use_google_search": bool(eff.get("use_google_search", True)),
        "openai_configured": bool(eff.get("openai_api_key")),
        "openai_key_preview": mask_api_key(eff.get("openai_api_key", "")),
        "openai_key_source": sources["openai"],
        "openai_base_url": eff["openai_base_url"],
        "openai_model": eff["openai_model"],
        "ollama_url": eff["ollama_url"],
        "ollama_model": eff["ollama_model"],
        "ollama_available": ollama_available,
        "ollama_models": ollama_models,
        "allowed_gemini_models": list(ALLOWED_GEMINI_MODELS),
        "openai_presets": list(OPENAI_PRESETS),
        "config_managed_by_server": bool(sources["gemini"] == "env" or sources["openai"] == "env" or os.environ.get("VERCEL")),
        "can_edit_config": bool((os.environ.get("RULEBRIDGE_AI_LOCKED") or "").strip() != "1" and not os.environ.get("VERCEL")),
        "notice": strip_emojis(notice),
    }


def update_ai_config(data: Dict[str, Any]) -> Dict[str, Any]:
    """يحدث ويحفظ إعدادات الذكاء الاصطناعي بعد التحقق الأمني وتطبيع الموديلات."""
    if (os.environ.get("RULEBRIDGE_AI_LOCKED") or "").strip() == "1" or os.environ.get("VERCEL"):
        raise HTTPException(
            status_code=403,
            detail="إعدادات محرك الذكاء الاصطناعي مُدارة ومقفولة من الخادم في وضع الإنتاج.",
        )
    cfg = _load_saved_config()
    notices: List[str] = []

    if "provider" in data and data["provider"] is not None:
        prov = str(data["provider"]).strip()
        if prov not in ALLOWED_PROVIDERS:
            raise HTTPException(status_code=422, detail="مزود الذكاء الاصطناعي غير مدعوم.")
        cfg["provider"] = prov

    if data.get("clear_gemini_key"):
        cfg["gemini_api_key"] = ""
    elif "gemini_api_key" in data and data["gemini_api_key"] is not None:
        key_val = str(data["gemini_api_key"]).strip()
        if key_val:
            cfg["gemini_api_key"] = key_val

    if "gemini_model" in data and data["gemini_model"] is not None:
        norm_model, model_notice = normalize_gemini_model(str(data["gemini_model"]))
        cfg["gemini_model"] = norm_model
        if model_notice:
            notices.append(model_notice)

    if "use_google_search" in data and data["use_google_search"] is not None:
        cfg["use_google_search"] = bool(data["use_google_search"])

    if "openai_base_url" in data and data["openai_base_url"] is not None:
        cfg["openai_base_url"] = validate_openai_base_url(str(data["openai_base_url"]))

    if data.get("clear_openai_key"):
        cfg["openai_api_key"] = ""
    elif "openai_api_key" in data and data["openai_api_key"] is not None:
        key_val = str(data["openai_api_key"]).strip()
        if key_val:
            cfg["openai_api_key"] = key_val

    if "openai_model" in data and data["openai_model"] is not None:
        cleaned_om = str(data["openai_model"]).strip()
        if cleaned_om:
            cfg["openai_model"] = cleaned_om[:120]

    if "ollama_url" in data and data["ollama_url"] is not None:
        cfg["ollama_url"] = validate_ollama_url(str(data["ollama_url"]))

    if "ollama_model" in data and data["ollama_model"] is not None:
        cleaned_ol = str(data["ollama_model"]).strip()
        if cleaned_ol:
            cfg["ollama_model"] = cleaned_ol[:120]

    _save_config_file(cfg)
    clear_ai_runtime_caches()
    return get_ai_status(check_ollama=False, notice=" ".join(notices))


# ---------------------------------------------------------------------------
# 3) استرجاع السياق الحي من منصة RULE BRIDGE (Live SQLite RAG)
# ---------------------------------------------------------------------------


def retrieve_platform_context(
    db: Session,
    question: str,
    domain_filter: Optional[str] = None,
    current_user: Optional[UserProfile] = None,
) -> Dict[str, Any]:
    """
    يجمع سياقًا حيًا شاملًا من قاعدة بيانات SQLite وأدلة المنصة:
      - القواعد الرسمية المعتمدة (Rule / RuleVersion / Requirement)
      - الدليل الإرشادي المصري المطابق (من 25+ دليلًا)
      - المسارات المهنية (Career Profiles)
      - الوظائف والتدريبات المجانية المفتوحة (JobPosting)
      - الشركات الموثّقة (CompanyProfile)
      - البوابات الحكومية الرسمية (.gov.eg)
      - ملف المستخدم المسجّل (إن وُجد)
    """
    from .careers import CAREER_PROFILES, match_career, match_careers_by_qualifications
    from .enterprise import EGYPT_ONBOARDING_DOCS
    from .guide import get_service_detail, list_services

    q = (question or "").strip()
    norm_q = normalize_ar(q)
    tokens = extract_keywords(q)

    # 1) النيات والدليل المصري
    concepts, expanded_terms, inferred_domain = detect_intents(q)
    primary_concept = concepts[0] if concepts else None
    blueprint = SMART_BLUEPRINTS.get(primary_concept) if primary_concept else None

    # 2) القواعد المعتمدة من SQLite
    matched_services_raw = list_services(db, domain=domain_filter, q=q) if q else []
    matched_rules: List[Dict[str, Any]] = []
    for svc in matched_services_raw[:4]:
        try:
            detail = get_service_detail(db, svc["rule_id"])
            matched_rules.append(
                {
                    "rule_id": detail["rule_id"],
                    "title": detail["title"],
                    "service": detail["service"],
                    "domain": detail["domain"],
                    "domain_label": detail["domain_label"],
                    "summary": detail["summary"],
                    "source_name": detail["source_name"],
                    "source_url": detail["source_url"],
                    "source_hotline": detail.get("source_hotline", ""),
                    "required_documents": [d["label"] for d in detail.get("required_documents", [])],
                    "conditions": [c["display"] for c in detail.get("conditions", [])],
                    "prerequisites": [p["title"] for p in detail.get("prerequisites", [])],
                }
            )
        except Exception:
            continue

    # 3) المسارات المهنية (بدون استدعاء LLM خارجي — نعتمد نتائج المؤهلات فقط عند اكتشاف مؤهل أو مهارة فعلية)
    matched_career = match_career(q) if q else None
    qual_match = (
        match_careers_by_qualifications(qualifications_text=q)
        if q
        else {"matches": [], "detected_education": [], "detected_skills": []}
    )
    career_candidates: List[Dict[str, Any]] = []
    if matched_career:
        career_candidates.append(matched_career)
    if qual_match.get("detected_education") or qual_match.get("detected_skills"):
        for cm in qual_match.get("matches", [])[:3]:
            if all(existing["id"] != cm["id"] for existing in career_candidates):
                career_candidates.append(cm)

    # 4) الوظائف والتدريبات الحية من SQLite
    active_jobs = db.scalars(
        select(JobPosting).where(JobPosting.is_active.is_(True)).order_by(JobPosting.created_at.desc())
    ).all()

    scored_jobs: List[Tuple[int, JobPosting]] = []
    want_student = any(w in norm_q for w in ("طالب", "طلاب", "جامع", "تدريب عملي", "انترن", "intern"))
    want_remote = any(w in norm_q for w in ("اونلاين", "عن بعد", "من البيت", "remote", "ريموت"))
    want_pwd = any(w in norm_q for w in ("ذوي الهمم", "ذوي الاعاقه", "معاقين", "احتياجات خاصه"))
    want_free = any(w in norm_q for w in ("تدريب مجاني", "تدريبات مجانيه", "منحه تدريب", "كورس مجاني", "iti", "depi"))
    target_career_ids = {c["id"] for c in career_candidates}

    for job in active_jobs:
        sc = 0
        hay = normalize_ar(
            f"{job.title} {job.title_en} {job.company_name} {job.company_sector} "
            f"{job.description} {job.city} {job.required_skills_json}"
        )
        if job.career_id in target_career_ids:
            sc += 25
        if want_student and job.is_student_friendly:
            sc += 12
        if want_remote and (job.is_remote or job.work_mode == "remote"):
            sc += 12
        if want_pwd and job.is_pwd_friendly:
            sc += 14
        if want_free and job.is_free_training:
            sc += 16
        for tok in tokens:
            if len(tok) >= 3 and tok in hay:
                sc += 6
        if sc > 0:
            scored_jobs.append((sc, job))

    scored_jobs.sort(key=lambda pair: (-pair[0], pair[1].id))
    matched_jobs: List[Dict[str, Any]] = []
    for _, job in scored_jobs[:5]:
        try:
            req_skills = json.loads(job.required_skills_json or "[]")
        except Exception:
            req_skills = []
        matched_jobs.append(
            {
                "id": job.id,
                "career_id": job.career_id,
                "title": job.title,
                "company_name": job.company_name,
                "city": job.city,
                "work_mode": job.work_mode,
                "job_type": job.job_type,
                "salary_range": job.salary_range,
                "is_student_friendly": job.is_student_friendly,
                "is_remote": job.is_remote,
                "is_pwd_friendly": job.is_pwd_friendly,
                "is_free_training": job.is_free_training,
                "required_skills": req_skills,
                "company_url": job.company_url,
            }
        )

    jobs_stats = {
        "total_active": len(active_jobs),
        "student_friendly": sum(1 for j in active_jobs if j.is_student_friendly),
        "remote": sum(1 for j in active_jobs if j.is_remote or j.work_mode == "remote"),
        "pwd_friendly": sum(1 for j in active_jobs if j.is_pwd_friendly),
        "free_trainings": sum(1 for j in active_jobs if j.is_free_training),
    }

    # 5) الشركات الموثّقة من SQLite
    all_companies = db.scalars(select(CompanyProfile).order_by(CompanyProfile.name)).all()
    open_jobs_by_comp: Dict[str, int] = {}
    for j in active_jobs:
        if j.company_id:
            open_jobs_by_comp[j.company_id] = open_jobs_by_comp.get(j.company_id, 0) + 1

    matched_companies: List[Dict[str, Any]] = []
    for comp in all_companies:
        name_hay = normalize_ar(f"{comp.name} {comp.slug}")
        name_tokens = [t for t in extract_keywords(name_hay) if len(t) >= 3 and t not in {"شركه", "مصر", "egypt"}]
        hit_name = (norm_q and comp.slug and comp.slug.lower() in norm_q) or any(
            nt in norm_q for nt in name_tokens
        )
        if hit_name:
            matched_companies.append(
                {
                    "id": comp.id,
                    "name": comp.name,
                    "sector": comp.sector,
                    "city": comp.city,
                    "company_size": comp.company_size,
                    "website": comp.website,
                    "pwd_policy": comp.pwd_policy,
                    "open_jobs_count": open_jobs_by_comp.get(comp.id, 0),
                }
            )
    top_companies = matched_companies[:5] if matched_companies else [
        {
            "id": c.id,
            "name": c.name,
            "sector": c.sector,
            "city": c.city,
            "company_size": c.company_size,
            "website": c.website,
            "pwd_policy": c.pwd_policy,
            "open_jobs_count": open_jobs_by_comp.get(c.id, 0),
        }
        for c in all_companies[:5]
    ]

    # 6) البوابات الرسمية المرتبطة
    scored_portals: List[Tuple[int, Dict[str, Any]]] = []
    bp_host = (urlparse(blueprint["source_url"]).hostname or "").lower().replace("www.", "") if blueprint else ""
    for portal in OFFICIAL_PORTALS:
        sc = 0
        phost = (portal.get("host") or "").lower().replace("www.", "")
        if bp_host and (bp_host == phost or bp_host.endswith("." + phost)):
            sc += 40
        if inferred_domain and portal["domain"] == inferred_domain:
            sc += 4
        hay = normalize_ar(" ".join([portal["name"], portal["description"], " ".join(portal["keywords"])]))
        for kw in portal["keywords"]:
            nkw = normalize_ar(kw)
            if nkw and nkw in norm_q:
                sc += 12
        for tok in tokens:
            if len(tok) >= 3 and tok in hay:
                sc += 4
        if sc >= 5:
            scored_portals.append((sc, portal))
    scored_portals.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
    matched_portals = [p for _, p in scored_portals[:4]]

    # 7) ملخص ملف المستخدم المسجّل (إن وجد)
    user_summary: Optional[Dict[str, Any]] = None
    if current_user is not None:
        try:
            u_skills = json.loads(current_user.skills_json or "[]")
        except Exception:
            u_skills = []
        passed_certs = db.scalar(
            select(func.count(ExamAttempt.cert_code)).where(
                ExamAttempt.profile_id == current_user.id,
                ExamAttempt.passed.is_(True),
            )
        ) or 0
        apps_count = db.scalar(
            select(func.count(JobApplication.id)).where(JobApplication.profile_id == current_user.id)
        ) or 0
        onboarding_pending = db.scalar(
            select(func.count(OnboardingTask.id))
            .join(JobApplication, JobApplication.id == OnboardingTask.application_id)
            .where(
                JobApplication.profile_id == current_user.id,
                OnboardingTask.status == "pending",
            )
        ) or 0
        user_summary = {
            "full_name": current_user.full_name,
            "role": current_user.role,
            "skills": u_skills,
            "education": current_user.education_label or current_user.education_code,
            "city": current_user.city,
            "experience_level": current_user.experience_level,
            "target_role": current_user.headline or current_user.company_name,
            "is_student": current_user.is_student,
            "is_pwd": current_user.is_pwd,
            "passed_certs_count": int(passed_certs),
            "applications_count": int(apps_count),
            "onboarding_pending_docs": int(onboarding_pending),
        }

    # 8) صياغة نص السياق المضغوط لتغذية النماذج الحية (RAG Context Prompt)
    lines: List[str] = []
    if blueprint:
        lines.append(f"[دليل RULE BRIDGE الرسمي المطابق]: {blueprint['title']}")
        lines.append(f"الملخص: {blueprint['summary']}")
        lines.append(f"الجهة: {blueprint['source_name']} ({blueprint['source_url']}) | الخط الساخن: {blueprint.get('hotline', '')}")
        if blueprint.get("cases_breakdown"):
            lines.append("الحالات الفرعية:")
            for c in blueprint["cases_breakdown"]:
                lines.append(f"- {c['title']}: {c['details']}")
        lines.append("الأوراق: " + " | ".join(d["label"] for d in blueprint["required_documents"]))
        if blueprint.get("steps"):
            lines.append("الخطوات: " + " -> ".join(blueprint["steps"]))
        if blueprint.get("fees_and_timing"):
            lines.append(f"الرسوم والمواعيد: {blueprint['fees_and_timing']}")

    if matched_rules:
        lines.append("\n[قواعد مسجلة في قاعدة بيانات المنصة]:")
        for r in matched_rules[:3]:
            lines.append(
                f"- {r['rule_id']} ({r['title']}): المستندات: {', '.join(r['required_documents'])} | "
                f"الشروط: {', '.join(r['conditions'])} | المصدر: {r['source_name']} ({r['source_url']})"
            )

    if career_candidates:
        lines.append("\n[مسارات مهنية مطابقة في السوق المصري]:")
        for c in career_candidates[:2]:
            langs = ", ".join(item["name"] for item in c.get("languages", [])[:5])
            lines.append(f"- {c['title']} ({c['title_en']}): {c['summary']} | مهارات: {langs}")

    if matched_jobs:
        lines.append("\n[وظائف وتدريبات متاحة حاليًا على المنصة]:")
        for j in matched_jobs[:4]:
            tag = "تدريب مجاني" if j["is_free_training"] else j["work_mode"]
            lines.append(
                f"- {j['title']} في {j['company_name']} ({j['city']} | {tag} | الراتب: {j['salary_range'] or 'يُحدد بالمقابلة'})"
            )

    if matched_companies:
        lines.append("\n[شركات موثّقة على المنصة]:")
        for comp in matched_companies[:3]:
            lines.append(
                f"- {comp['name']} ({comp['sector']}، {comp['city']}، وظائف مفتوحة: {comp['open_jobs_count']}، الموقع: {comp['website']})"
            )

    if matched_portals:
        lines.append("\n[بوابات حكومية مصرية موثّقة ذات صلة]:")
        for p in matched_portals:
            lines.append(f"- {p['name']}: {p['url']} (الخط الساخن: {p['hotline']})")

    if user_summary:
        lines.append(
            "\n[ملف المستخدم الحالي]: "
            f"الاسم: {user_summary['full_name']} | الدور: {user_summary['role']} | "
            f"المدينة: {user_summary['city']} | المؤهل: {user_summary['education']} | "
            f"المهارات: {', '.join(user_summary['skills']) or 'غير محددة'} | "
            f"الهدف المهني: {user_summary['target_role'] or 'غير محدد'}"
        )

    lines.append(
        f"\n[إحصائيات المنصة الحية]: {jobs_stats['total_active']} وظيفة وتدريب نشط "
        f"({jobs_stats['free_trainings']} تدريب مجاني، {jobs_stats['remote']} عن بُعد، "
        f"{jobs_stats['student_friendly']} للطلاب، {jobs_stats['pwd_friendly']} لذوي الهمم)، "
        f"{len(CAREER_PROFILES)} مسارًا مهنيًا، {len(all_companies)} شركة موثّقة، "
        f"و{len(EGYPT_ONBOARDING_DOCS)} مستندات رسمية لمسوغات التعيين."
    )

    return {
        "question": q,
        "concepts": concepts,
        "primary_concept": primary_concept,
        "inferred_domain": inferred_domain,
        "blueprint": blueprint,
        "matched_rules": matched_rules,
        "matched_career": matched_career,
        "career_candidates": career_candidates,
        "qual_match": qual_match,
        "matched_jobs": matched_jobs,
        "jobs_stats": jobs_stats,
        "matched_companies": matched_companies,
        "top_companies": top_companies,
        "matched_portals": matched_portals,
        "user_summary": user_summary,
        "onboarding_docs": EGYPT_ONBOARDING_DOCS,
        "context_text": "\n".join(lines),
    }


# ---------------------------------------------------------------------------
# 4) موصلات النماذج الحية (Gemini Interactions v1 / OpenAI-compat / Ollama)
# ---------------------------------------------------------------------------


def _build_system_instruction() -> str:
    return (
        "أنت المستشار الذكي الرسمي لمنصة RULE BRIDGE في مصر (متخصص في الأوراق والإجراءات الحكومية "
        "المصرية، مسوغات التعيين، المسارات المهنية، سوق العمل المصري، السيرة الذاتية، والمقابلات).\n"
        "قواعد صارمة لا يجوز مخالفتها:\n"
        "1) أجب باللغة العربية الواضحة المبسطة المناسبة للمستخدم المصري، واستفد من سياق منصة RULE BRIDGE المرفق.\n"
        "2) أرجع كائن JSON صالح فقط يطابق المخطط المطلوب بالكامل بدون أي رموز تعبيرية (Emojis) نهائيًا.\n"
        "3) لا تخترع روابط وهمية أبدًا (ممنوع example.com أو example.edu أو روابط غير حقيقية) — استخدم فقط "
        "روابط رسمية حقيقية مثل digital.gov.eg و moi.gov.eg و moss.gov.eg و gafi.gov.eg و labour.gov.eg و nosi.gov.eg و uhia.gov.eg و eta.gov.eg.\n"
        "4) لا تُصدر قرارات أهلية قطعية — قدّم إرشادًا دقيقًا مقسمًا لحالات فرعية واضحة مع الأوراق والخطوات والرسوم التقريبية.\n"
        "5) املأ كل الحقول بدقة: understood_question, category, direct_answer, cases_breakdown, "
        "required_documents, steps, fees_and_timing, warnings_and_tips, official_links, follow_up_questions."
    )


def _build_user_prompt(question: str, context_text: str, history: Optional[List[Dict[str, str]]] = None, mode: str = "auto") -> str:
    parts: List[str] = []
    if mode and mode != "auto":
        parts.append(f"نطاق التركيز المطلوب: {mode}")
    if history:
        recent = history[-6:]
        hist_lines = []
        for turn in recent:
            r = "المستخدم" if turn.get("role") == "user" else "المساعد"
            hist_lines.append(f"{r}: {str(turn.get('content', ''))[:400]}")
        if hist_lines:
            parts.append("سجل المحادثة السابق:\n" + "\n".join(hist_lines))
    parts.append("سياق منصة RULE BRIDGE الحي (RAG):\n" + context_text)
    parts.append(f"سؤال المستخدم الحالي:\n{question}")
    return "\n\n".join(parts)


def _parse_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    text = (raw_text or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except Exception:
        # محاولة استخراج أول كائن JSON متوازن
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                obj = json.loads(text[start : end + 1])
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


def _extract_gemini_steps(resp_json: Dict[str, Any]) -> Tuple[str, List[Dict[str, str]]]:
    """
    يستخرج النص النهائي وروابط التوثيق من مصفوفة steps الخاصة بـ Gemini Interactions API:
      - type == "model_output": تجميع نصوص content (بالإضافة إلى url_citation annotations إن وُجدت)
      - type == "google_search_result": استخراج title و url من result
    """
    text_chunks: List[str] = []
    grounding_links: List[Dict[str, str]] = []
    seen_urls: Set[str] = set()

    def _add_link(title: Any, url: Any) -> None:
        u = str(url or "").strip()
        if not u or u in seen_urls or not is_safe_output_url(u):
            return
        seen_urls.add(u)
        lbl = strip_emojis(title) or (urlparse(u).hostname or u)
        grounding_links.append({"label": lbl[:140], "url": u})

    steps = resp_json.get("steps") or []
    for step in steps:
        if not isinstance(step, dict):
            continue
        stype = step.get("type")
        if stype == "model_output":
            for item in step.get("content") or []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text" and item.get("text"):
                    text_chunks.append(str(item["text"]))
                for ann in item.get("annotations") or []:
                    if isinstance(ann, dict) and ann.get("type") == "url_citation" and ann.get("url"):
                        _add_link(ann.get("title"), ann.get("url"))
        elif stype == "google_search_result":
            res = step.get("result")
            if isinstance(res, list):
                for entry in res:
                    if isinstance(entry, dict) and entry.get("url"):
                        _add_link(entry.get("title"), entry.get("url"))
            elif isinstance(res, dict):
                if res.get("url"):
                    _add_link(res.get("title"), res.get("url"))
                for list_key in ("results", "items", "web_results", "sources"):
                    nested = res.get(list_key)
                    if isinstance(nested, list):
                        for entry in nested:
                            if isinstance(entry, dict) and entry.get("url"):
                                _add_link(entry.get("title"), entry.get("url"))

    return "\n".join(text_chunks).strip(), grounding_links


def _build_gemini_cascade(selected_model: str) -> List[str]:
    norm_model, _ = normalize_gemini_model(selected_model)
    raw_order: List[str] = [norm_model]
    for m in GEMINI_FAILOVER_ORDER:
        if m not in raw_order:
            raw_order.append(m)
    now = time.monotonic()
    healthy = [m for m in raw_order if now >= _MODEL_COOLDOWN_UNTIL.get(m, 0.0)]
    cooled = [m for m in raw_order if m not in healthy]
    return (healthy + cooled)[:4]


def _call_gemini(
    api_key: str,
    model: str,
    system_instruction: str,
    user_prompt: str,
    use_google_search: bool = True,
    api_keys: Optional[List[str]] = None,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, str]], str, str]:
    """
    يستدعي Gemini Interactions REST API الحالي (POST /v1/interactions) مع التبديل التلقائي بين المفاتيح (Multi-Key Failover):
    - يبدأ بمفتاح الأولوية (Pro) وينتقل فورًا للمفتاح الاحتياطي عند 429/401/403/503 أو انتهاء المهلة.
    - يتعافى تلقائيًا عند عدم دعم أداة google_search أو تجاوز حصتها (HTTP 400/403/429).
    - ينتقل تلقائيًا إلى الموديل السريع البديل (Failover Cascade) عند ضغط الطلبات.
    """
    global _SEARCH_TOOL_COOLDOWN_UNTIL

    key_pool = get_ordered_gemini_keys(api_keys or parse_gemini_api_keys(api_key))
    cascade = _build_gemini_cascade(model)
    if not key_pool:
        return None, [], "لا يوجد مفتاح Gemini API متاح", cascade[0]

    now = time.monotonic()
    search_allowed = bool(use_google_search and now >= _SEARCH_TOOL_COOLDOWN_UNTIL)
    last_err = ""

    for active_key in key_pool:
        headers = {
            "x-goog-api-key": active_key.strip(),
            "Content-Type": "application/json",
        }
        for idx, cand_model in enumerate(cascade):
            payload: Dict[str, Any] = {
                "model": cand_model,
                "system_instruction": system_instruction,
                "input": user_prompt,
                "response_format": {
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": AI_RESPONSE_JSON_SCHEMA,
                },
                "store": False,
            }
            if search_allowed:
                payload["tools"] = [{"type": "google_search"}]

            timeout_s = 14.0 if "flash-lite" in cand_model else (16.0 if idx == 0 else 12.0)
            try:
                with httpx.Client(timeout=timeout_s) as client:
                    resp = client.post(GEMINI_INTERACTIONS_URL, headers=headers, json=payload)
                    if resp.status_code in {400, 403, 429} and "tools" in payload:
                        if resp.status_code in {403, 429}:
                            _SEARCH_TOOL_COOLDOWN_UNTIL = time.monotonic() + 600.0
                            search_allowed = False
                        retry_payload = dict(payload)
                        retry_payload.pop("tools", None)
                        resp = client.post(GEMINI_INTERACTIONS_URL, headers=headers, json=retry_payload)

                    if resp.status_code == 200:
                        raw_json = resp.json()
                        text, grounding_links = _extract_gemini_steps(raw_json)
                        parsed = _parse_json_object(text)
                        if parsed is not None:
                            return parsed, grounding_links, "", cand_model
                        last_err = "تعذر تحليل استجابة JSON من Gemini"
                        continue

                    last_err = f"Gemini HTTP {resp.status_code}"
                    if resp.status_code in {401, 403}:
                        mark_gemini_key_cooldown(active_key, 300.0)
                        break
                    if resp.status_code == 429:
                        mark_gemini_key_cooldown(active_key, 90.0)
                        break
                    if resp.status_code in {500, 502, 503, 504}:
                        mark_gemini_model_cooldown(cand_model, 120.0)
                        continue
                    if resp.status_code == 404:
                        continue
                    return None, [], last_err, cand_model
            except httpx.TimeoutException:
                mark_gemini_model_cooldown(cand_model, 60.0)
                last_err = f"انتهت مهلة الاتصال بـ Gemini ({cand_model})"
                continue
            except Exception as exc:
                last_err = f"خطأ أثناء الاتصال بـ Gemini: {type(exc).__name__}"
                break

    return None, [], last_err or "تعذر الوصول إلى Gemini API", cascade[0]


def call_gemini_custom_json(
    prompt: str,
    schema: Dict[str, Any],
    system_instruction: str = "",
) -> Optional[Dict[str, Any]]:
    """دالة مساعدة موحدة تستخدم مجموعة مفاتيح .env مع التبديل التلقائي وسلسلة الموديلات السريعة."""
    key_pool, cascade = get_gemini_runtime_key_pool()
    if not key_pool or not cascade:
        return None
    for active_key in key_pool:
        headers = {"x-goog-api-key": active_key, "Content-Type": "application/json"}
        for cand_model in cascade:
            payload: Dict[str, Any] = {
                "model": cand_model,
                "input": prompt,
                "response_format": {
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema,
                },
                "store": False,
            }
            if system_instruction:
                payload["system_instruction"] = system_instruction
            try:
                with httpx.Client(timeout=14.0) as client:
                    resp = client.post(GEMINI_INTERACTIONS_URL, headers=headers, json=payload)
                    if resp.status_code == 200:
                        text, _ = _extract_gemini_steps(resp.json())
                        parsed = _parse_json_object(text)
                        if parsed is not None:
                            return parsed
                    elif resp.status_code in {401, 403}:
                        mark_gemini_key_cooldown(active_key, 300.0)
                        break
                    elif resp.status_code == 429:
                        mark_gemini_key_cooldown(active_key, 90.0)
                        break
                    elif resp.status_code in {500, 502, 503, 504}:
                        mark_gemini_model_cooldown(cand_model, 120.0)
            except Exception:
                mark_gemini_model_cooldown(cand_model, 60.0)
                continue
    return None


def _call_openai_compat(
    base_url: str,
    api_key: str,
    model: str,
    system_instruction: str,
    user_prompt: str,
) -> Tuple[Optional[Dict[str, Any]], str]:
    safe_base = validate_openai_base_url(base_url)
    url = f"{safe_base}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    schema_hint = (
        "\nأرجع JSON فقط يحتوي المفاتيح: understood_question, category, direct_answer, "
        "cases_breakdown ([{title, details}]), required_documents ([string]), steps ([string]), "
        "fees_and_timing (string), warnings_and_tips ([string]), official_links ([{label, url}]), "
        "follow_up_questions ([string])."
    )
    payload: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_instruction + schema_hint},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": {"type": "json_object"},
    }
    try:
        with httpx.Client(timeout=28.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code == 400:
                # بعض مزودي OpenAI-compat لا يدعمون response_format في كل الموديلات
                retry_payload = dict(payload)
                retry_payload.pop("response_format", None)
                resp = client.post(url, headers=headers, json=retry_payload)
            if resp.status_code != 200:
                return None, f"LLM HTTP {resp.status_code}"
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = _parse_json_object(content)
            if parsed is None:
                return None, "تعذر تحليل استجابة JSON من المزود الخارجي"
            return parsed, ""
    except httpx.TimeoutException:
        return None, "انتهت مهلة الاتصال بالمزود الخارجي"
    except Exception as exc:
        return None, f"خطأ أثناء الاتصال بالمزود الخارجي: {type(exc).__name__}"


def _call_ollama(
    ollama_url: str,
    model: str,
    system_instruction: str,
    user_prompt: str,
) -> Tuple[Optional[Dict[str, Any]], str]:
    safe_url = validate_ollama_url(ollama_url)
    schema_hint = (
        "\nأرجع JSON فقط بالمفاتيح: understood_question, category, direct_answer, cases_breakdown, "
        "required_documents, steps, fees_and_timing, warnings_and_tips, official_links, follow_up_questions."
    )
    payload: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_instruction + schema_hint},
            {"role": "user", "content": user_prompt},
        ],
        "format": "json",
        "stream": False,
    }
    try:
        with httpx.Client(timeout=35.0) as client:
            resp = client.post(f"{safe_url}/api/chat", json=payload)
            if resp.status_code != 200:
                return None, f"Ollama HTTP {resp.status_code}"
            content = resp.json().get("message", {}).get("content", "")
            parsed = _parse_json_object(content)
            if parsed is None:
                return None, "تعذر تحليل استجابة JSON من Ollama"
            return parsed, ""
    except httpx.TimeoutException:
        return None, "انتهت مهلة استجابة Ollama المحلي"
    except Exception as exc:
        return None, f"خطأ في الاتصال بـ Ollama: {type(exc).__name__}"


def test_ai_connection(override_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """يختبر الاتصال الفعلي بمحرك الذكاء الاصطناعي (Gemini / OpenAI-compat / Ollama / Built-in)."""
    t0 = time.monotonic()
    eff, _ = _effective_config()
    if override_cfg:
        if override_cfg.get("provider") in ALLOWED_PROVIDERS:
            eff["provider"] = override_cfg["provider"]
        if override_cfg.get("gemini_api_key"):
            eff["gemini_api_key"] = str(override_cfg["gemini_api_key"]).strip()
        if override_cfg.get("gemini_model"):
            eff["gemini_model"], _ = normalize_gemini_model(str(override_cfg["gemini_model"]))
        if override_cfg.get("openai_base_url"):
            eff["openai_base_url"] = validate_openai_base_url(str(override_cfg["openai_base_url"]))
        if override_cfg.get("openai_api_key"):
            eff["openai_api_key"] = str(override_cfg["openai_api_key"]).strip()
        if override_cfg.get("openai_model"):
            eff["openai_model"] = str(override_cfg["openai_model"]).strip()
        if override_cfg.get("ollama_url"):
            eff["ollama_url"] = validate_ollama_url(str(override_cfg["ollama_url"]))
        if override_cfg.get("ollama_model"):
            eff["ollama_model"] = str(override_cfg["ollama_model"]).strip()

    prov = eff.get("provider", "auto")
    if prov == "auto":
        if eff.get("gemini_api_key"):
            target = "gemini"
        elif eff.get("openai_api_key"):
            target = "openai_compat"
        else:
            ok_ol, _ = _probe_ollama(eff["ollama_url"], force=True)
            target = "ollama" if ok_ol else "builtin"
    else:
        target = prov

    if target == "gemini":
        key_pool = get_ordered_gemini_keys(
            parse_gemini_api_keys(
                override_cfg.get("gemini_api_key") if override_cfg and override_cfg.get("gemini_api_key") else (eff.get("gemini_api_keys") or eff.get("gemini_api_key"))
            )
        )
        model, _ = normalize_gemini_model(eff.get("gemini_model"))
        if not key_pool:
            return {
                "ok": False,
                "engine": "gemini",
                "model": model,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "message": "لم يتم إدخال مفتاح Gemini API بعد. احصل على مفتاح من Google AI Studio ثم احفظه.",
            }
        try:
            cascade = _build_gemini_cascade(model)
            last_status = 0
            with httpx.Client(timeout=12.0) as client:
                for key_idx, active_key in enumerate(key_pool, start=1):
                    for cand_model in cascade:
                        resp = client.post(
                            GEMINI_INTERACTIONS_URL,
                            headers={"x-goog-api-key": active_key, "Content-Type": "application/json"},
                            json={"model": cand_model, "input": "Reply with OK", "store": False},
                        )
                        last_status = resp.status_code
                        if resp.status_code == 200:
                            ms = int((time.monotonic() - t0) * 1000)
                            pool_note = f" (المفتاح #{key_idx} من {len(key_pool)} — تبديل تلقائي مفعّل)" if len(key_pool) > 1 else ""
                            note = (
                                f"تم الاتصال بنجاح بـ Gemini Interactions API ({cand_model}){pool_note}."
                                if cand_model == model
                                else f"تم الاتصال بنجاح بـ Gemini عبر الموديل البديل السريع ({cand_model}){pool_note}."
                            )
                            return {
                                "ok": True,
                                "engine": "gemini",
                                "model": cand_model,
                                "latency_ms": ms,
                                "message": note,
                            }
                        if resp.status_code in {401, 403, 429}:
                            break
            ms = int((time.monotonic() - t0) * 1000)
            return {
                "ok": False,
                "engine": "gemini",
                "model": model,
                "latency_ms": ms,
                "message": f"فشل الاتصال بـ Gemini API (رمز HTTP {last_status}) — تأكد من صحة المفاتيح وصلاحيتها.",
            }
        except Exception as exc:
            return {
                "ok": False,
                "engine": "gemini",
                "model": model,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "message": f"تعذر الوصول إلى Gemini API ({type(exc).__name__}).",
            }

    if target == "openai_compat":
        key = (eff.get("openai_api_key") or "").strip()
        base = validate_openai_base_url(eff.get("openai_base_url", ""))
        model = eff.get("openai_model") or "llama-3.3-70b-versatile"
        if not key:
            return {
                "ok": False,
                "engine": "openai_compat",
                "model": model,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "message": "لم يتم إدخال مفتاح API للمزود الخارجي (Groq / OpenAI / OpenRouter).",
            }
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": "Reply with OK"}],
                        "max_tokens": 8,
                    },
                )
            ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code == 200:
                return {
                    "ok": True,
                    "engine": "openai_compat",
                    "model": model,
                    "latency_ms": ms,
                    "message": f"تم الاتصال بنجاح بالمزود ({model}).",
                }
            return {
                "ok": False,
                "engine": "openai_compat",
                "model": model,
                "latency_ms": ms,
                "message": f"فشل الاتصال بالمزود الخارجي (HTTP {resp.status_code}).",
            }
        except Exception as exc:
            return {
                "ok": False,
                "engine": "openai_compat",
                "model": model,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "message": f"تعذر الاتصال بالمزود الخارجي ({type(exc).__name__}).",
            }

    if target == "ollama":
        safe_ollama = validate_ollama_url(eff.get("ollama_url", ""))
        model = eff.get("ollama_model") or "qwen2.5:7b"
        ok_ol, models = _probe_ollama(safe_ollama, force=True)
        ms = int((time.monotonic() - t0) * 1000)
        if ok_ol:
            found_note = (
                f" والموديل {model} جاهز."
                if any(m == model or m.startswith(model + ":") for m in models)
                else f" (الموديلات المتاحة حاليًا: {', '.join(models[:5]) or 'لا يوجد'})."
            )
            return {
                "ok": True,
                "engine": "ollama",
                "model": model,
                "latency_ms": ms,
                "message": f"خادم Ollama المحلي يعمل بنجاح على {safe_ollama}{found_note}",
            }
        return {
            "ok": False,
            "engine": "ollama",
            "model": model,
            "latency_ms": ms,
            "message": f"خادم Ollama المحلي غير مشغّل على {safe_ollama}. شغّله أولًا أو اختر Gemini / المحرك المدمج.",
        }

    return {
        "ok": True,
        "engine": "builtin",
        "model": "rule-bridge-egypt-rag-4.1",
        "latency_ms": int((time.monotonic() - t0) * 1000),
        "message": "المحرك المصري الذكي المدمج يعمل بكفاءة عالية (25 دليلًا رسميًا تفصيليًا + بحث RAG حي في SQLite).",
    }


# ---------------------------------------------------------------------------
# 5) العقل المصري الذكي المدمج (Built-in Deep Egyptian Smart RAG Brain)
# ---------------------------------------------------------------------------


_GENERIC_SUBCASE_TOKENS = {
    "بطاقه", "البطاقه", "بيانات", "تغيير", "تغير", "تعديل", "تحديث",
    "استخراج", "تجديد", "شهاده", "رخصه", "جواز", "سفر", "باسبور",
    "توكيل", "مسوغات", "التعيين", "تعيين", "طلب", "اجراءات", "مستندات",
    "اوراق", "خدمات", "الخدمات", "خدمه", "عمل", "معاش", "عداد", "شركه",
    "سياره", "عربيه", "كارت", "نموذج", "استماره", "وثيقه", "قيد", "رقم", "قومي",
}


def _prioritize_sub_cases(question: str, cases: List[Dict[str, str]]) -> Tuple[List[Dict[str, str]], Optional[Dict[str, str]]]:
    """يرتّب الحالات الفرعية بحيث تظهر الحالة المقصودة تحديدًا في السؤال في المقدمة."""
    if not cases:
        return [], None
    norm_q = normalize_ar(question)
    tokens = [
        t for t in extract_keywords(question)
        if len(t) >= 3 and t not in _GENERIC_SUBCASE_TOKENS
    ]
    if not tokens:
        return list(cases), None
    scored: List[Tuple[int, int, Dict[str, str]]] = []
    for idx, case in enumerate(cases):
        title_n = normalize_ar(case.get("title", ""))
        det_n = normalize_ar(case.get("details", ""))
        sc = 0
        for tok in tokens:
            if tok in title_n:
                sc += 12
            elif tok in det_n:
                sc += 4
        if title_n and title_n in norm_q:
            sc += 25
        scored.append((sc, -idx, case))
    scored.sort(reverse=True)
    focused = scored[0][2] if scored[0][0] >= 12 else None
    return [c for _, _, c in scored], focused


def _builtin_smart_answer(
    question: str,
    ctx: Dict[str, Any],
    mode: str = "auto",
) -> Dict[str, Any]:
    q = (question or "").strip()
    norm_q = normalize_ar(q)
    bp = ctx.get("blueprint")
    primary_concept = ctx.get("primary_concept")
    matched_rules = ctx.get("matched_rules") or []
    career_candidates = ctx.get("career_candidates") or []
    matched_jobs = ctx.get("matched_jobs") or []
    matched_companies = ctx.get("matched_companies") or []
    top_companies = ctx.get("top_companies") or []
    matched_portals = ctx.get("matched_portals") or []
    user_summary = ctx.get("user_summary")
    onboarding_docs = ctx.get("onboarding_docs") or []

    # كشف إشارات المجالات بدقة
    is_onboarding_q = (
        primary_concept == "hiring_pack"
        or any(
            kw in norm_q
            for kw in ("مسوغات", "اوراق التعيين", "ورق التعيين", "ورق الشغل الجديد", "تسليم اوراق الشركة", "onboarding")
        )
    )
    is_cv_q = any(kw in norm_q for kw in ("سيره ذاتيه", "سي في", "ats", "cv", "resume"))
    is_interview_q = any(kw in norm_q for kw in ("مقابله", "انترفيو", "interview", "اسئله الانترفيو"))
    is_salary_q = any(kw in norm_q for kw in ("مرتب", "راتب", "مرتبات", "رواتب", "salary"))
    is_career_or_job_q = (
        mode in {"career", "jobs"}
        or is_cv_q
        or is_interview_q
        or is_salary_q
        or bool(career_candidates)
        or any(
            kw in norm_q
            for kw in (
                "وظيف", "وظائف", "شغل", "تدريب مجاني", "تدريبات مجانيه", "كورس", "كورسات",
                "مسار مهني", "اتعلم", "خريج", "اونلاين", "عن بعد", "مطور", "مبرمج", "محاسب",
                "جرافيك", "موارد بشريه", "دعم عملاء", "frontend", "backend", "flutter", "python",
            )
        )
    )
    is_company_q = (
        primary_concept != "company_setup"
        and not is_cv_q
        and not is_interview_q
        and (
            (bool(matched_companies) and not career_candidates)
            or any(kw in norm_q for kw in ("شركات موثقه", "بوابه الشركات", "الشركات علي المنصه", "شركات التوظيف"))
        )
    )

    # 1) حالة مسوغات التعيين (Onboarding)
    if is_onboarding_q and mode != "career":
        hiring_bp = SMART_BLUEPRINTS["hiring_pack"]
        links = [
            {"label": hiring_bp["source_name"], "url": hiring_bp["source_url"]},
            {"label": "الهيئة القومية للتأمين الاجتماعي (برنت تأمينات)", "url": "https://nosi.gov.eg"},
            {"label": "بوابة وزارة الداخلية (الفيش الجنائي)", "url": "https://moi.gov.eg"},
            {"label": "الهيئة العامة للتأمين الصحي (نموذج 111)", "url": "https://uhia.gov.eg"},
        ]
        personal_note = ""
        if user_summary and user_summary.get("onboarding_pending_docs", 0) > 0:
            personal_note = (
                f" لديك حاليًا {user_summary['onboarding_pending_docs']} مستندات قيد التجهيز في لوحة تحكمك — "
                "يمكنك تعليم كل مستند فور جاهزيته ليصل إشعار مباشر لمسؤول التوظيف."
            )
        return {
            "understood_question": "مسوغات التعيين الرسمية الـ 8 المطلوبة لاستلام وظيفة جديدة في مصر",
            "category": "onboarding",
            "direct_answer": (
                "لاستلام أي وظيفة جديدة في مصر (قطاع خاص أو حكومي) تحتاج تجهيز 8 مسوغات تعيين رسمية أساسية. "
                "على منصة RULE BRIDGE يتم إنشاء قائمة تفاعلية بهذه المستندات تلقائيًا عند ترشيحك أو قبولك "
                "لمتابعة تجهيزها واعتمادها حيًا مع إدارة الـ HR." + personal_note
            ),
            "cases_breakdown": hiring_bp.get("cases_breakdown", []),
            "required_documents": [d["doc_label"] for d in onboarding_docs],
            "steps": hiring_bp.get("steps", []),
            "fees_and_timing": hiring_bp.get("fees_and_timing", ""),
            "warnings_and_tips": hiring_bp.get("extra_tips", []),
            "official_links": links,
            "follow_up_questions": hiring_bp.get("follow_up_questions", []),
        }

    # 2) حالة الإجراءات والأوراق الرسمية المصرية (25+ دليلًا تفصيليًا)
    if bp is not None and mode not in {"career", "jobs"}:
        ordered_cases, focused_case = _prioritize_sub_cases(q, bp.get("cases_breakdown", []))
        direct = bp["summary"]
        if focused_case:
            direct = f"بخصوص «{focused_case['title']}»: {focused_case['details']} — {bp['summary']}"
        links: List[Dict[str, str]] = [
            {"label": bp["source_name"], "url": bp["source_url"]},
        ]
        for p in matched_portals:
            links.append({"label": p["name"], "url": p["url"]})
        tips = list(bp.get("extra_tips", []))
        if bp.get("hotline"):
            tips.append(f"الخط الساخن الرسمي للاستفسار: {bp['hotline']}.")
        if matched_rules:
            top_r = matched_rules[0]
            tips.append(f"توجد أيضًا قاعدة مسجلة مرتبطة في المنصة: {top_r['title']} ({top_r['rule_id']}).")
        return {
            "understood_question": bp["title"],
            "category": "paperwork",
            "direct_answer": direct,
            "cases_breakdown": ordered_cases,
            "required_documents": [d["label"] for d in bp.get("required_documents", [])],
            "steps": list(bp.get("steps", [])),
            "fees_and_timing": bp.get("fees_and_timing", ""),
            "warnings_and_tips": tips,
            "official_links": links,
            "follow_up_questions": list(bp.get("follow_up_questions", [])),
        }

    # 3) حالة وجود قواعد مسجلة مطابقة في SQLite (بدون blueprint وبدون غلبة سؤال وظيفي)
    if matched_rules and not is_career_or_job_q and not is_company_q:
        top_r = matched_rules[0]
        cases = [
            {
                "title": r["title"],
                "details": (
                    f"المصدر: {r['source_name']} | المستندات: "
                    f"{'، '.join(r['required_documents']) or 'تُحدد من الجهة المختصة'}"
                    + (f" | الشروط: {'، '.join(r['conditions'])}" if r["conditions"] else "")
                ),
            }
            for r in matched_rules[:3]
        ]
        links = []
        if top_r.get("source_url"):
            links.append({"label": top_r["source_name"], "url": top_r["source_url"]})
        for p in matched_portals:
            links.append({"label": p["name"], "url": p["url"]})
        steps = [
            "راجع قائمة المستندات المطلوبة أدناه وتأكد من سريان بطاقة الرقم القومي.",
            f"تحقق من أحدث الشروط والتحديثات على موقع الجهة الرسمية ({top_r['source_name']}).",
        ]
        if top_r.get("prerequisites"):
            steps.insert(0, "تأكد أولًا من إتمام الخطوات السابقة المطلوبة: " + "، ".join(top_r["prerequisites"]))
        return {
            "understood_question": top_r["title"],
            "category": "paperwork",
            "direct_answer": f"{top_r['title']}: {top_r['summary'] or 'خدمة رسمية معتمدة ومسجلة في دليل RULE BRIDGE.'}",
            "cases_breakdown": cases,
            "required_documents": list(top_r["required_documents"]),
            "steps": steps,
            "fees_and_timing": "تُحدد الرسوم ومواعيد الاستلام وفق اللائحة السارية للجهة المختصة وقت التقديم.",
            "warnings_and_tips": [
                f"الجهة الرسمية: {top_r['source_name']}" + (f" — الخط الساخن: {top_r['source_hotline']}" if top_r.get("source_hotline") else ""),
                "استخدم أداة الفحص الذاتي داخل بطاقة الخدمة لتعليم الأوراق الجاهزة معك فورًا.",
            ],
            "official_links": links,
            "follow_up_questions": [
                f"هل توجد خطوات سابقة قبل التقديم على {top_r['service']}؟",
                "إزاي أتأكد إن أوراقي جاهزة بالكامل قبل ما أروح الجهة؟",
                "إيه البوابة الحكومية الرسمية للتقديم أونلاين؟",
            ],
        }

    # 4) حالة الشركات الموثّقة B2B
    if is_company_q and not is_cv_q and not is_interview_q:
        comps = matched_companies or top_companies
        cases = [
            {
                "title": f"{c['name']} ({c['city']})",
                "details": (
                    f"القطاع: {c['sector']} | الحجم: {c['company_size']} | "
                    f"وظائف وتدريبات مفتوحة الآن: {c['open_jobs_count']}"
                    + (f" | سياسة ذوي الهمم: {c['pwd_policy']}" if c.get("pwd_policy") else "")
                ),
            }
            for c in comps[:4]
        ]
        links = [{"label": c["name"], "url": c["website"]} for c in comps if c.get("website")]
        return {
            "understood_question": f"الشركات والمؤسسات الموثّقة في مصر المرتبطة بـ «{q}»",
            "category": "companies",
            "direct_answer": (
                f"يوجد حاليًا {len(comps)} شركات موثّقة مطابقة على بوابة الشركات في RULE BRIDGE "
                "مع عرض الوظائف والتدريبات المفتوحة وموقع المقر على الخريطة وإمكانية التقديم السريع."
            ),
            "cases_breakdown": cases,
            "required_documents": [
                "سيرة ذاتية ATS محدثة (يمكن توليدها مباشرة من حسابك على RULE BRIDGE)",
                "شهادة اجتياز اختبار المهارات برمز QR لرفع درجة الملاءمة (Hiring Fit Score)",
            ],
            "steps": [
                "افتح صفحة الشركة من بوابة الشركات الموثّقة واستعرض الوظائف والتدريبات المفتوحة.",
                "اجتز اختبار المهارات المخصص للوظيفة للحصول على شهادة QR موثّقة تُرفق تلقائيًا بطلبك.",
                "قدّم بضغطة واحدة وتابع حالة الطلب وموعد المقابلة ومسـوغات التعيين من لوحة التحكم.",
            ],
            "fees_and_timing": "التقديم والاختبارات وإصدار شهادات الـ QR مجانية بالكامل على المنصة",
            "warnings_and_tips": [
                "الشركات الموثّقة على المنصة تستخدم درجة الملاءمة الكلية (المهارات + اختبار QR + جاهزية مسوغات التعيين) لترتيب المرشحين.",
            ],
            "official_links": links,
            "follow_up_questions": [
                "إيه الوظائف المفتوحة للطلاب والتدريبات المجانية في الشركات الموثّقة؟",
                "إزاي أرفع درجة الملاءمة (Hiring Fit Score) عند التقديم؟",
                "إيه مسوغات التعيين المطلوبة بعد القبول في الشركة؟",
            ],
        }

    # 5) حالة المسارات المهنية والوظائف والسيرة الذاتية والمقابلات والرواتب
    if is_career_or_job_q:
        top_career = career_candidates[0] if career_candidates else None
        category = "jobs" if (matched_jobs and not top_career and not is_cv_q and not is_interview_q) else "career"
        personal_prefix = ""
        if user_summary:
            u_skills = user_summary.get("skills") or []
            personal_prefix = (
                f"بناءً على ملفك ({user_summary['full_name']} — {user_summary['city']}"
                + (f"، مهاراتك المسجلة: {', '.join(u_skills[:5])}" if u_skills else "")
                + "): "
            )

        if is_cv_q:
            return {
                "understood_question": "إعداد سيرة ذاتية احترافية متوافقة مع أنظمة ATS للسوق المصري",
                "category": "career",
                "direct_answer": (
                    personal_prefix
                    + "لضمان اجتياز السيرة الذاتية لأنظمة الفرز الآلي (ATS) في الشركات المصرية، اجعلها في صفحة واحدة "
                    "(لحديثي التخرج) بخط واضح بدون جداول معقدة، مع إبراز الكلمات المفتاحية للوظيفة والمشاريع العملية "
                    "وشهادات الـ QR الموثّقة — ويمكنك توليدها تلقائيًا من أداة مولّد الـ CV داخل RULE BRIDGE."
                ),
                "cases_breakdown": [
                    {"title": "البيانات الأساسية والملخص المهني", "details": "الاسم، المدينة، الهاتف، البريد الاحترافي، روابط LinkedIn وGitHub/Portfolio، وملخص من 3 أسطر مخصص للمسمى الوظيفي."},
                    {"title": "المهارات والمشاريع العملية (أهم قسم لحديثي التخرج)", "details": "اذكر 2 إلى 3 مشاريع حقيقية بنتائج قابلة للقياس والأدوات المستخدمة، بدل الاكتفاء بسرد أسماء الكورسات."},
                    {"title": "الشهادات الموثّقة والتدريبات", "details": "أرفق رموز شهادات QR التي اجتزتها على RULE BRIDGE والتدريبات المجانية (مثل ITI / DEPI / NTI)."},
                ],
                "required_documents": [
                    "روابط أعمالك ومشاريعك (GitHub / Behance / Portfolio)",
                    "رموز شهادات الاختبارات الفنية الموثّقة برمز QR",
                ],
                "steps": [
                    "حدّث مهاراتك ومؤهلك داخل ملفك الشخصي على RULE BRIDGE.",
                    "افتح أداة توليد السيرة الذاتية ATS واختر الوظيفة أو المسار المستهدف.",
                    "أضف 2 إلى 3 مشاريع عملية قابلة للعرض وراجع درجة ATS المستهدفة (75% فأكثر).",
                    "صدّر الـ CV وقدّم به على الوظائف المتاحة مع شهادة اختبار QR.",
                ],
                "fees_and_timing": "مولّد السيرة الذاتية ATS مجاني بالكامل داخل المنصة ويُنشئ النسخة خلال ثوانٍ",
                "warnings_and_tips": [
                    "تجنب وضع صورة شخصية أو أعمدة متداخلة في سيرة ATS للشركات التقنية والمتعددة الجنسيات.",
                    "خصّص المسمى الوظيفي والمهارات العليا لكل وظيفة تتقدم لها.",
                ],
                "official_links": [
                    {"label": "وظائف مصر على Wuzzuf", "url": "https://wuzzuf.net/search/jobs/?a=hpb"},
                    {"label": "وظائف مصر على LinkedIn", "url": "https://www.linkedin.com/jobs/search/?location=Egypt"},
                ],
                "follow_up_questions": [
                    "إيه أهم الأسئلة في المقابلات الفنية ومقابلات الـ HR؟",
                    "إيه الوظائف المتاحة للطلاب أو شغل أونلاين حاليًا؟",
                    "إزاي أختبر مهاراتي وأطلع شهادة QR؟",
                ],
            }

        if is_interview_q:
            return {
                "understood_question": "الاستعداد لمقابلات العمل (HR والمقابلة الفنية) في الشركات المصرية",
                "category": "career",
                "direct_answer": (
                    personal_prefix
                    + "النجاح في مقابلات التوظيف في مصر يعتمد على 3 محاور: إجابة منظمة بطريقة STAR لأسئلة الـ HR، "
                    "شرح عملي عميق لمشروع حقيقي قمت به، ومعرفة جيدة بمنتجات الشركة وتوقعات الراتب في السوق."
                ),
                "cases_breakdown": [
                    {"title": "مقابلة الـ HR (السلوكية)", "details": "استعد لسؤال «كلمني عن نفسك» في 90 ثانية، نقاط القوة والتطور، سبب اختيار الشركة، والراتب المتوقع بنطاق منطقي."},
                    {"title": "المقابلة الفنية (Technical)", "details": "راجع أساسيات تخصصك عبر اختبارات RULE BRIDGE، وكن مستعدًا لشرح قراراتك التقنية في مشاريعك خطوة بخطوة."},
                    {"title": "الأسئلة الذكية في نهاية المقابلة", "details": "اسأل عن شكل الفريق، مهام أول 90 يومًا، ومعايير النجاح في الدور الوظيفي."},
                ],
                "required_documents": [
                    "نسخة محدثة من الـ CV ورابط معرض الأعمال/GitHub",
                    "كود شهادة اختبار QR لإثبات جاهزيتك الفنية أمام المحاور",
                ],
                "steps": [
                    "ادرس صفحة الشركة الموثّقة ومنتجاتها وبيئة العمل قبل المقابلة بيومين.",
                    "حل اختبار المهارات المخصص للوظيفة على المنصة لتجربة أسئلة الشركة الفعلية.",
                    "تدرّب على شرح مشروعين عمليين: المشكلة، الحل، والأثر الناتج.",
                    "تابع ملاحظات مسؤول التوظيف وموعد المقابلة من الإشعارات داخل لوحة التحكم.",
                ],
                "fees_and_timing": "مراجعة سريعة منظمة لمدة 3 إلى 5 أيام قبل المقابلة ترفع فرص القبول بشكل ملحوظ",
                "warnings_and_tips": [
                    "اختبر الإنترنت والكاميرا والميكروفون قبل المقابلة الأونلاين بـ 15 دقيقة.",
                    "بعد القبول، ابدأ فورًا بتجهيز مسوغات التعيين الـ 8 حتى لا يتأخر استلامك للعمل.",
                ],
                "official_links": [
                    {"label": "وظائف مصر على Wuzzuf", "url": "https://wuzzuf.net/search/jobs/?a=hpb"},
                    {"label": "وظائف مصر على LinkedIn", "url": "https://www.linkedin.com/jobs/search/?location=Egypt"},
                ],
                "follow_up_questions": [
                    "إزاي أعمل سيرة ذاتية ATS قوية قبل التقديم؟",
                    "إيه متوسط الرواتب لوظائف البرمجة والمحاسبة في مصر؟",
                    "إيه مسوغات التعيين المطلوبة بعد اجتياز المقابلة؟",
                ],
            }

        if top_career:
            langs = [item["name"] for item in top_career.get("languages", [])]
            roadmap_steps = [f"{r['title']}: {r['detail']}" for r in top_career.get("roadmap", [])]
            cases: List[Dict[str, str]] = []
            for j in matched_jobs[:3]:
                mode_lbl = "تدريب مجاني" if j["is_free_training"] else j["work_mode"]
                cases.append(
                    {
                        "title": f"{j['title']} — {j['company_name']}",
                        "details": f"المدينة: {j['city']} | النمط: {mode_lbl} | الراتب/المزايا: {j['salary_range'] or 'يُحدد بالمقابلة'}",
                    }
                )
            if not cases:
                for comp in top_career.get("companies", [])[:3]:
                    cases.append({"title": comp["name"], "details": f"{comp['sector']} — {comp['location']}"})
            links = [
                {"label": jb["label"], "url": jb["url"]}
                for jb in top_career.get("job_boards", [])[:4]
                if jb.get("url")
            ]
            salary_note = ""
            if matched_jobs and matched_jobs[0].get("salary_range"):
                salary_note = f" نطاق الرواتب الظاهر في الفرص الحالية على المنصة يبدأ حول: {matched_jobs[0]['salary_range']}."
            return {
                "understood_question": f"المسار المهني والفرص المتاحة لوظيفة: {top_career['title']}",
                "category": category,
                "direct_answer": (
                    personal_prefix
                    + f"{top_career['summary']} يتوفر حاليًا {len(matched_jobs)} فرصة/تدريب مطابقة على المنصة "
                    f"مع خارطة كورسات يوتيوب مدمجة واختبار مهارات بشهادة QR." + salary_note
                ),
                "cases_breakdown": cases,
                "required_documents": [f"مهارة أساسية: {ln}" for ln in langs[:6]],
                "steps": roadmap_steps[:5] or [
                    "اتبع خارطة الكورسات المجانية المدمجة على المنصة وأنجز مشروعين عمليين.",
                    "اجتز اختبار المهارات واحصل على شهادة QR موثّقة.",
                    "أنشئ سيرة ذاتية ATS وقدّم على الوظائف المفتوحة.",
                ],
                "fees_and_timing": (
                    "الكورسات والاختبارات وشهادات QR مجانية على RULE BRIDGE — "
                    "فترة التأهيل للوصول لمستوى مبتدئ جاهز للتوظيف تتراوح عادة بين 3 و6 أشهر حسب التفرغ."
                ),
                "warnings_and_tips": [
                    f"المؤهلات المناسبة: {top_career.get('qualifications_text', 'متاح حسب المهارات والمشاريع العملية.')}",
                    "التدريبات المجانية الحكومية والخاصة (مثل ITI وDEPI وNTI) تمنحك دفعة قوية جدًا في السوق المصري.",
                ],
                "official_links": links,
                "follow_up_questions": [
                    f"إيه الوظائف والتدريبات المجانية المفتوحة لـ {top_career['title']}؟",
                    "إزاي أعمل سيرة ذاتية ATS قوية للمسار ده؟",
                    "إيه مسوغات التعيين المطلوبة لما أتقبل في الشركة؟",
                ],
            }

        # وظائف / تدريبات عامة بناءً على SQLite الحي (طلاب / أونلاين / ذوي همم / تدريبات مجانية / رواتب)
        jobs_list = matched_jobs or []
        stats = ctx.get("jobs_stats", {})
        cases = [
            {
                "title": f"{j['title']} — {j['company_name']}",
                "details": f"{j['city']} | {'تدريب مجاني' if j['is_free_training'] else j['work_mode']} | {j['salary_range'] or 'يُحدد بالمقابلة'}",
            }
            for j in jobs_list[:4]
        ]
        if not cases:
            cases = [
                {"title": "الوظائف والتدريبات النشطة على المنصة", "details": f"يوجد {stats.get('total_active', 0)} فرصة نشطة: {stats.get('free_trainings', 0)} تدريبات مجانية، {stats.get('remote', 0)} فرص أونلاين، {stats.get('student_friendly', 0)} للطلاب، و{stats.get('pwd_friendly', 0)} مناسبة لذوي الهمم."},
                {"title": "متوسطات سوق العمل المصري", "details": "تتفاوت الرواتب حسب الخبرة والتخصص: حديثو التخرج في البرمجة والبيانات عادة بين 12,000 و25,000 ج، والمحاسبة والموارد البشرية والتصميم ودعم العملاء عادة بين 7,000 و16,000 ج مع نمو سريع بالخبرة واللغة."},
            ]
        return {
            "understood_question": f"استفسار التوظيف والتأهيل المهني: {q}",
            "category": "jobs",
            "direct_answer": (
                personal_prefix
                + f"يوجد حاليًا {stats.get('total_active', 0)} وظيفة وتدريب مجاني نشط على RULE BRIDGE "
                f"(منها {stats.get('free_trainings', 0)} تدريب مجاني و{stats.get('remote', 0)} أونلاين و{stats.get('student_friendly', 0)} للطلاب). "
                "يمكنك الفلترة حسب التخصص والمدينة والتقديم مباشرة بشهادة QR وسيرة ذاتية ATS."
            ),
            "cases_breakdown": cases,
            "required_documents": [
                "سيرة ذاتية ATS محدثة",
                "شهادة اجتياز اختبار المهارات برمز QR من المنصة",
                "مسوغات التعيين الـ 8 (تُجهز فور الترشيح أو القبول)",
            ],
            "steps": [
                "افتح تبويب الوظائف واختر الفلتر المناسب (طلاب / أونلاين / ذوي الهمم / تدريبات مجانية).",
                "شاهد كورسات الخبرة المطلوبة مباشرة من مشغّل الكورسات المدمج.",
                "اجتز اختبار المهارات واحصل على شهادة QR وقدّم بضغطة واحدة.",
            ],
            "fees_and_timing": "كل خدمات البحث عن وظائف والتدريبات المجانية واختبارات الـ QR مجانية بالكامل على RULE BRIDGE",
            "warnings_and_tips": [
                "اكتب مؤهلك ومهاراتك (مثل: خريج تجارة واعرف Excel) لتحصل على نسبة تطابق % لكل مسار مهني.",
            ],
            "official_links": [
                {"label": "بوابة الوظائف الحكومية المصرية", "url": "https://jobs.caoa.gov.eg"},
                {"label": "وزارة العمل المصرية", "url": "https://www.labour.gov.eg"},
                {"label": "وظائف مصر على Wuzzuf", "url": "https://wuzzuf.net/search/jobs/?a=hpb"},
            ],
            "follow_up_questions": [
                "إيه التدريبات المجانية المفتوحة حاليًا بشهادة في مصر؟",
                "إيه الوظائف المناسبة للطلاب أو أونلاين؟",
                "إيه مسوغات التعيين المطلوبة عند القبول في وظيفة؟",
            ],
        }

    # 6) استفسار عام أو غير مسجل بعد -> توجيه صادق مع روابط .gov.eg وتنبيه ربط Gemini المجاني
    portal_links: List[Dict[str, str]] = [
        {"label": p["name"], "url": p["url"]} for p in matched_portals[:3]
    ]
    if not portal_links:
        portal_links.append({"label": "بوابة مصر الرقمية (الخدمات الحكومية)", "url": "https://digital.gov.eg"})
    portal_links.append(
        {
            "label": f"بحث مباشر في المواقع الحكومية المصرية (.gov.eg) عن «{q}»",
            "url": f"https://www.google.com/search?q={quote_plus(q + ' مصر الاوراق المطلوبة site:gov.eg')}",
        }
    )

    general_cases: List[Dict[str, str]] = [
        {
            "title": "البحث في البوابات الحكومية المصرية الرسمية",
            "details": "استخدم رابط البحث المباشر في نطاق .gov.eg وبوابة مصر الرقمية أدناه للوصول إلى أحدث قرار أو إجراء صادر من الجهة المختصة.",
        },
        {
            "title": "تفعيل الذكاء الاصطناعي الحي (Gemini مجانًا) لأي سؤال مفتوح",
            "details": "بإضافة مفتاح Gemini API المجاني من Google AI Studio داخل إعدادات الذكاء الاصطناعي (موديل gemini-helium)، سيجيب النظام حيًا مع بحث Google Search على أي سؤال مفتوح خارج الأدلة الـ 25 المدمجة.",
        },
    ]

    return {
        "understood_question": f"استفسار عام: {q}",
        "category": "general",
        "direct_answer": (
            f"فهمت سؤالك حول «{q}». لم يطابق الاستفسار أحد الأدلة الـ 25 المسجلة حاليًا بشكل مباشر في الوضع المدمج بدون مفتاح API، "
            "لكننا جهزنا لك البوابات المصرية الرسمية الأقرب ورابط بحث مباشر داخل نطاق .gov.eg. "
            "وللحصول على إجابات حية فورية لأي سؤال مفتوح تمامًا مع توثيق Google Search، يمكنك ربط مفتاح Gemini المجاني (gemini-helium) من إعدادات الذكاء الاصطناعي."
        ),
        "cases_breakdown": general_cases,
        "required_documents": [
            "بطاقة الرقم القومي السارية (مستند أساسي مشترك في أغلب الإجراءات المصرية)",
            "أي مستند يثبت الصفة أو الواقعة محل الطلب بحسب الجهة المختصة",
        ],
        "steps": [
            "افتح رابط البحث الحكومي المباشر (.gov.eg) أو بوابة مصر الرقمية أدناه للتحقق من الجهة المختصة.",
            "أعد صياغة السؤال باسم الإجراء المصري المباشر (مثل: تغيير بيانات البطاقة، بدل فاقد، جواز سفر، كعب عمل، نقل ملكية سيارة).",
            "أو أضف مفتاح Gemini المجاني من Google AI Studio في إعدادات AI لتفعيل التحليل الحي لأي موضوع.",
        ],
        "fees_and_timing": "تتحدد الرسوم والمواعيد حسب الجهة الرسمية المختصة بالإجراء",
        "warnings_and_tips": [
            "تجنب الاعتماد على الصفحات غير الرسمية؛ تحقق دائمًا من النطاقات الحكومية المصرية (.gov.eg).",
            "مفتاح Gemini API المجاني (gemini-helium) يمنحك إجابات حية دقيقة على أي سؤال مفتوح فور تفعيله.",
        ],
        "official_links": portal_links,
        "follow_up_questions": [
            "إيه الأوراق المطلوبة لتغيير بيانات البطاقة؟",
            "إيه مسوغات التعيين الكاملة في مصر؟",
            "إزاي أطلع جواز سفر مستعجل؟",
        ],
    }


# ---------------------------------------------------------------------------
# 6) التطهير النهائي وضمان العقد الموحد (Strict Output Sanitizer)
# ---------------------------------------------------------------------------


def _sanitize_ai_response(
    raw_data: Dict[str, Any],
    question: str,
    ctx: Dict[str, Any],
    engine_used: str,
    engine_label: str,
    model_used: str,
    is_live_ai: bool,
    latency_ms: int,
    grounding_sources: Optional[List[Dict[str, str]]] = None,
    fallback_used: bool = False,
    fallback_reason: str = "",
) -> Dict[str, Any]:
    allowed_cats = {"paperwork", "career", "jobs", "onboarding", "companies", "general"}
    category = str(raw_data.get("category") or "general").strip().lower()
    if category not in allowed_cats:
        category = "general"

    cases_clean: List[Dict[str, str]] = []
    for item in raw_data.get("cases_breakdown") or []:
        if isinstance(item, dict):
            t = strip_emojis(item.get("title", ""))
            d = strip_emojis(item.get("details", ""))
            if t or d:
                cases_clean.append({"title": t[:180], "details": d[:700]})

    docs_clean: List[str] = []
    for item in raw_data.get("required_documents") or []:
        if isinstance(item, dict):
            val = strip_emojis(item.get("label") or item.get("name") or "")
        else:
            val = strip_emojis(item)
        if val and val not in docs_clean:
            docs_clean.append(val[:260])

    steps_clean: List[str] = []
    for item in raw_data.get("steps") or []:
        val = strip_emojis(item)
        if val:
            steps_clean.append(val[:360])

    tips_clean: List[str] = []
    for item in raw_data.get("warnings_and_tips") or []:
        val = strip_emojis(item)
        if val and val not in tips_clean:
            tips_clean.append(val[:360])

    follow_clean: List[str] = []
    for item in raw_data.get("follow_up_questions") or []:
        val = strip_emojis(item)
        if val and val not in follow_clean:
            follow_clean.append(val[:180])

    # تطهير الروابط ومنع أي رابط وهمي أو غير آمن + دمج روابط Google Search Grounding
    links_clean: List[Dict[str, str]] = []
    seen_urls: Set[str] = set()

    def _append_safe_link(label: Any, url: Any) -> None:
        u = str(url or "").strip()
        if not u or u in seen_urls or not is_safe_output_url(u):
            return
        seen_urls.add(u)
        lbl = strip_emojis(label) or (urlparse(u).hostname or u)
        links_clean.append({"label": lbl[:160], "url": u})

    for item in raw_data.get("official_links") or []:
        if isinstance(item, dict):
            _append_safe_link(item.get("label") or item.get("title"), item.get("url"))

    sanitized_grounding: List[Dict[str, str]] = []
    seen_g: Set[str] = set()
    for item in grounding_sources or []:
        if isinstance(item, dict):
            u = str(item.get("url") or "").strip()
            if u and u not in seen_g and is_safe_output_url(u):
                seen_g.add(u)
                lbl = strip_emojis(item.get("label") or item.get("title")) or (urlparse(u).hostname or u)
                entry = {"label": lbl[:160], "url": u}
                sanitized_grounding.append(entry)
                _append_safe_link(lbl, u)

    # ضمان وجود بوابة رسمية مصرية واحدة على الأقل عند غياب الروابط
    if not links_clean and ctx.get("matched_portals"):
        for p in ctx["matched_portals"][:2]:
            _append_safe_link(p["name"], p["url"])

    matched_rules_summary = [
        {
            "rule_id": r["rule_id"],
            "title": strip_emojis(r["title"]),
            "domain": r["domain"],
            "domain_label": DOMAIN_LABELS.get(r["domain"], r["domain"]),
            "source_name": strip_emojis(r["source_name"]),
            "source_url": r["source_url"] if is_safe_output_url(r.get("source_url", "")) else "",
        }
        for r in (ctx.get("matched_rules") or [])[:4]
    ]

    matched_jobs_summary = [
        {
            "id": j["id"],
            "career_id": j["career_id"],
            "title": strip_emojis(j["title"]),
            "company_name": strip_emojis(j["company_name"]),
            "city": strip_emojis(j["city"]),
            "work_mode": j["work_mode"],
            "salary_range": strip_emojis(j.get("salary_range", "")),
            "is_free_training": bool(j.get("is_free_training")),
        }
        for j in (ctx.get("matched_jobs") or [])[:4]
    ]

    return {
        "understood_question": strip_emojis(raw_data.get("understood_question") or question),
        "category": category,
        "direct_answer": strip_emojis(raw_data.get("direct_answer") or ""),
        "cases_breakdown": cases_clean,
        "required_documents": docs_clean,
        "steps": steps_clean,
        "fees_and_timing": strip_emojis(raw_data.get("fees_and_timing") or ""),
        "warnings_and_tips": tips_clean,
        "official_links": links_clean,
        "follow_up_questions": follow_clean[:4],
        "matched_rules": matched_rules_summary,
        "matched_jobs": matched_jobs_summary,
        "grounding_sources": sanitized_grounding,
        "engine_used": engine_used,
        "engine_label": strip_emojis(engine_label),
        "model_used": strip_emojis(model_used),
        "is_live_ai": bool(is_live_ai),
        "fallback_used": bool(fallback_used),
        "fallback_reason": strip_emojis(fallback_reason),
        "latency_ms": max(0, int(latency_ms)),
        "disclaimer": ADVISORY_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# 7) نقاط الدخول العامة (ask_ai & analyze_search_query)
# ---------------------------------------------------------------------------


def ask_ai(
    db: Session,
    question: str,
    history: Optional[List[Dict[str, str]]] = None,
    mode: str = "auto",
    current_user: Optional[UserProfile] = None,
    domain_filter: Optional[str] = None,
    client_ip: str = "",
) -> Dict[str, Any]:
    """
    يجيب عن أي سؤال للمستخدم عبر بنية الذكاء الهجينة:
      - RAG حي من قاعدة البيانات SQLite + 25+ دليلًا مصريًا
      - كاش TTL لمدة 30 دقيقة + محدد سرعة لكل IP لحماية الحصة بعد النشر
      - استدعاء Gemini Interactions API (مع Failover تلقائي للموديلات السريعة) / OpenAI-compat / Ollama
      - رجوع تلقائي سلس إلى العقل المصري المدمج بدون أي أعطال
    """
    t0 = time.monotonic()
    q = (question or "").strip()
    if not q:
        raise HTTPException(status_code=422, detail="يرجى كتابة سؤالك أولًا.")

    ctx = retrieve_platform_context(
        db,
        question=q,
        domain_filter=domain_filter,
        current_user=current_user,
    )

    eff, _ = _effective_config()
    force_builtin = mode == "builtin" or eff.get("provider") == "builtin"
    ollama_ok = False
    if not force_builtin and eff.get("provider") == "ollama":
        ollama_ok, _ = _probe_ollama(eff["ollama_url"])
    elif not force_builtin and eff.get("provider") == "auto" and not eff.get("gemini_api_key") and not eff.get("openai_api_key"):
        ollama_ok, _ = _probe_ollama(eff["ollama_url"])

    if force_builtin:
        active_engine, active_label, active_model, is_live_ai = (
            "builtin",
            "المحرك المصري الذكي المدمج (RAG + 25 دليل رسمي)",
            "rule-bridge-egypt-rag-4.1",
            False,
        )
    else:
        active_engine, active_label, active_model, is_live_ai = _resolve_active_engine(
            eff, ollama_available=ollama_ok
        )

    cache_key = ""
    if is_live_ai and not history:
        key_seed = eff.get("gemini_api_key", "") if active_engine == "gemini" else eff.get("openai_api_key", "")
        key_fp = hashlib.sha256(key_seed.encode("utf-8")).hexdigest()[:8] if key_seed else "none"
        uid = current_user.id if current_user is not None else "guest"
        cache_key = f"{active_engine}:{active_model}:{key_fp}:{mode}:{domain_filter or ''}:{uid}:{normalize_ar(q)}"
        cached_entry = _AI_RESPONSE_CACHE.get(cache_key)
        if cached_entry and (time.monotonic() - cached_entry[0]) < _AI_CACHE_TTL_SECONDS:
            cached_copy = dict(cached_entry[1])
            cached_copy["latency_ms"] = max(1, int((time.monotonic() - t0) * 1000))
            return cached_copy

    parsed_llm: Optional[Dict[str, Any]] = None
    grounding_links: List[Dict[str, str]] = []
    fallback_used = False
    fallback_reason = ""
    used_model = active_model
    used_label = active_label

    if is_live_ai:
        if not _check_rate_limit(client_ip):
            fallback_used = True
            fallback_reason = "تم الوصول للحد المؤقت لاستدعاءات الذكاء الحي — تم الرد بالمحرك المدمج الفوري."
        else:
            sys_inst = _build_system_instruction()
            user_prompt = _build_user_prompt(q, ctx["context_text"], history=history, mode=mode)
            if active_engine == "gemini":
                parsed_llm, grounding_links, err, actual_model = _call_gemini(
                    api_key=eff["gemini_api_key"],
                    model=eff["gemini_model"],
                    system_instruction=sys_inst,
                    user_prompt=user_prompt,
                    use_google_search=bool(eff.get("use_google_search", True)),
                    api_keys=eff.get("gemini_api_keys"),
                )
                if parsed_llm is not None:
                    used_model = actual_model
                    used_label = f"Gemini AI ({actual_model})"
                else:
                    fallback_used = True
                    fallback_reason = err or "تعذر الحصول على رد من Gemini"
            elif active_engine == "openai_compat":
                parsed_llm, err = _call_openai_compat(
                    base_url=eff["openai_base_url"],
                    api_key=eff["openai_api_key"],
                    model=eff["openai_model"],
                    system_instruction=sys_inst,
                    user_prompt=user_prompt,
                )
                if parsed_llm is None:
                    fallback_used = True
                    fallback_reason = err or "تعذر الحصول على رد من المزود الخارجي"
            elif active_engine == "ollama":
                parsed_llm, err = _call_ollama(
                    ollama_url=eff["ollama_url"],
                    model=eff["ollama_model"],
                    system_instruction=sys_inst,
                    user_prompt=user_prompt,
                )
                if parsed_llm is None:
                    fallback_used = True
                    fallback_reason = err or "تعذر الحصول على رد من Ollama"

    if parsed_llm is not None:
        final_resp = _sanitize_ai_response(
            raw_data=parsed_llm,
            question=q,
            ctx=ctx,
            engine_used=active_engine,
            engine_label=used_label,
            model_used=used_model,
            is_live_ai=True,
            latency_ms=int((time.monotonic() - t0) * 1000),
            grounding_sources=grounding_links,
            fallback_used=False,
            fallback_reason="",
        )
        if cache_key:
            if len(_AI_RESPONSE_CACHE) >= _AI_CACHE_MAX_ITEMS:
                oldest_k = min(_AI_RESPONSE_CACHE.items(), key=lambda kv: kv[1][0])[0]
                _AI_RESPONSE_CACHE.pop(oldest_k, None)
            _AI_RESPONSE_CACHE[cache_key] = (time.monotonic(), dict(final_resp))
        return final_resp

    builtin_data = _builtin_smart_answer(q, ctx, mode=mode)
    return _sanitize_ai_response(
        raw_data=builtin_data,
        question=q,
        ctx=ctx,
        engine_used="builtin",
        engine_label="المحرك المصري الذكي المدمج (RAG + 25 دليل رسمي)",
        model_used="rule-bridge-egypt-rag-4.1",
        is_live_ai=False,
        latency_ms=int((time.monotonic() - t0) * 1000),
        grounding_sources=[],
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
    )


def analyze_search_query(
    db: Session,
    query: str,
    domain_filter: Optional[str] = None,
    current_user: Optional[UserProfile] = None,
    allow_live_llm: bool = True,
    client_ip: str = "",
) -> Optional[Dict[str, Any]]:
    """
    يُستدعى داخل البحث الذكي الموحد (/api/guide/smart-search) عند وجود نص بحث:
      - إذا كان allow_live_llm=True ومزود AI حي مضبوط، يستدعيه مع الـ RAG.
      - وإلا ينفّذ العقل المصري المدمج لحظيًا بدون أي تأخير شبكي.
    """
    q = (query or "").strip()
    if not q:
        return None
    mode = "auto" if allow_live_llm else "builtin"
    if allow_live_llm:
        eff, _ = _effective_config()
        # في البحث الفوري، نتجنب فحص Ollama البطيء إلا إذا اختاره المستخدم صراحةً
        if eff.get("provider") == "auto" and not eff.get("gemini_api_key") and not eff.get("openai_api_key"):
            mode = "builtin"
    return ask_ai(
        db=db,
        question=q,
        history=None,
        mode=mode,
        current_user=current_user,
        domain_filter=domain_filter,
        client_ip=client_ip,
    )
