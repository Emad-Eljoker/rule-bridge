"""مقارنة إصدارين من نفس القاعدة: إيه اللي اتضاف، واتشال، واتغير."""

from __future__ import annotations

from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..constants import OP_LABELS, RISK_LABELS
from ..models import Requirement, RuleVersion

FIELD_LABELS = {
    "title": "عنوان القاعدة",
    "service": "الخدمة",
    "summary": "الوصف",
    "source_name": "المصدر",
    "source_url": "رابط المصدر",
    "source_date": "تاريخ المصدر",
    "effective_date": "تاريخ السريان",
    "expiry_date": "تاريخ الانتهاء",
    "risk_level": "درجة الخطورة",
}


def _as_text(value, field: Optional[str] = None) -> str:
    if value is None or value == "":
        return "—"
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if field == "risk_level" and isinstance(value, str) and value in RISK_LABELS:
        return RISK_LABELS[value]
    return str(value)


def _requirement_text(req: Requirement) -> str:
    """وصف القيمة بس، من غير اسم المتطلب (الاسم بيظهر في عمود لوحده)."""
    if req.kind == "document":
        return OP_LABELS.get(req.op, req.op)
    if req.op == "equals":
        if req.value_text not in (None, ""):
            return "= " + str(req.value_text)
        if req.value_num is not None:
            return f"= {req.value_num:g}"
        return "= —"
    if req.value_num is None:
        return OP_LABELS.get(req.op, req.op)
    return f"{OP_LABELS.get(req.op, req.op)} {req.value_num:g}"


def diff_versions(db: Session, rule_id: str, from_version_no: int, to_version_no: int) -> dict:
    versions = db.scalars(
        select(RuleVersion)
        .where(RuleVersion.rule_id == rule_id)
        .options(selectinload(RuleVersion.requirements))
    ).all()
    by_no = {v.version_no: v for v in versions}
    old = by_no.get(from_version_no)
    new = by_no.get(to_version_no)
    if not old or not new:
        raise HTTPException(status_code=404, detail="أحد الإصدارين غير موجود")

    fields = []
    for field, label in FIELD_LABELS.items():
        old_value = getattr(old, field)
        new_value = getattr(new, field)
        if old_value != new_value:
            fields.append(
                {
                    "field": field,
                    "label": label,
                    "old": _as_text(old_value, field),
                    "new": _as_text(new_value, field),
                }
            )

    old_reqs = {(r.kind, r.key): r for r in old.requirements}
    new_reqs = {(r.kind, r.key): r for r in new.requirements}

    added, removed, changed = [], [], []
    for token, req in new_reqs.items():
        if token not in old_reqs:
            added.append(
                {
                    "kind": req.kind,
                    "key": req.key,
                    "label": req.label,
                    "old": None,
                    "new": _requirement_text(req),
                }
            )
    for token, req in old_reqs.items():
        if token not in new_reqs:
            removed.append(
                {
                    "kind": req.kind,
                    "key": req.key,
                    "label": req.label,
                    "old": _requirement_text(req),
                    "new": None,
                }
            )
    for token, req in new_reqs.items():
        previous = old_reqs.get(token)
        if previous and (
            previous.op != req.op
            or previous.value_num != req.value_num
            or previous.value_text != req.value_text
            or previous.label != req.label
        ):
            old_text = _requirement_text(previous)
            new_text = _requirement_text(req)
            if previous.label != req.label and old_text == new_text:
                old_text = f"{previous.label} ({old_text})"
                new_text = f"{req.label} ({new_text})"
            changed.append(
                {
                    "kind": req.kind,
                    "key": req.key,
                    "label": req.label,
                    "old": old_text,
                    "new": new_text,
                }
            )

    parts = []
    if added:
        parts.append(f"متطلبات جديدة ({len(added)})")
    if removed:
        parts.append(f"متطلبات اتشالت ({len(removed)})")
    if changed:
        parts.append(f"متطلبات اتغيرت ({len(changed)})")
    if fields:
        parts.append(f"حقول اتغيرت ({len(fields)})")
    summary = "، ".join(parts) if parts else "مفيش أي فرق بين الإصدارين"

    return {
        "rule_id": rule_id,
        "from_version": from_version_no,
        "to_version": to_version_no,
        "from_version_id": old.id,
        "to_version_id": new.id,
        "fields": fields,
        "added": added,
        "removed": removed,
        "changed": changed,
        "summary": summary,
        "has_changes": bool(fields or added or removed or changed),
    }
