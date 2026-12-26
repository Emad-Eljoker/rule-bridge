"""ثوابت المشروع: المجالات، مسمّيات الحالات، وقواعد الأمان الستة."""

from __future__ import annotations

from typing import Dict

DOMAINS: Dict[str, Dict[str, str]] = {
    "education": {
        "label": "التعليم",
        "prefix": "EDU",
        "icon": "graduation-cap",
        "description": "منح التفوق، المكافآت، والإعفاء من المصروفات",
        "color": "#1b56d6",
    },
    "health": {
        "label": "الصحة",
        "prefix": "HLT",
        "icon": "heart-pulse",
        "description": "فتح الملف الطبي، صرف الأدوية، وفحوصات العمل",
        "color": "#0e9f8f",
    },
    "government": {
        "label": "الحكومة",
        "prefix": "GOV",
        "icon": "landmark",
        "description": "البطاقة الشخصية، جواز السفر، وشهادات الميلاد",
        "color": "#5b4bc4",
    },
    "employment": {
        "label": "التوظيف",
        "prefix": "EMP",
        "icon": "briefcase",
        "description": "الوظائف الحكومية، تصاريح العمل، والتدريب المهني",
        "color": "#c96a12",
    },
    "finance": {
        "label": "المال",
        "prefix": "FIN",
        "icon": "wallet",
        "description": "الحسابات البنكية، الادخار، وتمويل المشروعات",
        "color": "#177245",
    },
}

DOMAIN_LABELS = {code: meta["label"] for code, meta in DOMAINS.items()}

RISK_LABELS = {"low": "منخفضة", "medium": "متوسطة", "high": "عالية"}

STATUS_LABELS = {
    "pending": "بانتظار المراجعة",
    "current": "ساري",
    "superseded": "إصدار قديم",
    "rejected": "مرفوض",
}

ACTION_LABELS = {
    "user_registered": "تسجيل حساب جديد",
    "user_logged_in": "تسجيل دخول",
    "user_logged_out": "تسجيل خروج",
    "ai_question_asked": "سؤال للمستشار الذكي AI",
    "docs_searched": "بحث في الأوراق الرسمية",
    "job_applied": "تقديم على وظيفة",
    "job_posted": "نشر وظيفة / تدريب",
    "exam_submitted": "أداء اختبار وشهادة QR",
    "cv_generated": "إنشاء / تحديث سيرة ذاتية",
    "onboarding_updated": "تحديث مسوغات التعيين",
    "company_updated": "تحديث ملف الشركة",
    "admin_user_created": "إنشاء حساب من الأدمن",
    "admin_user_updated": "تعديل صلاحية / حالة حساب",
    "rule_created": "إنشاء قاعدة",
    "version_created": "إصدار جديد",
    "version_approved": "اعتماد إصدار",
    "version_rejected": "رفض إصدار",
    "dependency_created": "إضافة علاقة",
    "dependency_deleted": "حذف علاقة",
    "checklist_created": "إضافة مستند رسمي",
    "checklist_deleted": "حذف مستند رسمي",
    "application_created": "تسجيل طلب",
    "application_checked": "فحص طلب",
    "source_verified": "تحقق حي من المصدر",
    "database_seeded": "تحميل بيانات تجريبية",
    "database_reset": "تصفير البيانات",
}

OP_LABELS = {
    "require": "مطلوب",
    "forbid": "غير مطلوب",
    "min": "لا يقل عن",
    "max": "لا يزيد عن",
    "equals": "يساوي",
}

KIND_LABELS = {"document": "مستند", "condition": "شرط"}

# القواعد الستة اللي اتقررت في المشروع، وبتظهر في الواجهة وفي /api/meta.
SAFETY_RULES = [
    {
        "id": "no_mixing",
        "title": "لا نخلط البيانات التجريبية بالمصادر الرسمية",
        "detail": "كل سجل في النظام معلّم: إما تجريبي (sample) أو رسمي. الواجهة بتعرض التنبيه طول الوقت.",
    },
    {
        "id": "source_and_date",
        "title": "لا نعرض قاعدة دون مصدر وتاريخ واضحين",
        "detail": "الـ API بيرفض أي إصدار من غير اسم مصدر وتاريخ مصدر وتاريخ سريان.",
    },
    {
        "id": "no_verdicts",
        "title": "لا نصدر أحكام أهلية أو قرارات قانونية",
        "detail": "فحص الطلبات بيقول إيه الناقص، ومبيقولش إن الشخص مقبول أو مرفوض.",
    },
    {
        "id": "every_change_logged",
        "title": "كل تغيير له سجل تاريخي",
        "detail": "الإصدارات القديمة بتتحفظ، وكل عملية بتتسجل في سجل التغييرات باسم من عملها.",
    },
    {
        "id": "reviewable",
        "title": "كل نتيجة مهمة قابلة للمراجعة",
        "detail": "أي تعديل بيفضل (بانتظار المراجعة) لحد ما إنسان يعتمده أو يرفضه بسبب مكتوب.",
    },
    {
        "id": "fail_safe",
        "title": "عند الشك: لا تنشر ولا تصدر قرارًا",
        "detail": "لو النظام لقى تعارض بين مصدرين، بيعرض الاختلاف والمصادر ومبيختارش من نفسه.",
    },
]

# درجات الخطورة: القواعد عالية الخطورة لازم اعتماد بشري.
RISK_APPROVAL = {
    "low": "نشر آلي مسموح بعد الاختبارات (في النسخة الكاملة)",
    "medium": "مراجعة مطلوبة",
    "high": "اعتماد بشري إلزامي",
}
