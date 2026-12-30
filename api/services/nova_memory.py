"""
خدمة الذاكرة المهنية الدائمة لمساعد NOVA 4.0 (Persistent Career Memory — SQLite & Neon PostgreSQL).

- تحفظ حقائق وتفضيلات المستخدم عبر الجلسات (الهدف الوظيفي، الراتب المستهدف، نمط العمل المفضل،
  نقاط القوة والضعف من الاختبارات، تفضيلات الإتاحة، أو أي ملاحظة يطلب من NOVA تذكّرها).
- تستخدم Upsert آمن على (profile_id, memory_key) لتحديث نفس المعلومة بدون تكرار.
- لا تخزّن أبدًا بيانات حساسة مثل الرقم القومي أو كلمات المرور.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import NovaMemory, UserProfile, utcnow

VALID_MEMORY_CATEGORIES = {
    "goal",
    "salary",
    "preference",
    "skill",
    "exam_note",
    "accessibility",
    "fact",
}

CATEGORY_LABELS_AR: Dict[str, str] = {
    "goal": "هدف مهني",
    "salary": "راتب مستهدف",
    "preference": "تفضيل عمل",
    "skill": "مهارة وتعلّم",
    "exam_note": "نتيجة اختبار",
    "accessibility": "إتاحة ودعم",
    "fact": "معلومة شخصية",
}

# فلترة بسيطة لمنع حفظ أرقام قومية مصرية (14 رقمًا) أو كلمات سر في الذاكرة
_NATIONAL_ID_RE = re.compile(r"\b[23]\d{13}\b")
_SECRET_HINT_RE = re.compile(r"(باسورد|كلمة\s*المرور|كلمة\s*السر|password|secret|api[_\s-]?key)", re.IGNORECASE)


def _clean_memory_text(raw: str) -> str:
    txt = re.sub(r"\s+", " ", str(raw or "")).strip()
    txt = _NATIONAL_ID_RE.sub("[رقم محجوب]", txt)
    return txt[:280]


def _slug_key(category: str, key_hint: str, content: str) -> str:
    raw = (key_hint or "").strip().lower()
    raw = re.sub(r"[^a-z0-9_]+", "_", raw).strip("_")
    if raw:
        return raw[:60]
    digest = hashlib.sha256(f"{category}|{content.lower()}".encode("utf-8")).hexdigest()[:10]
    return f"{category}_{digest}"


def format_memory_row(row: NovaMemory) -> Dict[str, Any]:
    return {
        "id": row.id,
        "category": row.category,
        "category_label": CATEGORY_LABELS_AR.get(row.category, "معلومة"),
        "memory_key": row.memory_key,
        "content": row.content,
        "source": row.source,
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
    }


def list_user_memories(
    db: Session,
    user: Optional[UserProfile],
    limit: int = 16,
) -> List[Dict[str, Any]]:
    if user is None:
        return []
    rows = db.scalars(
        select(NovaMemory)
        .where(NovaMemory.profile_id == user.id)
        .order_by(NovaMemory.updated_at.desc(), NovaMemory.id.desc())
        .limit(max(1, min(40, int(limit))))
    ).all()
    return [format_memory_row(r) for r in rows]


def upsert_user_memory(
    db: Session,
    user: Optional[UserProfile],
    *,
    category: str = "fact",
    memory_key: str = "",
    content: str = "",
    source: str = "auto",
) -> Optional[Dict[str, Any]]:
    if user is None:
        return None
    cleaned = _clean_memory_text(content)
    if len(cleaned) < 4 or _SECRET_HINT_RE.search(cleaned):
        return None

    cat = (category or "fact").strip().lower()
    if cat not in VALID_MEMORY_CATEGORIES:
        cat = "fact"
    mkey = _slug_key(cat, memory_key, cleaned)

    existing = db.scalar(
        select(NovaMemory).where(
            NovaMemory.profile_id == user.id,
            NovaMemory.memory_key == mkey,
        )
    )
    if existing is not None:
        existing.category = cat
        existing.content = cleaned
        existing.source = (source or "auto")[:24]
        existing.updated_at = utcnow()
        db.commit()
        db.refresh(existing)
        return format_memory_row(existing)

    # حد أقصى 25 ذاكرة فعّالة لكل مستخدم للحفاظ على سياق سريع ومركّز
    count_rows = db.scalars(
        select(NovaMemory)
        .where(NovaMemory.profile_id == user.id)
        .order_by(NovaMemory.updated_at.asc(), NovaMemory.id.asc())
    ).all()
    if len(count_rows) >= 25:
        for old_row in count_rows[: len(count_rows) - 24]:
            db.delete(old_row)

    row = NovaMemory(
        profile_id=user.id,
        category=cat,
        memory_key=mkey,
        content=cleaned,
        source=(source or "auto")[:24],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return format_memory_row(row)


def delete_user_memory(db: Session, user: UserProfile, memory_id: int) -> bool:
    row = db.scalar(
        select(NovaMemory).where(
            NovaMemory.id == int(memory_id),
            NovaMemory.profile_id == user.id,
        )
    )
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def extract_and_save_memories_from_text(
    db: Session,
    user: Optional[UserProfile],
    user_message: str,
) -> List[Dict[str, Any]]:
    """استخراج ذكي وفوري (صفر تأخير) للتفضيلات المهنية الصريحة من رسالة المستخدم."""
    if user is None:
        return []
    msg = (user_message or "").strip()
    if len(msg) < 6 or _SECRET_HINT_RE.search(msg):
        return []

    saved: List[Dict[str, Any]] = []
    low = msg.lower()

    # 1) طلب تذكّر صريح ("افتكر إني..." / "تذكر أن..." / "سجل عندك...")
    rem_match = re.search(r"(?:افتكر|تذكر|تذكّر|سج[لّ]\s*عندك|خليك\s*فاكر)\s*(?:إن[ي]?|ان[ي]?|أن[ني]?|انني)?\s*(.+)", msg)
    if rem_match:
        note = rem_match.group(1).strip(" .،!؟")
        if len(note) >= 5:
            item = upsert_user_memory(
                db, user, category="fact", memory_key="", content=note, source="auto"
            )
            if item:
                saved.append(item)

    # 2) الراتب المستهدف (مثال: "مرتب 15 ألف" أو "راتب لا يقل عن 12000")
    sal_match = re.search(r"(?:مرتب|راتب|salary)[^\d]{0,20}(\d{1,3}(?:[,\s]?\d{3})?|\d{1,2}\s*(?:ألف|الف|k))", msg, re.IGNORECASE)
    if sal_match:
        raw_sal = sal_match.group(1).strip()
        item = upsert_user_memory(
            db,
            user,
            category="salary",
            memory_key="target_salary",
            content=f"الراتب المستهدف الذي ذكره المستخدم: {raw_sal} جنيه مصري تقريبًا.",
            source="auto",
        )
        if item:
            saved.append(item)

    # 3) تفضيل نمط العمل (أونلاين / هجين / دوام جزئي)
    if any(w in low for w in ("أونلاين فقط", "اونلاين فقط", "شغل من البيت", "عن بعد فقط", "remote only", "عايز شغل أونلاين", "عايز شغل اونلاين")):
        item = upsert_user_memory(
            db,
            user,
            category="preference",
            memory_key="work_mode_pref",
            content="يفضّل العمل أونلاين / عن بُعد (Remote) بشكل أساسي.",
            source="auto",
        )
        if item:
            saved.append(item)
    elif any(w in low for w in ("دوام جزئي", "part time", "بارت تايم", "طالب وعايز شغل")):
        item = upsert_user_memory(
            db,
            user,
            category="preference",
            memory_key="work_schedule_pref",
            content="يبحث عن فرص بدوام جزئي أو مناسبة للطلاب (Part-time / Student-friendly).",
            source="auto",
        )
        if item:
            saved.append(item)

    # 4) هدف مهني صريح ("عايز أشتغل ..." / "هدفي أبقى ...")
    goal_match = re.search(
        r"(?:عايز\s*أشتغل|عايز\s*اشتغل|نفسي\s*أشتغل|هدفي\s*(?:أبقى|ابقى|أكون|اكون)|بتعلم|بذاكر)\s+([A-Za-z0-9\u0600-\u06FF+#./\s]{3,55})",
        msg,
    )
    if goal_match:
        goal_txt = goal_match.group(1).strip(" .،!؟")
        # تجاهل العبارات العامة مثل "شغل أونلاين"
        if len(goal_txt) >= 3 and goal_txt.lower() not in {"شغل", "وظيفة", "أونلاين", "اونلاين", "في البيت"}:
            item = upsert_user_memory(
                db,
                user,
                category="goal",
                memory_key="career_goal",
                content=f"الهدف المهني / مجال التعلّم الحالي: {goal_txt}.",
                source="auto",
            )
            if item:
                saved.append(item)

    # 5) تفضيلات الإتاحة والدعم
    if any(w in low for w in ("أنا كفيف", "انا كفيف", "ضعيف بصر", "قارئ شاشة", "screen reader", "ذوي الهمم")):
        item = upsert_user_memory(
            db,
            user,
            category="accessibility",
            memory_key="accessibility_pref",
            content="يستخدم التفاعل الصوتي الكامل ويفضّل شرح الخطوات والخيارات بوضوح صوتي كامل وفرص ذوي الهمم.",
            source="auto",
        )
        if item:
            saved.append(item)

    return saved


def build_memory_prompt_block(db: Optional[Session], user: Optional[UserProfile]) -> str:
    if db is None or user is None:
        return ""
    try:
        items = list_user_memories(db, user, limit=12)
    except Exception:
        return ""
    if not items:
        return ""
    lines = [f"  - [{m['category_label']}] {m['content']}" for m in items]
    return (
        "\n\nالذاكرة المهنية الدائمة لهذا المستخدم (محفوظة من جلساته السابقة — استخدمها بذكاء وطبيعية دون أن تكرر أسئلة تعرف إجابتها بالفعل):\n"
        + "\n".join(lines)
    )
