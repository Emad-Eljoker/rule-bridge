"""
محرك الوظائف المتاحة، التدريبات المجانية، الخرائط الجغرافية، ومنصات التوظيف في مصر.

يغطي مباشرة:
- البحث السريع عن وظيفة (مثل Frontend dev) -> عرض الوظائف المتاحة فورًا مع فلاتر:
  (الكل | وظائف للطلاب | شغل أونلاين | ذوي الهمم | تدريبات مجانية | بالمؤهلات)
- الضغط على أي وظيفة يعرض:
  1) المنصات المتاحة للتقديم (Wuzzuf، LinkedIn، Forasna، Bayt، موقع الشركة الرسمي)
  2) لوكيشن مكان التوظيف على الخريطة (خريطة تفاعلية + فتح Google Maps)
  3) الخبرات المطلوبة مرتبطة بمشغّل الكورسات المدمج على المنصة
  4) زر الاختبار والحصول على شهادة QR + زر إنشاء CV مخصص للوظيفة + التقديم السريع
- دعم كامل لمسؤول التوظيف: نشر وظائف/تدريبات مجانية جديدة ومراجعة طلبات المتقدمين.
"""

from __future__ import annotations

import json
import secrets
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import quote_plus

from fastapi import HTTPException
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from ..models import CompanyProfile, ExamAttempt, JobApplication, JobPosting, SavedJob, UserProfile
from .auth_service import DEMO_RECRUITER_ID, ensure_demo_accounts
from .careers import _extract_profile_signals, get_career, match_career
from .courses import analyze_job_roadmap
from .notifications import create_notification
from .smart_search import normalize_ar

WORK_MODE_LABELS = {
    "remote": "شغل أونلاين (عن بُعد)",
    "hybrid": "هجين (أونلاين + مقر الشركة)",
    "onsite": "حضوري بمقر الشركة",
}

JOB_TYPE_LABELS = {
    "full_time": "دوام كامل",
    "part_time": "دوام جزئي",
    "internship": "تدريب عملي (Internship)",
    "free_training": "تدريب مجاني بشهادة",
}

APP_STATUS_LABELS = {
    "submitted": "تم التقديم",
    "reviewed": "تمت المراجعة",
    "shortlisted": "مرشّح للمقابلة",
    "accepted": "مقبول",
    "rejected": "معتذر",
}


_UNVERIFIED_SEARCH_HOSTS = (
    "wuzzuf.net/search",
    "linkedin.com/jobs/search",
    "forasna.com/",
    "bayt.com/en/egypt/jobs/",
)


def _is_unverified_search_platform(item: Dict) -> bool:
    """يرفض روابط البحث العشوائية التي لا تضمن وجود الإعلان فعليًا على المنصة."""
    pid = str(item.get("id") or "").lower()
    url = str(item.get("url") or "").lower()
    if pid in {"wuzzuf", "linkedin", "forasna", "bayt"} and any(h in url for h in _UNVERIFIED_SEARCH_HOSTS):
        return True
    if any(h in url for h in _UNVERIFIED_SEARCH_HOSTS):
        return True
    return False


def _build_platforms(title_en: str, title_ar: str, company_name: str, company_url: str) -> List[Dict]:
    """
    يرجع فقط المنصات الموثّقة التي يتوفر عليها هذا الإعلان فعليًا (البوابة الرسمية للشركة/الجهة فقط).
    لا يتم أبدًا توليد روابط بحث عشوائية لمنصات خارجية غير مؤكد وجود الوظيفة عليها!
    """
    platforms: List[Dict] = []
    clean_url = (company_url or "").strip()
    if clean_url.startswith(("http://", "https://")):
        platforms.append(
            {
                "id": "company",
                "name": company_name or "البوابة الرسمية للجهة",
                "label": f"بوابة التقديم الرسمية — {company_name or title_ar}",
                "kind": "رابط رسمي مباشر وموثّق",
                "verified_live": True,
                "url": clean_url,
            }
        )
    return platforms


# ---------------------------------------------------------------------------
# الوظائف والتدريبات المجانية المجهزة مسبقًا (شركات ومبادرات حقيقية في مصر)
# ---------------------------------------------------------------------------

SEED_JOBS: List[Dict] = [
    {
        "id": "JOB-101",
        "career_id": "frontend",
        "title": "مطور واجهات أمامية (Junior Frontend Developer — React)",
        "title_en": "Junior Frontend Developer React",
        "company_name": "Paymob (باي موب)",
        "company_sector": "التكنولوجيا المالية (Fintech)",
        "company_url": "https://paymob.com/en/egy/careers",
        "description": "بناء واجهات لوحات التحكم وبوابات الدفع التفاعلية باستخدام HTML5 وCSS3 وJavaScript وReact.js مع فريق هندسي متكامل.",
        "work_mode": "hybrid",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": False,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "القاهرة الجديدة",
        "address": "التجمع الخامس، القاهرة الجديدة، مصر",
        "lat": 30.0250,
        "lng": 31.4913,
        "salary_range": "14,000 - 22,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "html_css", "name": "HTML5 & CSS3 (Responsive Design)", "detail": "تصميم واجهات متجاوبة سريعة ودعم العربية RTL"},
            {"key": "javascript", "name": "JavaScript (ES6+ & APIs)", "detail": "التعامل مع REST APIs وAsync/Await وإدارة الـ DOM"},
            {"key": "react", "name": "React.js & Hooks", "detail": "بناء مكونات قابلة لإعادة الاستخدام وإدارة الحالة"},
            {"key": "typescript", "name": "TypeScript", "detail": "كتابة كود آمن وقابل للتوسع في مشاريع الشركات"},
            {"key": "git", "name": "Git & GitHub", "detail": "العمل الجماعي ورفع الكود عبر Pull Requests"},
        ],
    },
    {
        "id": "JOB-102",
        "career_id": "frontend",
        "title": "مطور Frontend للطلاب — شغل أونلاين دوام جزئي",
        "title_en": "Remote Frontend Developer Student Part-Time",
        "company_name": "Luciq (Instabug سابقًا)",
        "company_sector": "تطوير أدوات الموبايل والـ SaaS",
        "company_url": "https://www.luciq.com/company/careers",
        "description": "فرصة رائعة لطلاب الجامعات ومدارس التكنولوجيا للعمل أونلاين بدوام مرن في تطوير واجهات الويب بـ React وTailwind.",
        "work_mode": "remote",
        "job_type": "part_time",
        "is_student_friendly": True,
        "is_remote": True,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "أونلاين (جميع المحافظات)",
        "address": "عمل عن بُعد — المقر الرئيسي: المعادي، القاهرة",
        "lat": 29.9690,
        "lng": 31.2775,
        "salary_range": "8,000 - 13,000 ج.م (دوام جزئي)",
        "required_skills": [
            {"key": "html_css", "name": "HTML5 & CSS3", "detail": "تحويل تصاميم Figma إلى صفحات ويب دقيقة"},
            {"key": "javascript", "name": "JavaScript", "detail": "إضافة التفاعل ومعالجة البيانات في الواجهة"},
            {"key": "react", "name": "React.js", "detail": "بناء واجهات تفاعلية حديثة"},
            {"key": "git", "name": "Git & GitHub", "detail": "إدارة نسخ الكود مع الفريق"},
        ],
    },
    {
        "id": "JOB-103",
        "career_id": "full_stack",
        "title": "مهندس برمجيات Full Stack (Node.js + React)",
        "title_en": "Full Stack Web Developer",
        "company_name": "Fawry (فوري)",
        "company_sector": "المدفوعات الإلكترونية (Fintech)",
        "company_url": "https://www.fawry.com/careers/",
        "description": "تطوير تطبيقات ويب متكاملة من الواجهة الأمامية حتى بناء REST APIs وقواعد البيانات العلائقية.",
        "work_mode": "hybrid",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": False,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "الجيزة — القرية الذكية",
        "address": "القرية الذكية، طريق مصر إسكندرية الصحراوي، الجيزة",
        "lat": 30.0715,
        "lng": 31.0170,
        "salary_range": "18,000 - 28,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "html_css", "name": "HTML5 & CSS3", "detail": "بناء واجهات متجاوبة"},
            {"key": "javascript", "name": "JavaScript & TypeScript", "detail": "برمجة الواجهة والسيرفر"},
            {"key": "react", "name": "React.js / Next.js", "detail": "بناء واجهات تفاعلية سريعة"},
            {"key": "nodejs", "name": "Node.js & Express APIs", "detail": "بناء خدمات خلفية آمنة"},
            {"key": "sql", "name": "SQL (PostgreSQL / MySQL)", "detail": "تصميم واستعلام قواعد البيانات"},
        ],
    },
    {
        "id": "JOB-104",
        "career_id": "backend",
        "title": "مطور Backend (Python FastAPI / Django) — عمل أونلاين",
        "title_en": "Remote Backend Python Developer",
        "company_name": "Vodafone Egypt — VOIS",
        "company_sector": "الاتصالات والحلول الرقمية",
        "company_url": "https://careers.vodafone.com/egypt",
        "description": "تصميم وبناء خدمات خلفية عالية الأداء ببايثون وقواعد بيانات SQL وDocker لخدمة ملايين المستخدمين.",
        "work_mode": "remote",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": True,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "القاهرة — المعادي / أونلاين",
        "address": "القرية التكنولوجية بالمعادي، القاهرة",
        "lat": 29.9692,
        "lng": 31.2784,
        "salary_range": "18,000 - 30,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "python", "name": "Python (FastAPI / Django)", "detail": "بناء APIs قوية وسريعة"},
            {"key": "sql", "name": "SQL & Database Design", "detail": "تحسين الاستعلامات وإدارة العلاقات"},
            {"key": "docker_cloud", "name": "Docker & Deployment", "detail": "تغليف ونشر الخدمات السحابية"},
            {"key": "git", "name": "Git & GitHub", "detail": "إدارة الكود والاختبارات"},
        ],
    },
    {
        "id": "JOB-105",
        "career_id": "mobile_flutter",
        "title": "مطور تطبيقات موبايل Flutter (أندرويد وiOS) — أونلاين",
        "title_en": "Remote Flutter Mobile Developer",
        "company_name": "Paymob (باي موب)",
        "company_sector": "التكنولوجيا المالية (Fintech)",
        "company_url": "https://paymob.com/en/egy/careers",
        "description": "تطوير تطبيقات التجار والمحافظ الإلكترونية باستخدام Flutter وDart وربطها بالـ APIs وإصدار نسخ متاجر Google Play وApp Store.",
        "work_mode": "remote",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": True,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "أونلاين — القاهرة الجديدة",
        "address": "عمل عن بُعد (المقر: القاهرة الجديدة)",
        "lat": 30.0250,
        "lng": 31.4913,
        "salary_range": "15,000 - 25,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "flutter", "name": "Flutter & Dart", "detail": "بناء واجهات سريعة وإدارة الحالة (BLoC / Provider)"},
            {"key": "sql", "name": "Local Storage & REST APIs", "detail": "الربط مع السيرفر والعمل أوفلاين"},
            {"key": "git", "name": "Git & GitHub", "detail": "العمل ضمن فريق موبايل"},
        ],
    },
    {
        "id": "JOB-106",
        "career_id": "data_analyst",
        "title": "محلل بيانات مبتدئ للطلاب والخريجين (Excel, SQL, Power BI)",
        "title_en": "Junior Data Analyst Power BI SQL",
        "company_name": "بنك مصر — قطاع التحول الرقمي",
        "company_sector": "القطاع المصرفي والخدمات المالية",
        "company_url": "https://www.banquemisr.com",
        "description": "تحليل بيانات العمليات المصرفية وإعداد تقارير ولوحات متابعة تفاعلية للإدارة العليا. مناسب جدًا لطلاب وخريجي تجارة وحاسبات وعلوم.",
        "work_mode": "hybrid",
        "job_type": "part_time",
        "is_student_friendly": True,
        "is_remote": False,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "القاهرة — وسط البلد",
        "address": "151 شارع محمد فريد، وسط البلد، القاهرة",
        "lat": 30.0497,
        "lng": 31.2422,
        "salary_range": "12,000 - 18,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "excel_bi", "name": "Excel & Power BI Dashboards", "detail": "تنظيف البيانات وبناء تقارير تفاعلية بـ DAX"},
            {"key": "sql", "name": "SQL", "detail": "استخراج البيانات من قواعد بيانات المؤسسة"},
            {"key": "python", "name": "Python (Pandas)", "detail": "تحليل البيانات الضخمة وأتمتة التقارير"},
        ],
    },
    {
        "id": "JOB-107",
        "career_id": "data_analyst",
        "title": "محلل بيانات أونلاين — مخصص لذوي الهمم (متوافق مع قارئات الشاشة)",
        "title_en": "Accessible Remote Data Analyst",
        "company_name": "IBM Egypt",
        "company_sector": "السحابة والبيانات والذكاء الاصطناعي",
        "company_url": "https://www.ibm.com/employment/",
        "description": "فرصة عمل أونلاين بالكامل مخصصة لذوي الهمم في تنظيف البيانات وإعداد تقارير الأعمال باستخدام Excel وSQL وPower BI بأدوات إتاحة كاملة.",
        "work_mode": "remote",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": True,
        "is_pwd_friendly": True,
        "pwd_support_note": "عمل أونلاين 100% ومصمم بالكامل للتوافق مع قارئات الشاشة وأدوات الإتاحة المساعدة.",
        "is_free_training": False,
        "city": "أونلاين — الجيزة",
        "address": "القرية الذكية، الجيزة (العمل عن بُعد بالكامل)",
        "lat": 30.0728,
        "lng": 31.0185,
        "salary_range": "10,000 - 16,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "excel_bi", "name": "Excel & Power BI", "detail": "تقارير الأعمال ولوحات الأداء"},
            {"key": "sql", "name": "SQL", "detail": "كتابة استعلامات التحليل"},
        ],
    },
    {
        "id": "JOB-108",
        "career_id": "ui_ux",
        "title": "مصمم واجهات وتجربة مستخدم UI/UX (شغل أونلاين)",
        "title_en": "Remote UI UX Designer Figma",
        "company_name": "Orange Egypt",
        "company_sector": "الاتصالات والتحول الرقمي",
        "company_url": "https://www.orange.eg/",
        "description": "تصميم شاشات التطبيقات والمواقع عبر Figma وبناء Design Systems سهلة الاستخدام ومتوافقة مع إتاحة الوصول.",
        "work_mode": "remote",
        "job_type": "full_time",
        "is_student_friendly": True,
        "is_remote": True,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "أونلاين — القرية الذكية",
        "address": "مبنى أورانج، القرية الذكية، الجيزة",
        "lat": 30.0706,
        "lng": 31.0199,
        "salary_range": "12,000 - 20,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "figma", "name": "Figma & UI/UX Prototyping", "detail": "تصميم Wireframes وDesign Systems تفاعلية"},
            {"key": "html_css", "name": "أساسيات HTML/CSS للواجهات", "detail": "تسهيل تسليم التصاميم للمطورين"},
        ],
    },
    {
        "id": "JOB-109",
        "career_id": "cybersecurity",
        "title": "محلل أمن سيبراني (SOC Analyst Level 1)",
        "title_en": "SOC Analyst Cybersecurity",
        "company_name": "البنك الأهلي المصري — قطاع أمن المعلومات",
        "company_sector": "القطاع المصرفي وتكنولوجيا البنوك",
        "company_url": "https://www.nbe.com.eg",
        "description": "مراقبة التنبيهات الأمنية، فحص الثغرات، وحماية الشبكات والأنظمة البنكية.",
        "work_mode": "onsite",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": False,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "القاهرة — كورنيش النيل",
        "address": "1187 كورنيش النيل، بولاق، القاهرة",
        "lat": 30.0609,
        "lng": 31.2279,
        "salary_range": "18,000 - 28,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "linux_net", "name": "Networking, Linux & Cyber Defense", "detail": "TCP/IP وLinux ومراقبة SIEM"},
            {"key": "python", "name": "Python Security Scripting", "detail": "أتمتة تحليل السجلات والفحص"},
            {"key": "sql", "name": "Web & SQL Security (OWASP)", "detail": "فهم وحماية ثغرات قواعد البيانات والويب"},
        ],
    },
    {
        "id": "JOB-110",
        "career_id": "ai_ml",
        "title": "مهندس ذكاء اصطناعي وتعلم آلة (Junior AI / ML Engineer)",
        "title_en": "Junior AI Machine Learning Engineer",
        "company_name": "Microsoft Egypt — ATLC",
        "company_sector": "الذكاء الاصطناعي والسحابة",
        "company_url": "https://careers.microsoft.com/",
        "description": "تطوير وتقييم نماذج الذكاء الاصطناعي ومعالجة اللغة العربية والبيانات الضخمة ببايثون.",
        "work_mode": "hybrid",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": False,
        "is_pwd_friendly": True,
        "pwd_support_note": "برنامج Microsoft Inclusive Hiring يوفر تسهيلات تقنية كاملة لذوي الهمم.",
        "is_free_training": False,
        "city": "الجيزة — القرية الذكية",
        "address": "مبنى مايكروسوفت، القرية الذكية، الجيزة",
        "lat": 30.0721,
        "lng": 31.0161,
        "salary_range": "22,000 - 35,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "python", "name": "Python & NumPy/Pandas", "detail": "تجهيز البيانات وتدريب النماذج"},
            {"key": "ai_ml", "name": "Machine Learning & Deep Learning", "detail": "Scikit-Learn وPyTorch وتقييم النماذج"},
            {"key": "sql", "name": "SQL & Data Pipelines", "detail": "استخراج البيانات للتدريب"},
        ],
    },
    {
        "id": "JOB-111",
        "career_id": "qa_testing",
        "title": "مهندس اختبار برمجيات QA أونلاين — مخصص لذوي الهمم",
        "title_en": "Accessible Remote QA Software Tester",
        "company_name": "Fawry (فوري)",
        "company_sector": "المدفوعات الإلكترونية",
        "company_url": "https://www.fawry.com/careers/",
        "description": "كتابة حالات الاختبار (Test Cases) وفحص تطبيقات الويب والموبايل والـ APIs قبل الإطلاق في بيئة عمل دامجة أونلاين بالكامل.",
        "work_mode": "remote",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": True,
        "is_pwd_friendly": True,
        "pwd_support_note": "عمل أونلاين بالكامل من المنزل + تدريب إرشادي مخصص في أول شهر لذوي الهمم.",
        "is_free_training": False,
        "city": "أونلاين — الجيزة",
        "address": "القرية الذكية، الجيزة (متاح أونلاين 100%)",
        "lat": 30.0715,
        "lng": 31.0170,
        "salary_range": "11,000 - 17,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "testing", "name": "Software Testing (ISTQB & Bug Reports)", "detail": "اختبار يدوي واختبار APIs"},
            {"key": "sql", "name": "SQL للتأكد من البيانات", "detail": "التحقق من نتائج قاعدة البيانات"},
            {"key": "javascript", "name": "أساسيات Automation (Playwright)", "detail": "أتمتة اختبار الصفحات"},
        ],
    },
    {
        "id": "JOB-112",
        "career_id": "embedded",
        "title": "مهندس أنظمة مدمجة للسيارات (Embedded Automotive Engineer)",
        "title_en": "Embedded Systems Engineer C AUTOSAR",
        "company_name": "Valeo Egypt (فاليو مصر)",
        "company_sector": "برمجيات السيارات والأنظمة المدمجة",
        "company_url": "https://www.valeo.com/en/egypt/",
        "description": "برمجة وحدات التحكم الإلكترونية للسيارات بلغة Embedded C وC++ وبروتوكولات CAN وAUTOSAR.",
        "work_mode": "hybrid",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": False,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "الجيزة — القرية الذكية",
        "address": "مباني فاليو، القرية الذكية، الجيزة",
        "lat": 30.0702,
        "lng": 31.0211,
        "salary_range": "20,000 - 32,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "c_cpp", "name": "Embedded C & Microcontrollers", "detail": "Pointers وRegisters وRTOS وCAN Bus"},
            {"key": "python", "name": "Python للـ Automation Test", "detail": "أتمتة اختبارات السوفتوير"},
            {"key": "git", "name": "Git", "detail": "إدارة الإصدارات"},
        ],
    },
    {
        "id": "JOB-113",
        "career_id": "devops_cloud",
        "title": "مهندس DevOps وسحابة (Junior DevOps Engineer)",
        "title_en": "Junior DevOps Cloud Engineer",
        "company_name": "Vodafone Egypt — VOIS",
        "company_sector": "الاتصالات والحوسبة السحابية",
        "company_url": "https://careers.vodafone.com/egypt",
        "description": "إدارة خطوط CI/CD وحاويات Docker والخدمات السحابية ومراقبة استقرار الخوادم.",
        "work_mode": "hybrid",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": False,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "القاهرة — المعادي",
        "address": "القرية التكنولوجية بالمعادي، القاهرة",
        "lat": 29.9692,
        "lng": 31.2784,
        "salary_range": "18,000 - 29,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "docker_cloud", "name": "Docker, CI/CD & Cloud", "detail": "بناء الحاويات والنشر الآلي"},
            {"key": "linux_net", "name": "Linux & Networking", "detail": "إدارة خوادم لينكس والشبكات"},
            {"key": "python", "name": "Python / Bash Scripting", "detail": "أتمتة المهام التشغيلية"},
        ],
    },
    {
        "id": "JOB-114",
        "career_id": "digital_marketing",
        "title": "أخصائي تسويق رقمي وسوشيال ميديا للطلاب (دوام جزئي أونلاين)",
        "title_en": "Remote Digital Marketing Specialist",
        "company_name": "Paymob & شركاء التجارة الإلكترونية",
        "company_sector": "التسويق الرقمي والتجارة الإلكترونية",
        "company_url": "https://paymob.com/en/egy/careers",
        "description": "إدارة الحملات الإعلانية على Meta وGoogle وكتابة المحتوى التسويقي وتحليل الأداء. مناسب لطلاب تجارة وإعلام بدون اشتراط برمجة.",
        "work_mode": "remote",
        "job_type": "part_time",
        "is_student_friendly": True,
        "is_remote": True,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "أونلاين (كل المحافظات)",
        "address": "عمل عن بُعد بالكامل من المنزل",
        "lat": 30.0444,
        "lng": 31.2357,
        "salary_range": "7,000 - 12,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "marketing", "name": "Meta & Google Ads + Copywriting", "detail": "إدارة الحملات وكتابة المحتوى الإعلاني"},
            {"key": "excel_bi", "name": "تحليل تقارير الحملات (GA4 & Excel)", "detail": "قياس ROAS وتكلفة الاستحواذ"},
        ],
    },
    # ----------------- شركات ومبادرات تعرض تدريبات مجانية -----------------
    {
        "id": "TRN-201",
        "career_id": "full_stack",
        "title": "منحة معهد تكنولوجيا المعلومات (ITI) — تدريب مجاني مكثف 4 شهور",
        "title_en": "ITI Egypt Free Intensive Training Program",
        "company_name": "معهد تكنولوجيا المعلومات (ITI)",
        "company_sector": "وزارة الاتصالات — تدريب تقني مجاني معتمد",
        "company_url": "https://iti.gov.eg",
        "description": "أقوى منحة تدريب مجانية في مصر لتأهيل الشباب لسوق العمل في مسارات Frontend وFull Stack وFlutter وAI وCybersecurity مع ملتقى توظيف مع كبرى الشركات.",
        "work_mode": "hybrid",
        "job_type": "free_training",
        "is_student_friendly": True,
        "is_remote": False,
        "is_pwd_friendly": True,
        "pwd_support_note": "فروع مجهزة بالكامل + مسارات مخصصة لتمكين ذوي الهمم بوزارة الاتصالات.",
        "is_free_training": True,
        "city": "الجيزة — القرية الذكية (+ كل المحافظات)",
        "address": "مبنى B148، القرية الذكية، الجيزة",
        "lat": 30.0719,
        "lng": 31.0203,
        "salary_range": "تدريب مجاني 100% + شهادة معتمدة",
        "required_skills": [
            {"key": "html_css", "name": "HTML & CSS", "detail": "أساسيات بناء صفحات الويب"},
            {"key": "javascript", "name": "JavaScript", "detail": "أساسيات البرمجة للويب"},
            {"key": "sql", "name": "SQL", "detail": "مبادئ قواعد البيانات"},
        ],
    },
    {
        "id": "TRN-202",
        "career_id": "frontend",
        "title": "مبادرة رواد مصر الرقمية (DEPI) — تدريب مجاني أونلاين للطلاب والخريجين",
        "title_en": "DEPI Digital Egypt Pioneers Initiative Free Training",
        "company_name": "وزارة الاتصالات وتكنولوجيا المعلومات (DEPI)",
        "company_sector": "تدريب مجاني حكومي — أونلاين وهجين",
        "company_url": "https://depi.gov.eg",
        "description": "برنامج تدريب مجاني بالكامل لمدة 6 أشهر للطلاب والخريجين في Frontend (React) وData Analysis وFlutter وDevOps وAI مع تدريب عمل حر (Freelancing) وإنجليزي تقني.",
        "work_mode": "remote",
        "job_type": "free_training",
        "is_student_friendly": True,
        "is_remote": True,
        "is_pwd_friendly": True,
        "pwd_support_note": "متاح أونلاين من أي محافظة مع دعم كامل لطلاب وخريجي ذوي الهمم.",
        "is_free_training": True,
        "city": "أونلاين (جميع محافظات مصر)",
        "address": "تدريب أونلاين ومراكز إبداع مصر الرقمية (Creativa)",
        "lat": 30.0444,
        "lng": 31.2357,
        "salary_range": "مجاني 100% + شهادة وزارة الاتصالات",
        "required_skills": [
            {"key": "html_css", "name": "HTML & CSS", "detail": "تصميم الواجهات"},
            {"key": "javascript", "name": "JavaScript", "detail": "برمجة تفاعلية"},
            {"key": "react", "name": "React.js", "detail": "بناء مشاريع حقيقية"},
        ],
    },
    {
        "id": "TRN-203",
        "career_id": "cybersecurity",
        "title": "تدريب مجاني في الأمن السيبراني والشبكات — المعهد القومي للاتصالات (NTI)",
        "title_en": "NTI Egypt Free Cybersecurity and Cloud Training",
        "company_name": "المعهد القومي للاتصالات (NTI)",
        "company_sector": "تدريب تقني مجاني + شهادة مهنية",
        "company_url": "https://www.nti.sci.eg",
        "description": "تدريب عملي مجاني شامل مع معامل حقيقية ومكافأة تحفيزية للمتفوقين في الشبكات والأمن السيبراني والحوسبة السحابية.",
        "work_mode": "hybrid",
        "job_type": "free_training",
        "is_student_friendly": True,
        "is_remote": False,
        "is_pwd_friendly": True,
        "pwd_support_note": "متاح مسارات أونلاين ومقرات مجهزة بمدينة نصر والقرية الذكية.",
        "is_free_training": True,
        "city": "القاهرة — مدينة نصر / القرية الذكية",
        "address": "القرية الذكية ومدينة نصر، القاهرة",
        "lat": 30.0626,
        "lng": 31.3340,
        "salary_range": "تدريب مجاني 100% + شهادة NTI",
        "required_skills": [
            {"key": "linux_net", "name": "الشبكات ولينكس والأمن السيبراني", "detail": "معامل عملية على الشبكات والحماية"},
            {"key": "python", "name": "Python", "detail": "أتمتة مهام الشبكات"},
        ],
    },
    {
        "id": "TRN-204",
        "career_id": "mobile_flutter",
        "title": "معسكر Orange Digital Center المجاني — Flutter وUI/UX وWeb",
        "title_en": "Orange Digital Center Egypt Free Bootcamp",
        "company_name": "Orange Digital Center Egypt",
        "company_sector": "تدريب مجاني للشباب والطلاب من شركة أورانج",
        "company_url": "https://www.orangedigitalcenters.com",
        "description": "دورات وهاكاثونات مجانية 100% للطلاب وحديثي التخرج لتطوير تطبيقات Flutter وتصميم UI/UX وريادة الأعمال مع فرص توظيف مباشرة.",
        "work_mode": "hybrid",
        "job_type": "free_training",
        "is_student_friendly": True,
        "is_remote": True,
        "is_pwd_friendly": True,
        "pwd_support_note": "مركز مجهز بالكامل ودورات أونلاين مجانية مفتوحة للجميع.",
        "is_free_training": True,
        "city": "القاهرة — المعادي / أونلاين",
        "address": "مركز أورانج الرقمي، القرية الذكية والمعادي، القاهرة",
        "lat": 29.9690,
        "lng": 31.2775,
        "salary_range": "تدريب مجاني 100% + شهادة Orange",
        "required_skills": [
            {"key": "flutter", "name": "Flutter & Dart", "detail": "تطبيقات موبايل عملية"},
            {"key": "figma", "name": "UI/UX Figma", "detail": "تصميم واجهات المستخدم"},
        ],
    },
    {
        "id": "TRN-205",
        "career_id": "data_analyst",
        "title": "التدريب الصيفي المجاني لطلاب الجامعات — Vodafone VOIS & بنك مصر",
        "title_en": "Vodafone VOIS and Banque Misr Summer Internship",
        "company_name": "Vodafone VOIS — Youth Internship",
        "company_sector": "تدريب شركات كبرى للطلاب",
        "company_url": "https://careers.vodafone.com/egypt",
        "description": "تدريب عملي مجاني للطلاب في تحليل البيانات وتطوير البرمجيات والأعمال داخل بيئة شركات عالمية مع إمكانية التعيين بعد التخرج.",
        "work_mode": "hybrid",
        "job_type": "internship",
        "is_student_friendly": True,
        "is_remote": False,
        "is_pwd_friendly": True,
        "pwd_support_note": "برنامج تدريبي شامل ومفتوح لطلاب ذوي الهمم مع إرشاد مهني مخصص.",
        "is_free_training": True,
        "city": "القاهرة — المعادي",
        "address": "القرية التكنولوجية بالمعادي، القاهرة",
        "lat": 29.9692,
        "lng": 31.2784,
        "salary_range": "تدريب مجاني + شهادة خبرة عملية",
        "required_skills": [
            {"key": "excel_bi", "name": "Excel & Power BI", "detail": "تحليل البيانات والتقارير"},
            {"key": "sql", "name": "SQL", "detail": "أساسيات قواعد البيانات"},
        ],
    },
    {
        "id": "TRN-206",
        "career_id": "python",
        "title": "منصة مهارة تك (MaharaTech — ITI) — كورسات مجانية أونلاين بالعربي",
        "title_en": "MaharaTech ITI Free Arabic Tech Courses",
        "company_name": "منصة مهارة تك — معهد ITI",
        "company_sector": "تعليم وتدريب أونلاين مجاني 100%",
        "company_url": "https://maharatech.gov.eg",
        "description": "دورات مجانية أونلاين باللغة العربية بالكامل في البرمجة والشبكات والذكاء الاصطناعي وتصميم المواقع بشهادات مجانية من معهد ITI، مناسبة لطلاب الثانوي والجامعات.",
        "work_mode": "remote",
        "job_type": "free_training",
        "is_student_friendly": True,
        "is_remote": True,
        "is_pwd_friendly": True,
        "pwd_support_note": "منصة أونلاين مجانية 100% متاحة في أي وقت ومن أي مكان في مصر.",
        "is_free_training": True,
        "city": "أونلاين (مصر كلها)",
        "address": "منصة رقمية رسمية — maharatech.gov.eg",
        "lat": 30.0719,
        "lng": 31.0203,
        "salary_range": "مجاني 100% + شهادة فورية",
        "required_skills": [
            {"key": "python", "name": "Python Programming", "detail": "أساسيات البرمجة ببايثون"},
            {"key": "html_css", "name": "HTML & CSS", "detail": "تصميم مواقع الويب"},
            {"key": "sql", "name": "Database & SQL", "detail": "قواعد البيانات"},
        ],
    },
    # ----------------- وظائف غير تقنية ومتنوعة في السوق المصري (MVP 3.0) -----------------
    {
        "id": "JOB-115",
        "career_id": "accounting_finance",
        "title": "محاسب مالي مبتدئ لطلاب وخريجي تجارة (Excel & ERP)",
        "title_en": "Junior Financial Accountant Excel ERP",
        "company_name": "مجموعة العربي — القطاع المالي",
        "company_sector": "الصناعة والتجارة والمحاسبة المالية",
        "company_url": "https://www.elarabygroup.com",
        "description": "إعداد القيود اليومية، مراجعة الفواتير الإلكترونية وضريبة القيمة المضافة، وإعداد تقارير الميزانية الشهرية على Excel وبرنامج ERP. مناسب لطلاب وخريجي تجارة.",
        "work_mode": "hybrid",
        "job_type": "part_time",
        "is_student_friendly": True,
        "is_remote": False,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "القاهرة — مدينة نصر",
        "address": "مدينة نصر، القاهرة، مصر",
        "lat": 30.0561,
        "lng": 31.3301,
        "salary_range": "10,000 - 15,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "accounting", "name": "المحاسبة المالية وإعداد القوائم", "detail": "القيود اليومية وميزان المراجعة وقائمة الدخل"},
            {"key": "excel_bi", "name": "Excel المحاسبي المتقدم", "detail": "Pivot Tables وXLOOKUP وتحليل المصروفات"},
            {"key": "erp_tax", "name": "الضرائب المصرية والفاتورة الإلكترونية (ERP)", "detail": "إدخال الفواتير على Odoo / SAP والضرائب"},
        ],
    },
    {
        "id": "JOB-116",
        "career_id": "graphic_design",
        "title": "مصمم جرافيك وسوشيال ميديا أونلاين (بيئة عمل دامجة لذوي الهمم)",
        "title_en": "Remote Graphic Designer Photoshop Illustrator",
        "company_name": "استوديو إبداع الرقمي (Cairo Creative)",
        "company_sector": "الدعاية والإعلان والتصميم البصري",
        "company_url": "https://www.behance.net",
        "description": "تصميم حملات السوشيال ميديا والهويات البصرية والشعارات لشركات مصرية وخليجية باستخدام Photoshop وIllustrator عن بُعد بالكامل.",
        "work_mode": "remote",
        "job_type": "part_time",
        "is_student_friendly": False,
        "is_remote": True,
        "is_pwd_friendly": True,
        "pwd_support_note": "عمل أونلاين 100% من المنزل بمواعيد مرنة وتواصل كتابي/مرئي ميسّر بالكامل لذوي الهمم.",
        "is_free_training": False,
        "city": "أونلاين (جميع المحافظات)",
        "address": "عمل عن بُعد — المقر الرئيسي: الدقي، الجيزة",
        "lat": 30.0385,
        "lng": 31.2119,
        "salary_range": "8,000 - 14,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "graphic_design", "name": "Adobe Photoshop (تصاميم السوشيال)", "detail": "الدمج الإبداعي وبوستات الإعلانات التجارية"},
            {"key": "illustrator", "name": "Adobe Illustrator (الهوية البصرية)", "detail": "تصميم الشعارات والملفات المتجهة Vector"},
            {"key": "figma", "name": "تنسيق الألوان والتايبوجرافي العربي", "detail": "توازن العناصر وإخراج تصاميم واضحة وجذابة"},
        ],
    },
    {
        "id": "JOB-117",
        "career_id": "hr_specialist",
        "title": "أخصائي موارد بشرية وتوظيف (HR & Talent Acquisition Specialist)",
        "title_en": "HR Recruitment Specialist",
        "company_name": "Vodafone Egypt — People & Culture",
        "company_sector": "الموارد البشرية والاتصالات",
        "company_url": "https://careers.vodafone.com/egypt",
        "description": "فرز السير الذاتية، استقطاب الكفاءات، تنسيق المقابلات الوظيفية، ومتابعة ملفات التعيين والتأمينات وقانون العمل المصري.",
        "work_mode": "hybrid",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": False,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "الجيزة — القرية الذكية",
        "address": "مبنى فودافون، القرية الذكية، الجيزة",
        "lat": 30.0712,
        "lng": 31.0188,
        "salary_range": "12,000 - 18,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "hr_recruiting", "name": "استقطاب المواهب والمقابلات (HR Sourcing)", "detail": "فرز المتقدمين ومقابلات STAR"},
            {"key": "communication", "name": "التواصل المهني وتنسيق المرشحين", "detail": "إدارة تجربة المرشح والرد الاحترافي"},
            {"key": "excel_bi", "name": "تقارير HR وExcel Payroll", "detail": "متابعة قمع التوظيف وحساب المرتبات"},
        ],
    },
    {
        "id": "JOB-118",
        "career_id": "customer_success",
        "title": "أخصائي دعم عملاء شات أونلاين — مخصص لذوي الهمم (بدون مكالمات)",
        "title_en": "Accessible Remote Chat Support Specialist",
        "company_name": "Paymob (باي موب)",
        "company_sector": "التكنولوجيا المالية وخدمة التجار",
        "company_url": "https://paymob.com/en/egy/careers",
        "description": "الرد على استفسارات التجار والعملاء عبر الشات والبريد الإلكتروني باستخدام Zendesk CRM دون اشتراط مكالمات صوتية — مخصص لذوي الهمم.",
        "work_mode": "remote",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": True,
        "is_pwd_friendly": True,
        "pwd_support_note": "عمل أونلاين 100% عبر المحادثة الكتابية فقط (Chat & Email) بدون مكالمات صوتية — مصمم خصيصًا لذوي الهمم.",
        "is_free_training": False,
        "city": "أونلاين (كل محافظات مصر)",
        "address": "عمل عن بُعد بالكامل — المقر: القاهرة الجديدة",
        "lat": 30.0250,
        "lng": 31.4913,
        "salary_range": "7,500 - 11,500 ج.م / شهريًا",
        "required_skills": [
            {"key": "communication", "name": "التواصل الكتابي الاحترافي (عربي / إنجليزي)", "detail": "الرد اللبق وحل مشكلات العملاء بسرعة"},
            {"key": "crm_sales", "name": "أنظمة التذاكر وCRM (Zendesk / HubSpot)", "detail": "توثيق ومتابعة التذاكر وفق SLA"},
            {"key": "excel_bi", "name": "تنظيم البيانات وتقارير CSAT", "detail": "متابعة مؤشرات رضا العملاء اليومية"},
        ],
    },
    {
        "id": "JOB-119",
        "career_id": "customer_success",
        "title": "أخصائي تجربة عملاء ومبيعات شركات (مناسب للطلاب والخريجين)",
        "title_en": "Customer Success and B2B Sales Specialist",
        "company_name": "Fawry Business (فوري للأعمال)",
        "company_sector": "المدفوعات الإلكترونية وحلول الشركات",
        "company_url": "https://www.fawry.com/careers/",
        "description": "متابعة حسابات التجار والشركات، مساعدة العملاء الجدد على تفعيل خدمات الدفع الإلكتروني، وتوسيع المبيعات عبر نظام CRM.",
        "work_mode": "hybrid",
        "job_type": "part_time",
        "is_student_friendly": True,
        "is_remote": False,
        "is_pwd_friendly": False,
        "pwd_support_note": "",
        "is_free_training": False,
        "city": "الجيزة — القرية الذكية",
        "address": "القرية الذكية، الجيزة، مصر",
        "lat": 30.0715,
        "lng": 31.0170,
        "salary_range": "11,000 - 17,000 ج.م + عمولة",
        "required_skills": [
            {"key": "crm_sales", "name": "المبيعات الاستشارية وإدارة الـ CRM", "detail": "متابعة العملاء وإغلاق الصفقات"},
            {"key": "communication", "name": "التفاوض وبناء علاقات العملاء", "detail": "تقديم الحلول ومعالجة الاعتراضات"},
            {"key": "excel_bi", "name": "تقارير المبيعات والأداء الشهري", "detail": "تتبع الأهداف ونسب التجديد"},
        ],
    },
    {
        "id": "JOB-120",
        "career_id": "qa_testing",
        "title": "مختبر إتاحة الوصول الرقمي (Accessibility QA Specialist — مخصص لذوي الهمم)",
        "title_en": "Digital Accessibility QA Tester WCAG",
        "company_name": "Vodafone Egypt — VOIS",
        "company_sector": "الاتصالات وإتاحة الوصول الرقمي",
        "company_url": "https://careers.vodafone.com/egypt",
        "description": "مراجعة مواقع وتطبيقات الشركة وفق معايير WCAG العالمية واختبار التوافق مع قارئات الشاشة ولوحة المفاتيح — دور مخصص لتمكين ذوي الهمم.",
        "work_mode": "remote",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": True,
        "is_pwd_friendly": True,
        "pwd_support_note": "وظيفة مخصصة 100% لتمكين ذوي الهمم بعمل عن بُعد كامل وتجهيزات تقنية مساعدة ومواعيد مرنة.",
        "is_free_training": False,
        "city": "أونلاين — القاهرة (المعادي)",
        "address": "العمل عن بُعد بالكامل — المقر: القرية التكنولوجية بالمعادي",
        "lat": 29.9692,
        "lng": 31.2784,
        "salary_range": "13,000 - 19,000 ج.م / شهريًا",
        "required_skills": [
            {"key": "testing", "name": "اختبار إتاحة الوصول (WCAG & Screen Readers)", "detail": "فحص المواقع والتطبيقات بـ NVDA / VoiceOver"},
            {"key": "html_css", "name": "أساسيات Semantic HTML & ARIA", "detail": "تحديد تحسينات إتاحة الوصول في الواجهات"},
        ],
    },
    {
        "id": "JOB-121",
        "career_id": "accounting_finance",
        "title": "أخصائي مراجعة بيانات وفواتير إلكترونية — مخصص لذوي الهمم (أونلاين)",
        "title_en": "Accessible Remote Financial Data Specialist",
        "company_name": "بنك مصر — مبادرة التمكين والشمول",
        "company_sector": "القطاع المصرفي والشمول المالي",
        "company_url": "https://www.banquemisr.com",
        "description": "إدخال ومراجعة الفواتير والتقارير المالية اليومية على Excel وأنظمة البنك ضمن مبادرة التمكين المهني لذوي الهمم.",
        "work_mode": "hybrid",
        "job_type": "full_time",
        "is_student_friendly": False,
        "is_remote": False,
        "is_pwd_friendly": True,
        "pwd_support_note": "توظيف ضمن نسبة التمكين المخصصة لذوي الهمم مع مقر مجهز بالكامل وأيام عمل من المنزل.",
        "is_free_training": False,
        "city": "القاهرة — وسط البلد",
        "address": "151 شارع محمد فريد، وسط البلد، القاهرة",
        "lat": 30.0497,
        "lng": 31.2422,
        "salary_range": "11,500 - 16,500 ج.م / شهريًا",
        "required_skills": [
            {"key": "excel_bi", "name": "Excel وتنظيم الجداول المالية", "detail": "مراجعة البيانات وإعداد التقارير اليومية"},
            {"key": "accounting", "name": "أساسيات الفواتير والمراجعة المالية", "detail": "التدقيق والمطابقة المحاسبية"},
        ],
    },
    {
        "id": "TRN-207",
        "career_id": "accounting_finance",
        "title": "تدريب مجاني عملي في المحاسبة الإلكترونية والضرائب والموارد البشرية",
        "title_en": "Free Accounting ERP and HR Practical Training Egypt",
        "company_name": "مبادرة تأهيل خريجي التجارة والأعمال (المعهد المصرفي)",
        "company_sector": "تدريب مهني مجاني لخريجي وطلاب التجارة والأعمال",
        "company_url": "https://www.ebi.gov.eg",
        "description": "برنامج تأهيلي مجاني أونلاين يغطي المحاسبة المالية العملية، الإكسل المحاسبي، الفاتورة الإلكترونية، وأساسيات الموارد البشرية وخدمة العملاء بشهادة إتمام معتمدة.",
        "work_mode": "remote",
        "job_type": "free_training",
        "is_student_friendly": True,
        "is_remote": True,
        "is_pwd_friendly": True,
        "pwd_support_note": "تدريب أونلاين مجاني بالكامل مفتوح لطلاب وخريجي كل المحافظات وذوي الهمم.",
        "is_free_training": True,
        "city": "أونلاين (جميع محافظات مصر)",
        "address": "تدريب أونلاين — المعهد المصرفي المصري، القاهرة",
        "lat": 30.0595,
        "lng": 31.3410,
        "salary_range": "تدريب مجاني 100% + شهادة معتمدة",
        "required_skills": [
            {"key": "accounting", "name": "مبادئ المحاسبة المالية", "detail": "الدورة المحاسبية والقوائم المالية"},
            {"key": "excel_bi", "name": "Excel المحاسبي والتقارير", "detail": "تحليل البيانات المالية على Excel"},
            {"key": "hr_recruiting", "name": "أساسيات الموارد البشرية والتوظيف", "detail": "مدخل عملي لقانون العمل والتوظيف"},
        ],
    },
]

DEMO_RECRUITER_JOB_IDS = {"JOB-101", "JOB-105", "JOB-118"}


def ensure_seeded_jobs(db: Session) -> None:
    """يملأ أي وظائف أو تدريبات ناقصة من القائمة المرجعية بشكل آمن (Idempotent) دون حذف بيانات موجودة."""
    ensure_demo_accounts(db)
    existing_ids = set(db.scalars(select(JobPosting.id)).all())
    changed = False

    for item in SEED_JOBS:
        existing_row = db.get(JobPosting, item["id"]) if item["id"] in existing_ids else None
        if existing_row is not None:
            # مزامنة تصنيفات الفلاتر الدقيقة مع القواعد القائمة (بما فيها Neon) حتى تظهر كل فئة بفرصها المخصصة بوضوح
            if (
                existing_row.is_student_friendly != item["is_student_friendly"]
                or existing_row.is_remote != item["is_remote"]
                or existing_row.is_pwd_friendly != item["is_pwd_friendly"]
                or existing_row.pwd_support_note != item["pwd_support_note"]
                or existing_row.title != item["title"]
            ):
                existing_row.title = item["title"]
                existing_row.title_en = item["title_en"]
                existing_row.job_type = item["job_type"]
                existing_row.is_student_friendly = item["is_student_friendly"]
                existing_row.is_remote = item["is_remote"]
                existing_row.is_pwd_friendly = item["is_pwd_friendly"]
                existing_row.pwd_support_note = item["pwd_support_note"]
                existing_row.platforms_json = json.dumps(
                    _build_platforms(item["title_en"], item["title"], item["company_name"], item["company_url"]),
                    ensure_ascii=False,
                )
                changed = True
            continue
        career_id = item["career_id"]
        if career_id == "python":
            career_id = "backend"
        platforms = _build_platforms(
            item["title_en"], item["title"], item["company_name"], item["company_url"]
        )
        is_demo_hr_job = item["id"] in DEMO_RECRUITER_JOB_IDS
        row = JobPosting(
            id=item["id"],
            career_id=career_id,
            title=item["title"],
            title_en=item["title_en"],
            company_name=item["company_name"],
            company_sector=item["company_sector"],
            company_url=item["company_url"],
            description=item["description"],
            work_mode=item["work_mode"],
            job_type=item["job_type"],
            is_student_friendly=item["is_student_friendly"],
            is_remote=item["is_remote"],
            is_pwd_friendly=item["is_pwd_friendly"],
            pwd_support_note=item["pwd_support_note"],
            is_free_training=item["is_free_training"],
            city=item["city"],
            address=item["address"],
            lat=item["lat"],
            lng=item["lng"],
            salary_range=item["salary_range"],
            required_skills_json=json.dumps(item["required_skills"], ensure_ascii=False),
            platforms_json=json.dumps(platforms, ensure_ascii=False),
            posted_by_profile_id=DEMO_RECRUITER_ID if is_demo_hr_job else None,
            posted_by_name="سارة هاني — Paymob Egypt" if is_demo_hr_job else "RULE BRIDGE Egypt",
        )
        db.add(row)
        changed = True

    # ربط وظائف Paymob المبدئية في قواعد البيانات القديمة بحساب مسؤولة التوظيف التجريبي
    for jid in DEMO_RECRUITER_JOB_IDS:
        existing_row = db.get(JobPosting, jid)
        if existing_row is not None and not existing_row.posted_by_profile_id:
            existing_row.posted_by_profile_id = DEMO_RECRUITER_ID
            existing_row.posted_by_name = "سارة هاني — Paymob Egypt"
            changed = True

    if changed:
        db.commit()


def _format_job(
    row: JobPosting,
    include_roadmap: bool = False,
    user_skills: Optional[Set[str]] = None,
    saved_job_ids: Optional[Set[str]] = None,
    applied_job_ids: Optional[Set[str]] = None,
) -> Dict:
    req_skills = json.loads(row.required_skills_json or "[]")
    raw_platforms = json.loads(row.platforms_json or "[]")
    # استبعاد أي روابط بحث عشوائية قديمة مخزنة في قواعد بيانات سابقة — نعرض فقط البوابات الرسمية الموثّقة
    platforms = [p for p in raw_platforms if isinstance(p, dict) and not _is_unverified_search_platform(p)]
    if not platforms and row.company_url:
        platforms = _build_platforms(row.title_en, row.title, row.company_name, row.company_url)
    career = get_career(row.career_id)
    lat = float(row.lat or 30.0444)
    lng = float(row.lng or 31.2357)
    delta = 0.018
    osm_embed = (
        f"https://www.openstreetmap.org/export/embed.html?"
        f"bbox={lng - delta:.5f}%2C{lat - delta:.5f}%2C{lng + delta:.5f}%2C{lat + delta:.5f}"
        f"&layer=mapnik&marker={lat:.5f}%2C{lng:.5f}"
    )
    gmaps_url = f"https://www.google.com/maps/search/?api=1&query={lat:.5f},{lng:.5f}"

    match_pct = None
    matched_skills: List[str] = []
    missing_skills: List[str] = []
    if user_skills:
        for sk in req_skills:
            if sk.get("key") in user_skills:
                matched_skills.append(sk.get("name", sk.get("key", "")))
            else:
                missing_skills.append(sk.get("name", sk.get("key", "")))
        if req_skills:
            match_pct = max(25, min(99, int(round((len(matched_skills) / len(req_skills)) * 85)) + (12 if matched_skills else 0)))

    payload = {
        "id": row.id,
        "company_id": row.company_id,
        "career_id": row.career_id,
        "category": career["category"] if career else "تكنولوجيا وأعمال",
        "icon": career["icon"] if career else "briefcase",
        "title": row.title,
        "title_en": row.title_en,
        "company_name": row.company_name,
        "company_sector": row.company_sector,
        "company_url": row.company_url,
        "description": row.description,
        "work_mode": row.work_mode,
        "work_mode_label": WORK_MODE_LABELS.get(row.work_mode, row.work_mode),
        "job_type": row.job_type,
        "job_type_label": JOB_TYPE_LABELS.get(row.job_type, row.job_type),
        "is_student_friendly": row.is_student_friendly,
        "is_remote": row.is_remote,
        "is_pwd_friendly": row.is_pwd_friendly,
        "pwd_support_note": row.pwd_support_note,
        "is_free_training": row.is_free_training,
        "city": row.city,
        "address": row.address,
        "lat": lat,
        "lng": lng,
        "map_embed_url": osm_embed,
        "google_maps_url": gmaps_url,
        "salary_range": row.salary_range,
        "required_skills": req_skills,
        "platforms": platforms,
        "posted_by_profile_id": row.posted_by_profile_id,
        "posted_by_name": row.posted_by_name,
        "views_count": int(row.views_count or 0),
        "is_active": bool(row.is_active),
        "is_saved": (row.id in saved_job_ids) if saved_job_ids is not None else False,
        "already_applied": (row.id in applied_job_ids) if applied_job_ids is not None else False,
        "created_at": row.created_at.isoformat() + "Z",
        "match_percent": match_pct,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
    }
    if include_roadmap:
        payload["learning_roadmap"] = analyze_job_roadmap(
            row.career_id, custom_title=row.title, custom_skills=req_skills
        )
    return payload


def _user_saved_and_applied_sets(
    db: Session,
    profile_id: Optional[str] = None,
    user_email: Optional[str] = None,
) -> Tuple[Set[str], Set[str]]:
    saved_ids: Set[str] = set()
    applied_ids: Set[str] = set()
    if profile_id:
        saved_ids = set(
            db.scalars(select(SavedJob.job_id).where(SavedJob.profile_id == profile_id)).all()
        )
    conds = []
    if profile_id:
        conds.append(JobApplication.profile_id == profile_id)
    if user_email and user_email.strip():
        conds.append(func.lower(JobApplication.applicant_email) == user_email.strip().lower())
    if conds:
        applied_ids = set(
            db.scalars(select(JobApplication.job_id).where(or_(*conds))).all()
        )
    return saved_ids, applied_ids


def _score_job_query(query: str, row: JobPosting) -> int:
    nq = normalize_ar((query or "").lower())
    if not nq:
        return 10
    career = get_career(row.career_id)
    trigs = career["triggers"] if career else []
    hay = normalize_ar(
        f"{row.title} {row.title_en} {row.company_name} {row.company_sector} {row.city} {row.description} "
        + " ".join(trigs)
        + " "
        + row.required_skills_json
    ).lower()

    score = 0
    if nq in hay:
        score += 90
    if nq in normalize_ar(f"{row.title} {row.title_en}").lower():
        score += 35

    generic_stops = {
        "dev", "developer", "engineer", "specialist", "junior", "senior",
        "وظيفه", "شغل", "عايز", "ابحث", "مهندس", "مطور", "مبرمج", "اخصائي", "مبتدئ", "حديث",
    }
    raw_tokens = [t for t in nq.split() if len(t) >= 2]
    tokens = [t for t in raw_tokens if t not in generic_stops]
    if not tokens:
        tokens = raw_tokens
    for tok in tokens:
        if tok in hay:
            score += 24
        else:
            for trig in trigs:
                nt = normalize_ar(trig.lower())
                if len(tok) >= 4 and len(nt) >= 4 and SequenceMatcher(None, tok, nt).ratio() >= 0.78:
                    score += 20
                    break
    if not tokens and nq in hay:
        score += 40
    return score


def search_jobs(
    db: Session,
    q: str = "",
    student_only: bool = False,
    remote_only: bool = False,
    pwd_only: bool = False,
    free_training_only: bool = False,
    career_id: str = "",
    skills: Optional[List[str]] = None,
    education: str = "",
    profile_id: Optional[str] = None,
    user_email: Optional[str] = None,
) -> Dict:
    from .enterprise import ensure_seeded_companies

    ensure_seeded_companies(db)
    rows = db.scalars(
        select(JobPosting).where(JobPosting.is_active.is_(True)).order_by(JobPosting.created_at.desc())
    ).all()

    # استخراج مهارات المستخدم (من الطلب أو من حسابه المسجل) لحساب نسبة التوافق % تلقائيًا
    user_skill_set: Set[str] = set()
    user_edu_set: Set[str] = set()
    resolved_email = user_email
    if profile_id:
        prof = db.get(UserProfile, profile_id)
        if prof:
            user_skill_set.update(json.loads(prof.skills_json or "[]"))
            if prof.education_code:
                user_edu_set.add(prof.education_code)
            if not resolved_email:
                resolved_email = prof.email

    saved_ids, applied_ids = _user_saved_and_applied_sets(db, profile_id=profile_id, user_email=resolved_email)

    edu_sig, sk_sig = _extract_profile_signals(q, skills or [], education)
    user_skill_set.update(sk_sig)
    user_edu_set.update(edu_sig)

    filtered: List[Tuple[int, Dict]] = []
    for r in rows:
        if free_training_only:
            if not r.is_free_training:
                continue
            if student_only and not r.is_student_friendly:
                continue
            if remote_only and not (r.is_remote or r.work_mode == "remote"):
                continue
            if pwd_only and not r.is_pwd_friendly:
                continue
        else:
            # عند اختيار فلتر وظائف محدد (طلاب / أونلاين / ذوي الهمم) نعرض الوظائف المخصصة له فقط دون خلط التدريبات المجانية بها!
            if student_only and (not r.is_student_friendly or r.is_free_training):
                continue
            if remote_only and (not (r.is_remote or r.work_mode == "remote") or r.is_free_training):
                continue
            if pwd_only and (not r.is_pwd_friendly or r.is_free_training):
                continue
        if career_id and r.career_id != career_id:
            continue

        q_score = _score_job_query(q, r) if q.strip() else 10
        item = _format_job(
            r,
            include_roadmap=False,
            user_skills=user_skill_set or None,
            saved_job_ids=saved_ids,
            applied_job_ids=applied_ids,
        )

        # إذا بحث المستخدم بمؤهل أو مهارات فقط
        qual_bonus = 0
        if sk_sig:
            req_keys = {sk.get("key") for sk in item["required_skills"]}
            overlap = len(req_keys & sk_sig)
            if overlap:
                qual_bonus += overlap * 25
        if edu_sig:
            career = get_career(r.career_id)
            if career and (set(career.get("education_tags", [])) & edu_sig):
                qual_bonus += 22

        total_score = q_score + qual_bonus
        if q.strip() and total_score < 20:
            continue
        if not q.strip() and (skills or education) and qual_bonus == 0:
            continue

        filtered.append((total_score, item))

    filtered.sort(key=lambda pair: (-pair[0], -(pair[1]["match_percent"] or 0), pair[1]["id"]))
    items = [item for _, item in filtered]

    # الصدق التام: إذا لم تتوفر أي وظيفة مطابقة حاليًا -> «غير متاح الآن» + بدائل قريبة (بدون أي كروت منصات بحث عشوائية!)
    dynamic_opportunity = None
    cleaned_q = (q or "").strip()
    if cleaned_q and len(items) == 0:
        from .live_jobs import _heuristic_analyze_query

        closest_career = match_career(cleaned_q)
        suggested_career_id = closest_career["id"] if closest_career else "frontend"
        hint = _heuristic_analyze_query(cleaned_q)
        dynamic_opportunity = {
            "title": cleaned_q,
            "available_now": False,
            "status_label": "غير متاح الآن",
            "platforms": [],
            "alternatives": hint.get("alternatives") or [],
            "youtube_course_query": f"{cleaned_q} كورس كامل بالعربي",
            "suggested_career_id": suggested_career_id,
            "note": f"وظيفة «{cleaned_q}» غير متاحة الآن في الإعلانات الموثّقة — لا نعرض كروت منصات لا يوجد عليها الإعلان فعليًا. يمكنك تجربة البحث الحي الشامل بالـ AI أو اختيار مجال بديل قريب.",
        }

    # إحصائيات سريعة للفلاتر العلوية تطابق تمامًا عدد البطاقات عند الضغط على كل فلتر!
    counts = {
        "all": len(rows),
        "students": sum(1 for r in rows if r.is_student_friendly and not r.is_free_training),
        "remote": sum(1 for r in rows if (r.is_remote or r.work_mode == "remote") and not r.is_free_training),
        "pwd": sum(1 for r in rows if r.is_pwd_friendly and not r.is_free_training),
        "free_trainings": sum(1 for r in rows if r.is_free_training),
    }

    return {
        "query": q,
        "count": len(items),
        "counts": counts,
        "jobs": items,
        "dynamic_opportunity": dynamic_opportunity,
    }


def get_job_detail(
    db: Session,
    job_id: str,
    profile_id: Optional[str] = None,
    user_email: Optional[str] = None,
) -> Dict:
    from .enterprise import (
        count_custom_questions_by_job,
        ensure_seeded_companies,
        onboarding_docs_preview,
    )

    ensure_seeded_companies(db)
    row = db.get(JobPosting, job_id)
    if not row:
        raise HTTPException(status_code=404, detail="الوظيفة غير موجودة")

    # زيادة عداد المشاهدات ذريًا في قاعدة البيانات
    db.execute(
        update(JobPosting)
        .where(JobPosting.id == job_id)
        .values(views_count=JobPosting.views_count + 1)
    )
    db.commit()
    db.refresh(row)

    user_skills: Optional[Set[str]] = None
    resolved_email = user_email
    if profile_id:
        prof = db.get(UserProfile, profile_id)
        if prof:
            user_skills = set(json.loads(prof.skills_json or "[]"))
            if not resolved_email:
                resolved_email = prof.email

    saved_ids, applied_ids = _user_saved_and_applied_sets(db, profile_id=profile_id, user_email=resolved_email)
    detail = _format_job(
        row,
        include_roadmap=True,
        user_skills=user_skills,
        saved_job_ids=saved_ids,
        applied_job_ids=applied_ids,
    )
    detail["onboarding_preview"] = onboarding_docs_preview()
    detail["custom_questions_count"] = count_custom_questions_by_job(db, [job_id]).get(job_id, 0)
    return detail


def create_job_posting(
    db: Session,
    payload,
    recruiter: Optional[UserProfile] = None,
) -> Dict:
    ensure_seeded_jobs(db)
    career = get_career(payload.career_id)
    req_skills = []
    if payload.required_skills:
        for idx, name in enumerate(payload.required_skills, start=1):
            clean = name.strip()
            if clean:
                key = clean.lower().replace(" ", "_")[:32]
                req_skills.append({"key": key, "name": clean, "detail": "خبرة مطلوبة من مسؤول التوظيف"})
    elif career:
        req_skills = [
            {"key": l["key"], "name": l["name"], "detail": l["detail"]}
            for l in career["languages"]
        ]

    job_id = f"JOB-R{secrets.token_hex(2).upper()}"
    while db.get(JobPosting, job_id) is not None:
        job_id = f"JOB-R{secrets.token_hex(2).upper()}"

    is_remote = payload.is_remote or (payload.work_mode == "remote")
    is_free = payload.is_free_training or (payload.job_type == "free_training")
    platforms = _build_platforms(
        payload.title_en or payload.title,
        payload.title,
        payload.company_name,
        payload.company_url,
    )

    owner_id = recruiter.id if recruiter is not None else payload.posted_by_profile_id
    owner_name = (
        recruiter.full_name
        if recruiter is not None
        else (payload.posted_by_name.strip() or "مسؤول توظيف")
    )

    linked_company_id: Optional[str] = None
    if owner_id:
        owner_comp = db.scalar(
            select(CompanyProfile.id).where(CompanyProfile.owner_profile_id == owner_id)
        )
        if owner_comp:
            linked_company_id = owner_comp

    row = JobPosting(
        id=job_id,
        company_id=linked_company_id,
        career_id=payload.career_id,
        title=payload.title.strip(),
        title_en=(payload.title_en or payload.title).strip(),
        company_name=payload.company_name.strip(),
        company_sector=payload.company_sector.strip() or "تكنولوجيا وأعمال",
        company_url=payload.company_url.strip(),
        description=payload.description.strip() or "فرصة منشورة مباشرة عبر مسؤول التوظيف على منصة RULE BRIDGE.",
        work_mode=payload.work_mode,
        job_type=payload.job_type,
        is_student_friendly=payload.is_student_friendly,
        is_remote=is_remote,
        is_pwd_friendly=payload.is_pwd_friendly,
        pwd_support_note=payload.pwd_support_note.strip(),
        is_free_training=is_free,
        city=payload.city.strip() or "القاهرة",
        address=payload.address.strip() or payload.city.strip() or "القاهرة، مصر",
        lat=payload.lat,
        lng=payload.lng,
        salary_range=payload.salary_range.strip() or ("تدريب مجاني" if is_free else "يُحدد في المقابلة"),
        required_skills_json=json.dumps(req_skills, ensure_ascii=False),
        platforms_json=json.dumps(platforms, ensure_ascii=False),
        posted_by_profile_id=owner_id,
        posted_by_name=owner_name,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _format_job(row, include_roadmap=True)


def update_job_posting(
    db: Session,
    job_id: str,
    payload,
    recruiter: UserProfile,
) -> Dict:
    ensure_seeded_jobs(db)
    row = db.get(JobPosting, job_id)
    if not row:
        raise HTTPException(status_code=404, detail="الوظيفة غير موجودة")
    if row.posted_by_profile_id and row.posted_by_profile_id != recruiter.id:
        raise HTTPException(status_code=403, detail="يمكنك تعديل الوظائف التي قمت بنشرها فقط.")

    title_changed = False
    if payload.title is not None:
        row.title = payload.title.strip()
        title_changed = True
    if payload.title_en is not None:
        row.title_en = payload.title_en.strip()
        title_changed = True
    if payload.salary_range is not None:
        row.salary_range = payload.salary_range.strip()
    if payload.work_mode is not None:
        row.work_mode = payload.work_mode
        if payload.work_mode == "remote":
            row.is_remote = True
        elif payload.is_remote is None:
            row.is_remote = False
    if payload.job_type is not None:
        row.job_type = payload.job_type
        if payload.job_type == "free_training":
            row.is_free_training = True
    if payload.is_active is not None:
        row.is_active = bool(payload.is_active)
    if payload.description is not None:
        row.description = payload.description.strip()
    if payload.city is not None:
        row.city = payload.city.strip()
    if payload.address is not None:
        row.address = payload.address.strip()
    if payload.is_student_friendly is not None:
        row.is_student_friendly = bool(payload.is_student_friendly)
    if payload.is_remote is not None:
        row.is_remote = bool(payload.is_remote)
    if payload.is_pwd_friendly is not None:
        row.is_pwd_friendly = bool(payload.is_pwd_friendly)
    if payload.pwd_support_note is not None:
        row.pwd_support_note = payload.pwd_support_note.strip()

    if title_changed:
        platforms = _build_platforms(row.title_en or row.title, row.title, row.company_name, row.company_url)
        row.platforms_json = json.dumps(platforms, ensure_ascii=False)

    db.commit()
    db.refresh(row)
    return _format_job(row, include_roadmap=False)


def delete_job_posting(
    db: Session,
    job_id: str,
    recruiter: UserProfile,
    hard: bool = False,
) -> Dict:
    ensure_seeded_jobs(db)
    row = db.get(JobPosting, job_id)
    if not row:
        raise HTTPException(status_code=404, detail="الوظيفة غير موجودة")
    if row.posted_by_profile_id and row.posted_by_profile_id != recruiter.id:
        raise HTTPException(status_code=403, detail="يمكنك إغلاق أو حذف الوظائف التي قمت بنشرها فقط.")

    if hard:
        saved_rows = db.scalars(select(SavedJob).where(SavedJob.job_id == job_id)).all()
        for sr in saved_rows:
            db.delete(sr)
        db.delete(row)
        db.commit()
        return {"status": "deleted", "deleted": True, "job_id": job_id, "is_active": False}

    row.is_active = False
    db.commit()
    return {"status": "closed", "deleted": True, "job_id": job_id, "is_active": False}


def apply_to_job(
    db: Session,
    job_id: str,
    payload,
    current_user: Optional[UserProfile] = None,
) -> Dict:
    ensure_seeded_jobs(db)
    job = db.get(JobPosting, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="الوظيفة غير موجودة")
    if not job.is_active:
        raise HTTPException(status_code=400, detail="عذرًا، تم إغلاق التقديم على هذه الوظيفة من قِبل مسؤول التوظيف.")

    effective_profile_id = (current_user.id if current_user is not None else None) or payload.profile_id
    prof = current_user if current_user is not None else (
        db.get(UserProfile, effective_profile_id) if effective_profile_id else None
    )

    name = payload.applicant_name.strip() or (prof.full_name if prof else "")
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="من فضلك سجّل بياناتك في «حسابي» أو اكتب اسمك للتقديم.")

    email = (payload.applicant_email.strip() or (prof.email if prof else "")).lower()
    phone = payload.applicant_phone.strip() or (prof.phone if prof else "")
    education = payload.education.strip() or (prof.education_label if prof else "")
    skills = payload.skills or (json.loads(prof.skills_json or "[]") if prof else [])
    is_student = payload.is_student or (prof.is_student if prof else False)
    is_pwd = payload.is_pwd or (prof.is_pwd if prof else False)

    # منع التقديم المكرر على نفس الوظيفة (409 Conflict)
    dup_conds = []
    if effective_profile_id:
        dup_conds.append(JobApplication.profile_id == effective_profile_id)
    if email:
        dup_conds.append(func.lower(JobApplication.applicant_email) == email)
    if dup_conds:
        existing_app = db.scalar(
            select(JobApplication.id).where(JobApplication.job_id == job.id, or_(*dup_conds)).limit(1)
        )
        if existing_app:
            raise HTTPException(
                status_code=409,
                detail="لقد قدّمت بالفعل على هذه الوظيفة ويمكنك متابعة حالتها من لوحة التحكم.",
            )

    # إرفاق شهادات الـ QR التي اجتازها المتقدم تلقائيًا!
    cert_codes = list(payload.cert_codes or [])
    if not cert_codes and (effective_profile_id or email):
        stmt = select(ExamAttempt.cert_code).where(ExamAttempt.passed.is_(True))
        if effective_profile_id:
            stmt = stmt.where(ExamAttempt.profile_id == effective_profile_id)
        elif email:
            stmt = stmt.where(func.lower(ExamAttempt.candidate_email) == email)
        cert_codes = list(db.scalars(stmt.limit(10)).all())

    app_id = f"JAPP-{secrets.token_hex(3).upper()}"
    rec = JobApplication(
        id=app_id,
        job_id=job.id,
        job_title=job.title,
        company_name=job.company_name,
        profile_id=prof.id if prof else effective_profile_id,
        applicant_name=name,
        applicant_email=email,
        applicant_phone=phone,
        education=education,
        skills_json=json.dumps(skills, ensure_ascii=False),
        cert_codes_json=json.dumps(cert_codes, ensure_ascii=False),
        is_student=is_student,
        is_pwd=is_pwd,
        note=payload.note.strip(),
        status="submitted",
        recruiter_feedback="",
        interview_date="",
    )
    db.add(rec)

    # إشعار فوري لمسؤول التوظيف صاحب الوظيفة
    if job.posted_by_profile_id:
        create_notification(
            db,
            profile_id=job.posted_by_profile_id,
            kind="new_applicant",
            title=f"متقدم جديد لوظيفة: {job.title}",
            body=f"تقدّم {name} إلى الوظيفة ({len(cert_codes)} شهادة QR موثّقة). راجع ملفه الآن من لوحة مسؤول التوظيف.",
            link="#/recruiter",
            commit=False,
        )

    db.commit()
    db.refresh(rec)
    return _format_job_application(rec)


def _format_job_application(rec: JobApplication) -> Dict:
    return {
        "id": rec.id,
        "job_id": rec.job_id,
        "job_title": rec.job_title,
        "company_name": rec.company_name,
        "profile_id": rec.profile_id,
        "applicant_name": rec.applicant_name,
        "applicant_email": rec.applicant_email,
        "applicant_phone": rec.applicant_phone,
        "education": rec.education,
        "skills": json.loads(rec.skills_json or "[]"),
        "cert_codes": json.loads(rec.cert_codes_json or "[]"),
        "is_student": rec.is_student,
        "is_pwd": rec.is_pwd,
        "note": rec.note,
        "status": rec.status,
        "status_label": APP_STATUS_LABELS.get(rec.status, rec.status),
        "recruiter_feedback": rec.recruiter_feedback or "",
        "interview_date": rec.interview_date or "",
        "created_at": rec.created_at.isoformat() + "Z",
    }


def list_job_applications(
    db: Session,
    job_id: Optional[str] = None,
    profile_id: Optional[str] = None,
    recruiter_profile_id: Optional[str] = None,
) -> List[Dict]:
    stmt = select(JobApplication).order_by(JobApplication.created_at.desc()).limit(100)
    if job_id:
        stmt = stmt.where(JobApplication.job_id == job_id)
    if profile_id:
        stmt = stmt.where(JobApplication.profile_id == profile_id)
    if recruiter_profile_id:
        owned_ids = list(
            db.scalars(
                select(JobPosting.id).where(JobPosting.posted_by_profile_id == recruiter_profile_id)
            ).all()
        )
        if not owned_ids:
            return []
        stmt = stmt.where(JobApplication.job_id.in_(owned_ids))
    rows = db.scalars(stmt).all()
    return [_format_job_application(r) for r in rows]


def update_job_application_status(
    db: Session,
    app_id: str,
    status: str,
    recruiter_feedback: Optional[str] = None,
    interview_date: Optional[str] = None,
    recruiter: Optional[UserProfile] = None,
) -> Dict:
    rec = db.get(JobApplication, app_id)
    if not rec:
        raise HTTPException(status_code=404, detail="طلب التوظيف غير موجود")
    if recruiter is not None and recruiter.role != "admin":
        job = db.get(JobPosting, rec.job_id)
        if job and job.posted_by_profile_id and job.posted_by_profile_id != recruiter.id:
            raise HTTPException(status_code=403, detail="يمكنك إدارة طلبات الوظائف التي قمت بنشرها فقط.")
    rec.status = status
    if recruiter_feedback is not None:
        rec.recruiter_feedback = recruiter_feedback.strip()
    if interview_date is not None:
        rec.interview_date = interview_date.strip()

    # إنشاء قائمة الـ 8 مسوغات تعيين رسمية تلقائيًا عند الترشيح أو القبول
    onboarding_ready = False
    if status in ("shortlisted", "accepted"):
        from .enterprise import ensure_onboarding_tasks

        ensure_onboarding_tasks(db, rec.id, commit=False)
        onboarding_ready = True

    # إرسال إشعار حقيقي للمتقدم فور تحديث حالة طلبه أو تحديد موعد المقابلة
    if rec.profile_id:
        status_ar = APP_STATUS_LABELS.get(status, status)
        body_parts = [f"الحالة الجديدة: {status_ar} في {rec.company_name}."]
        if rec.interview_date:
            body_parts.append(f"موعد المقابلة: {rec.interview_date}.")
        if rec.recruiter_feedback:
            body_parts.append(f"رسالة مسؤول التوظيف: {rec.recruiter_feedback}")
        if onboarding_ready:
            body_parts.append("تم تفعيل قائمة الـ 8 مسوغات تعيين رسمية لك في لوحة التحكم مع دليل استخراج كل مستند.")
        create_notification(
            db,
            profile_id=rec.profile_id,
            kind="interview" if (status == "shortlisted" or rec.interview_date) else "application_status",
            title=f"تم تحديث حالة طلبك على وظيفة {rec.job_title}",
            body=" ".join(body_parts),
            link="#/dashboard",
            commit=False,
        )

    db.commit()
    db.refresh(rec)
    out = _format_job_application(rec)
    if onboarding_ready:
        from .enterprise import get_onboarding_checklist

        out["onboarding"] = get_onboarding_checklist(db, rec.id)
    return out


# ---------------------------------------------------------------------------
# حفظ الوظائف في المفضلة (Bookmarks)
# ---------------------------------------------------------------------------


def toggle_saved_job(db: Session, job_id: str, profile_id: str) -> Dict:
    ensure_seeded_jobs(db)
    job = db.get(JobPosting, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="الوظيفة غير موجودة")

    existing = db.scalar(
        select(SavedJob).where(SavedJob.profile_id == profile_id, SavedJob.job_id == job_id)
    )
    if existing is not None:
        db.delete(existing)
        db.commit()
        return {"saved": False, "job_id": job_id, "profile_id": profile_id}

    db.add(SavedJob(profile_id=profile_id, job_id=job_id))
    db.commit()
    return {"saved": True, "job_id": job_id, "profile_id": profile_id}


def list_saved_jobs(db: Session, profile_id: Optional[str]) -> Dict:
    ensure_seeded_jobs(db)
    if not profile_id:
        return {"count": 0, "jobs": []}
    saved_rows = db.scalars(
        select(SavedJob)
        .where(SavedJob.profile_id == profile_id)
        .order_by(SavedJob.created_at.desc())
    ).all()
    if not saved_rows:
        return {"count": 0, "jobs": []}

    ordered_ids = [s.job_id for s in saved_rows]
    jobs_map = {
        j.id: j
        for j in db.scalars(select(JobPosting).where(JobPosting.id.in_(ordered_ids))).all()
    }
    prof = db.get(UserProfile, profile_id)
    user_skills = set(json.loads(prof.skills_json or "[]")) if prof else None
    saved_set = set(ordered_ids)
    _, applied_set = _user_saved_and_applied_sets(db, profile_id=profile_id, user_email=prof.email if prof else None)

    items = [
        _format_job(
            jobs_map[jid],
            include_roadmap=False,
            user_skills=user_skills or None,
            saved_job_ids=saved_set,
            applied_job_ids=applied_set,
        )
        for jid in ordered_ids
        if jid in jobs_map
    ]
    return {"count": len(items), "jobs": items}


def export_jobs_bundle(db: Session) -> List[Dict]:
    ensure_seeded_jobs(db)
    rows = db.scalars(select(JobPosting).where(JobPosting.is_active.is_(True)).order_by(JobPosting.id)).all()
    return [_format_job(r, include_roadmap=True) for r in rows]
