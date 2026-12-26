"""
كشف التعارضات والفجوات.

التعارض: قاعدتين في نفس المجال ونفس الخدمة بيطلبوا حاجات متناقضة.
الفجوة: مستند مطلوب من غير قاعدة تسنده، أو قاعدة بتطلب مستند مش في القائمة الرسمية.

مبدأ مهم: النظام مبيختارش مصدر من نفسه، بيعرض الاختلاف والمصادر وبس.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Set, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..constants import DOMAIN_LABELS
from ..models import Requirement, Rule, RuleVersion, ServiceChecklist


def _current_versions(db: Session) -> List[RuleVersion]:
    return db.scalars(
        select(RuleVersion)
        .where(RuleVersion.status == "current")
        .options(selectinload(RuleVersion.requirements))
    ).all()


# بعض المصادر بتكتب نفس الشرط بمفاتيح مختلفة (min_age / max_age / age).
# بنوحّدها عشان المقارنة تشوفهم كشرط واحد.
KEY_ALIASES = {
    "min_age": "age",
    "max_age": "age",
    "applicant_age": "age",
    "age_years": "age",
}


def normalize_key(kind: str, key: str) -> str:
    return KEY_ALIASES.get(key, key)


def _source_of(version: RuleVersion) -> str:
    return f"{version.source_name} ({version.source_date.isoformat()})"


def _cond_value(req: Requirement):
    if req.value_text not in (None, ""):
        return req.value_text
    return req.value_num


def _fmt_val(val) -> str:
    if isinstance(val, float):
        return f"{val:g}"
    return str(val)


def _group_reqs(reqs: List[Requirement]) -> Dict[Tuple[str, str], List[Requirement]]:
    grouped: Dict[Tuple[str, str], List[Requirement]] = defaultdict(list)
    for r in reqs:
        grouped[(r.kind, normalize_key(r.kind, r.key))].append(r)
    return grouped


def find_conflicts(db: Session) -> List[dict]:
    versions = _current_versions(db)
    rules = {r.id: r for r in db.scalars(select(Rule)).all()}

    grouped: Dict[Tuple[str, str], List[RuleVersion]] = defaultdict(list)
    for version in versions:
        rule = rules.get(version.rule_id)
        if rule:
            grouped[(rule.domain, version.service)].append(version)

    findings: List[dict] = []
    counter = 0

    for (domain, service), group in grouped.items():
        # فحص تناقض داخلي داخل نفس القاعدة (لو اتوجد في بيانات قديمة)
        for v in group:
            req_map = _group_reqs(v.requirements)
            for token, items in req_map.items():
                if token[0] != "condition" or len(items) < 2:
                    continue
                for idx_x in range(len(items)):
                    for idx_y in range(idx_x + 1, len(items)):
                        rx, ry = items[idx_x], items[idx_y]
                        if {rx.op, ry.op} == {"min", "max"}:
                            low = rx if rx.op == "min" else ry
                            high = ry if rx.op == "min" else rx
                            if low.value_num is not None and high.value_num is not None and low.value_num > high.value_num:
                                counter += 1
                                findings.append(
                                    {
                                        "id": f"CF-{counter:03d}",
                                        "kind": "conflict",
                                        "severity": "high",
                                        "title": f"نطاق مستحيل داخل نفس القاعدة في «{low.label}»",
                                        "explanation": (
                                            f"{v.rule_id} بيحدد حد أدنى {low.value_num:g} وحد أقصى {high.value_num:g} "
                                            "في نفس الإصدار."
                                        ),
                                        "rule_ids": [v.rule_id],
                                        "domain": domain,
                                        "domain_label": DOMAIN_LABELS.get(domain, domain),
                                        "service": service,
                                        "sources": [_source_of(v)],
                                    }
                                )

        if len(group) < 2:
            continue
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                req_a = _group_reqs(a.requirements)
                req_b = _group_reqs(b.requirements)

                for token, list_a in req_a.items():
                    list_b = req_b.get(token)
                    if not list_b:
                        continue

                    for ra in list_a:
                        for rb in list_b:
                            # 1) نفس المستند: واحد بيطلبه والتاني بيمنعه
                            if token[0] == "document" and {ra.op, rb.op} == {"require", "forbid"}:
                                req_rule, forbid_rule = (
                                    (a.rule_id, b.rule_id) if ra.op == "require" else (b.rule_id, a.rule_id)
                                )
                                counter += 1
                                findings.append(
                                    {
                                        "id": f"CF-{counter:03d}",
                                        "kind": "conflict",
                                        "severity": "high",
                                        "title": f"تعارض على المستند «{ra.label}»",
                                        "explanation": (
                                            f"{req_rule} بيطلب المستند، و{forbid_rule} بيعتبره غير مطلوب، "
                                            "لنفس الخدمة. النظام مش بيختار من نفسه — محتاج مراجعة بشرية."
                                        ),
                                        "rule_ids": [a.rule_id, b.rule_id],
                                        "domain": domain,
                                        "domain_label": DOMAIN_LABELS.get(domain, domain),
                                        "service": service,
                                        "sources": [_source_of(a), _source_of(b)],
                                    }
                                )

                            # 2) شرط عددي: نطاق مستحيل (الحد الأدنى أكبر من الحد الأقصى)
                            if token[0] == "condition" and {ra.op, rb.op} == {"min", "max"}:
                                low_req, low_rule = (ra, a.rule_id) if ra.op == "min" else (rb, b.rule_id)
                                high_req, high_rule = (rb, b.rule_id) if ra.op == "min" else (ra, a.rule_id)
                                if low_req.value_num is not None and high_req.value_num is not None:
                                    if low_req.value_num > high_req.value_num:
                                        counter += 1
                                        findings.append(
                                            {
                                                "id": f"CF-{counter:03d}",
                                                "kind": "conflict",
                                                "severity": "high",
                                                "title": f"نطاق مستحيل في «{low_req.label}»",
                                                "explanation": (
                                                    f"{low_rule} بيقول لا يقل عن {low_req.value_num:g}، "
                                                    f"و{high_rule} بيقول لا يزيد عن {high_req.value_num:g}. "
                                                    "مفيش قيمة تحقق الاتنين مع بعض."
                                                ),
                                                "rule_ids": [a.rule_id, b.rule_id],
                                                "domain": domain,
                                                "domain_label": DOMAIN_LABELS.get(domain, domain),
                                                "service": service,
                                                "sources": [_source_of(a), _source_of(b)],
                                            }
                                        )

                            # 3) شرط يساوي قيمتين مختلفتين
                            if token[0] == "condition" and ra.op == "equals" and rb.op == "equals":
                                va, vb = _cond_value(ra), _cond_value(rb)
                                if va != vb:
                                    counter += 1
                                    findings.append(
                                        {
                                            "id": f"CF-{counter:03d}",
                                            "kind": "conflict",
                                            "severity": "medium",
                                            "title": f"قيمتين مختلفتين لـ «{ra.label}»",
                                            "explanation": (
                                                f"{a.rule_id} بيقول {_fmt_val(va)}، "
                                                f"و{b.rule_id} بيقول {_fmt_val(vb)}."
                                            ),
                                            "rule_ids": [a.rule_id, b.rule_id],
                                            "domain": domain,
                                            "domain_label": DOMAIN_LABELS.get(domain, domain),
                                            "service": service,
                                            "sources": [_source_of(a), _source_of(b)],
                                        }
                                    )

                            # 4) شرط يساوي يتعارض مع حد أدنى أو أقصى
                            if token[0] == "condition" and "equals" in {ra.op, rb.op} and (
                                "min" in {ra.op, rb.op} or "max" in {ra.op, rb.op}
                            ):
                                eq_req, eq_rule = (ra, a.rule_id) if ra.op == "equals" else (rb, b.rule_id)
                                bound_req, bound_rule = (rb, b.rule_id) if ra.op == "equals" else (ra, a.rule_id)
                                if eq_req.value_num is not None and bound_req.value_num is not None:
                                    broken = (
                                        (bound_req.op == "min" and eq_req.value_num < bound_req.value_num)
                                        or (bound_req.op == "max" and eq_req.value_num > bound_req.value_num)
                                    )
                                    if broken:
                                        bound_word = "لا يقل عن" if bound_req.op == "min" else "لا يزيد عن"
                                        counter += 1
                                        findings.append(
                                            {
                                                "id": f"CF-{counter:03d}",
                                                "kind": "conflict",
                                                "severity": "high",
                                                "title": f"تعارض شرط في «{eq_req.label}»",
                                                "explanation": (
                                                    f"{eq_rule} بيقول يساوي {eq_req.value_num:g}، "
                                                    f"بينما {bound_rule} بيقول {bound_word} {bound_req.value_num:g}."
                                                ),
                                                "rule_ids": [a.rule_id, b.rule_id],
                                                "domain": domain,
                                                "domain_label": DOMAIN_LABELS.get(domain, domain),
                                                "service": service,
                                                "sources": [_source_of(a), _source_of(b)],
                                            }
                                        )

                # 5) قاعدتين ساريتين لنفس الخدمة من مصدرين مختلفين = محتاجة توفيق
                if a.source_name != b.source_name:
                    counter += 1
                    findings.append(
                        {
                            "id": f"CF-{counter:03d}",
                            "kind": "duplicate",
                            "severity": "medium",
                            "title": "قاعدتين لنفس الخدمة من مصدرين مختلفين",
                            "explanation": (
                                f"{a.rule_id} من «{a.source_name}» و{b.rule_id} من «{b.source_name}» "
                                "بيغطوا نفس الخدمة. لازم يتحدد أي مصدر هو المرجع."
                            ),
                            "rule_ids": [a.rule_id, b.rule_id],
                            "domain": domain,
                            "domain_label": DOMAIN_LABELS.get(domain, domain),
                            "service": service,
                            "sources": [_source_of(a), _source_of(b)],
                        }
                    )

    return findings


def find_gaps(db: Session) -> List[dict]:
    versions = _current_versions(db)
    rules = {r.id: r for r in db.scalars(select(Rule)).all()}
    findings: List[dict] = []
    counter = 0

    required_covered: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
    forbidden_by: Dict[Tuple[str, str, str], List[RuleVersion]] = defaultdict(list)
    for version in versions:
        rule = rules.get(version.rule_id)
        if not rule:
            continue
        for req in version.requirements:
            if req.kind == "document":
                if req.op == "require":
                    required_covered[(rule.domain, version.service)].add(req.key)
                elif req.op == "forbid":
                    forbidden_by[(rule.domain, version.service, req.key)].append(version)

    checklists = db.scalars(select(ServiceChecklist)).all()
    for item in checklists:
        token = (item.domain, item.service)
        if item.doc_key not in required_covered.get(token, set()):
            forbid_versions = forbidden_by.get((item.domain, item.service, item.doc_key), [])
            counter += 1
            if forbid_versions:
                findings.append(
                    {
                        "id": f"GP-{counter:03d}",
                        "kind": "gap",
                        "severity": "high",
                        "title": f"تعارض مع القائمة الرسمية: «{item.doc_label}»",
                        "explanation": (
                            f"قائمة المستندات الرسمية لخدمة «{item.service}» بتطلب «{item.doc_label}»، "
                            f"لكن القاعدة ({', '.join(v.rule_id for v in forbid_versions)}) بتعتبره غير مطلوب."
                        ),
                        "rule_ids": [v.rule_id for v in forbid_versions],
                        "domain": item.domain,
                        "domain_label": DOMAIN_LABELS.get(item.domain, item.domain),
                        "service": item.service,
                        "sources": [f"{item.source_name} ({item.source_date.isoformat()})"]
                        + [_source_of(v) for v in forbid_versions],
                    }
                )
            else:
                findings.append(
                    {
                        "id": f"GP-{counter:03d}",
                        "kind": "gap",
                        "severity": "high",
                        "title": f"مستند مطلوب بدون قاعدة: «{item.doc_label}»",
                        "explanation": (
                            f"قائمة المستندات الرسمية لخدمة «{item.service}» بتطلب «{item.doc_label}»، "
                            "ومفيش أي قاعدة سارية بتعرّفه أو بتشرح شروطه."
                        ),
                        "rule_ids": [],
                        "domain": item.domain,
                        "domain_label": DOMAIN_LABELS.get(item.domain, item.domain),
                        "service": item.service,
                        "sources": [f"{item.source_name} ({item.source_date.isoformat()})"],
                    }
                )

    # الاتجاه التاني: قاعدة بتطلب مستند مش موجود في القائمة الرسمية.
    checklist_keys: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
    for item in checklists:
        checklist_keys[(item.domain, item.service)].add(item.doc_key)

    for version in versions:
        rule = rules.get(version.rule_id)
        if not rule:
            continue
        token = (rule.domain, version.service)
        if token not in checklist_keys:
            continue
        for req in version.requirements:
            if req.kind == "document" and req.op == "require" and req.key not in checklist_keys[token]:
                counter += 1
                findings.append(
                    {
                        "id": f"GP-{counter:03d}",
                        "kind": "undocumented",
                        "severity": "medium",
                        "title": f"قاعدة تطلب مستندًا غير مدرج رسميًا: «{req.label}»",
                        "explanation": (
                            f"{version.rule_id} بيطلب «{req.label}» في خدمة «{version.service}»، "
                            "لكنه مش موجود في قائمة المستندات الرسمية للخدمة."
                        ),
                        "rule_ids": [version.rule_id],
                        "domain": rule.domain,
                        "domain_label": DOMAIN_LABELS.get(rule.domain, rule.domain),
                        "service": version.service,
                        "sources": [_source_of(version)],
                    }
                )

    return findings


def analysis(db: Session) -> dict:
    conflicts = find_conflicts(db)
    gaps = find_gaps(db)
    return {
        "conflicts": conflicts,
        "gaps": gaps,
        "counts": {"conflicts": len(conflicts), "gaps": len(gaps)},
    }
