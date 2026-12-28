"""
خدمات بوابة الشركات الموثّقة B2B وجسر مسوغات التعيين المصرية والأسئلة المخصصة (RULE BRIDGE 4.0).

تشمل:
1) دليل وملفات الشركات المصرية الموثّقة (CompanyProfile) + مساحة عمل مسؤول التوظيف.
2) جسر مسوغات التعيين الرسمية الـ 8 في مصر (OnboardingTask) المربوط مباشرة بدليل الأوراق الرسمية.
3) أسئلة الاختبارات الفنية المخصصة لكل وظيفة (CustomJobQuestion) والمدمجة تلقائيًا في اختبارات الـ QR.
4) محرك ترتيب المرشحين آليًا بدرجة الملاءمة الكلية (Hiring Fit Score %) + تصدير Excel CSV بترميز UTF-8 BOM.
"""

from __future__ import annotations

import csv
import io
import json
import re
import secrets
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import quote_plus

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    CompanyProfile,
    CourseProgress,
    CustomJobQuestion,
    ExamAttempt,
    JobApplication,
    JobPosting,
    OnboardingTask,
    UserProfile,
    utcnow,
)
from .auth_service import DEMO_RECRUITER_ID, ensure_demo_accounts
from .notifications import create_notification
from .smart_search import normalize_ar

# ---------------------------------------------------------------------------
# 1) مسوغات التعيين الرسمية الـ 8 في مصر (Official Egyptian Onboarding Docs)
# ---------------------------------------------------------------------------

EGYPT_ONBOARDING_DOCS: List[Dict[str, str]] = [
    {
        "doc_key": "national_id",
        "doc_label": "صورة بطاقة الرقم القومي السارية",
        "doc_guide_query": "تجديد بطاقة الرقم القومي",
    },
    {
        "doc_key": "birth_certificate",
        "doc_label": "أصل شهادة الميلاد المميكنة",
        "doc_guide_query": "شهادة ميلاد",
    },
    {
        "doc_key": "degree_cert",
        "doc_label": "أصل شهادة المؤهل الدراسي / إثبات القيد للطلاب",
        "doc_guide_query": "قيد جامعي",
    },
    {
        "doc_key": "criminal_record",
        "doc_label": "صحيفة الحالة الجنائية (فيش وتشبيه موجه للشركة)",
        "doc_guide_query": "فيش وتشبيه",
    },
    {
        "doc_key": "work_cert",
        "doc_label": "كعب عمل من مكتب العمل المختص",
        "doc_guide_query": "كعب عمل",
    },
    {
        "doc_key": "insurance_print",
        "doc_label": "برنت تأمينات اجتماعية (الرقم التأميني)",
        "doc_guide_query": "برنت تأمينات",
    },
    {
        "doc_key": "military_cert",
        "doc_label": "شهادة الموقف من التجنيد (للذكور — 6/7 جند أو تأجيل)",
        "doc_guide_query": "ورق الجيش",
    },
    {
        "doc_key": "medical_111",
        "doc_label": "استمارة الكشف الطبي للتعيين (نموذج 111)",
        "doc_guide_query": "نموذج 111",
    },
]

_ONBOARDING_ORDER: Dict[str, int] = {
    item["doc_key"]: idx for idx, item in enumerate(EGYPT_ONBOARDING_DOCS)
}

ONBOARDING_STATUS_LABELS: Dict[str, str] = {
    "pending": "قيد التجهيز",
    "ready": "جاهز لدى المرشح",
    "verified_by_hr": "معتمد من الـ HR",
}


def onboarding_docs_preview() -> List[Dict[str, str]]:
    return [
        {
            "doc_key": d["doc_key"],
            "doc_label": d["doc_label"],
            "doc_guide_query": d["doc_guide_query"],
            "guide_link": f"#/docs?q={quote_plus(d['doc_guide_query'])}",
        }
        for d in EGYPT_ONBOARDING_DOCS
    ]


# ---------------------------------------------------------------------------
# 2) دليل الشركات والمؤسسات المصرية الموثّقة (CompanyProfile)
# ---------------------------------------------------------------------------

SEED_COMPANIES: List[Dict] = [
    {
        "id": "CMP-PAYMOB",
        "slug": "paymob",
        "owner_profile_id": DEMO_RECRUITER_ID,
        "name": "Paymob (باي موب)",
        "sector": "التكنولوجيا المالية (Fintech)",
        "company_size": "500 - 1,000 موظف",
        "city": "القاهرة الجديدة",
        "address": "التجمع الخامس، القاهرة الجديدة، مصر",
        "lat": 30.0250,
        "lng": 31.4913,
        "website": "https://paymob.com/en/egy/careers",
        "description": "منصة رائدة للبنية التحتية للمدفوعات الإلكترونية والتكنولوجيا المالية في مصر والشرق الأوسط وشمال أفريقيا، توفّر فرصًا هندسية وفرص دعم عملاء أونلاين وتدريبًا للطلاب.",
        "pwd_policy": "بيئة عمل دامجة ومجهزة بالكامل مع خيارات عمل أونلاين مرن لذوي الهمم.",
        "verified": True,
        "match_tokens": ["paymob", "باي موب"],
    },
    {
        "id": "CMP-VODAFONE",
        "slug": "vodafone-egypt",
        "owner_profile_id": None,
        "name": "Vodafone Egypt — VOIS",
        "sector": "الاتصالات والحلول الرقمية",
        "company_size": "5,000+ موظف",
        "city": "القاهرة — المعادي / القرية الذكية",
        "address": "القرية التكنولوجية بالمعادي والقرية الذكية، القاهرة والجيزة",
        "lat": 29.9692,
        "lng": 31.2784,
        "website": "https://careers.vodafone.com/egypt",
        "description": "أكبر مركز عالمي للحلول الرقمية وهندسة البرمجيات والموارد البشرية في مصر، يقدّم وظائف تقنية وتدريبات صيفية للطلاب.",
        "pwd_policy": "سياسة توظيف شاملة لذوي الهمم مع دعم كامل للعمل عن بُعد ومقرات مجهزة بالكامل.",
        "verified": True,
        "match_tokens": ["vodafone", "vois", "فودافون"],
    },
    {
        "id": "CMP-FAWRY",
        "slug": "fawry",
        "owner_profile_id": None,
        "name": "Fawry (فوري)",
        "sector": "المدفوعات الإلكترونية (Fintech)",
        "company_size": "1,000 - 5,000 موظف",
        "city": "الجيزة — القرية الذكية",
        "address": "القرية الذكية، طريق مصر إسكندرية الصحراوي، الجيزة",
        "lat": 30.0715,
        "lng": 31.0170,
        "website": "https://www.fawry.com/careers/",
        "description": "الشركة المصرية الرائدة في التحول الرقمي والمدفوعات الإلكترونية للبنوك والتجار والأفراد في جميع محافظات مصر.",
        "pwd_policy": "فرص عمل أونلاين في اختبار البرمجيات QA والخدمات الرقمية مع إرشاد مهني.",
        "verified": True,
        "match_tokens": ["fawry", "فوري"],
    },
    {
        "id": "CMP-LUCIQ",
        "slug": "luciq",
        "owner_profile_id": None,
        "name": "Luciq (Instabug سابقًا)",
        "sector": "تطوير أدوات الموبايل والـ SaaS",
        "company_size": "200 - 500 موظف",
        "city": "القاهرة — المعادي",
        "address": "المعادي، القاهرة، مصر",
        "lat": 29.9690,
        "lng": 31.2775,
        "website": "https://www.luciq.com/company/careers",
        "description": "شركة برمجيات مصرية عالمية تطور منصات جودة وتتبع أخطاء تطبيقات الموبايل والويب المستخدمة عالميًا.",
        "pwd_policy": "عمل أونلاين 100% بمواعيد مرنة مناسبة لذوي الهمم والطلاب.",
        "verified": True,
        "match_tokens": ["luciq", "instabug"],
    },
    {
        "id": "CMP-VALEO",
        "slug": "valeo-egypt",
        "owner_profile_id": None,
        "name": "Valeo Egypt (فاليو مصر)",
        "sector": "برمجيات السيارات والأنظمة المدمجة",
        "company_size": "2,000 - 5,000 موظف",
        "city": "الجيزة — القرية الذكية",
        "address": "مباني فاليو، القرية الذكية، الجيزة",
        "lat": 30.0702,
        "lng": 31.0211,
        "website": "https://www.valeo.com/en/egypt/",
        "description": "أكبر مركز هندسي لبرمجيات السيارات والأنظمة المدمجة والذكاء الاصطناعي في مصر والمنطقة.",
        "pwd_policy": "مبانٍ هندسية حديثة مجهزة وفق المعايير العالمية للسلامة وإتاحة الوصول.",
        "verified": True,
        "match_tokens": ["valeo", "فاليو"],
    },
    {
        "id": "CMP-ORANGE",
        "slug": "orange-egypt",
        "owner_profile_id": None,
        "name": "Orange Egypt & Digital Center",
        "sector": "الاتصالات، التحول الرقمي، والتدريب المجاني",
        "company_size": "2,000 - 5,000 موظف",
        "city": "الجيزة — القرية الذكية",
        "address": "مبنى أورانج، القرية الذكية والمعادي، القاهرة والجيزة",
        "lat": 30.0706,
        "lng": 31.0199,
        "website": "https://www.orange.eg/",
        "description": "شركة اتصالات وتحول رقمي رائدة، وتدير مركز Orange Digital Center لتدريب الشباب والطلاب مجانًا في Flutter وUI/UX والويب.",
        "pwd_policy": "برامج تدريب وتوظيف شاملة لذوي الهمم وفرص عمل أونلاين في تصميم الواجهات.",
        "verified": True,
        "match_tokens": ["orange", "أورانج", "اورانج"],
    },
    {
        "id": "CMP-BANQUEMISR",
        "slug": "banque-misr",
        "owner_profile_id": None,
        "name": "بنك مصر — قطاع التحول الرقمي",
        "sector": "القطاع المصرفي والخدمات المالية",
        "company_size": "10,000+ موظف",
        "city": "القاهرة — وسط البلد",
        "address": "151 شارع محمد فريد، وسط البلد، القاهرة",
        "lat": 30.0497,
        "lng": 31.2422,
        "website": "https://www.banquemisr.com",
        "description": "بنك وطني رائد في التحول الرقمي وتحليل البيانات والخدمات المصرفية الحديثة للشباب ورواد الأعمال في مصر.",
        "pwd_policy": "مقرات مجهزة لذوي الهمم وأولوية استيعاب ضمن مبادرات التمكين والشمول المصرفي.",
        "verified": True,
        "match_tokens": ["بنك مصر", "banquemisr"],
    },
    {
        "id": "CMP-NBE",
        "slug": "nbe-egypt",
        "owner_profile_id": None,
        "name": "البنك الأهلي المصري — قطاع التكنولوجيا",
        "sector": "القطاع المصرفي وتكنولوجيا البنوك",
        "company_size": "10,000+ موظف",
        "city": "القاهرة — كورنيش النيل",
        "address": "1187 كورنيش النيل، بولاق، القاهرة",
        "lat": 30.0609,
        "lng": 31.2279,
        "website": "https://www.nbe.com.eg",
        "description": "أكبر مؤسسة مصرفية في مصر، تضم قطاعات متقدمة في أمن المعلومات والعمليات البنكية الرقمية والبنية التحتية السحابية.",
        "pwd_policy": "فروع ومقرات مجهزة بالكامل لذوي الهمم وفق معايير الشمول المالي والمصرفي.",
        "verified": True,
        "match_tokens": ["الأهلي المصري", "الاهلي المصري", "nbe"],
    },
    {
        "id": "CMP-ITI",
        "slug": "iti-egypt",
        "owner_profile_id": None,
        "name": "معهد تكنولوجيا المعلومات (ITI)",
        "sector": "وزارة الاتصالات — تدريب تقني مجاني معتمد",
        "company_size": "500 - 1,000 موظف",
        "city": "الجيزة — القرية الذكية (+ كل المحافظات)",
        "address": "مبنى B148، القرية الذكية، الجيزة",
        "lat": 30.0719,
        "lng": 31.0203,
        "website": "https://iti.gov.eg",
        "description": "المعهد القومي الأبرز لتأهيل الشباب المصري مجانًا في مسارات البرمجة والذكاء الاصطناعي والأمن السيبراني ومنصة مهارة تك.",
        "pwd_policy": "مسارات مخصصة لتمكين ذوي الهمم بوزارة الاتصالات وفروع مجهزة بجميع المحافظات.",
        "verified": True,
        "match_tokens": ["iti", "مهارة تك", "مهاره تك", "تكنولوجيا المعلومات"],
    },
]


def _build_map_urls(lat: float, lng: float) -> Tuple[str, str]:
    delta = 0.018
    osm_embed = (
        f"https://www.openstreetmap.org/export/embed.html?"
        f"bbox={lng - delta:.5f}%2C{lat - delta:.5f}%2C{lng + delta:.5f}%2C{lat + delta:.5f}"
        f"&layer=mapnik&marker={lat:.5f}%2C{lng:.5f}"
    )
    gmaps_url = f"https://www.google.com/maps/search/?api=1&query={lat:.5f},{lng:.5f}"
    return osm_embed, gmaps_url


def _slugify(name: str, fallback: str) -> str:
    ascii_part = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    if len(ascii_part) >= 3:
        return ascii_part[:54]
    return fallback.lower()


def ensure_seeded_companies(db: Session) -> None:
    """يزرع الشركات الـ 9 الموثّقة ويربط الوظائف الموجودة بمعرّفات شركاتها بشكل آمن (Idempotent)."""
    from .jobs import ensure_seeded_jobs

    ensure_demo_accounts(db)
    ensure_seeded_jobs(db)

    existing_ids = set(db.scalars(select(CompanyProfile.id)).all())
    changed = False

    for spec in SEED_COMPANIES:
        if spec["id"] in existing_ids:
            continue
        comp = CompanyProfile(
            id=spec["id"],
            slug=spec["slug"],
            owner_profile_id=spec["owner_profile_id"],
            name=spec["name"],
            sector=spec["sector"],
            company_size=spec["company_size"],
            city=spec["city"],
            address=spec["address"],
            lat=spec["lat"],
            lng=spec["lng"],
            website=spec["website"],
            description=spec["description"],
            pwd_policy=spec["pwd_policy"],
            verified=spec["verified"],
        )
        db.add(comp)
        changed = True

    if changed:
        db.flush()

    # بناء خريطة الربط حسب المالك + الكلمات الدالة لاسم الشركة
    all_companies = list(db.scalars(select(CompanyProfile)).all())
    owner_to_company: Dict[str, str] = {
        c.owner_profile_id: c.id for c in all_companies if c.owner_profile_id
    }

    unlinked_jobs = list(
        db.scalars(select(JobPosting).where(JobPosting.company_id.is_(None))).all()
    )
    for job in unlinked_jobs:
        matched_cid: Optional[str] = None
        if job.posted_by_profile_id and job.posted_by_profile_id in owner_to_company:
            matched_cid = owner_to_company[job.posted_by_profile_id]
        else:
            cname_low = normalize_ar(job.company_name).lower()
            for spec in SEED_COMPANIES:
                if any(normalize_ar(tok).lower() in cname_low for tok in spec["match_tokens"]):
                    matched_cid = spec["id"]
                    break
        if matched_cid:
            job.company_id = matched_cid
            changed = True

    if changed:
        db.commit()


def _company_opportunity_counts(db: Session) -> Dict[str, Dict[str, int]]:
    rows = db.scalars(select(JobPosting).where(JobPosting.is_active.is_(True))).all()
    stats: Dict[str, Dict[str, int]] = {}
    for j in rows:
        if not j.company_id:
            continue
        bucket = stats.setdefault(
            j.company_id,
            {"open_jobs_count": 0, "free_trainings_count": 0, "pwd_friendly_count": 0},
        )
        if j.is_free_training:
            bucket["free_trainings_count"] += 1
        else:
            bucket["open_jobs_count"] += 1
        if j.is_pwd_friendly:
            bucket["pwd_friendly_count"] += 1
    return stats


def _format_company(c: CompanyProfile, counts: Optional[Dict[str, int]] = None) -> Dict:
    lat = float(c.lat or 30.0444)
    lng = float(c.lng or 31.2357)
    osm_embed, gmaps_url = _build_map_urls(lat, lng)
    cnt = counts or {}
    open_jobs = int(cnt.get("open_jobs_count", 0))
    free_trainings = int(cnt.get("free_trainings_count", 0))
    pwd_friendly = int(cnt.get("pwd_friendly_count", 0))
    return {
        "id": c.id,
        "slug": c.slug,
        "owner_profile_id": c.owner_profile_id,
        "name": c.name,
        "sector": c.sector,
        "company_size": c.company_size,
        "city": c.city,
        "address": c.address,
        "lat": lat,
        "lng": lng,
        "map_embed_url": osm_embed,
        "google_maps_url": gmaps_url,
        "website": c.website,
        "description": c.description,
        "pwd_policy": c.pwd_policy,
        "verified": bool(c.verified),
        "open_jobs_count": open_jobs,
        "free_trainings_count": free_trainings,
        "pwd_friendly_count": pwd_friendly,
        "total_opportunities": open_jobs + free_trainings,
        "created_at": c.created_at.isoformat() + "Z",
    }


def list_companies(db: Session, q: Optional[str] = None) -> Dict:
    ensure_seeded_companies(db)
    companies = list(db.scalars(select(CompanyProfile).order_by(CompanyProfile.created_at.asc())).all())
    counts_map = _company_opportunity_counts(db)

    nq = normalize_ar((q or "").strip()).lower()
    items: List[Dict] = []
    for c in companies:
        if nq:
            hay = normalize_ar(f"{c.name} {c.sector} {c.city} {c.description} {c.slug}").lower()
            if nq not in hay and not all(tok in hay for tok in nq.split() if len(tok) >= 2):
                continue
        items.append(_format_company(c, counts_map.get(c.id)))

    items.sort(key=lambda item: (-item["total_opportunities"], item["name"]))
    return {
        "query": q or "",
        "count": len(items),
        "companies": items,
    }


def get_company_detail(db: Session, company_id: str) -> Dict:
    from .jobs import _format_job

    ensure_seeded_companies(db)
    comp = db.get(CompanyProfile, company_id)
    if comp is None:
        comp = db.scalar(select(CompanyProfile).where(CompanyProfile.slug == company_id.strip().lower()))
    if comp is None:
        raise HTTPException(status_code=404, detail="ملف الشركة غير موجود.")

    active_jobs = list(
        db.scalars(
            select(JobPosting)
            .where(JobPosting.company_id == comp.id, JobPosting.is_active.is_(True))
            .order_by(JobPosting.created_at.desc(), JobPosting.id.asc())
        ).all()
    )
    open_jobs = [_format_job(j, include_roadmap=False) for j in active_jobs if not j.is_free_training]
    free_trainings = [_format_job(j, include_roadmap=False) for j in active_jobs if j.is_free_training]
    pwd_count = sum(1 for j in active_jobs if j.is_pwd_friendly)

    payload = _format_company(
        comp,
        {
            "open_jobs_count": len(open_jobs),
            "free_trainings_count": len(free_trainings),
            "pwd_friendly_count": pwd_count,
        },
    )
    payload["open_jobs"] = open_jobs
    payload["free_trainings"] = free_trainings
    payload["jobs"] = open_jobs + free_trainings
    return payload


def get_company_for_recruiter(db: Session, recruiter_id: str) -> Optional[Dict]:
    ensure_seeded_companies(db)
    comp = db.scalar(select(CompanyProfile).where(CompanyProfile.owner_profile_id == recruiter_id))
    if comp is None:
        return None
    counts_map = _company_opportunity_counts(db)
    return _format_company(comp, counts_map.get(comp.id))


def upsert_my_company(db: Session, recruiter_user: UserProfile, payload) -> Dict:
    ensure_seeded_companies(db)
    if recruiter_user.role not in {"recruiter", "admin"}:
        raise HTTPException(status_code=403, detail="هذه الصلاحية مخصصة لمسؤولي التوظيف فقط.")

    comp = db.scalar(select(CompanyProfile).where(CompanyProfile.owner_profile_id == recruiter_user.id))
    if comp is None:
        cid = f"CMP-{secrets.token_hex(3).upper()}"
        while db.get(CompanyProfile, cid) is not None:
            cid = f"CMP-{secrets.token_hex(3).upper()}"
        base_slug = _slugify(payload.name, cid)
        slug = base_slug
        suffix = 1
        while db.scalar(select(CompanyProfile.id).where(CompanyProfile.slug == slug)) is not None:
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        comp = CompanyProfile(
            id=cid,
            slug=slug,
            owner_profile_id=recruiter_user.id,
            name=payload.name.strip(),
            sector=payload.sector.strip() or "التكنولوجيا والأعمال",
            company_size=payload.company_size.strip() or "50 - 200 موظف",
            city=payload.city.strip() or "القاهرة",
            address=payload.address.strip() or payload.city.strip() or "القاهرة، مصر",
            lat=float(payload.lat),
            lng=float(payload.lng),
            website=payload.website.strip(),
            description=payload.description.strip(),
            pwd_policy=payload.pwd_policy.strip(),
            verified=True,
        )
        db.add(comp)
        db.flush()
    else:
        comp.name = payload.name.strip()
        comp.sector = payload.sector.strip() or comp.sector
        comp.company_size = payload.company_size.strip() or comp.company_size
        comp.city = payload.city.strip() or comp.city
        comp.address = payload.address.strip()
        comp.lat = float(payload.lat)
        comp.lng = float(payload.lng)
        comp.website = payload.website.strip()
        comp.description = payload.description.strip()
        comp.pwd_policy = payload.pwd_policy.strip()

    # مزامنة اسم الشركة في ملف مسؤول التوظيف وربط جميع وظائفه بملف الشركة تلقائيًا
    recruiter_user.company_name = comp.name
    owned_jobs = list(
        db.scalars(select(JobPosting).where(JobPosting.posted_by_profile_id == recruiter_user.id)).all()
    )
    for job in owned_jobs:
        job.company_id = comp.id

    db.commit()
    return get_company_detail(db, comp.id)


# ---------------------------------------------------------------------------
# 3) جسر مسوغات التعيين الرسمية (Onboarding Paperwork Bridge)
# ---------------------------------------------------------------------------


def _format_onboarding_task(task: OnboardingTask) -> Dict:
    return {
        "id": task.id,
        "application_id": task.application_id,
        "doc_key": task.doc_key,
        "doc_label": task.doc_label,
        "doc_guide_query": task.doc_guide_query,
        "guide_link": f"#/docs?q={quote_plus(task.doc_guide_query)}" if task.doc_guide_query else "#/docs",
        "status": task.status,
        "status_label": ONBOARDING_STATUS_LABELS.get(task.status, task.status),
        "updated_at": task.updated_at.isoformat() + "Z",
    }


def ensure_onboarding_tasks(
    db: Session,
    application_id: str,
    commit: bool = True,
) -> List[OnboardingTask]:
    app_row = db.get(JobApplication, application_id)
    if app_row is None:
        raise HTTPException(status_code=404, detail="طلب التوظيف غير موجود.")

    existing = list(
        db.scalars(
            select(OnboardingTask).where(OnboardingTask.application_id == application_id)
        ).all()
    )
    existing_keys = {t.doc_key for t in existing}
    changed = False

    for doc in EGYPT_ONBOARDING_DOCS:
        if doc["doc_key"] in existing_keys:
            continue
        task = OnboardingTask(
            application_id=application_id,
            doc_key=doc["doc_key"],
            doc_label=doc["doc_label"],
            doc_guide_query=doc["doc_guide_query"],
            status="pending",
        )
        db.add(task)
        existing.append(task)
        changed = True

    if changed:
        if commit:
            db.commit()
            existing = list(
                db.scalars(
                    select(OnboardingTask).where(OnboardingTask.application_id == application_id)
                ).all()
            )
        else:
            db.flush()

    existing.sort(key=lambda t: _ONBOARDING_ORDER.get(t.doc_key, 99))
    return existing


def get_onboarding_checklist(
    db: Session,
    application_id: str,
    auto_init: bool = False,
) -> Dict:
    app_row = db.get(JobApplication, application_id)
    if app_row is None:
        raise HTTPException(status_code=404, detail="طلب التوظيف غير موجود.")

    tasks = list(
        db.scalars(
            select(OnboardingTask).where(OnboardingTask.application_id == application_id)
        ).all()
    )
    if not tasks and auto_init:
        tasks = ensure_onboarding_tasks(db, application_id, commit=True)
    else:
        tasks.sort(key=lambda t: _ONBOARDING_ORDER.get(t.doc_key, 99))

    total = len(tasks)
    ready_count = sum(1 for t in tasks if t.status in ("ready", "verified_by_hr"))
    verified_count = sum(1 for t in tasks if t.status == "verified_by_hr")
    ready_percent = int(round((ready_count / total) * 100)) if total else 0
    verified_percent = int(round((verified_count / total) * 100)) if total else 0

    return {
        "application_id": app_row.id,
        "job_id": app_row.job_id,
        "job_title": app_row.job_title,
        "company_name": app_row.company_name,
        "applicant_name": app_row.applicant_name,
        "application_status": app_row.status,
        "initialized": total > 0,
        "total": total,
        "ready_count": ready_count,
        "verified_count": verified_count,
        "ready_percent": ready_percent,
        "verified_percent": verified_percent,
        "tasks": [_format_onboarding_task(t) for t in tasks],
    }


def update_onboarding_task(
    db: Session,
    task_id: int,
    new_status: str,
    actor_user: UserProfile,
) -> Dict:
    if new_status not in ONBOARDING_STATUS_LABELS:
        raise HTTPException(status_code=422, detail="حالة المستند غير صالحة.")

    task = db.get(OnboardingTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="مهمة مسوغات التعيين غير موجودة.")

    app_row = db.get(JobApplication, task.application_id)
    if app_row is None:
        raise HTTPException(status_code=404, detail="طلب التوظيف المرتبط غير موجود.")

    job = db.get(JobPosting, app_row.job_id)

    if actor_user.role == "job_seeker":
        is_owner = (
            (app_row.profile_id and app_row.profile_id == actor_user.id)
            or (
                app_row.applicant_email
                and app_row.applicant_email.strip().lower() == actor_user.email.strip().lower()
            )
        )
        if not is_owner:
            raise HTTPException(status_code=403, detail="يمكنك تحديث مسوغات التعيين الخاصة بطلباتك فقط.")
        if new_status == "verified_by_hr":
            raise HTTPException(
                status_code=403,
                detail="اعتماد استلام المستند مخصص لمسؤول التوظيف (HR) فقط.",
            )
        task.status = new_status
        task.updated_at = utcnow()
        if new_status == "ready" and job and job.posted_by_profile_id:
            create_notification(
                db,
                profile_id=job.posted_by_profile_id,
                kind="onboarding_ready",
                title=f"مستند تعيين جاهز للمراجعة: {app_row.applicant_name}",
                body=f"أكمل المرشح تجهيز «{task.doc_label}» لوظيفة {app_row.job_title}. يمكنك اعتماده الآن من بوابة الشركات.",
                link="#/recruiter",
                commit=False,
            )
    elif actor_user.role in {"recruiter", "admin"}:
        if actor_user.role != "admin" and job and job.posted_by_profile_id and job.posted_by_profile_id != actor_user.id:
            raise HTTPException(
                status_code=403,
                detail="يمكنك مراجعة واعتماد مسوغات التعيين لوظائفك فقط.",
            )
        task.status = new_status
        task.updated_at = utcnow()
        if app_row.profile_id:
            if new_status == "verified_by_hr":
                create_notification(
                    db,
                    profile_id=app_row.profile_id,
                    kind="onboarding_verified",
                    title=f"تم اعتماد مستند من الـ HR: {task.doc_label}",
                    body=f"اعتمد مسؤول التوظيف في {app_row.company_name} استلام «{task.doc_label}» ضمن مسوغات تعيين وظيفة {app_row.job_title}.",
                    link="#/dashboard",
                    commit=False,
                )
            elif new_status == "pending":
                create_notification(
                    db,
                    profile_id=app_row.profile_id,
                    kind="onboarding_pending",
                    title=f"مطلوب استكمال مستند: {task.doc_label}",
                    body=f"أعاد مسؤول التوظيف في {app_row.company_name} حالة «{task.doc_label}» إلى قيد التجهيز. اضغط على دليل الاستخراج للمساعدة.",
                    link="#/dashboard",
                    commit=False,
                )
    else:
        raise HTTPException(status_code=403, detail="غير مصرح بتعديل هذه المهمة.")

    db.commit()
    db.refresh(task)
    return {
        "task": _format_onboarding_task(task),
        "checklist": get_onboarding_checklist(db, app_row.id),
    }


# ---------------------------------------------------------------------------
# 4) أسئلة الاختبارات المخصصة باسم الشركة (CustomJobQuestion)
# ---------------------------------------------------------------------------


def _format_custom_question(q: CustomJobQuestion, include_answers: bool = False) -> Dict:
    data = {
        "id": q.id,
        "qid": f"cq_{q.id}",
        "job_id": q.job_id,
        "skill_label": q.skill_label,
        "question": q.question,
        "options": json.loads(q.options_json or "[]"),
        "is_custom": True,
        "created_at": q.created_at.isoformat() + "Z",
    }
    if include_answers:
        data["correct_idx"] = int(q.correct_idx)
        data["explanation"] = q.explanation
    return data


def list_custom_questions(
    db: Session,
    job_id: str,
    include_answers: bool = False,
) -> Dict:
    from .jobs import ensure_seeded_jobs

    ensure_seeded_jobs(db)
    job = db.get(JobPosting, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="الوظيفة غير موجودة.")

    rows = list(
        db.scalars(
            select(CustomJobQuestion)
            .where(CustomJobQuestion.job_id == job_id)
            .order_by(CustomJobQuestion.id.asc())
        ).all()
    )
    items = [_format_custom_question(r, include_answers=include_answers) for r in rows]
    return {
        "job_id": job_id,
        "job_title": job.title,
        "count": len(items),
        "questions": items,
    }


def add_custom_question(
    db: Session,
    job_id: str,
    payload,
    recruiter_user: Optional[UserProfile] = None,
) -> Dict:
    from .jobs import ensure_seeded_jobs

    ensure_seeded_jobs(db)
    job = db.get(JobPosting, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="الوظيفة غير موجودة.")

    if recruiter_user is not None:
        if recruiter_user.role not in {"recruiter", "admin"}:
            raise HTTPException(status_code=403, detail="هذه الصلاحية مخصصة لمسؤولي التوظيف فقط.")
        if recruiter_user.role != "admin" and job.posted_by_profile_id and job.posted_by_profile_id != recruiter_user.id:
            raise HTTPException(
                status_code=403,
                detail="يمكنك إضافة أسئلة اختبار مخصصة للوظائف التي قمت بنشرها فقط.",
            )

    opts = [o.strip() for o in payload.options if o and o.strip()]
    if len(opts) != 4:
        raise HTTPException(status_code=422, detail="يجب إدخال 4 اختيارات نصية صالحة للسؤال.")
    if payload.correct_idx < 0 or payload.correct_idx >= len(opts):
        raise HTTPException(status_code=422, detail="رقم الإجابة الصحيحة يجب أن يكون بين 0 و 3.")

    row = CustomJobQuestion(
        job_id=job_id,
        skill_label=(payload.skill_label or "اختبار مخصص من الشركة").strip(),
        question=payload.question.strip(),
        options_json=json.dumps(opts, ensure_ascii=False),
        correct_idx=int(payload.correct_idx),
        explanation=(payload.explanation or "").strip(),
        created_by_profile_id=recruiter_user.id if recruiter_user is not None else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _format_custom_question(row, include_answers=True)


def delete_custom_question(
    db: Session,
    job_id: str,
    q_id: int,
    recruiter_user: Optional[UserProfile] = None,
) -> Dict:
    from .jobs import ensure_seeded_jobs

    ensure_seeded_jobs(db)
    job = db.get(JobPosting, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="الوظيفة غير موجودة.")

    if recruiter_user is not None:
        if recruiter_user.role not in {"recruiter", "admin"}:
            raise HTTPException(status_code=403, detail="هذه الصلاحية مخصصة لمسؤولي التوظيف فقط.")
        if recruiter_user.role != "admin" and job.posted_by_profile_id and job.posted_by_profile_id != recruiter_user.id:
            raise HTTPException(
                status_code=403,
                detail="يمكنك حذف الأسئلة المخصصة للوظائف التي قمت بنشرها فقط.",
            )

    row = db.scalar(
        select(CustomJobQuestion).where(
            CustomJobQuestion.id == q_id,
            CustomJobQuestion.job_id == job_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="السؤال المخصص غير موجود لهذه الوظيفة.")

    db.delete(row)
    db.commit()
    return {"deleted": True, "id": q_id, "job_id": job_id}


def count_custom_questions_by_job(db: Session, job_ids: Optional[List[str]] = None) -> Dict[str, int]:
    stmt = select(CustomJobQuestion.job_id, func.count(CustomJobQuestion.id)).group_by(
        CustomJobQuestion.job_id
    )
    if job_ids is not None:
        if not job_ids:
            return {}
        stmt = stmt.where(CustomJobQuestion.job_id.in_(job_ids))
    return {jid: int(cnt) for jid, cnt in db.execute(stmt).all()}


# ---------------------------------------------------------------------------
# 5) تصنيف المرشحين تلقائيًا (Hiring Fit Score %) + تصدير Excel CSV (UTF-8 BOM)
# ---------------------------------------------------------------------------


def _compute_skill_match_percent(
    applicant_skills: Set[str],
    job_required_skills: List[Dict],
) -> int:
    if not job_required_skills:
        return 75 if applicant_skills else 50
    norm_user = {normalize_ar(s).lower() for s in applicant_skills if s}
    matched = 0
    for sk in job_required_skills:
        key_n = normalize_ar(str(sk.get("key", ""))).lower()
        name_n = normalize_ar(str(sk.get("name", ""))).lower()
        if (key_n and key_n in norm_user) or (name_n and name_n in norm_user):
            matched += 1
        elif key_n and any(key_n in u or u in name_n for u in norm_user if len(u) >= 2):
            matched += 1
    return int(round((matched / len(job_required_skills)) * 100))


def list_ranked_candidates(
    db: Session,
    recruiter_user: Optional[UserProfile] = None,
    job_id: Optional[str] = None,
    status: Optional[str] = None,
    min_fit: int = 0,
) -> Dict:
    from .jobs import _format_job_application

    ensure_seeded_companies(db)

    owned_job_ids: Optional[List[str]] = None
    if recruiter_user is not None:
        if recruiter_user.role not in {"recruiter", "admin"}:
            raise HTTPException(status_code=403, detail="هذه الصلاحية مخصصة لمسؤولي التوظيف فقط.")
        if recruiter_user.role == "recruiter":
            owned_job_ids = list(
                db.scalars(
                    select(JobPosting.id).where(JobPosting.posted_by_profile_id == recruiter_user.id)
                ).all()
            )
            if job_id and job_id not in owned_job_ids:
                target_job = db.get(JobPosting, job_id)
                if target_job is None:
                    raise HTTPException(status_code=404, detail="الوظيفة غير موجودة.")
                if target_job.posted_by_profile_id and target_job.posted_by_profile_id != recruiter_user.id:
                    raise HTTPException(status_code=403, detail="يمكنك عرض مرشحي الوظائف التي قمت بنشرها فقط.")
                owned_job_ids = [job_id]

    stmt = select(JobApplication).order_by(JobApplication.created_at.desc()).limit(250)
    if job_id:
        stmt = stmt.where(JobApplication.job_id == job_id)
    elif owned_job_ids is not None:
        if not owned_job_ids:
            return {"count": 0, "candidates": []}
        stmt = stmt.where(JobApplication.job_id.in_(owned_job_ids))
    if status:
        stmt = stmt.where(JobApplication.status == status)

    apps = list(db.scalars(stmt).all())
    if not apps:
        return {"count": 0, "candidates": []}

    app_ids = [a.id for a in apps]
    job_ids = list({a.job_id for a in apps})
    profile_ids = list({a.profile_id for a in apps if a.profile_id})

    jobs_map: Dict[str, JobPosting] = {
        j.id: j for j in db.scalars(select(JobPosting).where(JobPosting.id.in_(job_ids))).all()
    }
    profiles_map: Dict[str, UserProfile] = (
        {p.id: p for p in db.scalars(select(UserProfile).where(UserProfile.id.in_(profile_ids))).all()}
        if profile_ids
        else {}
    )

    # جلب مهام مسوغات التعيين دفعة واحدة
    tasks_by_app: Dict[str, List[OnboardingTask]] = {}
    for t in db.scalars(
        select(OnboardingTask).where(OnboardingTask.application_id.in_(app_ids))
    ).all():
        tasks_by_app.setdefault(t.application_id, []).append(t)

    # جلب نتائج الاختبارات المرتبطة بشهادات المتقدمين أو حساباتهم
    all_exams = list(db.scalars(select(ExamAttempt).order_by(ExamAttempt.percentage.desc())).all())
    exam_by_code: Dict[str, ExamAttempt] = {e.cert_code: e for e in all_exams}

    ranked: List[Dict] = []
    for app_row in apps:
        job = jobs_map.get(app_row.job_id)
        prof = profiles_map.get(app_row.profile_id) if app_row.profile_id else None

        app_skills = set(json.loads(app_row.skills_json or "[]"))
        if prof is not None:
            app_skills.update(json.loads(prof.skills_json or "[]"))
        req_skills = json.loads(job.required_skills_json or "[]") if job else []
        skill_match_pct = _compute_skill_match_percent(app_skills, req_skills)

        # أفضل نتيجة اختبار QR مرتبطة بهذا الطلب أو المسار الوظيفي
        cert_codes = json.loads(app_row.cert_codes_json or "[]")
        candidate_exams: List[ExamAttempt] = []
        seen_codes: Set[str] = set()
        for cc in cert_codes:
            att = exam_by_code.get(cc)
            if att is not None and att.cert_code not in seen_codes:
                candidate_exams.append(att)
                seen_codes.add(att.cert_code)

        target_career = job.career_id if job else None
        app_email_low = (app_row.applicant_email or "").strip().lower()
        for att in all_exams:
            if att.cert_code in seen_codes:
                continue
            same_person = (app_row.profile_id and att.profile_id == app_row.profile_id) or (
                app_email_low and att.candidate_email.strip().lower() == app_email_low
            )
            same_scope = (att.job_id == app_row.job_id) or (
                target_career is not None and att.career_id == target_career
            )
            if same_person and same_scope:
                candidate_exams.append(att)
                seen_codes.add(att.cert_code)

        best_exam: Optional[ExamAttempt] = None
        if candidate_exams:
            candidate_exams.sort(
                key=lambda e: (
                    1 if e.job_id == app_row.job_id else 0,
                    int(e.percentage or 0),
                    1 if e.passed else 0,
                ),
                reverse=True,
            )
            best_exam = candidate_exams[0]

        best_exam_pct = int(best_exam.percentage) if best_exam is not None else 0
        best_cert_code = best_exam.cert_code if best_exam is not None else ""

        # مسوغات التعيين (إن وُجدت)
        app_tasks = tasks_by_app.get(app_row.id, [])
        app_tasks.sort(key=lambda t: _ONBOARDING_ORDER.get(t.doc_key, 99))
        ob_total = len(app_tasks)
        ob_ready = sum(1 for t in app_tasks if t.status in ("ready", "verified_by_hr"))
        ob_verified = sum(1 for t in app_tasks if t.status == "verified_by_hr")
        ob_ready_pct = int(round((ob_ready / ob_total) * 100)) if ob_total else 0
        ob_verified_pct = int(round((ob_verified / ob_total) * 100)) if ob_total else 0

        # اكتمال الملف الشخصي ومسار الأوراق (15% من درجة الملاءمة)
        profile_comp = 0
        if app_row.applicant_phone:
            profile_comp += 25
        if app_row.applicant_email:
            profile_comp += 20
        if app_row.education:
            profile_comp += 20
        if app_skills:
            profile_comp += 20
        if app_row.note or best_cert_code:
            profile_comp += 15
        completeness_pct = (
            int(round(0.40 * profile_comp + 0.60 * ob_ready_pct))
            if ob_total > 0
            else profile_comp
        )

        # درجة الملاءمة الكلية الموزونة (50% مهارات + 35% اختبار QR + 15% اكتمال الملف/الأوراق)
        hiring_fit_score = max(
            0,
            min(
                100,
                int(round(0.50 * skill_match_pct + 0.35 * best_exam_pct + 0.15 * completeness_pct)),
            ),
        )

        if hiring_fit_score < min_fit:
            continue

        item = _format_job_application(app_row)
        item.update(
            {
                "skill_match_percent": skill_match_pct,
                "best_exam_percent": best_exam_pct,
                "best_cert_code": best_cert_code,
                "onboarding_initialized": ob_total > 0,
                "onboarding_ready_percent": ob_ready_pct,
                "onboarding_verified_percent": ob_verified_pct,
                "onboarding_tasks": [_format_onboarding_task(t) for t in app_tasks],
                "hiring_fit_score": hiring_fit_score,
            }
        )
        ranked.append(item)

    ranked.sort(
        key=lambda x: (
            x["hiring_fit_score"],
            x["best_exam_percent"],
            x["skill_match_percent"],
            x["created_at"],
        ),
        reverse=True,
    )
    return {
        "count": len(ranked),
        "candidates": ranked,
    }


def export_candidates_csv(
    db: Session,
    recruiter_user: Optional[UserProfile] = None,
    job_id: Optional[str] = None,
) -> str:
    """توليد ملف CSV بترميز UTF-8 BOM جاهز للفتح المباشر بالعربية في Microsoft Excel."""
    data = list_ranked_candidates(db, recruiter_user=recruiter_user, job_id=job_id)
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(
        [
            "رقم الطلب",
            "الاسم",
            "البريد",
            "الهاتف",
            "الوظيفة",
            "الحالة",
            "درجة الملاءمة %",
            "نتيجة اختبار QR %",
            "رمز الشهادة",
            "جاهزية مسوغات التعيين %",
            "موعد المقابلة",
            "ملاحظات HR",
        ]
    )
    for c in data["candidates"]:
        writer.writerow(
            [
                c["id"],
                c["applicant_name"],
                c["applicant_email"],
                c["applicant_phone"],
                c["job_title"],
                c["status_label"],
                c["hiring_fit_score"],
                c["best_exam_percent"],
                c["best_cert_code"],
                c["onboarding_ready_percent"],
                c["interview_date"],
                c["recruiter_feedback"],
            ]
        )
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 6) اكتشاف المواهب المتميزة (Smart Talent Discovery لمسؤولي التوظيف — v5.0)
# ---------------------------------------------------------------------------


def discover_talents(
    db: Session,
    q: str = "",
    skill: str = "",
    verified_only: bool = False,
    limit: int = 25,
) -> Dict:
    """
    يعرض لمسؤول التوظيف أبرز المواهب النشطة على المنصة (من لم يتقدموا بعد لوظائفه)
    مع شهادات الـ QR الموثّقة، إنجاز الكورسات، وروابط ملفاتهم القوية على LinkedIn / GitHub / Portfolio.
    """
    ensure_demo_accounts(db)
    seekers = list(
        db.scalars(
            select(UserProfile)
            .where(UserProfile.role == "job_seeker", UserProfile.is_active.is_(True))
            .order_by(UserProfile.updated_at.desc())
            .limit(120)
        ).all()
    )
    if not seekers:
        return {"count": 0, "talents": []}

    seeker_ids = [s.id for s in seekers]
    passed_exams = list(
        db.scalars(
            select(ExamAttempt)
            .where(ExamAttempt.passed.is_(True))
            .order_by(ExamAttempt.percentage.desc(), ExamAttempt.created_at.desc())
        ).all()
    )
    exams_by_pid: Dict[str, List[ExamAttempt]] = {}
    exams_by_email: Dict[str, List[ExamAttempt]] = {}
    for att in passed_exams:
        if att.profile_id:
            exams_by_pid.setdefault(att.profile_id, []).append(att)
        if att.candidate_email:
            exams_by_email.setdefault(att.candidate_email.strip().lower(), []).append(att)

    progress_counts: Dict[str, int] = {}
    for pid, cnt in db.execute(
        select(CourseProgress.profile_id, func.count(CourseProgress.id))
        .where(CourseProgress.profile_id.in_(seeker_ids), CourseProgress.completed.is_(True))
        .group_by(CourseProgress.profile_id)
    ).all():
        progress_counts[str(pid)] = int(cnt)

    nq = normalize_ar((q or "").strip()).lower()
    nskill = normalize_ar((skill or "").strip()).lower()

    talents: List[Dict] = []
    from .profiles import SKILL_MAP

    for p in seekers:
        raw_skills = [str(s).strip() for s in json.loads(p.skills_json or "[]") if str(s).strip()]
        skills = [SKILL_MAP.get(s, s) for s in raw_skills]
        seen_c: Set[str] = set()
        certs: List[Dict] = []
        for att in (exams_by_pid.get(p.id) or []) + (exams_by_email.get((p.email or "").strip().lower()) or []):
            if att.cert_code in seen_c:
                continue
            seen_c.add(att.cert_code)
            certs.append(
                {
                    "cert_code": att.cert_code,
                    "job_title": att.job_title or att.career_title,
                    "percentage": int(att.percentage or 0),
                    "issued_at": att.created_at.date().isoformat(),
                }
            )

        if verified_only and not certs:
            continue

        if nq:
            hay = normalize_ar(
                f"{p.full_name} {p.headline} {p.bio} {p.city} {p.education_label} {' '.join(skills)} "
                + " ".join(c["job_title"] for c in certs)
            ).lower()
            if nq not in hay and not all(tok in hay for tok in nq.split() if len(tok) >= 2):
                continue

        if nskill:
            sk_hay = normalize_ar(" ".join(skills) + " " + (p.headline or "")).lower()
            if nskill not in sk_hay:
                continue

        best_exam = max((c["percentage"] for c in certs), default=0)
        courses_done = progress_counts.get(p.id, 0)
        has_linkedin = bool((p.linkedin_url or "").strip())
        has_github = bool((p.github_url or "").strip())
        has_portfolio = bool((p.portfolio_url or "").strip())
        ext_links_count = int(has_linkedin) + int(has_github) + int(has_portfolio)

        # حساب درجة تميّز الموهبة (Talent Readiness Score 0..100)
        score = 30
        if certs:
            score += min(32, 16 + int(round(best_exam * 0.16)))
        score += min(18, len(skills) * 4)
        score += min(12, ext_links_count * 5)
        score += min(8, courses_done * 2)
        score = min(99, score)

        talents.append(
            {
                "id": p.id,
                "full_name": p.full_name,
                "avatar_url": getattr(p, "avatar_url", "") or "",
                "headline": p.headline or (f"متخصص {', '.join(skills[:3])}" if skills else "مرشح جاهز للعمل"),
                "bio": p.bio or "",
                "city": p.city or "القاهرة",
                "email": p.email,
                "phone": p.phone or "",
                "education_label": p.education_label or p.education_code,
                "experience_level": p.experience_level,
                "skills": skills[:8],
                "is_student": bool(p.is_student),
                "is_pwd": bool(p.is_pwd),
                "linkedin_url": p.linkedin_url or "",
                "github_url": p.github_url or "",
                "portfolio_url": p.portfolio_url or "",
                "external_profiles_count": ext_links_count,
                "verified_certs_count": len(certs),
                "best_exam_percent": best_exam,
                "verified_certs": certs[:4],
                "courses_completed": courses_done,
                "talent_score": score,
            }
        )

    talents.sort(
        key=lambda t: (t["talent_score"], t["verified_certs_count"], t["external_profiles_count"]),
        reverse=True,
    )
    sliced = talents[: max(1, min(60, int(limit or 25)))]
    return {
        "query": q or "",
        "count": len(sliced),
        "total_matched": len(talents),
        "talents": sliced,
    }
