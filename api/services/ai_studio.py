"""
استوديو الذكاء الاصطناعي التفاعلي لتوليد الكورسات التأهيلية والاختبارات الواقعية (RULE BRIDGE v5.0).

يوفر:
  1. generate_ai_course_playlist:
     - يستعين بـ Gemini AI لبناء خارطة طريق (Roadmap) مخصصة للوظيفة المطلوبة (4–5 مراحل منظّمة)
     - يجلب بالتوازي فيديوهات يوتيوب حقيقية قابلة للتشغيل داخل المنصة لكل مرحلة ويجمعها في Playlist متكاملة
  2. generate_ai_role_exam:
     - يولّد عبر Gemini AI اختبارًا فنيًا واقعيًا جديدًا (6 أسئلة عملية بمستوى مقابلات التوظيف)
       وفق متطلبات الوظيفة أو وفق محتوى الكورس الذي أنهى المستخدم مشاهدته
     - يحفظ الاختبار في جدول generated_exams للتصحيح الآمن من السيرفر بدون كشف الإجابات الصحيحة
  3. submit_generated_ai_exam:
     - يصحح الاختبار المولّد بالـ AI ويصدر تقريرًا موثّقًا وشهادة QR حقيقية (RB-CERT-...)
       تُدمج تلقائيًا في Basic ATS CV وطلبات التوظيف
"""

from __future__ import annotations

import concurrent.futures
import json
import re
import secrets
import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import ExamAttempt, GeneratedExam, UserProfile
from . import audit
from .ai_engine import call_gemini_custom_json
from .careers import match_career
from .courses import courses_for_skill, courses_for_skill_strict, fetch_live_youtube_courses
from .exams import _format_certificate, _questions_for_career
from .notifications import create_notification

_ROADMAP_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_ROADMAP_TTL_SECONDS = 1800.0

_COURSE_ROADMAP_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "role_title_ar": {"type": "string"},
        "role_title_en": {"type": "string"},
        "overview_ar": {"type": "string"},
        "estimated_weeks": {"type": "integer"},
        "modules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "order": {"type": "integer"},
                    "key": {"type": "string"},
                    "title_ar": {"type": "string"},
                    "title_en": {"type": "string"},
                    "why_needed_ar": {"type": "string"},
                    "estimated_hours": {"type": "integer"},
                    "topics": {"type": "array", "items": {"type": "string"}},
                    "youtube_query": {"type": "string"},
                },
                "required": [
                    "order",
                    "key",
                    "title_ar",
                    "title_en",
                    "why_needed_ar",
                    "estimated_hours",
                    "topics",
                    "youtube_query",
                ],
            },
        },
    },
    "required": ["role_title_ar", "role_title_en", "overview_ar", "estimated_weeks", "modules"],
}

_AI_EXAM_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "exam_title_ar": {"type": "string"},
        "passing_score": {"type": "integer"},
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "skill_label": {"type": "string"},
                    "question": {"type": "string"},
                    "options": {"type": "array", "items": {"type": "string"}},
                    "correct_idx": {"type": "integer"},
                    "explanation": {"type": "string"},
                },
                "required": ["skill_label", "question", "options", "correct_idx", "explanation"],
            },
        },
    },
    "required": ["exam_title_ar", "passing_score", "questions"],
}


def _slug_key(raw: str, idx: int) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]+", "_", (raw or "").strip().lower()).strip("_")
    return (s[:32] if s else f"module_{idx}")


def _fallback_roadmap(job_title: str, required_skills: List[str]) -> Dict[str, Any]:
    career = match_career(job_title)
    if career and not required_skills:
        mods = []
        for idx, lang in enumerate(career["languages"][:4], start=1):
            mods.append(
                {
                    "order": idx,
                    "key": lang["key"],
                    "title_ar": lang["name"],
                    "title_en": lang["name"],
                    "why_needed_ar": lang["detail"],
                    "estimated_hours": 10 + idx * 4,
                    "topics": [f"أساسيات {lang['name']}", "تطبيقات عملية ومشاريع مصغّرة", "أفضل الممارسات المطلوبة في المقابلات"],
                    "youtube_query": f"{lang['name']} كورس كامل بالعربي",
                }
            )
        return {
            "role_title_ar": career["title"],
            "role_title_en": career["title_en"],
            "overview_ar": career["summary"],
            "estimated_weeks": 8,
            "modules": mods,
            "ai_powered": False,
        }

    skills_use = [s.strip() for s in (required_skills or []) if s and s.strip()][:5]
    if not skills_use:
        skills_use = [
            f"أساسيات {job_title}",
            f"الأدوات العملية في {job_title}",
            f"بناء مشروع عملي في {job_title}",
            f"التحضير لمقابلات {job_title}",
        ]
    mods = []
    for idx, sk in enumerate(skills_use, start=1):
        mods.append(
            {
                "order": idx,
                "key": _slug_key(sk, idx),
                "title_ar": sk,
                "title_en": sk,
                "why_needed_ar": f"مهارة محورية مطلوبة للقبول في وظيفة {job_title}.",
                "estimated_hours": 8 + idx * 3,
                "topics": [f"مفاهيم {sk}", "تمارين عملية واقعية", "حالات عملية من سوق العمل"],
                "youtube_query": f"{sk} كورس شرح كامل بالعربي",
            }
        )
    return {
        "role_title_ar": job_title,
        "role_title_en": job_title,
        "overview_ar": f"خارطة تأهيل عملية مرتّبة لتجهيزك بالكامل لوظيفة «{job_title}» من الأساسيات حتى الاختبار الموثّق.",
        "estimated_weeks": max(4, len(mods) * 2),
        "modules": mods,
        "ai_powered": False,
    }


def generate_ai_course_playlist(
    job_title: str,
    required_skills: Optional[List[str]] = None,
    level: str = "beginner",
    fetch_live_youtube: bool = True,
) -> Dict[str, Any]:
    """يولّد خارطة كورس تأهيلي بالـ AI ويجمّع فيديوهات يوتيوب حقيقية في Playlist منظّمة."""
    title_clean = (job_title or "").strip()
    if not title_clean:
        raise HTTPException(status_code=422, detail="يرجى كتابة اسم الوظيفة أو المجال المطلوب.")

    skills_clean = [str(s).strip() for s in (required_skills or []) if str(s).strip()][:6]
    cache_key = f"{title_clean.lower()}|{'|'.join(s.lower() for s in skills_clean)}|{level}"
    now = time.monotonic()
    cached = _ROADMAP_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _ROADMAP_TTL_SECONDS:
        return dict(cached[1])

    skills_hint = f"\nالمهارات المطلوبة المعلنة في الوظيفة: {', '.join(skills_clean)}" if skills_clean else ""
    prompt = (
        f"صمّم خارطة كورس تأهيلي عملي مرتّب (Course Roadmap & Playlist) لوظيفة: «{title_clean}» (المستوى: {level})."
        f"{skills_hint}\n"
        "المطلوب JSON يحتوي 4 إلى 5 مراحل (modules) مرتّبة تصاعديًا من التأسيس إلى الجاهزية للتوظيف.\n"
        "لكل مرحلة: order، key إنجليزي قصير، title_ar، title_en، why_needed_ar (سطر يشرح سبب احتياجها للقبول)، "
        "estimated_hours (رقم بين 4 و25)، topics (3 مواضيع عملية دقيقة)، youtube_query (استعلام بحث يوتيوب عربي أو إنجليزي واضح يجلب أقوى شرح).\n"
        "ممنوع استخدام أي إيموجي."
    )
    ai_res = call_gemini_custom_json(
        prompt=prompt,
        schema=_COURSE_ROADMAP_SCHEMA,
        system_instruction="أنت مهندس مناهج وتأهيل مهني في منصة RULE BRIDGE. ابنِ خطة واقعية وعملية جدًا.",
    )

    if isinstance(ai_res, dict) and isinstance(ai_res.get("modules"), list) and len(ai_res["modules"]) >= 2:
        plan = {
            "role_title_ar": str(ai_res.get("role_title_ar") or title_clean).strip(),
            "role_title_en": str(ai_res.get("role_title_en") or title_clean).strip(),
            "overview_ar": str(ai_res.get("overview_ar") or "").strip(),
            "estimated_weeks": max(2, min(24, int(ai_res.get("estimated_weeks") or 6))),
            "modules": ai_res["modules"][:5],
            "ai_powered": True,
        }
    else:
        plan = _fallback_roadmap(title_clean, skills_clean)

    # جلب فيديوهات يوتيوب حقيقية مضمون تشغيلها المدمج 100% داخل المنصة لكل مرحلة بالتوازي
    def _attach_videos(idx_mod: Tuple[int, Dict[str, Any]]) -> Dict[str, Any]:
        idx, m = idx_mod
        key = _slug_key(str(m.get("key") or m.get("title_en") or ""), idx)
        title_combo = f"{m.get('title_ar') or ''} {m.get('title_en') or ''} {m.get('youtube_query') or ''}"
        yt_q = str(m.get("youtube_query") or f"{m.get('title_en') or m.get('title_ar')} كورس كامل بالعربي").strip()

        # 1) نبدأ أولًا بكورسات المكتبة الموثّقة المضمون تشغيلها 100% (Elzero / Tarmeez / Yehia / Mosh...) إذا طابقت المهارة
        curated = courses_for_skill_strict(key, title_combo)
        vids: List[Dict[str, Any]] = []
        seen_vids = set()
        for c in curated:
            vid = c.get("video_id")
            if vid and vid not in seen_vids:
                seen_vids.add(vid)
                vids.append(c)

        # 2) نكمل من بحث يوتيوب الحي المفلتر رسميًا عبر YouTube oEmbed (200 OK فقط!)
        if fetch_live_youtube and len(vids) < 2:
            try:
                live = fetch_live_youtube_courses(yt_q, limit=3)
                for c in (live.get("courses") or []):
                    vid = c.get("video_id")
                    if vid and vid not in seen_vids:
                        seen_vids.add(vid)
                        vids.append(c)
            except Exception:
                pass

        if not vids:
            vids = courses_for_skill(key, title_combo)[:2]

        return {
            "order": idx,
            "key": key,
            "title_ar": str(m.get("title_ar") or m.get("title_en") or f"المرحلة {idx}").strip(),
            "title_en": str(m.get("title_en") or m.get("title_ar") or f"Module {idx}").strip(),
            "why_needed_ar": str(m.get("why_needed_ar") or "مهارة أساسية مطلوبة للوظيفة.").strip(),
            "estimated_hours": max(2, min(40, int(m.get("estimated_hours") or 8))),
            "topics": [str(t).strip() for t in (m.get("topics") or []) if str(t).strip()][:5],
            "youtube_query": yt_q,
            "videos": vids[:3],
        }

    raw_mods = list(enumerate(plan["modules"], start=1))
    playlist_modules: List[Dict[str, Any]] = []
    if fetch_live_youtube and len(raw_mods) > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            playlist_modules = list(pool.map(_attach_videos, raw_mods))
    else:
        playlist_modules = [_attach_videos(item) for item in raw_mods]

    playlist_modules.sort(key=lambda x: x["order"])
    total_hours = sum(int(m["estimated_hours"]) for m in playlist_modules)
    playlist_id = f"PL-{abs(hash(cache_key)) % 1000000:06d}"

    result = {
        "playlist_id": playlist_id,
        "job_title": title_clean,
        "role_title_ar": plan["role_title_ar"],
        "role_title_en": plan["role_title_en"],
        "overview_ar": plan["overview_ar"],
        "estimated_weeks": plan["estimated_weeks"],
        "total_hours": total_hours,
        "modules_count": len(playlist_modules),
        "ai_powered": bool(plan.get("ai_powered")),
        "modules": playlist_modules,
    }
    _ROADMAP_CACHE[cache_key] = (now, result)
    return dict(result)


def _fallback_exam_questions(
    job_title: str,
    required_skills: List[str],
    course_modules: List[str],
    num_questions: int,
) -> List[Dict[str, Any]]:
    """احتياطي ذكي وموثّق إذا لم يتوفر اتصال حي بـ Gemini (مثل الاختبارات الأوفلاين)."""
    career = match_career(job_title)
    if career:
        bank_qs = list(_questions_for_career(career["id"]) or [])
        if bank_qs:
            out = []
            for idx, q in enumerate(bank_qs[:num_questions], start=1):
                out.append(
                    {
                        "qid": f"aiq_{idx}",
                        "skill_label": q["skill_label"],
                        "question": q["question"],
                        "options": list(q["options"])[:4],
                        "correct_idx": int(q["correct"]),
                        "explanation": q.get("explanation") or "",
                    }
                )
            return out

    topics = [s for s in (course_modules or required_skills or [job_title]) if s][:num_questions]
    while len(topics) < num_questions:
        topics.append(f"مهارات {job_title}")

    templates = [
        (
            "ما هي أفضل خطوة احترافية أولى عند استلام مهمة عمل جديدة في مجال «{t}»؟",
            [
                "تحليل المتطلبات بدقة وتقسيمها إلى مهام قابلة للقياس مع معايير قبول واضحة",
                "البدء بالتنفيذ العشوائي دون مراجعة المتطلبات أو توثيق الخطوات",
                "تجاهل مراجعة الجودة وتأجيل الاختبار لما بعد التسليم النهائي",
                "الاعتماد على الافتراضات الشخصية دون التواصل مع الفريق أو صاحب الطلب",
            ],
            0,
            "تحليل المتطلبات وتحديد معايير القبول يقلّل الأخطاء ويضمن تسليمًا احترافيًا مطابقًا لتوقعات الشركة.",
        ),
        (
            "عند اكتشاف خطأ أو مشكلة أداء متكررة أثناء العمل على «{t}»، ما التصرف الهندسي الصحيح؟",
            [
                "إخفاء المشكلة مؤقتًا حتى لا تتأخر الخطة",
                "تحديد السبب الجذري (Root Cause) وتوثيقه وإصلاحه مع التحقق باختبار يعيد إنتاج الحالة",
                "إعادة كتابة المشروع بالكامل من الصفر بدون تشخيص",
                "تجاهل المشكلة طالما لا تظهر في كل المحاولات",
            ],
            1,
            "التشخيص المنهجي للسبب الجذري وتأكيد الإصلاح بالاختبار هو المعيار المعتمد في بيئات العمل الاحترافية.",
        ),
        (
            "كيف ترفع جودة وكفاءة مخرجاتك في «{t}» داخل فريق عمل احترافي؟",
            [
                "العمل بمعزل عن الفريق وعدم مشاركة التقدم",
                "استخدام معايير موحّدة، توثيق واضح، ومراجعة دورية (Review) قبل الإطلاق",
                "الاعتماد على النسخ واللصق دون فهم التأثير على بقية النظام",
                "تأجيل كل التحديثات لآخر ساعة قبل الموعد النهائي",
            ],
            1,
            "التوحيد والتوثيق والمراجعة المتبادلة ترفع موثوقية المنتج وتسرّع التعاون داخل الفريق.",
        ),
        (
            "أي من المؤشرات التالية يعكس جاهزيتك الحقيقية لاجتياز مقابلة عمل في «{t}»؟",
            [
                "حفظ التعريفات النظرية فقط دون تطبيق عملي",
                "القدرة على شرح مشروع عملي حقيقي نفّذته والتحديات التي حللتها بالأرقام والنتائج",
                "إضافة مهارات غير حقيقية في السيرة الذاتية",
                "الاكتفاء بمشاهدة فيديوهات بدون تطبيق أي تمرين",
            ],
            1,
            "الشركات تقيّم التطبيق العملي وحل المشكلات الحقيقية أكثر من الحفظ النظري.",
        ),
        (
            "ما أهمية قياس النتائج والمتابعة بعد تسليم أي مشروع أو حملة في «{t}»؟",
            [
                "ليس لها أهمية بعد التسليم",
                "تحليل الأداء الفعلي لاكتشاف فرص التحسين المستمر واتخاذ قرارات مبنية على البيانات",
                "إطالة مدة العمل فقط",
                "الاستغناء عن التخطيط المسبق",
            ],
            1,
            "القرارات المبنية على البيانات تضمن تحسن الجودة المستمر وتثبت قيمة عملك أمام الإدارة.",
        ),
        (
            "ما أفضل أسلوب لتنظيم مهام «{t}» عند وجود أكثر من أولوية متزامنة في العمل؟",
            [
                "العمل على كل المهام في نفس الدقيقة بدون خطة",
                "ترتيب المهام حسب الأثر والموعد النهائي وتوضيح التوقعات بشفافية مع قائد الفريق",
                "ترك المهام الصعبة للأسبوع التالي تلقائيًا",
                "إلغاء معايير الجودة لتسريع التسليم",
            ],
            1,
            "إدارة الأولويات والتواصل الشفاف مع الفريق مهارة أساسية في جميع الوظائف الحديثة.",
        ),
    ]
    out: List[Dict[str, Any]] = []
    for idx in range(num_questions):
        q_tpl, opts, ans, exp = templates[idx % len(templates)]
        topic_lbl = topics[idx]
        out.append(
            {
                "qid": f"aiq_{idx + 1}",
                "skill_label": topic_lbl,
                "question": q_tpl.format(t=topic_lbl),
                "options": opts,
                "correct_idx": ans,
                "explanation": exp,
            }
        )
    return out


def generate_ai_role_exam(
    db: Session,
    job_title: str,
    company_name: str = "",
    required_skills: Optional[List[str]] = None,
    course_modules: Optional[List[str]] = None,
    num_questions: int = 6,
    current_user: Optional[UserProfile] = None,
) -> Dict[str, Any]:
    """يولّد اختبارًا فنيًا واقعيًا جديدًا بالـ AI ويحفظه في قاعدة البيانات للتصحيح الموثّق."""
    title_clean = (job_title or "").strip()
    if not title_clean:
        raise HTTPException(status_code=422, detail="يرجى تحديد المسمى الوظيفي للاختبار.")

    n_q = max(4, min(10, int(num_questions or 6)))
    skills_clean = [str(s).strip() for s in (required_skills or []) if str(s).strip()][:8]
    modules_clean = [str(m).strip() for m in (course_modules or []) if str(m).strip()][:8]
    source_type = "course" if modules_clean else "job"

    focus_txt = ""
    if modules_clean:
        focus_txt += f"\nالاختبار مبني تحديدًا على وحدات الكورس التأهيلي التي درسها المستخدم: {', '.join(modules_clean)}."
    if skills_clean:
        focus_txt += f"\nالمهارات المطلوبة في الوظيفة: {', '.join(skills_clean)}."
    if company_name:
        focus_txt += f"\nجهة التوظيف المستهدفة: {company_name}."

    prompt = (
        f"أنشئ اختبارًا فنيًا وعمليًا واقعيًا بمستوى مقابلات التوظيف الحقيقية لوظيفة: «{title_clean}»."
        f"{focus_txt}\n"
        f"ولّد بالضبط {n_q} أسئلة اختيار من متعدد (MCQ) بالعربية الواضحة مع مصطلحات تقنية دقيقة.\n"
        "قواعد صارمة:\n"
        "- كل سؤال يجب أن يحتوي بالضبط 4 اختيارات منطقية مختلفة (options length == 4).\n"
        "- correct_idx رقم صحيح بين 0 و3 ويجب توزيع الإجابات الصحيحة بشكل متنوع (ليس كلها 0).\n"
        "- skill_label اسم المهارة التي يقيسها السؤال.\n"
        "- explanation شرح تعليمي مختصر لسبب صحة الإجابة.\n"
        "- passing_score يساوي 60.\n"
        "- ممنوع استخدام أي إيموجي."
    )

    ai_res = call_gemini_custom_json(
        prompt=prompt,
        schema=_AI_EXAM_SCHEMA,
        system_instruction="أنت مُقيّم تقني أول (Senior Technical Interviewer) في RULE BRIDGE. اكتب أسئلة واقعية دقيقة غير مكررة.",
    )

    validated_qs: List[Dict[str, Any]] = []
    ai_powered = False
    exam_title_ar = f"اختبار الكفاءة المهنية بالـ AI — {title_clean}"

    if isinstance(ai_res, dict) and isinstance(ai_res.get("questions"), list):
        exam_title_ar = str(ai_res.get("exam_title_ar") or exam_title_ar).strip()
        for raw_q in ai_res["questions"]:
            if not isinstance(raw_q, dict):
                continue
            q_txt = str(raw_q.get("question") or "").strip()
            opts = [str(o).strip() for o in (raw_q.get("options") or []) if str(o).strip()]
            c_idx = raw_q.get("correct_idx")
            if q_txt and len(opts) == 4 and isinstance(c_idx, int) and 0 <= c_idx < 4:
                validated_qs.append(
                    {
                        "qid": f"aiq_{len(validated_qs) + 1}",
                        "skill_label": str(raw_q.get("skill_label") or title_clean).strip()[:80],
                        "question": q_txt,
                        "options": opts,
                        "correct_idx": c_idx,
                        "explanation": str(raw_q.get("explanation") or "").strip(),
                    }
                )
        if len(validated_qs) >= 4:
            ai_powered = True
            validated_qs = validated_qs[:n_q]

    if not ai_powered:
        validated_qs = _fallback_exam_questions(title_clean, skills_clean, modules_clean, n_q)

    exam_id = f"AIEX-{secrets.token_hex(4).upper()}"
    while db.get(GeneratedExam, exam_id) is not None:
        exam_id = f"AIEX-{secrets.token_hex(4).upper()}"

    row = GeneratedExam(
        id=exam_id,
        job_title=title_clean,
        company_name=(company_name or "").strip(),
        source_type=source_type,
        skills_json=json.dumps(skills_clean or modules_clean, ensure_ascii=False),
        questions_json=json.dumps(validated_qs, ensure_ascii=False),
        ai_powered=ai_powered,
        created_by_profile_id=current_user.id if current_user else None,
    )
    db.add(row)
    if current_user is not None:
        audit.log(
            db,
            actor=f"{current_user.full_name} ({current_user.email})",
            action="exam_submitted",
            entity_type="ai_exam",
            entity_id=exam_id,
            summary=f"توليد اختبار فني بالـ AI لوظيفة: {title_clean} ({len(validated_qs)} أسئلة)",
            details={"exam_id": exam_id, "ai_powered": ai_powered, "source_type": source_type},
        )
    db.commit()

    # إرجاع الأسئلة للواجهة بدون الإجابات الصحيحة (حماية تامة للتصحيح!)
    public_questions = [
        {
            "qid": q["qid"],
            "skill_label": q["skill_label"],
            "question": q["question"],
            "options": q["options"],
            "is_ai_generated": True,
        }
        for q in validated_qs
    ]

    return {
        "exam_id": exam_id,
        "exam_title_ar": exam_title_ar,
        "job_title": title_clean,
        "company_name": (company_name or "").strip(),
        "source_type": source_type,
        "ai_powered": ai_powered,
        "passing_score": 60,
        "total_questions": len(public_questions),
        "estimated_minutes": max(5, len(public_questions) * 2),
        "questions": public_questions,
    }


def submit_generated_ai_exam(
    db: Session,
    exam_id: str,
    payload,
    current_user: Optional[UserProfile] = None,
) -> Dict[str, Any]:
    """يصحّح الاختبار المولّد بالـ AI ويصدر شهادة QR حقيقية قابلة للتحقق والدمج في Basic ATS CV."""
    gen = db.get(GeneratedExam, exam_id)
    if gen is None:
        raise HTTPException(status_code=404, detail="الاختبار غير موجود أو منتهي.")

    questions = json.loads(gen.questions_json or "[]")
    if not questions:
        raise HTTPException(status_code=400, detail="لا توجد أسئلة صالحة لهذا الاختبار.")

    answers = payload.answers or {}
    correct = 0
    skill_stats: Dict[str, Dict[str, int]] = {}
    review: List[Dict[str, Any]] = []

    for q in questions:
        qid = q["qid"]
        chosen = answers.get(qid)
        is_ok = chosen is not None and int(chosen) == int(q["correct_idx"])
        if is_ok:
            correct += 1
        sk = q["skill_label"]
        st = skill_stats.setdefault(sk, {"correct": 0, "total": 0})
        st["total"] += 1
        if is_ok:
            st["correct"] += 1
        opts = q["options"]
        sel_text = (
            opts[int(chosen)]
            if chosen is not None and 0 <= int(chosen) < len(opts)
            else "لم يتم اختيار إجابة"
        )
        c_idx = int(q["correct_idx"])
        review.append(
            {
                "id": qid,
                "qid": qid,
                "skill_label": sk,
                "question": q["question"],
                "options": opts,
                "selected_answer": sel_text,
                "correct_answer": opts[c_idx] if 0 <= c_idx < len(opts) else "",
                "chosen_idx": chosen,
                "correct_idx": c_idx,
                "is_correct": is_ok,
                "is_custom": False,
                "is_ai_generated": True,
                "explanation": q.get("explanation") or "",
            }
        )

    total = len(questions)
    percentage = int(round((correct / max(1, total)) * 100))
    passed = percentage >= 60

    breakdown = []
    for sk, st in skill_stats.items():
        spct = int(round((st["correct"] / max(1, st["total"])) * 100))
        breakdown.append(
            {
                "skill_key": _slug_key(sk, 1),
                "skill": sk,
                "skill_label": sk,
                "correct": st["correct"],
                "total": st["total"],
                "percent": spct,
                "percentage": spct,
                "status": "متقن" if spct >= 60 else "يحتاج مراجعة الكورس",
            }
        )

    cert_code = f"RB-CERT-{secrets.token_hex(3).upper()}"
    while db.get(ExamAttempt, cert_code) is not None:
        cert_code = f"RB-CERT-{secrets.token_hex(3).upper()}"

    cand_name = (payload.candidate_name or (current_user.full_name if current_user else "") or "متدرب RULE BRIDGE").strip()
    cand_email = (payload.candidate_email or (current_user.email if current_user else "") or "").strip().lower()
    prof_id = payload.profile_id or (current_user.id if current_user else None)

    career_match = match_career(gen.job_title)
    career_id = career_match["id"] if career_match else "ai_custom"

    attempt = ExamAttempt(
        cert_code=cert_code,
        career_id=career_id,
        career_title=gen.job_title,
        job_id=gen.id,
        job_title=gen.job_title,
        profile_id=prof_id,
        candidate_name=cand_name,
        candidate_email=cand_email,
        score=correct,
        total_questions=total,
        percentage=percentage,
        passed=passed,
        skill_breakdown_json=json.dumps(breakdown, ensure_ascii=False),
        answers_review_json=json.dumps(review, ensure_ascii=False),
    )
    db.add(attempt)

    if prof_id:
        create_notification(
            db,
            profile_id=prof_id,
            kind="certificate",
            title=(
                f"مبروك! صدرت شهادة اختبار AI ({percentage}%) — {gen.job_title}"
                if passed
                else f"تم تصحيح اختبار AI ({percentage}%) — {gen.job_title}"
            ),
            body=f"رقم التوثيق: {cert_code}. يمكنك الآن بناء سيرتك الذاتية بنظام Basic ATS وإدراج النتيجة تلقائيًا.",
            link=f"#/verify/{cert_code}",
            commit=False,
        )

    if current_user is not None:
        audit.log(
            db,
            actor=f"{current_user.full_name} ({current_user.email})",
            action="exam_submitted",
            entity_type="certificate",
            entity_id=cert_code,
            summary=f"إتمام اختبار AI لوظيفة {gen.job_title} بنسبة {percentage}% ({'ناجح' if passed else 'إعادة'})",
            details={"cert_code": cert_code, "exam_id": gen.id, "percentage": percentage, "passed": passed},
        )

    db.commit()
    db.refresh(attempt)

    cert_data = _format_certificate(attempt, verify_base_url=payload.verify_origin or "https://rule-bridge.vercel.app")
    cert_data["ai_exam_id"] = gen.id
    cert_data["ai_powered"] = bool(gen.ai_powered)
    return cert_data
