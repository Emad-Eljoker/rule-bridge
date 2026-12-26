"""
دليل المستخدم النهائي (Citizen Guide MVP).

مصمم لتجربة مستخدم سهلة ومباشرة في 3 خطوات بدون تعقيد:
  1) اختار المجال
  2) اختار الخدمة
  3) شوف الأوراق المطلوبة وعلّم على الجاهز معاك

مهم: الدليل بيعرض الإصدارات المعتمدة السارية فقط (current) ومش بيعرض أي مسودات تحت المراجعة.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Set

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..constants import DOMAINS, DOMAIN_LABELS, OP_LABELS, RISK_LABELS
from ..models import Dependency, Requirement, Rule, RuleVersion, UserProfile
from . import ai_engine
from .analysis import find_conflicts, normalize_key
from .careers import career_meta, export_careers_bundle
from .rules import effective_state
from .smart_search import (
    CONCEPT_GROUPS,
    SMART_BLUEPRINTS,
    build_smart_guidance,
    detect_intents,
    score_service_against_query,
)
from .sources import match_official_authority


def _current_rules_with_versions(
    db: Session, domain: Optional[str] = None
) -> List[tuple]:
    """يرجع أزواج (Rule, current RuleVersion) للقواعد المعتمدة فقط."""
    stmt = select(Rule).options(
        selectinload(Rule.versions).selectinload(RuleVersion.requirements)
    )
    if domain:
        stmt = stmt.where(Rule.domain == domain)
    rules = db.scalars(stmt.order_by(Rule.id)).all()

    pairs = []
    for rule in rules:
        current = next((v for v in rule.versions if v.status == "current"), None)
        if current is not None:
            pairs.append((rule, current))
    return pairs


def _conflicts_by_rule(db: Session) -> Dict[str, List[dict]]:
    by_rule: Dict[str, List[dict]] = defaultdict(list)
    for finding in find_conflicts(db):
        for rid in finding.get("rule_ids", []):
            by_rule[rid].append(
                {
                    "id": finding["id"],
                    "severity": finding["severity"],
                    "title": finding["title"],
                    "explanation": finding["explanation"],
                    "sources": finding["sources"],
                }
            )
    return by_rule


def _format_condition(req: Requirement) -> dict:
    op_label = OP_LABELS.get(req.op, req.op)
    is_age = normalize_key("condition", req.key) == "age"
    if req.op == "equals":
        val = (
            req.value_text
            if req.value_text not in (None, "")
            else (f"{req.value_num:g}" if req.value_num is not None else "—")
        )
        display = f"{req.label}: {op_label} {val}"
    elif req.value_num is not None:
        unit = " سنة" if is_age else ""
        display = f"{req.label}: {op_label} {req.value_num:g}{unit}"
    else:
        display = f"{req.label}: {op_label}"

    return {
        "key": req.key,
        "label": req.label,
        "op": req.op,
        "op_label": op_label,
        "value_num": req.value_num,
        "value_text": req.value_text,
        "is_age": is_age,
        "display": display,
    }


def list_domains(db: Session) -> List[dict]:
    pairs = _current_rules_with_versions(db)
    counts: Dict[str, int] = defaultdict(int)
    for rule, _ in pairs:
        counts[rule.domain] += 1

    return [
        {
            "code": code,
            "label": meta["label"],
            "icon": meta["icon"],
            "description": meta.get("description", ""),
            "color": meta.get("color", "#1b56d6"),
            "services_count": counts.get(code, 0),
        }
        for code, meta in DOMAINS.items()
    ]


def list_services(
    db: Session,
    domain: Optional[str] = None,
    q: Optional[str] = None,
) -> List[dict]:
    pairs = _current_rules_with_versions(db, domain=domain)
    conflicts_map = _conflicts_by_rule(db)

    deps = db.scalars(select(Dependency)).all()
    prereq_count: Dict[str, int] = defaultdict(int)
    for d in deps:
        prereq_count[d.dependent_rule_id] += 1

    cleaned_q = (q or "").strip()
    concepts, expanded_terms, _ = detect_intents(cleaned_q) if cleaned_q else ([], set(), None)
    primary_concept = concepts[0] if concepts else None

    scored_out = []
    for rule, version in pairs:
        req_docs = [r for r in version.requirements if r.kind == "document" and r.op == "require"]
        conds = [r for r in version.requirements if r.kind == "condition"]
        req_labels = [r.label for r in version.requirements]

        item = {
            "rule_id": rule.id,
            "domain": rule.domain,
            "domain_label": DOMAIN_LABELS.get(rule.domain, rule.domain),
            "domain_icon": DOMAINS.get(rule.domain, {}).get("icon", "file-text"),
            "service": version.service,
            "title": version.title,
            "summary": version.summary,
            "version_no": version.version_no,
            "required_docs_count": len(req_docs),
            "conditions_count": len(conds),
            "prerequisites_count": prereq_count.get(rule.id, 0),
            "source_name": version.source_name,
            "source_date": version.source_date.isoformat(),
            "effective_date": version.effective_date.isoformat(),
            "effective_state": effective_state(version),
            "risk_level": version.risk_level,
            "risk_label": RISK_LABELS.get(version.risk_level, version.risk_level),
            "has_conflict": bool(conflicts_map.get(rule.id)),
            "is_sample": rule.is_sample,
        }

        if cleaned_q:
            score, reason = score_service_against_query(
                item, cleaned_q, expanded_terms, req_labels, primary_concept=primary_concept
            )
            if score < 6:
                continue
            item["match_reason"] = reason
            item["_match_score"] = score
            scored_out.append((score, item))
        else:
            scored_out.append((0, item))

    if cleaned_q:
        scored_out.sort(key=lambda pair: (-pair[0], pair[1]["rule_id"]))
    return [item for _, item in scored_out]


def smart_search(
    db: Session,
    q: str = "",
    domain: Optional[str] = None,
    use_ai: bool = True,
    current_user: Optional[UserProfile] = None,
    client_ip: str = "",
) -> dict:
    """بحث ذكي موحد يفهم العامية المصرية ويطلع الأوراق والجهة الرسمية مع تحليل AI + RAG حي."""
    matched_db = list_services(db, domain=domain, q=q)
    result = build_smart_guidance(query=q, db_services=matched_db, domain_filter=domain)
    status = ai_engine.get_ai_status(check_ollama=False)
    result["ai_enabled"] = bool(status["is_live_ai"])
    result["ai_status"] = {
        "active_engine": status["active_engine"],
        "active_engine_label": status["active_engine_label"],
        "is_live_ai": bool(status["is_live_ai"]),
        "config_managed_by_server": bool(status.get("config_managed_by_server", False)),
        "can_edit_config": bool(status.get("can_edit_config", True)),
    }
    if (q or "").strip():
        result["ai_analysis"] = ai_engine.analyze_search_query(
            db,
            query=q,
            domain_filter=domain,
            current_user=current_user,
            allow_live_llm=use_ai,
            client_ip=client_ip,
        )
    else:
        result["ai_analysis"] = None
    return result


def get_service_detail(db: Session, rule_id: str) -> dict:
    rule = db.get(
        Rule,
        rule_id,
        options=[selectinload(Rule.versions).selectinload(RuleVersion.requirements)],
    )
    if not rule:
        raise HTTPException(status_code=404, detail="الخدمة غير موجودة")

    version = next((v for v in rule.versions if v.status == "current"), None)
    if not version:
        raise HTTPException(
            status_code=404,
            detail="الخدمة دي لسه قيد المراجعة ولم تُعتمد رسميًا بعد.",
        )

    required_docs = [
        {"key": r.key, "label": r.label}
        for r in version.requirements
        if r.kind == "document" and r.op == "require"
    ]
    not_required_docs = [
        {"key": r.key, "label": r.label}
        for r in version.requirements
        if r.kind == "document" and r.op == "forbid"
    ]
    conditions = [_format_condition(r) for r in version.requirements if r.kind == "condition"]

    # الخطوات السابقة (الخدمات اللي بتعتمد عليها الخدمة دي)
    prereq_rows = db.scalars(
        select(Dependency).where(Dependency.dependent_rule_id == rule_id)
    ).all()
    prerequisites = []
    for d in prereq_rows:
        target = db.get(Rule, d.prerequisite_rule_id, options=[selectinload(Rule.versions)])
        if not target:
            continue
        t_cur = next((v for v in target.versions if v.status == "current"), None)
        if not t_cur:
            continue
        prerequisites.append(
            {
                "rule_id": target.id,
                "title": t_cur.title,
                "service": t_cur.service,
                "domain": target.domain,
                "domain_label": DOMAIN_LABELS.get(target.domain, target.domain),
                "note": d.note,
            }
        )

    # الخدمات اللي بتعتمد على الخدمة دي
    dep_rows = db.scalars(
        select(Dependency).where(Dependency.prerequisite_rule_id == rule_id)
    ).all()
    dependent_services = []
    for d in dep_rows:
        target = db.get(Rule, d.dependent_rule_id, options=[selectinload(Rule.versions)])
        if not target:
            continue
        t_cur = next((v for v in target.versions if v.status == "current"), None)
        if not t_cur:
            continue
        dependent_services.append(
            {
                "rule_id": target.id,
                "title": t_cur.title,
                "service": t_cur.service,
                "domain": target.domain,
                "domain_label": DOMAIN_LABELS.get(target.domain, target.domain),
                "note": d.note,
            }
        )

    conflicts = _conflicts_by_rule(db).get(rule_id, [])
    authority = match_official_authority(version.source_url) if version.source_url else None

    return {
        "rule_id": rule.id,
        "domain": rule.domain,
        "domain_label": DOMAIN_LABELS.get(rule.domain, rule.domain),
        "domain_icon": DOMAINS.get(rule.domain, {}).get("icon", "file-text"),
        "service": version.service,
        "title": version.title,
        "summary": version.summary,
        "version_no": version.version_no,
        "source_name": version.source_name,
        "source_url": version.source_url,
        "source_is_official": bool(authority),
        "source_authority_name": authority["name"] if authority else "",
        "source_hotline": authority.get("hotline", "") if authority else "",
        "source_date": version.source_date.isoformat(),
        "effective_date": version.effective_date.isoformat(),
        "expiry_date": version.expiry_date.isoformat() if version.expiry_date else None,
        "effective_state": effective_state(version),
        "risk_level": version.risk_level,
        "risk_label": RISK_LABELS.get(version.risk_level, version.risk_level),
        "is_sample": rule.is_sample,
        "required_documents": required_docs,
        "not_required_documents": not_required_docs,
        "conditions": conditions,
        "prerequisites": prerequisites,
        "dependent_services": dependent_services,
        "conflicts": conflicts,
        "disclaimer": "هذه القائمة استرشادية بناءً على المصدر المسجل، وليست قرار أهلية. القرار النهائي للجهة المختصة.",
    }


def self_check(
    db: Session,
    rule_id: str,
    checked_doc_keys: List[str],
    applicant_age: Optional[int] = None,
) -> dict:
    """فحص فوري لتجهيز أوراق المستخدم بدون كتابة سجلات مؤقتة في قاعدة البيانات."""
    detail = get_service_detail(db, rule_id)
    checked_set: Set[str] = {k.strip().lower().replace(" ", "_").replace("-", "_") for k in checked_doc_keys}

    req_docs = detail["required_documents"]
    ready_docs = [d for d in req_docs if d["key"] in checked_set]
    missing_docs = [d for d in req_docs if d["key"] not in checked_set]

    total = len(req_docs)
    ready_count = len(ready_docs)
    missing_count = len(missing_docs)
    progress = round((ready_count / total) * 100) if total else 100

    cond_results = []
    unmet_conditions = 0
    for cond in detail["conditions"]:
        item = {
            "key": cond["key"],
            "label": cond["label"],
            "display": cond["display"],
            "is_age": cond["is_age"],
            "status": "يحتاج مراجعة بشرية",
            "detail": "يتأكد منه الموظف المختص عند التقديم.",
        }
        if cond["is_age"]:
            if applicant_age is None:
                item["status"] = "أدخل السن للفحص"
                item["detail"] = cond["display"]
            elif cond["value_num"] is not None:
                if cond["op"] == "min":
                    ok = applicant_age >= cond["value_num"]
                elif cond["op"] == "max":
                    ok = applicant_age <= cond["value_num"]
                elif cond["op"] == "equals":
                    ok = applicant_age == cond["value_num"]
                else:
                    ok = None
                if ok is True:
                    item["status"] = "مستوفى"
                    item["detail"] = f"السن ({applicant_age}) مطابق للشرط ({cond['display']})."
                elif ok is False:
                    item["status"] = "غير مستوفى"
                    item["detail"] = f"السن ({applicant_age}) غير مطابق للشرط ({cond['display']})."
                    unmet_conditions += 1
        cond_results.append(item)

    ready_to_apply = missing_count == 0 and unmet_conditions == 0
    if ready_to_apply:
        status_label = "ممتاز! كل الأوراق المطلوبة جاهزة معاك."
    elif missing_count == 1:
        status_label = "فاضلك مستند واحد فقط عشان تكون جاهز."
    elif missing_count > 1:
        status_label = f"فاضلك {missing_count} مستندات عشان تكون جاهز."
    else:
        status_label = "المستندات جاهزة، لكن في شرط سن غير مستوفى."

    return {
        "rule_id": detail["rule_id"],
        "title": detail["title"],
        "total_required": total,
        "ready_count": ready_count,
        "missing_count": missing_count,
        "progress_percent": progress,
        "documents_ready": ready_docs,
        "documents_missing": missing_docs,
        "conditions": cond_results,
        "ready_to_apply": ready_to_apply,
        "status_label": status_label,
        "note": detail["disclaimer"],
    }


def export_bundle(db: Session) -> dict:
    """حزمة كاملة لتشغيل تطبيق الموبايل أوفلاين ومزامنتها عند الاتصال."""
    domains = list_domains(db)
    summaries = list_services(db)
    details = [get_service_detail(db, item["rule_id"]) for item in summaries]
    has_sample = any(item["is_sample"] for item in summaries)
    blueprints = []
    for code, bp in SMART_BLUEPRINTS.items():
        triggers = CONCEPT_GROUPS.get(code, {}).get("triggers", [])
        dom = bp["domain"]
        blueprints.append(
            {
                "concept": code,
                "domain": dom,
                "domain_label": DOMAIN_LABELS.get(dom, dom),
                "domain_icon": DOMAINS.get(dom, {}).get("icon", "landmark"),
                "title": bp["title"],
                "service": bp["service"],
                "summary": bp["summary"],
                "source_name": bp["source_name"],
                "source_url": bp["source_url"],
                "hotline": bp.get("hotline", ""),
                "triggers": triggers,
                "required_documents": bp["required_documents"],
                "conditions": bp.get("conditions", []),
                "cases_breakdown": bp.get("cases_breakdown", []),
                "steps": bp.get("steps", []),
                "fees_and_timing": bp.get("fees_and_timing", ""),
                "extra_tips": bp.get("extra_tips", []),
                "follow_up_questions": bp.get("follow_up_questions", []),
            }
        )
    from .enterprise import list_companies, onboarding_docs_preview
    from .exams import export_exams_bundle
    from .jobs import export_jobs_bundle

    return {
        "version": "4.1.0",
        "data_mode": "sample" if has_sample else "official",
        "domains": domains,
        "services": details,
        "smart_blueprints": blueprints,
        "careers": export_careers_bundle(),
        "careers_meta": career_meta(),
        "jobs": export_jobs_bundle(db),
        "exams": export_exams_bundle(),
        "companies": list_companies(db)["companies"],
        "onboarding_docs": onboarding_docs_preview(),
    }
