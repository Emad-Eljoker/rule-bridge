"""فحص الطلبات: إيه المستندات الناقصة، وإيه الشروط غير المستوفاة.

مهم: الفحص بيقول «ناقص إيه»، ومبيقولش «الشخص مقبول أو مرفوض».
ده قرار بشري، والنظام مش بيصدر أحكام أهلية.
"""

from __future__ import annotations

from datetime import date
from typing import List, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..constants import OP_LABELS
from ..models import Application, ApplicationDocument, Rule, RuleVersion
from . import audit
from .analysis import normalize_key


def _current_version(db: Session, rule_id: str) -> Optional[RuleVersion]:
    return db.scalar(
        select(RuleVersion)
        .where(RuleVersion.rule_id == rule_id, RuleVersion.status == "current")
        .options(selectinload(RuleVersion.requirements))
    )


def _format_condition_spec(cond) -> str:
    op_label = OP_LABELS.get(cond.op, cond.op)
    if cond.op == "equals":
        val = cond.value_text if cond.value_text not in (None, "") else (
            f"{cond.value_num:g}" if cond.value_num is not None else "—"
        )
        return f"{op_label} {val}"
    if cond.value_num is not None:
        return f"{op_label} {cond.value_num:g}"
    return op_label


def list_applications(db: Session) -> List[dict]:
    apps = db.scalars(
        select(Application)
        .options(selectinload(Application.documents))
        .order_by(Application.id)
    ).all()
    out = []
    for app_row in apps:
        rule = db.get(Rule, app_row.rule_id)
        out.append(
            {
                "id": app_row.id,
                "applicant_name": app_row.applicant_name,
                "applicant_age": app_row.applicant_age,
                "rule_id": app_row.rule_id,
                "rule_title": rule.title if rule else "",
                "reference": app_row.reference,
                "submitted_on": app_row.submitted_on,
                "documents_count": len(app_row.documents),
                "documents": [
                    {"doc_key": d.doc_key, "doc_label": d.doc_label} for d in app_row.documents
                ],
                "is_sample": app_row.is_sample,
            }
        )
    return out


def check_application(db: Session, application_id: str, record: bool = True) -> dict:
    app_row = db.get(Application, application_id, options=[selectinload(Application.documents)])
    if not app_row:
        raise HTTPException(status_code=404, detail="الطلب غير موجود")
    version = _current_version(db, app_row.rule_id)
    if not version:
        raise HTTPException(status_code=409, detail="القاعدة المرتبطة بالطلب ملهاش إصدار ساري")

    submitted = {d.doc_key.strip().lower(): d for d in app_row.documents}
    required_docs = [r for r in version.requirements if r.kind == "document" and r.op == "require"]
    forbidden_docs = [r for r in version.requirements if r.kind == "document" and r.op == "forbid"]
    conditions = [r for r in version.requirements if r.kind == "condition"]

    documents_required = [
        {"key": r.key, "label": r.label, "present": r.key in submitted} for r in required_docs
    ]
    documents_missing = [
        {"key": r.key, "label": r.label} for r in required_docs if r.key not in submitted
    ]
    documents_forbidden = [
        {"key": r.key, "label": r.label} for r in forbidden_docs if r.key in submitted
    ]
    known_keys = {r.key for r in required_docs} | {r.key for r in forbidden_docs}
    documents_extra = [
        {"key": d.doc_key, "label": d.doc_label}
        for d in app_row.documents
        if d.doc_key.strip().lower() not in known_keys
    ]

    condition_results = []
    unmet = 0
    needs_human_review = 0
    for cond in conditions:
        val = cond.value_num if cond.value_num is not None else cond.value_text
        result = {
            "key": cond.key,
            "label": cond.label,
            "op": cond.op,
            "value": val,
            "status": "يحتاج مراجعة بشرية",
            "detail": "",
        }
        is_age_condition = normalize_key("condition", cond.key) == "age"

        if is_age_condition:
            if app_row.applicant_age is None:
                result["status"] = "يحتاج مراجعة بشرية"
                result["detail"] = f"السن غير مسجل في الطلب (الشرط: {_format_condition_spec(cond)})"
                needs_human_review += 1
            elif cond.value_num is not None:
                if cond.op == "min":
                    ok = app_row.applicant_age >= cond.value_num
                    result["detail"] = f"السن المسجل {app_row.applicant_age}، والشرط لا يقل عن {cond.value_num:g}"
                elif cond.op == "max":
                    ok = app_row.applicant_age <= cond.value_num
                    result["detail"] = f"السن المسجل {app_row.applicant_age}، والشرط لا يزيد عن {cond.value_num:g}"
                elif cond.op == "equals":
                    ok = app_row.applicant_age == cond.value_num
                    result["detail"] = f"السن المسجل {app_row.applicant_age}، والشرط يساوي {cond.value_num:g}"
                else:
                    ok = None
                if ok is None:
                    result["status"] = "يحتاج مراجعة بشرية"
                    needs_human_review += 1
                else:
                    result["status"] = "مستوفى" if ok else "غير مستوفى"
                    if not ok:
                        unmet += 1
            else:
                result["status"] = "يحتاج مراجعة بشرية"
                result["detail"] = f"الشرط: {_format_condition_spec(cond)}"
                needs_human_review += 1
        else:
            # الشروط غير المتعلقة بالسن (مثل النسبة المئوية أو المعدل) لا تُقارن بالسن — تحتاج مراجعة بشرية.
            result["status"] = "يحتاج مراجعة بشرية"
            result["detail"] = f"لا يُفحص تلقائيًا من بيانات السن — الشرط المطلوب: {_format_condition_spec(cond)}"
            needs_human_review += 1

        condition_results.append(result)

    if documents_missing or unmet:
        status, status_label = "incomplete", "نواقص تحتاج استكمال"
    elif needs_human_review:
        status, status_label = "complete", "المستندات مكتملة — توجد شروط تحتاج مراجعة بشرية"
    else:
        status, status_label = "complete", "المستندات والشروط مكتملة حسب البيانات المسجلة"

    if record:
        audit.log(
            db,
            actor="مستخدم النظام",
            action="application_checked",
            entity_type="application",
            entity_id=app_row.id,
            summary=f"فحص الطلب {app_row.id} — {status_label}",
            details={"missing": [d["label"] for d in documents_missing]},
        )
        db.commit()

    return {
        "application_id": app_row.id,
        "applicant_name": app_row.applicant_name,
        "applicant_age": app_row.applicant_age,
        "rule_id": version.rule_id,
        "rule_title": version.title,
        "rule_version": version.version_no,
        "source_name": version.source_name,
        "source_date": version.source_date,
        "documents_required": documents_required,
        "documents_missing": documents_missing,
        "documents_forbidden": documents_forbidden,
        "documents_extra": documents_extra,
        "conditions": condition_results,
        "status": status,
        "status_label": status_label,
        "note": "ده فحص للمستندات والشروط المسجلة، وليس قرار أهلية. القرار النهائي بشري.",
    }


def create_application(db: Session, payload, actor: str = "مستخدم النظام") -> dict:
    if not db.get(Rule, payload.rule_id):
        raise HTTPException(status_code=404, detail=f"القاعدة {payload.rule_id} غير موجودة")

    existing = db.scalars(select(Application.id)).all()
    numbers = [int(i.split("-")[1]) for i in existing if i.startswith("APP-") and i.split("-")[1].isdigit()]
    app_id = f"APP-{max(numbers, default=0) + 1:03d}"

    app_row = Application(
        id=app_id,
        applicant_name=payload.applicant_name,
        applicant_age=payload.applicant_age,
        rule_id=payload.rule_id,
        reference=payload.reference,
        submitted_on=payload.submitted_on or date.today(),
        is_sample=payload.is_sample,
    )
    seen_keys = set()
    for doc in payload.documents:
        if doc.doc_key in seen_keys:
            continue
        seen_keys.add(doc.doc_key)
        app_row.documents.append(
            ApplicationDocument(doc_key=doc.doc_key, doc_label=doc.doc_label)
        )
    db.add(app_row)
    audit.log(
        db,
        actor=actor or "مستخدم النظام",
        action="application_created",
        entity_type="application",
        entity_id=app_id,
        summary=f"تسجيل طلب {app_id} — {payload.applicant_name}",
        details={"rule_id": payload.rule_id},
    )
    db.commit()
    return {"id": app_id, "applicant_name": app_row.applicant_name, "rule_id": app_row.rule_id}
