"""منطق القواعد والإصدارات: الإنشاء، التعديل، الاعتماد، والتحويل لصيغة JSON."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import date
from typing import Dict, List, Optional, Set, Tuple

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..constants import ACTION_LABELS, DOMAINS, DOMAIN_LABELS, STATUS_LABELS
from ..models import (
    Application,
    AuditEvent,
    Dependency,
    Requirement,
    Rule,
    RuleVersion,
    ServiceChecklist,
    utcnow,
)
from ..schemas import ChecklistIn, RuleCreate, VersionIn
from . import audit
from .analysis import normalize_key

VALID_OPS = {
    "document": {"require", "forbid"},
    "condition": {"min", "max", "equals"},
}


# ---------------------------------------------------------------------------
# التحويل لصيغة الإخراج
# ---------------------------------------------------------------------------


def requirement_out(req: Requirement) -> dict:
    return {
        "kind": req.kind,
        "key": req.key,
        "label": req.label,
        "op": req.op,
        "value_num": req.value_num,
        "value_text": req.value_text,
    }


def version_out(version: Optional[RuleVersion]) -> Optional[dict]:
    if version is None:
        return None
    return {
        "id": version.id,
        "rule_id": version.rule_id,
        "version_no": version.version_no,
        "title": version.title,
        "service": version.service,
        "summary": version.summary,
        "source_name": version.source_name,
        "source_url": version.source_url,
        "source_date": version.source_date,
        "effective_date": version.effective_date,
        "expiry_date": version.expiry_date,
        "risk_level": version.risk_level,
        "status": version.status,
        "change_note": version.change_note,
        "created_at": version.created_at,
        "created_by": version.created_by,
        "decided_at": version.decided_at,
        "decided_by": version.decided_by,
        "decision_note": version.decision_note,
        "requirements": [requirement_out(r) for r in version.requirements],
    }


def effective_state(version: Optional[RuleVersion]) -> str:
    """حالة السريان الحقيقية، مش بس إن القاعدة موجودة في الجدول."""
    if version is None:
        return "غير معتمد"
    today = date.today()
    if version.effective_date > today:
        return "لم يبدأ سريانه بعد"
    if version.expiry_date and version.expiry_date < today:
        return "انتهت صلاحيته"
    return "ساري"


# ---------------------------------------------------------------------------
# قراءة
# ---------------------------------------------------------------------------


def _current_version(rule: Rule) -> Optional[RuleVersion]:
    for v in rule.versions:
        if v.status == "current":
            return v
    return None


def _pending_version(rule: Rule) -> Optional[RuleVersion]:
    for v in rule.versions:
        if v.status == "pending":
            return v
    return None


def rule_summary(rule: Rule, dependents_count: int = 0) -> dict:
    current = _current_version(rule)
    pending = _pending_version(rule)
    primary = current or pending
    return {
        "id": rule.id,
        "domain": rule.domain,
        "domain_label": DOMAIN_LABELS.get(rule.domain, rule.domain),
        "service": primary.service if primary else rule.service,
        "title": primary.title if primary else rule.title,
        "is_sample": rule.is_sample,
        "current_version": version_out(current),
        "pending_version": version_out(pending),
        "versions_count": len(rule.versions),
        "status_label": (
            "بانتظار المراجعة"
            if pending
            else STATUS_LABELS.get(current.status if current else "", "غير معتمد")
        ),
        "effective_state": effective_state(current),
        "dependents_count": dependents_count,
    }


def _dependents_count(db: Session, rule_id: str) -> int:
    return (
        db.scalar(
            select(func.count()).select_from(Dependency).where(Dependency.prerequisite_rule_id == rule_id)
        )
        or 0
    )


def list_rules(db: Session, domain: Optional[str] = None, q: Optional[str] = None) -> List[dict]:
    stmt = select(Rule).options(selectinload(Rule.versions).selectinload(RuleVersion.requirements))
    if domain:
        stmt = stmt.where(Rule.domain == domain)
    rules = db.scalars(stmt.order_by(Rule.id)).all()

    out = []
    for rule in rules:
        summary = rule_summary(rule, _dependents_count(db, rule.id))
        if q:
            haystack = " ".join(
                [rule.id, rule.title, rule.service, summary["title"], summary["service"]]
            ).lower()
            if q.lower() not in haystack:
                continue
        out.append(summary)
    return out


def get_rule(db: Session, rule_id: str) -> dict:
    # بنجبر الجلسة تقرا من جديد، عشان أي إصدار اتضاف في نفس الطلب يظهر.
    db.expire_all()
    rule = db.get(Rule, rule_id, options=[selectinload(Rule.versions).selectinload(RuleVersion.requirements)])
    if not rule:
        raise HTTPException(status_code=404, detail="القاعدة غير موجودة")

    detail = rule_summary(rule, _dependents_count(db, rule_id))
    detail["versions"] = [version_out(v) for v in sorted(rule.versions, key=lambda v: v.version_no, reverse=True)]

    prereqs = db.scalars(select(Dependency).where(Dependency.dependent_rule_id == rule_id)).all()
    detail["prerequisites"] = []
    for d in prereqs:
        target = db.get(Rule, d.prerequisite_rule_id)
        detail["prerequisites"].append(
            {
                "dep_id": d.id,
                "id": d.prerequisite_rule_id,
                "note": d.note,
                "title": target.title if target else "",
            }
        )

    deps = db.scalars(select(Dependency).where(Dependency.prerequisite_rule_id == rule_id)).all()
    detail["dependents"] = []
    for d in deps:
        target = db.get(Rule, d.dependent_rule_id)
        detail["dependents"].append(
            {
                "dep_id": d.id,
                "id": d.dependent_rule_id,
                "note": d.note,
                "title": target.title if target else "",
            }
        )
    return detail


def get_version(db: Session, version_id: int) -> dict:
    version = db.get(RuleVersion, version_id, options=[selectinload(RuleVersion.requirements)])
    if not version:
        raise HTTPException(status_code=404, detail="الإصدار غير موجود")
    return version_out(version)


def list_pending(db: Session) -> List[dict]:
    versions = db.scalars(
        select(RuleVersion)
        .where(RuleVersion.status == "pending")
        .options(selectinload(RuleVersion.requirements))
        .order_by(RuleVersion.created_at)
    ).all()
    out = []
    for v in versions:
        rule = db.get(Rule, v.rule_id, options=[selectinload(Rule.versions).selectinload(RuleVersion.requirements)])
        current = _current_version(rule) if rule else None
        out.append(
            {
                "version": version_out(v),
                "rule": rule_summary(rule, _dependents_count(db, rule.id)) if rule else None,
                "current_version": version_out(current),
            }
        )
    return out


# ---------------------------------------------------------------------------
# كتابة
# ---------------------------------------------------------------------------


def _validate_requirements(payload: VersionIn) -> None:
    seen: Set[Tuple[str, str]] = set()
    cond_ranges: Dict[str, Dict[str, float]] = defaultdict(dict)

    for req in payload.requirements:
        if req.op not in VALID_OPS[req.kind]:
            raise HTTPException(
                status_code=422,
                detail=f"نوع المتطلب ({req.kind}) ميقبلش العملية ({req.op})",
            )
        if req.kind == "condition" and req.op in {"min", "max"} and req.value_num is None:
            raise HTTPException(status_code=422, detail=f"الشرط «{req.label}» محتاج قيمة عددية")
        if (
            req.kind == "condition"
            and req.op == "equals"
            and req.value_num is None
            and not (req.value_text and req.value_text.strip())
        ):
            raise HTTPException(status_code=422, detail=f"الشرط «{req.label}» محتاج قيمة للمقارنة")
        token = (req.kind, req.key)
        if token in seen:
            raise HTTPException(status_code=422, detail=f"المتطلب مكرر: {req.label}")
        seen.add(token)

        if req.kind == "condition" and req.op in {"min", "max"} and req.value_num is not None:
            norm = normalize_key("condition", req.key)
            cond_ranges[norm][req.op] = req.value_num

    for norm_key, bounds in cond_ranges.items():
        if "min" in bounds and "max" in bounds and bounds["min"] > bounds["max"]:
            raise HTTPException(
                status_code=422,
                detail=f"نطاق الشرط ({norm_key}) مستحيل: الحد الأدنى ({bounds['min']:g}) أكبر من الحد الأقصى ({bounds['max']:g})",
            )


def _apply_version(version: RuleVersion, payload: VersionIn) -> None:
    version.title = payload.title
    version.service = payload.service
    version.summary = payload.summary
    version.source_name = payload.source_name
    version.source_url = payload.source_url
    version.source_date = payload.source_date
    version.effective_date = payload.effective_date
    version.expiry_date = payload.expiry_date
    version.risk_level = payload.risk_level
    version.change_note = payload.change_note
    version.requirements = [
        Requirement(
            kind=r.kind,
            key=r.key,
            label=r.label,
            op=r.op,
            value_num=None if r.kind == "document" else r.value_num,
            value_text=None if r.kind == "document" else r.value_text,
        )
        for r in payload.requirements
    ]


def _next_rule_id(db: Session, domain: str) -> str:
    prefix = DOMAINS[domain]["prefix"]
    ids = db.scalars(select(Rule.id).where(Rule.id.like(f"{prefix}-%"))).all()
    numbers = []
    for item in ids:
        parts = item.split("-")
        if len(parts) == 2 and parts[1].isdigit():
            numbers.append(int(parts[1]))
    return f"{prefix}-{max(numbers, default=0) + 1:03d}"


def create_rule(db: Session, payload: RuleCreate, actor: str) -> dict:
    if payload.domain not in DOMAINS:
        raise HTTPException(status_code=422, detail="مجال غير معروف")
    _validate_requirements(payload.version)

    rule_id = (payload.rule_id or "").strip().upper() or _next_rule_id(db, payload.domain)
    if db.get(Rule, rule_id):
        raise HTTPException(status_code=409, detail=f"رقم القاعدة {rule_id} مستخدم بالفعل")

    effective_actor = (payload.actor or payload.version.actor or actor or "مستخدم النظام").strip()

    rule = Rule(
        id=rule_id,
        domain=payload.domain,
        service=payload.version.service,
        title=payload.version.title,
        is_sample=payload.is_sample,
    )
    version = RuleVersion(
        rule_id=rule_id,
        version_no=1,
        status="pending",
        created_by=effective_actor,
        title=payload.version.title,
        service=payload.version.service,
        source_name=payload.version.source_name,
        source_date=payload.version.source_date,
        effective_date=payload.version.effective_date,
    )
    _apply_version(version, payload.version)
    rule.versions.append(version)
    db.add(rule)

    audit.log(
        db,
        actor=effective_actor,
        action="rule_created",
        entity_type="rule",
        entity_id=rule_id,
        summary=f"إنشاء قاعدة {rule_id} — {payload.version.title} (بانتظار المراجعة)",
        details={"domain": payload.domain, "source": payload.version.source_name},
    )
    db.commit()
    return get_rule(db, rule_id)


def add_version(db: Session, rule_id: str, payload: VersionIn, actor: str) -> dict:
    rule = db.get(Rule, rule_id, options=[selectinload(Rule.versions).selectinload(RuleVersion.requirements)])
    if not rule:
        raise HTTPException(status_code=404, detail="القاعدة غير موجودة")
    if _pending_version(rule):
        raise HTTPException(
            status_code=409,
            detail="في تعديل على القاعدة دي بانتظار المراجعة. لازم يتعتمد أو يترفض الأول.",
        )
    _validate_requirements(payload)

    effective_actor = (payload.actor or actor or "مستخدم النظام").strip()
    version_no = max((v.version_no for v in rule.versions), default=0) + 1
    version = RuleVersion(
        rule_id=rule_id,
        version_no=version_no,
        status="pending",
        created_by=effective_actor,
        title=payload.title,
        service=payload.service,
        source_name=payload.source_name,
        source_date=payload.source_date,
        effective_date=payload.effective_date,
    )
    # لا نعدل عنوان أو خدمة القاعدة الرئيسية قبل اعتماد الإصدار.
    _apply_version(version, payload)
    rule.versions.append(version)

    audit.log(
        db,
        actor=effective_actor,
        action="version_created",
        entity_type="version",
        entity_id=f"{rule_id}#v{version_no}",
        summary=f"إصدار جديد {rule_id} v{version_no} — بانتظار المراجعة",
        details={"change_note": payload.change_note, "source": payload.source_name},
    )
    db.commit()
    return get_rule(db, rule_id)


def approve_version(db: Session, version_id: int, actor: str, note: str) -> dict:
    version = db.get(RuleVersion, version_id, options=[selectinload(RuleVersion.requirements)])
    if not version:
        raise HTTPException(status_code=404, detail="الإصدار غير موجود")
    if version.status != "pending":
        raise HTTPException(status_code=409, detail="الإصدار ده مش بانتظار المراجعة")

    rule = db.get(Rule, version.rule_id, options=[selectinload(Rule.versions)])
    for other in rule.versions:
        if other.status == "current":
            other.status = "superseded"

    version.status = "current"
    version.decided_at = utcnow()
    version.decided_by = actor or "مراجع"
    version.decision_note = note

    # دلوقتي بس القاعدة الرئيسية بتاخد عنوان وخدمة الإصدار المعتمد
    rule.title = version.title
    rule.service = version.service

    audit.log(
        db,
        actor=actor or "مراجع",
        action="version_approved",
        entity_type="version",
        entity_id=f"{version.rule_id}#v{version.version_no}",
        summary=f"اعتماد {version.rule_id} v{version.version_no} وبقى ساري",
        details={"note": note},
    )
    db.commit()
    return get_rule(db, version.rule_id)


def reject_version(db: Session, version_id: int, actor: str, note: str) -> dict:
    version = db.get(RuleVersion, version_id)
    if not version:
        raise HTTPException(status_code=404, detail="الإصدار غير موجود")
    if version.status != "pending":
        raise HTTPException(status_code=409, detail="الإصدار ده مش بانتظار المراجعة")
    if not (note or "").strip():
        raise HTTPException(status_code=422, detail="لازم تكتب سبب الرفض")

    version.status = "rejected"
    version.decided_at = utcnow()
    version.decided_by = actor or "مراجع"
    version.decision_note = note.strip()

    audit.log(
        db,
        actor=actor or "مراجع",
        action="version_rejected",
        entity_type="version",
        entity_id=f"{version.rule_id}#v{version.version_no}",
        summary=f"رفض {version.rule_id} v{version.version_no}",
        details={"note": note.strip()},
    )
    db.commit()
    return get_rule(db, version.rule_id)


def _would_create_cycle(db: Session, dependent: str, prerequisite: str) -> bool:
    """هل إضافة (dependent يعتمد على prerequisite) هتعمل حلقة دائرية؟"""
    edges = db.scalars(select(Dependency)).all()
    graph: Dict[str, List[str]] = defaultdict(list)
    for edge in edges:
        graph[edge.prerequisite_rule_id].append(edge.dependent_rule_id)

    # لو prerequisite قابل للوصول من dependent في اتجاه التأثير، يبقى في حلقة.
    visited = {dependent}
    queue: deque = deque([dependent])
    while queue:
        node = queue.popleft()
        for nxt in graph.get(node, []):
            if nxt == prerequisite:
                return True
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return False


def add_dependency(db: Session, dependent: str, prerequisite: str, note: str, actor: str) -> dict:
    if dependent == prerequisite:
        raise HTTPException(status_code=422, detail="القاعدة مش ممكن تعتمد على نفسها")
    for rule_id in (dependent, prerequisite):
        if not db.get(Rule, rule_id):
            raise HTTPException(status_code=404, detail=f"القاعدة {rule_id} غير موجودة")

    exists = db.scalar(
        select(Dependency).where(
            Dependency.dependent_rule_id == dependent,
            Dependency.prerequisite_rule_id == prerequisite,
        )
    )
    if exists:
        return {
            "id": exists.id,
            "dependent_rule_id": dependent,
            "prerequisite_rule_id": prerequisite,
            "note": exists.note,
        }

    if _would_create_cycle(db, dependent, prerequisite):
        raise HTTPException(
            status_code=422,
            detail=f"العلاقة دي بتعمل حلقة دائرية بين القواعد ({dependent} ↔ {prerequisite})",
        )

    dep = Dependency(dependent_rule_id=dependent, prerequisite_rule_id=prerequisite, note=note)
    db.add(dep)
    db.flush()
    audit.log(
        db,
        actor=actor or "مستخدم النظام",
        action="dependency_created",
        entity_type="dependency",
        entity_id=f"{dependent}->{prerequisite}",
        summary=f"ربط {dependent} بيعتمد على {prerequisite}",
        details={"note": note},
    )
    db.commit()
    return {
        "id": dep.id,
        "dependent_rule_id": dependent,
        "prerequisite_rule_id": prerequisite,
        "note": dep.note,
    }


def delete_dependency(db: Session, dependency_id: int, actor: str) -> dict:
    dep = db.get(Dependency, dependency_id)
    if not dep:
        raise HTTPException(status_code=404, detail="العلاقة غير موجودة")
    entity_id = f"{dep.dependent_rule_id}->{dep.prerequisite_rule_id}"
    summary = f"حذف علاقة: {dep.dependent_rule_id} لم يعد يعتمد على {dep.prerequisite_rule_id}"
    db.delete(dep)
    audit.log(
        db,
        actor=actor or "مستخدم النظام",
        action="dependency_deleted",
        entity_type="dependency",
        entity_id=entity_id,
        summary=summary,
    )
    db.commit()
    return {"deleted": True, "id": dependency_id}


def list_checklists(db: Session) -> List[dict]:
    rows = db.scalars(
        select(ServiceChecklist).order_by(ServiceChecklist.domain, ServiceChecklist.service, ServiceChecklist.id)
    ).all()
    return [
        {
            "id": r.id,
            "domain": r.domain,
            "domain_label": DOMAIN_LABELS.get(r.domain, r.domain),
            "service": r.service,
            "doc_key": r.doc_key,
            "doc_label": r.doc_label,
            "source_name": r.source_name,
            "source_date": r.source_date,
        }
        for r in rows
    ]


def create_checklist(db: Session, payload: ChecklistIn, actor: str) -> dict:
    exists = db.scalar(
        select(ServiceChecklist).where(
            ServiceChecklist.domain == payload.domain,
            ServiceChecklist.service == payload.service,
            ServiceChecklist.doc_key == payload.doc_key,
        )
    )
    if exists:
        raise HTTPException(
            status_code=409,
            detail=f"المستند «{payload.doc_label}» مسجل بالفعل لقائمة خدمة «{payload.service}»",
        )

    effective_actor = (payload.actor or actor or "مستخدم النظام").strip()
    row = ServiceChecklist(
        domain=payload.domain,
        service=payload.service,
        doc_key=payload.doc_key,
        doc_label=payload.doc_label,
        source_name=payload.source_name,
        source_date=payload.source_date,
    )
    db.add(row)
    db.flush()
    audit.log(
        db,
        actor=effective_actor,
        action="checklist_created",
        entity_type="checklist",
        entity_id=f"{payload.domain}:{payload.doc_key}",
        summary=f"إضافة «{payload.doc_label}» لقائمة المستندات الرسمية لخدمة «{payload.service}»",
        details={"source": payload.source_name},
    )
    db.commit()
    return {
        "id": row.id,
        "domain": row.domain,
        "domain_label": DOMAIN_LABELS.get(row.domain, row.domain),
        "doc_key": row.doc_key,
        "doc_label": row.doc_label,
        "service": row.service,
        "source_name": row.source_name,
        "source_date": row.source_date,
    }


def delete_checklist(db: Session, checklist_id: int, actor: str) -> dict:
    row = db.get(ServiceChecklist, checklist_id)
    if not row:
        raise HTTPException(status_code=404, detail="المستند غير موجود في القائمة")
    summary = f"حذف «{row.doc_label}» من قائمة المستندات الرسمية لخدمة «{row.service}»"
    entity_id = f"{row.domain}:{row.doc_key}"
    db.delete(row)
    audit.log(
        db,
        actor=actor or "مستخدم النظام",
        action="checklist_deleted",
        entity_type="checklist",
        entity_id=entity_id,
        summary=summary,
    )
    db.commit()
    return {"deleted": True, "id": checklist_id}


def stats(db: Session) -> dict:
    rules = db.scalars(select(Rule)).all()
    by_domain = []
    for code, meta in DOMAINS.items():
        by_domain.append(
            {
                "domain": code,
                "label": meta["label"],
                "count": len([r for r in rules if r.domain == code]),
            }
        )
    last = db.scalar(select(AuditEvent).order_by(AuditEvent.ts.desc(), AuditEvent.id.desc()).limit(1))
    has_sample = any(r.is_sample for r in rules) or bool(
        db.scalar(select(func.count()).select_from(Application).where(Application.is_sample.is_(True)))
    )
    return {
        "rules_total": len(rules),
        "by_domain": by_domain,
        "pending_reviews": db.scalar(
            select(func.count()).select_from(RuleVersion).where(RuleVersion.status == "pending")
        )
        or 0,
        "conflicts": 0,  # بيتحسب في طبقة التحليل
        "gaps": 0,
        "applications_total": db.scalar(select(func.count()).select_from(Application)) or 0,
        "audit_events": db.scalar(select(func.count()).select_from(AuditEvent)) or 0,
        "data_mode": "sample" if has_sample else "official",
        "last_activity": last.ts if last else None,
    }


def list_audit(
    db: Session,
    limit: int = 100,
    action: Optional[str] = None,
    q: Optional[str] = None,
) -> List[dict]:
    stmt = select(AuditEvent)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    stmt = stmt.order_by(AuditEvent.ts.desc(), AuditEvent.id.desc())
    if not q:
        stmt = stmt.limit(limit)
    events = db.scalars(stmt).all()

    out = []
    needle = q.strip().lower() if q else ""
    for e in events:
        if needle:
            hay = " ".join([e.summary, e.actor, e.entity_id, ACTION_LABELS.get(e.action, e.action)]).lower()
            if needle not in hay:
                continue
        out.append(
            {
                "id": e.id,
                "ts": e.ts,
                "actor": e.actor,
                "action": e.action,
                "action_label": ACTION_LABELS.get(e.action, e.action),
                "entity_type": e.entity_type,
                "entity_id": e.entity_id,
                "summary": e.summary,
            }
        )
        if len(out) >= limit:
            break
    return out


def ensure_seeded_rules(db: Session) -> int:
    """يحمّل القواعد والخدمات المصرية الأولية تلقائيًا عند أول تشغيل سحابي على قاعدة بيانات فارغة."""
    existing = db.scalar(select(func.count()).select_from(Rule)) or 0
    if existing > 0:
        return 0
    from ..seed_data import CHECKLISTS, DEPENDENCIES, RULES

    created = 0
    for spec in RULES:
        versions = spec.get("versions") or []
        if not versions:
            continue
        if db.get(Rule, spec["rule_id"]) is not None:
            continue
        try:
            first = versions[0]
            res = create_rule(
                db,
                RuleCreate(
                    domain=spec["domain"],
                    rule_id=spec["rule_id"],
                    version=VersionIn(**first["version"]),
                ),
                actor="نظام التأسيس التلقائي",
            )
            ver_id = res["versions"][0]["id"]
            if first.get("state") == "approved":
                approve_version(db, ver_id, "نظام التأسيس التلقائي", "اعتماد تأسيسي")
            elif first.get("state") == "rejected":
                reject_version(db, ver_id, "نظام التأسيس التلقائي", "مصدر غير كافٍ — مرفوض")
            for idx, item in enumerate(versions[1:], start=2):
                v_res = add_version(
                    db,
                    spec["rule_id"],
                    VersionIn(**item["version"]),
                    actor="نظام التأسيس التلقائي",
                )
                ver = next((v for v in v_res["versions"] if v["version_no"] == idx), None)
                if ver and item.get("state") == "approved":
                    approve_version(db, ver["id"], "نظام التأسيس التلقائي", "اعتماد تأسيسي")
                elif ver and item.get("state") == "rejected":
                    reject_version(db, ver["id"], "نظام التأسيس التلقائي", "مصدر غير كافٍ — مرفوض")
            created += 1
        except Exception:
            db.rollback()
            continue

    for dep in DEPENDENCIES:
        try:
            add_dependency(
                db,
                dep["dependent_rule_id"],
                dep["prerequisite_rule_id"],
                dep.get("note", ""),
                actor="نظام التأسيس التلقائي",
            )
        except Exception:
            db.rollback()

    for chk in CHECKLISTS:
        try:
            create_checklist(
                db,
                ChecklistIn(**chk),
                actor="نظام التأسيس التلقائي",
            )
        except Exception:
            db.rollback()

    return created
