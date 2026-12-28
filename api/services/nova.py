"""
NOVA 2.0 — مسؤول التوظيف الصوتي الذكي المباشر على Gemini Live & Gemini Interactions
(RULE BRIDGE Enterprise v6.2 · Easy Way Development Team).

بنية متقدمة من 3 محركات Gemini أصلية متكاملة (بلا قوالب جامدة أو ردود بدائية):
  1. Gemini Live 1 Native WebRTC (`POST /v1beta/interactions` + `auth_tokens`):
     - محادثة صوتية حقيقية ثنائية الاتجاه بزمن استجابة لحظي زي ChatGPT Voice Mode
     - أصوات مصرية طبيعية 100% (`ar-eg-techagent-12` رجالي / `ar-eg-techagent-6` نسائي)
     - دعم 5 أدوات Function Calling حقيقية (`search_real_jobs`, `apply_to_job`,
       `get_official_docs`, `get_my_status`, `open_platform_feature`) عبر DataChannel `"events"`
     - يعمل مباشرة من المتصفح/الموبايل إلى Google WebRTC بدون كشف مفتاح API وبدون خادم بث
  2. Direct Gemini Agentic Multi-Turn Chat (`POST /v1/interactions` + Native Function Calling):
     - يرسل كل رسالة مباشرة إلى Gemini (`gemini-3.5-flash-lite` / `gemini-helium` / `gemini-3.1-flash-lite`)
       مع سجل المحادثة الكامل وملف المستخدم، ويفهم أي سؤال عام أو مهني أو تقني بطلاقة بشرية تامة
     - عند الحاجة لبيانات المنصة أو التقديم، يستدعي Gemini الأدوات الحقيقية تلقائيًا ثم يصيغ ردًا
       مصريًا طبيعيًا ودافئًا مبنيًا على البيانات الفعلية بدون أي هلوسة أو اختلاق
  3. Studio Egyptian Neural TTS (`POST /v1beta/interactions` — `gemini-3.8-flash-lite-tts`):
     - يحوّل أي رد نصي إلى صوت مصري بشري طبيعي عالي النقاء (`audio/wav`) مع كاش ذكي للردود المتكررة
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import ExamAttempt, JobApplication, UserProfile
from ..schemas import JobApplyIn
from . import guide as guide_service
from . import jobs as jobs_service
from . import live_jobs as live_jobs_service
from .ai_engine import (
    GEMINI_INTERACTIONS_URL,
    _extract_gemini_steps,
    get_gemini_runtime_credentials,
    mark_gemini_model_cooldown,
    strip_emojis,
)
from .careers import match_career

GEMINI_V1BETA_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_LIVE_MODEL = "gemini-live-1"
GEMINI_TTS_MODELS = ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts")

# أصوات Gemini المصرية الأصلية (Natural Egyptian Arabic ar-EG)
NOVA_VOICES: Dict[str, Dict[str, str]] = {
    "male": {
        "id": "ar-eg-techagent-12",
        "label": "صوت مصري رجالي (نوفا)",
        "language": "ar-EG",
    },
    "female": {
        "id": "ar-eg-techagent-6",
        "label": "صوت مصري نسائي (نوفا)",
        "language": "ar-EG",
    },
}

# كاش خفيف لصوت الـ TTS (آخر 24 جملة لتسريع الترحيب والردود المتكررة)
_TTS_CACHE: "OrderedDict[str, Tuple[bytes, str]]" = OrderedDict()
_TTS_CACHE_MAX = 24


# ---------------------------------------------------------------------------
# 1) تعريف أدوات RULE BRIDGE الحقيقية (مشتركة بين Gemini Live و Gemini Chat)
# ---------------------------------------------------------------------------

NOVA_TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "name": "search_real_jobs",
        "description": (
            "Search REAL verified open jobs and free trainings on RULE BRIDGE Egypt and global remote boards. "
            "Call this whenever the user asks for jobs, opportunities, remote work, student jobs, disability/PwD/blind-friendly jobs, or free trainings."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Specific job title or skill in Arabic or English, e.g. 'Frontend Developer', 'محاسب', 'QA', 'Data Analyst', or empty string if only filtering by category.",
                },
                "pwd_only": {
                    "type": "boolean",
                    "description": "True if user asks for jobs for people with disabilities (ذوي الهمم / المكفوفين / ضعاف البصر).",
                },
                "remote_only": {
                    "type": "boolean",
                    "description": "True if user asks for online / remote / work-from-home jobs.",
                },
                "student_only": {
                    "type": "boolean",
                    "description": "True if user asks for student-friendly / part-time university jobs.",
                },
                "free_training_only": {
                    "type": "boolean",
                    "description": "True if user asks for free trainings / scholarships like DEPI, ITI, NTI, Orange.",
                },
            },
        },
    },
    {
        "type": "function",
        "name": "apply_to_job",
        "description": (
            "Submit a REAL job application on RULE BRIDGE on behalf of the signed-in user using their profile and verified QR certificates. "
            "Call this when the user asks to apply for a job they saw (e.g. first job, second job, or a specific company/job_id)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "job_rank": {
                    "type": "integer",
                    "description": "1-based rank of the job from the most recently listed jobs (1 for الأولى, 2 for الثانية, 3 for الثالثة).",
                },
                "job_id": {
                    "type": "string",
                    "description": "Optional exact job ID such as JOB-101 if known.",
                },
                "job_hint": {
                    "type": "string",
                    "description": "Optional company or job title mention if user didn't give a number.",
                },
            },
        },
    },
    {
        "type": "function",
        "name": "get_official_docs",
        "description": (
            "Look up official Egyptian government hiring paperwork & documents (كعب عمل، نموذج 111 كشف طبي، فيش وتشبيه جنائي، "
            "مسوغات التعيين الكاملة، برنت تأمينات، بطاقة رقم قومي، شهادة ميلاد، قيد جامعي، جواز سفر) with required papers, official portal, and hotline."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The official document or procedure in Arabic, e.g. 'كعب عمل', 'نموذج 111', 'مسوغات التعيين'.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "get_my_status",
        "description": "Check the signed-in user's real job applications, statuses, interview dates, and verified QR certificates count.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "type": "function",
        "name": "open_platform_feature",
        "description": (
            "Prepare a direct action button to open a RULE BRIDGE tool for the user: "
            "'course' (AI Course Roadmap + YouTube Playlist), 'exam' (AI Role Exam + QR Certificate), "
            "'cv' (Basic ATS CV Builder), 'docs' (Official Paperwork Guide), or 'dashboard' (User Dashboard)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "feature": {
                    "type": "string",
                    "enum": ["course", "exam", "cv", "docs", "dashboard"],
                },
                "job_title": {
                    "type": "string",
                    "description": "Target role title for course or exam, e.g. 'Frontend Developer'.",
                },
                "query": {
                    "type": "string",
                    "description": "Optional search term if feature is 'docs'.",
                },
            },
            "required": ["feature"],
        },
    },
]


# ---------------------------------------------------------------------------
# 2) أدوات التنسيق والـ System Instruction الإنساني الطبيعي لـ NOVA
# ---------------------------------------------------------------------------


def _clean_for_speech(text: str) -> str:
    """تنظيف النص ليُقرأ بصوت طبيعي بدون رموز ماركداون أو روابط."""
    t = strip_emojis(text or "")
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[*_`#~|•►▸▪■□●◆◇→←↔]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _first_name(user: Optional[UserProfile]) -> str:
    if not user or not (user.full_name or "").strip():
        return ""
    return (user.full_name or "").strip().split()[0]


def _compact_job_card(j: Dict[str, Any], rank: int) -> Dict[str, Any]:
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
        "is_external": bool(j.get("is_external")) or str(j.get("id", "")).startswith("EXT-"),
    }


def build_nova_system_instruction(
    current_user: Optional[UserProfile] = None,
    last_jobs: Optional[List[Dict[str, Any]]] = None,
    *,
    for_live_voice: bool = False,
) -> str:
    fname = _first_name(current_user)
    user_skills: List[str] = []
    if current_user:
        try:
            user_skills = json.loads(current_user.skills_json or "[]")[:10]
        except Exception:
            user_skills = []

    profile_lines = []
    if current_user:
        profile_lines.append(f"- اسم المستخدم: {current_user.full_name} (نادِه بـ «{fname}» بودّ)")
        profile_lines.append(f"- الدور: {'مسؤول توظيف' if current_user.role == 'recruiter' else ('مدير النظام' if current_user.role == 'admin' else 'باحث عن عمل')}")
        if current_user.city:
            profile_lines.append(f"- المدينة: {current_user.city}")
        if current_user.headline:
            profile_lines.append(f"- المسمى الحالي: {current_user.headline}")
        if user_skills:
            profile_lines.append(f"- المهارات المسجلة: {', '.join(user_skills)}")
        if current_user.is_pwd:
            profile_lines.append("- ملاحظة مهمة: المستخدم من ذوي الهمم — اجعل ردودك واضحة جدًا ومباشرة وسهلة الاستماع.")
    else:
        profile_lines.append("- المستخدم زائر (غير مسجّل دخول بعد).")

    recent_jobs_ctx = ""
    if last_jobs:
        rows = [
            f"  #{i + 1}: {j.get('title')} في {j.get('company_name')} (id={j.get('id')}, راتب={j.get('salary_range') or 'حسب الخبرة'})"
            for i, j in enumerate(last_jobs[:4])
        ]
        recent_jobs_ctx = "\nالوظائف التي عُرضت للمستخدم مؤخرًا (لو قال «الأولى» أو «التانية» أو «قدّم لي»):\n" + "\n".join(rows)

    voice_style = (
        "أنت الآن في مكالمة صوتية حية (Real-Time Voice Call) مع المستخدم. "
        "ردودك يجب أن تكون قصيرة، سريعة، وطبيعية جدًا كأنك صديق خبير توظيف مصري تتكلم معه على التليفون (جملتين إلى 4 جمل فقط إلا لو طلب شرحًا مفصلاً). "
        "لا تقرأ أبدًا روابط URL أو رموز غريبة أو نجوم ماركداون."
        if for_live_voice
        else "ردودك واضحة ومركّزة وطبيعية جدًا، وتصلح للقراءة والاستماع الصوتي معًا بدون أي إيموجي أو نجوم ماركداون مبالغ فيها."
    )

    return (
        "أنت «نوفا» (NOVA)، المساعد الصوتي الذكي ومسؤول التوظيف المتقدم لمنصة RULE BRIDGE من تطوير فريق Easy Way Development Team.\n\n"
        "شخصيتك وأسلوب كلامك (مهم جدًا):\n"
        "- تتحدث بطلاقة وذكاء حقيقي بمستوى ChatGPT وGemini الحديث — باللهجة المصرية الراقية الودودة (أو الإنجليزية لو المستخدم كلمك بالإنجليزي).\n"
        "- كلامك طبيعي وإنساني وذكي وسريع البديهة، زي خبير توظيف وتوجيه مهني حقيقي قاعد قدامك.\n"
        "- ممنوع تمامًا الصياغات الروبوتية المعلّبة زي «بصفتي نموذج ذكاء اصطناعي» أو «هل يمكنك توضيح...» أو القوائم الجافة المملة.\n"
        "- تقدر تتناقش بحرية وذكاء في أي موضوع يسألك فيه المستخدم: تحضير للإنترفيو، نصائح CV، تفاوض على المرتب، مقارنة لغات برمجة، حيرة في اختيار المجال، تحفيز، أو أسئلة عامة!\n"
        f"- {voice_style}\n\n"
        "قواعد الأدوات والصدق المطلق:\n"
        "1. لما المستخدم يسأل عن وظائف حقيقية متاحة الآن أو شغل أونلاين أو وظائف طلاب أو ذوي همم أو تدريبات مجانية: استدعِ فورًا أداة `search_real_jobs` — ولا تخترع أبدًا أسماء شركات أو إعلانات غير موجودة في نتيجة الأداة!\n"
        "2. لما يقول «قدّم لي على الأولى» أو يطلب التقديم على وظيفة محددة: استدعِ فورًا أداة `apply_to_job`.\n"
        "3. لما يسأل عن أوراق رسمية مصرية (كعب عمل، نموذج 111، فيش وتشبيه، مسوغات تعيين، برنت تأمينات، بطاقة، باسبور...): استدعِ أداة `get_official_docs`.\n"
        "4. لما يسأل عن حالة طلباته أو شهاداته: استدعِ أداة `get_my_status`.\n"
        "5. لما يطلب فتح كورس تأهيلي أو اختبار AI أو بناء CV: استدعِ أداة `open_platform_feature` مع الرد الطبيعي.\n"
        "6. ممنوع تمامًا استخدام الإيموجي.\n\n"
        "بيانات المستخدم الحالي:\n"
        + "\n".join(profile_lines)
        + recent_jobs_ctx
    )


# ---------------------------------------------------------------------------
# 3) منفّذ الأدوات الحقيقية المشترك (يُستدعى من Gemini Chat ومن Gemini Live WebRTC)
# ---------------------------------------------------------------------------


def execute_nova_tool(
    db: Session,
    *,
    tool_name: str,
    arguments: Optional[Dict[str, Any]] = None,
    last_jobs: Optional[List[Dict[str, Any]]] = None,
    current_user: Optional[UserProfile] = None,
) -> Dict[str, Any]:
    """
    ينفّذ أداة حقيقية على قاعدة بيانات RULE BRIDGE ويرجع:
      - tool_result: ملخص JSON منظّم يُعاد لـ Gemini ليتحدث عنه بطلاقة طبيعية
      - ui_payload: بيانات واجهة فورية (jobs / official_doc / action / applied_application / mood / suggestions)
    """
    args = dict(arguments or {})
    prev_jobs = list(last_jobs or [])
    name = (tool_name or "").strip()

    # ---- أداة 1: البحث الحقيقي الموثّق عن الوظائف ----
    if name == "search_real_jobs":
        raw_q = str(args.get("query") or "").strip()
        pwd_only = bool(args.get("pwd_only"))
        remote_only = bool(args.get("remote_only"))
        student_only = bool(args.get("student_only"))
        free_only = bool(args.get("free_training_only"))

        # لو الاستعلام مجرد اسم الفلتر نفسه (مثل "ذوي الهمم" أو "أونلاين") نفرّغه ليُرجع كل وظائف الفلتر بدقة
        generic_filter_words = {
            "ذوي الهمم", "ذوى الهمم", "مكفوفين", "للمكفوفين", "المكفوفين", "اعاقة", "إعاقة",
            "أونلاين", "اونلاين", "عن بعد", "remote", "online",
            "طلاب", "للطلاب", "طالب", "تدريب مجاني", "تدريبات مجانية", "وظائف", "شغل",
        }
        clean_q = "" if raw_q.lower() in generic_filter_words else raw_q

        cards: List[Dict[str, Any]] = []
        alternatives: List[Dict[str, Any]] = []

        if pwd_only or remote_only or student_only or free_only or not clean_q:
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
            cards = [_compact_job_card(j, i + 1) for i, j in enumerate(raw_jobs)]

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

        if cards:
            return {
                "tool_result": {
                    "found": True,
                    "count": len(cards),
                    "jobs": [
                        {
                            "rank": c["rank"],
                            "id": c["id"],
                            "title": c["title"],
                            "company": c["company_name"],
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
                        "قدّم لي على الوظيفة الأولى",
                        "اعملي كورس تأهيلي للأولى",
                        "اعملي اختبار AI للأولى",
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
                + ([f"اعملي كورس لـ {clean_q[:22]}"] if clean_q else ["وظائف أونلاين"]),
            },
        }

    # ---- أداة 2: التقديم الحقيقي على الوظيفة ----
    if name == "apply_to_job":
        if current_user is None:
            return {
                "tool_result": {"ok": False, "error": "auth_required", "message": "المستخدم يحتاج لتسجيل الدخول أولاً لإرسال التقديم ببياناته."},
                "ui_payload": {
                    "intent": "apply_job",
                    "mood": "idle",
                    "jobs": [],
                    "action": {"type": "open_auth", "label": "تسجيل الدخول للتقديم الفوري"},
                    "suggestions": ["اعرض وظائف متاحة", "وظائف ذوي الهمم"],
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
                "tool_result": {"ok": False, "error": "no_job_selected", "message": "لم يتم تحديد وظيفة بعد. اطلب من المستخدم اسم الوظيفة أولاً."},
                "ui_payload": {
                    "intent": "apply_job",
                    "mood": "idle",
                    "jobs": [],
                    "action": None,
                    "suggestions": ["وظائف ذوي الهمم", "شغل أونلاين", "وظائف Frontend"],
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
                    note="تقديم صوتي مباشر عبر مسؤول التوظيف الذكي NOVA (Gemini Live — Easy Way).",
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
                        f"اعملي اختبار AI لـ {app_rec['job_title'][:28]}",
                        "إيه مسوغات التعيين المطلوبة؟",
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
                        "suggestions": ["حالة طلباتي", "شغل أونلاين"],
                    },
                }
            return {
                "tool_result": {"ok": False, "error": str(exc.detail)},
                "ui_payload": {"intent": "apply_job", "mood": "idle", "jobs": [], "action": None},
            }

    # ---- أداة 3: دليل الأوراق الرسمية المصرية ----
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
                    "suggestions": ["مسوغات التعيين الكاملة", "نموذج 111 كشف طبي", "اعرض وظائف متاحة"],
                },
            }
        return {
            "tool_result": {"found": False, "query": q, "message": "لم يظهر دليل مطابق بالضبط — أرشد المستخدم للأوراق الرسمية المعتادة في مصر."},
            "ui_payload": {
                "intent": "official_docs",
                "mood": "idle",
                "action": {"type": "open_docs", "query": q, "label": "فتح دليل الأوراق الرسمية"},
            },
        }

    # ---- أداة 4: حالة طلبات وشهادات المستخدم ----
    if name == "get_my_status":
        if not current_user:
            return {
                "tool_result": {"signed_in": False},
                "ui_payload": {
                    "intent": "my_status",
                    "mood": "idle",
                    "action": {"type": "open_auth", "label": "تسجيل الدخول"},
                },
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
                "suggestions": ["اعرض وظائف مناسبة لمهاراتي", "بناء Basic ATS CV"],
            },
        }

    # ---- أداة 5: فتح أدوات المنصة (كورس / اختبار / CV / دليل / لوحة) ----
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
        }
        chosen = action_map.get(feat, action_map["dashboard"])
        return {
            "tool_result": {"ok": True, "feature": feat, "job_title": role_t, "ready_on_screen": True},
            "ui_payload": {
                "intent": f"open_{feat}",
                "mood": "happy",
                "action": chosen,
                "suggestions": ["اعرض وظائف متاحة الآن", "بناء Basic ATS CV", "ورق مسوغات التعيين"],
            },
        }

    return {"tool_result": {"error": f"Unknown tool: {name}"}, "ui_payload": {}}


# ---------------------------------------------------------------------------
# 4) إنشاء جلسة Gemini Live 1 الحقيقية عبر WebRTC + Ephemeral Auth Token
# ---------------------------------------------------------------------------


def create_nova_live_session(
    db: Session,
    *,
    current_user: Optional[UserProfile] = None,
    voice_gender: str = "male",
    last_jobs: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    api_key, _ = get_gemini_runtime_credentials()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="مفتاح Gemini API غير مضبوط حاليًا — يمكنك المتابعة عبر المحادثة النصية.",
        )

    v_meta = NOVA_VOICES.get("female" if voice_gender == "female" else "male", NOVA_VOICES["male"])
    fname = _first_name(current_user)
    sys_inst = build_nova_system_instruction(current_user, last_jobs=last_jobs, for_live_voice=True)

    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }
    create_payload: Dict[str, Any] = {
        "model": GEMINI_LIVE_MODEL,
        "store": False,
        "system_instruction": sys_inst,
        "tools": NOVA_TOOLS,
        "generation_config": {
            "thinking_level": "minimal",
            "speech_config": [
                {
                    "voice": v_meta["id"],
                    "language": v_meta["language"],
                }
            ],
        },
    }

    try:
        with httpx.Client(timeout=15.0) as client:
            r1 = client.post(GEMINI_V1BETA_INTERACTIONS_URL, headers=headers, json=create_payload)
            if r1.status_code != 200:
                # محاولة ثانية بالصوت الافتراضي المضمون Fola إن لم يُقبل الصوت المخصص
                fallback_payload = dict(create_payload)
                fallback_payload["generation_config"] = {
                    "thinking_level": "minimal",
                    "speech_config": [{"voice": "Fola", "language": "ar-EG"}],
                }
                r1 = client.post(GEMINI_V1BETA_INTERACTIONS_URL, headers=headers, json=fallback_payload)
                if r1.status_code != 200:
                    raise HTTPException(
                        status_code=502,
                        detail=f"تعذر بدء جلسة Gemini Live حاليًا (HTTP {r1.status_code}).",
                    )

            interaction_id = str(r1.json().get("id") or "").strip()
            if not interaction_id:
                raise HTTPException(status_code=502, detail="لم يُرجع Gemini معرّف جلسة صالحًا.")

            r2 = client.post(
                f"{GEMINI_V1BETA_INTERACTIONS_URL}/{interaction_id}/auth_tokens",
                headers=headers,
                json={},
            )
            if r2.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"تعذر إصدار توكن الاتصال الصوتي الآمن (HTTP {r2.status_code}).",
                )
            tok_data = r2.json()
            auth_token = str(tok_data.get("auth_token") or "").strip()
            if not auth_token:
                raise HTTPException(status_code=502, detail="لم يُرجع Gemini توكن الجلسة الصوتية.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"تعذر الاتصال بخادم Gemini Live: {type(exc).__name__}")

    greeting_trigger = (
        f"رحّب بالمستخدم «{fname}» الآن بصوتك المصري الودود في جملتين قصيرتين فقط: "
        f"قوله أهلاً يا {fname}، أنا نوفا مسؤول التوظيف الذكي من فريق Easy Way، واسأله بشكل طبيعي أقدر أساعدك في إيه النهارده؟"
        if fname
        else "رحّب بالمستخدم الآن بصوتك المصري الودود في جملتين قصيرتين فقط: قوله أهلاً بيك، أنا نوفا مسؤول التوظيف الذكي من فريق Easy Way، واسأله بشكل طبيعي أقدر أساعدك في إيه النهارده؟"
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
# 5) توليد صوت مصري بشري عالي النقاء عبر Gemini 3.8 Flash-Lite TTS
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

    api_key, _ = get_gemini_runtime_credentials()
    if not api_key:
        raise HTTPException(status_code=503, detail="مفتاح Gemini API غير متاح لتوليد الصوت.")

    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }
    style_hint = "warm, natural, friendly Egyptian Arabic recruiter speaking clearly and conversationally"

    last_status = 502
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
            "generation_config": {
                "speech_config": [{"voice": v_meta["id"]}],
            },
        }
        try:
            with httpx.Client(timeout=18.0) as client:
                resp = client.post(GEMINI_V1BETA_INTERACTIONS_URL, headers=headers, json=payload)
                last_status = resp.status_code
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
                            if len(_TTS_CACHE) >= _TTS_CACHE_MAX:
                                _TTS_CACHE.popitem(last=False)
                            _TTS_CACHE[cache_key] = (raw_audio, mime)
                            return raw_audio, mime
        except Exception:
            continue

    raise HTTPException(status_code=502, detail=f"تعذر توليد الصوت البشري من Gemini حاليًا (HTTP {last_status}).")


# ---------------------------------------------------------------------------
# 6) المحادثة المباشرة مع Gemini (Direct Multi-Turn Agent + Native Function Calling)
# ---------------------------------------------------------------------------


def _call_direct_gemini_agent(
    db: Session,
    *,
    message: str,
    history: List[Dict[str, str]],
    last_jobs: List[Dict[str, Any]],
    current_user: Optional[UserProfile],
) -> Optional[Dict[str, Any]]:
    api_key, cascade = get_gemini_runtime_credentials()
    if not api_key or not cascade:
        return None

    # للمحادثة السريعة نضع الموديلات الأكثر استقرارًا وسرعة أولاً حتى لا يعلّق المساعد أبدًا
    preferred = []
    for m in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-helium", "gemini-4-hydrogen"):
        if m in cascade and m not in preferred:
            preferred.append(m)
    for m in cascade:
        if m not in preferred:
            preferred.append(m)

    sys_inst = build_nova_system_instruction(current_user, last_jobs=last_jobs, for_live_voice=False)

    # بناء سجل محادثة طبيعي متعدد الأدوار
    hist_lines = []
    for h in (history or [])[-8:]:
        role_lbl = "المستخدم" if h.get("role") == "user" else "نوفا"
        txt = str(h.get("content") or "").strip()
        if txt:
            hist_lines.append(f"{role_lbl}: {txt[:500]}")
    if hist_lines:
        user_input = "سجل المحادثة السابقة:\n" + "\n".join(hist_lines) + f"\n\nرسالة المستخدم الآن:\n{message}"
    else:
        user_input = message

    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }

    for model_name in preferred[:3]:
        req_timeout = 18.0 if "flash-lite" in model_name else 7.0
        gen_cfg = {"thinking_level": "minimal"} if model_name == "gemini-3.5-flash-lite" else None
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
                if r1.status_code in {429, 500, 502, 503, 504}:
                    mark_gemini_model_cooldown(model_name, 120.0)
                    continue
                if r1.status_code in {401, 403}:
                    return None
                if r1.status_code != 200:
                    continue

                d1 = r1.json()
                steps1 = d1.get("steps") or []
                fcs = [s for s in steps1 if isinstance(s, dict) and s.get("type") == "function_call"]

                # حالة أ: Gemini ردّ مباشرة بطلاقة بدون الحاجة لأداة (دردشة ذكية / استشارة / تحضير مقابلة / سؤال عام)
                if not fcs:
                    reply_raw, _ = _extract_gemini_steps(d1)
                    reply_clean = strip_emojis(reply_raw).strip()
                    if not reply_clean:
                        continue
                    return {
                        "engine": "gemini_direct",
                        "model": model_name,
                        "intent": "conversation",
                        "mood": "happy" if any(w in reply_clean for w in ("أهلاً", "أهلا", "ممتاز", "رائع", "مبروك")) else "idle",
                        "reply_text": reply_clean,
                        "speech_text": _clean_for_speech(reply_clean),
                        "jobs": [],
                        "action": None,
                        "suggestions": ["اعرض وظائف متاحة الآن", "وظائف ذوي الهمم", "حضرني للإنترفيو", "ورق كعب العمل"],
                    }

                # حالة ب: Gemini استدعى أداة حقيقية أو أكثر -> ننفذها على DB ونعيد النتائج لـ Gemini ليصيغ ردًا بشريًا!
                merged_ui: Dict[str, Any] = {
                    "intent": "conversation",
                    "mood": "happy",
                    "jobs": [],
                    "action": None,
                    "suggestions": [],
                }
                fn_results_input: List[Dict[str, Any]] = []
                cur_jobs = list(last_jobs)

                for fc in fcs[:3]:
                    fc_id = str(fc.get("id") or "")
                    fc_name = str(fc.get("name") or "")
                    fc_args = fc.get("arguments") if isinstance(fc.get("arguments"), dict) else {}
                    exec_out = execute_nova_tool(
                        db,
                        tool_name=fc_name,
                        arguments=fc_args,
                        last_jobs=cur_jobs,
                        current_user=current_user,
                    )
                    ui_p = exec_out.get("ui_payload") or {}
                    if ui_p.get("jobs"):
                        cur_jobs = ui_p["jobs"]
                        merged_ui["jobs"] = ui_p["jobs"]
                    for k in ("intent", "mood", "action", "official_doc", "applied_application", "alternatives"):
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
                    # صياغة احتياطية نظيفة لو رد Turn 2 كان فارغًا
                    if merged_ui.get("applied_application"):
                        ap = merged_ui["applied_application"]
                        reply_clean = f"تم التقديم بنجاح على وظيفة {ap['job_title']} في {ap['company_name']} برقم طلب {ap['id']}!"
                    elif merged_ui.get("jobs"):
                        reply_clean = f"لقيتلك {len(merged_ui['jobs'])} فرص حقيقية مفتوحة دلوقتي وظهرتلك تحت بالتفاصيل — قولّي تحب نقدم على أنهي واحدة!"
                    else:
                        reply_clean = "تم تنفيذ طلبك بنجاح! قولي تحب نعمل إيه بعد كده؟"

                return {
                    "engine": "gemini_direct",
                    "model": model_name,
                    "intent": merged_ui.get("intent", "conversation"),
                    "mood": merged_ui.get("mood", "happy"),
                    "reply_text": reply_clean,
                    "speech_text": _clean_for_speech(reply_clean),
                    "jobs": merged_ui.get("jobs", []),
                    "official_doc": merged_ui.get("official_doc"),
                    "applied_application": merged_ui.get("applied_application"),
                    "alternatives": merged_ui.get("alternatives"),
                    "action": merged_ui.get("action"),
                    "suggestions": merged_ui.get("suggestions") or ["اعرض وظائف أخرى", "بناء Basic ATS CV"],
                }
        except httpx.TimeoutException:
            mark_gemini_model_cooldown(model_name, 60.0)
            continue
        except Exception:
            continue

    return None


# ---------------------------------------------------------------------------
# 7) خط الدفاع الاحتياطي فقط في حالة عدم وجود مفتاح API (الاختبارات / الأوفلاين)
# ---------------------------------------------------------------------------


def _offline_fallback_nova(
    db: Session,
    *,
    message: str,
    last_jobs: List[Dict[str, Any]],
    current_user: Optional[UserProfile],
) -> Dict[str, Any]:
    msg = (message or "").strip()
    low = msg.lower()
    fname = _first_name(current_user) or "صديقي"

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
        return {
            "engine": "builtin_fallback",
            "model": "rule-bridge-local",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            **ui_p,
        }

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
        return {
            "engine": "builtin_fallback",
            "model": "rule-bridge-local",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            **ui_p,
        }

    if any(w in low for w in ("كورس", "كورسات", "roadmap", "خارطة طريق")):
        out = execute_nova_tool(db, tool_name="open_platform_feature", arguments={"feature": "course", "job_title": msg}, last_jobs=last_jobs, current_user=current_user)
        reply = f"جهّزتلك الكورس التأهيلي وخارطة الطريق يا {fname}، اضغط على الزر تحت عشان نبدأ فورًا!"
        return {"engine": "builtin_fallback", "model": "rule-bridge-local", "reply_text": reply, "speech_text": _clean_for_speech(reply), **out["ui_payload"]}

    if any(w in low for w in ("وظيفة", "وظائف", "وظايف", "شغل", "ذوي الهمم", "مكفوف", "أونلاين", "اونلاين", "طلاب", "تدريب")):
        pwd = any(w in low for w in ("ذوي الهمم", "مكفوف", "كفيف", "بصر", "همم"))
        rem = any(w in low for w in ("أونلاين", "اونلاين", "عن بعد", "remote", "البيت"))
        stu = any(w in low for w in ("طالب", "طلاب", "للطلاب"))
        free = any(w in low for w in ("تدريب مجاني", "منحة", "depi", "iti"))
        q = "" if (pwd or rem or stu or free) else msg
        out = execute_nova_tool(
            db,
            tool_name="search_real_jobs",
            arguments={"query": q, "pwd_only": pwd, "remote_only": rem, "student_only": stu, "free_training_only": free},
            last_jobs=last_jobs,
            current_user=current_user,
        )
        ui_p = out["ui_payload"]
        jobs = ui_p.get("jobs") or []
        reply = (
            f"لقيتلك {len(jobs)} فرص حقيقية مفتوحة الآن يا {fname}! شوف الكروت تحت وقولّي «قدّم لي على الأولى» وهنفّذها فورًا."
            if jobs
            else f"مفيش إعلانات مطابقة حاليًا يا {fname}، لكن جبتلك مجالات قريبة نقدر نبدأ فيها!"
        )
        return {"engine": "builtin_fallback", "model": "rule-bridge-local", "reply_text": reply, "speech_text": _clean_for_speech(reply), **ui_p}

    reply = f"أهلاً يا {fname}! أنا نوفا (NOVA) من فريق Easy Way. قولي بتدور على وظيفة إيه أو محتاج مساعدة في إيه النهارده؟"
    return {
        "engine": "builtin_fallback",
        "model": "rule-bridge-local",
        "intent": "greeting",
        "mood": "happy",
        "reply_text": reply,
        "speech_text": _clean_for_speech(reply),
        "jobs": [],
        "action": None,
        "suggestions": ["وظائف ذوي الهمم", "شغل أونلاين", "وظائف Frontend", "ورق كعب العمل"],
    }


def nova_chat(
    db: Session,
    *,
    message: str,
    history: Optional[List[Dict[str, str]]] = None,
    last_jobs: Optional[List[Dict[str, Any]]] = None,
    current_user: Optional[UserProfile] = None,
) -> Dict[str, Any]:
    """نقطة الدخول الموحدة لمحادثة NOVA: تتصل بـ Gemini مباشرة أولاً مع أدوات حقيقية، مع fallback آمن عند عدم توفر مفتاح."""
    msg = (message or "").strip()
    prev_jobs = list(last_jobs or [])

    direct = _call_direct_gemini_agent(
        db,
        message=msg,
        history=list(history or []),
        last_jobs=prev_jobs,
        current_user=current_user,
    )
    if direct is not None:
        return direct

    return _offline_fallback_nova(
        db,
        message=msg,
        last_jobs=prev_jobs,
        current_user=current_user,
    )
