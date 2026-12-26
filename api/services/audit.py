"""كتابة أي حدث في سجل التغييرات. كل تعديل في النظام بيمر من هنا."""

from __future__ import annotations

import json
from typing import Optional

from sqlalchemy.orm import Session

from ..models import AuditEvent


def log(
    db: Session,
    *,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    summary: str,
    details: Optional[dict] = None,
) -> AuditEvent:
    event = AuditEvent(
        actor=actor or "system",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary,
        details=json.dumps(details or {}, ensure_ascii=False),
    )
    db.add(event)
    return event
