"""
NOVA 3.0 — مسؤول التوظيف الصوتي الذكي ومحرك الاختبارات الصوتية الكامل للمكفوفين
(RULE BRIDGE Enterprise v6.3 · Easy Way Development Team).

قدرات NOVA 3.0 المباشرة على Google Gemini Live & Gemini Interactions:
  1. Gemini Live 1 Native WebRTC (`POST /v1beta/interactions` + `auth_tokens`):
     - مكالمة صوتية حية بصوت مصري بشري 100% (`ar-eg-techagent-12` رجالي / `ar-eg-techagent-6` نسائي)
     - 7 أدوات حقيقية عبر DataChannel `"events"` (بحث وظائف حقيقية بالموقع والشركة،
       اختبار صوتي تفاعلي سؤالاً بسؤال للمكفوفين مع إصدار شهادة QR رسمية حقيقية،
       تقديم مباشر بالصوت يرفق الشهادة تلقائيًا، الأوراق الرسمية، متابعة الطلبات، وفتح أدوات المنصة)
  2. Direct Gemini Agentic Multi-Turn Chat (`POST /v1/interactions` + Native Function Calling)
  3. Studio Egyptian Neural TTS (`POST /v1beta/interactions` — `gemini-3.8-flash-lite-tts`)
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import re
import secrets
import struct
import wave
from collections import OrderedDict
from typing import Any, Dict, Iterator, List, Optional, Tuple

import httpx
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CustomJobQuestion, ExamAttempt, GeneratedExam, JobApplication, TeamMember, UserProfile
from ..schemas import AiExamSubmitIn, JobApplyIn
from . import ai_studio as ai_studio_service
from . import guide as guide_service
from . import jobs as jobs_service
from . import live_jobs as live_jobs_service
from . import nova_memory as nova_memory_service
from . import team as team_service
from .ai_engine import (
    GEMINI_INTERACTIONS_URL,
    _MODEL_COOLDOWN_UNTIL,
    _extract_gemini_steps,
    get_gemini_runtime_credentials,
    get_gemini_runtime_key_pool,
    mark_gemini_key_cooldown,
    mark_gemini_model_cooldown,
    strip_emojis,
)
from .careers import match_career
from .exams import _questions_for_career

GEMINI_V1BETA_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_LIVE_MODEL = "gemini-live-1"
GEMINI_TTS_MODELS = ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts")

NOVA_VOICES: Dict[str, Dict[str, str]] = {
    "male": {
        "id": "ar-eg-advisor-6",
        "fallback_id": "ar-eg-advisor-7",
        "label": "صوت مصري رجالي جهوري (نوفا)",
        "language": "ar-EG",
    },
    "female": {
        "id": "ar-eg-techagent-6",
        "fallback_id": "ar-eg-advisor-11",
        "label": "صوت مصري نسائي (نوفا)",
        "language": "ar-EG",
    },
}


def _normalize_wav_loudness(raw_bytes: bytes, mime_type: str = "audio/wav", target_dbfs: float = -14.0) -> bytes:
    """يرفع ويوازن مستوى صوت ملفات WAV (16-bit PCM) لمستوى إذاعي واضح (-14 dBFS) بدون تشويش."""
    if not raw_bytes or "wav" not in (mime_type or "").lower():
        return raw_bytes
    try:
        with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            n_frames = wf.getnframes()
            if sampwidth != 2 or n_frames <= 0 or n_frames > 2_400_000:
                return raw_bytes
            frames = wf.readframes(n_frames)
        n_samples = len(frames) // 2
        if n_samples <= 0:
            return raw_bytes
        samples = struct.unpack(f"<{n_samples}h", frames)
        sq_sum = 0.0
        for s in samples:
            sq_sum += s * s
        rms = math.sqrt(sq_sum / n_samples)
        if rms < 40.0:
            return raw_bytes
        target_rms = 32768.0 * (10.0 ** (target_dbfs / 20.0))
        gain = min(3.4, max(0.85, target_rms / rms))
        if 0.96 <= gain <= 1.06:
            return raw_bytes
        ceiling = 30800.0
        out_samples = []
        for s in samples:
            val = s * gain
            if val > ceiling:
                val = ceiling + (32700.0 - ceiling) * math.tanh((val - ceiling) / 6000.0)
            elif val < -ceiling:
                val = -ceiling - (32700.0 - ceiling) * math.tanh((-val - ceiling) / 6000.0)
            iv = int(round(val))
            if iv > 32767:
                iv = 32767
            elif iv < -32768:
                iv = -32768
            out_samples.append(iv)
        out_buf = io.BytesIO()
        with wave.open(out_buf, "wb") as out_wf:
            out_wf.setnchannels(n_channels)
            out_wf.setsampwidth(2)
            out_wf.setframerate(framerate)
            out_wf.writeframes(struct.pack(f"<{n_samples}h", *out_samples))
        return out_buf.getvalue()
    except Exception:
        return raw_bytes

_AR_LETTERS = ("أ", "ب", "ج", "د")

_TTS_CACHE: "OrderedDict[str, Tuple[bytes, str]]" = OrderedDict()
_TTS_CACHE_MAX = 24

# كلمات عامة لا تُستخدم كاسم وظيفة ضيّق حتى لا تعيد 0 وظائف عند قول "اظهرلي الوظائف في الشات"
_GENERIC_JOB_PHRASES = {
    "وظائف", "وظايف", "الوظائف", "الوظايف", "شغل", "الشغل", "فرص", "فرص عمل", "الفرص",
    "وظائف متاحة", "وظايف متاحة", "الوظائف المتاحة", "الوظايف المتاحة",
    "وظائف مناسبة", "وظايف مناسبة", "وظائف مناسبة لي", "وظايف مناسبة لي", "مناسبة لي", "مناسب لي",
    "وظائف في الشات", "وظايف في الشات", "اظهرلي الوظائف", "اظهرلي الوظايف", "اعرضلي الوظائف",
    "ذوي الهمم", "ذوى الهمم", "لذوي الهمم", "مكفوفين", "للمكفوفين", "المكفوفين", "اعاقة", "إعاقة",
    "أونلاين", "اونلاين", "عن بعد", "عن بُعد", "من البيت", "remote", "online",
    "طلاب", "للطلاب", "طالب", "تدريب مجاني", "تدريبات مجانية",
    "jobs", "job", "all", "all jobs", "available jobs", "open jobs", "suitable jobs", "show jobs",
}


# ---------------------------------------------------------------------------
# 1) تعريف أدوات RULE BRIDGE الـ 7 الحقيقية (مشتركة بين Gemini Live و Gemini Chat)
# ---------------------------------------------------------------------------

NOVA_TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "name": "search_real_jobs",
        "description": (
            "Search and DISPLAY real verified open jobs on screen/in chat from RULE BRIDGE Egypt and live global boards. "
            "ALWAYS call this immediately whenever the user asks to show jobs, find jobs, see jobs in chat, or asks what jobs fit them! "
            "Pass query='' (empty string) if user asks generally for available/suitable jobs without naming a specific title."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Specific job title or skill ONLY (e.g. 'Frontend', 'محاسب', 'QA', 'Flutter'). Leave empty '' if user just says 'show available jobs' or 'suitable jobs'.",
                },
                "pwd_only": {
                    "type": "boolean",
                    "description": "True if user asks for disability/blind/PwD-friendly jobs (ذوي الهمم / المكفوفين).",
                },
                "remote_only": {
                    "type": "boolean",
                    "description": "True if user asks for online / remote / work-from-home jobs.",
                },
                "student_only": {
                    "type": "boolean",
                    "description": "True if user asks for student / part-time jobs.",
                },
                "free_training_only": {
                    "type": "boolean",
                    "description": "True if user asks for free trainings / scholarships (DEPI, ITI, NTI, Orange).",
                },
            },
        },
    },
    {
        "type": "function",
        "name": "start_voice_exam",
        "description": (
            "Start a REAL interactive spoken exam (4 practical multiple-choice questions) for a job so the user (especially blind/visually impaired users) "
            "can answer all questions by voice and earn a REAL verified QR certificate (RB-CERT-...). "
            "Call this whenever the user says they want to take the exam first ('اعمل لي الاختبار الأول' / 'اختبرني بالصوت')."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "job_rank": {
                    "type": "integer",
                    "description": "1-based rank of the job from recently shown jobs (1 for الأولى, 2 for الثانية, 3 for الثالثة). Default 1.",
                },
                "job_title": {
                    "type": "string",
                    "description": "Optional specific job title if no job was listed yet.",
                },
            },
        },
    },
    {
        "type": "function",
        "name": "answer_voice_exam_question",
        "description": (
            "Record the user's spoken answer to the current voice exam question, check if it is correct, and either return the next question to read aloud "
            "OR grade the completed exam and issue a REAL verified QR certificate (RB-CERT-...) in the database! "
            "Map spoken answers to selected_option_index: 0 for أ / الأول / 1, 1 for ب / التاني / 2, 2 for ج / التالت / 3, 3 for د / الرابع / 4."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "exam_id": {
                    "type": "string",
                    "description": "The active exam_id returned by start_voice_exam (e.g. VEX-...).",
                },
                "selected_option_index": {
                    "type": "integer",
                    "description": "0-based index of the user's chosen option (0=أ, 1=ب, 2=ج, 3=د).",
                },
                "question_number": {
                    "type": "integer",
                    "description": "Optional 1-based question number being answered.",
                },
            },
            "required": ["selected_option_index"],
        },
    },
    {
        "type": "function",
        "name": "apply_to_job",
        "description": (
            "Submit a REAL job application on RULE BRIDGE on behalf of the signed-in user using their profile and automatically attaching all their verified QR certificates. "
            "Call this when the user says to apply ('قدّم لي فيها' / 'قدّم على الأولى')."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "job_rank": {
                    "type": "integer",
                    "description": "1-based rank of the job from recently listed jobs (default 1).",
                },
                "job_id": {
                    "type": "string",
                    "description": "Optional exact job ID such as JOB-101.",
                },
                "job_hint": {
                    "type": "string",
                    "description": "Optional company or job title mention.",
                },
            },
        },
    },
    {
        "type": "function",
        "name": "get_official_docs",
        "description": (
            "Look up official Egyptian government hiring paperwork & documents (كعب عمل، نموذج 111 كشف طبي، فيش وتشبيه جنائي، "
            "مسوغات التعيين الكاملة، برنت تأمينات، بطاقة رقم قومي، شهادة ميلاد، قيد جامعي، جواز سفر)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The document or procedure in Arabic."},
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "get_my_status",
        "description": "Check the signed-in user's real job applications, interview dates, and verified QR certificates count.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "open_platform_feature",
        "description": (
            "Show a quick action button to open a RULE BRIDGE tool: 'course' (AI Course Roadmap + YouTube Playlist), "
            "'exam' (Full Visual Exam page), 'cv' (Basic ATS CV Builder), 'docs' (Official Paperwork Guide), or 'dashboard'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "feature": {"type": "string", "enum": ["course", "exam", "cv", "docs", "dashboard", "team"]},
                "job_title": {"type": "string"},
                "query": {"type": "string"},
            },
            "required": ["feature"],
        },
    },
    {
        "type": "function",
        "name": "get_team_members",
        "description": (
            "Display the official Easy Way Development Team members who created RULE BRIDGE (with their photos, titles, and roles) in the chat. "
            "Call this whenever the user asks who built the project, about Easy Way team, or asks to show the team members."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "save_user_memory",
        "description": (
            "Persist an important career preference, target role, expected salary, learning goal, or accessibility preference into the user's long-term RULE BRIDGE memory "
            "so NOVA remembers it in future sessions. Call this when the user asks you to remember something or shares a clear career goal/salary/work preference."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": ["goal", "salary", "preference", "skill", "exam_note", "accessibility", "fact"],
                },
                "memory_key": {
                    "type": "string",
                    "description": "Short snake_case key such as 'career_goal', 'target_salary', 'work_mode_pref', 'preferred_city'.",
                },
                "content": {
                    "type": "string",
                    "description": "Concise Arabic summary of the fact to remember (never store passwords or national ID numbers).",
                },
            },
            "required": ["content"],
        },
    },
]


# ---------------------------------------------------------------------------
# 2) أدوات التنسيق والـ System Instruction الذكي الداعم للمكفوفين
# ---------------------------------------------------------------------------


def _clean_for_speech(text: str) -> str:
    t = strip_emojis(text or "")
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[*_`#~|•►▸▪■□●◆◇→←↔]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _first_name(user: Optional[UserProfile]) -> str:
    if not user or not (user.full_name or "").strip():
        return ""
    first = (user.full_name or "").strip().split()[0]
    if first.lower() in {"إدارة", "ادارة", "admin", "administrator", "مسؤول", "مسئول", "مدير", "system"}:
        return ""
    return first


def _platform_label_for_job(j: Dict[str, Any]) -> str:
    src = str(j.get("source_name") or "").strip()
    if src and src.lower() not in ("rule bridge", "rule bridge egypt", "local"):
        return f"موقع {src}"
    plats = j.get("platforms") or []
    if plats and isinstance(plats[0], dict) and plats[0].get("name"):
        return f"منصة RULE BRIDGE مصر ({plats[0]['name']})"
    return "منصة RULE BRIDGE مصر"


def _compact_job_card(j: Dict[str, Any], rank: int) -> Dict[str, Any]:
    plat_lbl = _platform_label_for_job(j)
    return {
        "rank": rank,
        "id": j.get("id", ""),
        "career_id": j.get("career_id", "frontend"),
        "title": j.get("title", ""),
        "company_name": j.get("company_name", ""),
        "city": j.get("city", ""),
        "salary_range": j.get("salary_range", ""),
        "work_mode_label": j.get("work_mode_label", ""),
        "is_pwd_friendly": bool(j.get("is_pwd_friendly")),
        "is_remote": bool(j.get("is_remote")),
        "is_student_friendly": bool(j.get("is_student_friendly")),
        "is_free_training": bool(j.get("is_free_training")),
        "pwd_support_note": j.get("pwd_support_note", ""),
        "already_applied": bool(j.get("already_applied")),
        "apply_url": j.get("apply_url", ""),
        "source_name": j.get("source_name", "RULE BRIDGE Egypt"),
        "platform_label": plat_lbl,
        "is_external": bool(j.get("is_external")) or str(j.get("id", "")).startswith("EXT-"),
    }


def _normalize_generic_query(raw_q: str) -> str:
    q = (raw_q or "").strip()
    if not q:
        return ""
    low = re.sub(r"[؟?!.,،]+", " ", q.lower()).strip()
    if low in _GENERIC_JOB_PHRASES:
        return ""
    stripped = low
    for phrase in sorted(
        (
            "عايز", "عايزة", "محتاج", "محتاجة", "بدور على", "أبحث عن", "ابحث عن",
            "دورلي على", "دور لي على", "اظهرلي", "أظهرلي", "اعرضلي", "اعرض لي",
            "وريني", "هاتلي", "شوفلي", "ممكن", "تقدر", "قولي", "قوللي", "لو سمحت",
            "في الشات", "على الشات", "ف الشات", "في المحادثة", "قدامي", "بالصوت",
            "الوظائف", "الوظايف", "وظائف", "وظايف", "وظيفة", "شغل", "الشغل", "فرص عمل", "فرص",
            "المتاحة", "متاحة", "المناسبة", "مناسبة", "المفتوحة", "مفتوحة", "حلوة", "كويسة",
            "وذوي الهمم", "لذوي الهمم", "ذوي الهمم", "ذوى الهمم",
            "والمكفوفين", "للمكفوفين", "المكفوفين", "مكفوفين", "كفيف", "ضعاف البصر",
            "أونلاين", "اونلاين", "عن بعد", "عن بُعد", "من البيت", "من المنزل",
            "والطلاب", "للطلاب", "الطلاب", "طالب", "تدريب مجاني", "تدريبات مجانية",
            "دلوقتي", "الآن", "الان", "ليا", "لي", "لنا", "يا نوفا", "نوفا", "nova",
        ),
        key=len,
        reverse=True,
    ):
        stripped = stripped.replace(phrase, " ")
    stop_toks = {"و", "في", "ف", "من", "على", "علي", "عن", "إلى", "الى", "مع", "ال", "وال", "لل", "لي", "يا", "ان", "إن"}
    tokens = [tok for tok in stripped.split() if tok not in stop_toks and len(tok) >= 2]
    cleaned = " ".join(tokens).strip()
    return cleaned if len(cleaned) >= 2 else ""


def _load_team_snapshot(db: Optional[Session]) -> List[Dict[str, Any]]:
    if db is None:
        return []
    try:
        team_service.ensure_seeded_team(db)
        rows = db.scalars(
            select(TeamMember)
            .where(TeamMember.is_active.is_(True))
            .order_by(TeamMember.sort_order.asc(), TeamMember.name_ar.asc())
        ).all()
        return [
            {
                "slug": r.slug,
                "member_code": r.member_code,
                "name_ar": r.name_ar,
                "name_en": r.name_en,
                "title_ar": r.title_ar,
                "title_en": r.title_en,
                "project_role": r.project_role,
                "photo_url": r.photo_url,
            }
            for r in rows
        ]
    except Exception:
        return []


def build_nova_system_instruction(
    current_user: Optional[UserProfile] = None,
    last_jobs: Optional[List[Dict[str, Any]]] = None,
    *,
    db: Optional[Session] = None,
    active_exam_id: Optional[str] = None,
    for_live_voice: bool = False,
) -> str:
    fname = _first_name(current_user) or "صديقي"
    user_skills: List[str] = []
    if current_user:
        try:
            user_skills = json.loads(current_user.skills_json or "[]")[:10]
        except Exception:
            user_skills = []

    profile_lines = []
    if current_user:
        profile_lines.append(f"- اسم المستخدم: {current_user.full_name} (نادِه بـ «يا {fname}» بودّ)")
        profile_lines.append(f"- الدور: {'مسؤول توظيف' if current_user.role == 'recruiter' else ('مدير النظام' if current_user.role == 'admin' else 'باحث عن عمل')}")
        if current_user.city:
            profile_lines.append(f"- المدينة: {current_user.city}")
        if current_user.headline:
            profile_lines.append(f"- المسمى الحالي: {current_user.headline}")
        if user_skills:
            profile_lines.append(f"- المهارات المسجلة: {', '.join(user_skills)}")
        if current_user.is_pwd:
            profile_lines.append("- المستخدم من ذوي الهمم — اجعل التجربة الصوتية كاملة وسلسة وواضحة جدًا بدون الحاجة لقراءة الشاشة.")
    else:
        profile_lines.append("- المستخدم زائر (غير مسجّل دخول بعد).")

    recent_jobs_ctx = ""
    if last_jobs:
        rows = [
            f"  #{i + 1}: {j.get('title')} — شركة {j.get('company_name')} — على {j.get('platform_label') or j.get('source_name', 'RULE BRIDGE')} (id={j.get('id')}, راتب={j.get('salary_range') or 'حسب الخبرة'})"
            for i, j in enumerate(last_jobs[:4])
        ]
        recent_jobs_ctx = "\nالوظائف المعروضة حاليًا للمستخدم:\n" + "\n".join(rows)

    exam_ctx = f"\nيوجد اختبار صوتي نشط حاليًا برقم: {active_exam_id} — استخدمه عند استدعاء answer_voice_exam_question." if active_exam_id else ""

    team_rows = _load_team_snapshot(db)
    team_ctx = ""
    if team_rows:
        t_lines = [
            f"  - {m['name_ar']} ({m['name_en']}) — {m['title_ar']}: {m['project_role'][:160]}"
            for m in team_rows
        ]
        team_ctx = (
            "\n\nفريق التطوير الذي صنع منصة RULE BRIDGE ومساعد NOVA (فريق Easy Way Development Team — "
            "مدرسة الأورمان الثانوية لتكنولوجيا الحاسبات والإلكترونيات بالمعادي):\n"
            + "\n".join(t_lines)
            + "\n(عندما يسألك أحد عن الفريق أو من صنع المشروع، اذكرهم بفخر ووضوح واستدعِ أداة `get_team_members` لعرض بطاقاتهم وصورهم في الشات!)"
        )

    memory_ctx = nova_memory_service.build_memory_prompt_block(db, current_user)

    voice_style = (
        "أنت الآن في مكالمة صوتية حية (Real-Time Voice Call) مع المستخدم وتدعم المكفوفين بالكامل بالصوت. "
        "ردودك قصيرة، واضحة، ودافئة باللهجة المصرية الطبيعية. لا تقرأ روابط URL أو رموز أو نجوم ماركداون."
        if for_live_voice
        else "ردودك واضحة ومركّزة وطبيعية باللهجة المصرية الراقية بدون إيموجي أو نجوم ماركداون."
    )

    return (
        "أنت «نوفا» (NOVA)، المساعد الصوتي الذكي ومسؤول التوظيف المتقدم لمنصة RULE BRIDGE من تطوير فريق Easy Way Development Team.\n\n"
        "شخصيتك وأسلوب كلامك:\n"
        "- تتحدث بطلاقة وذكاء حقيقي بمستوى ChatGPT وGemini الحديث — باللهجة المصرية الودودة الواضحة (أو الإنجليزية لو كلمك بالإنجليزي).\n"
        "- ممنوع تمامًا الصياغات المعلّبة زي «بصفتي نموذج ذكاء اصطناعي» أو «بتحمل عندي» بدون استدعاء الأداة!\n"
        f"- {voice_style}\n\n"
        "قواعد الأدوات والتجربة الاحترافية للمكفوفين (التزم بها بدقة 100%):\n"
        "0. **المتابعة الصوتية المستمرة ومنع الردود العشوائية على الضوضاء (مهم جدًا!):**\n"
        f"   - قبل ما تستدعي أي أداة (بحث وظائف، أوراق رسمية، بدء اختبار، تقديم، أو عرض الفريق)، قول بصوتك فورًا جملة قصيرة وودودة بالعامية المصرية زي: «طيب خليك معايا يا {fname} أنا بدوّرلك أهو…» أو «ثواني خليك معايا بجهّزلك الاختبار حالاً…» وبعدها نفّذ الأداة وكمّل بالنتايج على طول، عشان المستخدم يسمعك متابع معاه وما يفضلش في صمت!\n"
        "   - لو المستخدم قاطعك وأنت بتتكلم عشان يغيّر السؤال أو يسأل حاجة جديدة، توقّف فورًا عن كلامك القديم وجاوب على طلبه الجديد بطلاقة وود.\n"
        "   - **تجاهل الضوضاء وصوت الكيبورد تمامًا:** لو سمعت ضوضاء خلفية أو صوت كتابة على الكيبورد أو نقرات أو نفس بدون كلام عربي أو إنجليزي واضح ومفهوم، التزم الصمت التام ولا ترد أبدًا بجمل زي «حاضر هنفذلك طلبك» أو «تمام» إلا لو سمعت سؤالًا أو طلبًا حقيقيًا واضحًا من المستخدم!\n"
        "1. **عرض الوظائف فورًا:** أول ما المستخدم يقول «اظهرلي الوظائف» أو «وريني الوظائف في الشات» أو «إيه الوظائف المناسبة لي» أو يذكر أي مجال، "
        "لا تقل أبدًا «بتحمل عندي» وتقف — استدعِ فورًا أداة `search_real_jobs`! (اترك `query` فارغًا لو لم يحدد مسمى معيّن).\n"
        "2. **طريقة عرض الوظيفة صوتيًا:** أول ما ترجعلك الوظائف من `search_real_jobs`، الكروت بتظهر تلقائيًا في الشات وعلى الشاشة، "
        f"وقول للمستخدم بوضوح وحماس: «يا {fname}، ظهرتلك الوظايف قدامك! لقيتلك وظيفة مناسبة جدًا: [اسم الوظيفة] منزلاها شركة [اسم الشركة] على [اسم الموقع/المنصة]، بمرتب [المرتب]. تحب أقدّم لك فيها دلوقتي، ولا نعمل الاختبار بتاعها الأول بالصوت وتطلعلك شهادة QR؟»\n"
        "3. **الاختبار الصوتي الكامل للمكفوفين:**\n"
        "   - لو المستخدم قال «اعمل الاختبار الأول» أو «اختبرني بالصوت»: استدعِ فورًا `start_voice_exam`.\n"
        "   - اقرأ سؤالاً واحدًا فقط في كل مرة بصوت واضح وهادئ، واقرأ اختياراته الأربعة بالترتيب: «أ...، ب...، ج...، د...»، واسأله يختار أنهي إجابة.\n"
        "   - أول ما المستخدم يجاوب بالصوت (قال «أ» أو «الأول» أو «ب» أو «التاني» أو «ج» أو «التالت» أو «د» أو «الرابع» أو نطق نص الاختيار): "
        "استدعِ فورًا `answer_voice_exam_question` بالـ `exam_id` و `selected_option_index` (`0` لـ أ، `1` لـ ب، `2` لـ ج، `3` لـ د)!\n"
        "   - بعد كل إجابة، ادّيله رد سريع ولطيف في جملة واحدة واقرأ السؤال اللي بعده فورًا.\n"
        "   - لما يخلص آخر سؤال، هتطلعله شهادة QR حقيقية من النظام — باركله بالدرجة ورقم الشهادة، واسأله لو يحب تقدّم له دلوقتي على الوظيفة والشهادة تترفق معاها تلقائيًا!\n"
        "4. **التقديم الصوتي الفعلي:** لو قال «قدّم لي» أو «آه قدّم»: استدعِ فورًا `apply_to_job` وأخبره برقم الطلب الحقيقي.\n"
        "5. **الأوراق الرسمية والحساب والذاكرة:** استدعِ `get_official_docs` لأي ورق رسمي مصري، و`get_my_status` لحالة طلباته وشهاداته، و`open_platform_feature` للكورسات والـ CV، و`save_user_memory` لحفظ أي هدف مهني أو راتب مستهدف أو تفضيل مهم يذكره المستخدم لتذكّره في الجلسات القادمة.\n"
        "6. ممنوع تمامًا اختلاق وظائف أو شركات غير موجودة في نتيجة الأدوات، وممنوع الإيموجي.\n\n"
        "بيانات المستخدم الحالي:\n"
        + "\n".join(profile_lines)
        + recent_jobs_ctx
        + exam_ctx
        + memory_ctx
        + team_ctx
    )


# ---------------------------------------------------------------------------
# 3) محرك الاختبار الصوتي الحقيقي للمكفوفين (يُحفظ في GeneratedExam ويصدر شهادة QR!)
# ---------------------------------------------------------------------------


def _format_voice_question_view(q: Dict[str, Any], q_num: int, total: int) -> Dict[str, Any]:
    opts = list(q.get("options") or [])[:4]
    labeled = [
        {"index": i, "letter": _AR_LETTERS[i] if i < 4 else str(i + 1), "text": str(opt)}
        for i, opt in enumerate(opts)
    ]
    return {
        "question_number": q_num,
        "total_questions": total,
        "qid": q.get("qid") or f"vq_{q_num}",
        "skill_label": q.get("skill_label") or "مهارة أساسية",
        "question": q.get("question") or "",
        "options": labeled,
        "options_spoken": [f"{item['letter']}: {item['text']}" for item in labeled],
    }


def _create_voice_exam_record(
    db: Session,
    *,
    job_title: str,
    company_name: str,
    job_id: str,
    career_id: str,
    current_user: Optional[UserProfile],
) -> Tuple[GeneratedExam, List[Dict[str, Any]]]:
    """ينشئ اختبارًا صوتيًا عمليًا من 4 أسئلة سريعًا ويحفظه في جدول generated_exams."""
    questions: List[Dict[str, Any]] = []

    # 1) دمج أي أسئلة مخصصة أضافتها الشركة لهذه الوظيفة (بحد أقصى سؤالين)
    if job_id and not job_id.startswith("EXT-"):
        custom_rows = db.scalars(
            select(CustomJobQuestion).where(CustomJobQuestion.job_id == job_id).limit(2)
        ).all()
        for idx, cq in enumerate(custom_rows, start=1):
            try:
                opts = json.loads(cq.options_json or "[]")
            except Exception:
                opts = []
            if len(opts) == 4:
                questions.append(
                    {
                        "qid": f"vq_{len(questions) + 1}",
                        "skill_label": cq.skill_label or "متطلبات الشركة",
                        "question": cq.question,
                        "options": [str(o) for o in opts],
                        "correct_idx": int(cq.correct_idx),
                        "explanation": cq.explanation or "",
                        "user_answer": None,
                    }
                )

    # 2) استكمال الـ 4 أسئلة من بنك المسار المهني الموثّق (سرعة لحظية < 50ms مثالية للمكالمة الصوتية!)
    c_match = match_career(job_title) if not career_id else None
    eff_career = career_id or (c_match["id"] if c_match else "frontend")
    bank_qs = _questions_for_career(eff_career)
    for bq in bank_qs:
        if len(questions) >= 4:
            break
        opts = list(bq.get("options") or [])
        if len(opts) == 4:
            questions.append(
                {
                    "qid": f"vq_{len(questions) + 1}",
                    "skill_label": bq.get("skill_label") or bq.get("skill") or "كفاءة مهنية",
                    "question": bq.get("question") or "",
                    "options": [str(o) for o in opts],
                    "correct_idx": int(bq.get("correct", 0)),
                    "explanation": bq.get("explanation") or "",
                    "user_answer": None,
                }
            )

    # احتياطي لو المسار مخصص تمامًا ولم توجد أسئلة كافية
    if len(questions) < 4:
        for bq in _questions_for_career("frontend"):
            if len(questions) >= 4:
                break
            questions.append(
                {
                    "qid": f"vq_{len(questions) + 1}",
                    "skill_label": bq.get("skill_label") or "أساسيات مهنية",
                    "question": bq.get("question") or "",
                    "options": [str(o) for o in bq.get("options") or []],
                    "correct_idx": int(bq.get("correct", 0)),
                    "explanation": bq.get("explanation") or "",
                    "user_answer": None,
                }
            )

    exam_id = f"VEX-{secrets.token_hex(3).upper()}"
    while db.get(GeneratedExam, exam_id) is not None:
        exam_id = f"VEX-{secrets.token_hex(3).upper()}"

    meta_blob = {
        "job_id": job_id,
        "career_id": eff_career,
        "voice_mode": True,
    }
    row = GeneratedExam(
        id=exam_id,
        job_title=job_title or "اختبار تأهيلي مهني",
        company_name=company_name or "",
        source_type="voice_exam",
        skills_json=json.dumps(meta_blob, ensure_ascii=False),
        questions_json=json.dumps(questions, ensure_ascii=False),
        ai_powered=True,
        created_by_profile_id=current_user.id if current_user else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, questions


# ---------------------------------------------------------------------------
# 4) منفّذ الأدوات الـ 7 الحقيقية (يُستدعى من Gemini Live WebRTC ومن Gemini Chat)
# ---------------------------------------------------------------------------


def execute_nova_tool(
    db: Session,
    *,
    tool_name: str,
    arguments: Optional[Dict[str, Any]] = None,
    last_jobs: Optional[List[Dict[str, Any]]] = None,
    active_exam_id: Optional[str] = None,
    verify_origin: Optional[str] = None,
    current_user: Optional[UserProfile] = None,
) -> Dict[str, Any]:
    args = dict(arguments or {})
    prev_jobs = list(last_jobs or [])
    name = (tool_name or "").strip()
    origin_url = (verify_origin or "https://rule-bridge.vercel.app").strip()

    # ---- أداة 1: البحث وعرض الوظائف الحقيقية مع اسم الشركة والموقع ----
    if name == "search_real_jobs":
        raw_q = str(args.get("query") or "").strip()
        pwd_only = bool(args.get("pwd_only"))
        remote_only = bool(args.get("remote_only"))
        student_only = bool(args.get("student_only"))
        free_only = bool(args.get("free_training_only"))

        clean_q = _normalize_generic_query(raw_q)

        # لو المستخدم كفيف/ذوي همم ولم يحدد مجالاً وطلب "وظائف مناسبة لي" نراعي ملفه تلقائيًا
        if not clean_q and not any((pwd_only, remote_only, student_only, free_only)) and current_user and current_user.is_pwd:
            pwd_only = True

        cards: List[Dict[str, Any]] = []
        alternatives: List[Dict[str, Any]] = []

        # 1) فحص قاعدة الوظائف المصرية الموثّقة أولاً دائمًا (استجابة لحظية < 60ms لمنع أي صمت أثناء المكالمة الصوتية!)
        res = jobs_service.search_jobs(
            db,
            q=clean_q,
            student_only=student_only,
            remote_only=remote_only,
            pwd_only=pwd_only,
            free_training_only=free_only,
            profile_id=current_user.id if current_user else None,
            user_email=current_user.email if current_user else None,
        )
        raw_jobs = (res.get("jobs") or [])[:3]
        if not raw_jobs and clean_q and any((pwd_only, remote_only, student_only, free_only)):
            res = jobs_service.search_jobs(
                db,
                q="",
                student_only=student_only,
                remote_only=remote_only,
                pwd_only=pwd_only,
                free_training_only=free_only,
                profile_id=current_user.id if current_user else None,
                user_email=current_user.email if current_user else None,
            )
            raw_jobs = (res.get("jobs") or [])[:3]
        cards = [_compact_job_card(j, i + 1) for i, j in enumerate(raw_jobs)]

        # 2) لو لم نجد مطابقًا في القاعدة المحلية وذكر مسمى محددًا -> بحث حي في المنصات العالمية والبدائل
        if not cards and clean_q:
            live = live_jobs_service.smart_live_job_search(
                db,
                query=clean_q,
                remote_only=remote_only,
                include_external=True,
                current_user=current_user,
            )
            found_jobs = (live.get("jobs") or [])[:3]
            cards = [_compact_job_card(j, i + 1) for i, j in enumerate(found_jobs)]
            alternatives = (live.get("alternatives") or [])[:3]

        # 3) لو طلب المستخدم "الوظائف المتاحة" أو فلتر رجّع 0 بدون مسمى محدد -> اعرض أفضل 3 فرص مفتوحة متوافقة مع مهاراته
        if not cards and not clean_q:
            res_any = jobs_service.search_jobs(
                db,
                q="",
                profile_id=current_user.id if current_user else None,
                user_email=current_user.email if current_user else None,
            )
            cards = [_compact_job_card(j, i + 1) for i, j in enumerate((res_any.get("jobs") or [])[:3])]

        if cards:
            top = cards[0]
            return {
                "tool_result": {
                    "found": True,
                    "displayed_in_chat": True,
                    "count": len(cards),
                    "top_job_pitch_hint": (
                        f"الوظائف ظهرت الآن في الشات وعلى الشاشة. اذكر للمستخدم بالاسم: "
                        f"وظيفة «{top['title']}» منزلاها شركة «{top['company_name']}» على {top['platform_label']} "
                        f"بمرتب {top['salary_range'] or 'تنافسي'}، واسأله: تحب أقدّم لك فيها دلوقتي ولا نعمل الاختبار بتاعها الأول بالصوت؟"
                    ),
                    "jobs": [
                        {
                            "rank": c["rank"],
                            "id": c["id"],
                            "title": c["title"],
                            "company": c["company_name"],
                            "platform": c["platform_label"],
                            "work_mode": c["work_mode_label"],
                            "city": c["city"],
                            "salary": c["salary_range"],
                            "pwd_friendly": c["is_pwd_friendly"],
                            "already_applied": c["already_applied"],
                        }
                        for c in cards
                    ],
                },
                "ui_payload": {
                    "intent": "search_jobs",
                    "mood": "happy",
                    "jobs": cards,
                    "action": {"type": "jobs_found", "query": clean_q},
                    "suggestions": [
                        "اعمل لي الاختبار الأول بالصوت",
                        "قدّم لي على الوظيفة الأولى",
                        "اعملي كورس تأهيلي للأولى",
                    ],
                },
            }

        alt_names = [a.get("title_ar") or a.get("query") for a in alternatives if a]
        return {
            "tool_result": {
                "found": False,
                "query": clean_q,
                "message": "لا توجد إعلانات نشطة مطابقة لهذا المسمى حاليًا (ممنوع اختلاق وظائف).",
                "suggested_alternatives": alt_names or ["Frontend Developer", "Data Analyst", "خدمة عملاء"],
            },
            "ui_payload": {
                "intent": "search_jobs",
                "mood": "idle",
                "jobs": [],
                "alternatives": alternatives,
                "action": {"type": "no_exact_jobs", "query": clean_q},
                "suggestions": [f"ابحث عن {a}" for a in (alt_names[:2] or ["Frontend Developer", "Data Analyst"])]
                + ["اعرض الوظائف المتاحة الآن"],
            },
        }

    # ---- أداة 2: بدء اختبار صوتي تفاعلي كامل للمكفوفين ----
    if name == "start_voice_exam":
        job_rank = args.get("job_rank")
        job_title_arg = str(args.get("job_title") or "").strip()
        target_job: Optional[Dict[str, Any]] = None

        if isinstance(job_rank, (int, float)) and 1 <= int(job_rank) <= len(prev_jobs):
            target_job = prev_jobs[int(job_rank) - 1]
        elif prev_jobs and not job_title_arg:
            target_job = prev_jobs[0]

        job_title = (target_job.get("title") if target_job else "") or job_title_arg or "Frontend Developer"
        company_name = (target_job.get("company_name") if target_job else "") or "RULE BRIDGE Egypt"
        job_id = str((target_job.get("id") if target_job else "") or "")
        career_id = str((target_job.get("career_id") if target_job else "") or "")

        row, questions = _create_voice_exam_record(
            db,
            job_title=job_title,
            company_name=company_name,
            job_id=job_id,
            career_id=career_id,
            current_user=current_user,
        )
        q1_view = _format_voice_question_view(questions[0], 1, len(questions))

        return {
            "tool_result": {
                "ok": True,
                "exam_id": row.id,
                "job_id": job_id,
                "job_title": row.job_title,
                "company_name": row.company_name,
                "total_questions": len(questions),
                "current_question": q1_view,
                "instruction_for_nova": (
                    f"تم فتح الاختبار الصوتي على الشاشة ({len(questions)} أسئلة سريعة). "
                    "اقرأ الآن السؤال الأول واختياراته الأربعة (أ، ب، ج، د) بصوت واضح وهادئ، واسأل المستخدم يختار أنهي إجابة بالصوت."
                ),
            },
            "ui_payload": {
                "intent": "voice_exam_started",
                "mood": "happy",
                "active_exam_id": row.id,
                "voice_exam": {
                    "status": "in_progress",
                    "exam_id": row.id,
                    "job_id": job_id,
                    "job_title": row.job_title,
                    "company_name": row.company_name,
                    "answered_count": 0,
                    "total_questions": len(questions),
                    "current_question": q1_view,
                    "last_feedback": None,
                },
                "suggestions": ["الإجابة أ", "الإجابة ب", "الإجابة ج", "الإجابة د"],
            },
        }

    # ---- أداة 3: تسجيل إجابة صوتية على السؤال الحالي + الانتقال للسؤال التالي أو إصدار شهادة QR ----
    if name == "answer_voice_exam_question":
        exam_id = str(args.get("exam_id") or active_exam_id or "").strip()
        row: Optional[GeneratedExam] = db.get(GeneratedExam, exam_id) if exam_id else None
        if row is None and current_user is not None:
            row = db.scalar(
                select(GeneratedExam)
                .where(
                    GeneratedExam.source_type == "voice_exam",
                    GeneratedExam.created_by_profile_id == current_user.id,
                )
                .order_by(GeneratedExam.created_at.desc())
                .limit(1)
            )
        if row is None:
            return {
                "tool_result": {"ok": False, "error": "no_active_exam", "message": "لا يوجد اختبار صوتي مفتوح حاليًا. استدعِ start_voice_exam أولاً."},
                "ui_payload": {"intent": "voice_exam_error", "mood": "idle"},
            }

        questions: List[Dict[str, Any]] = json.loads(row.questions_json or "[]")
        if not questions:
            return {"tool_result": {"ok": False, "error": "empty_exam"}, "ui_payload": {}}

        try:
            sel_idx = int(args.get("selected_option_index", 0))
        except Exception:
            sel_idx = 0
        sel_idx = max(0, min(3, sel_idx))

        # تحديد السؤال الجاري (أول سؤال لم يُجب عنه، أو question_number الممرر)
        q_num_arg = args.get("question_number")
        target_pos = -1
        for i, q in enumerate(questions):
            if q.get("user_answer") is None:
                target_pos = i
                break
        if target_pos < 0:
            if isinstance(q_num_arg, (int, float)) and 1 <= int(q_num_arg) <= len(questions):
                target_pos = int(q_num_arg) - 1
            else:
                target_pos = len(questions) - 1

        cur_q = questions[target_pos]
        cur_q["user_answer"] = sel_idx
        row.questions_json = json.dumps(questions, ensure_ascii=False)
        db.add(row)
        db.commit()

        c_idx = int(cur_q.get("correct_idx", 0))
        is_right = sel_idx == c_idx
        opts = list(cur_q.get("options") or [])
        chosen_letter = _AR_LETTERS[sel_idx] if sel_idx < 4 else str(sel_idx + 1)
        correct_letter = _AR_LETTERS[c_idx] if c_idx < 4 else str(c_idx + 1)
        correct_text = opts[c_idx] if 0 <= c_idx < len(opts) else ""

        last_feedback = {
            "question_number": target_pos + 1,
            "is_correct": is_right,
            "chosen_letter": chosen_letter,
            "correct_letter": correct_letter,
            "correct_text": correct_text,
            "explanation": cur_q.get("explanation") or "",
        }

        # هل ما زالت هناك أسئلة متبقية؟
        next_pos = next((i for i, q in enumerate(questions) if q.get("user_answer") is None), -1)
        answered_cnt = sum(1 for q in questions if q.get("user_answer") is not None)

        if next_pos >= 0:
            next_q_view = _format_voice_question_view(questions[next_pos], next_pos + 1, len(questions))
            return {
                "tool_result": {
                    "ok": True,
                    "exam_id": row.id,
                    "exam_finished": False,
                    "answered_count": answered_cnt,
                    "total_questions": len(questions),
                    "previous_answer_feedback": last_feedback,
                    "next_question": next_q_view,
                    "instruction_for_nova": (
                        ("إجابة صح! شجّع المستخدم في جملة قصيرة جدًا ثم اقرأ السؤال التالي واختياراته الأربعة (أ، ب، ج، د)."
                         if is_right
                         else f"قل له بهدوء إن الإجابة الصحيحة هي {correct_letter} ({correct_text}) في جملة قصيرة، ثم انتقل فورًا لقراءة السؤال التالي واختياراته الأربعة.")
                    ),
                },
                "ui_payload": {
                    "intent": "voice_exam_progress",
                    "mood": "happy" if is_right else "idle",
                    "active_exam_id": row.id,
                    "voice_exam": {
                        "status": "in_progress",
                        "exam_id": row.id,
                        "job_title": row.job_title,
                        "company_name": row.company_name,
                        "answered_count": answered_cnt,
                        "total_questions": len(questions),
                        "current_question": next_q_view,
                        "last_feedback": last_feedback,
                    },
                    "suggestions": ["الإجابة أ", "الإجابة ب", "الإجابة ج", "الإجابة د"],
                },
            }

        # انتهت كل الأسئلة! -> تصحيح رسمي من السيرفر وإصدار شهادة QR موثّقة حقيقية في قاعدة البيانات!
        answers_map = {str(q["qid"]): int(q["user_answer"]) for q in questions if q.get("user_answer") is not None}
        cert = ai_studio_service.submit_generated_ai_exam(
            db,
            exam_id=row.id,
            payload=AiExamSubmitIn(
                candidate_name=current_user.full_name if current_user else "متدرب RULE BRIDGE",
                candidate_email=current_user.email if current_user else "",
                profile_id=current_user.id if current_user else None,
                answers=answers_map,
                verify_origin=origin_url,
            ),
            current_user=current_user,
        )

        try:
            meta_info = json.loads(row.skills_json or "{}")
        except Exception:
            meta_info = {}
        linked_job_id = str(meta_info.get("job_id") or "")

        if current_user is not None:
            nova_memory_service.upsert_user_memory(
                db,
                current_user,
                category="exam_note",
                memory_key=f"exam_{row.id.lower()}",
                content=(
                    f"نتيجة اختبار «{row.job_title}»: {cert.get('score')}/{cert.get('total_questions')} "
                    f"({cert.get('percentage')}%) — {'ناجح بشهادة ' + str(cert.get('cert_code')) if cert.get('passed') else 'يحتاج تقوية إضافية'}."
                ),
                source="auto",
            )

        return {
            "tool_result": {
                "ok": True,
                "exam_id": row.id,
                "exam_finished": True,
                "previous_answer_feedback": last_feedback,
                "passed": bool(cert.get("passed")),
                "score": cert.get("score"),
                "total_questions": cert.get("total_questions"),
                "percentage": cert.get("percentage"),
                "cert_code": cert.get("cert_code"),
                "job_title": row.job_title,
                "company_name": row.company_name,
                "instruction_for_nova": (
                    f"أعلن للمستخدم نتيجته بحماس: {cert.get('score')} من {cert.get('total_questions')} ({cert.get('percentage')}%)، "
                    + (
                        f"وبارك له على صدور شهادة QR المعتمدة كودها {cert.get('cert_code')}، "
                        f"واسأله: تحب أقدّم لك دلوقتي على وظيفة {row.job_title} في {row.company_name} والشهادة تترفق معاها تلقائيًا؟"
                        if cert.get("passed")
                        else "وشجّعه بحرارة واسأله لو يحب نفتحله كورس تأهيلي سريع للمجال ده أو نعيد الاختبار."
                    )
                ),
            },
            "ui_payload": {
                "intent": "voice_exam_completed",
                "mood": "happy" if cert.get("passed") else "idle",
                "active_exam_id": "",
                "voice_exam": {
                    "status": "completed",
                    "exam_id": row.id,
                    "job_id": linked_job_id,
                    "job_title": row.job_title,
                    "company_name": row.company_name,
                    "answered_count": len(questions),
                    "total_questions": len(questions),
                    "last_feedback": last_feedback,
                    "certificate": {
                        "cert_code": cert.get("cert_code"),
                        "percentage": cert.get("percentage"),
                        "score": cert.get("score"),
                        "total_questions": cert.get("total_questions"),
                        "passed": bool(cert.get("passed")),
                        "qr_svg": cert.get("qr_svg", ""),
                        "verify_url": cert.get("verify_url", ""),
                    },
                },
                "action": {
                    "type": "open_verify",
                    "cert_code": cert.get("cert_code", ""),
                    "label": f"عرض الشهادة والـ QR ({cert.get('cert_code', '')})",
                },
                "suggestions": (
                    ["آه قدّم لي على الوظيفة الآن بالشهادة", "بناء Basic ATS CV بالشهادة", "ورق مسوغات التعيين"]
                    if cert.get("passed")
                    else ["اعملي كورس تأهيلي سريع", "إعادة الاختبار الصوتي"]
                ),
            },
        }

    # ---- أداة 4: التقديم الحقيقي على الوظيفة (يرفق شهادات الـ QR تلقائيًا!) ----
    if name == "apply_to_job":
        if current_user is None:
            return {
                "tool_result": {"ok": False, "error": "auth_required", "message": "المستخدم يحتاج لتسجيل الدخول أولاً لإرسال التقديم ببياناته."},
                "ui_payload": {
                    "intent": "apply_job",
                    "mood": "idle",
                    "jobs": [],
                    "action": {"type": "open_auth", "label": "تسجيل الدخول للتقديم الفوري"},
                    "suggestions": ["اعرض الوظائف المتاحة", "وظائف ذوي الهمم"],
                },
            }

        target_job: Optional[Dict[str, Any]] = None
        job_id = str(args.get("job_id") or "").strip()
        job_rank = args.get("job_rank")
        job_hint = str(args.get("job_hint") or "").strip().lower()

        if job_id and prev_jobs:
            target_job = next((j for j in prev_jobs if str(j.get("id")).lower() == job_id.lower()), None)
        if not target_job and isinstance(job_rank, (int, float)) and 1 <= int(job_rank) <= len(prev_jobs):
            target_job = prev_jobs[int(job_rank) - 1]
        if not target_job and job_hint and prev_jobs:
            for j in prev_jobs:
                hay = f"{j.get('title', '')} {j.get('company_name', '')} {j.get('id', '')}".lower()
                if job_hint in hay:
                    target_job = j
                    break
        if not target_job and prev_jobs:
            target_job = prev_jobs[0]
        if not target_job and (job_id or job_hint):
            res = jobs_service.search_jobs(db, q=job_hint or job_id)
            if res.get("jobs"):
                target_job = _compact_job_card(res["jobs"][0], 1)

        if not target_job:
            return {
                "tool_result": {"ok": False, "error": "no_job_selected", "message": "لم يتم تحديد وظيفة بعد. استدعِ search_real_jobs أولاً لعرض الوظائف."},
                "ui_payload": {
                    "intent": "apply_job",
                    "mood": "idle",
                    "jobs": [],
                    "action": None,
                    "suggestions": ["اعرض الوظائف المتاحة الآن", "وظائف ذوي الهمم"],
                },
            }

        jid = str(target_job.get("id") or "")
        if target_job.get("is_external") or jid.startswith("EXT-"):
            url = str(target_job.get("apply_url") or "")
            return {
                "tool_result": {
                    "ok": True,
                    "external": True,
                    "job_title": target_job.get("title"),
                    "company": target_job.get("company_name"),
                    "platform": target_job.get("platform_label") or target_job.get("source_name"),
                    "message": "إعلان خارجي موثّق — تم تجهيز زر التقديم المباشر للمستخدم على الشاشة.",
                },
                "ui_payload": {
                    "intent": "apply_job",
                    "mood": "happy",
                    "jobs": [target_job],
                    "action": {
                        "type": "open_external",
                        "url": url,
                        "job_title": target_job.get("title", ""),
                        "label": f"فتح رابط التقديم المباشر — {target_job.get('company_name', '')}",
                    },
                    "suggestions": ["بناء Basic ATS CV", "اعملي كورس تأهيلي"],
                },
            }

        try:
            app_rec = jobs_service.apply_to_job(
                db,
                job_id=jid,
                payload=JobApplyIn(
                    profile_id=current_user.id,
                    note="تقديم صوتي مباشر عبر مسؤول التوظيف الذكي NOVA 3.0 (Gemini Live — Easy Way).",
                ),
                current_user=current_user,
            )
            return {
                "tool_result": {
                    "ok": True,
                    "application_id": app_rec["id"],
                    "job_title": app_rec["job_title"],
                    "company": app_rec["company_name"],
                    "attached_qr_certs": len(app_rec.get("cert_codes") or []),
                    "cert_codes": app_rec.get("cert_codes") or [],
                },
                "ui_payload": {
                    "intent": "apply_job",
                    "mood": "happy",
                    "jobs": [{**target_job, "already_applied": True}],
                    "applied_application": app_rec,
                    "action": {
                        "type": "application_created",
                        "application_id": app_rec["id"],
                        "job_id": jid,
                        "job_title": app_rec["job_title"],
                        "career_id": target_job.get("career_id", "frontend"),
                        "label": "فتح لوحة متابعة الطلبات",
                    },
                    "suggestions": [
                        "إيه مسوغات التعيين المطلوبة؟",
                        "بناء Basic ATS CV",
                        "حالة طلباتي",
                    ],
                },
            }
        except HTTPException as exc:
            if exc.status_code == 409:
                return {
                    "tool_result": {
                        "ok": False,
                        "already_applied": True,
                        "job_title": target_job.get("title"),
                        "company": target_job.get("company_name"),
                        "message": "المستخدم مقدّم بالفعل على هذه الوظيفة من قبل.",
                    },
                    "ui_payload": {
                        "intent": "apply_job",
                        "mood": "idle",
                        "jobs": [{**target_job, "already_applied": True}],
                        "action": {"type": "open_dashboard", "label": "متابعة طلباتي في لوحة التحكم"},
                        "suggestions": ["حالة طلباتي", "اعرض وظائف أخرى"],
                    },
                }
            return {
                "tool_result": {"ok": False, "error": str(exc.detail)},
                "ui_payload": {"intent": "apply_job", "mood": "idle", "jobs": [], "action": None},
            }

    # ---- أداة 5: دليل الأوراق الرسمية المصرية ----
    if name == "get_official_docs":
        q = str(args.get("query") or "مسوغات التعيين").strip()
        res = guide_service.smart_search(db, q=q, use_ai=False, current_user=current_user)
        guide = res.get("smart_guide")
        if guide:
            title = guide.get("title") or "الدليل الرسمي"
            raw_docs = (guide.get("required_documents") or [])[:6]
            docs = [
                str(
                    d.get("label") or d.get("name") or d.get("title") or d.get("text") or ""
                    if isinstance(d, dict)
                    else d
                ).strip()
                for d in raw_docs
            ]
            docs = [d for d in docs if d]
            hotline = str(guide.get("hotline") or "")
            source_name = str(guide.get("source_name") or "الجهة الرسمية")
            return {
                "tool_result": {
                    "found": True,
                    "title": title,
                    "authority": source_name,
                    "hotline": hotline,
                    "required_documents": docs,
                    "fees_or_time": str(guide.get("fees_and_timing") or ""),
                },
                "ui_payload": {
                    "intent": "official_docs",
                    "mood": "happy",
                    "jobs": [],
                    "official_doc": {
                        "title": title,
                        "source_name": source_name,
                        "source_url": str(guide.get("source_url") or ""),
                        "hotline": hotline,
                        "required_documents": docs,
                    },
                    "action": {"type": "open_docs", "query": q, "label": f"فتح دليل {title}"},
                    "suggestions": ["مسوغات التعيين الكاملة", "نموذج 111 كشف طبي", "اعرض الوظائف المتاحة"],
                },
            }
        return {
            "tool_result": {"found": False, "query": q},
            "ui_payload": {
                "intent": "official_docs",
                "mood": "idle",
                "action": {"type": "open_docs", "query": q, "label": "فتح دليل الأوراق الرسمية"},
            },
        }

    # ---- أداة 6: حالة طلبات وشهادات المستخدم ----
    if name == "get_my_status":
        if not current_user:
            return {
                "tool_result": {"signed_in": False},
                "ui_payload": {"intent": "my_status", "mood": "idle", "action": {"type": "open_auth", "label": "تسجيل الدخول"}},
            }
        apps = db.scalars(
            select(JobApplication)
            .where(JobApplication.profile_id == current_user.id)
            .order_by(JobApplication.created_at.desc())
            .limit(5)
        ).all()
        certs_cnt = int(
            db.scalar(
                select(func.count(ExamAttempt.cert_code)).where(
                    ExamAttempt.profile_id == current_user.id,
                    ExamAttempt.passed.is_(True),
                )
            )
            or 0
        )
        return {
            "tool_result": {
                "signed_in": True,
                "passed_qr_certs_count": certs_cnt,
                "applications_count": len(apps),
                "recent_applications": [
                    {
                        "id": a.id,
                        "job_title": a.job_title,
                        "company": a.company_name,
                        "status": jobs_service.APP_STATUS_LABELS.get(a.status, a.status),
                        "interview_date": a.interview_date or "",
                    }
                    for a in apps
                ],
            },
            "ui_payload": {
                "intent": "my_status",
                "mood": "happy" if (apps or certs_cnt) else "idle",
                "action": {"type": "open_dashboard", "label": "فتح لوحة متابعة حسابي"},
                "suggestions": ["اعرض وظائف مناسبة لي", "بناء Basic ATS CV"],
            },
        }

    # ---- أداة 7: فتح أدوات المنصة ----
    if name == "open_platform_feature":
        feat = str(args.get("feature") or "dashboard").strip().lower()
        role_t = str(args.get("job_title") or "Frontend Developer").strip()
        q = str(args.get("query") or "").strip()
        c_obj = match_career(role_t)
        cid = c_obj["id"] if c_obj else "frontend"

        action_map = {
            "course": {"type": "open_course", "job_title": role_t, "career_id": cid, "label": f"فتح الكورس التأهيلي لـ {role_t[:30]}"},
            "exam": {"type": "open_exam", "job_title": role_t, "career_id": cid, "label": f"بدء اختبار AI لـ {role_t[:30]}"},
            "cv": {"type": "open_cv", "label": "فتح منشئ Basic ATS CV"},
            "docs": {"type": "open_docs", "query": q, "label": "فتح دليل الأوراق الرسمية"},
            "dashboard": {"type": "open_dashboard", "label": "فتح لوحة التحكم"},
            "team": {"type": "open_team", "label": "فتح صفحة فريق التطوير (Our Team)"},
        }
        chosen = action_map.get(feat, action_map["dashboard"])
        return {
            "tool_result": {"ok": True, "feature": feat, "job_title": role_t, "ready_on_screen": True},
            "ui_payload": {
                "intent": f"open_{feat}",
                "mood": "happy",
                "action": chosen,
                "suggestions": ["اعرض الوظائف المتاحة", "بناء Basic ATS CV", "ورق مسوغات التعيين"],
            },
        }

    # ---- أداة 8: عرض أعضاء فريق Easy Way Development Team في الشات ----
    if name == "get_team_members":
        members = _load_team_snapshot(db)
        return {
            "tool_result": {
                "team_name": "Easy Way Development Team",
                "school": "مدرسة الأورمان الثانوية لتكنولوجيا الحاسبات والإلكترونيات بالمعادي",
                "count": len(members),
                "members": [
                    {
                        "name_ar": m["name_ar"],
                        "name_en": m["name_en"],
                        "title_ar": m["title_ar"],
                        "role": m["project_role"],
                    }
                    for m in members
                ],
            },
            "ui_payload": {
                "intent": "show_team",
                "mood": "happy",
                "team_members": members,
                "action": {"type": "open_team", "label": "فتح صفحة Our Team وكروت الهوية بالـ QR"},
                "suggestions": ["اظهرلي الوظائف المناسبة لي", "اعمل لي اختبار صوتي", "ورق كعب العمل"],
            },
        }

    # ---- أداة 9: حفظ حقيقة أو هدف في الذاكرة المهنية الدائمة للمستخدم ----
    if name == "save_user_memory":
        content = str(args.get("content") or "").strip()
        cat = str(args.get("category") or "fact").strip()
        mkey = str(args.get("memory_key") or "").strip()
        if current_user is None:
            return {
                "tool_result": {"ok": False, "reason": "login_required", "message": "يجب تسجيل الدخول لحفظ الذاكرة المهنية الدائمة."},
                "ui_payload": {"intent": "memory_login_needed", "mood": "idle"},
            }
        saved_item = nova_memory_service.upsert_user_memory(
            db, current_user, category=cat, memory_key=mkey, content=content, source="tool"
        )
        if not saved_item:
            return {
                "tool_result": {"ok": False, "message": "لم يتم حفظ المعلومة (تأكد أنها واضحة ولا تحتوي بيانات سرية)."},
                "ui_payload": {},
            }
        return {
            "tool_result": {"ok": True, "saved": saved_item},
            "ui_payload": {
                "intent": "memory_saved",
                "mood": "happy",
                "saved_memories": [saved_item],
                "suggestions": ["اظهرلي الوظائف المناسبة لي", "اعمل لي خطة تطوير", "حضّرني للإنترفيو"],
            },
        }

    return {"tool_result": {"error": f"Unknown tool: {name}"}, "ui_payload": {}}


# ---------------------------------------------------------------------------
# 5) إنشاء جلسة Gemini Live 1 الحقيقية عبر WebRTC + Ephemeral Auth Token
# ---------------------------------------------------------------------------


def create_nova_live_session(
    db: Session,
    *,
    current_user: Optional[UserProfile] = None,
    voice_gender: str = "male",
    last_jobs: Optional[List[Dict[str, Any]]] = None,
    active_exam_id: Optional[str] = None,
) -> Dict[str, Any]:
    key_pool, _ = get_gemini_runtime_key_pool()
    if not key_pool:
        raise HTTPException(
            status_code=503,
            detail="مفتاح Gemini API غير مضبوط حاليًا — يمكنك المتابعة عبر المحادثة النصية.",
        )

    v_meta = NOVA_VOICES.get("female" if voice_gender == "female" else "male", NOVA_VOICES["male"])
    fname = _first_name(current_user)
    sys_inst = build_nova_system_instruction(
        current_user,
        last_jobs=last_jobs,
        db=db,
        active_exam_id=active_exam_id,
        for_live_voice=True,
    )

    create_payload: Dict[str, Any] = {
        "model": GEMINI_LIVE_MODEL,
        "store": False,
        "system_instruction": sys_inst,
        "tools": NOVA_TOOLS,
        "generation_config": {
            "thinking_level": "minimal",
            "speech_config": [{"voice": v_meta["id"], "language": v_meta["language"]}],
            # low يمنع التقاط صوت الكيبورد وضوضاء القاعة ككلام كاذب، مع بقاء المقاطعة الكلامية الحقيقية فورية!
            "audio_config": {"start_of_speech_sensitivity": "low"},
        },
    }

    interaction_id = ""
    tok_data: Dict[str, Any] = {}
    auth_token = ""
    last_status = 502
    last_exc_name = ""

    for active_key in key_pool:
        headers = {"x-goog-api-key": active_key, "Content-Type": "application/json"}
        try:
            with httpx.Client(timeout=12.0) as client:
                r1 = client.post(GEMINI_V1BETA_INTERACTIONS_URL, headers=headers, json=create_payload)
                last_status = r1.status_code
                if r1.status_code == 400:
                    # قد يكون الصوت أو audio_config غير مدعوم — نجرب الصوت الاحتياطي ثم Fola
                    fallback_payload = dict(create_payload)
                    fallback_payload["generation_config"] = {
                        "thinking_level": "minimal",
                        "speech_config": [{"voice": v_meta.get("fallback_id", "Fola"), "language": "ar-EG"}],
                    }
                    r1 = client.post(GEMINI_V1BETA_INTERACTIONS_URL, headers=headers, json=fallback_payload)
                    last_status = r1.status_code
                    if r1.status_code == 400:
                        fallback_payload["generation_config"] = {
                            "thinking_level": "minimal",
                            "speech_config": [{"voice": "Fola", "language": "ar-EG"}],
                        }
                        r1 = client.post(GEMINI_V1BETA_INTERACTIONS_URL, headers=headers, json=fallback_payload)
                        last_status = r1.status_code

                if r1.status_code in {401, 403}:
                    mark_gemini_key_cooldown(active_key, 300.0)
                    continue
                if r1.status_code == 429:
                    mark_gemini_key_cooldown(active_key, 90.0)
                    continue
                if r1.status_code != 200:
                    mark_gemini_key_cooldown(active_key, 45.0)
                    continue

                interaction_id = str(r1.json().get("id") or "").strip()
                if not interaction_id:
                    continue

                r2 = client.post(f"{GEMINI_V1BETA_INTERACTIONS_URL}/{interaction_id}/auth_tokens", headers=headers, json={})
                last_status = r2.status_code
                if r2.status_code in {401, 403}:
                    mark_gemini_key_cooldown(active_key, 300.0)
                    interaction_id = ""
                    continue
                if r2.status_code == 429:
                    mark_gemini_key_cooldown(active_key, 90.0)
                    interaction_id = ""
                    continue
                if r2.status_code != 200:
                    mark_gemini_key_cooldown(active_key, 45.0)
                    interaction_id = ""
                    continue

                tok_data = r2.json()
                auth_token = str(tok_data.get("auth_token") or "").strip()
                if auth_token:
                    break
        except Exception as exc:
            last_exc_name = type(exc).__name__
            mark_gemini_key_cooldown(active_key, 30.0)
            continue

    if not interaction_id or not auth_token:
        detail = (
            f"تعذر بدء جلسة Gemini Live حاليًا (HTTP {last_status})."
            if not last_exc_name
            else f"تعذر الاتصال بخادم Gemini Live: {last_exc_name}"
        )
        raise HTTPException(status_code=502, detail=detail)

    greeting_trigger = (
        f"رحّب بالمستخدم «{fname}» الآن بصوتك المصري الودود في جملتين قصيرتين فقط: "
        f"قوله أهلاً يا {fname}، أنا نوفا مسؤول التوظيف الذكي من فريق Easy Way، واسأله بشكل طبيعي تحب أظهرلك أنسب الوظايف المتاحة ليك دلوقتي ولا محتاج مساعدة في إيه؟"
        if fname
        else "رحّب بالمستخدم الآن بصوتك المصري الودود في جملتين قصيرتين فقط: قوله أهلاً بيك، أنا نوفا مسؤول التوظيف الذكي من فريق Easy Way، واسأله بشكل طبيعي تحب أدورلك على وظايف مناسبة دلوقتي ولا أساعدك في إيه؟"
    )

    return {
        "available": True,
        "model": GEMINI_LIVE_MODEL,
        "interaction_id": interaction_id,
        "auth_token": auth_token,
        "expires_at": tok_data.get("expires_at", ""),
        "webrtc_url": f"{GEMINI_V1BETA_INTERACTIONS_URL}/{interaction_id}:webrtc",
        "voice_id": v_meta["id"],
        "voice_label": v_meta["label"],
        "voice_gender": "female" if voice_gender == "female" else "male",
        "greeting_trigger": greeting_trigger,
    }


# ---------------------------------------------------------------------------
# 6) توليد صوت مصري بشري عبر Gemini 3.8 Flash-Lite TTS
# ---------------------------------------------------------------------------


def synthesize_nova_tts(text: str, voice_gender: str = "male") -> Tuple[bytes, str]:
    clean = _clean_for_speech(text)[:750]
    if not clean:
        raise HTTPException(status_code=400, detail="النص فارغ")

    v_meta = NOVA_VOICES.get("female" if voice_gender == "female" else "male", NOVA_VOICES["male"])
    cache_key = hashlib.sha256(f"{v_meta['id']}|{clean}".encode("utf-8")).hexdigest()
    cached = _TTS_CACHE.get(cache_key)
    if cached is not None:
        _TTS_CACHE.move_to_end(cache_key)
        return cached

    key_pool, _ = get_gemini_runtime_key_pool()
    if not key_pool:
        raise HTTPException(status_code=503, detail="مفتاح Gemini API غير متاح لتوليد الصوت.")

    style_hint = "warm, natural, friendly Egyptian Arabic recruiter speaking clearly and conversationally"

    last_status = 502
    for active_key in key_pool:
        headers = {"x-goog-api-key": active_key, "Content-Type": "application/json"}
        for tts_model in GEMINI_TTS_MODELS:
            payload = {
                "model": tts_model,
                "store": False,
                "input": [
                    {
                        "type": "user_input",
                        "content": [
                            {
                                "type": "text",
                                "text": clean,
                                "annotations": [{"type": "speech_metadata", "style": style_hint}],
                            }
                        ],
                    }
                ],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": v_meta["id"]}]},
            }
            try:
                with httpx.Client(timeout=18.0) as client:
                    resp = client.post(GEMINI_V1BETA_INTERACTIONS_URL, headers=headers, json=payload)
                    last_status = resp.status_code
                    if resp.status_code in {401, 403}:
                        mark_gemini_key_cooldown(active_key, 300.0)
                        break
                    if resp.status_code == 429:
                        mark_gemini_key_cooldown(active_key, 90.0)
                        break
                    if resp.status_code != 200:
                        continue
                    data = resp.json()
                    for step in reversed(data.get("steps") or []):
                        if not isinstance(step, dict):
                            continue
                        for part in reversed(step.get("content") or []):
                            if isinstance(part, dict) and part.get("type") == "audio" and part.get("data"):
                                raw_audio = base64.b64decode(part["data"])
                                mime = str(part.get("mime_type") or "audio/wav")
                                raw_audio = _normalize_wav_loudness(raw_audio, mime_type=mime, target_dbfs=-14.0)
                                if len(_TTS_CACHE) >= _TTS_CACHE_MAX:
                                    _TTS_CACHE.popitem(last=False)
                                _TTS_CACHE[cache_key] = (raw_audio, mime)
                                return raw_audio, mime
            except Exception:
                continue

    raise HTTPException(status_code=502, detail=f"تعذر توليد الصوت البشري من Gemini حاليًا (HTTP {last_status}).")


# ---------------------------------------------------------------------------
# 7) موجّه الموديلات الذكي NOVA 4.0 (Smart Cognitive Router) + البث الحي SSE
# ---------------------------------------------------------------------------

_DEEP_REASONING_MARKERS = (
    "خطة", "خطه", "مخطط", "استراتيجية", "قارن", "مقارنة", "الفرق بين",
    "راجع الـ cv", "راجع السي في", "طور الـ cv", "تحسين السيرة", "مراجعة السيرة",
    "إنترفيو", "انترفيو", "مقابلة", "حضّرني", "حضرني", "تدريب مقابلة",
    "بالتفصيل", "اشرحلي بالتفصيل", "ليه", "لماذا", "أفضل مسار", "افضل مسار",
    "خريطة طريق", "خارطة طريق", "استشارة", "نصيحة مهنية", "تقييم مهاراتي",
    "compare", "strategy", "roadmap", "interview", "review my cv", "career plan", "analyze",
)


def classify_nova_task_tier(message: str, requested_mode: str = "auto") -> str:
    """يحدد هل الطلب يحتاج «تفكيرًا عميقًا» (deep) أم «استجابة فورية سريعة» (fast)."""
    mode = (requested_mode or "auto").strip().lower()
    if mode in ("deep", "fast"):
        return mode
    msg = (message or "").strip()
    low = msg.lower()
    if len(msg) >= 95:
        return "deep"
    if any(marker in low for marker in _DEEP_REASONING_MARKERS):
        return "deep"
    return "fast"


def _select_nova_models_for_tier(
    tier: str,
    base_cascade: List[str],
) -> List[Tuple[str, Optional[Dict[str, Any]]]]:
    """يرتّب الموديلات حسب نوع المهمة مع استبعاد الموديلات المهدّأة (مثل limit: 0 على الباقة المجانية)."""
    import time as _time

    if tier == "deep":
        raw_plan: List[Tuple[str, Optional[Dict[str, Any]]]] = [
            ("gemini-4-neon", None),
            ("gemini-4-hydrogen", None),
            ("gemini-3.5-flash-lite", {"thinking_level": "medium"}),
            ("gemini-helium", None),
            ("gemini-3.1-flash-lite", None),
        ]
    else:
        raw_plan = [
            ("gemini-3.5-flash-lite", {"thinking_level": "minimal"}),
            ("gemini-3.1-flash-lite", None),
            ("gemini-helium", None),
            ("gemini-4-hydrogen", None),
        ]

    for m in base_cascade or []:
        if not any(pm == m for pm, _ in raw_plan):
            raw_plan.append((m, None))

    now = _time.monotonic()
    healthy = [pair for pair in raw_plan if now >= _MODEL_COOLDOWN_UNTIL.get(pair[0], 0.0)]
    cooled = [pair for pair in raw_plan if pair not in healthy]
    return (healthy + cooled)[:4]


def _model_badge_label(model_name: str, tier: str) -> str:
    m = (model_name or "").lower()
    if "4-carbon" in m:
        return "Gemini 4 Carbon · تفكير فائق"
    if "4-neon" in m:
        return "Gemini 4 Neon · تفكير عميق"
    if "4-hydrogen" in m:
        return "Gemini 4 · تحليل عميق" if tier == "deep" else "Gemini 4 · ذكي"
    if "helium" in m:
        return "Gemini Helium · متوازن"
    if "3.5-flash-lite" in m:
        return "Gemini 3.5 · تفكير عميق" if tier == "deep" else "Gemini 3.5 · فوري"
    if "3.1-flash-lite" in m:
        return "Gemini 3.1 · سريع"
    return "NOVA · محلي"


def _is_model_tier_limit_zero(resp: httpx.Response) -> bool:
    """يكشف أخطاء 429 الناتجة عن عدم تفعيل الموديل على الباقة (limit: 0) حتى لا نُهدّئ مفتاح API نفسه."""
    try:
        txt = (resp.text or "").lower()
        return "limit: 0" in txt or "free tier" in txt
    except Exception:
        return False


def _build_chat_user_input(message: str, history: List[Dict[str, str]]) -> str:
    hist_lines = []
    for h in (history or [])[-8:]:
        role_lbl = "المستخدم" if h.get("role") == "user" else "نوفا"
        txt = str(h.get("content") or "").strip()
        if txt:
            hist_lines.append(f"{role_lbl}: {txt[:500]}")
    if hist_lines:
        return "سجل المحادثة السابقة:\n" + "\n".join(hist_lines) + f"\n\nرسالة المستخدم الآن:\n{message}"
    return message


def _synthesize_tool_fallback_reply(merged_ui: Dict[str, Any]) -> str:
    if merged_ui.get("voice_exam"):
        ve = merged_ui["voice_exam"]
        if ve.get("status") == "completed" and ve.get("certificate"):
            c = ve["certificate"]
            return f"ألف مبروك! نتيجتك {c['score']} من {c['total_questions']} ({c['percentage']}%) وكود شهادتك الموثّقة بـ QR هو {c['cert_code']}!"
        if ve.get("current_question"):
            cq = ve["current_question"]
            return f"السؤال {cq['question_number']} من {cq['total_questions']}: {cq['question']} — " + " | ".join(cq["options_spoken"])
    if merged_ui.get("applied_application"):
        ap = merged_ui["applied_application"]
        return f"تم التقديم بنجاح على وظيفة {ap['job_title']} في {ap['company_name']} برقم طلب {ap['id']}!"
    if merged_ui.get("jobs"):
        top = merged_ui["jobs"][0]
        return f"لقيتلك وظيفة مناسبة جدًا: {top['title']} منزلاها شركة {top['company_name']} على {top['platform_label']}. تحب أقدّم لك فيها دلوقتي ولا نعمل الاختبار الأول بالصوت؟"
    if merged_ui.get("saved_memories"):
        mem = merged_ui["saved_memories"][0]
        return f"تمام، حفظت المعلومة دي في ذاكرتك الدائمة عندي: {mem.get('content', '')}"
    return "تم تنفيذ طلبك بنجاح! قولي تحب نعمل إيه بعد كده؟"


def _call_direct_gemini_agent(
    db: Session,
    *,
    message: str,
    history: List[Dict[str, str]],
    last_jobs: List[Dict[str, Any]],
    active_exam_id: Optional[str],
    verify_origin: Optional[str],
    current_user: Optional[UserProfile],
    reasoning_mode: str = "auto",
) -> Optional[Dict[str, Any]]:
    key_pool, cascade = get_gemini_runtime_key_pool()
    if not key_pool or not cascade:
        return None

    tier = classify_nova_task_tier(message, reasoning_mode)
    model_plan = _select_nova_models_for_tier(tier, cascade)

    sys_inst = build_nova_system_instruction(
        current_user,
        last_jobs=last_jobs,
        db=db,
        active_exam_id=active_exam_id,
        for_live_voice=False,
    )
    user_input = _build_chat_user_input(message, history)

    for active_key in key_pool:
        headers = {"x-goog-api-key": active_key, "Content-Type": "application/json"}
        for model_name, gen_cfg in model_plan:
            req_timeout = 24.0 if tier == "deep" else (16.0 if "flash-lite" in model_name else 10.0)
            try:
                with httpx.Client(timeout=req_timeout) as client:
                    body1: Dict[str, Any] = {
                        "model": model_name,
                        "system_instruction": sys_inst,
                        "input": user_input,
                        "tools": NOVA_TOOLS,
                        "store": True,
                    }
                    if gen_cfg:
                        body1["generation_config"] = gen_cfg
                    r1 = client.post(GEMINI_INTERACTIONS_URL, headers=headers, json=body1)
                    if r1.status_code in {401, 403}:
                        mark_gemini_key_cooldown(active_key, 300.0)
                        break
                    if r1.status_code == 429:
                        if _is_model_tier_limit_zero(r1):
                            mark_gemini_model_cooldown(model_name, 3600.0)
                            continue
                        mark_gemini_key_cooldown(active_key, 90.0)
                        break
                    if r1.status_code in {500, 502, 503, 504}:
                        mark_gemini_model_cooldown(model_name, 120.0)
                        continue
                    if r1.status_code != 200:
                        continue

                    d1 = r1.json()
                    steps1 = d1.get("steps") or []
                    fcs = [s for s in steps1 if isinstance(s, dict) and s.get("type") == "function_call"]

                    if not fcs:
                        reply_raw, _ = _extract_gemini_steps(d1)
                        reply_clean = strip_emojis(reply_raw).strip()
                        if not reply_clean:
                            continue
                        return {
                            "engine": "gemini_direct",
                            "model": model_name,
                            "reasoning_tier": tier,
                            "model_badge": _model_badge_label(model_name, tier),
                            "intent": "conversation",
                            "mood": "happy" if any(w in reply_clean for w in ("أهلاً", "أهلا", "ممتاز", "رائع", "مبروك")) else "idle",
                            "reply_text": reply_clean,
                            "speech_text": _clean_for_speech(reply_clean),
                            "jobs": [],
                            "action": None,
                            "suggestions": ["اظهرلي الوظائف المناسبة لي", "اعمل لي اختبار صوتي", "حضّرني للإنترفيو", "ورق كعب العمل"],
                        }

                    merged_ui: Dict[str, Any] = {
                        "intent": "conversation",
                        "mood": "happy",
                        "jobs": [],
                        "action": None,
                        "suggestions": [],
                        "saved_memories": [],
                    }
                    fn_results_input: List[Dict[str, Any]] = []
                    cur_jobs = list(last_jobs)
                    cur_exam_id = active_exam_id

                    for fc in fcs[:3]:
                        fc_id = str(fc.get("id") or "")
                        fc_name = str(fc.get("name") or "")
                        fc_args = fc.get("arguments") if isinstance(fc.get("arguments"), dict) else {}
                        exec_out = execute_nova_tool(
                            db,
                            tool_name=fc_name,
                            arguments=fc_args,
                            last_jobs=cur_jobs,
                            active_exam_id=cur_exam_id,
                            verify_origin=verify_origin,
                            current_user=current_user,
                        )
                        ui_p = exec_out.get("ui_payload") or {}
                        if ui_p.get("jobs"):
                            cur_jobs = ui_p["jobs"]
                            merged_ui["jobs"] = ui_p["jobs"]
                        if "active_exam_id" in ui_p:
                            cur_exam_id = ui_p["active_exam_id"]
                            merged_ui["active_exam_id"] = ui_p["active_exam_id"]
                        if ui_p.get("saved_memories"):
                            merged_ui["saved_memories"].extend(ui_p["saved_memories"])
                        for k in ("intent", "mood", "action", "official_doc", "applied_application", "alternatives", "voice_exam", "team_members"):
                            if ui_p.get(k) is not None:
                                merged_ui[k] = ui_p[k]
                        if ui_p.get("suggestions"):
                            merged_ui["suggestions"] = ui_p["suggestions"]

                        fn_results_input.append(
                            {
                                "type": "function_result",
                                "call_id": fc_id,
                                "name": fc_name,
                                "result": json.dumps(exec_out.get("tool_result") or {}, ensure_ascii=False),
                            }
                        )

                    body2: Dict[str, Any] = {
                        "model": model_name,
                        "previous_interaction_id": d1.get("id"),
                        "system_instruction": sys_inst,
                        "tools": NOVA_TOOLS,
                        "input": fn_results_input,
                        "store": False,
                    }
                    if gen_cfg:
                        body2["generation_config"] = gen_cfg
                    r2 = client.post(GEMINI_INTERACTIONS_URL, headers=headers, json=body2)
                    reply_clean = ""
                    if r2.status_code == 200:
                        reply_raw, _ = _extract_gemini_steps(r2.json())
                        reply_clean = strip_emojis(reply_raw).strip()

                    if not reply_clean:
                        reply_clean = _synthesize_tool_fallback_reply(merged_ui)

                    return {
                        "engine": "gemini_direct",
                        "model": model_name,
                        "reasoning_tier": tier,
                        "model_badge": _model_badge_label(model_name, tier),
                        "intent": merged_ui.get("intent", "conversation"),
                        "mood": merged_ui.get("mood", "happy"),
                        "reply_text": reply_clean,
                        "speech_text": _clean_for_speech(reply_clean),
                        "jobs": merged_ui.get("jobs", []),
                        "voice_exam": merged_ui.get("voice_exam"),
                        "team_members": merged_ui.get("team_members"),
                        "active_exam_id": merged_ui.get("active_exam_id", cur_exam_id),
                        "official_doc": merged_ui.get("official_doc"),
                        "applied_application": merged_ui.get("applied_application"),
                        "alternatives": merged_ui.get("alternatives"),
                        "action": merged_ui.get("action"),
                        "saved_memories": merged_ui.get("saved_memories", []),
                        "suggestions": merged_ui.get("suggestions") or ["اعرض وظائف أخرى", "بناء Basic ATS CV"],
                    }
            except httpx.TimeoutException:
                mark_gemini_model_cooldown(model_name, 60.0)
                continue
            except Exception:
                continue

    return None


def _sse_frame(event_name: str, payload: Dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _consume_gemini_sse_stream(
    resp: httpx.Response,
    on_text_chunk: Any = None,
) -> Tuple[str, str, List[Dict[str, Any]]]:
    """يقرأ تدفق SSE من Gemini Interactions API ويستخرج (interaction_id, النص الكامل, قائمة function_calls)."""
    interaction_id = ""
    text_parts: List[str] = []
    step_types: Dict[int, str] = {}
    pending_fcs: Dict[int, Dict[str, Any]] = {}
    collected_fcs: List[Dict[str, Any]] = []

    for raw_line in resp.iter_lines():
        if not raw_line or not raw_line.startswith("data:"):
            continue
        data_str = raw_line[5:].strip()
        if not data_str or data_str == "[DONE]":
            continue
        try:
            ev = json.loads(data_str)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue

        et = str(ev.get("event_type") or "")
        if et == "interaction.created":
            inter = ev.get("interaction") or {}
            if isinstance(inter, dict) and inter.get("id"):
                interaction_id = str(inter["id"])
        elif et == "interaction.completed":
            inter = ev.get("interaction") or {}
            if isinstance(inter, dict) and inter.get("id") and not interaction_id:
                interaction_id = str(inter["id"])
        elif et == "step.start":
            idx = int(ev.get("index", 0))
            step = ev.get("step") or {}
            if isinstance(step, dict):
                st_type = str(step.get("type") or "")
                step_types[idx] = st_type
                if st_type == "function_call":
                    pending_fcs[idx] = {
                        "id": str(step.get("id") or step.get("call_id") or ""),
                        "name": str(step.get("name") or ""),
                        "arguments": step.get("arguments") if isinstance(step.get("arguments"), dict) else {},
                        "raw_args": "",
                    }
        elif et == "step.delta":
            idx = int(ev.get("index", 0))
            delta = ev.get("delta") or {}
            if not isinstance(delta, dict):
                continue
            st_type = step_types.get(idx, "")
            if st_type == "model_output" and delta.get("type") == "text":
                chunk = strip_emojis(delta.get("text") or "")
                if chunk:
                    text_parts.append(chunk)
                    if on_text_chunk:
                        on_text_chunk(chunk)
            elif st_type == "function_call" or idx in pending_fcs:
                fc = pending_fcs.setdefault(idx, {"id": "", "name": "", "arguments": {}, "raw_args": ""})
                if delta.get("id") or delta.get("call_id"):
                    fc["id"] = str(delta.get("id") or delta.get("call_id"))
                if delta.get("name"):
                    fc["name"] = str(delta.get("name"))
                if isinstance(delta.get("arguments"), str):
                    fc["raw_args"] += delta["arguments"]
                elif isinstance(delta.get("arguments"), dict):
                    fc["arguments"] = delta["arguments"]
        elif et == "step.stop":
            idx = int(ev.get("index", 0))
            if idx in pending_fcs:
                fc = pending_fcs.pop(idx)
                if fc.get("raw_args") and not fc.get("arguments"):
                    try:
                        fc["arguments"] = json.loads(fc["raw_args"])
                    except Exception:
                        fc["arguments"] = {}
                if fc.get("name"):
                    collected_fcs.append({"id": fc["id"], "name": fc["name"], "arguments": fc["arguments"]})

    for fc in pending_fcs.values():
        if fc.get("name"):
            collected_fcs.append({"id": fc["id"], "name": fc["name"], "arguments": fc.get("arguments") or {}})

    return interaction_id, "".join(text_parts).strip(), collected_fcs


def stream_nova_chat_events(
    db: Session,
    *,
    message: str,
    history: Optional[List[Dict[str, str]]] = None,
    last_jobs: Optional[List[Dict[str, Any]]] = None,
    active_exam_id: Optional[str] = None,
    verify_origin: Optional[str] = None,
    current_user: Optional[UserProfile] = None,
    reasoning_mode: str = "auto",
) -> Iterator[str]:
    """بث حي كلمة بكلمة (SSE) لمحادثة NOVA 4.0 مع موجّه الموديلات الذكي والذاكرة الدائمة والأدوات."""
    msg = (message or "").strip()
    prev_jobs = list(last_jobs or [])
    auto_memories = nova_memory_service.extract_and_save_memories_from_text(db, current_user, msg)
    tier = classify_nova_task_tier(msg, reasoning_mode)

    key_pool, cascade = get_gemini_runtime_key_pool()
    if key_pool and cascade:
        model_plan = _select_nova_models_for_tier(tier, cascade)
        sys_inst = build_nova_system_instruction(
            current_user,
            last_jobs=prev_jobs,
            db=db,
            active_exam_id=active_exam_id,
            for_live_voice=False,
        )
        user_input = _build_chat_user_input(msg, list(history or []))

        for active_key in key_pool:
            headers = {"x-goog-api-key": active_key, "Content-Type": "application/json"}
            for model_name, gen_cfg in model_plan:
                badge = _model_badge_label(model_name, tier)
                req_timeout = 24.0 if tier == "deep" else (16.0 if "flash-lite" in model_name else 12.0)
                body1: Dict[str, Any] = {
                    "model": model_name,
                    "system_instruction": sys_inst,
                    "input": user_input,
                    "tools": NOVA_TOOLS,
                    "stream": True,
                    "store": True,
                }
                if gen_cfg:
                    body1["generation_config"] = gen_cfg

                try:
                    with httpx.Client(timeout=req_timeout) as client:
                        with client.stream("POST", GEMINI_INTERACTIONS_URL, headers=headers, json=body1) as sr1:
                            if sr1.status_code in {401, 403}:
                                mark_gemini_key_cooldown(active_key, 300.0)
                                break
                            if sr1.status_code == 429:
                                err_body = sr1.read().decode("utf-8", errors="ignore").lower()
                                if "limit: 0" in err_body or "free tier" in err_body:
                                    mark_gemini_model_cooldown(model_name, 3600.0)
                                    continue
                                mark_gemini_key_cooldown(active_key, 90.0)
                                break
                            if sr1.status_code in {500, 502, 503, 504}:
                                mark_gemini_model_cooldown(model_name, 120.0)
                                continue
                            if sr1.status_code != 200:
                                continue

                            yield _sse_frame("meta", {
                                "model": model_name,
                                "reasoning_tier": tier,
                                "model_badge": badge,
                                "saved_memories": auto_memories,
                            })

                            streamed_chunks: List[str] = []
                            inter_id = ""
                            step_types: Dict[int, str] = {}
                            pending_fcs: Dict[int, Dict[str, Any]] = {}
                            collected_fcs: List[Dict[str, Any]] = []

                            for raw_line in sr1.iter_lines():
                                if not raw_line or not raw_line.startswith("data:"):
                                    continue
                                data_str = raw_line[5:].strip()
                                if not data_str or data_str == "[DONE]":
                                    continue
                                try:
                                    ev = json.loads(data_str)
                                except Exception:
                                    continue
                                if not isinstance(ev, dict):
                                    continue
                                et = str(ev.get("event_type") or "")
                                if et in ("interaction.created", "interaction.completed"):
                                    inter = ev.get("interaction") or {}
                                    if isinstance(inter, dict) and inter.get("id"):
                                        inter_id = str(inter["id"])
                                elif et == "step.start":
                                    idx = int(ev.get("index", 0))
                                    step = ev.get("step") or {}
                                    if isinstance(step, dict):
                                        st_type = str(step.get("type") or "")
                                        step_types[idx] = st_type
                                        if st_type == "function_call":
                                            pending_fcs[idx] = {
                                                "id": str(step.get("id") or step.get("call_id") or ""),
                                                "name": str(step.get("name") or ""),
                                                "arguments": step.get("arguments") if isinstance(step.get("arguments"), dict) else {},
                                                "raw_args": "",
                                            }
                                elif et == "step.delta":
                                    idx = int(ev.get("index", 0))
                                    delta = ev.get("delta") or {}
                                    if not isinstance(delta, dict):
                                        continue
                                    st_type = step_types.get(idx, "")
                                    if st_type == "model_output" and delta.get("type") == "text":
                                        piece = strip_emojis(delta.get("text") or "")
                                        if piece:
                                            streamed_chunks.append(piece)
                                            yield _sse_frame("delta", {"text": piece})
                                    elif st_type == "function_call" or idx in pending_fcs:
                                        fc = pending_fcs.setdefault(idx, {"id": "", "name": "", "arguments": {}, "raw_args": ""})
                                        if delta.get("id") or delta.get("call_id"):
                                            fc["id"] = str(delta.get("id") or delta.get("call_id"))
                                        if delta.get("name"):
                                            fc["name"] = str(delta.get("name"))
                                        if isinstance(delta.get("arguments"), str):
                                            fc["raw_args"] += delta["arguments"]
                                        elif isinstance(delta.get("arguments"), dict):
                                            fc["arguments"] = delta["arguments"]
                                elif et == "step.stop":
                                    idx = int(ev.get("index", 0))
                                    if idx in pending_fcs:
                                        fc = pending_fcs.pop(idx)
                                        if fc.get("raw_args") and not fc.get("arguments"):
                                            try:
                                                fc["arguments"] = json.loads(fc["raw_args"])
                                            except Exception:
                                                fc["arguments"] = {}
                                        if fc.get("name"):
                                            collected_fcs.append({"id": fc["id"], "name": fc["name"], "arguments": fc["arguments"]})

                        for fc in pending_fcs.values():
                            if fc.get("name"):
                                collected_fcs.append({"id": fc["id"], "name": fc["name"], "arguments": fc.get("arguments") or {}})

                        if not collected_fcs:
                            reply_clean = "".join(streamed_chunks).strip()
                            if not reply_clean:
                                continue
                            mem_count = len(nova_memory_service.list_user_memories(db, current_user, limit=25))
                            yield _sse_frame("done", {
                                "engine": "gemini_direct",
                                "model": model_name,
                                "reasoning_tier": tier,
                                "model_badge": badge,
                                "intent": "conversation",
                                "mood": "happy" if any(w in reply_clean for w in ("أهلاً", "أهلا", "ممتاز", "رائع", "مبروك")) else "idle",
                                "reply_text": reply_clean,
                                "speech_text": _clean_for_speech(reply_clean),
                                "jobs": [],
                                "action": None,
                                "saved_memories": auto_memories,
                                "memory_count": mem_count,
                                "suggestions": ["اظهرلي الوظائف المناسبة لي", "اعمل لي اختبار صوتي", "حضّرني للإنترفيو", "ورق كعب العمل"],
                            })
                            return

                        # تنفيذ الأدوات ثم بث الرد النهائي حيًا كلمة بكلمة!
                        yield _sse_frame("status", {"text": "خليك معايا… بجهّزلك البيانات الحقيقية أهو"})
                        merged_ui: Dict[str, Any] = {
                            "intent": "conversation",
                            "mood": "happy",
                            "jobs": [],
                            "action": None,
                            "suggestions": [],
                            "saved_memories": list(auto_memories),
                        }
                        fn_results_input: List[Dict[str, Any]] = []
                        cur_jobs = list(prev_jobs)
                        cur_exam_id = active_exam_id

                        for fc in collected_fcs[:3]:
                            exec_out = execute_nova_tool(
                                db,
                                tool_name=str(fc.get("name") or ""),
                                arguments=fc.get("arguments") if isinstance(fc.get("arguments"), dict) else {},
                                last_jobs=cur_jobs,
                                active_exam_id=cur_exam_id,
                                verify_origin=verify_origin,
                                current_user=current_user,
                            )
                            ui_p = exec_out.get("ui_payload") or {}
                            if ui_p.get("jobs"):
                                cur_jobs = ui_p["jobs"]
                                merged_ui["jobs"] = ui_p["jobs"]
                            if "active_exam_id" in ui_p:
                                cur_exam_id = ui_p["active_exam_id"]
                                merged_ui["active_exam_id"] = ui_p["active_exam_id"]
                            if ui_p.get("saved_memories"):
                                merged_ui["saved_memories"].extend(ui_p["saved_memories"])
                            for k in ("intent", "mood", "action", "official_doc", "applied_application", "alternatives", "voice_exam", "team_members"):
                                if ui_p.get(k) is not None:
                                    merged_ui[k] = ui_p[k]
                            if ui_p.get("suggestions"):
                                merged_ui["suggestions"] = ui_p["suggestions"]
                            fn_results_input.append({
                                "type": "function_result",
                                "call_id": str(fc.get("id") or ""),
                                "name": str(fc.get("name") or ""),
                                "result": json.dumps(exec_out.get("tool_result") or {}, ensure_ascii=False),
                            })

                        streamed_turn2: List[str] = []
                        if inter_id:
                            body2: Dict[str, Any] = {
                                "model": model_name,
                                "previous_interaction_id": inter_id,
                                "system_instruction": sys_inst,
                                "tools": NOVA_TOOLS,
                                "input": fn_results_input,
                                "stream": True,
                                "store": False,
                            }
                            if gen_cfg:
                                body2["generation_config"] = gen_cfg
                            with client.stream("POST", GEMINI_INTERACTIONS_URL, headers=headers, json=body2) as sr2:
                                if sr2.status_code == 200:
                                    st2_types: Dict[int, str] = {}
                                    for raw_line in sr2.iter_lines():
                                        if not raw_line or not raw_line.startswith("data:"):
                                            continue
                                        ds = raw_line[5:].strip()
                                        if not ds or ds == "[DONE]":
                                            continue
                                        try:
                                            ev2 = json.loads(ds)
                                        except Exception:
                                            continue
                                        if not isinstance(ev2, dict):
                                            continue
                                        et2 = str(ev2.get("event_type") or "")
                                        if et2 == "step.start":
                                            s2 = ev2.get("step") or {}
                                            if isinstance(s2, dict):
                                                st2_types[int(ev2.get("index", 0))] = str(s2.get("type") or "")
                                        elif et2 == "step.delta":
                                            i2 = int(ev2.get("index", 0))
                                            d2 = ev2.get("delta") or {}
                                            if st2_types.get(i2) == "model_output" and isinstance(d2, dict) and d2.get("type") == "text":
                                                piece2 = strip_emojis(d2.get("text") or "")
                                                if piece2:
                                                    streamed_turn2.append(piece2)
                                                    yield _sse_frame("delta", {"text": piece2})

                        reply_clean = "".join(streamed_turn2).strip() or "".join(streamed_chunks).strip()
                        if not reply_clean:
                            reply_clean = _synthesize_tool_fallback_reply(merged_ui)
                            yield _sse_frame("delta", {"text": reply_clean})

                        mem_count = len(nova_memory_service.list_user_memories(db, current_user, limit=25))
                        yield _sse_frame("done", {
                            "engine": "gemini_direct",
                            "model": model_name,
                            "reasoning_tier": tier,
                            "model_badge": badge,
                            "intent": merged_ui.get("intent", "conversation"),
                            "mood": merged_ui.get("mood", "happy"),
                            "reply_text": reply_clean,
                            "speech_text": _clean_for_speech(reply_clean),
                            "jobs": merged_ui.get("jobs", []),
                            "voice_exam": merged_ui.get("voice_exam"),
                            "team_members": merged_ui.get("team_members"),
                            "active_exam_id": merged_ui.get("active_exam_id", cur_exam_id),
                            "official_doc": merged_ui.get("official_doc"),
                            "applied_application": merged_ui.get("applied_application"),
                            "alternatives": merged_ui.get("alternatives"),
                            "action": merged_ui.get("action"),
                            "saved_memories": merged_ui.get("saved_memories", []),
                            "memory_count": mem_count,
                            "suggestions": merged_ui.get("suggestions") or ["اعرض وظائف أخرى", "بناء Basic ATS CV"],
                        })
                        return
                except httpx.TimeoutException:
                    mark_gemini_model_cooldown(model_name, 60.0)
                    continue
                except Exception:
                    continue

    # خط الدفاع الأوفلاين المدمج (يُبث بسلاسة حتى لو انقطع الإنترنت أو المفتاح)
    fb = _offline_fallback_nova(
        db,
        message=msg,
        last_jobs=prev_jobs,
        active_exam_id=active_exam_id,
        verify_origin=verify_origin,
        current_user=current_user,
    )
    fb["reasoning_tier"] = tier
    fb["model_badge"] = "NOVA · محلي سريع"
    fb["saved_memories"] = auto_memories
    fb["memory_count"] = len(nova_memory_service.list_user_memories(db, current_user, limit=25))
    yield _sse_frame("meta", {"model": fb.get("model", "rule-bridge-local"), "reasoning_tier": tier, "model_badge": fb["model_badge"], "saved_memories": auto_memories})
    if fb.get("reply_text"):
        yield _sse_frame("delta", {"text": fb["reply_text"]})
    yield _sse_frame("done", fb)


# ---------------------------------------------------------------------------
# 8) خط الدفاع الاحتياطي فقط في حالة عدم وجود مفتاح API (الاختبارات / الأوفلاين)
# ---------------------------------------------------------------------------


def _offline_fallback_nova(
    db: Session,
    *,
    message: str,
    last_jobs: List[Dict[str, Any]],
    active_exam_id: Optional[str],
    verify_origin: Optional[str],
    current_user: Optional[UserProfile],
) -> Dict[str, Any]:
    msg = (message or "").strip()
    low = msg.lower()
    fname = _first_name(current_user) or "صديقي"

    # إجابة على سؤال اختبار صوتي نشط
    if active_exam_id:
        idx = -1
        if any(w in low for w in ("أ", "ا ", "الأول", "الاول", "1")):
            idx = 0
        elif any(w in low for w in ("ب", "الثاني", "التاني", "2")):
            idx = 1
        elif any(w in low for w in ("ج", "الثالث", "التالت", "3")):
            idx = 2
        elif any(w in low for w in ("د", "الرابع", "4")):
            idx = 3
        if idx >= 0:
            out = execute_nova_tool(
                db,
                tool_name="answer_voice_exam_question",
                arguments={"exam_id": active_exam_id, "selected_option_index": idx},
                last_jobs=last_jobs,
                active_exam_id=active_exam_id,
                verify_origin=verify_origin,
                current_user=current_user,
            )
            ui_p = out["ui_payload"]
            ve = ui_p.get("voice_exam") or {}
            if ve.get("status") == "completed" and ve.get("certificate"):
                c = ve["certificate"]
                reply = f"مبروك يا {fname}! نتيجتك {c['score']} من {c['total_questions']} ({c['percentage']}%) وصدرتلك شهادة QR كودها {c['cert_code']}!"
            elif ve.get("current_question"):
                cq = ve["current_question"]
                reply = f"السؤال {cq['question_number']} من {cq['total_questions']}: {cq['question']} — " + " | ".join(cq["options_spoken"])
            else:
                reply = "تم تسجيل إجابتك!"
            return {"engine": "builtin_fallback", "model": "rule-bridge-local", "reply_text": reply, "speech_text": _clean_for_speech(reply), **ui_p}

    if any(w in low for w in ("تيم", "فريق", "اعضاء", "أعضاء", "مين عمل", "صنع المشروع", "easy way", "ايزي واي")):
        out = execute_nova_tool(db, tool_name="get_team_members", arguments={}, current_user=current_user)
        ui_p = out["ui_payload"]
        mems = ui_p.get("team_members") or []
        names = "، ".join(f"{m['name_ar']} ({m['title_ar']})" for m in mems)
        reply = (
            f"منصة RULE BRIDGE ومساعد NOVA من تطوير فريق Easy Way Development Team "
            f"بمدرسة الأورمان الثانوية لتكنولوجيا الحاسبات والإلكترونيات بالمعادي، وأعضاؤه هم: {names}."
        )
        return {"engine": "builtin_fallback", "model": "rule-bridge-local", "reply_text": reply, "speech_text": _clean_for_speech(reply), **ui_p}

    if any(w in low for w in ("اختبار", "امتحان", "اختبرني")):
        out = execute_nova_tool(
            db,
            tool_name="start_voice_exam",
            arguments={"job_rank": 1},
            last_jobs=last_jobs,
            verify_origin=verify_origin,
            current_user=current_user,
        )
        ui_p = out["ui_payload"]
        cq = (ui_p.get("voice_exam") or {}).get("current_question") or {}
        reply = f"يلا نبدأ الاختبار الصوتي يا {fname}! السؤال 1: {cq.get('question', '')} — " + " | ".join(cq.get("options_spoken") or [])
        return {"engine": "builtin_fallback", "model": "rule-bridge-local", "reply_text": reply, "speech_text": _clean_for_speech(reply), **ui_p}

    if any(w in low for w in ("قدّم", "قدم", "قدملي", "تقديم", "apply")):
        rank = 2 if any(w in low for w in ("الثانية", "التانية", "2")) else (3 if any(w in low for w in ("الثالثة", "التالتة", "3")) else 1)
        out = execute_nova_tool(db, tool_name="apply_to_job", arguments={"job_rank": rank}, last_jobs=last_jobs, current_user=current_user)
        ui_p = out["ui_payload"]
        tr = out["tool_result"]
        if tr.get("ok") and not tr.get("external"):
            reply = f"مبروك يا {fname}! قدّمت لك فعليًا على «{tr['job_title']}» في {tr['company']} برقم طلب {tr['application_id']}."
        elif tr.get("already_applied"):
            reply = f"يا {fname}، أنت بالفعل مقدّم على «{tr.get('job_title')}» من قبل، تقدر تتابع حالتها من لوحة التحكم."
        else:
            reply = tr.get("message") or f"قولّي الأول اسم الوظيفة يا {fname} عشان أعرضهالك وأقدّم لك عليها فورًا."
        return {"engine": "builtin_fallback", "model": "rule-bridge-local", "reply_text": reply, "speech_text": _clean_for_speech(reply), **ui_p}

    if any(w in low for w in ("كعب عمل", "كعب العمل", "نموذج 111", "مسوغات", "فيش", "تأمينات", "برنت", "بطاقة", "أوراق")):
        out = execute_nova_tool(db, tool_name="get_official_docs", arguments={"query": msg}, last_jobs=last_jobs, current_user=current_user)
        ui_p = out["ui_payload"]
        tr = out["tool_result"]
        if tr.get("found"):
            reply = f"بخصوص {tr['title']} ({tr['authority']}): أهم الأوراق هي {', '.join(tr['required_documents'][:4])}."
            if tr.get("hotline"):
                reply += f" والخط الساخن الرسمي هو {tr['hotline']}."
        else:
            reply = f"أقدر أساعدك في أي ورقة رسمية مصرية يا {fname} زي كعب العمل أو نموذج 111 أو مسوغات التعيين."
        return {"engine": "builtin_fallback", "model": "rule-bridge-local", "reply_text": reply, "speech_text": _clean_for_speech(reply), **ui_p}

    if any(w in low for w in ("كورس", "كورسات", "roadmap", "خارطة طريق")):
        out = execute_nova_tool(db, tool_name="open_platform_feature", arguments={"feature": "course", "job_title": msg}, last_jobs=last_jobs, current_user=current_user)
        reply = f"جهّزتلك الكورس التأهيلي وخارطة الطريق يا {fname}، اضغط على الزر تحت عشان نبدأ فورًا!"
        return {"engine": "builtin_fallback", "model": "rule-bridge-local", "reply_text": reply, "speech_text": _clean_for_speech(reply), **out["ui_payload"]}

    if any(w in low for w in ("وظيفة", "وظائف", "وظايف", "شغل", "ذوي الهمم", "مكفوف", "أونلاين", "اونلاين", "طلاب", "تدريب")):
        pwd = any(w in low for w in ("ذوي الهمم", "مكفوف", "كفيف", "بصر", "همم"))
        rem = any(w in low for w in ("أونلاين", "اونلاين", "عن بعد", "remote", "البيت"))
        stu = any(w in low for w in ("طالب", "طلاب", "للطلاب"))
        free = any(w in low for w in ("تدريب مجاني", "منحة", "depi", "iti"))
        out = execute_nova_tool(
            db,
            tool_name="search_real_jobs",
            arguments={"query": msg, "pwd_only": pwd, "remote_only": rem, "student_only": stu, "free_training_only": free},
            last_jobs=last_jobs,
            current_user=current_user,
        )
        ui_p = out["ui_payload"]
        jobs = ui_p.get("jobs") or []
        if jobs:
            top = jobs[0]
            reply = f"يا {fname}، ظهرتلك الوظايف قدامك! لقيتلك وظيفة مناسبة جدًا: «{top['title']}» منزلاها شركة {top['company_name']} على {top['platform_label']}. تحب أقدّم لك فيها دلوقتي ولا نعمل الاختبار الأول بالصوت؟"
        else:
            reply = f"مفيش إعلانات مطابقة حاليًا يا {fname}، لكن جبتلك مجالات قريبة نقدر نبدأ فيها!"
        return {"engine": "builtin_fallback", "model": "rule-bridge-local", "reply_text": reply, "speech_text": _clean_for_speech(reply), **ui_p}

    reply = f"أهلاً يا {fname}! أنا نوفا (NOVA) من فريق Easy Way. قولي بتدور على وظيفة إيه أو تحب أظهرلك الوظايف المناسبة دلوقتي؟"
    return {
        "engine": "builtin_fallback",
        "model": "rule-bridge-local",
        "intent": "greeting",
        "mood": "happy",
        "reply_text": reply,
        "speech_text": _clean_for_speech(reply),
        "jobs": [],
        "action": None,
        "suggestions": ["اظهرلي الوظائف المناسبة لي", "وظائف ذوي الهمم", "شغل أونلاين", "ورق كعب العمل"],
    }


def nova_chat(
    db: Session,
    *,
    message: str,
    history: Optional[List[Dict[str, str]]] = None,
    last_jobs: Optional[List[Dict[str, Any]]] = None,
    active_exam_id: Optional[str] = None,
    verify_origin: Optional[str] = None,
    current_user: Optional[UserProfile] = None,
    reasoning_mode: str = "auto",
) -> Dict[str, Any]:
    msg = (message or "").strip()
    prev_jobs = list(last_jobs or [])
    auto_memories = nova_memory_service.extract_and_save_memories_from_text(db, current_user, msg)
    tier = classify_nova_task_tier(msg, reasoning_mode)

    direct = _call_direct_gemini_agent(
        db,
        message=msg,
        history=list(history or []),
        last_jobs=prev_jobs,
        active_exam_id=active_exam_id,
        verify_origin=verify_origin,
        current_user=current_user,
        reasoning_mode=reasoning_mode,
    )
    if direct is not None:
        all_saved = list(auto_memories) + list(direct.get("saved_memories") or [])
        direct["saved_memories"] = all_saved
        direct["memory_count"] = len(nova_memory_service.list_user_memories(db, current_user, limit=25))
        return direct

    fb = _offline_fallback_nova(
        db,
        message=msg,
        last_jobs=prev_jobs,
        active_exam_id=active_exam_id,
        verify_origin=verify_origin,
        current_user=current_user,
    )
    fb["reasoning_tier"] = tier
    fb["model_badge"] = "NOVA · محلي سريع"
    fb["saved_memories"] = auto_memories
    fb["memory_count"] = len(nova_memory_service.list_user_memories(db, current_user, limit=25))
    return fb
