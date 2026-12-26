"""
محرك المسارات المهنية والوظائف والشركات الموظّفة في مصر (Smart Career Roadmap & Qualification Matching Engine).

يدعم 3 طرق احترافية للبحث عن الوظائف:
  1) البحث باسم الوظيفة (مع تصحيح الأخطاء الإملائية مثل "Full stak" والعامية مثل "فول ستاك").
  2) البحث بالمؤهلات والمهارات (اكتب مؤهلك الدراسي أو اللغات/المهارات اللي تعرفها -> يطلعلك أنسب
     الوظائف بنسبة توافق % وإيه اللي فاضلك تتعلمه عشان تشتغل).
  3) التصفح حسب التخصص / القطاع أو مستوى الخبرة (مناسب لحديثي التخرج).
"""

from __future__ import annotations

import json
import os
import re
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import quote_plus

import httpx

from .smart_search import normalize_ar

# ---------------------------------------------------------------------------
# خيارات المؤهلات الدراسية + المهارات السريعة + التصنيفات (للواجهة والموبايل)
# ---------------------------------------------------------------------------

EDUCATION_OPTIONS: List[Dict[str, str]] = [
    {"code": "", "label": "كل المؤهلات"},
    {"code": "cs_it", "label": "حاسبات ومعلومات / نظم معلومات"},
    {"code": "engineering", "label": "هندسة (اتصالات / كهرباء / حاسبات)"},
    {"code": "student_diploma", "label": "طالب ثانوي حاسبات / دبلوم فني / بدون شهادة جامعية"},
    {"code": "commerce_business", "label": "تجارة / إدارة أعمال / اقتصاد"},
    {"code": "science_math", "label": "علوم / رياضيات / إحصاء"},
    {"code": "any_degree", "label": "أي مؤهل عالٍ (تحويل مسار Career Shift)"},
]

EDUCATION_KEYWORDS: Dict[str, List[str]] = {
    "cs_it": ["حاسبات", "معلومات", "نظم معلومات", "برمجه", "كمبيوتر", "cs", "it", "bis", "computer science"],
    "engineering": ["هندسه", "اتصالات", "الكترونيات", "كهرباء", "ميكاترونكس", "engineering"],
    "student_diploma": ["طالب", "ثانوي", "دبلوم", "فني", "مدارس تكنولوجيا", "بدون خبره", "مبتدئ", "اورمان"],
    "commerce_business": ["تجاره", "محاسبه", "اداره اعمال", "اقتصاد", "بزنس", "تسويق", "commerce", "business"],
    "science_math": ["علوم", "رياضيات", "احصاء", "فيزياء", "math", "statistics"],
    "any_degree": ["اي مؤهل", "خريج", "كليه", "تحويل مسار", "career shift", "حديث التخرج"],
}

QUICK_SKILLS: List[Dict[str, str]] = [
    {"key": "html_css", "label": "HTML & CSS"},
    {"key": "javascript", "label": "JavaScript"},
    {"key": "typescript", "label": "TypeScript"},
    {"key": "react", "label": "React / Angular"},
    {"key": "python", "label": "Python"},
    {"key": "nodejs", "label": "Node.js"},
    {"key": "sql", "label": "SQL"},
    {"key": "flutter", "label": "Flutter / Dart"},
    {"key": "c_cpp", "label": "C / C++"},
    {"key": "excel_bi", "label": "Excel / Power BI"},
    {"key": "figma", "label": "Figma / UI Design"},
    {"key": "linux_net", "label": "Linux / Networking"},
    {"key": "docker_cloud", "label": "Docker / Cloud"},
    {"key": "testing", "label": "Testing / QA"},
    {"key": "marketing", "label": "Marketing / SEO"},
    {"key": "accounting", "label": "Accounting & Finance"},
    {"key": "erp_tax", "label": "Tax & ERP (Odoo/SAP)"},
    {"key": "graphic_design", "label": "Photoshop / Illustrator"},
    {"key": "hr_recruiting", "label": "HR & Recruitment"},
    {"key": "communication", "label": "Customer Support / Comm"},
    {"key": "crm_sales", "label": "CRM & Sales"},
]

# ---------------------------------------------------------------------------
# قاعدة بيانات الشركات الحقيقية في مصر بروابط التوظيف الرسمية
# ---------------------------------------------------------------------------

COMPANIES: Dict[str, Dict] = {
    "paymob": {
        "name": "Paymob (باي موب)",
        "sector": "التكنولوجيا المالية (Fintech)",
        "location": "القاهرة، مصر",
        "url": "https://paymob.com/en/egy/careers",
    },
    "vodafone_vois": {
        "name": "Vodafone Egypt / VOIS",
        "sector": "الاتصالات والحلول الرقمية",
        "location": "القرية الذكية / المعادي، القاهرة",
        "url": "https://careers.vodafone.com/egypt",
    },
    "fawry": {
        "name": "Fawry (فوري)",
        "sector": "المدفوعات الإلكترونية (Fintech)",
        "location": "القرية الذكية، الجيزة",
        "url": "https://www.fawry.com/careers/",
    },
    "instabug": {
        "name": "Luciq (Instabug سابقًا)",
        "sector": "تطوير أدوات تطبيقات الموبايل والـ SaaS",
        "location": "القاهرة، مصر",
        "url": "https://www.luciq.com/company/careers",
    },
    "valeo": {
        "name": "Valeo Egypt (فاليو مصر)",
        "sector": "الأنظمة المدمجة وبرمجيات السيارات والذكاء الاصطناعي",
        "location": "القرية الذكية، الجيزة",
        "url": "https://www.valeo.com/en/egypt/",
    },
    "orange": {
        "name": "Orange Egypt / Orange Business",
        "sector": "الاتصالات، السحابة، والأمن السيبراني",
        "location": "القرية الذكية / القاهرة",
        "url": "https://www.orange.eg/",
    },
    "microsoft": {
        "name": "Microsoft Egypt (مايكروسوفت مصر)",
        "sector": "السحابة، هندسة البرمجيات، والذكاء الاصطناعي",
        "location": "القرية الذكية، الجيزة",
        "url": "https://careers.microsoft.com/",
    },
    "ibm": {
        "name": "IBM Egypt",
        "sector": "السحابة الهجينة، البيانات، والذكاء الاصطناعي",
        "location": "القرية الذكية / القاهرة الجديدة",
        "url": "https://www.ibm.com/employment/",
    },
    "banquemisr": {
        "name": "بنك مصر (التحول الرقمي)",
        "sector": "القطاع المصرفي والخدمات الرقمية",
        "location": "القاهرة وجميع المحافظات",
        "url": "https://www.banquemisr.com",
    },
    "nbe": {
        "name": "البنك الأهلي المصري (قطاع التكنولوجيا)",
        "sector": "القطاع المصرفي وتكنولوجيا البنوك",
        "location": "القاهرة وجميع المحافظات",
        "url": "https://www.nbe.com.eg",
    },
}


def _company_list(ids: List[str]) -> List[Dict]:
    return [COMPANIES[cid] for cid in ids if cid in COMPANIES]


def _live_job_boards(search_term_en: str, search_term_ar: str) -> List[Dict]:
    return [
        {
            "name": "Wuzzuf Egypt",
            "label": f"وظائف {search_term_en} المفتوحة الآن على Wuzzuf",
            "url": f"https://wuzzuf.net/search/jobs/?q={quote_plus(search_term_en)}&a=hpb",
        },
        {
            "name": "LinkedIn Jobs Egypt",
            "label": f"وظائف {search_term_en} في مصر على LinkedIn",
            "url": f"https://www.linkedin.com/jobs/search/?keywords={quote_plus(search_term_en)}&location=Egypt",
        },
        {
            "name": "Forasna",
            "label": f"بحث عن «{search_term_ar}» على فرصنا",
            "url": f"https://forasna.com/وظائف-خالية?query={quote_plus(search_term_ar)}",
        },
    ]


# ---------------------------------------------------------------------------
# 12 مسار مهني متكامل (لغات + مهارات + مؤهلات مناسبة + خطوات التعلم + شركات مصر)
# ---------------------------------------------------------------------------

CAREER_PROFILES: List[Dict] = [
    {
        "id": "full_stack",
        "title": "مطور ويب متكامل (Full Stack Developer)",
        "title_en": "Full Stack Developer",
        "category": "تطوير الويب",
        "icon": "layers",
        "level": "مطلوب جدًا في السوق المصري",
        "entry_friendly": True,
        "summary": "يبني المواقع وتطبيقات الويب بالكامل: الواجهة الأمامية التي يراها المستخدم + الخلفية (API) وقواعد البيانات ونشر المشروع.",
        "education_tags": ["cs_it", "engineering", "student_diploma", "any_degree"],
        "qualifications_text": "حاسبات ومعلومات، هندسة، نظم معلومات، أو طالب حاسبات ومؤهلات أخرى بمشاريع عملية قوية.",
        "skill_tags": ["html_css", "javascript", "typescript", "react", "nodejs", "python", "sql", "docker_cloud"],
        "triggers": [
            "full stack", "fullstack", "full-stack", "full stak", "ful stack", "fullstak",
            "فول ستاك", "فل ستاك", "فولستاك", "مطور ويب متكامل", "مبرمج ويب", "تطوير ويب", "ويب",
        ],
        "languages": [
            {"key": "html_css", "name": "HTML5 & CSS3", "detail": "هيكلة الصفحات، Flexbox/Grid، والتصميم المتجاوب للموبايل"},
            {"key": "javascript", "name": "JavaScript (ES6+)", "detail": "اللغة الأساسية للويب (DOM، Async/Await، Fetch API)"},
            {"key": "typescript", "name": "TypeScript", "detail": "كتابة جافاسكريبت بأنواع ثابتة — مطلوبة في أغلب الشركات"},
            {"key": "sql", "name": "SQL (PostgreSQL / MySQL)", "detail": "تصميم الجداول، العلاقات، والاستعلامات السريعة"},
            {"key": "backend_lang", "name": "Node.js أو Python أو C#", "detail": "اختر لغة واحدة للخلفية (Node.js/Express أو Python/FastAPI أو ASP.NET)"},
        ],
        "frameworks_tools": [
            "React / Next.js (أو Angular)",
            "Node.js + Express / NestJS (أو Python FastAPI / Django)",
            "PostgreSQL / MongoDB",
            "Git & GitHub",
            "REST APIs & JWT Authentication",
            "Docker & أساسيات Linux / Cloud",
        ],
        "roadmap": [
            {"step": 1, "title": "الأساسيات والواجهة الثابتة (6 أسابيع)", "detail": "تعلّم HTML5، CSS3، JavaScript، وGit — وابنِ 3 صفحات متجاوبة."},
            {"step": 2, "title": "الواجهة التفاعلية Frontend (8 أسابيع)", "detail": "تعلّم React + TypeScript + إدارة الحالة والربط مع APIs."},
            {"step": 3, "title": "الخلفية وقواعد البيانات Backend (8 أسابيع)", "detail": "تعلّم Node.js (أو Python FastAPI) + PostgreSQL + تسجيل الدخول والصلاحيات."},
            {"step": 4, "title": "النشر ومشاريع Portfolio (4 أسابيع)", "detail": "استخدم Docker وانشر مشروعين حقيقيين على الإنترنت + جهّز GitHub وCV."},
        ],
        "resources": [
            {"name": "Roadmap.sh — Full Stack", "url": "https://roadmap.sh/full-stack"},
            {"name": "MDN Web Docs", "url": "https://developer.mozilla.org"},
            {"name": "freeCodeCamp (مجاني بالكامل)", "url": "https://www.freecodecamp.org"},
        ],
        "company_ids": ["paymob", "vodafone_vois", "fawry", "instabug", "orange", "ibm", "microsoft"],
    },
    {
        "id": "frontend",
        "title": "مطور واجهات أمامية (Frontend Developer)",
        "title_en": "Frontend Developer",
        "category": "تطوير الويب",
        "icon": "layout",
        "level": "مطلوب جدًا — ممتاز للبداية",
        "entry_friendly": True,
        "summary": "مسؤول عن تصميم وبرمجة الواجهة التي يتفاعل معها المستخدم بسرعة وسلاسة على الكمبيوتر والموبايل.",
        "education_tags": ["cs_it", "student_diploma", "any_degree", "engineering"],
        "qualifications_text": "مناسب جدًا لطلاب حاسبات، حديثي التخرج، أو تحويل المسار بمشاريع واجهات قوية.",
        "skill_tags": ["html_css", "javascript", "typescript", "react", "figma"],
        "triggers": [
            "frontend", "front end", "front-end", "frntend", "react developer", "angular", "vue",
            "فرونت اند", "فرونت", "واجهات اماميه", "مطور واجهات", "رياكت", "انجولار",
        ],
        "languages": [
            {"key": "html_css", "name": "HTML5 & CSS3 (Tailwind / Sass)", "detail": "تخطيط الصفحات، التحريك، ودعم RTL/LTR"},
            {"key": "javascript", "name": "JavaScript (ES6+)", "detail": "أساس كل تفاعل في المتصفح وإدارة البيانات"},
            {"key": "typescript", "name": "TypeScript", "detail": "تنظيم المشاريع الكبيرة وتقليل الأخطاء"},
        ],
        "frameworks_tools": [
            "React.js + Next.js (الأكثر طلبًا في مصر)",
            "Angular (مطلوب بشدة في البنوك والشركات الكبرى)",
            "Tailwind CSS",
            "Redux Toolkit / React Query",
            "Git & GitHub + Figma للتعامل مع المصممين",
        ],
        "roadmap": [
            {"step": 1, "title": "إتقان HTML وCSS وResponsive (4 أسابيع)", "detail": "Flexbox، Grid، وCSS Variables."},
            {"step": 2, "title": "إتقان JavaScript والـ APIs (6 أسابيع)", "detail": "DOM، Promises، Fetch، وES6 Modules."},
            {"step": 3, "title": "React + TypeScript + Next.js (8 أسابيع)", "detail": "بناء لوحات تحكم ومتاجر كاملة متصلة بـ Backend."},
            {"step": 4, "title": "الأداء والاختبارات والـ Portfolio (4 أسابيع)", "detail": "تحسين السرعة، SEO، ونشر 3 مشاريع قوية."},
        ],
        "resources": [
            {"name": "Roadmap.sh — Frontend", "url": "https://roadmap.sh/frontend"},
            {"name": "React Official Docs", "url": "https://react.dev"},
            {"name": "MDN Web Docs", "url": "https://developer.mozilla.org"},
        ],
        "company_ids": ["vodafone_vois", "paymob", "fawry", "instabug", "orange", "banquemisr"],
    },
    {
        "id": "backend",
        "title": "مطور خلفية وسيرفرات (Backend Developer)",
        "title_en": "Backend Developer",
        "category": "تطوير الويب",
        "icon": "server",
        "level": "مطلوب جدًا",
        "entry_friendly": True,
        "summary": "يبني الـ APIs، منطق العمل، قواعد البيانات، الحماية، ويجعل النظام يتحمل آلاف المستخدمين بكفاءة.",
        "education_tags": ["cs_it", "engineering", "science_math", "student_diploma"],
        "qualifications_text": "حاسبات ومعلومات، هندسة حاسبات/اتصالات، علوم، أو مبرمج يتقن منطق قواعد البيانات وAPIs.",
        "skill_tags": ["python", "nodejs", "sql", "docker_cloud", "linux_net", "javascript"],
        "triggers": [
            "backend", "back end", "back-end", "bakend", "nodejs", "node.js", "django", "fastapi", "dotnet", "spring",
            "باك اند", "باك", "خلفيه", "سيرفر", "مطور باك", "دوت نت", "بايثون ويب",
        ],
        "languages": [
            {"key": "main_lang", "name": "Python أو Node.js (JS/TS) أو C# أو Java", "detail": "اختر لغة واحدة وأتقنها (C#/.NET وNode.js وPython الأكثر طلبًا في مصر)"},
            {"key": "sql", "name": "SQL (PostgreSQL / SQL Server)", "detail": "تصميم قواعد البيانات، الفهارس Indexes، والتحسين"},
            {"key": "bash", "name": "أساسيات Linux & Shell", "detail": "التعامل مع السيرفرات والعمليات"},
        ],
        "frameworks_tools": [
            "Python (FastAPI / Django) أو Node.js (NestJS / Express) أو .NET Core",
            "PostgreSQL + Redis (Caching)",
            "REST APIs & GraphQL",
            "JWT / OAuth2 Security",
            "Docker, Git & Unit Testing",
        ],
        "roadmap": [
            {"step": 1, "title": "لغة البرمجة + هياكل البيانات (6 أسابيع)", "detail": "OOP، Clean Code، وأساسيات الشبكات وHTTP."},
            {"step": 2, "title": "قواعد البيانات SQL (4 أسابيع)", "detail": "العلاقات، Transactions، وSQLAlchemy أو Prisma."},
            {"step": 3, "title": "بناء REST APIs آمنة (6 أسابيع)", "detail": "التحقق من المدخلات، المصادقة JWT، والصلاحيات."},
            {"step": 4, "title": "Caching & Docker & Deployment (4 أسابيع)", "detail": "Redis، Docker، اختبارات آلية، ونشر سحابي."},
        ],
        "resources": [
            {"name": "Roadmap.sh — Backend", "url": "https://roadmap.sh/backend"},
            {"name": "FastAPI Documentation", "url": "https://fastapi.tiangolo.com"},
            {"name": "Microsoft .NET Learn", "url": "https://learn.microsoft.com/dotnet"},
        ],
        "company_ids": ["paymob", "fawry", "vodafone_vois", "instabug", "microsoft", "ibm", "nbe"],
    },
    {
        "id": "mobile_flutter",
        "title": "مطور تطبيقات موبايل (Flutter / Android / iOS)",
        "title_en": "Flutter Mobile Developer",
        "category": "تطبيقات الموبايل",
        "icon": "smartphone",
        "level": "مطلوب بشدة في مصر والخليج",
        "entry_friendly": True,
        "summary": "يبني تطبيقات الهواتف الذكية لأندرويد وآيفون (خاصة بـ Flutter أو Kotlin/Swift) ويربطها بالـ APIs والإشعارات.",
        "education_tags": ["cs_it", "engineering", "student_diploma", "any_degree"],
        "qualifications_text": "حاسبات ومعلومات، طلاب التكنولوجيا التطبيقية، هندسة، أو أي تخصص بتطبيقات منشورة على المتجر.",
        "skill_tags": ["flutter", "sql", "javascript", "figma"],
        "triggers": [
            "flutter", "fluter", "mobile", "android", "ios", "kotlin", "swift", "dart", "react native",
            "فلاتر", "موبايل", "تطبيقات", "اندرويد", "ايفون", "برمجه تطبيقات", "تطبيقات موبايل",
        ],
        "languages": [
            {"key": "dart", "name": "Dart (لتطبيقات Flutter)", "detail": "لغة سريعة لبناء أندرويد وآيفون من كود واحد"},
            {"key": "kotlin_swift", "name": "Kotlin (Android) أو Swift (iOS)", "detail": "للعمل في التطبيقات الأصلية Native أو فهم منصة الهاتف"},
            {"key": "sql_local", "name": "SQLite / Local Storage", "detail": "حفظ البيانات للعمل أوفلاين على الموبايل"},
        ],
        "frameworks_tools": [
            "Flutter SDK & Material 3",
            "State Management (Bloc / Cubit / Riverpod)",
            "REST APIs (Dio / http) & JSON",
            "Firebase (Auth, Firestore, Push Notifications)",
            "Clean Architecture & Google Play / App Store Publishing",
        ],
        "roadmap": [
            {"step": 1, "title": "أساسيات Dart وOOP (3 أسابيع)", "detail": "المتغيرات، الكلاسات، Null Safety، وAsync/Future."},
            {"step": 2, "title": "واجهات Flutter المتجاوبة (5 أسابيع)", "detail": "Widgets، Navigation، دعم العربي RTL، والتصميم النظيف."},
            {"step": 3, "title": "State Management + APIs + Offline (6 أسابيع)", "detail": "Bloc/Cubit، ربط API، والتخزين المحلي."},
            {"step": 4, "title": "Firebase + النشر على Google Play (4 أسابيع)", "detail": "الإشعارات، الخرائط، الاختبارات، وبناء APK/AAB."},
        ],
        "resources": [
            {"name": "Flutter Official Docs", "url": "https://docs.flutter.dev"},
            {"name": "Roadmap.sh — Flutter", "url": "https://roadmap.sh/flutter"},
            {"name": "Dart Language Tour", "url": "https://dart.dev/language"},
        ],
        "company_ids": ["instabug", "paymob", "fawry", "vodafone_vois", "banquemisr", "orange"],
    },
    {
        "id": "ai_ml",
        "title": "مهندس ذكاء اصطناعي وتعلم آلي (AI / ML Engineer)",
        "title_en": "AI & Machine Learning Engineer",
        "category": "الذكاء الاصطناعي والبيانات",
        "icon": "cpu",
        "level": "الأسرع نموًا عالميًا",
        "entry_friendly": False,
        "summary": "يبني نماذج الذكاء الاصطناعي، الرؤية الحاسوبية، معالجة اللغة العربية (NLP)، وتطبيقات الـ LLMs الذكية.",
        "education_tags": ["cs_it", "engineering", "science_math"],
        "qualifications_text": "حاسبات ومعلومات، هندسة حاسبات/اتصالات، أو علوم رياضيات وإحصاء بأساس قوي في Python.",
        "skill_tags": ["python", "sql", "excel_bi", "docker_cloud"],
        "triggers": [
            "ai", "artificial intelligence", "machine learning", "ml", "deep learning", "llm", "nlp",
            "ذكاء اصطناعي", "تعلم الي", "تعلّم آلي", "ديب ليرننج", "ماشين ليرننج",
        ],
        "languages": [
            {"key": "python", "name": "Python (أساسية جدًا)", "detail": "اللغة رقم 1 في الذكاء الاصطناعي والبيانات"},
            {"key": "sql", "name": "SQL", "detail": "سحب وتجهيز بيانات التدريب من قواعد البيانات"},
            {"key": "math", "name": "الرياضيات والإحصاء", "detail": "الجبر الخطي، الاحتمالات، والتفاضل الأساسي"},
        ],
        "frameworks_tools": [
            "NumPy, Pandas, Scikit-Learn",
            "PyTorch أو TensorFlow",
            "Hugging Face & LLMs / RAG",
            "OpenCV (للرؤية الحاسوبية)",
            "FastAPI & Docker لنشر النماذج كـ API",
        ],
        "roadmap": [
            {"step": 1, "title": "Python + الرياضيات التطبيقية (6 أسابيع)", "detail": "Python، NumPy، Pandas، والإحصاء الأساسي."},
            {"step": 2, "title": "تعلم الآلة Machine Learning (8 أسابيع)", "detail": "Scikit-Learn، التصنيف، التنبؤ، وتقييم النماذج."},
            {"step": 3, "title": "التعلم العميق Deep Learning (8 أسابيع)", "detail": "PyTorch، الشبكات العصبية، NLP أو Computer Vision."},
            {"step": 4, "title": "تطبيقات LLMs وMLOps (6 أسابيع)", "detail": "بناء أنظمة RAG ونشر النماذج في تطبيق حقيقي."},
        ],
        "resources": [
            {"name": "Roadmap.sh — AI & Data Scientist", "url": "https://roadmap.sh/ai-data-scientist"},
            {"name": "Kaggle Learn (مجاني)", "url": "https://www.kaggle.com/learn"},
            {"name": "Fast.ai", "url": "https://www.fast.ai"},
        ],
        "company_ids": ["microsoft", "ibm", "valeo", "vodafone_vois", "instabug", "paymob"],
    },
    {
        "id": "data_analyst",
        "title": "محلل بيانات (Data Analyst / BI)",
        "title_en": "Data Analyst",
        "category": "الذكاء الاصطناعي والبيانات",
        "icon": "bar-chart",
        "level": "مطلوب في البنوك والشركات الكبرى",
        "entry_friendly": True,
        "summary": "يحلل بيانات الشركات والمبيعات والعملاء ويحولها للوحات تقارير (Dashboards) تساعد الإدارة على اتخاذ القرار.",
        "education_tags": ["commerce_business", "cs_it", "science_math", "engineering", "any_degree"],
        "qualifications_text": "ممتاز لخريجي تجارة وإدارة أعمال، نظم معلومات BIS، حاسبات، علوم إحصاء، أو تحويل المسار.",
        "skill_tags": ["excel_bi", "sql", "python"],
        "triggers": [
            "data analyst", "data analysis", "data science", "data scientist", "power bi", "tableau", "excel",
            "تحليل بيانات", "محلل بيانات", "داتا", "داتا انالست", "علم بيانات", "علوم بيانات", "باور بي اي",
        ],
        "languages": [
            {"key": "sql", "name": "SQL (مهمة جدًا)", "detail": "استخراج وتجميع البيانات من قواعد البيانات"},
            {"key": "python", "name": "Python (Pandas / Matplotlib)", "detail": "تنظيف وتحليل البيانات الكبيرة آليًا"},
            {"key": "excel", "name": "Excel المتقدم (Power Query / DAX)", "detail": "أساسي في البنوك والشركات المصرية"},
        ],
        "frameworks_tools": [
            "Microsoft Power BI (الأكثر طلبًا في مصر)",
            "Tableau",
            "Python (Pandas, NumPy, Seaborn)",
            "الإحصاء التطبيقي وكتابة تقارير الأعمال",
        ],
        "roadmap": [
            {"step": 1, "title": "Excel المتقدم والإحصاء (4 أسابيع)", "detail": "Pivot Tables، Power Query، ومؤشرات الأداء KPIs."},
            {"step": 2, "title": "إتقان SQL (4 أسابيع)", "detail": "JOINs، Window Functions، وتنظيف البيانات."},
            {"step": 3, "title": "Power BI ولوحات البيانات (5 أسابيع)", "detail": "DAX، Data Modeling، وتصميم Dashboards احترافية."},
            {"step": 4, "title": "Python للتحليل + مشاريع حقيقية (5 أسابيع)", "detail": "Pandas + نشر 4 مشاريع تحليل على GitHub/NovyPro."},
        ],
        "resources": [
            {"name": "Roadmap.sh — Data Analyst", "url": "https://roadmap.sh/data-analyst"},
            {"name": "Kaggle Learn", "url": "https://www.kaggle.com/learn"},
            {"name": "Microsoft Learn — Power BI", "url": "https://learn.microsoft.com/power-bi"},
        ],
        "company_ids": ["vodafone_vois", "paymob", "fawry", "banquemisr", "nbe", "orange", "ibm"],
    },
    {
        "id": "cybersecurity",
        "title": "مهندس أمن سيبراني (Cybersecurity Engineer)",
        "title_en": "Cybersecurity Engineer",
        "category": "الأمن السيبراني والسحابة",
        "icon": "shield",
        "level": "مرتبات عالية وطلب قوي في البنوك والاتصالات",
        "entry_friendly": False,
        "summary": "يحمي الأنظمة والشبكات وتطبيقات الويب من الاختراق، ويكتشف الثغرات (SOC / Penetration Testing).",
        "education_tags": ["cs_it", "engineering", "student_diploma"],
        "qualifications_text": "حاسبات ومعلومات، هندسة اتصالات وشبكات، أو تخصص تكنولوجي مع فهم قوي للشبكات وLinux.",
        "skill_tags": ["linux_net", "python", "sql", "javascript"],
        "triggers": [
            "cyber", "cybersecurity", "cyber security", "security", "pentest", "soc", "ethical hacker",
            "امن سيبراني", "أمن سيبراني", "امن معلومات", "هكر اخلاقي", "اختبار اختراق", "حمايه شبكات",
        ],
        "languages": [
            {"key": "python", "name": "Python", "detail": "كتابة أدوات الفحص والأتمتة وتحليل السجلات"},
            {"key": "bash_ps", "name": "Bash & PowerShell", "detail": "إدارة أنظمة Linux وWindows والتحقيق الأمني"},
            {"key": "sql_web", "name": "أساسيات SQL & JavaScript", "detail": "لفهم ثغرات الويب (OWASP Top 10 مثل SQLi وXSS)"},
        ],
        "frameworks_tools": [
            "Networking (TCP/IP, DNS, HTTP — مستوى Network+/CCNA)",
            "Linux Administration (Kali / Ubuntu)",
            "OWASP Top 10 & Burp Suite",
            "SIEM & SOC Monitoring (Splunk / Wazuh)",
            "شهادات معترف بها: CompTIA Security+, eJPT",
        ],
        "roadmap": [
            {"step": 1, "title": "الشبكات وأنظمة التشغيل (6 أسابيع)", "detail": "TCP/IP، Subnetting، Linux، وWindows Internals."},
            {"step": 2, "title": "أساسيات الأمن السيبراني (6 أسابيع)", "detail": "التشفير، الجدران النارية، ومنهج Security+."},
            {"step": 3, "title": "تخصص: SOC أو Web Pentesting (8 أسابيع)", "detail": "تدريب عملي قانوني على منصات TryHackMe وPortSwigger."},
            {"step": 4, "title": "البرمجة الأمنية والشهادات (6 أسابيع)", "detail": "Python للأتمتة + التحضير لشهادة دولية."},
        ],
        "resources": [
            {"name": "Roadmap.sh — Cyber Security", "url": "https://roadmap.sh/cyber-security"},
            {"name": "PortSwigger Web Security Academy (مجاني)", "url": "https://portswigger.net/web-security"},
            {"name": "TryHackMe", "url": "https://tryhackme.com"},
        ],
        "company_ids": ["orange", "vodafone_vois", "nbe", "banquemisr", "fawry", "ibm", "microsoft"],
    },
    {
        "id": "ui_ux",
        "title": "مصمم تجربة وواجهات المستخدم (UI/UX Designer)",
        "title_en": "UI/UX Designer",
        "category": "التصميم والأعمال",
        "icon": "palette",
        "level": "مطلوب في كل شركات التطبيقات والويب",
        "entry_friendly": True,
        "summary": "يصمم رحلة المستخدم السهلة وشكل التطبيقات والمواقع (Wireframes & Prototypes) قبل أن يكتب المبرمجون الكود.",
        "education_tags": ["any_degree", "student_diploma", "cs_it", "commerce_business"],
        "qualifications_text": "متاح لجميع المؤهلات (فنون تطبيقية، حاسبات، تجارة، أو طلاب ثانوي) ويعتمد بالأساس على معرض أعمال Behance.",
        "skill_tags": ["figma", "html_css"],
        "triggers": [
            "ui", "ux", "ui/ux", "ui ux", "product designer", "figma",
            "تصميم واجهات", "تجربه مستخدم", "يو اي", "يو اكس", "فيجما", "مصمم تطبيقات",
        ],
        "languages": [
            {"key": "ux_research", "name": "بحث المستخدم (UX Research)", "detail": "فهم احتياج المستخدم، User Flows، وWireframing"},
            {"key": "ui_design", "name": "أساسيات التصميم المرئي (UI)", "detail": "الألوان، التباين، الخطوط، والتسلسل البصري"},
            {"key": "html_css_basic", "name": "فهم أساسيات HTML/CSS (ميزة إضافية)", "detail": "لتسهيل التواصل وتسليم التصميم للمبرمجين"},
        ],
        "frameworks_tools": [
            "Figma (الأداة الأساسية عالميًا)",
            "Design Systems & Auto Layout",
            "Interactive Prototyping & Usability Testing",
            "معرض أعمال Behance / Dribbble (Case Studies)",
        ],
        "roadmap": [
            {"step": 1, "title": "مبادئ UX ورحلة المستخدم (4 أسابيع)", "detail": "Personas، User Flows، وWireframes."},
            {"step": 2, "title": "إتقان Figma وUI Design (6 أسابيع)", "detail": "Auto Layout، Components، وتصميم الموبايل والويب."},
            {"step": 3, "title": "Design Systems واختبار الاستخدام (4 أسابيع)", "detail": "بناء مكتبة عناصر متناسقة ودعم العربي RTL."},
            {"step": 4, "title": "بناء 3 Case Studies على Behance (4 أسابيع)", "detail": "عرض المشكلة والحل والنتيجة بطريقة احترافية."},
        ],
        "resources": [
            {"name": "Roadmap.sh — UX Design", "url": "https://roadmap.sh/ux-design"},
            {"name": "Figma Learn (مجاني)", "url": "https://help.figma.com"},
            {"name": "Google UX Design Guide", "url": "https://m3.material.io"},
        ],
        "company_ids": ["instabug", "paymob", "vodafone_vois", "fawry", "orange", "banquemisr"],
    },
    {
        "id": "devops_cloud",
        "title": "مهندس DevOps والحوسبة السحابية (DevOps / Cloud)",
        "title_en": "DevOps & Cloud Engineer",
        "category": "الأمن السيبراني والسحابة",
        "icon": "cloud",
        "level": "طلب قوي ومرتبات مميزة",
        "entry_friendly": False,
        "summary": "يربط بين التطوير والتشغيل: يؤتمت البناء والاختبار والنشر (CI/CD) ويدير السيرفرات السحابية بكفاءة.",
        "education_tags": ["cs_it", "engineering"],
        "qualifications_text": "حاسبات ومعلومات أو هندسة (اتصالات/حاسبات) مع خبرة عملية في Linux وDocker والسحابة.",
        "skill_tags": ["linux_net", "docker_cloud", "python"],
        "triggers": [
            "devops", "dev ops", "cloud", "aws", "azure", "gcp", "docker", "kubernetes", "sre",
            "ديف اوبس", "سحابه", "حوسبه سحابيه", "كلاود", "سيرفرات",
        ],
        "languages": [
            {"key": "bash", "name": "Bash / Shell Scripting", "detail": "أتمتة مهام لينكس والسيرفرات"},
            {"key": "python_go", "name": "Python أو Go", "detail": "بناء أدوات الأتمتة وربط خدمات السحابة"},
            {"key": "yaml_hcl", "name": "YAML & Terraform (IaC)", "detail": "تعريف البنية التحتية وخطوط CI/CD ككود"},
        ],
        "frameworks_tools": [
            "Linux & Networking",
            "Docker & Kubernetes",
            "GitHub Actions / GitLab CI / Jenkins",
            "AWS أو Microsoft Azure أو Google Cloud",
            "Prometheus & Grafana للمراقبة",
        ],
        "roadmap": [
            {"step": 1, "title": "Linux والشبكات وGit (5 أسابيع)", "detail": "إدارة السيرفرات، SSH، Nginx، وDNS."},
            {"step": 2, "title": "Docker والحاويات (4 أسابيع)", "detail": "Dockerfiles، Docker Compose، وتأمين الصور."},
            {"step": 3, "title": "CI/CD وواحدة من السحابات (6 أسابيع)", "detail": "GitHub Actions + AWS أو Azure."},
            {"step": 4, "title": "Kubernetes وTerraform والمراقبة (6 أسابيع)", "detail": "نشر أنظمة عالية التوافر ومراقبتها."},
        ],
        "resources": [
            {"name": "Roadmap.sh — DevOps", "url": "https://roadmap.sh/devops"},
            {"name": "Docker Official Docs", "url": "https://docs.docker.com"},
            {"name": "Kubernetes Basics", "url": "https://kubernetes.io/docs/tutorials"},
        ],
        "company_ids": ["vodafone_vois", "paymob", "orange", "microsoft", "ibm", "fawry", "instabug"],
    },
    {
        "id": "embedded",
        "title": "مهندس أنظمة مدمجة (Embedded Systems Engineer)",
        "title_en": "Embedded Systems Engineer",
        "category": "الأنظمة المدمجة والاختبار",
        "icon": "chip",
        "level": "مصر مركز عالمي قوي في برمجيات السيارات",
        "entry_friendly": False,
        "summary": "يبرمج المتحكمات الدقيقة (Microcontrollers) وأنظمة السيارات والأجهزة الذكية بلغة C وC++.",
        "education_tags": ["engineering", "cs_it"],
        "qualifications_text": "هندسة كهرباء، اتصالات وإلكترونيات، ميكاترونكس، أو حاسبات ومعلومات بإتقان لغة C.",
        "skill_tags": ["c_cpp", "python", "linux_net"],
        "triggers": [
            "embedded", "embeded", "automotive", "autosar", "microcontroller", "arduino", "stm32", "firmware",
            "انظمه مدمجه", "امبيدد", "امبدد", "ميكروكنترولر", "فاليو", "سيارات",
        ],
        "languages": [
            {"key": "c_lang", "name": "Embedded C (الأساس الأول)", "detail": "Pointers، Memory، Bit Manipulation، وHardware Registers"},
            {"key": "cpp", "name": "C++", "detail": "لأنظمة السيارات الحديثة والـ Embedded Linux"},
            {"key": "python_test", "name": "Python (للاختبار والأتمتة)", "detail": "كتابة سكريبتات اختبار الهاردوير"},
        ],
        "frameworks_tools": [
            "ARM Cortex-M / AVR / STM32",
            "Communication Protocols (UART, SPI, I2C, CAN, LIN)",
            "RTOS (FreeRTOS)",
            "AUTOSAR (مطلوب جدًا في Valeo وشركات السيارات)",
            "Git & Debugging Tools",
        ],
        "roadmap": [
            {"step": 1, "title": "إتقان لغة C وهياكل البيانات (6 أسابيع)", "detail": "Pointers، Structs، Memory Layout."},
            {"step": 2, "title": "برمجة المتحكمات والبروتوكولات (8 أسابيع)", "detail": "GPIO، Timers، Interrupts، UART، SPI، I2C."},
            {"step": 3, "title": "RTOS وCAN Bus وARM (8 أسابيع)", "detail": "FreeRTOS وبناء مشاريع تحكم حقيقية."},
            {"step": 4, "title": "AUTOSAR / Embedded Linux (6 أسابيع)", "detail": "التأهيل لمقابلات شركات السيارات الكبرى في مصر."},
        ],
        "resources": [
            {"name": "FreeRTOS Official Docs", "url": "https://www.freertos.org"},
            {"name": "ARM Developer Learn", "url": "https://developer.arm.com"},
        ],
        "company_ids": ["valeo", "vodafone_vois", "orange", "ibm"],
    },
    {
        "id": "qa_testing",
        "title": "مهندس اختبار وجودة برمجيات (QA / Software Tester)",
        "title_en": "Software Testing & QA Engineer",
        "category": "الأنظمة المدمجة والاختبار",
        "icon": "check-circle",
        "level": "بوابة ممتازة لدخول سوق البرمجة",
        "entry_friendly": True,
        "summary": "يتأكد أن التطبيقات والمواقع تعمل بدون أخطاء قبل وصولها للمستخدمين (اختبار يدوي + اختبار آلي Automation).",
        "education_tags": ["cs_it", "engineering", "commerce_business", "any_degree", "student_diploma"],
        "qualifications_text": "ممتاز لحاسبات، هندسة، أو تحويل المسار (Career Shift) — يعتمد على دقة الملاحظة ومنهج ISTQB.",
        "skill_tags": ["testing", "sql", "python", "javascript"],
        "triggers": [
            "qa", "testing", "tester", "software testing", "selenium", "playwright", "istqb", "quality assurance",
            "تيستنج", "تستر", "اختبار برمجيات", "جوده برمجيات", "ضمان الجوده",
        ],
        "languages": [
            {"key": "java_js_py", "name": "Java أو Python أو JavaScript", "detail": "لغة واحدة لكتابة الاختبارات الآلية (Automation)"},
            {"key": "sql", "name": "SQL", "detail": "التحقق من صحة البيانات داخل قاعدة البيانات"},
        ],
        "frameworks_tools": [
            "ISTQB Foundation Level (منهج أساسي جدًا في مصر)",
            "Postman & API Testing",
            "Selenium / Playwright / Cypress (Web Automation)",
            "Appium (Mobile Testing) & Jira",
        ],
        "roadmap": [
            {"step": 1, "title": "أساسيات الاختبار اليدوي ISTQB (4 أسابيع)", "detail": "كتابة Test Cases وBug Reports احترافية."},
            {"step": 2, "title": "اختبار الـ APIs بـ Postman وSQL (4 أسابيع)", "detail": "فحص نقاط الـ API والأخطاء والبيانات."},
            {"step": 3, "title": "الاختبار الآلي Automation (6 أسابيع)", "detail": "Playwright أو Selenium مع Python/Java/JS."},
            {"step": 4, "title": "الأداء والربط مع CI/CD (4 أسابيع)", "detail": "JMeter وGitHub Actions + مشروع اختبار كامل."},
        ],
        "resources": [
            {"name": "Roadmap.sh — QA Engineer", "url": "https://roadmap.sh/qa"},
            {"name": "ISTQB Official Syllabus", "url": "https://www.istqb.org"},
            {"name": "Playwright Docs", "url": "https://playwright.dev"},
        ],
        "company_ids": ["vodafone_vois", "paymob", "fawry", "instabug", "valeo", "orange", "banquemisr"],
    },
    {
        "id": "digital_marketing",
        "title": "أخصائي تسويق رقمي (Digital Marketing Specialist)",
        "title_en": "Digital Marketing Specialist",
        "category": "التصميم والأعمال",
        "icon": "megaphone",
        "level": "مطلوب في كل الشركات والعمل الحر",
        "entry_friendly": True,
        "summary": "يدير الحملات الإعلانية، محركات البحث (SEO)، السوشيال ميديا، ويقيس العائد على الإعلانات لجذب العملاء.",
        "education_tags": ["commerce_business", "any_degree", "student_diploma"],
        "qualifications_text": "مناسب جدًا لخريجي تجارة وإدارة أعمال وإعلام وأي مؤهل — ولا يشترط برمجة.",
        "skill_tags": ["marketing", "excel_bi"],
        "triggers": [
            "marketing", "digital marketing", "seo", "media buyer", "social media", "google ads", "meta ads",
            "تسويق", "تسويق الكتروني", "تسويق رقمي", "ميديا باير", "سوشيال ميديا", "اعلانات مموله",
        ],
        "languages": [
            {"key": "copywriting", "name": "كتابة المحتوى التسويقي (Copywriting)", "detail": "صياغة رسائل إعلانية مقنعة بالعربي والإنجليزي"},
            {"key": "analytics", "name": "تحليل أرقام الحملات (Marketing Analytics)", "detail": "حساب ROAS، CAC، ومعدل التحويل"},
        ],
        "frameworks_tools": [
            "Meta Ads Manager (Facebook & Instagram)",
            "Google Ads & Google Analytics 4 (GA4)",
            "SEO & Search Console",
            "Excel / Looker Studio لتقارير الحملات",
        ],
        "roadmap": [
            {"step": 1, "title": "أساسيات التسويق والجمهور المستهدف (3 أسابيع)", "detail": "Marketing Funnel وكتابة المحتوى."},
            {"step": 2, "title": "إعلانات Meta وGoogle Ads (5 أسابيع)", "detail": "إعداد الحملات والاستهداف واختبار الإعلانات."},
            {"step": 3, "title": "التحليل وGA4 وSEO (4 أسابيع)", "detail": "قراءة الأرقام وتحسين الأداء وتخفيض تكلفة العميل."},
            {"step": 4, "title": "تطبيق عملي وحالات دراسة (4 أسابيع)", "detail": "إدارة حملة تجريبية وبناء Portfolio بالأرقام."},
        ],
        "resources": [
            {"name": "Google Skillshop (مجاني)", "url": "https://skillshop.withgoogle.com"},
            {"name": "Meta Blueprint", "url": "https://www.facebook.com/business/learn"},
        ],
        "company_ids": ["paymob", "fawry", "vodafone_vois", "orange", "banquemisr"],
    },
    {
        "id": "accounting_finance",
        "title": "محاسب مالي ومراجع حسابات (Accounting & Financial Analysis)",
        "title_en": "Financial Accountant",
        "category": "المحاسبة والمالية",
        "icon": "calculator",
        "level": "مطلوب باستمرار في كل الشركات والبنوك",
        "entry_friendly": True,
        "summary": "يدير القيود اليومية، إعداد القوائم المالية والميزانيات، الإقرارات الضريبية والفاتورة الإلكترونية، والتحليل المالي على Excel وبرامج ERP.",
        "education_tags": ["commerce_business", "any_degree", "student_diploma"],
        "qualifications_text": "مثالي لخريجي وطلاب كلية التجارة وإدارة الأعمال ونظم المعلومات BIS.",
        "skill_tags": ["accounting", "excel_bi", "erp_tax"],
        "triggers": [
            "accountant", "accounting", "finance", "financial", "audit", "auditor", "tax", "erp", "odoo", "sap",
            "محاسب", "محاسبه", "محاسبة", "محاسب مالي", "مراجع حسابات", "مراجعه", "ضرائب", "قيود يوميه", "ميزانيه", "ماليه",
        ],
        "languages": [
            {"key": "accounting", "name": "مبادئ المحاسبة المالية والقوائم (EAS / IFRS)", "detail": "القيود المزدوجة، ميزان المراجعة، قائمة الدخل، والمركز المالي"},
            {"key": "excel_bi", "name": "Excel المحاسبي المتقدم", "detail": "دوال XLOOKUP وSUMIFS وPivot Tables وتصميم التقارير المالية"},
            {"key": "erp_tax", "name": "الضرائب المصرية والفاتورة الإلكترونية وبرامج ERP", "detail": "ضريبة القيمة المضافة، كسب العمل، وبرامج Odoo / SAP / QuickBooks"},
        ],
        "frameworks_tools": [
            "Microsoft Excel (Advanced Financial Modeling)",
            "برامج المحاسبة والـ ERP (Odoo / SAP / QuickBooks)",
            "منظومة الضرائب والفاتورة الإلكترونية المصرية (ETA)",
            "المعايير المحاسبية المصرية والدولية (EAS / IFRS)",
        ],
        "roadmap": [
            {"step": 1, "title": "إتقان الدورة المحاسبية الكاملة (4 أسابيع)", "detail": "القيود اليومية، الأستاذ العام، التسويات الجردية، وإعداد القوائم المالية."},
            {"step": 2, "title": "احتراف Excel المحاسبي (4 أسابيع)", "detail": "تصميم شيت اليومية الأمريكية، كشوف المرتبات، ولوحات التدفق النقدي."},
            {"step": 3, "title": "الضرائب المصرية وبرامج ERP (5 أسابيع)", "detail": "الفاتورة الإلكترونية، ضريبة القيمة المضافة، والتطبيق العملي على Odoo."},
            {"step": 4, "title": "التحليل المالي وتطبيقات الشركات (3 أسابيع)", "detail": "النسب المالية والموازنات التقديرية والاستعداد لمقابلات البنوك ومكاتب المحاسبة."},
        ],
        "resources": [
            {"name": "مصلحة الضرائب المصرية — الفاتورة الإلكترونية", "url": "https://www.eta.gov.eg"},
            {"name": "Odoo Accounting Tutorials", "url": "https://www.odoo.com/slides"},
        ],
        "company_ids": ["banquemisr", "nbe", "fawry", "paymob", "vodafone_vois", "orange"],
    },
    {
        "id": "graphic_design",
        "title": "مصمم جرافيك وهوية بصرية (Graphic Designer)",
        "title_en": "Graphic Designer",
        "category": "التصميم والأعمال",
        "icon": "pen-tool",
        "level": "طلب قوي في الوكالات والعمل الحر أونلاين",
        "entry_friendly": True,
        "summary": "يصمم الإعلانات التجارية للسوشيال ميديا، الشعارات، والهوية البصرية المتكاملة للشركات باستخدام Photoshop وIllustrator.",
        "education_tags": ["any_degree", "student_diploma", "commerce_business", "cs_it"],
        "qualifications_text": "مفتوح لجميع المؤهلات والطلاب — يعتمد بالأساس على الإبداع ومعرض الأعمال على Behance.",
        "skill_tags": ["graphic_design", "figma", "marketing"],
        "triggers": [
            "graphic", "graphic design", "graphic designer", "photoshop", "illustrator", "branding", "logo", "social media design",
            "جرافيك", "مصمم جرافيك", "جرافيك ديزاين", "فوتوشوب", "اليستريتور", "هويه بصريه", "لوجو", "تصميم اعلانات", "سوشيال ميديا ديزاين",
        ],
        "languages": [
            {"key": "graphic_design", "name": "Adobe Photoshop (تصاميم السوشيال ودمج الصور)", "detail": "الدمج الإبداعي، تعديل الإضاءة والألوان، وتصميم بوستات الإعلانات"},
            {"key": "illustrator", "name": "Adobe Illustrator (الشعارات والهوية البصرية)", "detail": "رسم الـ Vector، الشعارات، وبناء Brand Guidelines احترافية"},
            {"key": "figma", "name": "قواعد التصميم والتايبوجرافي وإعداد المطبوعات", "detail": "التكوين البصري، نظرية الألوان، والفرق بين RGB وCMYK"},
        ],
        "frameworks_tools": [
            "Adobe Photoshop",
            "Adobe Illustrator",
            "Adobe InDesign & Canva Pro",
            "Behance Portfolio & Print Preparation (CMYK / Bleed)",
        ],
        "roadmap": [
            {"step": 1, "title": "مبادئ التصميم البصري والألوان والخطوط (3 أسابيع)", "detail": "التوازن، التباين، التايبوجرافي العربي، والتسلسل البصري."},
            {"step": 2, "title": "احتراف Photoshop لتصاميم السوشيال ميديا (5 أسابيع)", "detail": "تصميم 10 حملات إعلانية واقعية لمنتجات مختلفة."},
            {"step": 3, "title": "احتراف Illustrator والهوية البصرية (5 أسابيع)", "detail": "تصميم شعارات وهوية بصرية كاملة (Brand Identity)."},
            {"step": 4, "title": "بناء Portfolio على Behance والعمل أونلاين (3 أسابيع)", "detail": "تقديم مشاريعك بعرض احترافي والتقديم للشركات والعمل الحر."},
        ],
        "resources": [
            {"name": "Behance Inspiration", "url": "https://www.behance.net"},
            {"name": "Adobe Creative Cloud Tutorials", "url": "https://helpx.adobe.com"},
        ],
        "company_ids": ["paymob", "fawry", "orange", "vodafone_vois", "banquemisr"],
    },
    {
        "id": "hr_specialist",
        "title": "أخصائي موارد بشرية وتوظيف (HR & Talent Acquisition)",
        "title_en": "HR & Talent Acquisition Specialist",
        "category": "الموارد البشرية والعملاء",
        "icon": "users",
        "level": "مطلوب في كل الشركات المتوسطة والكبرى",
        "entry_friendly": True,
        "summary": "يدير استقطاب المواهب، فرز السير الذاتية، المقابلات الوظيفية، شؤون العاملين وقانون العمل المصري، وإعداد المرتبات على Excel.",
        "education_tags": ["commerce_business", "any_degree", "student_diploma"],
        "qualifications_text": "مناسب لخريجي تجارة، إدارة أعمال، حقوق، آداب، وأي مؤهل مع مهارات تواصل وتنظيم عالية.",
        "skill_tags": ["hr_recruiting", "communication", "excel_bi"],
        "triggers": [
            "hr", "human resources", "recruiter", "recruitment", "talent acquisition", "payroll", "personnel",
            "موارد بشريه", "موارد بشرية", "اتش ار", "توظيف", "شؤون عاملين", "شئون عاملين", "مرتبات", "مسؤول توظيف",
        ],
        "languages": [
            {"key": "hr_recruiting", "name": "استقطاب المواهب والمقابلات (Recruitment & Sourcing)", "detail": "كتابة الوصف الوظيفي، البحث على LinkedIn وWuzzuf، وإجراء مقابلات STAR"},
            {"key": "labor_law", "name": "قانون العمل المصري وشؤون العاملين والتأمينات", "detail": "عقود العمل، الإجازات، استمارات التأمينات 1 و2 و6، واللوائح الداخلية"},
            {"key": "excel_bi", "name": "المرتبات والـ Payroll ومؤشرات HR على Excel", "detail": "حساب ضريبة كسب العمل والتأمينات وإعداد تقارير الحضور والدوران الوظيفي"},
        ],
        "frameworks_tools": [
            "LinkedIn Recruiter & Wuzzuf ATS",
            "قانون العمل المصري والتأمينات الاجتماعية",
            "Excel Payroll & HR Analytics Dashboards",
            "مقابلات الكفاءة (Competency-Based Interviews)",
        ],
        "roadmap": [
            {"step": 1, "title": "مفاهيم الموارد البشرية الأساسية (3 أسابيع)", "detail": "فهم أقسام HR: التوظيف، شؤون العاملين، الأداء، والتدريب."},
            {"step": 2, "title": "التوظيف واستقطاب الكفاءات (4 أسابيع)", "detail": "فرز السير الذاتية، Boolean Search، ومقابلات العمل الاحترافية."},
            {"step": 3, "title": "قانون العمل والتأمينات والـ Payroll (5 أسابيع)", "detail": "التطبيق العملي لحساب المرتبات والضرائب والاستمارات التأمينية."},
            {"step": 4, "title": "مؤشرات الأداء HR KPIs والتطبيق العملي (3 أسابيع)", "detail": "بناء تقارير HR على Excel والاستعداد لمقابلات الشركات."},
        ],
        "resources": [
            {"name": "SHRM HR Knowledge Hub", "url": "https://www.shrm.org"},
            {"name": "الهيئة القومية للتأمين الاجتماعي", "url": "https://www.nosi.gov.eg"},
        ],
        "company_ids": ["vodafone_vois", "paymob", "fawry", "orange", "banquemisr", "nbe", "ibm"],
    },
    {
        "id": "customer_success",
        "title": "أخصائي دعم عملاء وتجربة عملاء (Customer Support & Sales)",
        "title_en": "Customer Support & Success Specialist",
        "category": "الموارد البشرية والعملاء",
        "icon": "headphones",
        "level": "ممتاز للطلاب والعمل أونلاين وذوي الهمم",
        "entry_friendly": True,
        "summary": "يساعد العملاء عبر المحادثات الكتابية أو الهاتف، يتابع الطلبات والشكاوى على أنظمة CRM، ويحافظ على رضا العملاء ونمو المبيعات.",
        "education_tags": ["any_degree", "student_diploma", "commerce_business"],
        "qualifications_text": "أسرع بوابة توظيف للطلاب والخريجين وذوي الهمم (عمل أونلاين شات أو هجين) بدون اشتراط برمجة.",
        "skill_tags": ["communication", "crm_sales", "excel_bi"],
        "triggers": [
            "customer support", "customer service", "customer success", "call center", "chat support", "sales", "crm", "telesales",
            "خدمه عملاء", "خدمة عملاء", "دعم عملاء", "دعم فني", "كول سنتر", "شات سبورت", "مبيعات", "تجربه عملاء", "سيلز",
        ],
        "languages": [
            {"key": "communication", "name": "التواصل الاحترافي وحل مشكلات العملاء (عربي / إنجليزي)", "detail": "امتصاص غضب العميل، الكتابة الواضحة في الشات، وسرعة الحل من أول تواصل"},
            {"key": "crm_sales", "name": "أنظمة إدارة العملاء والمبيعات CRM", "detail": "إدارة التذاكر والمتابعة على Zendesk وHubSpot وSalesforce"},
            {"key": "excel_bi", "name": "تقارير الجودة ومؤشرات الخدمة (CSAT & SLA)", "detail": "متابعة زمن الاستجابة ونسبة رضا العملاء وتقارير الأداء اليومية"},
        ],
        "frameworks_tools": [
            "Zendesk / Freshdesk / Intercom (Chat Support)",
            "HubSpot / Salesforce CRM",
            "مهارات التفاوض والمبيعات الاستشارية (Consultative Sales)",
            "مؤشرات تجربة العملاء (CSAT, NPS, FCR, SLA)",
        ],
        "roadmap": [
            {"step": 1, "title": "مهارات التواصل وكتابة الردود الاحترافية (2 أسبوع)", "detail": "أساليب التحدث والكتابة المقنعة والتعامل مع المواقف الصعبة."},
            {"step": 2, "title": "أنظمة الـ CRM وإدارة التذاكر (3 أسابيع)", "detail": "التدريب العملي على HubSpot وZendesk وتصنيف الشكاوى."},
            {"step": 3, "title": "مؤشرات الجودة والـ Customer Success (3 أسابيع)", "detail": "فهم SLA وCSAT وتحويل الدعم إلى ولاء ومبيعات مستدامة."},
            {"step": 4, "title": "التأهيل لمقابلات الدعم أونلاين والشركات (2 أسبوع)", "detail": "محاكاة مواقف عملاء حقيقية وتجهيز CV مناسب للوظائف الأونلاين."},
        ],
        "resources": [
            {"name": "HubSpot Academy (شهادات مجانية)", "url": "https://academy.hubspot.com"},
            {"name": "Zendesk Customer Service Guide", "url": "https://www.zendesk.com/blog"},
        ],
        "company_ids": ["vodafone_vois", "orange", "paymob", "fawry", "banquemisr", "nbe"],
    },
]

SKILL_ALIASES: Dict[str, List[str]] = {
    "html_css": ["html", "css", "tailwind", "bootstrap", "sass"],
    "javascript": ["javascript", "js", "جافاسكريبت", "جافا سكريبت"],
    "typescript": ["typescript", "ts"],
    "react": ["react", "next", "nextjs", "angular", "vue", "رياكت", "انجولار"],
    "python": ["python", "django", "fastapi", "pandas", "pytorch", "بايثون"],
    "nodejs": ["node", "nodejs", "express", "nestjs", "نود"],
    "sql": ["sql", "mysql", "postgres", "postgresql", "sqlite", "database", "قواعد بيانات"],
    "flutter": ["flutter", "dart", "android", "kotlin", "swift", "فلاتر", "دارت", "اندرويد"],
    "c_cpp": ["c", "c++", "cpp", "embedded", "arduino", "stm32", "سي بلس", "اردوينو"],
    "excel_bi": ["excel", "power bi", "powerbi", "tableau", "اكسيل", "اكسل", "باور بي اي"],
    "figma": ["figma", "photoshop", "xd", "ui", "ux", "فيجما", "فوتوشوب", "تصميم"],
    "linux_net": ["linux", "ccna", "network", "networking", "kali", "bash", "لينكس", "شبكات"],
    "docker_cloud": ["docker", "kubernetes", "aws", "azure", "cloud", "دوكر", "سحابه"],
    "testing": ["testing", "qa", "selenium", "playwright", "istqb", "postman", "تيستنج", "اختبار"],
    "marketing": ["marketing", "seo", "ads", "social", "تسويق", "سوشيال", "اعلانات"],
    "accounting": ["accounting", "accountant", "finance", "audit", "ifrs", "محاسبه", "محاسب", "قيود", "ميزانيه", "مالي"],
    "erp_tax": ["erp", "odoo", "sap", "quickbooks", "tax", "ضرائب", "فاتوره الكترونيه"],
    "graphic_design": ["photoshop", "illustrator", "indesign", "graphic", "logo", "branding", "فوتوشوب", "اليستريتور", "جرافيك", "هويه بصريه"],
    "hr_recruiting": ["hr", "recruiting", "recruitment", "payroll", "personnel", "موارد بشريه", "توظيف", "شؤون عاملين", "اتش ار"],
    "communication": ["customer service", "customer support", "call center", "chat support", "خدمه عملاء", "دعم عملاء", "كول سنتر", "تواصل"],
    "crm_sales": ["crm", "sales", "hubspot", "zendesk", "salesforce", "مبيعات", "سيلز"],
}


# ---------------------------------------------------------------------------
# مساعدات التطابق والتنسيق
# ---------------------------------------------------------------------------


def _norm_career_text(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\u0600-\u06FF\s/+.#-]+", " ", (text or "").lower())
    cleaned = normalize_ar(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _format_profile(profile: Dict) -> Dict:
    return {
        "id": profile["id"],
        "title": profile["title"],
        "title_en": profile["title_en"],
        "category": profile["category"],
        "icon": profile["icon"],
        "level": profile["level"],
        "entry_friendly": profile.get("entry_friendly", True),
        "summary": profile["summary"],
        "education_tags": profile.get("education_tags", []),
        "qualifications_text": profile.get("qualifications_text", ""),
        "skill_tags": profile.get("skill_tags", []),
        "languages": profile["languages"],
        "frameworks_tools": profile["frameworks_tools"],
        "roadmap": profile["roadmap"],
        "resources": profile["resources"],
        "companies": _company_list(profile["company_ids"]),
        "job_boards": _live_job_boards(profile["title_en"], profile["title"]),
        "triggers": profile["triggers"],
        "note": "الشركات المذكورة توظّف هذا التخصص باستمرار في مصر؛ اضغط على روابط Wuzzuf وLinkedIn لرؤية الوظائف المفتوحة اليوم.",
    }


def career_meta() -> Dict:
    categories = []
    seen = set()
    for p in CAREER_PROFILES:
        if p["category"] not in seen:
            seen.add(p["category"])
            categories.append(p["category"])
    return {
        "categories": categories,
        "education_options": EDUCATION_OPTIONS,
        "quick_skills": QUICK_SKILLS,
    }


def list_careers(
    q: Optional[str] = None,
    category: Optional[str] = None,
    entry_only: bool = False,
) -> List[Dict]:
    items = CAREER_PROFILES
    if category:
        items = [p for p in items if p["category"] == category]
    if entry_only:
        items = [p for p in items if p.get("entry_friendly")]

    if not (q or "").strip():
        return [_format_profile(p) for p in items]

    matched = search_career(q or "")
    allowed_ids = {p["id"] for p in items}
    out = []
    if matched["career"] and matched["career"]["id"] in allowed_ids:
        out.append(matched["career"])
    for alt in matched["related_careers"]:
        if alt["id"] in allowed_ids and not any(x["id"] == alt["id"] for x in out):
            out.append(alt)
    return out


def get_career(career_id: str) -> Optional[Dict]:
    for p in CAREER_PROFILES:
        if p["id"] == career_id:
            return _format_profile(p)
    return None


def _score_career_match(query: str, profile: Dict) -> int:
    nq = _norm_career_text(query)
    if not nq:
        return 0
    cleaned_q = re.sub(
        r"\b(وظيفه|وظيف|شغل|عايز|عاوز|اتعلم|محتاج|ايه|مهندس|مطور|مبرمج|developer|engineer|job|career)\b",
        " ",
        nq,
    )
    cleaned_q = re.sub(r"\s+", " ", cleaned_q).strip() or nq
    q_tokens = [t for t in cleaned_q.split() if len(t) >= 2]

    best = 0
    for trig in profile["triggers"]:
        nt = _norm_career_text(trig)
        if not nt:
            continue
        if cleaned_q == nt or nq == nt:
            best = max(best, 100)
        elif len(nt) >= 3 and (nt in nq or nt in cleaned_q):
            best = max(best, 85 if " " in nt else 75)
        elif len(cleaned_q) >= 4 and len(nt) >= 4:
            ratio = SequenceMatcher(None, cleaned_q, nt).ratio()
            if ratio >= 0.78:
                best = max(best, int(ratio * 90))
        for tok in q_tokens:
            if len(tok) >= 4 and len(nt) >= 4:
                ratio = SequenceMatcher(None, tok, nt).ratio()
                if ratio >= 0.8:
                    best = max(best, int(ratio * 80))

    hay = _norm_career_text(
        f"{profile['title']} {profile['title_en']} "
        + " ".join(l["name"] for l in profile["languages"])
        + " "
        + " ".join(profile["frameworks_tools"])
    )
    if len(cleaned_q) >= 3 and cleaned_q in hay:
        best = max(best, 65)
    return best


def _extract_profile_signals(qualifications_text: str, selected_skills: List[str], education_code: str) -> Tuple[Set[str], Set[str]]:
    """يستخرج رموز المؤهلات + المهارات من نص حر يكتبه المستخدم + الأزرار المختارة."""
    norm = _norm_career_text(qualifications_text)
    edu_set: Set[str] = set()
    if education_code:
        edu_set.add(education_code)
    for code, words in EDUCATION_KEYWORDS.items():
        for w in words:
            nw = _norm_career_text(w)
            if not nw:
                continue
            if len(nw) <= 3:
                if re.search(rf"(?:^|\s){re.escape(nw)}(?:\s|$)", norm):
                    edu_set.add(code)
                    break
            elif nw in norm:
                edu_set.add(code)
                break

    skill_set: Set[str] = {s.strip().lower() for s in selected_skills if s and s.strip()}
    for skey, aliases in SKILL_ALIASES.items():
        for alias in aliases:
            na = _norm_career_text(alias)
            if not na:
                continue
            # تحقق بدقة من الكلمات القصيرة (مثل c / js / ui / aws / seo)
            if len(na) <= 3 and na.isascii():
                if re.search(rf"(?:^|\s){re.escape(na)}(?:\s|$)", norm):
                    skill_set.add(skey)
                    break
            elif na in norm:
                skill_set.add(skey)
                break

    return edu_set, skill_set


def match_careers_by_qualifications(
    qualifications_text: str = "",
    skills: Optional[List[str]] = None,
    education: str = "",
    category: str = "",
    entry_only: bool = False,
) -> Dict:
    """
    الطريقة الثانية للبحث: اكتب مؤهلك ومهاراتك -> يطلعلك أنسب الوظائف مرتبة بنسبة التطابق %
    مع توضيح المهارات المتوفرة عندك + المهارات اللي فاضلك تتعلمها.
    """
    skills_list = skills or []
    edu_set, skill_set = _extract_profile_signals(qualifications_text, skills_list, education)
    skill_label_map = {s["key"]: s["label"] for s in QUICK_SKILLS}
    edu_label_map = {e["code"]: e["label"] for e in EDUCATION_OPTIONS}

    candidates = CAREER_PROFILES
    if category:
        candidates = [p for p in candidates if p["category"] == category]
    if entry_only:
        candidates = [p for p in candidates if p.get("entry_friendly")]

    ranked: List[Tuple[int, Dict]] = []
    for p in candidates:
        p_skills = set(p.get("skill_tags", []))
        p_edus = set(p.get("education_tags", []))

        matched_skills = [s for s in p.get("skill_tags", []) if s in skill_set]
        missing_skill_keys = [s for s in p.get("skill_tags", []) if s not in skill_set]
        matched_edus = [e for e in p.get("education_tags", []) if e in edu_set]

        # حساب نسبة التوافق بوضوح ومصداقية
        score = 0
        if skill_set:
            skill_ratio = len(matched_skills) / max(1, len(p_skills))
            score += int(round(skill_ratio * 70))
            if matched_skills:
                score += 10
        if edu_set:
            if matched_edus:
                # إذا كان المؤهل في أول خيارين للوظيفة يعطي وزنًا أعلى
                primary_match = any(e in p.get("education_tags", [])[:2] for e in matched_edus)
                score += 30 if primary_match else 20
        elif not skill_set:
            # لم يُدخل المستخدم مهارات ولا مؤهلًا: ارجع الوظائف حسب ملاءمتها للبداية
            score = 60 if p.get("entry_friendly") else 45

        if not skill_set and edu_set and matched_edus:
            # البحث بالمؤهل فقط بدون مهارات
            primary_match = any(e in p.get("education_tags", [])[:2] for e in matched_edus)
            score = 88 if primary_match else 72
            if p.get("entry_friendly"):
                score = min(96, score + 6)

        if (skill_set or edu_set) and not matched_skills and not matched_edus:
            continue

        match_pct = max(25, min(98, score))

        reasons: List[str] = []
        if matched_edus:
            edu_names = "، ".join(edu_label_map.get(e, e) for e in matched_edus[:2])
            reasons.append(f"مناسب لمؤهلك: {edu_names}")
        if matched_skills:
            sk_names = "، ".join(skill_label_map.get(s, s) for s in matched_skills)
            reasons.append(f"لديك بالفعل مهارات مطلوبة: {sk_names}")
        if p.get("entry_friendly") and "student_diploma" in edu_set:
            reasons.append("مسار مناسب جدًا للطلاب وحديثي التخرج بدون خبرة سابقة")

        missing_labels = [skill_label_map.get(s, s) for s in missing_skill_keys]

        formatted = _format_profile(p)
        formatted["match_percent"] = match_pct
        formatted["matched_reasons"] = reasons
        formatted["matched_skills"] = [skill_label_map.get(s, s) for s in matched_skills]
        formatted["missing_skills"] = missing_labels
        ranked.append((match_pct, formatted))

    ranked.sort(key=lambda pair: (-pair[0], -len(pair[1]["matched_skills"]), pair[1]["id"]))

    return {
        "detected_education": [edu_label_map.get(e, e) for e in edu_set],
        "detected_skills": [skill_label_map.get(s, s) for s in skill_set],
        "count": len(ranked),
        "matches": [item for _, item in ranked],
    }


def _ask_gemini_career_if_configured(query: str) -> Optional[Dict]:
    if not query.strip():
        return None
    from .ai_engine import call_gemini_custom_json

    prompt = (
        "أنت مستشار مسارات مهنية وتوظيف في السوق المصري داخل منصة RULE BRIDGE.\n"
        f"المستخدم يبحث عن وظيفة: «{query}».\n"
        "أرجع JSON فقط بدون أي رموز تعبيرية بالبنية المطلوبة."
    )
    career_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "title_en": {"type": "string"},
            "category": {"type": "string"},
            "summary": {"type": "string"},
            "languages": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "key": {"type": "string"},
                        "name": {"type": "string"},
                        "detail": {"type": "string"},
                    },
                    "required": ["key", "name", "detail"],
                },
            },
            "frameworks_tools": {"type": "array", "items": {"type": "string"}},
            "roadmap": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "step": {"type": "integer"},
                        "title": {"type": "string"},
                        "detail": {"type": "string"},
                    },
                    "required": ["step", "title", "detail"],
                },
            },
        },
        "required": ["title", "title_en", "category", "summary", "languages", "frameworks_tools", "roadmap"],
    }
    try:
        parsed = call_gemini_custom_json(prompt=prompt, schema=career_schema)
        if not isinstance(parsed, dict) or not parsed.get("title"):
            return None
        en = parsed.get("title_en") or query
        return {
            "id": "ai_custom",
            "title": parsed["title"],
            "title_en": en,
            "category": parsed.get("category", "مسار مهني"),
            "icon": "briefcase",
            "level": "اقتراح ذكي بـ Gemini AI",
            "entry_friendly": True,
            "summary": parsed.get("summary", ""),
            "education_tags": ["any_degree"],
            "qualifications_text": "متاح حسب المهارات والمشاريع العملية.",
            "skill_tags": [],
            "languages": parsed.get("languages", []),
            "frameworks_tools": parsed.get("frameworks_tools", []),
            "roadmap": parsed.get("roadmap", []),
            "resources": [{"name": "Roadmap.sh", "url": "https://roadmap.sh"}],
            "companies": _company_list(["vodafone_vois", "paymob", "fawry", "orange", "ibm"]),
            "job_boards": _live_job_boards(en, parsed["title"]),
            "triggers": [],
            "note": "مسار مقترح حيًا عبر Gemini AI — اضغط على روابط Wuzzuf وLinkedIn لرؤية الوظائف المفتوحة حاليًا.",
        }
    except Exception:
        return None


def match_career(query: str) -> Optional[Dict]:
    """يرجع أفضل مسار مهني مطابق للاستعلام (بما في ذلك الأخطاء الإملائية مثل Full stak)، أو None."""
    scored: List[Tuple[int, Dict]] = []
    for p in CAREER_PROFILES:
        sc = _score_career_match(query, p)
        if sc >= 62:
            scored.append((sc, p))
    if not scored:
        return None
    scored.sort(key=lambda x: -x[0])
    return _format_profile(scored[0][1])


def search_career(query: str) -> Dict:
    q = (query or "").strip()
    scored: List[Tuple[int, Dict]] = []
    for p in CAREER_PROFILES:
        sc = _score_career_match(q, p)
        if sc >= 55:
            scored.append((sc, p))
    scored.sort(key=lambda x: -x[0])

    primary = _format_profile(scored[0][1]) if scored else None
    related = [_format_profile(p) for _, p in scored[1:4]]

    # لو المستخدم كتب مؤهلاته/مهاراته في خانة البحث المباشر (مثل "خريج تجارة واعرف excel" أو "حاسبات ومعلومات")
    qual_match = None
    if primary is None and q:
        qm = match_careers_by_qualifications(qualifications_text=q)
        if qm["matches"]:
            qual_match = qm
            primary = qm["matches"][0]
            related = qm["matches"][1:4]

    if primary is None and q:
        primary = _ask_gemini_career_if_configured(q)

    return {
        "query": q,
        "found": primary is not None,
        "matched_by": "qualifications" if qual_match else ("title" if primary else "none"),
        "career": primary,
        "related_careers": related,
        "qualification_summary": qual_match,
        "job_boards": primary["job_boards"] if primary else (_live_job_boards(q, q) if q else []),
    }


def export_careers_bundle() -> List[Dict]:
    return [_format_profile(p) for p in CAREER_PROFILES]
