"""
إدارة تسجيل بيانات المستخدمين (باحث عن عمل / مسؤول توظيف) + منشئ السيرة الذاتية الذكي (ATS CV Builder).

المستخدم يسجل بياناته مرة واحدة -> البرنامج يحفظها في SQLite ويستخدمها تلقائيًا في:
- التقديم السريع بضغطة واحدة على الوظائف والتدريبات
- حساب نسبة التوافق % مع كل وظيفة
- توليد سيرة ذاتية (CV) احترافية مخصصة للوظيفة المطلوبة ومتوافقة مع أنظمة ATS
- طباعة اسم المستخدم تلقائيًا على شهادات الاختبارات والـ QR
"""

from __future__ import annotations

import io
import json
import re
import secrets
from typing import Any, Dict, List, Optional, Set, Tuple

import segno
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import ExamAttempt, JobPosting, UserProfile
from .careers import EDUCATION_OPTIONS, QUICK_SKILLS, get_career

EXPERIENCE_LABELS = {
    "student": "طالب جامعي / ثانوي تكنولوجي",
    "fresh": "حديث التخرج (0 - 1 سنة)",
    "junior": "مبتدئ (1 - 2 سنة خبرة)",
    "mid": "متوسط الخبرة (3 - 5 سنوات)",
    "senior": "خبير (5+ سنوات)",
}

EDU_MAP = {e["code"]: e["label"] for e in EDUCATION_OPTIONS}
SKILL_MAP = {s["key"]: s["label"] for s in QUICK_SKILLS}


ROLE_LABELS = {
    "admin": "مدير النظام (Admin)",
    "recruiter": "مسؤول توظيف",
    "job_seeker": "باحث عن عمل",
}


def _sanitize_avatar_url(raw: Optional[str]) -> str:
    """يتحقق من أمان الصورة الشخصية (JPEG/PNG/WEBP Data URL أو رابط HTTPS آمن فقط، ويمنع SVG/XSS)."""
    val = (raw or "").strip()
    if not val:
        return ""
    if re.match(r"^data:image/(jpeg|jpg|png|webp);base64,[A-Za-z0-9+/=\s]+$", val, re.IGNORECASE):
        if len(val) > 420000:
            raise HTTPException(status_code=422, detail="حجم الصورة كبير جدًا — يرجى اختيار صورة أصغر.")
        return val
    if re.match(r"^https?://[^\s<>\"']+$", val, re.IGNORECASE) and len(val) <= 500:
        return val
    raise HTTPException(status_code=422, detail="صيغة الصورة غير مدعومة — يرجى رفع صورة بصيغة JPG أو PNG أو WebP.")


def _format_profile(p: UserProfile) -> Dict:
    skills = json.loads(p.skills_json or "[]")
    return {
        "id": p.id,
        "role": p.role,
        "role_label": ROLE_LABELS.get(p.role, "باحث عن عمل"),
        "full_name": p.full_name,
        "email": p.email,
        "phone": p.phone,
        "city": p.city,
        "education_code": p.education_code,
        "education_label": p.education_label or EDU_MAP.get(p.education_code, p.education_code),
        "experience_level": p.experience_level,
        "experience_label": EXPERIENCE_LABELS.get(p.experience_level, p.experience_level),
        "skills": skills,
        "skill_labels": [SKILL_MAP.get(s, s) for s in skills],
        "is_student": p.is_student,
        "is_pwd": p.is_pwd,
        "pwd_needs": p.pwd_needs,
        "company_name": p.company_name,
        "headline": p.headline,
        "bio": p.bio,
        "linkedin_url": p.linkedin_url,
        "github_url": p.github_url,
        "portfolio_url": p.portfolio_url,
        "avatar_url": getattr(p, "avatar_url", "") or "",
        "is_active": bool(getattr(p, "is_active", True)),
        "login_count": int(getattr(p, "login_count", 0) or 0),
        "last_login_at": (p.last_login_at.isoformat() + "Z") if getattr(p, "last_login_at", None) else None,
        "created_at": p.created_at.isoformat() + "Z",
        "updated_at": p.updated_at.isoformat() + "Z",
    }


def upsert_profile(db: Session, payload) -> Dict:
    email_clean = payload.email.strip().lower()
    prof = None
    if payload.profile_id:
        prof = db.get(UserProfile, payload.profile_id)
    if prof is None:
        prof = db.scalar(select(UserProfile).where(func.lower(UserProfile.email) == email_clean))
    else:
        owner = db.scalar(
            select(UserProfile).where(
                func.lower(UserProfile.email) == email_clean,
                UserProfile.id != prof.id,
            )
        )
        if owner is not None:
            raise HTTPException(
                status_code=409,
                detail="هذا البريد الإلكتروني مستخدم بالفعل لحساب آخر.",
            )

    edu_label = payload.education_label.strip() or EDU_MAP.get(payload.education_code, "")
    clean_skills = []
    seen = set()
    for sk in payload.skills or []:
        s = sk.strip()
        if s and s not in seen:
            seen.add(s)
            clean_skills.append(s)

    if prof is None:
        safe_role = "recruiter" if payload.role == "recruiter" else "job_seeker"
        safe_avatar = _sanitize_avatar_url(getattr(payload, "avatar_url", None)) if getattr(payload, "avatar_url", None) is not None else ""
        pid = f"USR-{secrets.token_hex(3).upper()}"
        while db.get(UserProfile, pid) is not None:
            pid = f"USR-{secrets.token_hex(3).upper()}"
        prof = UserProfile(
            id=pid,
            role=safe_role,
            full_name=payload.full_name.strip(),
            email=email_clean,
            phone=payload.phone.strip(),
            city=payload.city.strip() or "القاهرة",
            education_code=payload.education_code,
            education_label=edu_label,
            experience_level=payload.experience_level,
            skills_json=json.dumps(clean_skills, ensure_ascii=False),
            is_student=payload.is_student,
            is_pwd=payload.is_pwd,
            pwd_needs=payload.pwd_needs.strip(),
            company_name=payload.company_name.strip(),
            headline=payload.headline.strip(),
            bio=payload.bio.strip(),
            linkedin_url=payload.linkedin_url.strip(),
            github_url=payload.github_url.strip(),
            portfolio_url=payload.portfolio_url.strip(),
            avatar_url=safe_avatar,
        )
        db.add(prof)
    else:
        if prof.role != "admin" and payload.role in ("job_seeker", "recruiter"):
            prof.role = payload.role
        prof.full_name = payload.full_name.strip()
        prof.email = email_clean
        prof.phone = payload.phone.strip()
        prof.city = payload.city.strip() or "القاهرة"
        prof.education_code = payload.education_code
        prof.education_label = edu_label
        prof.experience_level = payload.experience_level
        prof.skills_json = json.dumps(clean_skills, ensure_ascii=False)
        prof.is_student = payload.is_student
        prof.is_pwd = payload.is_pwd
        prof.pwd_needs = payload.pwd_needs.strip()
        prof.company_name = payload.company_name.strip()
        prof.headline = payload.headline.strip()
        prof.bio = payload.bio.strip()
        prof.linkedin_url = payload.linkedin_url.strip()
        prof.github_url = payload.github_url.strip()
        prof.portfolio_url = payload.portfolio_url.strip()
        if getattr(payload, "avatar_url", None) is not None:
            prof.avatar_url = _sanitize_avatar_url(payload.avatar_url)

    db.commit()
    db.refresh(prof)
    return _format_profile(prof)


def update_profile_avatar(db: Session, user: UserProfile, avatar_url: str) -> Dict:
    """تحديث أو إزالة الصورة الشخصية للمستخدم الحالي فورًا."""
    user.avatar_url = _sanitize_avatar_url(avatar_url)
    db.add(user)
    db.commit()
    db.refresh(user)
    return _format_profile(user)


def get_profile(db: Session, profile_id: str) -> Dict:
    prof = db.get(UserProfile, profile_id)
    if not prof:
        raise HTTPException(status_code=404, detail="الحساب غير موجود")
    return _format_profile(prof)


_EDU_EN_MAP: Dict[str, str] = {
    "cs_it": "B.Sc. in Computer Science & Information Systems",
    "engineering": "B.Sc. in Engineering (Computer / Communications)",
    "student_diploma": "Computer Technology & Applied IT Diploma / Undergraduate",
    "commerce_business": "B.Com. in Business Administration & Commerce",
    "science_math": "B.Sc. in Science, Mathematics & Statistics",
    "any_degree": "Bachelor's Degree (Career Transition Specialist)",
}

_CITY_EN_MAP: Dict[str, str] = {
    "القاهرة": "Cairo, Egypt",
    "الجيزة": "Giza, Egypt",
    "الإسكندرية": "Alexandria, Egypt",
    "المنصورة": "Mansoura, Egypt",
    "طنطا": "Tanta, Egypt",
    "الزقازيق": "Zagazig, Egypt",
    "أسيوط": "Assiut, Egypt",
}

_CAREER_CV_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "frontend": {
        "projects_en": [
            {
                "name": "Interactive SaaS Analytics & E-Commerce Web App",
                "tech": "React, TypeScript, REST APIs, Tailwind CSS",
                "bullets": [
                    "Engineered a responsive single-page application with modular React components, reducing page load time by 35%.",
                    "Integrated RESTful endpoints with optimistic UI updates, client-side caching, and accessible WCAG-compliant forms.",
                ],
            },
            {
                "name": "Design System & Reusable Component Library",
                "tech": "HTML5, CSS3, Modern JavaScript (ES6+), Git",
                "bullets": [
                    "Built 20+ reusable RTL/LTR UI components with cross-browser compatibility and 95+ Lighthouse performance score.",
                    "Implemented clean Git branching workflows, code reviews, and responsive mobile-first layouts.",
                ],
            },
        ],
        "projects_ar": [
            {
                "name": "منصة ويب تفاعلية للتجارة الإلكترونية ولوحات البيانات",
                "tech": "React, TypeScript, REST APIs, CSS3",
                "bullets": [
                    "تطوير واجهة تطبيق متجاوبة بمكونات React معيارية مما خفّض زمن تحميل الصفحات بنسبة 35%.",
                    "ربط واجهات برمجية (REST APIs) مع إدارة حالة نظيفة ونماذج متوافقة مع معايير إتاحة الوصول.",
                ],
            },
            {
                "name": "مكتبة مكونات واجهة مستخدم (Design System) ثنائية الاتجاه",
                "tech": "HTML5, CSS3, JavaScript (ES6+), Git",
                "bullets": [
                    "تصميم وبناء أكثر من 20 مكونًا قابلًا لإعادة الاستخدام بدعم كامل للعربية (RTL) والإنجليزية مع تقييم أداء يتجاوز 95%.",
                ],
            },
        ],
        "exp_en": [
            {
                "role": "Frontend Development Trainee",
                "org": "Applied Software Projects & Code Labs",
                "period": "2024 - Present",
                "bullets": [
                    "Translated Figma wireframes into pixel-accurate responsive interfaces across desktop and mobile viewports.",
                    "Collaborated with backend developers to integrate JSON APIs, handle edge cases, and maintain clean Git history.",
                    "Optimized bundle size, semantic HTML structure, and Core Web Vitals for faster user engagement.",
                ],
            }
        ],
        "exp_ar": [
            {
                "role": "متدرب تطوير واجهات أمامية (Frontend)",
                "org": "مشاريع برمجية تطبيقية وتدريب عملي",
                "period": "2024 - الآن",
                "bullets": [
                    "تحويل تصميمات Figma إلى واجهات تفاعلية متجاوبة بدقة عالية على الحاسوب والهواتف الذكية.",
                    "التعاون مع مطوري الخلفية لربط واجهات الـ API ومعالجة حالات الخطأ وتحسين تجربة المستخدم.",
                    "تحسين سرعة التحميل وبنية الكود وفق أفضل الممارسات الحديثة.",
                ],
            }
        ],
        "soft_en": ["Problem Solving", "UI/UX Attention to Detail", "Agile Collaboration", "Clean Code & Git"],
        "soft_ar": ["حل المشكلات البرمجية", "الدقة في تجربة المستخدم", "العمل الجماعي Agile", "كتابة كود نظيف"],
    },
    "full_stack": {
        "projects_en": [
            {
                "name": "Full-Stack Job Portal & ATS Workflow Platform",
                "tech": "React, Node.js / FastAPI, PostgreSQL / SQL, JWT Auth",
                "bullets": [
                    "Architected an end-to-end web platform featuring role-based authentication, RESTful APIs, and relational database modeling.",
                    "Designed responsive dashboards with real-time notifications, structured search filters, and automated PDF/CSV reporting.",
                ],
            },
            {
                "name": "RESTful Microservice & Cloud Deployment Pipeline",
                "tech": "TypeScript, Express / Python, SQL, Docker, Git",
                "bullets": [
                    "Built secure CRUD services with input validation, pagination, and indexed database queries cutting response times by 40%.",
                    "Automated testing and cloud deployment with environment-based secret management and health monitoring.",
                ],
            },
        ],
        "projects_ar": [
            {
                "name": "منصة ويب متكاملة لإدارة الخدمات والتوظيف",
                "tech": "React, Node.js / FastAPI, SQL / PostgreSQL, Auth",
                "bullets": [
                    "تصميم وبناء منصة كاملة (Frontend + Backend) بنظام صلاحيات ومصادقة آمنة وقاعدة بيانات علائقية منظمة.",
                    "تطوير لوحات تحكم متجاوبة وإشعارات فورية وبحث ذكي وتصدير تقارير PDF وExcel CSV.",
                ],
            },
            {
                "name": "واجهة برمجية REST API مؤمّنة مع نشر سحابي",
                "tech": "JavaScript / TypeScript, Python / Node.js, SQL, Git",
                "bullets": [
                    "بناء خدمات API موثّقة مع التحقق من المدخلات وفهرسة الاستعلامات مما حسّن زمن الاستجابة بنسبة 40%.",
                ],
            },
        ],
        "exp_en": [
            {
                "role": "Full-Stack Web Developer (Project-Based / Intern)",
                "org": "Software Engineering Track & Production Labs",
                "period": "2024 - Present",
                "bullets": [
                    "Delivered full lifecycle web features from relational schema design and REST API implementation to interactive UI.",
                    "Enforced security best practices including password hashing, bearer session auth, and XSS/SSRF input sanitization.",
                    "Wrote automated integration tests verifying core business workflows before release.",
                ],
            }
        ],
        "exp_ar": [
            {
                "role": "مطور ويب متكامل (تدريب ومشاريع تطبيقية)",
                "org": "مسار هندسة البرمجيات والمشاريع الإنتاجية",
                "period": "2024 - الآن",
                "bullets": [
                    "تنفيذ ميزات ويب كاملة بدءًا من تصميم قاعدة البيانات وبناء الـ API وحتى واجهة المستخدم التفاعلية.",
                    "تطبيق معايير الأمان وتشفير كلمات المرور والتحقق من المدخلات وكتابة اختبارات تلقائية قبل الإطلاق.",
                ],
            }
        ],
        "soft_en": ["System Design Thinking", "End-to-End Ownership", "API Architecture", "Agile Teamwork"],
        "soft_ar": ["التفكير المعماري للأنظمة", "تسليم المشاريع كاملة", "تصميم قواعد البيانات والـ API", "العمل الجماعي"],
    },
    "backend": {
        "projects_en": [
            {
                "name": "Scalable REST API & Authentication Service",
                "tech": "Python FastAPI / Node.js, PostgreSQL, SQLAlchemy, Docker",
                "bullets": [
                    "Designed normalized SQL schemas and high-throughput REST endpoints with strict Pydantic schema validation.",
                    "Implemented PBKDF2 password hashing, token-based RBAC authorization, and automated pytest coverage.",
                ],
            },
            {
                "name": "Automated Data Processing & Reporting Engine",
                "tech": "SQL, REST Integration, Caching, Linux / Git",
                "bullets": [
                    "Built TTL response caching and per-IP rate limiting to protect external API quotas under peak load.",
                ],
            },
        ],
        "projects_ar": [
            {
                "name": "خدمة REST API قابلة للتوسع مع نظام مصادقة وصلاحيات",
                "tech": "Python FastAPI / Node.js, PostgreSQL, SQL, Docker",
                "bullets": [
                    "تصميم جداول قواعد بيانات علائقية ونقاط API سريعة مع تحقق صارم من المدخلات وتوثيق OpenAPI كامل.",
                    "تطبيق تشفير كلمات المرور وصلاحيات RBAC وكتابة اختبارات تكامل آلية لضمان الاستقرار.",
                ],
            },
        ],
        "exp_en": [
            {
                "role": "Backend Engineering Trainee",
                "org": "Applied API & Cloud Systems Track",
                "period": "2024 - Present",
                "bullets": [
                    "Built and tested backend APIs serving web and mobile clients with clean service-layer separation.",
                    "Optimized SQL queries, database indexing, and production error handling.",
                ],
            }
        ],
        "exp_ar": [
            {
                "role": "متدرب تطوير الأنظمة الخلفية (Backend)",
                "org": "مشاريع الأنظمة والخدمات السحابية",
                "period": "2024 - الآن",
                "bullets": [
                    "بناء واختبار خدمات Backend تخدم تطبيقات الويب والموبايل مع فصل نظيف لطبقات المنطق والبيانات.",
                    "تحسين استعلامات SQL وإدارة الاتصال بقاعدة البيانات في بيئة الإنتاج.",
                ],
            }
        ],
        "soft_en": ["Database Modeling", "API Security", "Debugging & Testing", "Documentation"],
        "soft_ar": ["تصميم قواعد البيانات", "أمن الـ API", "الاختبار وحل الأعطال", "التوثيق التقني"],
    },
    "mobile": {
        "projects_en": [
            {
                "name": "Cross-Platform Offline-First Flutter Mobile App",
                "tech": "Flutter, Dart, REST APIs, SharedPreferences, Material 3",
                "bullets": [
                    "Developed an Arabic RTL Android application with offline JSON caching and seamless live API synchronization.",
                    "Built clean state management, interactive checklists, and release-signed APK builds verified with widget tests.",
                ],
            },
        ],
        "projects_ar": [
            {
                "name": "تطبيق أندرويد متكامل يعمل أوفلاين وأونلاين باستخدام Flutter",
                "tech": "Flutter, Dart, REST APIs, Material 3",
                "bullets": [
                    "تطوير تطبيق عربي RTL مع تخزين محلي للبيانات ومزامنة تلقائية مع الـ API وإخراج ملف APK جاهز للنشر.",
                ],
            },
        ],
        "exp_en": [
            {
                "role": "Mobile App Developer (Flutter Projects)",
                "org": "Mobile Engineering Lab",
                "period": "2024 - Present",
                "bullets": [
                    "Built responsive mobile screens adhering to Material Design 3 and clean widget architecture.",
                    "Automated Flutter analyze and widget test suites achieving zero static warnings.",
                ],
            }
        ],
        "exp_ar": [
            {
                "role": "مطور تطبيقات موبايل Flutter",
                "org": "مشاريع تطبيقات الهواتف الذكية",
                "period": "2024 - الآن",
                "bullets": [
                    "بناء شاشات موبايل متجاوبة وفق Material Design 3 واختبارها باختبارات Widget الآلية.",
                ],
            }
        ],
        "soft_en": ["Mobile UX", "Offline-First Design", "State Management", "Release Testing"],
        "soft_ar": ["تجربة مستخدم الموبايل", "التصميم الأوفلاين", "إدارة الحالة", "اختبار الإصدارات"],
    },
}


def _dedupe_skills(raw_skills: List[str]) -> List[str]:
    """يزيل التكرار الدلالي مثل (HTML & CSS + HTML5 & CSS3) و(JavaScript + JavaScript (ES6+))."""
    cleaned = [s.strip() for s in raw_skills if s and s.strip()]
    canonical_map: Dict[str, str] = {}
    order: List[str] = []

    def _canon(label: str) -> str:
        low = label.lower()
        if "html" in low and "css" in low:
            return "html_css"
        if low.startswith("javascript") or low == "js":
            return "javascript"
        if low.startswith("typescript") or low == "ts":
            return "typescript"
        if "react" in low:
            return "react"
        if "sql" in low and ("postgres" in low or "mysql" in low or low == "sql"):
            return "sql"
        if "python" in low:
            return "python"
        if "node" in low:
            return "nodejs"
        if "flutter" in low or "dart" in low:
            return "flutter"
        return re.sub(r"[^a-z0-9\u0600-\u06ff]+", "", low)

    for item in cleaned:
        key = _canon(item)
        if not key:
            continue
        if key not in canonical_map:
            canonical_map[key] = item
            order.append(key)
        else:
            # نفضل النسخة الأكثر تفصيلًا وأناقة (مثل HTML5 & CSS3 على HTML & CSS)
            if len(item) > len(canonical_map[key]) and len(item) <= 32:
                canonical_map[key] = item
    return [canonical_map[k] for k in order]


def _clean_tool_label(raw: str, lang: str = "ar") -> str:
    """ينظف اسم الأداة من صيغ المنهج الدراسي، وعند الإنجليزية يزيل أي شروحات عربية بين أقواس."""
    val = re.sub(r"\([^)]*أو[^)]*\)", "", str(raw or "")).strip()
    if lang == "en":
        # إزالة الأقواس التي تحتوي نصوصًا عربية مثل (الأكثر طلبًا في مصر) أو الشروحات العربية اللاحقة
        val = re.sub(r"\([^)]*[\u0600-\u06FF][^)]*\)", "", val)
        val = re.sub(r"[\u0600-\u06FF][\u0600-\u06FF\s،؛ـ]*", "", val)
    val = re.sub(r"\s{2,}", " ", val).strip("،, -/+")
    return val


def _parse_user_projects(lines: List[str], lang: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if "|" in line:
            parts = [p.strip() for p in line.split("|") if p.strip()]
            name = parts[0]
            tech = parts[1] if len(parts) >= 3 else ""
            bullet = parts[2] if len(parts) >= 3 else (parts[1] if len(parts) == 2 else "")
            out.append({"name": name, "tech": tech, "bullets": [bullet] if bullet else []})
        elif ":" in line and len(line.split(":", 1)[0]) <= 60:
            name, rest = line.split(":", 1)
            out.append({"name": name.strip(), "tech": "", "bullets": [rest.strip()] if rest.strip() else []})
        else:
            title = "Key Project" if lang == "en" else "مشروع تطبيقي"
            out.append({"name": title, "tech": "", "bullets": [line]})
    return out


def _parse_user_experience(lines: List[str], lang: str, fallback_role: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if "|" in line:
            parts = [p.strip() for p in line.split("|")]
            role = parts[0].strip() or fallback_role
            org = parts[1].strip() if len(parts) >= 2 else ""
            period = parts[2].strip() if len(parts) >= 3 else ""
            bullet = parts[3].strip() if len(parts) >= 4 else ""
            out.append({
                "role": role,
                "org": org,
                "period": period,
                "bullets": [bullet] if bullet else [],
            })
        else:
            out.append({
                "role": fallback_role,
                "org": "Practical Experience" if lang == "en" else "خبرة وتدريب عملي",
                "period": "2024 - Present" if lang == "en" else "2024 - الآن",
                "bullets": [line],
            })
    return out


def _mini_qr_svg(url: str) -> str:
    try:
        qr = segno.make(url, error="m")
        buf = io.BytesIO()
        qr.save(
            buf,
            kind="svg",
            border=4,
            dark="#000000",
            light="#ffffff",
            xmldecl=False,
            omitsize=True,
            svgclass="segno-qr",
        )
        return buf.getvalue().decode("utf-8")
    except Exception:
        return ""


def _ai_enhance_cv_content(
    lang: str,
    full_name: str,
    role_title: str,
    education: str,
    skills: List[str],
    projects_input: List[str],
    exp_input: List[str],
    summary_input: str,
) -> Optional[Dict[str, Any]]:
    """يستخدم Gemini AI المدمج لصياغة ملخص ومشاريع وخبرات احترافية متوافقة مع ATS (STAR/XYZ)."""
    from .ai_engine import call_gemini_custom_json, strip_emojis

    target_lang_name = "Professional English (ATS Standard)" if lang == "en" else "اللغة العربية الفصحى التنفيذية الاحترافية"
    schema: Dict[str, Any] = {
        "type": "object",
        "properties": {
            "headline": {"type": "string"},
            "summary": {"type": "string"},
            "structured_projects": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "tech": {"type": "string"},
                        "bullets": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["name", "tech", "bullets"],
                },
            },
            "structured_experience": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "role": {"type": "string"},
                        "org": {"type": "string"},
                        "period": {"type": "string"},
                        "bullets": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["role", "org", "period", "bullets"],
                },
            },
        },
        "required": ["headline", "summary", "structured_projects", "structured_experience"],
    }
    prompt = (
        f"You are an Executive ATS Resume Writer for top Egyptian and international employers.\n"
        f"Write strictly in: {target_lang_name}.\n"
        f"STRICT RULES:\n"
        f"1. ZERO emojis, ZERO generic syllabus phrases like '(6 weeks)' or '(or Angular)'.\n"
        f"2. Write a sharp 3-line executive summary tailored to '{role_title}'.\n"
        f"3. Write 2 strong realistic projects with action verbs and measurable impact based on the candidate's skills/inputs.\n"
        f"4. Write 1-2 structured experience/training entries with 2-3 strong action-oriented bullets.\n"
        f"Candidate Name: {full_name}\n"
        f"Target Role: {role_title}\n"
        f"Education: {education}\n"
        f"Skills: {', '.join(skills[:12])}\n"
        f"Current Summary Draft: {summary_input or 'None'}\n"
        f"Current Projects Draft: {' ; '.join(projects_input[:4]) or 'None'}\n"
        f"Current Experience Draft: {' ; '.join(exp_input[:4]) or 'None'}\n"
    )
    parsed = call_gemini_custom_json(prompt=prompt, schema=schema)
    if not isinstance(parsed, dict) or not parsed.get("summary"):
        return None
    # تطهير صارم ضد الإيموجي
    clean_projects = []
    for p in parsed.get("structured_projects") or []:
        if isinstance(p, dict) and p.get("name"):
            clean_projects.append({
                "name": strip_emojis(p.get("name", ""))[:140],
                "tech": strip_emojis(p.get("tech", ""))[:140],
                "bullets": [strip_emojis(b)[:260] for b in (p.get("bullets") or []) if strip_emojis(b)][:3],
            })
    clean_exp = []
    for e in parsed.get("structured_experience") or []:
        if isinstance(e, dict) and e.get("role"):
            clean_exp.append({
                "role": strip_emojis(e.get("role", ""))[:120],
                "org": strip_emojis(e.get("org", ""))[:120],
                "period": strip_emojis(e.get("period", ""))[:60],
                "bullets": [strip_emojis(b)[:260] for b in (e.get("bullets") or []) if strip_emojis(b)][:4],
            })
    if not clean_projects or not clean_exp:
        return None
    return {
        "headline": strip_emojis(parsed.get("headline", ""))[:140],
        "summary": strip_emojis(parsed.get("summary", ""))[:700],
        "structured_projects": clean_projects[:3],
        "structured_experience": clean_exp[:3],
    }


def generate_tailored_cv(db: Session, payload) -> Dict:
    """
    يبني سيرة ذاتية تنفيذية متوافقة مع أنظمة ATS (إنجليزية LTR أو عربية RTL) بـ 3 قوالب تصميم
    مع إمكانية التحسين الحي عبر Gemini AI وإرفاق شهادة QR قابلة للمسح الضوئي.
    """
    prof = db.get(UserProfile, payload.profile_id) if payload.profile_id else None
    job = db.get(JobPosting, payload.job_id) if payload.job_id else None
    career_id = (job.career_id if job else payload.career_id) or "frontend"
    career = get_career(career_id)
    if not career:
        career = get_career("frontend")

    lang = getattr(payload, "language", "en") or "en"
    if lang not in ("en", "ar"):
        lang = "en"
    template = getattr(payload, "template", "basic_ats") or "basic_ats"
    if template not in ("basic_ats", "executive", "harvard", "modern_split"):
        template = "basic_ats"
    enhance_ai = bool(getattr(payload, "enhance_with_ai", False))
    verify_origin = (getattr(payload, "verify_origin", "") or "https://rule-bridge.vercel.app").rstrip("/")

    full_name = payload.full_name.strip() or (prof.full_name if prof else ("Your Full Name" if lang == "en" else "الاسم الكامل"))
    email = payload.email.strip() or (prof.email if prof else "name@domain.com")
    phone = payload.phone.strip() or (prof.phone if prof else "")
    raw_city = payload.city.strip() or (prof.city if prof else "القاهرة")
    city = _CITY_EN_MAP.get(raw_city, raw_city) if lang == "en" else raw_city

    raw_edu_code = prof.education_code if prof else "cs_it"
    default_edu = _EDU_EN_MAP.get(raw_edu_code, "B.Sc. in Computer Science") if lang == "en" else (
        (prof.education_label or EDU_MAP.get(raw_edu_code, "")) if prof else "بكالوريوس حاسبات ومعلومات / تكنولوجيا المعلومات"
    )
    education = payload.education.strip() or default_edu
    education_institution = (getattr(payload, "education_institution", "") or "").strip() or (
        "Egyptian University / Applied IT Institute" if lang == "en" else "جامعة مصرية / معهد تكنولوجيا المعلومات"
    )
    graduation_year = (getattr(payload, "graduation_year", "") or "").strip() or (
        "2025" if not (prof and prof.is_student) else ("Expected 2026" if lang == "en" else "متوقع 2026")
    )

    linkedin = payload.linkedin_url.strip() or (prof.linkedin_url if prof else "")
    github = payload.github_url.strip() or (prof.github_url if prof else "")
    portfolio = (getattr(payload, "portfolio_url", "") or "").strip() or (prof.portfolio_url if prof else "")

    raw_skills = list(payload.skills or (json.loads(prof.skills_json or "[]") if prof else []))
    user_skill_labels = [SKILL_MAP.get(s, s) for s in raw_skills]

    custom_title = (getattr(payload, "custom_job_title", "") or "").strip()
    target_title = custom_title or (job.title if job else career["title"])
    has_latin_custom = bool(re.search(r"[A-Za-z]{2,}", custom_title))
    target_en = (
        custom_title
        if (custom_title and (has_latin_custom or lang == "ar"))
        else ((job.title_en if job and job.title_en else career["title_en"]) or target_title)
    )
    required_keywords: List[str] = []
    for l in career["languages"]:
        cleaned_l = _clean_tool_label(l["name"], lang=lang)
        if cleaned_l:
            required_keywords.append(cleaned_l)
    for t in career["frameworks_tools"][:5]:
        cleaned_t = _clean_tool_label(t, lang=lang)
        if cleaned_t:
            required_keywords.append(cleaned_t)
    required_keywords = _dedupe_skills(required_keywords)

    final_skills = _dedupe_skills(
        [_clean_tool_label(s, lang=lang) for s in user_skill_labels if _clean_tool_label(s, lang=lang)]
        + [_clean_tool_label(l["name"], lang=lang) for l in career["languages"][:4] if _clean_tool_label(l["name"], lang=lang)]
    )
    user_tokens: Set[str] = set()
    for s in final_skills + raw_skills:
        for tok in re.split(r"[\s/,+&()\\-]+", str(s).lower()):
            t = tok.strip()
            if len(t) >= 2:
                user_tokens.add(t)
                if t.startswith("html"):
                    user_tokens.add("html")
                if t.startswith("css"):
                    user_tokens.add("css")
                if t.startswith("javascript") or t == "js":
                    user_tokens.add("javascript")
                if t.startswith("typescript") or t == "ts":
                    user_tokens.add("typescript")

    def _kw_matched(kw: str) -> bool:
        kw_toks = [
            t for t in re.split(r"[\s/,+&()\\-]+", kw.lower())
            if len(t) >= 2 and t not in {"أو", "or", "and", "with"}
        ]
        return any(
            kt in user_tokens
            or (kt.startswith("html") and "html" in user_tokens)
            or (kt.startswith("css") and "css" in user_tokens)
            for kt in kw_toks
        )

    matched_kw = [kw for kw in required_keywords if _kw_matched(kw)]
    recommended_kw = [
        re.sub(r"\s*أو\s*", " / ", kw).strip()
        for kw in required_keywords
        if kw not in matched_kw
    ]

    # جلب الشهادات الموثّقة بالـ QR مع توليد رمز QR مصغّر للطباعة (مطابقة بالمعرّف أو البريد الإلكتروني معًا)
    certs: List[Dict] = []
    stmt = select(ExamAttempt).where(ExamAttempt.passed.is_(True)).order_by(ExamAttempt.created_at.desc())
    match_conds = []
    if payload.profile_id:
        match_conds.append(ExamAttempt.profile_id == payload.profile_id)
    if email and "@" in email:
        match_conds.append(func.lower(ExamAttempt.candidate_email) == email.lower())
    stmt = stmt.where(or_(*match_conds)) if match_conds else None

    if stmt is not None:
        for att in db.scalars(stmt.limit(6)).all():
            verify_url = (
                f"{verify_origin}/#/verify/{att.cert_code}"
                if verify_origin.endswith((":8501", ":8510"))
                else f"{verify_origin}/verify/{att.cert_code}"
            )
            exam_role = att.job_title or att.career_title
            certs.append(
                {
                    "cert_code": att.cert_code,
                    "title": (
                        f"Verified Skill Assessment — {exam_role}"
                        if lang == "en"
                        else f"شهادة اجتياز موثّقة — {exam_role}"
                    ),
                    "role": exam_role,
                    "percentage": att.percentage,
                    "score": att.score,
                    "total_questions": att.total_questions,
                    "issued_at": att.created_at.date().isoformat(),
                    "verify_url": verify_url,
                    "qr_svg": _mini_qr_svg(verify_url),
                }
            )

    tool_skills = _dedupe_skills([_clean_tool_label(t, lang=lang) for t in career["frameworks_tools"][:5] if _clean_tool_label(t, lang=lang)])

    tmpl = _CAREER_CV_TEMPLATES.get(career["id"])
    soft_skills = (
        (tmpl["soft_en"] if lang == "en" else tmpl["soft_ar"])
        if tmpl
        else (
            ["Problem Solving", "Analytical Thinking", "Stakeholder Communication", "Team Collaboration"]
            if lang == "en"
            else ["حل المشكلات", "التفكير التحليلي", "التواصل الاحترافي", "العمل ضمن فريق"]
        )
    )
    skill_groups = [
        {"group": "Core Technical Skills" if lang == "en" else "المهارات التقنية الأساسية", "items": final_skills[:8]},
        {"group": "Tools & Frameworks" if lang == "en" else "الأدوات وأطر العمل", "items": tool_skills[:6]},
        {"group": "Professional Strengths" if lang == "en" else "المهارات المهنية والشخصية", "items": soft_skills},
    ]

    # العنوان والملخص التنفيذي
    if lang == "en":
        headline_display = target_en
        auto_summary = payload.summary.strip() or (
            f"Results-driven {target_en} with strong foundations in {', '.join(final_skills[:4])}. "
            f"Equipped with {education} and hands-on project execution delivering clean, scalable, and user-focused solutions. "
            f"Eager to contribute immediate technical value within a high-performing engineering or business team."
        )
    else:
        title_has_en = bool(target_en and target_en.lower() in target_title.lower())
        headline_display = target_title if title_has_en or not target_en else f"{target_title} | {target_en}"
        auto_summary = payload.summary.strip() or (
            f"متخصص طموح في مجال {headline_display}، حاصل على {education}. "
            f"أمتلك خبرة تطبيقية في {', '.join(final_skills[:4])}، وأسعى لتقديم حلول عملية قابلة للتوسع "
            f"وعالية الجودة تساهم في تحقيق أهداف فريق العمل."
        )

    # المشاريع والخبرات المهيكلة (بديل تمامًا لصيغ المنهج الدراسي القديمة!)
    user_proj_lines = [p.strip() for p in (payload.projects or []) if p.strip()]
    user_exp_lines = [e.strip() for e in (payload.experience_items or []) if e.strip()]

    if user_proj_lines:
        structured_projects = _parse_user_projects(user_proj_lines, lang)
    elif tmpl:
        structured_projects = list(tmpl["projects_en"] if lang == "en" else tmpl["projects_ar"])
    else:
        top_tools = ", ".join(tool_skills[:3] or final_skills[:3])
        if lang == "en":
            structured_projects = [
                {
                    "name": f"End-to-End {target_en} Applied Case Study",
                    "tech": top_tools,
                    "bullets": [
                        f"Designed and delivered a complete {target_en} workflow applying industry standards and measurable KPIs.",
                        "Documented deliverables, quality checks, and performance improvements in a structured portfolio.",
                    ],
                },
                {
                    "name": f"{target_en} Optimization & Reporting Project",
                    "tech": ", ".join(final_skills[:3]),
                    "bullets": [
                        "Streamlined daily operational tasks and built structured dashboards improving tracking accuracy by 30%.",
                    ],
                },
            ]
        else:
            structured_projects = [
                {
                    "name": f"مشروع تطبيقي متكامل في {target_title}",
                    "tech": top_tools,
                    "bullets": [
                        f"تنفيذ دورة عمل متكاملة في مجال {target_title} وفق معايير الجودة ومؤشرات الأداء القابلة للقياس.",
                        "توثيق المخرجات ونتائج التحسين ضمن معرض أعمال احترافي جاهز للعرض على الشركات.",
                    ],
                },
                {
                    "name": f"مشروع تحسين الأداء وإعداد التقارير ({target_title})",
                    "tech": "، ".join(final_skills[:3]),
                    "bullets": [
                        "تطوير نموذج عمل منظم رفع دقة المتابعة وسرعة إنجاز المهام بنسبة 30%.",
                    ],
                },
            ]

    if user_exp_lines:
        structured_experience = _parse_user_experience(user_exp_lines, lang, headline_display)
    elif tmpl:
        structured_experience = list(tmpl["exp_en"] if lang == "en" else tmpl["exp_ar"])
    else:
        if lang == "en":
            structured_experience = [
                {
                    "role": f"{target_en} Trainee / Junior Specialist",
                    "org": "Applied Industry Training & Practical Projects",
                    "period": "2024 - Present",
                    "bullets": [
                        f"Executed hands-on deliverables aligned with {target_en} workflows and Egyptian market requirements.",
                        "Collaborated across multidisciplinary tasks, meeting strict deadlines and quality review standards.",
                    ],
                }
            ]
        else:
            structured_experience = [
                {
                    "role": f"متدرب / أخصائي مبتدئ — {target_title}",
                    "org": "تدريب عملي ومشاريع تطبيقية مهنية",
                    "period": "2024 - الآن",
                    "bullets": [
                        f"تنفيذ مهام ومشاريع تطبيقية مطابقة لمتطلبات سوق العمل المصري في مجال {target_title}.",
                        "الالتزام بمعايير الجودة ومواعيد التسليم والعمل الفعّال ضمن فريق.",
                    ],
                }
            ]

    # تحسين اختياري بالذكاء الاصطناعي الحي (Gemini AI) عند الضغط على زر "تحسين بـ Gemini AI"
    ai_enhanced = False
    if enhance_ai:
        ai_out = _ai_enhance_cv_content(
            lang=lang,
            full_name=full_name,
            role_title=target_en if lang == "en" else target_title,
            education=education,
            skills=final_skills + tool_skills,
            projects_input=user_proj_lines,
            exp_input=user_exp_lines,
            summary_input=payload.summary.strip(),
        )
        if ai_out:
            ai_enhanced = True
            if ai_out.get("headline"):
                headline_display = ai_out["headline"]
            auto_summary = ai_out["summary"]
            structured_projects = ai_out["structured_projects"]
            structured_experience = ai_out["structured_experience"]

    # قائمة اللغات
    raw_spoken = [x.strip() for x in (getattr(payload, "languages_spoken", None) or []) if x.strip()]
    languages_spoken = raw_spoken or (
        ["Arabic — Native", "English — Professional Working Proficiency"]
        if lang == "en"
        else ["العربية — اللغة الأم", "الإنجليزية — جيد جدًا في بيئة العمل"]
    )

    # حساب درجة جاهزية ATS الشفافة مع نصائح عملية
    keyword_pct = int(round((len(matched_kw) / max(1, len(required_keywords))) * 100))
    ats_score = 42
    if full_name and full_name not in ("الاسم الكامل", "Your Full Name"):
        ats_score += 8
    if phone and email:
        ats_score += 7
    elif phone or email:
        ats_score += 4
    ats_score += int(round((len(matched_kw) / max(1, len(required_keywords))) * 26))
    if certs:
        ats_score += 10
    if linkedin or github or portfolio:
        ats_score += 5
    if len(structured_projects) >= 2:
        ats_score += 2
    ats_score = min(99, ats_score)

    ats_tips: List[str] = []
    if not (linkedin or github):
        ats_tips.append("أضف رابط LinkedIn أو GitHub لرفع مصداقية الـ CV بنسبة +5%.")
    if not certs:
        ats_tips.append("اجتز اختبار QR واحد في تخصصك لإضافة شهادة موثّقة بباركود داخل الـ CV (+10%).")
    if recommended_kw:
        ats_tips.append(f"أضف المهارات المطلوبة للوظيفة: {', '.join(recommended_kw[:3])}.")
    if not ats_tips:
        ats_tips.append("سيرتك الذاتية ممتازة ومكتملة وجاهزة للتقديم المباشر على أنظمة ATS!")

    # صيغة نصية مسطّحة متوافقة مع العملاء القدامى (backward compatibility)
    flat_projects = [
        f"{p['name']}" + (f" ({p['tech']})" if p.get("tech") else "") + (f": {p['bullets'][0]}" if p.get("bullets") else "")
        for p in structured_projects
    ]
    flat_experience = [
        f"{e['role']}" + (f" — {e['org']}" if e.get("org") else "") + (f" ({e['period']})" if e.get("period") else "") + (f": {e['bullets'][0]}" if e.get("bullets") else "")
        for e in structured_experience
    ]

    # رمز QR احتياطي للتحقق الرقمي / البورتفوليو في حال لم يجتز المستخدم اختبار شهادة بعد
    qr_target_url = portfolio or linkedin or github or f"{verify_origin}/#/exams"
    if portfolio:
        qr_target_label = "Digital Portfolio QR" if lang == "en" else "رمز QR لمعرض الأعمال"
    elif linkedin:
        qr_target_label = "LinkedIn Profile QR" if lang == "en" else "رمز QR لحساب LinkedIn"
    elif github:
        qr_target_label = "GitHub Profile QR" if lang == "en" else "رمز QR لحساب GitHub"
    else:
        qr_target_label = (
            "RULE BRIDGE Verified Credentials"
            if lang == "en"
            else "التحقق الرقمي عبر RULE BRIDGE"
        )
    profile_qr = {
        "label": qr_target_label,
        "url": qr_target_url,
        "qr_svg": _mini_qr_svg(qr_target_url),
        "hint": (
            "Scan to verify profile & technical credentials"
            if lang == "en"
            else "امسح الرمز للتحقق من الملف والشهادات المهنية"
        ),
    }

    return {
        "target_career_id": career["id"],
        "target_title": target_title,
        "target_title_en": target_en,
        "language": lang,
        "template": template,
        "ai_enhanced": ai_enhanced,
        "ats_score": ats_score,
        "ats_breakdown": {
            "keyword_match_pct": keyword_pct,
            "has_contact": bool(phone and email),
            "has_links": bool(linkedin or github or portfolio),
            "verified_certs_count": len(certs),
            "projects_count": len(structured_projects),
        },
        "ats_tips": ats_tips,
        "matched_keywords": matched_kw,
        "recommended_keywords": recommended_kw[:6],
        "cv": {
            "full_name": full_name,
            "headline": headline_display,
            "email": email,
            "phone": phone,
            "city": city,
            "education": education,
            "education_institution": education_institution,
            "graduation_year": graduation_year,
            "linkedin_url": linkedin,
            "github_url": github,
            "portfolio_url": portfolio,
            "summary": auto_summary,
            "skills": final_skills,
            "skill_groups": skill_groups,
            "languages_spoken": languages_spoken,
            "projects": flat_projects,
            "structured_projects": structured_projects,
            "experience": flat_experience,
            "structured_experience": structured_experience,
            "verified_certificates": certs,
            "profile_qr": profile_qr,
        },
    }
