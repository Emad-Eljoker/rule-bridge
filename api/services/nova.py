"""
نوفا (NOVA) — مسؤول التوظيف الصوتي الذكي ومساعد الوصول الشامل (RULE BRIDGE v6.1 — Easy Way Team).

يدير محادثة صوتية ونصية حقيقية ثنائية الاتجاه (بالعامية المصرية والعربية والإنجليزية):
  1. يفهم هدف المستخدم (البحث عن وظيفة حقيقية، وظائف ذوي الهمم والمكفوفين، شغل أونلاين،
     التقديم الفعلي بالصوت على أي وظيفة، فتح كورس تأهيلي، اختبار AI، بناء CV، أو الأوراق الرسمية المصرية).
  2. يعتمد على Gemini AI (عبر call_gemini_custom_json) للفهم العميق للمحادثات الطبيعية،
     مع محرك حتمي مصري سريع كخط دفاع احتياطي مضمون 100% لا يتوقف أبدًا.
  3. ينفّذ إجراءات حقيقية على قاعدة البيانات (تقديم مباشر فعلي، قراءة طلبات وشهادات المستخدم،
     والبحث الصادق 100% بدون أي وظائف وهمية).
  4. يُنتج نصًا منطوقًا نقيًا (speech_text) خاليًا من الرموز والروابط لضمان نطق عربي طبيعي سلس.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import ExamAttempt, JobApplication, JobPosting, UserProfile
from ..schemas import JobApplyIn
from . import guide as guide_service
from . import jobs as jobs_service
from . import live_jobs as live_jobs_service
from .ai_engine import call_gemini_custom_json, strip_emojis
from .careers import match_career

_NOVA_NLU_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {
            "type": "string",
            "enum": [
                "search_jobs",
                "apply_job",
                "open_course",
                "open_exam",
                "open_cv",
                "official_docs",
                "my_status",
                "greeting",
                "advice",
            ],
        },
        "search_query": {"type": "string"},
        "filter_pwd": {"type": "boolean"},
        "filter_remote": {"type": "boolean"},
        "filter_student": {"type": "boolean"},
        "filter_free_training": {"type": "boolean"},
        "target_job_index": {"type": "integer"},
        "reply_text": {"type": "string"},
        "speech_text": {"type": "string"},
        "mood": {"type": "string", "enum": ["idle", "happy", "thinking"]},
        "follow_up_suggestions": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "intent",
        "search_query",
        "filter_pwd",
        "filter_remote",
        "filter_student",
        "filter_free_training",
        "target_job_index",
        "reply_text",
        "speech_text",
        "mood",
        "follow_up_suggestions",
    ],
}

_ORDINAL_PATTERNS: List[Tuple[int, str]] = [
    (0, r"(?:الأولى|الاولى|الأول|الاول|أول\s+وظيفة|اول\s+وظيفة|أول\s+واحدة|اول\s+واحدة|رقم\s*1|رقم\s+واحد|\bfirst\b|\b#?1\b)"),
    (1, r"(?:الثانية|التانية|الثاني|التاني|تاني\s+وظيفة|تاني\s+واحدة|رقم\s*2|رقم\s+اتنين|\bsecond\b|\b#?2\b)"),
    (2, r"(?:الثالثة|التالتة|الثالث|التالت|تالت\s+وظيفة|تالت\s+واحدة|رقم\s*3|رقم\s+تلاتة|\bthird\b|\b#?3\b)"),
    (3, r"(?:الرابعة|الرابع|رابع\s+وظيفة|رقم\s*4|\bfourth\b|\b#?4\b)"),
]

_PAPERWORK_KEYWORDS = (
    "كعب عمل",
    "كعب العمل",
    "مكتب العمل",
    "فيش",
    "تشبيه",
    "جنائي",
    "نموذج 111",
    "استمارة 111",
    "كشف طبي",
    "مسوغات",
    "ورق الشغل",
    "اوراق التعيين",
    "أوراق التعيين",
    "الأوراق الرسمية",
    "الاوراق الرسمية",
    "تأمينات",
    "تامينات",
    "برنت",
    "بطاقة",
    "الرقم القومي",
    "شهادة ميلاد",
    "جواز سفر",
    "تجنيد",
    "قيد جامعي",
    "شهادة التخرج",
)

_PWD_KEYWORDS = (
    "كفيف",
    "مكفوف",
    "مكفوفين",
    "ضعاف البصر",
    "ذوي الهمم",
    "ذوى الهمم",
    "ذوي الاحتياجات",
    "اعاقة",
    "إعاقة",
    "قارئ شاشة",
    "screen reader",
    "blind",
    "pwd",
    "accessibility",
)

_REMOTE_KEYWORDS = (
    "أونلاين",
    "اونلاين",
    "عن بعد",
    "عن بُعد",
    "من البيت",
    "في البيت",
    "من المنزل",
    "remote",
    "online",
    "work from home",
)

_STUDENT_KEYWORDS = (
    "طالب",
    "طلاب",
    "للطلاب",
    "جامعة",
    "أدرس",
    "بدرس",
    "دوام جزئي",
    "student",
    "part time",
    "part-time",
)

_FREE_TRAINING_KEYWORDS = (
    "تدريب مجاني",
    "تدريبات مجانية",
    "منحة",
    "منح",
    "depi",
    "iti",
    "nti",
    "رواد مصر",
    "مهارة تك",
    "معسكر",
    "internship",
)

_APPLY_VERBS = (
    "قدّم",
    "قدم",
    "قدمل",
    "قدملي",
    "تقديم",
    "سجلني",
    "سجّلني",
    "ابعت طلبي",
    "أرسل طلبي",
    "apply",
)

_COURSE_VERBS = (
    "كورس",
    "كورسات",
    "دورة",
    "دورات",
    "خارطة طريق",
    "رود ماب",
    "roadmap",
    "أتعلم",
    "اتعلم",
    "تأهيل",
    "تاهيل",
    "أبدأ منين",
    "ابدا منين",
)

_EXAM_VERBS = (
    "اختبار",
    "امتحان",
    "اختبرني",
    "تقييم",
    "شهادة qr",
    "exam",
    "quiz",
)

_CV_VERBS = (
    "سيرة ذاتية",
    "سي في",
    "cv",
    "ats",
    "resume",
)

_STATUS_VERBS = (
    "طلباتي",
    "حالة طلبي",
    "حالة التقديم",
    "شهاداتي",
    "تقدمي",
    "قدمت على ايه",
    "قدمت على إيه",
    "ملفي",
)

_GREETING_ONLY = (
    "اهلا",
    "أهلا",
    "أهلاً",
    "السلام عليكم",
    "مرحبا",
    "مرحبًا",
    "ازيك",
    "إزيك",
    "عامل ايه",
    "عامل إيه",
    "صباح الخير",
    "مساء الخير",
    "هاي",
    "hello",
    "hi",
    "hey",
    "نوفا",
    "nova",
)


def _clean_for_speech(text: str) -> str:
    """تنظيف النص ليُقرأ بصوت عربي طبيعي نقي بدون رموز أو روابط."""
    t = strip_emojis(text or "")
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[*_`#~|•►▸▪■□●◆◇→←↔]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _first_name(user: Optional[UserProfile]) -> str:
    if not user or not (user.full_name or "").strip():
        return "صديقي"
    return (user.full_name or "").strip().split()[0]


def _extract_ordinal_index(text: str) -> int:
    low = (text or "").lower()
    for idx, pat in _ORDINAL_PATTERNS:
        if re.search(pat, low):
            return idx
    return -1


def _has_any(text: str, words: Tuple[str, ...]) -> bool:
    low = (text or "").lower()
    return any(w in low for w in words)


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


def _extract_search_query_clean(message: str) -> str:
    """استخراج المسمى الوظيفي النظيف من الجملة المنطوقة بالعامية."""
    text = (message or "").strip()
    # لو الجملة تحتوي على career معروف نلتقطه مباشرة
    career = match_career(text)
    if career:
        # تحقق من وجود كلمة مميزة غير عامة داخل النص
        low = text.lower()
        for kw in career.get("keywords") or []:
            if kw.lower() in low and len(kw) >= 2:
                return kw

    noise_phrases = [
        "عايز", "عايزة", "محتاج", "محتاجة", "بدور على", "أبحث عن", "ابحث عن",
        "دورلي على", "دور لي على", "شوفلي", "هاتلي", "اعرضلي", "اعرض لي",
        "وظيفة", "وظايف", "وظائف", "شغل", "شغلانة", "فرصة", "فرص",
        "وذوي الهمم", "لذوي الهمم", "ذوي الهمم", "ذوى الهمم",
        "والمكفوفين", "للمكفوفين", "المكفوفين", "مكفوفين", "أنا كفيف", "انا كفيف", "كفيف",
        "أونلاين", "اونلاين", "عن بعد", "عن بُعد", "من البيت", "في البيت", "من المنزل",
        "والطلاب", "للطلاب", "الطلاب", "أنا طالب", "انا طالب", "طالب",
        "تدريب مجاني", "تدريبات مجانية", "كورس", "كورسات", "تأهيلي", "اختبار",
        "في مصر", "في القاهرة", "لو سمحت", "من فضلك", "يا نوفا", "نوفا", "nova",
        "ممكن", "تقدر", "تجيبلي", "تجبلي", "اعملي", "اعمل لي", "افتحلي",
    ]
    cleaned = text
    for p in sorted(noise_phrases, key=len, reverse=True):
        cleaned = re.sub(re.escape(p), " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^\w\s+#.\-أ-ي]", " ", cleaned)
    stop_toks = {"و", "في", "من", "على", "عن", "إلى", "الى", "مع", "ال", "وال", "لـ", "لي", "ليا", "ل"}
    tokens = [tok for tok in cleaned.split() if tok.lower() not in stop_toks and len(tok) >= 2]
    cleaned = " ".join(tokens).strip()
    return cleaned if len(cleaned) >= 2 else ""


def _resolve_target_job(
    db: Session,
    message: str,
    last_jobs: List[Dict[str, Any]],
    target_idx: int = -1,
) -> Optional[Dict[str, Any]]:
    idx = target_idx if target_idx >= 0 else _extract_ordinal_index(message)
    if last_jobs:
        if 0 <= idx < len(last_jobs):
            return last_jobs[idx]
        low = (message or "").lower()
        for j in last_jobs:
            title_l = str(j.get("title") or "").lower()
            comp_l = str(j.get("company_name") or "").lower()
            jid_l = str(j.get("id") or "").lower()
            if (jid_l and jid_l in low) or (comp_l and len(comp_l) >= 3 and comp_l.split()[0] in low):
                return j
            for tok in re.findall(r"[a-zA-Z0-9\u0621-\u064A]{3,}", title_l):
                if tok in low and tok not in ("وظيفة", "شركة", "تدريب", "مطور"):
                    return j
        if len(last_jobs) == 1:
            return last_jobs[0]
        # لو طلب التقديم مباشرة بدون تحديد رقم بعد عرض قائمة -> يختار الأولى
        if idx == -1 and _has_any(message, _APPLY_VERBS):
            return last_jobs[0]

    # لو لم يكن هناك last_jobs، نبحث في القاعدة عن اسم وظيفة مذكور
    q = _extract_search_query_clean(message)
    if q:
        res = jobs_service.search_jobs(db, q=q)
        if res.get("jobs"):
            return _compact_job_card(res["jobs"][0], 1)
    return None


def _execute_voice_apply(
    db: Session,
    target_job: Optional[Dict[str, Any]],
    current_user: Optional[UserProfile],
) -> Dict[str, Any]:
    fname = _first_name(current_user)
    if current_user is None:
        reply = (
            f"يا {fname}، للتقديم المباشر على الوظيفة ببياناتك وشهاداتك، يرجى تسجيل الدخول أولاً وسأنفذ التقديم لك فورًا."
        )
        return {
            "intent": "apply_job",
            "mood": "idle",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            "jobs": [],
            "action": {"type": "open_auth", "label": "تسجيل الدخول للتقديم الفوري"},
            "suggestions": ["سجّل دخولي الآن", "اعرض وظائف ذوي الهمم", "وظائف أونلاين"],
        }

    if not target_job:
        reply = (
            f"يا {fname}، قولّي الأول اسم الوظيفة اللي بتدور عليها عشان أعرضلك الفرص الحقيقية، وبعدها قولّي «قدّم لي على الأولى» وهنفّذها فورًا!"
        )
        return {
            "intent": "apply_job",
            "mood": "idle",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            "jobs": [],
            "action": None,
            "suggestions": ["اعرض وظائف Frontend", "وظائف ذوي الهمم", "شغل أونلاين"],
        }

    jid = str(target_job.get("id") or "")
    j_title = str(target_job.get("title") or "الوظيفة")
    j_comp = str(target_job.get("company_name") or "الشركة")

    # وظيفة خارجية موثّقة -> نفتح رابط التقديم المباشر الرسمي
    if target_job.get("is_external") or jid.startswith("EXT-"):
        url = str(target_job.get("apply_url") or "")
        reply = (
            f"وظيفة «{j_title}» في {j_comp} هي إعلان حي على منصة خارجية موثّقة. "
            f"جهّزتلك رابط التقديم المباشر فورًا، وتقدر كمان تبني ليها Basic ATS CV بضغطة واحدة!"
        )
        return {
            "intent": "apply_job",
            "mood": "happy",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            "jobs": [target_job],
            "action": {
                "type": "open_external",
                "url": url,
                "job_title": j_title,
                "label": f"فتح رابط التقديم المباشر — {j_comp}",
            },
            "suggestions": ["اعملي كورس تأهيلي للوظيفة دي", "بناء Basic ATS CV", "اعرض وظائف تانية"],
        }

    # وظيفة مصرية داخلية على RULE BRIDGE -> تقديم فعلي حقيقي في قاعدة البيانات!
    try:
        app_rec = jobs_service.apply_to_job(
            db,
            job_id=jid,
            payload=JobApplyIn(
                profile_id=current_user.id,
                note="تقديم صوتي مباشر عبر مسؤول التوظيف الذكي NOVA (Easy Way).",
            ),
            current_user=current_user,
        )
    except HTTPException as exc:
        if exc.status_code == 409:
            reply = (
                f"يا {fname}، أنت بالفعل مقدّم على وظيفة «{j_title}» في {j_comp} قبل كده! "
                f"تقدر تتابع حالة طلبك وموعد المقابلة من لوحة التحكم، أو أبحثلك عن وظيفة تانية؟"
            )
            return {
                "intent": "apply_job",
                "mood": "idle",
                "reply_text": reply,
                "speech_text": _clean_for_speech(reply),
                "jobs": [target_job],
                "action": {"type": "open_dashboard", "label": "متابعة طلباتي في لوحة التحكم"},
                "suggestions": ["اعرض حالة طلباتي", "اعملي اختبار AI للوظيفة دي", "شغل أونلاين"],
            }
        reply = f"عذرًا يا {fname}، لم أتمكن من إكمال التقديم حاليًا: {exc.detail}"
        return {
            "intent": "apply_job",
            "mood": "idle",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            "jobs": [target_job],
            "action": None,
            "suggestions": ["اعرض وظائف أخرى", "ملفي الشخصي"],
        }

    certs_n = len(app_rec.get("cert_codes") or [])
    cert_phrase = f" وأرفقت معاه {certs_n} شهادة QR موثّقة تلقائيًا" if certs_n else ""
    reply = (
        f"مبروك يا {fname}! تم التقديم بنجاح على وظيفة «{app_rec['job_title']}» في {app_rec['company_name']}. "
        f"رقم طلبك هو {app_rec['id']}{cert_phrase}، ووصل إشعار فوري لمسؤول التوظيف! "
        f"تحب أفتحلك كورس تأهيلي أو اختبار AI للاستعداد للمقابلة؟"
    )
    speech = (
        f"مبروك يا {fname}! تم التقديم بنجاح على وظيفة {app_rec['job_title']} في {app_rec['company_name']}{cert_phrase}. "
        f"وصل إشعار فوري لمسؤول التوظيف. تحب أجهزلك اختبار ذكاء اصطناعي أو كورس تأهيلي عشان تكون جاهز للمقابلة؟"
    )
    return {
        "intent": "apply_job",
        "mood": "happy",
        "reply_text": reply,
        "speech_text": _clean_for_speech(speech),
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
            f"اعملي اختبار AI لـ {app_rec['job_title'][:32]}",
            "ما هي مسوغات التعيين المطلوبة؟",
            "اعرض حالة طلباتي",
        ],
    }


def _execute_job_search(
    db: Session,
    query: str,
    *,
    pwd_only: bool = False,
    remote_only: bool = False,
    student_only: bool = False,
    free_only: bool = False,
    current_user: Optional[UserProfile] = None,
    ai_intro: str = "",
) -> Dict[str, Any]:
    fname = _first_name(current_user)
    clean_q = (query or "").strip()

    # 1) لو فيه فلتر محدد (ذوي الهمم / أونلاين / طلاب / تدريب مجاني) نستخدم search_jobs المصري الدقيق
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

        if cards:
            scope_parts = []
            if pwd_only:
                scope_parts.append("المخصصة والمجهزة لذوي الهمم")
            if remote_only:
                scope_parts.append("للعمل أونلاين عن بُعد")
            if student_only:
                scope_parts.append("المناسبة للطلاب")
            if free_only:
                scope_parts.append("للتدريبات المجانية المعتمدة")
            if clean_q:
                scope_parts.append(f"في مجال «{clean_q}»")
            scope_txt = " ".join(scope_parts) or "المتاحة الآن على المنصة"

            lines = [f"لقيتلك {len(cards)} فرص حقيقية منشورة الآن {scope_txt}:"]
            speech_parts = [
                ai_intro.strip() if ai_intro else f"لقيتلك {len(cards)} فرص حقيقية متاحة دلوقتي {scope_txt}."
            ]
            ordinals_ar = ["الأولى", "الثانية", "الثالثة", "الرابعة"]
            for idx, c in enumerate(cards[:3]):
                sal = f" — الراتب: {c['salary_range']}" if c.get("salary_range") else ""
                lines.append(f"{idx + 1}) {c['title']} في {c['company_name']} ({c['work_mode_label']}){sal}")
                speech_parts.append(
                    f"الوظيفة {ordinals_ar[idx]}: {c['title']} في شركة {c['company_name']}، {c['work_mode_label']}."
                )
            lines.append("قولّي «قدّم لي على الأولى» أو اضغط تقديم فوري على أي كارت وهقدّم لك بملفك حالاً!")
            speech_parts.append("قولّي قدّم لي على الأولى أو الثانية وهقدّم لك عليها فورًا بملفك المسجّل!")

            return {
                "intent": "search_jobs",
                "mood": "happy",
                "reply_text": "\n".join(lines),
                "speech_text": _clean_for_speech(" ".join(speech_parts)),
                "jobs": cards,
                "action": {
                    "type": "jobs_found",
                    "filter": (
                        "pwd" if pwd_only else "remote" if remote_only else "student" if student_only else "free" if free_only else "all"
                    ),
                    "query": clean_q,
                },
                "suggestions": [
                    "قدّم لي على الوظيفة الأولى",
                    "اعملي كورس تأهيلي للأولى",
                    "اعملي اختبار AI للوظيفة الأولى",
                ],
            }

    # 2) بحث حي شامل بالمسمى الوظيفي عبر محرك البحث الحي الموثّق (مصري + عالمي عن بعد)
    live = live_jobs_service.smart_live_job_search(
        db,
        query=clean_q,
        remote_only=remote_only,
        include_external=True,
        current_user=current_user,
    )
    found_jobs = (live.get("jobs") or [])[:3]
    cards = [_compact_job_card(j, i + 1) for i, j in enumerate(found_jobs)]

    if cards:
        ordinals_ar = ["الأولى", "الثانية", "الثالثة", "الرابعة"]
        lines = [f"بحثتلك بشكل حي ولقيت {len(cards)} إعلانات حقيقية مفتوحة الآن لـ «{clean_q}»:"]
        speech_parts = [f"لقيتلك {len(cards)} وظائف حقيقية مفتوحة دلوقتي لمجال {clean_q}."]
        for idx, c in enumerate(cards[:3]):
            sal = f" — {c['salary_range']}" if c.get("salary_range") else ""
            lines.append(f"{idx + 1}) {c['title']} — {c['company_name']} ({c['work_mode_label']}){sal}")
            speech_parts.append(f"الوظيفة {ordinals_ar[idx]}: {c['title']} في {c['company_name']}.")
        lines.append("تقدر تقولي «قدّم لي على الأولى» أو «اعملي كورس تأهيلي» وهنفّذها فورًا!")
        speech_parts.append("تحب أقدّم لك على الأولى ولا أعملك كورس تأهيلي ليها؟")
        return {
            "intent": "search_jobs",
            "mood": "happy",
            "reply_text": "\n".join(lines),
            "speech_text": _clean_for_speech(" ".join(speech_parts)),
            "jobs": cards,
            "action": {"type": "jobs_found", "query": clean_q},
            "suggestions": [
                "قدّم لي على الوظيفة الأولى",
                f"اعملي كورس تأهيلي لـ {clean_q[:28]}",
                f"اعملي اختبار AI لـ {clean_q[:28]}",
            ],
        }

    # 3) صدق كامل لو المسمى غير متاح الآن -> عرض البدائل القريبة بدون أي إعلانات وهمية
    alts = live.get("alternatives") or []
    alt_names = [a.get("title_ar") or a.get("query") for a in alts[:3] if a]
    alt_str = " أو ".join(alt_names) if alt_names else "Frontend Developer أو Data Analyst أو خدمة عملاء"
    reply = (
        f"بكل صدق يا {fname}، مفيش إعلانات حقيقية منشورة حاليًا للمسمى «{clean_q}» على المنصة أو المنصات الموثّقة. "
        f"لكن أقدر أبحثلك في مجالات قريبة متاحة الآن زي: {alt_str}، أو أعملك كورس تأهيلي كامل بـ AI للمجال ده!"
    )
    sugs = [f"ابحث عن {a}" for a in alt_names[:2]] + [f"اعملي كورس تأهيلي لـ {clean_q[:26]}"]
    return {
        "intent": "search_jobs",
        "mood": "idle",
        "reply_text": reply,
        "speech_text": _clean_for_speech(reply),
        "jobs": [],
        "alternatives": alts[:3],
        "action": {"type": "no_exact_jobs", "query": clean_q},
        "suggestions": sugs[:3],
    }


def _execute_official_docs(db: Session, message: str, current_user: Optional[UserProfile]) -> Dict[str, Any]:
    fname = _first_name(current_user)
    res = guide_service.smart_search(db, q=message, use_ai=False, current_user=current_user)
    guide = res.get("smart_guide")
    if guide:
        title = guide.get("title") or "الدليل الرسمي"
        raw_docs = (guide.get("required_documents") or [])[:5]
        docs = [
            str(
                d.get("label") or d.get("name") or d.get("title") or d.get("text") or ""
                if isinstance(d, dict)
                else d
            ).strip()
            for d in raw_docs
        ]
        docs = [d for d in docs if d]
        hotline = guide.get("hotline") or ""
        source_name = guide.get("source_name") or "الجهة الحكومية الرسمية"
        docs_bullet = "\n".join(f"- {d}" for d in docs)
        hot_txt = f"\nالخط الساخن الرسمي: {hotline}" if hotline else ""
        reply = f"بخصوص «{title}» ({source_name}):\nالأوراق المطلوبة:\n{docs_bullet}{hot_txt}"
        speech_docs = "، ".join(docs[:4])
        speech = (
            f"بخصوص {title} من {source_name}. أهم الأوراق المطلوبة هي: {speech_docs}. "
            + (f"والخط الساخن الرسمي هو {hotline}. " if hotline else "")
            + "تحب أفتحلك صفحة الدليل الرسمي الكامل؟"
        )
        return {
            "intent": "official_docs",
            "mood": "happy",
            "reply_text": reply,
            "speech_text": _clean_for_speech(speech),
            "jobs": [],
            "official_doc": {
                "title": title,
                "source_name": source_name,
                "source_url": guide.get("source_url", ""),
                "hotline": hotline,
                "required_documents": docs,
            },
            "action": {"type": "open_docs", "query": message, "label": f"فتح دليل {title}"},
            "suggestions": ["مسوغات التعيين الكاملة", "نموذج 111 كشف طبي", "اعرض وظائف متاحة الآن"],
        }

    reply = (
        f"يا {fname}، أقدر أساعدك في أي ورقة رسمية مصرية زي كعب العمل، الفيش والتشبيه، نموذج 111، "
        f"برنت التأمينات، أو مسوغات التعيين الكاملة. قولّي اسم الورقة اللي محتاجها وهقرألك المطلوب فورًا!"
    )
    return {
        "intent": "official_docs",
        "mood": "idle",
        "reply_text": reply,
        "speech_text": _clean_for_speech(reply),
        "jobs": [],
        "action": {"type": "open_docs", "query": "", "label": "فتح دليل الأوراق الرسمية"},
        "suggestions": ["ورق كعب العمل", "نموذج 111 للتعيين", "مسوغات التعيين الكاملة"],
    }


def _execute_my_status(db: Session, current_user: Optional[UserProfile]) -> Dict[str, Any]:
    fname = _first_name(current_user)
    if not current_user:
        reply = f"يا {fname}، سجّل دخولك الأول عشان أقدر أقرألك حالة طلباتك وشهادات الـ QR بتاعتك."
        return {
            "intent": "my_status",
            "mood": "idle",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            "jobs": [],
            "action": {"type": "open_auth", "label": "تسجيل الدخول"},
            "suggestions": ["اعرض وظائف متاحة", "وظائف ذوي الهمم"],
        }

    apps = db.scalars(
        select(JobApplication)
        .where(JobApplication.profile_id == current_user.id)
        .order_by(JobApplication.created_at.desc())
        .limit(5)
    ).all()
    certs_cnt = int(
        db.scalar(
            select(func.count(ExamAttempt.id)).where(
                ExamAttempt.profile_id == current_user.id,
                ExamAttempt.passed.is_(True),
            )
        )
        or 0
    )

    if not apps:
        reply = (
            f"يا {fname}، معاك حاليًا {certs_cnt} شهادة QR معتمدة، ولسه مقدّمتش على وظائف جديدة. "
            f"قولّي بتدور على مجال إيه وهجيبلك أفضل الفرص الحقيقية نقدم عليها سوا!"
        )
    else:
        latest = apps[0]
        reply = (
            f"ملخص حسابك يا {fname}: عندك {len(apps)} طلبات توظيف مسجّلة و{certs_cnt} شهادة QR موثّقة. "
            f"آخر طلب كان على «{latest.job_title}» في {latest.company_name} وحالته الحالية: "
            f"{jobs_service.APP_STATUS_LABELS.get(latest.status, latest.status)}."
        )
    return {
        "intent": "my_status",
        "mood": "happy" if apps or certs_cnt else "idle",
        "reply_text": reply,
        "speech_text": _clean_for_speech(reply),
        "jobs": [],
        "action": {"type": "open_dashboard", "label": "فتح لوحة متابعة حسابي"},
        "suggestions": ["اعرض وظائف مناسبة لمهاراتي", "بناء Basic ATS CV", "ما هي مسوغات التعيين؟"],
    }


def nova_chat(
    db: Session,
    *,
    message: str,
    history: Optional[List[Dict[str, str]]] = None,
    last_jobs: Optional[List[Dict[str, Any]]] = None,
    current_user: Optional[UserProfile] = None,
) -> Dict[str, Any]:
    """
    العقل الرئيسي لمسؤول التوظيف الصوتي الذكي NOVA (Easy Way Team).
    يدمج الفهم السريع للأوامر الحقيقية مع Gemini AI للمحادثات الطبيعية،
    مع ضمان الصدق 100% وعدم التوقف أبدًا.
    """
    msg = (message or "").strip()
    fname = _first_name(current_user)
    prev_jobs = list(last_jobs or [])
    low = msg.lower()

    # 0) ترحيب قصير مباشر (مثل: "أهلاً يا نوفا"، "إزيك"، "السلام عليكم")
    stripped_greet = re.sub(r"[!؟?.,،]+", "", low).strip()
    greet_no_name = re.sub(r"\b(?:يا\s+)?(?:نوفا|nova)\b", "", stripped_greet).strip()
    if (
        stripped_greet in _GREETING_ONLY
        or greet_no_name in _GREETING_ONLY
        or (len(stripped_greet) <= 26 and any(greet_no_name.startswith(g) and len(greet_no_name) <= len(g) + 8 for g in _GREETING_ONLY))
    ):
        reply = (
            f"أهلاً بيك يا {fname}! أنا نوفا (NOVA)، مسؤول التوظيف الذكي من فريق Easy Way. "
            f"أقدر أدورلك على وظائف حقيقية متاحة دلوقتي، أقدّم لك عليها بالصوت، أعملك كورس تأهيلي واختبار بشهادة QR، "
            f"أو أشرحلك أي أوراق رسمية للتعيين. تحب نبدأ بإيه؟"
        )
        return {
            "intent": "greeting",
            "mood": "happy",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            "jobs": [],
            "action": None,
            "suggestions": ["وظائف ذوي الهمم", "شغل أونلاين", "وظائف Frontend", "ورق كعب العمل"],
        }

    # 1) أمر تقديم مباشر واضح بالصوت ("قدّم لي على الأولى" / "قدم على Paymob")
    if _has_any(msg, _APPLY_VERBS):
        target = _resolve_target_job(db, msg, prev_jobs)
        return _execute_voice_apply(db, target, current_user)

    # 2) استعلام صريح عن الأوراق الرسمية المصرية
    if _has_any(msg, _PAPERWORK_KEYWORDS):
        return _execute_official_docs(db, msg, current_user)

    # 3) استعلام صريح عن حالة الطلبات والشهادات
    if _has_any(msg, _STATUS_VERBS):
        return _execute_my_status(db, current_user)

    # 4) طلب صريح لبناء Basic ATS CV
    if _has_any(msg, _CV_VERBS):
        reply = (
            f"تحت أمرك يا {fname}! جهّزتلك منشئ السيرة الذاتية الاحترافي بنظام Basic ATS "
            f"واللي هيدمج تلقائيًا مهاراتك وشهادات الـ QR الموثّقة بتاعتك. اضغط على الزر تحت أو قولي لو عايز أفتحهولك فورًا!"
        )
        return {
            "intent": "open_cv",
            "mood": "happy",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            "jobs": [],
            "action": {"type": "open_cv", "label": "فتح منشئ Basic ATS CV الآن"},
            "suggestions": ["اعرض وظائف مناسبة لي", "اعملي اختبار AI", "ورق مسوغات التعيين"],
        }

    # 5) طلب صريح لكورس تأهيلي أو خارطة طريق
    if _has_any(msg, _COURSE_VERBS) and not _has_any(msg, ("وظيفة", "وظائف", "وظايف", "شغل")):
        ord_idx = _extract_ordinal_index(msg)
        target = prev_jobs[ord_idx] if (0 <= ord_idx < len(prev_jobs)) else None
        role_title = (target.get("title") if target else "") or _extract_search_query_clean(msg) or "Frontend Developer"
        career = match_career(role_title)
        cid = (target.get("career_id") if target else None) or (career["id"] if career else "frontend")
        reply = (
            f"ممتاز يا {fname}! هجهزلك الآن كورس تأهيلي كامل وخارطة طريق مرتّبة بفيديوهات يوتيوب مختارة لمجال «{role_title}»، "
            f"وبعد ما تخلصه هتقدر تمتحن اختبار AI وتطلع شهادة QR موثّقة!"
        )
        return {
            "intent": "open_course",
            "mood": "happy",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            "jobs": [],
            "action": {
                "type": "open_course",
                "job_title": role_title,
                "career_id": cid,
                "label": f"فتح الكورس التأهيلي لـ {role_title[:32]}",
            },
            "suggestions": [f"اعملي اختبار AI لـ {role_title[:24]}", f"ابحث عن وظائف {role_title[:24]}"],
        }

    # 6) طلب صريح لاختبار AI وشهادة QR
    if _has_any(msg, _EXAM_VERBS):
        ord_idx = _extract_ordinal_index(msg)
        target = prev_jobs[ord_idx] if (0 <= ord_idx < len(prev_jobs)) else None
        role_title = (target.get("title") if target else "") or _extract_search_query_clean(msg) or "Frontend Developer"
        career = match_career(role_title)
        cid = (target.get("career_id") if target else None) or (career["id"] if career else "frontend")
        reply = (
            f"جاهز يا {fname}! أقدر أولّدلك الآن اختبار ذكاء اصطناعي عملي واقعي لمجال «{role_title}»، "
            f"ولو اجتزته هتصدرلك شهادة معتمدة بـ QR Code تضاف تلقائيًا في الـ CV!"
        )
        return {
            "intent": "open_exam",
            "mood": "happy",
            "reply_text": reply,
            "speech_text": _clean_for_speech(reply),
            "jobs": [],
            "action": {
                "type": "open_exam",
                "job_title": role_title,
                "career_id": cid,
                "label": f"بدء اختبار AI لـ {role_title[:32]}",
            },
            "suggestions": ["اعملي كورس تأهيلي أولاً", "بناء Basic ATS CV"],
        }

    # 7) محاولة الفهم الذكي عبر Gemini AI للمحادثات الطبيعية المعقّدة والأسئلة المفتوحة
    pwd_flag = _has_any(msg, _PWD_KEYWORDS) or bool(current_user and current_user.is_pwd and _has_any(msg, ("مناسبة لي", "مناسب لي", "شغل ليا")))
    remote_flag = _has_any(msg, _REMOTE_KEYWORDS)
    student_flag = _has_any(msg, _STUDENT_KEYWORDS)
    free_flag = _has_any(msg, _FREE_TRAINING_KEYWORDS)

    # لو الطلب فلتر وظائف صريح بدون سؤال مفتوح -> نفّذ فورًا بدون انتظار شبكة
    clean_q = _extract_search_query_clean(msg)
    explicit_job_words = _has_any(msg, ("وظيفة", "وظائف", "وظايف", "شغل", "فرص", "فرصة", "job", "jobs", "تدريب", "منحة"))
    if (pwd_flag or remote_flag or student_flag or free_flag) and (explicit_job_words or len(msg) <= 45):
        return _execute_job_search(
            db,
            clean_q,
            pwd_only=pwd_flag,
            remote_only=remote_flag,
            student_only=student_flag,
            free_only=free_flag,
            current_user=current_user,
        )

    # استشارة Gemini NLU لفهم المحادثات الحرة ("أنا خريج تجارة ومحتار أشتغل إيه"، "عندي خبرة في...")
    user_skills_str = ""
    if current_user:
        try:
            sks = json.loads(current_user.skills_json or "[]")
            user_skills_str = ", ".join(sks[:8])
        except Exception:
            user_skills_str = ""

    last_jobs_ctx = "\n".join(
        f"  [{i}] {j.get('title')} — {j.get('company_name')} (id={j.get('id')})"
        for i, j in enumerate(prev_jobs[:4])
    ) or "لا توجد وظائف معروضة بعد"

    hist_ctx = "\n".join(
        f"{'المستخدم' if h.get('role') == 'user' else 'NOVA'}: {str(h.get('content') or '')[:220]}"
        for h in (history or [])[-6:]
    )

    nlu_prompt = (
        f"اسم المستخدم: {fname}\n"
        f"مهارات المستخدم المسجلة: {user_skills_str or 'غير محددة'}\n"
        f"ذوي الهمم في الملف: {'نعم' if (current_user and current_user.is_pwd) else 'لا'}\n"
        f"الوظائف التي عرضتها للمستخدم في الرسالة السابقة:\n{last_jobs_ctx}\n"
        f"آخر رسائل المحادثة:\n{hist_ctx or 'بداية المحادثة'}\n\n"
        f"رسالة المستخدم الآن: «{msg}»\n\n"
        "حلّل نية المستخدم بدقة وأعد JSON مطابقًا للمخطط. "
        "لو المستخدم يسأل عن وظيفة أو يذكر مؤهلاته/مهاراته ليعرف الوظائف المناسبة، اجعل intent='search_jobs' "
        "وضع في search_query المسمى الوظيفي الأنسب (مثل Frontend أو محاسب أو خدمة عملاء أو Data Analyst أو فارغ لو يطلب فلترًا عامًا مثل ذوي الهمم أو أونلاين). "
        "اجعل reply_text و speech_text دافئين، مختصرين (2 إلى 3 جمل كحد أقصى)، بلهجة مصرية مهنية راقية بدون أي إيموجي أو رموز ماركداون، "
        "ولا تخترع أبدًا أسماء شركات أو وظائف من خيالك."
    )
    sys_inst = (
        "أنت نوفا (NOVA)، مسؤول التوظيف الصوتي الذكي لمنصة RULE BRIDGE من تطوير فريق Easy Way. "
        "شخصيتك ودودة، إنسانية، سريعة البديهة، وداعمة جدًا لذوي الهمم والمكفوفين والباحثين عن عمل في مصر."
    )
    ai_plan = call_gemini_custom_json(nlu_prompt, _NOVA_NLU_SCHEMA, system_instruction=sys_inst)

    if isinstance(ai_plan, dict):
        intent = str(ai_plan.get("intent") or "advice")
        ai_q = str(ai_plan.get("search_query") or "").strip() or clean_q
        ai_pwd = bool(ai_plan.get("filter_pwd")) or pwd_flag
        ai_remote = bool(ai_plan.get("filter_remote")) or remote_flag
        ai_student = bool(ai_plan.get("filter_student")) or student_flag
        ai_free = bool(ai_plan.get("filter_free_training")) or free_flag
        ai_idx = int(ai_plan.get("target_job_index") if ai_plan.get("target_job_index") is not None else -1)
        ai_reply = strip_emojis(ai_plan.get("reply_text") or "")
        ai_speech = _clean_for_speech(ai_plan.get("speech_text") or ai_reply)
        ai_sugs = [strip_emojis(s)[:44] for s in (ai_plan.get("follow_up_suggestions") or [])[:3] if str(s).strip()]

        if intent == "apply_job":
            target = _resolve_target_job(db, msg, prev_jobs, target_idx=ai_idx)
            return _execute_voice_apply(db, target, current_user)
        if intent == "official_docs":
            return _execute_official_docs(db, ai_q or msg, current_user)
        if intent == "my_status":
            return _execute_my_status(db, current_user)
        if intent == "open_cv":
            return {
                "intent": "open_cv",
                "mood": "happy",
                "reply_text": ai_reply or f"هفتحلك منشئ السيرة الذاتية Basic ATS الآن يا {fname}.",
                "speech_text": ai_speech or f"هفتحلك منشئ السيرة الذاتية الآن يا {fname}.",
                "jobs": [],
                "action": {"type": "open_cv", "label": "فتح منشئ Basic ATS CV"},
                "suggestions": ai_sugs or ["اعرض وظائف متاحة", "اعملي اختبار AI"],
            }
        if intent == "open_course":
            role_t = ai_q or "Frontend Developer"
            c_obj = match_career(role_t)
            return {
                "intent": "open_course",
                "mood": "happy",
                "reply_text": ai_reply or f"جهّزتلك مسار وكورس تأهيلي كامل لـ «{role_t}».",
                "speech_text": ai_speech or f"جهّزتلك كورس تأهيلي كامل لمجال {role_t}.",
                "jobs": [],
                "action": {
                    "type": "open_course",
                    "job_title": role_t,
                    "career_id": c_obj["id"] if c_obj else "frontend",
                    "label": f"فتح الكورس التأهيلي لـ {role_t[:32]}",
                },
                "suggestions": ai_sugs or [f"اعملي اختبار AI لـ {role_t[:24]}", "اعرض وظائف متاحة"],
            }
        if intent == "open_exam":
            role_t = ai_q or "Frontend Developer"
            c_obj = match_career(role_t)
            return {
                "intent": "open_exam",
                "mood": "happy",
                "reply_text": ai_reply or f"جهّزتلك اختبار AI عملي بشهادة QR لمجال «{role_t}».",
                "speech_text": ai_speech or f"جهّزتلك اختبار ذكاء اصطناعي بشهادة موثّقة لمجال {role_t}.",
                "jobs": [],
                "action": {
                    "type": "open_exam",
                    "job_title": role_t,
                    "career_id": c_obj["id"] if c_obj else "frontend",
                    "label": f"بدء اختبار AI لـ {role_t[:32]}",
                },
                "suggestions": ai_sugs or ["بناء Basic ATS CV", "اعملي كورس تأهيلي"],
            }
        if intent == "search_jobs":
            return _execute_job_search(
                db,
                ai_q,
                pwd_only=ai_pwd,
                remote_only=ai_remote,
                student_only=ai_student,
                free_only=ai_free,
                current_user=current_user,
                ai_intro=ai_speech,
            )

        # نصيحة مهنية أو محادثة تفاعلية حرة من NOVA
        if ai_reply:
            return {
                "intent": intent,
                "mood": str(ai_plan.get("mood") or "idle"),
                "reply_text": ai_reply,
                "speech_text": ai_speech or _clean_for_speech(ai_reply),
                "jobs": [],
                "action": None,
                "suggestions": ai_sugs or ["وظائف ذوي الهمم", "شغل أونلاين", "اعرض الوظائف المتاحة"],
            }

    # 8) خط الدفاع الاحتياطي الذكي (لو Gemini غير متاح أو بطيء) -> ابحث عن وظائف أو قدّم توجيهًا عمليًا
    if clean_q or explicit_job_words or pwd_flag or remote_flag or student_flag or free_flag:
        return _execute_job_search(
            db,
            clean_q,
            pwd_only=pwd_flag,
            remote_only=remote_flag,
            student_only=student_flag,
            free_only=free_flag,
            current_user=current_user,
        )

    fallback_reply = (
        f"سمعتك كويس يا {fname}! قولّي اسم الوظيفة اللي بتدور عليها (زي مطور واجهات، محاسب، مصمم جرافيك، أو وظائف ذوي الهمم)، "
        f"وأنا هبحثلك فورًا وأقدّم لك عليها بالصوت!"
    )
    return {
        "intent": "advice",
        "mood": "idle",
        "reply_text": fallback_reply,
        "speech_text": _clean_for_speech(fallback_reply),
        "jobs": [],
        "action": None,
        "suggestions": ["وظائف ذوي الهمم", "وظائف Frontend", "شغل أونلاين", "ورق كعب العمل"],
    }
