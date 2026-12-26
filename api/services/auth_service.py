"""
خدمة المصادقة وإدارة الجلسات والحسابات التجريبية (RULE BRIDGE 3.0 Auth Service).

تدعم:
- إنشاء حساب جديد حقيقي بكلمة مرور مشفرة PBKDF2-HMAC-SHA256
- تسجيل الدخول والتحقق من كلمة المرور وإصدار توكن Bearer لمدة 30 يومًا
- تسجيل الخروج وإلغاء الجلسة من قاعدة البيانات
- زرع حسابين تجريبيين جاهزين (باحث عن عمل + مسؤول توظيف) بشكل آمن ومتكرر (Idempotent)
"""

from __future__ import annotations

import json
import os
import secrets
from datetime import timedelta
from typing import Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import extract_bearer_token, generate_session_token, hash_password, verify_password
from ..models import UserProfile, UserSession, utcnow
from . import audit
from .notifications import count_unread_notifications, create_notification
from .profiles import EDU_MAP, ROLE_LABELS, _format_profile

SESSION_TTL_DAYS = 30

ADMIN_ROOT_ID = "USR-ADMIN-ROOT"
DEMO_SEEKER_ID = "USR-DEMO-SKR"
DEMO_RECRUITER_ID = "USR-DEMO-HR"

DEMO_ACCOUNTS: List[Dict] = [
    {
        "id": DEMO_SEEKER_ID,
        "role": "job_seeker",
        "full_name": "أحمد طارق محمد",
        "email": "seeker@rulebridge.eg",
        "password": "Seeker@123",
        "phone": "01012345678",
        "city": "القاهرة",
        "education_code": "cs_it",
        "education_label": "حاسبات ومعلومات / نظم معلومات",
        "experience_level": "student",
        "skills": ["html_css", "javascript", "react"],
        "is_student": True,
        "is_pwd": False,
        "pwd_needs": "",
        "company_name": "",
        "headline": "طالب حاسبات ومطور واجهات أمامية (React / JS)",
        "bio": "طالب مهتم بتطوير واجهات الويب التفاعلية وتطبيق معايير الأداء وإتاحة الوصول.",
    },
    {
        "id": DEMO_RECRUITER_ID,
        "role": "recruiter",
        "full_name": "سارة هاني — مسؤولة التوظيف",
        "email": "hr@paymob-demo.eg",
        "password": "Recruiter@123",
        "phone": "01098765432",
        "city": "القاهرة الجديدة",
        "education_code": "commerce_business",
        "education_label": "تجارة / إدارة أعمال / اقتصاد",
        "experience_level": "senior",
        "skills": ["hr_recruiting", "communication"],
        "is_student": False,
        "is_pwd": False,
        "pwd_needs": "",
        "company_name": "Paymob Egypt",
        "headline": "مسؤولة استقطاب المواهب — Paymob Egypt",
        "bio": "أقود توظيف فرق التكنولوجيا ودعم العملاء وتدريب الطلاب في Paymob Egypt.",
    },
]


def _admin_seed_spec() -> Dict:
    return {
        "id": ADMIN_ROOT_ID,
        "role": "admin",
        "full_name": (os.environ.get("RULEBRIDGE_ADMIN_NAME") or "إدارة النظام — RULE BRIDGE Admin").strip(),
        "email": (os.environ.get("RULEBRIDGE_ADMIN_EMAIL") or "admin@rulebridge.eg").strip().lower(),
        "password": (os.environ.get("RULEBRIDGE_ADMIN_PASSWORD") or "Admin@RuleBridge2026").strip(),
        "phone": "01000000000",
        "city": "القاهرة",
        "education_code": "cs_it",
        "education_label": "إدارة نظم المعلومات والمنصات الرقمية",
        "experience_level": "senior",
        "skills": ["hr_recruiting", "communication", "sql"],
        "is_student": False,
        "is_pwd": False,
        "pwd_needs": "",
        "company_name": "RULE BRIDGE HQ",
        "headline": "مدير النظام العام — لوحة التحكم والصلاحيات",
        "bio": "المسؤول العام عن إدارة حسابات المستخدمين والصلاحيات ومراقبة الأنشطة على منصة RULE BRIDGE.",
    }


def ensure_demo_accounts(db: Session) -> None:
    """يزرع حساب الأدمن الرئيسي وحسابَي التجربة بشكل آمن دون المساس بأي حسابات أخرى."""
    changed = False
    seed_list = [_admin_seed_spec()] + list(DEMO_ACCOUNTS)
    for acc in seed_list:
        existing = db.scalar(select(UserProfile).where(UserProfile.email == acc["email"]))
        if existing is None:
            existing = db.get(UserProfile, acc["id"])
        if existing is None:
            pwd_hash, pwd_salt = hash_password(acc["password"])
            prof = UserProfile(
                id=acc["id"],
                role=acc["role"],
                full_name=acc["full_name"],
                email=acc["email"],
                password_hash=pwd_hash,
                password_salt=pwd_salt,
                phone=acc["phone"],
                city=acc["city"],
                education_code=acc["education_code"],
                education_label=acc["education_label"],
                experience_level=acc["experience_level"],
                skills_json=json.dumps(acc["skills"], ensure_ascii=False),
                is_student=acc["is_student"],
                is_pwd=acc["is_pwd"],
                pwd_needs=acc["pwd_needs"],
                company_name=acc["company_name"],
                headline=acc["headline"],
                bio=acc["bio"],
                is_active=True,
                login_count=0,
            )
            db.add(prof)
            changed = True
        else:
            if not existing.password_hash or not existing.password_salt:
                pwd_hash, pwd_salt = hash_password(acc["password"])
                existing.password_hash = pwd_hash
                existing.password_salt = pwd_salt
                changed = True
            if acc["id"] == ADMIN_ROOT_ID:
                if existing.role != "admin" or not getattr(existing, "is_active", True):
                    existing.role = "admin"
                    existing.is_active = True
                    changed = True
                if os.environ.get("RULEBRIDGE_ADMIN_EMAIL") and existing.email != acc["email"]:
                    existing.email = acc["email"]
                    changed = True
                if os.environ.get("RULEBRIDGE_ADMIN_PASSWORD") and not verify_password(
                    acc["password"], existing.password_hash, existing.password_salt
                ):
                    pwd_hash, pwd_salt = hash_password(acc["password"])
                    existing.password_hash = pwd_hash
                    existing.password_salt = pwd_salt
                    changed = True
    if changed:
        db.commit()


def _create_session(db: Session, user_id: str) -> UserSession:
    token = generate_session_token()
    while db.get(UserSession, token) is not None:
        token = generate_session_token()
    expires = utcnow() + timedelta(days=SESSION_TTL_DAYS)
    sess = UserSession(token=token, user_id=user_id, expires_at=expires)
    db.add(sess)
    return sess


def _format_auth_user(db: Session, user: UserProfile) -> Dict:
    data = _format_profile(user)
    data["unread_notifications"] = count_unread_notifications(db, user.id)
    return data


def register_user(db: Session, payload) -> Dict:
    ensure_demo_accounts(db)
    email_clean = payload.email.strip().lower()
    existing = db.scalar(select(UserProfile).where(UserProfile.email == email_clean))
    if existing is not None and existing.password_hash:
        raise HTTPException(
            status_code=409,
            detail="هذا البريد الإلكتروني مسجّل بالفعل — يمكنك تسجيل الدخول مباشرة.",
        )

    edu_label = payload.education_label.strip() or EDU_MAP.get(payload.education_code, "")
    clean_skills: List[str] = []
    seen = set()
    for sk in payload.skills or []:
        s = sk.strip()
        if s and s not in seen:
            seen.add(s)
            clean_skills.append(s)

    pwd_hash, pwd_salt = hash_password(payload.password)

    if existing is None:
        pid = f"USR-{secrets.token_hex(3).upper()}"
        while db.get(UserProfile, pid) is not None:
            pid = f"USR-{secrets.token_hex(3).upper()}"
        user = UserProfile(
            id=pid,
            role=payload.role,
            full_name=payload.full_name.strip(),
            email=email_clean,
            password_hash=pwd_hash,
            password_salt=pwd_salt,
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
        db.add(user)
    else:
        # ترقية ملف قديم بدون كلمة مرور إلى حساب كامل محمي بكلمة مرور
        user = existing
        user.role = payload.role
        user.full_name = payload.full_name.strip()
        user.password_hash = pwd_hash
        user.password_salt = pwd_salt
        user.phone = payload.phone.strip() or user.phone
        user.city = payload.city.strip() or user.city
        user.education_code = payload.education_code or user.education_code
        user.education_label = edu_label or user.education_label
        user.experience_level = payload.experience_level or user.experience_level
        if clean_skills:
            user.skills_json = json.dumps(clean_skills, ensure_ascii=False)
        user.is_student = payload.is_student
        user.is_pwd = payload.is_pwd
        user.pwd_needs = payload.pwd_needs.strip()
        user.company_name = payload.company_name.strip()
        user.headline = payload.headline.strip()
        user.bio = payload.bio.strip()

    db.flush()
    user.is_active = True
    user.last_login_at = utcnow()
    user.login_count = int(user.login_count or 0) + 1
    sess = _create_session(db, user.id)
    welcome_body = (
        "يمكنك الآن نشر الوظائف والتدريبات ومتابعة قمع المتقدمين وتحديد مواعيد المقابلات."
        if user.role == "recruiter"
        else "ابدأ بتصفح الوظائف المناسبة، احفظ فرصك المفضلة، وتابع كورساتك وشهادات الـ QR من لوحة التحكم."
    )
    create_notification(
        db,
        profile_id=user.id,
        kind="welcome",
        title="مرحبًا بك في RULE BRIDGE 4.2",
        body=welcome_body,
        link="#/dashboard",
        commit=False,
    )
    audit.log(
        db,
        actor=f"{user.full_name} ({user.email})",
        action="user_registered",
        entity_type="user",
        entity_id=user.id,
        summary=f"إنشاء حساب جديد: {user.full_name} ({ROLE_LABELS.get(user.role, user.role)})",
        details={"email": user.email, "role": user.role, "city": user.city},
    )
    db.commit()
    db.refresh(user)
    return {
        "token": sess.token,
        "token_type": "bearer",
        "expires_at": sess.expires_at.isoformat() + "Z",
        "user": _format_auth_user(db, user),
    }


def login_user(db: Session, payload) -> Dict:
    ensure_demo_accounts(db)
    email_clean = payload.email.strip().lower()
    user = db.scalar(select(UserProfile).where(UserProfile.email == email_clean))
    if user is None or not verify_password(payload.password, user.password_hash, user.password_salt):
        raise HTTPException(
            status_code=401,
            detail="البريد الإلكتروني أو كلمة المرور غير صحيحة.",
        )
    if not getattr(user, "is_active", True):
        raise HTTPException(
            status_code=403,
            detail="تم إيقاف هذا الحساب مؤقتًا من قِبل إدارة النظام — تواصل مع الأدمن لإعادة التفعيل.",
        )

    user.last_login_at = utcnow()
    user.login_count = int(user.login_count or 0) + 1
    sess = _create_session(db, user.id)
    audit.log(
        db,
        actor=f"{user.full_name} ({user.email})",
        action="user_logged_in",
        entity_type="user",
        entity_id=user.id,
        summary=f"تسجيل دخول: {user.full_name} ({ROLE_LABELS.get(user.role, user.role)})",
        details={"email": user.email, "role": user.role, "login_count": user.login_count},
    )
    db.commit()
    return {
        "token": sess.token,
        "token_type": "bearer",
        "expires_at": sess.expires_at.isoformat() + "Z",
        "user": _format_auth_user(db, user),
    }


def logout_user(db: Session, authorization: Optional[str]) -> Dict:
    token = extract_bearer_token(authorization)
    if token:
        sess = db.get(UserSession, token)
        if sess is not None:
            user = db.get(UserProfile, sess.user_id)
            if user is not None:
                audit.log(
                    db,
                    actor=f"{user.full_name} ({user.email})",
                    action="user_logged_out",
                    entity_type="user",
                    entity_id=user.id,
                    summary=f"تسجيل خروج: {user.full_name}",
                    details={"email": user.email},
                )
            db.delete(sess)
            db.commit()
    return {"status": "logged_out"}


def get_me(db: Session, user: UserProfile) -> Dict:
    return _format_auth_user(db, user)
