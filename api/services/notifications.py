"""
خدمة الإشعارات الحقيقية للمنصة (Notifications Service).

تُسجّل وتُعرض إشعارات:
- تحديث حالة طلب التوظيف وتحديد موعد المقابلة أو رسالة مسؤول التوظيف
- وصول متقدم جديد لوظيفة مسؤول التوظيف
- صدور شهادة اجتياز موثّقة برمز QR
"""

from __future__ import annotations

from typing import Dict, List, Optional

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..models import Notification


def format_notification(item: Notification) -> Dict:
    return {
        "id": item.id,
        "profile_id": item.profile_id,
        "kind": item.kind,
        "title": item.title,
        "body": item.body,
        "link": item.link,
        "is_read": item.is_read,
        "created_at": item.created_at.isoformat() + "Z",
    }


def create_notification(
    db: Session,
    profile_id: Optional[str],
    kind: str,
    title: str,
    body: str = "",
    link: str = "#/dashboard",
    commit: bool = False,
) -> Optional[Notification]:
    if not profile_id:
        return None
    note = Notification(
        profile_id=profile_id,
        kind=kind,
        title=title.strip()[:200],
        body=body.strip(),
        link=link.strip()[:200],
        is_read=False,
    )
    db.add(note)
    if commit:
        db.commit()
        db.refresh(note)
    return note


def count_unread_notifications(db: Session, profile_id: Optional[str]) -> int:
    if not profile_id:
        return 0
    val = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.profile_id == profile_id,
            Notification.is_read.is_(False),
        )
    )
    return int(val or 0)


def list_notifications(db: Session, profile_id: Optional[str], limit: int = 20) -> Dict:
    if not profile_id:
        return {"unread_count": 0, "notifications": []}
    rows = db.scalars(
        select(Notification)
        .where(Notification.profile_id == profile_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    ).all()
    unread = count_unread_notifications(db, profile_id)
    return {
        "unread_count": unread,
        "notifications": [format_notification(r) for r in rows],
    }


def mark_all_read(db: Session, profile_id: Optional[str]) -> Dict:
    if not profile_id:
        return {"status": "ok", "unread_count": 0}
    db.execute(
        update(Notification)
        .where(Notification.profile_id == profile_id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return {"status": "ok", "unread_count": 0}
