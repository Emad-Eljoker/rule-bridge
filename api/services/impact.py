"""تحليل أثر التغيير: مين بيتأثر لو القاعدة دي اتغيرت، بشكل متسلسل."""

from __future__ import annotations

from collections import deque
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..constants import DOMAIN_LABELS
from ..models import Application, Dependency, Rule, RuleVersion


def _graph(db: Session) -> Dict[str, List[str]]:
    """خريطة: القاعدة -> القواعد اللي بتعتمد عليها."""
    edges = db.scalars(select(Dependency)).all()
    graph: Dict[str, List[str]] = {}
    for edge in edges:
        graph.setdefault(edge.prerequisite_rule_id, []).append(edge.dependent_rule_id)
    return graph


def impact(db: Session, rule_id: str, version_id: Optional[int] = None) -> dict:
    rule = db.get(Rule, rule_id, options=[selectinload(Rule.versions)])
    if not rule:
        raise HTTPException(status_code=404, detail="القاعدة غير موجودة")

    version = None
    if version_id:
        version = db.get(RuleVersion, version_id)
        if not version or version.rule_id != rule_id:
            raise HTTPException(status_code=404, detail="الإصدار مش تابع للقاعدة دي")

    graph = _graph(db)

    # بحث بالعرض (BFS) عشان نلاقي أعمق سلسلة تأثير، مش المباشرين بس.
    affected: List[dict] = []
    visited = {rule_id}
    queue: deque = deque([(rule_id, 0, [rule_id])])

    while queue:
        current, depth, path = queue.popleft()
        for dependent in graph.get(current, []):
            if dependent in visited:
                continue
            visited.add(dependent)
            dependent_rule = db.get(Rule, dependent)
            if not dependent_rule:
                continue
            new_path = path + [dependent]
            affected.append(
                {
                    "id": dependent_rule.id,
                    "title": dependent_rule.title,
                    "domain": dependent_rule.domain,
                    "domain_label": DOMAIN_LABELS.get(dependent_rule.domain, dependent_rule.domain),
                    "depth": depth + 1,
                    "path": new_path,
                }
            )
            queue.append((dependent, depth + 1, new_path))

    affected.sort(key=lambda item: (item["depth"], item["id"]))

    # الطلبات المرتبطة بالقاعدة نفسها أو بأي قاعدة متأثرة.
    affected_ids = [rule_id] + [item["id"] for item in affected]
    apps = db.scalars(select(Application).where(Application.rule_id.in_(affected_ids))).all()
    affected_applications = []
    for app_row in apps:
        target = db.get(Rule, app_row.rule_id)
        affected_applications.append(
            {
                "id": app_row.id,
                "applicant_name": app_row.applicant_name,
                "rule_id": app_row.rule_id,
                "rule_title": target.title if target else "",
            }
        )

    if affected:
        note = (
            f"التغيير في {rule.id} بيوصل لـ {len(affected)} قاعدة مرتبطة، "
            f"و{len(affected_applications)} طلب محتاج مراجعة."
        )
    elif affected_applications:
        note = (
            f"مفيش قواعد تانية مرتبطة بـ {rule.id}، "
            f"لكن في {len(affected_applications)} طلب مرتبط بيها محتاج مراجعة."
        )
    else:
        note = "مفيش قواعد تانية مرتبطة بالقاعدة دي، فالتغيير واقف عندها."

    return {
        "rule_id": rule.id,
        "rule_title": rule.title,
        "version_no": version.version_no if version else None,
        "affected_rules": affected,
        "affected_applications": affected_applications,
        "note": note,
    }


def graph_data(db: Session) -> dict:
    """بيانات الرسم البياني للعلاقات، للعرض في الواجهة."""
    rules = db.scalars(select(Rule).order_by(Rule.id)).all()
    edges = db.scalars(select(Dependency).order_by(Dependency.id)).all()
    nodes = [
        {
            "id": r.id,
            "title": r.title,
            "domain": r.domain,
            "domain_label": DOMAIN_LABELS.get(r.domain, r.domain),
        }
        for r in rules
    ]
    links = [
        {
            "id": e.id,
            "source": e.prerequisite_rule_id,
            "target": e.dependent_rule_id,
            "note": e.note,
        }
        for e in edges
    ]
    return {"nodes": nodes, "links": links}
