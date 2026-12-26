"""
خدمة لوحة التحكم التنفيذية الذكية حسب الدور (Executive Role-Aware Dashboard — RULE BRIDGE 3.0).

تدعم 3 أوضاع متكاملة:
1) باحث عن عمل (job_seeker): مؤشر الجاهزية، طلبات التوظيف ومواعيد المقابلات، المفضلة، تقدم الكورسات، شهادات QR، ترشيحات مخصصة، والإشعارات.
2) مسؤول توظيف (recruiter): الوظائف المنشورة، المشاهدات الحقيقية، قمع المتقدمين (Funnel)، أحدث المتقدمين، والإشعارات.
3) زائر (guest): مؤشرات السوق المصري، توزيع الوظائف حسب التخصص للرسم البياني SVG، أبرز الوظائف والتدريبات المجانية، وخيارات الدخول التجريبي السريع.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CompanyProfile, ExamAttempt, JobApplication, JobPosting, OnboardingTask, RuleVersion, UserProfile
from .careers import CAREER_PROFILES, get_career
from .courses import get_course_progress
from .enterprise import (
    count_custom_questions_by_job,
    ensure_seeded_companies,
    get_company_for_recruiter,
    get_onboarding_checklist,
    list_ranked_candidates,
)
from .jobs import (
    _format_job,
    _format_job_application,
    _user_saved_and_applied_sets,
    list_saved_jobs,
)
from .notifications import list_notifications
from .profiles import _format_profile
from .smart_search import SMART_BLUEPRINTS


def _compute_market_stats(db: Session, active_jobs: List[JobPosting]) -> Dict:
    total = len(active_jobs)
    cat_counts: Counter = Counter()
    for job in active_jobs:
        career = get_career(job.career_id)
        cat = career["category"] if career else "تكنولوجيا وأعمال"
        cat_counts[cat] += 1

    jobs_by_category = [
        {
            "category": cat,
            "count": cnt,
            "percent": int(round((cnt / max(1, total)) * 100)),
        }
        for cat, cnt in cat_counts.most_common()
    ]

    certs_issued = int(
        db.scalar(select(func.count(ExamAttempt.cert_code)).where(ExamAttempt.passed.is_(True))) or 0
    )
    current_rules_count = int(
        db.scalar(select(func.count(RuleVersion.id)).where(RuleVersion.status == "current")) or 0
    )
    official_docs_count = current_rules_count + len(SMART_BLUEPRINTS)
    verified_companies_count = int(
        db.scalar(select(func.count(CompanyProfile.id)).where(CompanyProfile.verified.is_(True))) or 0
    )

    return {
        "total_jobs": total,
        "student_jobs": sum(1 for r in active_jobs if r.is_student_friendly),
        "remote_jobs": sum(1 for r in active_jobs if r.is_remote or r.work_mode == "remote"),
        "pwd_jobs": sum(1 for r in active_jobs if r.is_pwd_friendly),
        "free_trainings": sum(1 for r in active_jobs if r.is_free_training),
        "total_careers": len(CAREER_PROFILES),
        "total_certificates_issued": certs_issued,
        "official_docs_count": official_docs_count,
        "verified_companies_count": verified_companies_count,
        "jobs_by_category": jobs_by_category,
    }


def _format_cert_summary(att: ExamAttempt, verify_origin: str) -> Dict:
    base = (verify_origin or "http://127.0.0.1:8501").rstrip("/")
    return {
        "cert_code": att.cert_code,
        "career_id": att.career_id,
        "career_title": att.career_title,
        "job_id": att.job_id,
        "job_title": att.job_title or att.career_title,
        "score": att.score,
        "total_questions": att.total_questions,
        "percentage": att.percentage,
        "passed": att.passed,
        "issued_at": att.created_at.isoformat() + "Z",
        "verify_url": f"{base}/#/verify/{att.cert_code}",
    }


def get_dashboard(
    db: Session,
    current_user: Optional[UserProfile] = None,
    profile_id: Optional[str] = None,
    verify_origin: str = "http://127.0.0.1:8501",
) -> Dict:
    ensure_seeded_companies(db)

    active_jobs = list(
        db.scalars(
            select(JobPosting)
            .where(JobPosting.is_active.is_(True))
            .order_by(JobPosting.created_at.desc(), JobPosting.id.asc())
        ).all()
    )
    market_stats = _compute_market_stats(db, active_jobs)

    user = current_user
    if user is None and profile_id:
        user = db.get(UserProfile, profile_id)

    if user is None:
        featured_jobs = [
            _format_job(j, include_roadmap=False)
            for j in active_jobs
            if not j.is_free_training
        ][:4]
        featured_trainings = [
            _format_job(j, include_roadmap=False)
            for j in active_jobs
            if j.is_free_training
        ][:4]
        return {
            "mode": "guest",
            "user": None,
            "market_stats": market_stats,
            "guest_overview": {
                "featured_jobs": featured_jobs,
                "featured_trainings": featured_trainings,
                "demo_accounts": [
                    {
                        "role": "job_seeker",
                        "email": "seeker@rulebridge.eg",
                        "label": "حساب تجريبي: باحث عن عمل (أحمد طارق)",
                    },
                    {
                        "role": "recruiter",
                        "email": "hr@paymob-demo.eg",
                        "label": "حساب تجريبي: مسؤول توظيف (Paymob Egypt)",
                    },
                ],
            },
        }

    notif_data = list_notifications(db, user.id, limit=10)
    user_payload = _format_profile(user)
    user_payload["unread_notifications"] = notif_data["unread_count"]

    if user.role in {"recruiter", "admin"}:
        stmt_jobs = select(JobPosting).order_by(JobPosting.created_at.desc(), JobPosting.id.asc())
        if user.role == "recruiter":
            stmt_jobs = stmt_jobs.where(JobPosting.posted_by_profile_id == user.id)
        my_jobs_rows = list(db.scalars(stmt_jobs).all())
        my_job_ids = [j.id for j in my_jobs_rows]

        my_apps: List[JobApplication] = []
        if my_job_ids:
            my_apps = list(
                db.scalars(
                    select(JobApplication)
                    .where(JobApplication.job_id.in_(my_job_ids))
                    .order_by(JobApplication.created_at.desc())
                    .limit(100)
                ).all()
            )

        apps_by_job: Dict[str, List[JobApplication]] = {}
        funnel = {
            "submitted": 0,
            "reviewed": 0,
            "shortlisted": 0,
            "accepted": 0,
            "rejected": 0,
        }
        for app_row in my_apps:
            apps_by_job.setdefault(app_row.job_id, []).append(app_row)
            if app_row.status in funnel:
                funnel[app_row.status] += 1

        custom_q_counts = count_custom_questions_by_job(db, my_job_ids)
        my_jobs_formatted = []
        total_views = 0
        for j in my_jobs_rows:
            j_apps = apps_by_job.get(j.id, [])
            views = int(j.views_count or 0)
            total_views += views
            item = _format_job(j, include_roadmap=False)
            item["applicants_count"] = len(j_apps)
            item["shortlisted_count"] = sum(1 for a in j_apps if a.status in ("shortlisted", "accepted"))
            item["custom_questions_count"] = custom_q_counts.get(j.id, 0)
            my_jobs_formatted.append(item)

        my_company = get_company_for_recruiter(db, user.id)
        ranked_applicants = list_ranked_candidates(db, recruiter_user=user)["candidates"]

        return {
            "mode": "recruiter",
            "user": user_payload,
            "market_stats": market_stats,
            "recruiter_stats": {
                "posted_jobs_count": len(my_jobs_rows),
                "active_jobs_count": sum(1 for j in my_jobs_rows if j.is_active),
                "total_views": total_views,
                "total_applicants": len(my_apps),
                "funnel": funnel,
                "my_company": my_company,
                "my_jobs": my_jobs_formatted,
                "recent_applicants": [_format_job_application(a) for a in my_apps[:15]],
                "ranked_applicants": ranked_applicants,
                "notifications": notif_data["notifications"],
                "unread_notifications": notif_data["unread_count"],
            },
        }

    # وضع الباحث عن عمل (job_seeker)
    user_skills = set(json.loads(user.skills_json or "[]"))
    saved_ids, applied_ids = _user_saved_and_applied_sets(db, profile_id=user.id, user_email=user.email)

    app_rows = list(
        db.scalars(
            select(JobApplication)
            .where(JobApplication.profile_id == user.id)
            .order_by(JobApplication.created_at.desc())
            .limit(50)
        ).all()
    )
    applications = [_format_job_application(a) for a in app_rows]
    shortlisted_count = sum(1 for a in app_rows if a.status in ("shortlisted", "accepted"))

    # مسوغات التعيين الحية لأي طلب مرشّح أو مقبول (أو مُفعّل له مسوغات)
    app_ids_all = [a.id for a in app_rows]
    initialized_app_ids = set()
    if app_ids_all:
        initialized_app_ids = set(
            db.scalars(
                select(OnboardingTask.application_id)
                .where(OnboardingTask.application_id.in_(app_ids_all))
                .distinct()
            ).all()
        )
    onboarding_checklists: List[Dict] = []
    for a in app_rows:
        if a.status in ("shortlisted", "accepted") or a.id in initialized_app_ids:
            onboarding_checklists.append(
                get_onboarding_checklist(
                    db,
                    a.id,
                    auto_init=(a.status in ("shortlisted", "accepted")),
                )
            )

    saved_data = list_saved_jobs(db, user.id)
    course_data = get_course_progress(db, user.id)

    cert_rows = list(
        db.scalars(
            select(ExamAttempt)
            .where(ExamAttempt.profile_id == user.id)
            .order_by(ExamAttempt.created_at.desc())
            .limit(20)
        ).all()
    )
    certificates = [_format_cert_summary(c, verify_origin) for c in cert_rows]
    passed_certs_count = sum(1 for c in cert_rows if c.passed)

    # ترشيح أفضل 4 وظائف مرتبة بنسبة التطابق مع مهارات المستخدم
    scored_recs: List[Tuple[int, Dict]] = []
    for j in active_jobs:
        if j.is_free_training:
            continue
        formatted = _format_job(
            j,
            include_roadmap=False,
            user_skills=user_skills or None,
            saved_job_ids=saved_ids,
            applied_job_ids=applied_ids,
        )
        rank = formatted["match_percent"] or 35
        if user.is_student and j.is_student_friendly:
            rank += 8
        if user.is_pwd and j.is_pwd_friendly:
            rank += 10
        if j.id in applied_ids:
            rank -= 20
        scored_recs.append((rank, formatted))
    scored_recs.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    recommended_jobs = [item for _, item in scored_recs[:4]]

    # حساب مؤشر جاهزية المسار المهني (0 - 100%)
    readiness = 15
    if user.full_name and user.city and user.education_code:
        readiness += 10
    readiness += min(25, len(user_skills) * 6)
    readiness += min(25, passed_certs_count * 15)
    readiness += min(15, course_data["total_completed"] * 4)
    readiness += min(10, len(app_rows) * 4 + (4 if (user.linkedin_url or user.github_url) else 0))
    readiness_score = min(100, readiness)

    return {
        "mode": "job_seeker",
        "user": user_payload,
        "market_stats": market_stats,
        "personal": {
            "readiness_score": readiness_score,
            "applied_count": len(applications),
            "shortlisted_count": shortlisted_count,
            "saved_jobs_count": saved_data["count"],
            "completed_skills_count": course_data["total_completed"],
            "passed_certs_count": passed_certs_count,
            "applications": applications,
            "onboarding_checklists": onboarding_checklists,
            "saved_jobs": saved_data["jobs"],
            "certificates": certificates,
            "recommended_jobs": recommended_jobs,
            "course_progress": course_data["progress"],
            "notifications": notif_data["notifications"],
            "unread_notifications": notif_data["unread_count"],
        },
    }
