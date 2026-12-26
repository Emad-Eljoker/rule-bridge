"""
إدارة تسجيل بيانات المستخدمين (باحث عن عمل / مسؤول توظيف) + منشئ السيرة الذاتية الذكي (ATS CV Builder).

المستخدم يسجل بياناته مرة واحدة -> البرنامج يحفظها في SQLite ويستخدمها تلقائيًا في:
- التقديم السريع بضغطة واحدة على الوظائف والتدريبات
- حساب نسبة التوافق % مع كل وظيفة
- توليد سيرة ذاتية (CV) احترافية مخصصة للوظيفة المطلوبة ومتوافقة مع أنظمة ATS
- طباعة اسم المستخدم تلقائيًا على شهادات الاختبارات والـ QR
"""

from __future__ import annotations

import json
import secrets
from typing import Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import select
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


def _format_profile(p: UserProfile) -> Dict:
    skills = json.loads(p.skills_json or "[]")
    return {
        "id": p.id,
        "role": p.role,
        "role_label": "مسؤول توظيف" if p.role == "recruiter" else "باحث عن عمل",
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
        "created_at": p.created_at.isoformat() + "Z",
        "updated_at": p.updated_at.isoformat() + "Z",
    }


def upsert_profile(db: Session, payload) -> Dict:
    email_clean = payload.email.strip().lower()
    prof = None
    if payload.profile_id:
        prof = db.get(UserProfile, payload.profile_id)
    if prof is None:
        prof = db.scalar(select(UserProfile).where(UserProfile.email == email_clean))

    edu_label = payload.education_label.strip() or EDU_MAP.get(payload.education_code, "")
    clean_skills = []
    seen = set()
    for sk in payload.skills or []:
        s = sk.strip()
        if s and s not in seen:
            seen.add(s)
            clean_skills.append(s)

    if prof is None:
        pid = f"USR-{secrets.token_hex(3).upper()}"
        while db.get(UserProfile, pid) is not None:
            pid = f"USR-{secrets.token_hex(3).upper()}"
        prof = UserProfile(
            id=pid,
            role=payload.role,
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
        )
        db.add(prof)
    else:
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

    db.commit()
    db.refresh(prof)
    return _format_profile(prof)


def get_profile(db: Session, profile_id: str) -> Dict:
    prof = db.get(UserProfile, profile_id)
    if not prof:
        raise HTTPException(status_code=404, detail="الحساب غير موجود")
    return _format_profile(prof)


def generate_tailored_cv(db: Session, payload) -> Dict:
    """
    يبني سيرة ذاتية احترافية متوافقة مع أنظمة ATS بناءً على الوظيفة المطلوبة:
    - يدمج بيانات المستخدم المسجلة تلقائيًا.
    - يستخرج الكلمات المفتاحية والمهارات المطلوبة للوظيفة ويحسب جاهزية الـ CV.
    - يرفق شهادات الـ QR الموثّقة التي اجتازها المستخدم على المنصة.
    """
    prof = db.get(UserProfile, payload.profile_id) if payload.profile_id else None
    job = db.get(JobPosting, payload.job_id) if payload.job_id else None
    career_id = (job.career_id if job else payload.career_id) or "frontend"
    career = get_career(career_id)
    if not career:
        raise HTTPException(status_code=404, detail="المسار الوظيفي المطلوب غير موجود")

    full_name = payload.full_name.strip() or (prof.full_name if prof else "الاسم الكامل")
    email = payload.email.strip() or (prof.email if prof else "email@example.com")
    phone = payload.phone.strip() or (prof.phone if prof else "")
    city = payload.city.strip() or (prof.city if prof else "القاهرة، مصر")
    education = payload.education.strip() or (
        (prof.education_label or EDU_MAP.get(prof.education_code, "")) if prof else "حاسبات ومعلومات / تكنولوجيا المعلومات"
    )
    linkedin = payload.linkedin_url.strip() or (prof.linkedin_url if prof else "")
    github = payload.github_url.strip() or (prof.github_url if prof else "")

    raw_skills = list(payload.skills or (json.loads(prof.skills_json or "[]") if prof else []))
    user_skill_labels = [SKILL_MAP.get(s, s) for s in raw_skills]

    # المهارات والكلمات المفتاحية المطلوبة في الوظيفة المستهدفة
    target_title = job.title if job else career["title"]
    target_en = (job.title_en if job and job.title_en else career["title_en"])
    required_keywords: List[str] = []
    for l in career["languages"]:
        required_keywords.append(l["name"])
    for t in career["frameworks_tools"][:5]:
        required_keywords.append(t)

    # حساب توافق الـ CV مع الوظيفة (ATS Readiness Score)
    user_lower = " ".join(user_skill_labels + raw_skills).lower()
    matched_kw = [kw for kw in required_keywords if any(tok in user_lower for tok in kw.lower().split() if len(tok) >= 2)]
    recommended_kw = [kw for kw in required_keywords if kw not in matched_kw]

    # جلب الشهادات الموثّقة بالـ QR التي اجتازها المستخدم
    certs: List[Dict] = []
    stmt = select(ExamAttempt).where(ExamAttempt.passed.is_(True)).order_by(ExamAttempt.created_at.desc())
    if payload.profile_id:
        stmt = stmt.where(ExamAttempt.profile_id == payload.profile_id)
    elif email and "@" in email:
        stmt = stmt.where(ExamAttempt.candidate_email == email.lower())
    else:
        stmt = None

    if stmt is not None:
        for att in db.scalars(stmt.limit(5)).all():
            certs.append(
                {
                    "cert_code": att.cert_code,
                    "title": f"شهادة اجتياز موثّقة — {att.career_title}",
                    "percentage": att.percentage,
                    "issued_at": att.created_at.date().isoformat(),
                }
            )

    ats_score = 45
    if full_name and full_name != "الاسم الكامل":
        ats_score += 8
    if phone or email:
        ats_score += 7
    if required_keywords:
        ats_score += int(round((len(matched_kw) / len(required_keywords)) * 28))
    if certs:
        ats_score += 12
    ats_score = min(99, ats_score)

    title_has_en = bool(target_en and target_en.lower() in target_title.lower())
    role_display = target_title if title_has_en or not target_en else f"{target_title} ({target_en})"
    headline_display = target_title if title_has_en or not target_en else f"{target_title} | {target_en}"

    auto_summary = payload.summary.strip() or (
        f"متخصص طموح في مجال {role_display}، حاصل على {education}. "
        f"أمتلك خبرة عملية في {', '.join((user_skill_labels or [l['name'] for l in career['languages'][:3]])[:4])}، "
        f"وأسعى للمساهمة في بناء حلول عملية عالية الجودة ضمن فريق احترافي."
    )

    default_projects = [
        f"مشروع عملي متكامل في {target_en} باستخدام {', '.join(career['frameworks_tools'][:2])} مع توثيق كامل على GitHub.",
        f"تطبيق عملي يغطي متطلبات {career['roadmap'][0]['title']} و{career['roadmap'][1]['title'] if len(career['roadmap']) > 1 else 'أفضل الممارسات'}.",
    ]
    projects = [p.strip() for p in (payload.projects or []) if p.strip()] or default_projects
    experience = [e.strip() for e in (payload.experience_items or []) if e.strip()] or [
        f"تدريب عملي ومشاريع تطبيقية في {career['category']} — تطبيق معايير الجودة والعمل الجماعي.",
    ]

    final_skills = list(dict.fromkeys(user_skill_labels + [l["name"] for l in career["languages"][:4]]))

    return {
        "target_career_id": career["id"],
        "target_title": target_title,
        "target_title_en": target_en,
        "ats_score": ats_score,
        "matched_keywords": matched_kw,
        "recommended_keywords": recommended_kw[:6],
        "cv": {
            "full_name": full_name,
            "headline": headline_display,
            "email": email,
            "phone": phone,
            "city": city,
            "education": education,
            "linkedin_url": linkedin,
            "github_url": github,
            "summary": auto_summary,
            "skills": final_skills,
            "projects": projects,
            "experience": experience,
            "verified_certificates": certs,
        },
    }
