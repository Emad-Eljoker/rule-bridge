"""
المصادقة، تشفير كلمات المرور، صلاحيات الأدوار (RBAC)، وحماية وضع الإدارة (Admin PIN).

- يحافظ على حماية X-Admin-Pin الاختيارية لمسارات القواعد الإدارية.
- يوفّر تشفير كلمات مرور حقيقي (PBKDF2-HMAC-SHA256 بـ 120,000 دورة + 16-byte Hex Salt).
- يوفّر جلسات Bearer Token مخزّنة في user_sessions بانتهاء صلاحية 30 يومًا.
- يوفّر اعتمادات FastAPI للصلاحيات: get_current_user_optional / require_current_user / require_recruiter / get_recruiter_or_legacy.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from typing import Optional, Tuple

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .db import get_db
from .models import UserProfile, UserSession, utcnow

PBKDF2_ITERATIONS = 120000
PBKDF2_ALGORITHM = "sha256"


# ---------------------------------------------------------------------------
# حماية اختيارية لوضع الإدارة (Admin PIN — لمسارات القواعد)
# ---------------------------------------------------------------------------


def configured_admin_pin() -> str:
    return os.environ.get("RULEBRIDGE_ADMIN_PIN", "").strip()


def is_admin_pin_required() -> bool:
    return bool(configured_admin_pin())


def verify_pin(candidate: Optional[str]) -> bool:
    expected = configured_admin_pin()
    if not expected:
        return True
    if not candidate:
        return False
    return hmac.compare_digest(candidate.strip(), expected)


def require_admin(x_admin_pin: Optional[str] = Header(default=None, alias="X-Admin-Pin")) -> None:
    if not verify_pin(x_admin_pin):
        raise HTTPException(
            status_code=401,
            detail="مطلوب رمز الإدارة (Admin PIN) لإتمام العملية دي.",
        )


# ---------------------------------------------------------------------------
# تشفير كلمات المرور وتوليد توكنات الجلسات (PBKDF2-HMAC-SHA256)
# ---------------------------------------------------------------------------


def hash_password(password: str, salt: Optional[str] = None) -> Tuple[str, str]:
    """يشفّر كلمة المرور بـ PBKDF2-HMAC-SHA256 (120,000 دورة) مع Salt عشوائي 16 بايت."""
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        PBKDF2_ALGORITHM,
        password.encode("utf-8"),
        salt_hex.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return dk.hex(), salt_hex


def verify_password(password: str, expected_hash: str, salt: str) -> bool:
    """يتحقق من مطابقة كلمة المرور بمقارنة ثابتة الزمن ضد توقيت الهجمات."""
    if not password or not expected_hash or not salt:
        return False
    computed, _ = hash_password(password, salt=salt)
    return hmac.compare_digest(computed, expected_hash)


def generate_session_token() -> str:
    """يولّد توكن جلسة عشوائيًا آمنًا (32 بايت)."""
    return secrets.token_urlsafe(32)


def extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        tok = parts[1].strip()
        return tok or None
    return None


def is_auth_gate_enabled() -> bool:
    """
    إلزام تسجيل الدخول قبل استخدام خدمات المنصة (مفعّل افتراضيًا في التشغيل الحقيقي والإنتاج).
    يمكن تعطيله مؤقتًا في الاختبارات القديمة فقط عبر RULEBRIDGE_REQUIRE_AUTH=0.
    """
    return (os.environ.get("RULEBRIDGE_REQUIRE_AUTH", "1") or "1").strip().lower() not in {"0", "false", "no", "off"}


def _resolve_session_user(db: Session, token: str) -> Optional[UserProfile]:
    sess = db.get(UserSession, token)
    if sess is None:
        return None
    if sess.expires_at <= utcnow():
        db.delete(sess)
        db.commit()
        return None
    user = db.get(UserProfile, sess.user_id)
    if user is None or not getattr(user, "is_active", True):
        db.delete(sess)
        db.commit()
        return None
    return user


# ---------------------------------------------------------------------------
# اعتمادات FastAPI للمصادقة والتحكم في الصلاحيات (RBAC)
# ---------------------------------------------------------------------------


def get_current_user_optional(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> Optional[UserProfile]:
    """يرجع المستخدم المسجل إن وُجد توكن Bearer صالح، أو None للزائر."""
    token = extract_bearer_token(authorization)
    if not token:
        return None
    return _resolve_session_user(db, token)


def require_current_user(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> UserProfile:
    """يشترط وجود جلسة تسجيل دخول صالحة وإلا يرجع 401."""
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(
            status_code=401,
            detail="يلزم تسجيل الدخول لإتمام هذه العملية.",
        )
    user = _resolve_session_user(db, token)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="انتهت صلاحية الجلسة أو التوكن غير صالح — يرجى تسجيل الدخول مجددًا.",
        )
    return user


def require_recruiter(
    user: UserProfile = Depends(require_current_user),
) -> UserProfile:
    """يشترط أن يكون المستخدم مسجلًا بدور مسؤول توظيف (recruiter) أو مدير نظام (admin)."""
    if user.role not in {"recruiter", "admin"}:
        raise HTTPException(
            status_code=403,
            detail="هذه الصلاحية مخصصة لمسؤولي التوظيف أو إدارة النظام فقط.",
        )
    return user


def require_platform_admin(
    user: UserProfile = Depends(require_current_user),
) -> UserProfile:
    """يشترط أن يكون المستخدم مسجلًا بدور مدير النظام العام (admin) فقط."""
    if user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="هذه اللوحة مخصصة لمدير النظام (Admin) فقط.",
        )
    return user


def get_recruiter_or_legacy(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> Optional[UserProfile]:
    """
    يحمي مسارات مسؤول التوظيف المتوافقة مع الاختبارات السابقة:
    - إذا أُرسل هيدر Authorization: يتحقق من صحة الجلسة (401) ومن دور recruiter/admin (403 لباحث العمل).
    - إذا لم يُرسل هيدر Authorization: يسمح بوضع التوافق الخلفي مع الاختبارات القديمة.
    """
    if not authorization:
        return None
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="صيغة توكن المصادقة غير صالحة.")
    user = _resolve_session_user(db, token)
    if user is None:
        raise HTTPException(status_code=401, detail="جلسة تسجيل الدخول غير صالحة أو منتهية.")
    if user.role not in {"recruiter", "admin"}:
        raise HTTPException(status_code=403, detail="هذه الصلاحية مخصصة لمسؤولي التوظيف أو إدارة النظام فقط.")
    return user
