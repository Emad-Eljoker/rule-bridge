"""
خدمة فريق التطوير (Our Team — Easy Way Development Team · RULE BRIDGE).

توفر:
  - جدول قاعدة بيانات TeamMember (يعمل تلقائيًا على SQLite وNeon PostgreSQL)
  - زرع أعضاء الفريق الأساسيين مع أدوارهم الهندسية الكاملة في مشروع RULE BRIDGE
  - توليد رمز QR قياسي ISO حقيقي (Vector SVG عبر segno مع Quiet Zone=4 وomitsize=True)
    يشير إلى الرابط القصير النظيف /team/{slug} ليُمسح فورًا بكاميرا أي هاتف من الكارنيه المطبوع
  - إدارة كاملة للأدمن (إضافة / تعديل / حذف / رفع صورة عضو جديد) مباشرة من لوحة التحكم
"""

from __future__ import annotations

import io
import json
import re
from typing import Any, Dict, List, Optional

import segno
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import TeamMember, UserProfile, utcnow
from . import audit

DEFAULT_TEAM_MEMBERS: List[Dict[str, Any]] = [
    {
        "slug": "emad-nagy",
        "member_code": "EW-001",
        "name_en": "ENG. EMAD NAGY",
        "name_ar": "م. عماد ناجي",
        "title_en": "Founder & Team Lead",
        "title_ar": "مؤسس وقائد فريق التطوير",
        "department": "Easy Way Development Team",
        "project_role": (
            "مؤسس فريق Easy Way وقائد التطوير والمشرف الهندسي لمشروع RULE BRIDGE؛ "
            "قاد تصميم المعمارية الخلفية (FastAPI + SQLAlchemy + Neon PostgreSQL)، "
            "وربط محرك الذكاء الاصطناعي الهجين (Gemini AI + Deep Egyptian RAG)، "
            "ونظام الصلاحيات RBAC والنشر السحابي الإنتاجي."
        ),
        "highlights": [
            "تصميم المعمارية الكاملة للنظام الخلفي وقاعدة البيانات العلائقية (20 جدولًا على Neon PostgreSQL).",
            "بناء وربط محرك الذكاء الاصطناعي الهجين (Gemini Interactions API + Failover + Egyptian RAG).",
            "قيادة فريق التطوير ومراجعة الكود وتأمين المصادقة (PBKDF2 + RBAC + Audit Trail) والنشر على Vercel.",
            "بناء تطبيق الموبايل Android بـ Flutter & Dart وإدارة تكامل الويب مع الـ REST API.",
        ],
        "skills": ["Software Development", "Web Solutions", "Mobile Apps", "System Automation"],
        "photo_url": "team/emad-nagy.jpg",
        "sort_order": 1,
    },
    {
        "slug": "shaza-mohamed",
        "member_code": "EW-002",
        "name_en": "SHAZA MOHAMED",
        "name_ar": "شذى محمد",
        "title_en": "QA & Testing Engineer",
        "title_ar": "مهندسة اختبار وضمان الجودة",
        "department": "Easy Way Development Team",
        "project_role": (
            "مهندسة اختبار البرمجيات وضمان الجودة في مشروع RULE BRIDGE؛ "
            "مسؤولة عن صياغة سيناريوهات الاختبار الشاملة، فحص مسارات التسجيل والصلاحيات، "
            "التحقق من دقة رموز الـ QR وطباعة الشهادات والـ CV، وتتبع وإغلاق الأخطاء قبل كل إطلاق."
        ),
        "highlights": [
            "تنفيذ اختبارات الجودة الشاملة (End-to-End QA) لجميع صفحات المنصة وتدفقات المستخدمين.",
            "فحص مسح رموز الـ QR على الهواتف واختبار طباعة الشهادات والـ CV بصيغة A4 PDF.",
            "توثيق وتتبع الأخطاء (Bug Tracking) والتحقق من اختبارات الـ API الآلية (Pytest).",
            "مراجعة توافق الواجهة العربية RTL وتجربة الاستخدام على الديسكتوب والهواتف المحمولة.",
        ],
        "skills": ["Software Testing", "Bug Tracking", "Quality Assurance", "Test Automation"],
        "photo_url": "team/shaza-mohamed.jpg",
        "sort_order": 2,
    },
    {
        "slug": "retaj-eid",
        "member_code": "EW-003",
        "name_en": "RETAJ EID",
        "name_ar": "ريتاج عيد",
        "title_en": "Frontend & UI/UX Developer",
        "title_ar": "مطورة واجهات وتجربة المستخدم",
        "department": "Easy Way Development Team",
        "project_role": (
            "مطورة واجهات الويب وتجربة المستخدم (UI/UX) في مشروع RULE BRIDGE؛ "
            "شاركت في تصميم وبناء الواجهة العربية المتجاوبة RTL، شاشة الدخول المقسّمة، "
            "قوالب السيرة الذاتية ATS والشهادات الفاخرة، وأدوات إتاحة الوصول لذوي الهمم."
        ),
        "highlights": [
            "تصميم وتنسيق واجهات المنصة الحديثة بنظام ألوان وخطوط احترافي (IBM Plex Arabic + Inter).",
            "بناء تجربة المستخدم السلسة للوحة التحكم التنفيذية وبوابة الوظائف والنوافذ المنبثقة.",
            "تصميم قوالب الـ CV التنفيذية الـ 3 وتنسيقات الطباعة A4 للشهادات وكروت الهوية.",
            "تطبيق معايير إتاحة الوصول (تكبير الخط والتباين العالي) والتجاوب الكامل مع الهواتف.",
        ],
        "skills": ["UI/UX Design", "Frontend Web", "Responsive UI", "Design Systems"],
        "photo_url": "team/retaj-eid.jpg",
        "sort_order": 3,
    },
    {
        "slug": "jannat-mohamed",
        "member_code": "EW-004",
        "name_en": "JANNAT MOHAMED",
        "name_ar": "جنات محمد",
        "title_en": "Backend & Database Developer",
        "title_ar": "مطورة الخلفية وقواعد البيانات",
        "department": "Easy Way Development Team",
        "project_role": (
            "مطورة الأنظمة الخلفية وقواعد البيانات في مشروع RULE BRIDGE؛ "
            "شاركت في تطوير خدمات الـ API للوظائف والتقديم السريع وبوابة الشركات الموثّقة B2B، "
            "وتنظيم علاقات الجداول ونظام ترتيب المرشحين ATS وتصدير تقارير Excel."
        ),
        "highlights": [
            "المشاركة في تطوير نقاط نهاية FastAPI لإدارة الوظائف والتقديمات وحساب نسب التوافق.",
            "تنظيم جداول الشركات الموثّقة وجسر مسوغات التعيين الـ 8 ونظام الإشعارات الفورية.",
            "دعم تقارير تصدير المرشحين والمستخدمين بصيغة Excel CSV بترميز عربي سليم (UTF-8 BOM).",
            "المساهمة في اختبارات التكامل وفحص استقرار قاعدة البيانات السحابية.",
        ],
        "skills": ["Python & APIs", "Database Design", "System Security", "Cloud Deploy"],
        "photo_url": "team/jannat-mohamed.jpg",
        "sort_order": 4,
    },
    {
        "slug": "malak-hamada",
        "member_code": "EW-005",
        "name_en": "MALAK HAMADA",
        "name_ar": "ملك حماده",
        "title_en": "AI & Data Content Specialist",
        "title_ar": "متخصصة بيانات ومحتوى ذكي",
        "department": "Easy Way Development Team",
        "project_role": (
            "متخصصة إعداد البيانات والمحتوى الذكي في مشروع RULE BRIDGE؛ "
            "مسؤولة عن تجميع وتدقيق أدلة الأوراق الرسمية ومسوغات التعيين في مصر، "
            "وبناء خرائط المهارات وبنوك أسئلة الاختبارات التي يعتمد عليها المستشار الذكي."
        ),
        "highlights": [
            "إعداد وتوثيق قاعدة معرفة 25+ خدمة وإجراء مصري رسمي بالعامية المصرية والروابط الحكومية (.gov.eg).",
            "تنظيم خرائط التعلم والكورسات المدمجة لـ 16 مسارًا مهنيًا مطلوبًا في سوق العمل المصري.",
            "مراجعة بنوك أسئلة الاختبارات الفنية وتقييم جودة إجابات المستشار الذكي AI.",
            "تجهيز بيانات فرص الطلاب وذوي الهمم والتدريبات المجانية داخل المنصة.",
        ],
        "skills": ["AI & Prompts", "Data Research", "Official Docs", "Career Roadmaps"],
        "photo_url": "team/malak-hamada.jpg",
        "sort_order": 5,
    },
]


def _slugify(raw: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", (raw or "").strip().lower()).strip("-")
    return s[:48] or "member"


def _build_member_qr_svg(url: str) -> str:
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", xmldecl=False, svgclass="segno-qr", dark="#000000", light="#ffffff", border=4, omitsize=True)
    return buf.getvalue().decode("utf-8")


def _clean_origin(origin: Optional[str]) -> str:
    raw = (origin or "").strip().rstrip("/")
    if raw.startswith("http://") or raw.startswith("https://"):
        return raw
    return "https://rule-bridge.vercel.app"


def _parse_json_list(raw: str) -> List[str]:
    try:
        arr = json.loads(raw or "[]")
        return [str(x).strip() for x in arr if str(x).strip()] if isinstance(arr, list) else []
    except Exception:
        return []


def _format_member(m: TeamMember, origin: str, include_qr: bool = True) -> Dict[str, Any]:
    base = _clean_origin(origin)
    profile_url = f"{base}/team/{m.slug}"
    skills = _parse_json_list(m.skills_json)[:4]
    while len(skills) < 4:
        skills.append(["Software Dev", "Web Solutions", "Mobile Apps", "Teamwork"][len(skills)])
    return {
        "slug": m.slug,
        "member_code": m.member_code,
        "name_en": m.name_en,
        "name_ar": m.name_ar,
        "title_en": m.title_en,
        "title_ar": m.title_ar,
        "department": m.department or "Easy Way Development Team",
        "project_role": m.project_role,
        "highlights": _parse_json_list(m.highlights_json),
        "skills": skills,
        "photo_url": m.photo_url or "",
        "sort_order": int(m.sort_order or 10),
        "is_active": bool(m.is_active),
        "profile_url": profile_url,
        "qr_svg": _build_member_qr_svg(profile_url) if include_qr else "",
        "created_at": m.created_at.isoformat() + "Z",
        "updated_at": m.updated_at.isoformat() + "Z",
    }


def ensure_seeded_team(db: Session) -> None:
    """يزرع أعضاء الفريق الخمسة بشكل آمن دون تعديل أي تغييرات قام بها الأدمن لاحقًا."""
    changed = False
    for item in DEFAULT_TEAM_MEMBERS:
        if db.get(TeamMember, item["slug"]) is None:
            row = TeamMember(
                slug=item["slug"],
                member_code=item["member_code"],
                name_en=item["name_en"],
                name_ar=item["name_ar"],
                title_en=item["title_en"],
                title_ar=item["title_ar"],
                department=item["department"],
                project_role=item["project_role"],
                highlights_json=json.dumps(item["highlights"], ensure_ascii=False),
                skills_json=json.dumps(item["skills"], ensure_ascii=False),
                photo_url=item["photo_url"],
                sort_order=item["sort_order"],
                is_active=True,
            )
            db.add(row)
            changed = True
    if changed:
        db.commit()


def list_team_members(db: Session, origin: str = "", include_inactive: bool = False) -> Dict[str, Any]:
    ensure_seeded_team(db)
    stmt = select(TeamMember).order_by(TeamMember.sort_order.asc(), TeamMember.created_at.asc())
    if not include_inactive:
        stmt = stmt.where(TeamMember.is_active.is_(True))
    rows = db.scalars(stmt).all()
    items = [_format_member(m, origin=origin, include_qr=True) for m in rows]
    return {
        "team_name": "Easy Way Development Team",
        "school_name": "مدرسة الأورمان الثانوية لتكنولوجيا الحاسبات والإلكترونيات بالمعادي",
        "tagline": "حلول برمجية تسهل حياتك",
        "count": len(items),
        "members": items,
    }


def get_team_member(db: Session, slug: str, origin: str = "") -> Dict[str, Any]:
    ensure_seeded_team(db)
    clean_slug = _slugify(slug)
    row = db.get(TeamMember, clean_slug)
    if row is None or not row.is_active:
        raise HTTPException(status_code=404, detail="عضو الفريق غير موجود.")
    return _format_member(row, origin=origin, include_qr=True)


def admin_upsert_team_member(db: Session, payload, admin_user: UserProfile, origin: str = "") -> Dict[str, Any]:
    ensure_seeded_team(db)
    slug = _slugify(payload.slug or payload.name_en)
    existing = db.get(TeamMember, slug)

    photo_val = (payload.photo_url or "").strip()
    if photo_val and not (
        photo_val.startswith("team/")
        or photo_val.startswith("data:image/")
        or photo_val.startswith("https://")
        or photo_val.startswith("http://")
    ):
        raise HTTPException(status_code=422, detail="رابط الصورة غير صالح.")
    if len(photo_val) > 650000:
        raise HTTPException(status_code=422, detail="حجم الصورة كبير جدًا — يرجى اختيار صورة أصغر.")

    skills_clean = [s.strip() for s in (payload.skills or []) if s and s.strip()][:4]
    highlights_clean = [h.strip() for h in (payload.highlights or []) if h and h.strip()][:8]

    if existing is None:
        total = len(db.scalars(select(TeamMember)).all())
        code = (payload.member_code or "").strip() or f"EW-{total + 1:03d}"
        row = TeamMember(
            slug=slug,
            member_code=code,
            name_en=payload.name_en.strip().upper(),
            name_ar=payload.name_ar.strip(),
            title_en=payload.title_en.strip(),
            title_ar=payload.title_ar.strip(),
            department=(payload.department or "Easy Way Development Team").strip(),
            project_role=payload.project_role.strip(),
            highlights_json=json.dumps(highlights_clean, ensure_ascii=False),
            skills_json=json.dumps(skills_clean, ensure_ascii=False),
            photo_url=photo_val,
            sort_order=int(payload.sort_order or (total + 1)),
            is_active=bool(payload.is_active),
        )
        db.add(row)
        action_summary = f"إضافة عضو فريق جديد: {row.name_ar} ({row.title_en})"
    else:
        row = existing
        if payload.member_code:
            row.member_code = payload.member_code.strip()
        row.name_en = payload.name_en.strip().upper()
        row.name_ar = payload.name_ar.strip()
        row.title_en = payload.title_en.strip()
        row.title_ar = payload.title_ar.strip()
        if payload.department:
            row.department = payload.department.strip()
        row.project_role = payload.project_role.strip()
        if payload.highlights is not None:
            row.highlights_json = json.dumps(highlights_clean, ensure_ascii=False)
        if payload.skills is not None:
            row.skills_json = json.dumps(skills_clean, ensure_ascii=False)
        if photo_val:
            row.photo_url = photo_val
        row.sort_order = int(payload.sort_order or row.sort_order)
        row.is_active = bool(payload.is_active)
        row.updated_at = utcnow()
        action_summary = f"تحديث بيانات عضو الفريق: {row.name_ar} ({row.title_en})"

    audit.log(
        db,
        actor=f"{admin_user.full_name} ({admin_user.email})",
        action="admin_user_updated",
        entity_type="team",
        entity_id=slug,
        summary=action_summary,
        details={"slug": slug, "name_en": row.name_en, "title_en": row.title_en},
    )
    db.commit()
    db.refresh(row)
    return _format_member(row, origin=origin, include_qr=True)


def admin_delete_team_member(db: Session, slug: str, admin_user: UserProfile) -> Dict[str, Any]:
    clean_slug = _slugify(slug)
    row = db.get(TeamMember, clean_slug)
    if row is None:
        raise HTTPException(status_code=404, detail="عضو الفريق غير موجود.")
    name_ar = row.name_ar
    db.delete(row)
    audit.log(
        db,
        actor=f"{admin_user.full_name} ({admin_user.email})",
        action="admin_user_updated",
        entity_type="team",
        entity_id=clean_slug,
        summary=f"حذف عضو من فريق العمل: {name_ar}",
        details={"slug": clean_slug},
    )
    db.commit()
    return {"deleted": True, "slug": clean_slug}
