"""
مركز إدارة النظام والصلاحيات ومراقبة الأنشطة (RULE BRIDGE 4.2 Admin Command Center).

يوفر لمدير النظام العام (role == "admin") رؤية شاملة وتحكمًا كاملًا:
  - إحصائيات المستخدمين المسجلين (إجمالي، باحثون، مسؤولو توظيف، أدمن، نشطون، موقوفون، مسجلون اليوم)
  - الجلسات النشطة حاليًا، التقديمات، الاختبارات وشهادات QR، استفسارات AI، والوظائف
  - جدول شامل للمستخدمين مع تاريخ التسجيل وآخر دخول وعدد مرات الدخول وسجل أنشطة كل مستخدم
  - تغيير صلاحية أي مستخدم (job_seeker / recruiter / admin)، إيقاف/تفعيل الحساب مع إلغاء الجلسات فورًا
  - إنشاء مستخدم أو أدمن جديد مباشرة من لوحة الإدارة
  - سجل أنشطة حي شامل (مين دخل وعمل إيه؟) مع فلترة وبحث وتصدير Excel CSV بترميز UTF-8 BOM
"""

from __future__ import annotations

import csv
import io
import json
import secrets
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..auth import hash_password
from ..constants import ACTION_LABELS
from ..models import (
    AuditEvent,
    CompanyProfile,
    ExamAttempt,
    JobApplication,
    JobPosting,
    SavedJob,
    UserProfile,
    UserSession,
    utcnow,
)
from . import audit
from .profiles import EDU_MAP, ROLE_LABELS, _format_profile


def _parse_details(raw: str) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _format_audit_row(ev: AuditEvent) -> Dict[str, Any]:
    return {
        "id": ev.id,
        "ts": ev.ts.isoformat() + "Z",
        "actor": ev.actor,
        "action": ev.action,
        "action_label": ACTION_LABELS.get(ev.action, ev.action),
        "entity_type": ev.entity_type,
        "entity_id": ev.entity_id,
        "summary": ev.summary,
        "details": _parse_details(ev.details),
    }


def get_admin_overview(db: Session) -> Dict[str, Any]:
    now = utcnow()
    day_start = datetime(now.year, now.month, now.day)

    users = db.scalars(select(UserProfile).order_by(UserProfile.created_at.desc())).all()
    total_users = len(users)
    seekers_cnt = sum(1 for u in users if u.role == "job_seeker")
    recruiters_cnt = sum(1 for u in users if u.role == "recruiter")
    admins_cnt = sum(1 for u in users if u.role == "admin")
    active_users_cnt = sum(1 for u in users if getattr(u, "is_active", True))
    suspended_cnt = total_users - active_users_cnt
    new_today_cnt = sum(1 for u in users if u.created_at >= day_start)
    logged_in_today_cnt = sum(
        1 for u in users if getattr(u, "last_login_at", None) and u.last_login_at >= day_start
    )

    active_sessions = (
        db.scalar(select(func.count()).select_from(UserSession).where(UserSession.expires_at > now)) or 0
    )
    total_jobs = db.scalar(select(func.count()).select_from(JobPosting).where(JobPosting.is_active.is_(True))) or 0
    total_companies = db.scalar(select(func.count()).select_from(CompanyProfile)) or 0
    total_apps = db.scalar(select(func.count()).select_from(JobApplication)) or 0
    total_exams = db.scalar(select(func.count()).select_from(ExamAttempt)) or 0
    passed_exams = (
        db.scalar(select(func.count()).select_from(ExamAttempt).where(ExamAttempt.passed.is_(True))) or 0
    )

    all_events = db.scalars(select(AuditEvent).order_by(AuditEvent.ts.desc(), AuditEvent.id.desc()).limit(500)).all()
    total_events = db.scalar(select(func.count()).select_from(AuditEvent)) or 0
    events_today = (
        db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.ts >= day_start)) or 0
    )
    ai_questions_cnt = (
        db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action == "ai_question_asked")) or 0
    )

    action_counts = Counter(e.action for e in all_events)
    activity_breakdown = [
        {
            "action": act,
            "label": ACTION_LABELS.get(act, act),
            "count": cnt,
        }
        for act, cnt in action_counts.most_common(10)
    ]

    actor_counts = Counter(e.actor for e in all_events if e.actor and e.actor not in {"system", "نظام التأسيس التلقائي"})
    top_active_users = [
        {"actor": act, "events_count": cnt}
        for act, cnt in actor_counts.most_common(6)
    ]

    return {
        "kpis": {
            "total_users": total_users,
            "job_seekers_count": seekers_cnt,
            "recruiters_count": recruiters_cnt,
            "admins_count": admins_cnt,
            "active_users_count": active_users_cnt,
            "suspended_users_count": suspended_cnt,
            "new_today_count": new_today_cnt,
            "logged_in_today_count": logged_in_today_cnt,
            "active_sessions_count": active_sessions,
            "total_jobs": total_jobs,
            "total_companies": total_companies,
            "total_applications": total_apps,
            "total_exams": total_exams,
            "passed_exams": passed_exams,
            "total_audit_events": total_events,
            "events_today": events_today,
            "ai_questions_count": ai_questions_cnt,
        },
        "activity_breakdown": activity_breakdown,
        "top_active_users": top_active_users,
        "recent_activity": [_format_audit_row(e) for e in all_events[:18]],
    }


def list_admin_users(
    db: Session,
    q: str = "",
    role: str = "",
    status: str = "",
) -> Dict[str, Any]:
    users = db.scalars(select(UserProfile).order_by(UserProfile.created_at.desc())).all()

    apps_by_uid: Dict[str, int] = defaultdict(int)
    for app in db.scalars(select(JobApplication)).all():
        if app.profile_id:
            apps_by_uid[app.profile_id] += 1

    exams_by_uid: Dict[str, int] = defaultdict(int)
    passed_by_uid: Dict[str, int] = defaultdict(int)
    for ex in db.scalars(select(ExamAttempt)).all():
        if ex.profile_id:
            exams_by_uid[ex.profile_id] += 1
            if ex.passed:
                passed_by_uid[ex.profile_id] += 1

    saved_by_uid: Dict[str, int] = defaultdict(int)
    for sv in db.scalars(select(SavedJob)).all():
        saved_by_uid[sv.profile_id] += 1

    now = utcnow()
    active_sess_uids = {
        s.user_id
        for s in db.scalars(select(UserSession).where(UserSession.expires_at > now)).all()
    }

    events = db.scalars(select(AuditEvent).order_by(AuditEvent.ts.desc(), AuditEvent.id.desc()).limit(1000)).all()
    activity_count_by_email: Dict[str, int] = defaultdict(int)
    last_action_by_email: Dict[str, Dict[str, Any]] = {}
    for ev in events:
        actor_low = (ev.actor or "").lower()
        det = _parse_details(ev.details)
        em = str(det.get("email") or "").lower()
        keys = set()
        if em:
            keys.add(em)
        for u in users:
            u_em = (u.email or "").lower()
            if u_em and (u_em in actor_low or ev.entity_id == u.id):
                keys.add(u_em)
        for k in keys:
            activity_count_by_email[k] += 1
            if k not in last_action_by_email:
                last_action_by_email[k] = {
                    "summary": ev.summary,
                    "action_label": ACTION_LABELS.get(ev.action, ev.action),
                    "ts": ev.ts.isoformat() + "Z",
                }

    needle = (q or "").strip().lower()
    role_f = (role or "").strip().lower()
    status_f = (status or "").strip().lower()

    items: List[Dict[str, Any]] = []
    for u in users:
        u_active = bool(getattr(u, "is_active", True))
        if role_f and u.role != role_f:
            continue
        if status_f == "active" and not u_active:
            continue
        if status_f == "suspended" and u_active:
            continue
        if needle:
            hay = f"{u.full_name} {u.email} {u.phone} {u.city} {u.company_name} {u.id}".lower()
            if needle not in hay:
                continue

        em_low = (u.email or "").lower()
        base = _format_profile(u)
        base.update(
            {
                "has_active_session": u.id in active_sess_uids,
                "applications_count": apps_by_uid.get(u.id, 0),
                "exams_count": exams_by_uid.get(u.id, 0),
                "passed_exams_count": passed_by_uid.get(u.id, 0),
                "saved_jobs_count": saved_by_uid.get(u.id, 0),
                "activity_count": activity_count_by_email.get(em_low, 0),
                "last_action": last_action_by_email.get(em_low),
            }
        )
        items.append(base)

    return {"count": len(items), "users": items}


def get_user_activity_timeline(db: Session, user_id: str, limit: int = 80) -> Dict[str, Any]:
    user = db.get(UserProfile, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="الحساب غير موجود.")

    em_low = (user.email or "").lower()
    all_events = db.scalars(
        select(AuditEvent).order_by(AuditEvent.ts.desc(), AuditEvent.id.desc()).limit(600)
    ).all()
    matched: List[Dict[str, Any]] = []
    for ev in all_events:
        det = _parse_details(ev.details)
        det_em = str(det.get("email") or "").lower()
        if (
            ev.entity_id == user.id
            or (em_low and (em_low in (ev.actor or "").lower() or det_em == em_low))
            or det.get("user_id") == user.id
        ):
            matched.append(_format_audit_row(ev))
            if len(matched) >= limit:
                break

    apps = db.scalars(
        select(JobApplication)
        .where(JobApplication.profile_id == user.id)
        .order_by(JobApplication.created_at.desc())
        .limit(15)
    ).all()
    exams = db.scalars(
        select(ExamAttempt)
        .where(ExamAttempt.profile_id == user.id)
        .order_by(ExamAttempt.created_at.desc())
        .limit(15)
    ).all()

    return {
        "user": _format_profile(user),
        "events_count": len(matched),
        "events": matched,
        "applications": [
            {
                "id": a.id,
                "job_title": a.job_title,
                "company_name": a.company_name,
                "status": a.status,
                "created_at": a.created_at.isoformat() + "Z",
            }
            for a in apps
        ],
        "exams": [
            {
                "cert_code": ex.cert_code,
                "job_title": ex.job_title or ex.career_title,
                "percentage": ex.percentage,
                "passed": ex.passed,
                "issued_at": ex.created_at.isoformat() + "Z",
            }
            for ex in exams
        ],
    }


def admin_update_user(db: Session, user_id: str, payload, admin_user: UserProfile) -> Dict[str, Any]:
    target = db.get(UserProfile, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="الحساب غير موجود.")

    if target.id == admin_user.id:
        if payload.is_active is False:
            raise HTTPException(status_code=400, detail="لا يمكنك إيقاف حسابك الشخصي كمدير للنظام.")
        if payload.role is not None and payload.role != "admin":
            raise HTTPException(status_code=400, detail="لا يمكنك سحب صلاحية الأدمن من حسابك الحالي.")

    changes: List[str] = []
    if payload.role is not None and payload.role != target.role:
        old_role = ROLE_LABELS.get(target.role, target.role)
        new_role = ROLE_LABELS.get(payload.role, payload.role)
        target.role = payload.role
        changes.append(f"تغيير الصلاحية من {old_role} إلى {new_role}")

    if payload.is_active is not None and bool(payload.is_active) != bool(getattr(target, "is_active", True)):
        target.is_active = bool(payload.is_active)
        if not target.is_active:
            # إلغاء جميع جلسات المستخدم الموقوف فورًا
            db.execute(delete(UserSession).where(UserSession.user_id == target.id))
            changes.append("إيقاف الحساب وإلغاء الجلسات النشطة")
        else:
            changes.append("إعادة تفعيل الحساب")

    if payload.new_password:
        pwd_hash, pwd_salt = hash_password(payload.new_password)
        target.password_hash = pwd_hash
        target.password_salt = pwd_salt
        if target.id != admin_user.id:
            db.execute(delete(UserSession).where(UserSession.user_id == target.id))
        changes.append("تحديث كلمة المرور")

    if changes:
        audit.log(
            db,
            actor=f"{admin_user.full_name} ({admin_user.email})",
            action="admin_user_updated",
            entity_type="user",
            entity_id=target.id,
            summary=f"تحديث حساب {target.full_name} ({target.email}): {' · '.join(changes)}",
            details={"target_id": target.id, "email": target.email, "changes": changes},
        )
        db.commit()
        db.refresh(target)

    return _format_profile(target)


def admin_create_user(db: Session, payload, admin_user: UserProfile) -> Dict[str, Any]:
    email_clean = payload.email.strip().lower()
    if db.scalar(select(UserProfile).where(UserProfile.email == email_clean)) is not None:
        raise HTTPException(status_code=409, detail="يوجد حساب مسجّل بالفعل بهذا البريد الإلكتروني.")

    pid = f"USR-{secrets.token_hex(3).upper()}"
    while db.get(UserProfile, pid) is not None:
        pid = f"USR-{secrets.token_hex(3).upper()}"

    pwd_hash, pwd_salt = hash_password(payload.password)
    user = UserProfile(
        id=pid,
        role=payload.role,
        full_name=payload.full_name.strip(),
        email=email_clean,
        password_hash=pwd_hash,
        password_salt=pwd_salt,
        phone=(payload.phone or "").strip(),
        city=(payload.city or "القاهرة").strip(),
        education_code="cs_it",
        education_label=EDU_MAP.get("cs_it", ""),
        experience_level="junior",
        skills_json="[]",
        company_name=(payload.company_name or "").strip(),
        is_active=True,
        login_count=0,
    )
    db.add(user)
    audit.log(
        db,
        actor=f"{admin_user.full_name} ({admin_user.email})",
        action="admin_user_created",
        entity_type="user",
        entity_id=pid,
        summary=f"إنشاء حساب جديد من الإدارة: {user.full_name} ({ROLE_LABELS.get(user.role, user.role)})",
        details={"email": user.email, "role": user.role},
    )
    db.commit()
    db.refresh(user)
    return _format_profile(user)


def list_admin_activity(
    db: Session,
    q: str = "",
    action: str = "",
    limit: int = 150,
) -> Dict[str, Any]:
    stmt = select(AuditEvent)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    stmt = stmt.order_by(AuditEvent.ts.desc(), AuditEvent.id.desc())
    rows = db.scalars(stmt.limit(max(limit * 3, 400))).all()

    needle = (q or "").strip().lower()
    out: List[Dict[str, Any]] = []
    for ev in rows:
        if needle:
            hay = f"{ev.actor} {ev.summary} {ev.entity_id} {ev.details} {ACTION_LABELS.get(ev.action, ev.action)}".lower()
            if needle not in hay:
                continue
        out.append(_format_audit_row(ev))
        if len(out) >= limit:
            break

    return {
        "count": len(out),
        "available_actions": [
            {"code": k, "label": v}
            for k, v in ACTION_LABELS.items()
            if k in {
                "user_registered",
                "user_logged_in",
                "user_logged_out",
                "ai_question_asked",
                "docs_searched",
                "job_applied",
                "job_posted",
                "exam_submitted",
                "cv_generated",
                "onboarding_updated",
                "company_updated",
                "admin_user_created",
                "admin_user_updated",
            }
        ],
        "events": out,
    }


def export_admin_users_csv(db: Session) -> str:
    data = list_admin_users(db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "المعرّف",
            "الاسم الكامل",
            "البريد الإلكتروني",
            "الهاتف",
            "المدينة",
            "الصلاحية",
            "حالة الحساب",
            "مرات الدخول",
            "آخر دخول",
            "تاريخ التسجيل",
            "التقديمات",
            "الاختبارات",
            "إجمالي الأنشطة",
            "آخر نشاط",
        ]
    )
    for u in data["users"]:
        writer.writerow(
            [
                u["id"],
                u["full_name"],
                u["email"],
                u["phone"],
                u["city"],
                u["role_label"],
                "نشط" if u["is_active"] else "موقوف",
                u["login_count"],
                u["last_login_at"] or "لم يسجل دخول بعد",
                u["created_at"],
                u["applications_count"],
                u["exams_count"],
                u["activity_count"],
                (u["last_action"]["summary"] if u.get("last_action") else "—"),
            ]
        )
    return "\ufeff" + buf.getvalue()
