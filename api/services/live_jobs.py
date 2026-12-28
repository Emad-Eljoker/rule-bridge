"""
محرك البحث الحي الموثّق عن الوظائف المنشورة فعليًا + تحليل Gemini AI والبدائل الذكية (RULE BRIDGE v5.0).

لا يعرض روابط منصات بحث عشوائية أبدًا — يعرض فقط:
  1. الوظائف الحقيقية المنشورة في قاعدة بيانات RULE BRIDGE (شركات مصر الموثّقة)
  2. الإعلانات الحية الفعلية المسترجعة بالتوازي من 4 واجهات برمجة حقيقية مفتوحة وموثّقة:
     - Remotive Live API
     - Jobicy Live API
     - Himalayas Live API
     - Arbeitnow Live API
  3. في حالة عدم وجود أي إعلان نشط مطابق فعليًا للمسمى الذي كتبه المستخدم:
     يعرض رسالة واضحة وصادقة + 3 مجالات بديلة قريبة ومطلوبة مُولّدة عبر Gemini AI بضغطة زر.
"""

from __future__ import annotations

import concurrent.futures
import html
import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import JobPosting, UserProfile
from .ai_engine import call_gemini_custom_json
from .smart_search import normalize_ar
from .jobs import _format_job, _user_saved_and_applied_sets, ensure_seeded_jobs

_EXT_SOURCE_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_QUERY_ANALYSIS_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_EXT_TTL_SECONDS = 900.0  # 15 دقيقة
_ANALYSIS_TTL_SECONDS = 1800.0  # 30 دقيقة

_AR_JOB_TRANSLATIONS: List[Tuple[List[str], str, str, List[str], List[Dict[str, str]]]] = [
    (
        ["فرونت", "واجهات", "frontend", "front end", "react", "vue", "angular", "next"],
        "Frontend Developer",
        "مطور واجهات أمامية (Frontend Developer)",
        ["frontend", "react", "javascript", "typescript", "vue", "angular", "ui"],
        [
            {"title_en": "Full Stack Developer", "title_ar": "مطور ويب متكامل (Full Stack)", "query": "Full Stack Developer", "reason_ar": "يستفيد مباشرة من مهارات React وJavaScript مع فرص أكثر في السوق."},
            {"title_en": "UI/UX Designer", "title_ar": "مصمم واجهات وتجربة مستخدم (UI/UX)", "query": "UI UX Designer", "reason_ar": "قريب جدًا من بناء الواجهات مع طلب مستمر في الشركات التقنية."},
            {"title_en": "React Native / Mobile Developer", "title_ar": "مطور تطبيقات موبايل", "query": "Mobile Developer", "reason_ar": "ينقل خبرة JavaScript مباشرة لبناء تطبيقات الهواتف."},
        ],
    ),
    (
        ["باك", "backend", "back end", "node", "django", "fastapi", "laravel", "dotnet", "php", "java", "golang", "python"],
        "Backend Developer",
        "مطور أنظمة خلفية (Backend Developer)",
        ["backend", "python", "node", "api", "django", "fastapi", "java", "golang", "php", "sql"],
        [
            {"title_en": "Full Stack Developer", "title_ar": "مطور ويب متكامل (Full Stack)", "query": "Full Stack Developer", "reason_ar": "يجمع مهارات السيرفر وقواعد البيانات مع الواجهات الأمامية."},
            {"title_en": "DevOps & Cloud Engineer", "title_ar": "مهندس DevOps وسحابة", "query": "DevOps Engineer", "reason_ar": "امتداد طبيعي لمطوري الأنظمة الخلفية ورواتبه مرتفعة."},
            {"title_en": "Data Engineer", "title_ar": "مهندس بيانات (Data Engineer)", "query": "Data Engineer", "reason_ar": "يعتمد بقوة على Python وSQL ومعالجة البيانات الضخمة."},
        ],
    ),
    (
        ["فول ستاك", "fullstack", "full stack", "ويب", "برمجة مواقع", "web developer"],
        "Full Stack Developer",
        "مطور ويب متكامل (Full Stack Developer)",
        ["full stack", "fullstack", "software engineer", "web", "react", "node", "python"],
        [
            {"title_en": "Frontend Developer", "title_ar": "مطور واجهات أمامية (Frontend)", "query": "Frontend Developer", "reason_ar": "تخصص مركز ومطلوب بكثافة في الشركات الناشئة والكبرى."},
            {"title_en": "Backend Developer", "title_ar": "مطور أنظمة خلفية (Backend)", "query": "Backend Developer", "reason_ar": "طلب مرتفع على بناء الـ APIs وقواعد البيانات."},
            {"title_en": "QA Automation Engineer", "title_ar": "مهندس اختبار برمجيات مؤتمت", "query": "QA Engineer", "reason_ar": "مدخل سريع ومستقر لشركات السوفتوير العالمية."},
        ],
    ),
    (
        ["فلاتر", "موبايل", "اندرويد", "ايفون", "flutter", "android", "ios", "mobile", "kotlin", "swift"],
        "Mobile App Developer",
        "مطور تطبيقات موبايل (Flutter / Android / iOS)",
        ["flutter", "mobile", "android", "ios", "react native", "kotlin", "swift"],
        [
            {"title_en": "Frontend Developer", "title_ar": "مطور واجهات ويب (Frontend)", "query": "Frontend Developer", "reason_ar": "يشترك في مفاهيم بناء الواجهات وإدارة الحالة والـ APIs."},
            {"title_en": "Full Stack Developer", "title_ar": "مطور برمجيات متكامل", "query": "Full Stack Developer", "reason_ar": "يوسّع فرصك لشركات الويب والتطبيقات معًا."},
            {"title_en": "UI/UX Designer", "title_ar": "مصمم تطبيقات وواجهات (UI/UX)", "query": "UI UX Designer", "reason_ar": "يركز على تصميم تجربة تطبيقات الموبايل باحترافية."},
        ],
    ),
    (
        ["ذكاء اصطناعي", "تعلم الالة", "ai", "machine learning", "ml", "deep learning", "nlp", "llm", "data scientist"],
        "AI / Machine Learning Engineer",
        "مهندس ذكاء اصطناعي وتعلم آلة (AI / ML)",
        ["ai", "machine learning", "ml", "data scientist", "llm", "python", "nlp"],
        [
            {"title_en": "Data Analyst", "title_ar": "محلل بيانات (Data Analyst)", "query": "Data Analyst", "reason_ar": "بوابة ممتازة وأسرع في التوظيف وتعتمد على Python وSQL."},
            {"title_en": "Backend Python Developer", "title_ar": "مطور أنظمة خلفية ببايثون", "query": "Python Developer", "reason_ar": "يستفيد من إتقان Python في بناء خدمات الإنتاج ودمج الـ AI."},
            {"title_en": "Data Engineer", "title_ar": "مهندس بيانات (Data Engineer)", "query": "Data Engineer", "reason_ar": "أساس تجهيز البيانات لنماذج الذكاء الاصطناعي."},
        ],
    ),
    (
        ["تحليل بيانات", "محلل بيانات", "data analyst", "power bi", "bi", "analytics", "excel"],
        "Data Analyst",
        "محلل بيانات (Data Analyst)",
        ["data", "analyst", "analytics", "bi", "sql", "excel", "business intelligence"],
        [
            {"title_en": "Business Analyst", "title_ar": "محلل أعمال (Business Analyst)", "query": "Business Analyst", "reason_ar": "يجمع بين تحليل البيانات وفهم احتياجات الشركات."},
            {"title_en": "AI / ML Engineer", "title_ar": "مهندس ذكاء اصطناعي", "query": "Machine Learning", "reason_ar": "خطوة متقدمة تعتمد على تحليل البيانات وPython."},
            {"title_en": "Financial Analyst", "title_ar": "محلل مالي ومحاسبي", "query": "Financial Analyst", "reason_ar": "مطلوب جدًا في البنوك وشركات الفنتك."},
        ],
    ),
    (
        ["امن سيبراني", "سايبر", "شبكات", "cyber", "security", "soc", "pentest", "network"],
        "Cybersecurity Engineer",
        "مهندس أمن سيبراني وشبكات (Cybersecurity)",
        ["security", "cybersecurity", "cyber", "soc", "infosec", "network", "cloud security"],
        [
            {"title_en": "DevOps & Cloud Engineer", "title_ar": "مهندس DevOps وسحابة", "query": "DevOps Engineer", "reason_ar": "تقاطع قوي جدًا في تأمين الخوادم ولينكس والسحابة."},
            {"title_en": "System Administrator", "title_ar": "مدير أنظمة ولينكس", "query": "System Administrator", "reason_ar": "مدخل عملي قوي لوظائف الـ SOC والأمن السيبراني."},
            {"title_en": "QA Security Tester", "title_ar": "مهندس اختبار برمجيات", "query": "QA Engineer", "reason_ar": "يساعدك على اكتشاف الثغرات والأخطاء في التطبيقات."},
        ],
    ),
    (
        ["اختبار", "تيستنج", "جودة", "qa", "testing", "tester", "automation", "quality"],
        "QA & Software Testing Engineer",
        "مهندس اختبار وضمان جودة البرمجيات (QA)",
        ["qa", "quality", "testing", "tester", "automation", "sdet"],
        [
            {"title_en": "Frontend Developer", "title_ar": "مطور واجهات أمامية", "query": "Frontend Developer", "reason_ar": "قريب جدًا لمن يتقن Playwright وJavaScript."},
            {"title_en": "Product Manager", "title_ar": "مدير منتج رقمي", "query": "Product Manager", "reason_ar": "يستفيد من فهم تفاصيل جودة المنتج وتجربة المستخدم."},
            {"title_en": "Customer Support Engineer", "title_ar": "مهندس دعم فني", "query": "Technical Support", "reason_ar": "فرص أونلاين كثيرة ومناسبة للانطلاق السريع."},
        ],
    ),
    (
        ["جرافيك", "تصميم", "مصمم", "ui", "ux", "figma", "graphic", "design", "video", "مونتاج"],
        "UI/UX & Product Designer",
        "مصمم واجهات وجرافيك (UI/UX & Design)",
        ["design", "designer", "ui", "ux", "product designer", "graphic", "figma", "creative"],
        [
            {"title_en": "Frontend Developer", "title_ar": "مطور واجهات أمامية", "query": "Frontend Developer", "reason_ar": "تحويل التصاميم مباشرة لكود CSS/React يضاعف فرص التوظيف."},
            {"title_en": "Digital Marketing Specialist", "title_ar": "أخصائي تسويق رقمي ومحتوى", "query": "Digital Marketing", "reason_ar": "طلب واسع جدًا على المصممين وصنّاع المحتوى الإعلاني."},
            {"title_en": "Brand & Social Media Designer", "title_ar": "مصمم هوية وسوشيال ميديا", "query": "Marketing Designer", "reason_ar": "فرص عمل حر وأونلاين متاحة باستمرار."},
        ],
    ),
    (
        ["تسويق", "سوشيال", "ماركتنج", "marketing", "seo", "social media", "growth", "content"],
        "Digital Marketing Specialist",
        "أخصائي تسويق رقمي ونمو (Digital Marketing)",
        ["marketing", "seo", "growth", "social", "content", "performance", "digital"],
        [
            {"title_en": "Sales & Business Development", "title_ar": "تطوير أعمال ومبيعات", "query": "Sales", "reason_ar": "فرص كثيرة جدًا وبعمولات مجزية في الشركات التقنية."},
            {"title_en": "Customer Success Specialist", "title_ar": "أخصائي نجاح عملاء", "query": "Customer Success", "reason_ar": "مناسب جدًا لخريجي تجارة وإعلام ومتاح أونلاين."},
            {"title_en": "Data & Marketing Analyst", "title_ar": "محلل بيانات تسويقية", "query": "Data Analyst", "reason_ar": "يدمج فهم الحملات الإعلانية بتحليل الأرقام."},
        ],
    ),
    (
        ["محاسب", "مالية", "حسابات", "تجارة", "accountant", "accounting", "finance", "financial", "audit"],
        "Accountant & Financial Analyst",
        "محاسب ومحلل مالي (Accounting & Finance)",
        ["accountant", "accounting", "finance", "financial", "bookkeeping", "payroll", "audit"],
        [
            {"title_en": "Data Analyst", "title_ar": "محلل بيانات (Excel & Power BI)", "query": "Data Analyst", "reason_ar": "يستفيد مباشرة من مهارات Excel والأرقام لخريجي تجارة."},
            {"title_en": "Operations Specialist", "title_ar": "أخصائي عمليات مالية وإدارية", "query": "Operations", "reason_ar": "فرص واسعة في شركات الدفع الإلكتروني والفنتك."},
            {"title_en": "Business Analyst", "title_ar": "محلل أعمال", "query": "Business Analyst", "reason_ar": "يربط بين الجانب المالي والتقني في الشركات الكبرى."},
        ],
    ),
    (
        ["موارد بشرية", "توظيف", "hr", "human resources", "recruiter", "talent", "people"],
        "HR & Talent Acquisition Specialist",
        "أخصائي موارد بشرية وتوظيف (HR)",
        ["hr", "recruiter", "recruiting", "talent", "people", "human resources"],
        [
            {"title_en": "Operations & Admin Coordinator", "title_ar": "منسق عمليات وإدارة", "query": "Operations", "reason_ar": "مهارات تنظيمية وتواصلية مشتركة وفرص متوفرة باستمرار."},
            {"title_en": "Customer Success Specialist", "title_ar": "أخصائي علاقات ونجاح عملاء", "query": "Customer Success", "reason_ar": "يعتمد على مهارات التواصل وإدارة العلاقات."},
            {"title_en": "Project Coordinator", "title_ar": "منسق مشاريع", "query": "Project Manager", "reason_ar": "مجال متنامٍ ومطلوب في شركات التكنولوجيا."},
        ],
    ),
    (
        ["خدمة عملاء", "دعم فني", "كول سنتر", "customer", "support", "service", "success"],
        "Customer Support & Success Specialist",
        "أخصائي خدمة عملاء ودعم فني",
        ["customer", "support", "success", "service", "helpdesk", "operations"],
        [
            {"title_en": "Sales Representative", "title_ar": "ممثل مبيعات وتطوير أعمال", "query": "Sales", "reason_ar": "يعتمد على التواصل والإقناع وبفرص أونلاين قوية."},
            {"title_en": "QA Software Tester", "title_ar": "مختبر برمجيات (QA)", "query": "QA Tester", "reason_ar": "نقطة انتقال ممتازة من الدعم الفني إلى التكنولوجيا."},
            {"title_en": "Digital Marketing Specialist", "title_ar": "أخصائي تسويق وسوشيال ميديا", "query": "Digital Marketing", "reason_ar": "قريب من فهم احتياجات العملاء والتفاعل معهم."},
        ],
    ),
    (
        ["ديف اوبس", "سحابة", "devops", "cloud", "aws", "azure", "docker", "kubernetes", "sre"],
        "DevOps & Cloud Engineer",
        "مهندس DevOps والحوسبة السحابية",
        ["devops", "cloud", "aws", "kubernetes", "docker", "sre", "infrastructure", "platform"],
        [
            {"title_en": "Backend Engineer", "title_ar": "مطور أنظمة خلفية (Backend)", "query": "Backend Developer", "reason_ar": "تقاطع قوي في الخوادم والأتمتة وPython/Linux."},
            {"title_en": "Cybersecurity Engineer", "title_ar": "مهندس أمن سحابي وسيبراني", "query": "Cybersecurity", "reason_ar": "أمن البنية التحتية السحابية من أعلى المجالات طلبًا."},
            {"title_en": "Site Reliability Engineer", "title_ar": "مهندس اعتمادية الأنظمة (SRE)", "query": "Software Engineer", "reason_ar": "تخصص ملاصق للـ DevOps في الشركات العالمية."},
        ],
    ),
]


_QUERY_ANALYSIS_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "canonical_title_en": {"type": "string"},
        "canonical_title_ar": {"type": "string"},
        "search_keywords": {"type": "array", "items": {"type": "string"}},
        "required_skills": {"type": "array", "items": {"type": "string"}},
        "market_insight_ar": {"type": "string"},
        "alternatives": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title_en": {"type": "string"},
                    "title_ar": {"type": "string"},
                    "query": {"type": "string"},
                    "reason_ar": {"type": "string"},
                },
                "required": ["title_en", "title_ar", "query", "reason_ar"],
            },
        },
    },
    "required": [
        "canonical_title_en",
        "canonical_title_ar",
        "search_keywords",
        "required_skills",
        "market_insight_ar",
        "alternatives",
    ],
}


def _strip_html(raw: str, max_len: int = 240) -> str:
    txt = html.unescape(str(raw or ""))
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) > max_len:
        return txt[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return txt


def _heuristic_analyze_query(raw_query: str) -> Dict[str, Any]:
    q = (raw_query or "").strip()
    q_norm = normalize_ar(q).lower()
    for triggers, en_title, ar_title, kws, alts in _AR_JOB_TRANSLATIONS:
        if any(normalize_ar(t).lower() in q_norm for t in triggers):
            return {
                "canonical_title_en": en_title,
                "canonical_title_ar": ar_title,
                "search_keywords": kws[:5],
                "required_skills": [k.title() for k in kws[:5]],
                "market_insight_ar": f"تخصص «{ar_title}» يشهد طلبًا نشطًا في السوق المصري والعمل عن بُعد للشركات العالمية.",
                "alternatives": alts[:3],
                "ai_powered": False,
            }

    # استخراج كلمات البحث مباشرة من إدخال المستخدم (بدون تخمين مجال غير مرتبط!)
    ascii_tokens = [w.lower() for w in re.findall(r"[a-zA-Z0-9+#.-]{2,}", q)]
    ar_tokens = [w for w in normalize_ar(q).split() if len(w) >= 2]
    kws = ascii_tokens[:5] if ascii_tokens else ar_tokens[:4]
    return {
        "canonical_title_en": q if ascii_tokens else q,
        "canonical_title_ar": q,
        "search_keywords": kws,
        "required_skills": [t.title() for t in ascii_tokens[:4]] or ["Communication", "Problem Solving", "Digital Tools", "Project Execution"],
        "market_insight_ar": f"جارٍ فحص الإعلانات الحية المنشورة فعليًا لـ «{q}» عبر الشركات المصرية والمنصات العالمية الموثّقة.",
        "alternatives": [
            {"title_en": "Frontend Developer", "title_ar": "مطور واجهات أمامية (Frontend)", "query": "Frontend Developer", "reason_ar": "من أكثر الوظائف المتاحة أونلاين وفي الشركات المصرية حاليًا."},
            {"title_en": "Data Analyst", "title_ar": "محلل بيانات (Data Analyst)", "query": "Data Analyst", "reason_ar": "فرص نشطة ومستمرة ومناسبة لعدة خلفيات دراسية."},
            {"title_en": "Digital Marketing Specialist", "title_ar": "أخصائي تسويق رقمي", "query": "Digital Marketing", "reason_ar": "مجال عملي سريع الدخول وله وظائف حية عن بُعد."},
        ],
        "ai_powered": False,
    }


def analyze_job_query(raw_query: str) -> Dict[str, Any]:
    """يحلّل استعلام المستخدم بالـ AI (Gemini) لاستخراج كلمات البحث الدقيقة و3 مجالات بديلة قريبة."""
    key = normalize_ar((raw_query or "").strip()).lower()
    now = time.monotonic()
    cached = _QUERY_ANALYSIS_CACHE.get(key)
    if cached and (now - cached[0]) < _ANALYSIS_TTL_SECONDS:
        return dict(cached[1])

    fallback = _heuristic_analyze_query(raw_query)
    prompt = (
        f"حلّل المسمى الوظيفي الذي كتبه المستخدم للبحث عن وظائف حقيقية منشورة: «{raw_query}».\n"
        "المطلوب JSON دقيق:\n"
        "- canonical_title_en: المسمى الإنجليزي القياسي الدقيق (لا تبدّله بمجال مختلف إذا كان مسمى غير تقليدي).\n"
        "- canonical_title_ar: المسمى العربي الواضح.\n"
        "- search_keywords: قائمة من 3 إلى 5 كلمات بحث إنجليزية دقيقة مطابقة للمسمى نفسه فقط (lowercase).\n"
        "- required_skills: قائمة من 4 إلى 6 مهارات أساسية مطلوبة للوظيفة.\n"
        "- market_insight_ar: جملة عربية احترافية مختصرة عن واقع الطلب على هذه الوظيفة.\n"
        "- alternatives: 3 مجالات قريبة ومطلوبة فعليًا في سوق العمل (بالمفاتيح title_en, title_ar, query, reason_ar) "
        "لاقتراحها للمستخدم إذا لم يتوفر إعلان نشط للمسمى الذي كتبه.\n"
        "ممنوع استخدام أي إيموجي."
    )
    ai_res = call_gemini_custom_json(
        prompt=prompt,
        schema=_QUERY_ANALYSIS_SCHEMA,
        system_instruction="أنت محلل سوق عمل ذكي لمنصة RULE BRIDGE. التزم بالدقة والصدق وعدم اختلاق وظائف.",
    )
    if isinstance(ai_res, dict) and ai_res.get("canonical_title_en"):
        kws = [str(k).strip().lower() for k in (ai_res.get("search_keywords") or []) if str(k).strip()][:5]
        skills = [str(s).strip() for s in (ai_res.get("required_skills") or []) if str(s).strip()][:6]
        alts = []
        for a in (ai_res.get("alternatives") or [])[:3]:
            if isinstance(a, dict) and a.get("title_ar") and a.get("query"):
                alts.append(
                    {
                        "title_en": str(a.get("title_en") or a.get("query")).strip(),
                        "title_ar": str(a.get("title_ar")).strip(),
                        "query": str(a.get("query")).strip(),
                        "reason_ar": str(a.get("reason_ar") or "مجال قريب ومطلوب حاليًا.").strip(),
                    }
                )
        result = {
            "canonical_title_en": str(ai_res["canonical_title_en"]).strip(),
            "canonical_title_ar": str(ai_res.get("canonical_title_ar") or fallback["canonical_title_ar"]).strip(),
            "search_keywords": kws or fallback["search_keywords"],
            "required_skills": skills or fallback["required_skills"],
            "market_insight_ar": str(ai_res.get("market_insight_ar") or fallback["market_insight_ar"]).strip(),
            "alternatives": alts if len(alts) >= 2 else fallback["alternatives"],
            "ai_powered": True,
        }
        _QUERY_ANALYSIS_CACHE[key] = (now, result)
        return dict(result)

    _QUERY_ANALYSIS_CACHE[key] = (now, fallback)
    return dict(fallback)


_GENERIC_ROLE_STOPS = {
    "engineer", "developer", "specialist", "manager", "senior", "junior", "lead", "staff",
    "principal", "intern", "internship", "remote", "job", "jobs", "work", "role", "position",
    "associate", "assistant", "coordinator", "director", "head", "consultant", "expert",
    "software", "web", "app", "application", "system", "systems", "digital", "online",
    "وظيفة", "شغل", "مهندس", "مطور", "أخصائي", "خبير", "مدير", "مبتدئ",
}


def _expand_specific_keywords(keywords: List[str]) -> List[str]:
    """يستخرج الكلمات التخصصية الدقيقة من عبارات الـ AI (مثل frontend developer -> frontend, front-end) بدون كلمات عامة."""
    out: List[str] = []
    seen = set()

    def _add(tok: str) -> None:
        t = normalize_ar(tok).lower().strip()
        if len(t) >= 2 and t not in _GENERIC_ROLE_STOPS and t not in seen:
            seen.add(t)
            out.append(t)

    for raw in keywords or []:
        clean = normalize_ar(str(raw)).lower().strip()
        if not clean:
            continue
        _add(clean)
        # تفكيك العبارات ثنائية الكلمات مثل "frontend developer" أو "react engineer" لاستخراج الجوهر التخصصي
        parts = re.split(r"[\s/,]+", clean)
        for p in parts:
            p_clean = p.strip("-_.")
            if len(p_clean) >= 2 and p_clean not in _GENERIC_ROLE_STOPS:
                _add(p_clean)
                if p_clean == "frontend":
                    _add("front-end")
                elif p_clean == "backend":
                    _add("back-end")
                elif p_clean == "fullstack":
                    _add("full-stack")
        if "full stack" in clean:
            _add("fullstack")
            _add("full-stack")
        if "front end" in clean:
            _add("frontend")
            _add("front-end")
        if "back end" in clean:
            _add("backend")
            _add("back-end")
    return out[:10]


def _matches_keywords(title: str, tags: List[str], keywords: List[str], raw_q: str) -> Tuple[bool, int]:
    """مطابقة صارمة: الوظيفة يجب أن تطابق فعليًا العنوان أو الوسوم حتى لا تظهر نتائج عشوائية أبدًا."""
    t_low = normalize_ar(title).lower()
    tags_low = " ".join(normalize_ar(str(x)).lower() for x in (tags or []))
    raw_low = normalize_ar(raw_q).lower()

    score = 0
    if raw_low and len(raw_low) >= 3 and raw_low in t_low:
        score += 10

    specific_kws = _expand_specific_keywords(keywords)
    clean_kws = [normalize_ar(k).lower().strip() for k in keywords if k and len(k.strip()) >= 2]
    effective_kws = specific_kws or clean_kws

    title_hits = 0
    tag_hits = 0
    for kw in effective_kws:
        if re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", t_low):
            title_hits += 1
            score += 5
        elif len(kw) >= 4 and kw in t_low:
            title_hits += 1
            score += 3
        elif re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", tags_low):
            tag_hits += 1
            score += 2

    if title_hits >= 1:
        return True, score
    if specific_kws and tag_hits >= 2:
        return True, score
    return False, 0


def _fetch_remotive(search_term: str) -> List[Dict[str, Any]]:
    cache_key = f"remotive:{search_term.lower()}"
    now = time.monotonic()
    cached = _EXT_SOURCE_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _EXT_TTL_SECONDS:
        return list(cached[1])
    out: List[Dict[str, Any]] = []
    try:
        url = f"https://remotive.com/api/remote-jobs?search={quote_plus(search_term)}&limit=18"
        with httpx.Client(timeout=5.5, follow_redirects=True, headers={"User-Agent": "RULE-BRIDGE/5.0"}) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                for item in (resp.json().get("jobs") or [])[:18]:
                    apply_url = str(item.get("url") or "").strip()
                    if not apply_url.startswith("http"):
                        continue
                    out.append(
                        {
                            "id": f"EXT-REM-{item.get('id')}",
                            "source": "remotive",
                            "source_label": "Remotive — إعلان حي موثّق",
                            "verified_live": True,
                            "is_external": True,
                            "title": str(item.get("title") or "").strip(),
                            "company_name": str(item.get("company_name") or "Global Remote Company").strip(),
                            "location": str(item.get("candidate_required_location") or "Remote / Worldwide").strip(),
                            "work_mode": "remote",
                            "work_mode_label": "عمل عن بُعد (Remote)",
                            "salary_range": str(item.get("salary") or "وفق الخبرة — معلن في الرابط").strip() or "وفق الخبرة",
                            "posted_at": str(item.get("publication_date") or ""),
                            "apply_url": apply_url,
                            "skills": [str(t) for t in (item.get("tags") or [])[:5]],
                            "description": _strip_html(item.get("description") or ""),
                        }
                    )
    except Exception:
        pass
    _EXT_SOURCE_CACHE[cache_key] = (now, out)
    return list(out)


def _fetch_jobicy(tag_slug: str) -> List[Dict[str, Any]]:
    clean_tag = re.sub(r"[^a-z0-9-]+", "-", (tag_slug or "").lower()).strip("-")[:32]
    cache_key = f"jobicy:{clean_tag or 'all'}"
    now = time.monotonic()
    cached = _EXT_SOURCE_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _EXT_TTL_SECONDS:
        return list(cached[1])
    out: List[Dict[str, Any]] = []
    try:
        url = f"https://jobicy.com/api/v2/remote-jobs?count=20" + (f"&tag={quote_plus(clean_tag)}" if clean_tag else "")
        with httpx.Client(timeout=5.5, follow_redirects=True, headers={"User-Agent": "RULE-BRIDGE/5.0"}) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                for item in (resp.json().get("jobs") or [])[:20]:
                    apply_url = str(item.get("url") or "").strip()
                    if not apply_url.startswith("http"):
                        continue
                    sal_min = item.get("annualSalaryMin")
                    sal_max = item.get("annualSalaryMax")
                    sal_cur = item.get("salaryCurrency") or "USD"
                    sal_txt = f"{sal_min} - {sal_max} {sal_cur}" if (sal_min and sal_max) else "راتب تنافسي (راجع الإعلان)"
                    out.append(
                        {
                            "id": f"EXT-JBC-{item.get('id')}",
                            "source": "jobicy",
                            "source_label": "Jobicy — إعلان حي موثّق",
                            "verified_live": True,
                            "is_external": True,
                            "title": html.unescape(str(item.get("jobTitle") or "")).strip(),
                            "company_name": html.unescape(str(item.get("companyName") or "International Company")).strip(),
                            "location": str(item.get("jobGeo") or "Remote").strip(),
                            "work_mode": "remote",
                            "work_mode_label": "عمل عن بُعد (Remote)",
                            "salary_range": sal_txt,
                            "posted_at": str(item.get("pubDate") or ""),
                            "apply_url": apply_url,
                            "skills": [html.unescape(str(x)) for x in (item.get("jobIndustry") or [])[:4]],
                            "description": _strip_html(item.get("jobExcerpt") or ""),
                        }
                    )
    except Exception:
        pass
    _EXT_SOURCE_CACHE[cache_key] = (now, out)
    return list(out)


def _fetch_himalayas() -> List[Dict[str, Any]]:
    cache_key = "himalayas:feed"
    now = time.monotonic()
    cached = _EXT_SOURCE_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _EXT_TTL_SECONDS:
        return list(cached[1])
    out: List[Dict[str, Any]] = []
    try:
        with httpx.Client(timeout=5.5, follow_redirects=True, headers={"User-Agent": "RULE-BRIDGE/5.0"}) as client:
            resp = client.get("https://himalayas.app/jobs/api?limit=40")
            if resp.status_code == 200:
                for idx, item in enumerate(resp.json().get("jobs") or []):
                    apply_url = str(item.get("applicationLink") or item.get("guid") or "").strip()
                    if not apply_url.startswith("http"):
                        continue
                    smin, smax, cur = item.get("minSalary"), item.get("maxSalary"), item.get("currency") or "USD"
                    sal_txt = f"{smin:,} - {smax:,} {cur}" if (smin and smax) else "وفق الخبرة"
                    locs = item.get("locationRestrictions") or []
                    loc_str = ", ".join(str(x) for x in locs[:2]) if locs else "Worldwide Remote"
                    out.append(
                        {
                            "id": f"EXT-HIM-{idx}-{abs(hash(apply_url)) % 100000}",
                            "source": "himalayas",
                            "source_label": "Himalayas — إعلان حي موثّق",
                            "verified_live": True,
                            "is_external": True,
                            "title": str(item.get("title") or "").strip(),
                            "company_name": str(item.get("companyName") or "Remote Tech").strip(),
                            "location": loc_str,
                            "work_mode": "remote",
                            "work_mode_label": "عمل عن بُعد (Remote)",
                            "salary_range": sal_txt,
                            "posted_at": str(item.get("pubDate") or ""),
                            "apply_url": apply_url,
                            "skills": [str(c).replace("-", " ") for c in (item.get("categories") or [])[:4]],
                            "description": _strip_html(item.get("excerpt") or ""),
                        }
                    )
    except Exception:
        pass
    _EXT_SOURCE_CACHE[cache_key] = (now, out)
    return list(out)


def _fetch_arbeitnow() -> List[Dict[str, Any]]:
    cache_key = "arbeitnow:feed"
    now = time.monotonic()
    cached = _EXT_SOURCE_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _EXT_TTL_SECONDS:
        return list(cached[1])
    out: List[Dict[str, Any]] = []
    try:
        with httpx.Client(timeout=5.5, follow_redirects=True, headers={"User-Agent": "RULE-BRIDGE/5.0"}) as client:
            resp = client.get("https://www.arbeitnow.com/api/job-board-api")
            if resp.status_code == 200:
                for item in (resp.json().get("data") or [])[:120]:
                    apply_url = str(item.get("url") or "").strip()
                    if not apply_url.startswith("http"):
                        continue
                    is_rem = bool(item.get("remote"))
                    out.append(
                        {
                            "id": f"EXT-ARB-{str(item.get('slug') or '')[:24]}",
                            "source": "arbeitnow",
                            "source_label": "Arbeitnow — إعلان حي موثّق",
                            "verified_live": True,
                            "is_external": True,
                            "title": str(item.get("title") or "").strip(),
                            "company_name": str(item.get("company_name") or "European Company").strip(),
                            "location": str(item.get("location") or ("Remote" if is_rem else "Europe / Hybrid")).strip(),
                            "work_mode": "remote" if is_rem else "hybrid",
                            "work_mode_label": "عمل عن بُعد (Remote)" if is_rem else "حضوري / هجين",
                            "salary_range": "راجع تفاصيل الإعلان",
                            "posted_at": "",
                            "apply_url": apply_url,
                            "skills": [str(t) for t in (item.get("tags") or [])[:5]],
                            "description": _strip_html(item.get("description") or ""),
                        }
                    )
    except Exception:
        pass
    _EXT_SOURCE_CACHE[cache_key] = (now, out)
    return list(out)


def smart_live_job_search(
    db: Session,
    query: str,
    remote_only: bool = False,
    include_external: bool = True,
    current_user: Optional[UserProfile] = None,
) -> Dict[str, Any]:
    """
    بحث حي حقيقي وموثّق في الوظائف المنشورة فعليًا (شركات مصر + 4 منصات عالمية حية).
    يعرض فقط الإعلانات المطابقة فعليًا، وإذا لم يجد إعلانًا نشطًا يقترح بدائل قريبة بالـ AI.
    """
    ensure_seeded_jobs(db)
    q_clean = (query or "").strip()
    if not q_clean:
        return {
            "query": "",
            "analysis": None,
            "found_exact": False,
            "total_count": 0,
            "local_count": 0,
            "external_count": 0,
            "sources_checked": [],
            "jobs": [],
            "alternatives": [],
            "no_results_message": "اكتب المسمى الوظيفي الذي تبحث عنه ليبدأ النظام البحث الحي فورًا.",
        }

    analysis = analyze_job_query(q_clean)
    kws = analysis.get("search_keywords") or [q_clean]
    expanded_kws = _expand_specific_keywords(kws)
    primary_en = analysis.get("canonical_title_en") or q_clean
    # اختيار أدق كلمة واحدة للبحث في Remotive وJobicy (مثل frontend أو react أو python بدل frontend developer)
    single_tokens = [k for k in expanded_kws if " " not in k and len(k) >= 3]
    primary_tag = single_tokens[0] if single_tokens else (kws[0] if kws else q_clean)

    # 1) فحص وظائف قاعدة البيانات الموثّقة داخل RULE BRIDGE بمطابقة صارمة
    saved_ids, applied_ids = _user_saved_and_applied_sets(
        db,
        profile_id=current_user.id if current_user else None,
        user_email=current_user.email if current_user else None,
    )
    user_skills = set(json.loads(current_user.skills_json or "[]")) if current_user else None

    db_rows = db.scalars(
        select(JobPosting).where(JobPosting.is_active.is_(True)).order_by(JobPosting.created_at.desc())
    ).all()

    scored_local: List[Tuple[int, Dict[str, Any]]] = []
    for row in db_rows:
        if remote_only and not (row.is_remote or row.work_mode == "remote"):
            continue
        req_skills = json.loads(row.required_skills_json or "[]")
        skill_names = [str(s.get("name") or s.get("key") or "") for s in req_skills if isinstance(s, dict)]
        ok, sc = _matches_keywords(
            f"{row.title} {row.title_en} {row.company_sector}",
            skill_names + [row.career_id],
            kws,
            q_clean,
        )
        if ok:
            fmt = _format_job(
                row,
                include_roadmap=False,
                user_skills=user_skills or None,
                saved_job_ids=saved_ids,
                applied_job_ids=applied_ids,
            )
            scored_local.append(
                (
                    sc + 20,  # أولوية للوظائف المصرية الموثّقة داخل المنصة
                    {
                        "id": fmt["id"],
                        "source": "rule_bridge",
                        "source_label": "موثّقة على RULE BRIDGE (مصر)",
                        "verified_live": True,
                        "is_external": False,
                        "title": fmt["title"],
                        "title_en": fmt.get("title_en") or "",
                        "company_name": fmt["company_name"],
                        "company_id": fmt.get("company_id"),
                        "location": fmt["city"],
                        "work_mode": fmt["work_mode"],
                        "work_mode_label": fmt["work_mode_label"],
                        "salary_range": fmt["salary_range"],
                        "posted_at": fmt["created_at"],
                        "apply_url": f"#/job/{fmt['id']}",
                        "skills": skill_names[:5],
                        "description": fmt["description"],
                        "career_id": fmt["career_id"],
                        "already_applied": fmt.get("already_applied", False),
                        "is_student_friendly": fmt.get("is_student_friendly", False),
                        "is_pwd_friendly": fmt.get("is_pwd_friendly", False),
                        "is_free_training": fmt.get("is_free_training", False),
                    },
                )
            )

    # 2) فحص المنصات العالمية الحية الـ 4 بالتوازي (فقط الإعلانات المنشورة والمطابقة فعليًا!)
    scored_ext: List[Tuple[int, Dict[str, Any]]] = []
    sources_checked = ["RULE BRIDGE (شركات مصر)"]
    if include_external:
        sources_checked.extend(["Remotive Live", "Jobicy Live", "Himalayas Live", "Arbeitnow Live"])
        raw_external: List[Dict[str, Any]] = []
        # نستخدم الكلمة المحورية (مثل frontend أو react أو python) بدل جملة طويلة حتى لا تفوّت Remotive وظائف "Front-End Engineer"
        remotive_q = primary_tag if len(primary_tag) >= 3 else primary_en
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futs = [
                pool.submit(_fetch_remotive, remotive_q),
                pool.submit(_fetch_jobicy, primary_tag),
                pool.submit(_fetch_himalayas),
                pool.submit(_fetch_arbeitnow),
            ]
            done_futs, _ = concurrent.futures.wait(futs, timeout=6.5)
            for fut in done_futs:
                try:
                    raw_external.extend(fut.result() or [])
                except Exception:
                    pass

        seen_urls = set()
        for item in raw_external:
            if remote_only and item.get("work_mode") != "remote":
                continue
            u = item.get("apply_url", "")
            if not u or u in seen_urls:
                continue
            ok, sc = _matches_keywords(
                item.get("title", ""),
                item.get("skills") or [],
                kws,
                q_clean,
            )
            if ok:
                seen_urls.add(u)
                scored_ext.append((sc, item))

    scored_local.sort(key=lambda pair: -pair[0])
    scored_ext.sort(key=lambda pair: -pair[0])

    local_jobs = [j for _, j in scored_local[:8]]
    ext_jobs = [j for _, j in scored_ext[:12]]
    combined = local_jobs + ext_jobs

    found_exact = len(combined) > 0
    no_msg = ""
    if not found_exact:
        no_msg = (
            f"لم نجد حاليًا إعلانًا نشطًا منشورًا يطابق «{q_clean}» على المنصات الموثّقة "
            "— لا نعرض روابط عشوائية غير حقيقية. هل تحب أن أبحث لك في أحد المجالات القريبة المطلوبة حاليًا؟"
        )

    return {
        "query": q_clean,
        "analysis": analysis,
        "found_exact": found_exact,
        "total_count": len(combined),
        "local_count": len(local_jobs),
        "external_count": len(ext_jobs),
        "sources_checked": sources_checked,
        "jobs": combined,
        "alternatives": analysis.get("alternatives") or [],
        "no_results_message": no_msg,
    }
