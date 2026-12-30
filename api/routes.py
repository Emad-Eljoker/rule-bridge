"""
كل نقاط الـ API.

الواجهة بتتكلم مع السيرفر من خلال النقط دي بس، ومفيش أي وصول مباشر
لقاعدة البيانات من برة الـ API.
"""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from . import schemas
from .auth import (
    _resolve_session_user,
    extract_bearer_token,
    get_current_user_optional,
    get_recruiter_or_legacy,
    is_admin_pin_required,
    is_auth_gate_enabled,
    require_admin,
    require_current_user,
    require_platform_admin,
    require_recruiter,
    verify_pin,
)
from .constants import (
    ACTION_LABELS,
    DOMAIN_LABELS,
    DOMAINS,
    KIND_LABELS,
    OP_LABELS,
    RISK_APPROVAL,
    RISK_LABELS,
    SAFETY_RULES,
    STATUS_LABELS,
)
from .db import get_db
from .models import JobApplication, JobPosting, UserProfile
from .services import admin as admin_service
from .services import ai_engine as ai_service
from .services import ai_studio as ai_studio_service
from .services import analysis as analysis_service
from .services import applications as applications_service
from .services import audit as audit_service
from .services import auth_service
from .services import careers as careers_service
from .services import courses as courses_service
from .services import dashboard as dashboard_service
from .services import diff as diff_service
from .services import enterprise as enterprise_service
from .services import exams as exams_service
from .services import guide as guide_service
from .services import impact as impact_service
from .services import jobs as jobs_service
from .services import live_jobs as live_jobs_service
from .services import notifications as notifications_service
from .services import nova as nova_service
from .services import nova_memory as nova_memory_service
from .services import profiles as profiles_service
from .services import rules as rules_service
from .services import sources as sources_service
from .services import team as team_service

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------------------
# بيانات عامة
# ---------------------------------------------------------------------------


@router.get("/health", tags=["عام"], summary="فحص سريع إن السيرفر شغال")
def health():
    return {"status": "ok", "service": "RULE BRIDGE API", "version": "4.2.0"}


# ---------------------------------------------------------------------------
# محرك الذكاء الاصطناعي الهجين والـ RAG الحي (RULE BRIDGE 4.1)
# ---------------------------------------------------------------------------


@router.get("/ai/status", tags=["المساعد الذكي AI"], summary="حالة محرك الذكاء الاصطناعي والإعدادات الآمنة (مفاتيح مقنّعة فقط)")
def ai_status():
    return ai_service.get_ai_status(check_ollama=True)


@router.put(
    "/ai/config",
    tags=["المساعد الذكي AI"],
    summary="حفظ إعدادات الذكاء الاصطناعي (محمي تلقائيًا بـ RULEBRIDGE_ADMIN_PIN في الإنتاج)",
    dependencies=[Depends(require_admin)],
)
def ai_update_config(payload: schemas.AIConfigUpdateIn):
    return ai_service.update_ai_config(payload.model_dump(exclude_none=True))


@router.post(
    "/ai/test",
    tags=["المساعد الذكي AI"],
    summary="اختبار الاتصال الحي بمحرك الذكاء الاصطناعي",
    dependencies=[Depends(require_admin)],
)
def ai_test(payload: Optional[schemas.AITestIn] = None):
    override = payload.model_dump(exclude_none=True) if payload is not None else None
    return ai_service.test_ai_connection(override_cfg=override)


def _log_user_action(
    db: Session,
    user: Optional[UserProfile],
    action: str,
    entity_type: str,
    entity_id: str,
    summary: str,
    details: Optional[dict] = None,
    fallback_actor: str = "مستخدم مسجّل",
) -> None:
    try:
        actor = f"{user.full_name} ({user.email})" if user is not None else fallback_actor
        det = dict(details or {})
        if user is not None:
            det.setdefault("email", user.email)
            det.setdefault("user_id", user.id)
        audit_service.log(
            db,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id)[:48],
            summary=summary,
            details=det,
        )
        db.commit()
    except Exception:
        db.rollback()


@router.post("/ai/ask", tags=["المساعد الذكي AI"], summary="سؤال المساعد الذكي الهجين (AI + Live SQLite RAG) عن أي إجراء أو وظيفة في مصر")
def ai_ask(
    payload: schemas.AIAskIn,
    request: Request,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    history_dicts = [turn.model_dump() for turn in payload.history]
    client_ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()) or (
        request.client.host if request.client else ""
    )
    res = ai_service.ask_ai(
        db,
        question=payload.question,
        history=history_dicts,
        mode=payload.mode,
        current_user=current_user,
        client_ip=client_ip,
    )
    _log_user_action(
        db,
        current_user,
        action="ai_question_asked",
        entity_type="ai",
        entity_id=res.get("category", "general"),
        summary=f"سؤال للـ AI: «{payload.question[:90]}» ({res.get('engine_used', 'builtin')})",
        details={"mode": payload.mode, "engine": res.get("engine_used"), "model": res.get("model_used")},
    )
    return res


@router.post("/ai/nova/chat", tags=["المساعد الذكي AI"], summary="محادثة مباشرة مع Gemini عبر مسؤول التوظيف الذكي NOVA (Easy Way)")
def ai_nova_chat(
    payload: schemas.NovaChatIn,
    request: Request,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    history_dicts = [turn.model_dump() for turn in payload.history]
    origin = payload.verify_origin or str(request.base_url).rstrip("/")
    res = nova_service.nova_chat(
        db,
        message=payload.message,
        history=history_dicts,
        last_jobs=payload.last_jobs,
        active_exam_id=payload.active_exam_id,
        verify_origin=origin,
        current_user=current_user,
        reasoning_mode=payload.reasoning_mode,
    )
    _log_user_action(
        db,
        current_user,
        action="nova_voice_interaction",
        entity_type="nova",
        entity_id=str(res.get("intent") or "chat"),
        summary=f"محادثة مع NOVA ({res.get('model_badge') or res.get('engine', 'gemini')}): «{payload.message[:80]}»",
        details={
            "intent": res.get("intent"),
            "model": res.get("model"),
            "reasoning_tier": res.get("reasoning_tier"),
            "jobs_count": len(res.get("jobs") or []),
        },
    )
    return res


@router.post("/ai/nova/chat-stream", tags=["المساعد الذكي AI"], summary="بث نصي فوري (SSE Token Streaming) مع موجّه الموديلات الذكي NOVA 4.0")
def ai_nova_chat_stream(
    payload: schemas.NovaChatIn,
    request: Request,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    history_dicts = [{"role": t.role, "content": t.content} for t in (payload.history or [])]
    origin = payload.verify_origin or str(request.base_url).rstrip("/")
    stream_gen = nova_service.stream_nova_chat_events(
        db,
        message=payload.message,
        history=history_dicts,
        last_jobs=payload.last_jobs,
        active_exam_id=payload.active_exam_id,
        verify_origin=origin,
        current_user=current_user,
        reasoning_mode=payload.reasoning_mode,
    )
    return StreamingResponse(
        stream_gen,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/ai/nova/memories", tags=["المساعد الذكي AI"], summary="عرض الذاكرة المهنية الدائمة للمستخدم في NOVA 4.0")
def ai_nova_list_memories(
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    items = nova_memory_service.list_user_memories(db, current_user, limit=25)
    return {"signed_in": current_user is not None, "count": len(items), "items": items}


@router.post("/ai/nova/memories", tags=["المساعد الذكي AI"], summary="إضافة أو تحديث معلومة في ذاكرة NOVA الدائمة")
def ai_nova_save_memory(
    payload: schemas.NovaMemoryCreateIn,
    current_user: UserProfile = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    saved = nova_memory_service.upsert_user_memory(
        db,
        current_user,
        category=payload.category,
        memory_key=payload.memory_key,
        content=payload.content,
        source="manual",
    )
    if not saved:
        raise HTTPException(status_code=422, detail="يرجى كتابة معلومة مهنية واضحة (بدون كلمات سر أو أرقام سرية).")
    items = nova_memory_service.list_user_memories(db, current_user, limit=25)
    return {"saved": saved, "count": len(items), "items": items}


@router.delete("/ai/nova/memories/{memory_id}", tags=["المساعد الذكي AI"], summary="حذف معلومة من ذاكرة NOVA الدائمة")
def ai_nova_delete_memory(
    memory_id: int,
    current_user: UserProfile = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    ok = nova_memory_service.delete_user_memory(db, current_user, memory_id)
    if not ok:
        raise HTTPException(status_code=404, detail="المعلومة غير موجودة في ذاكرتك.")
    items = nova_memory_service.list_user_memories(db, current_user, limit=25)
    return {"deleted": True, "count": len(items), "items": items}


@router.post("/ai/nova/live-session", tags=["المساعد الذكي AI"], summary="إنشاء جلسة صوتية حية مباشرة على Gemini Live 1 (WebRTC + Ephemeral Token)")
def ai_nova_live_session(
    payload: schemas.NovaLiveSessionIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    res = nova_service.create_nova_live_session(
        db,
        current_user=current_user,
        voice_gender=payload.voice_gender,
        last_jobs=payload.last_jobs,
        active_exam_id=payload.active_exam_id,
    )
    _log_user_action(
        db,
        current_user,
        action="nova_live_call_started",
        entity_type="nova",
        entity_id=res.get("interaction_id", "")[:48],
        summary=f"بدء مكالمة صوتية حية مع NOVA (Gemini Live 1 — {res.get('voice_id')})",
        details={"model": res.get("model"), "voice_id": res.get("voice_id")},
    )
    return res


@router.post("/ai/nova/tool", tags=["المساعد الذكي AI"], summary="تنفيذ أداة RULE BRIDGE حقيقية يستدعيها Gemini Live أثناء المكالمة الصوتية")
def ai_nova_tool(
    payload: schemas.NovaToolExecIn,
    request: Request,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    origin = payload.verify_origin or str(request.base_url).rstrip("/")
    res = nova_service.execute_nova_tool(
        db,
        tool_name=payload.tool_name,
        arguments=payload.arguments,
        last_jobs=payload.last_jobs,
        active_exam_id=payload.active_exam_id,
        verify_origin=origin,
        current_user=current_user,
    )
    _log_user_action(
        db,
        current_user,
        action="nova_live_tool_call",
        entity_type="nova",
        entity_id=payload.tool_name[:48],
        summary=f"تنفيذ أداة عبر مكالمة NOVA الحية: {payload.tool_name}",
        details={"tool_name": payload.tool_name},
    )
    return res


@router.post("/ai/nova/tts", tags=["المساعد الذكي AI"], summary="توليد صوت مصري بشري طبيعي لنوفا عبر Gemini 3.8 Flash-Lite TTS")
def ai_nova_tts(payload: schemas.NovaTtsIn):
    audio_bytes, mime = nova_service.synthesize_nova_tts(
        text=payload.text,
        voice_gender=payload.voice_gender,
    )
    return Response(
        content=audio_bytes,
        media_type=mime,
        headers={"Cache-Control": "private, max-age=300"},
    )


# ---------------------------------------------------------------------------
# المصادقة والجلسات وصلاحيات المستخدمين (Auth & RBAC — RULE BRIDGE 3.0)
# ---------------------------------------------------------------------------


@router.post("/auth/register", tags=["المصادقة والحساب"], summary="إنشاء حساب جديد بكلمة مرور مشفّرة PBKDF2 وإصدار جلسة دخول")
def auth_register(payload: schemas.AuthRegisterIn, db: Session = Depends(get_db)):
    return auth_service.register_user(db, payload)


@router.post("/auth/login", tags=["المصادقة والحساب"], summary="تسجيل الدخول بالبريد وكلمة المرور وإصدار توكن Bearer")
def auth_login(payload: schemas.AuthLoginIn, db: Session = Depends(get_db)):
    return auth_service.login_user(db, payload)


@router.post("/auth/logout", tags=["المصادقة والحساب"], summary="تسجيل الخروج وإلغاء جلسة الدخول الحالية")
def auth_logout(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
):
    return auth_service.logout_user(db, authorization)


@router.get("/auth/me", tags=["المصادقة والحساب"], summary="بيانات الحساب الحالي وعدد الإشعارات غير المقروءة")
def auth_me(
    current_user: UserProfile = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    return auth_service.get_me(db, current_user)


# ---------------------------------------------------------------------------
# لوحة التحكم التنفيذية الذكية والإشعارات (Dashboard & Notifications)
# ---------------------------------------------------------------------------


@router.get("/dashboard", tags=["لوحة التحكم"], summary="لوحة تحكم تنفيذية ذكية حسب الدور (زائر / باحث عن عمل / مسؤول توظيف)")
def get_dashboard(
    profile_id: Optional[str] = Query(default=None),
    verify_origin: str = Query(default="http://127.0.0.1:8501"),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    return dashboard_service.get_dashboard(
        db,
        current_user=current_user,
        profile_id=profile_id,
        verify_origin=verify_origin,
    )


@router.get("/notifications", tags=["لوحة التحكم"], summary="عرض إشعارات المستخدم الحالية وعدد غير المقروءة")
def get_notifications(
    profile_id: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    pid = current_user.id if current_user is not None else profile_id
    return notifications_service.list_notifications(db, pid, limit=limit)


@router.post("/notifications/read-all", tags=["لوحة التحكم"], summary="تحديد جميع إشعارات المستخدم كمقروءة")
def mark_notifications_read_all(
    profile_id: Optional[str] = Query(default=None),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    pid = current_user.id if current_user is not None else profile_id
    return notifications_service.mark_all_read(db, pid)


# ---------------------------------------------------------------------------
# منصة التوظيف والتأهيل الذكي (الوظائف، المفضلة، الكورسات، الاختبارات بالـ QR، الـ CV)
# ---------------------------------------------------------------------------


@router.get("/jobs", tags=["الوظائف والتدريبات"], summary="بحث وفلترة الوظائف المتاحة والتدريبات المجانية فورًا (بلا طريق مسدود)")
def list_jobs(
    q: str = Query(default="", description="اسم الوظيفة أو مؤهلاتك مثل: Frontend dev أو محاسب أو مصمم جرافيك"),
    student_only: bool = Query(default=False, description="وظائف للطلاب فقط"),
    remote_only: bool = Query(default=False, description="شغل أونلاين (عن بُعد) فقط"),
    pwd_only: bool = Query(default=False, description="مناسب لذوي الاحتياجات الخاصة فقط"),
    free_training_only: bool = Query(default=False, description="تدريبات مجانية فقط"),
    career_id: str = Query(default="", description="تصفية بمسار مهني معين"),
    skills: str = Query(default="", description="مهارات مفصولة بفاصلة لحساب نسبة التطابق"),
    education: str = Query(default="", description="كود المؤهل الدراسي"),
    profile_id: Optional[str] = Query(default=None, description="معرّف حساب المستخدم لحساب نسبة التوافق"),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    skill_list = [s.strip() for s in skills.split(",") if s.strip()]
    effective_pid = current_user.id if current_user is not None else profile_id
    effective_email = current_user.email if current_user is not None else None
    return jobs_service.search_jobs(
        db,
        q=q,
        student_only=student_only,
        remote_only=remote_only,
        pwd_only=pwd_only,
        free_training_only=free_training_only,
        career_id=career_id,
        skills=skill_list,
        education=education,
        profile_id=effective_pid,
        user_email=effective_email,
    )


@router.get("/trainings", tags=["الوظائف والتدريبات"], summary="شركات ومبادرات تعرض تدريبات مجانية في مصر")
def list_free_trainings(
    q: str = Query(default=""),
    student_only: bool = Query(default=False),
    remote_only: bool = Query(default=False),
    pwd_only: bool = Query(default=False),
    profile_id: Optional[str] = Query(default=None),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    effective_pid = current_user.id if current_user is not None else profile_id
    effective_email = current_user.email if current_user is not None else None
    return jobs_service.search_jobs(
        db,
        q=q,
        student_only=student_only,
        remote_only=remote_only,
        pwd_only=pwd_only,
        free_training_only=True,
        profile_id=effective_pid,
        user_email=effective_email,
    )


@router.get("/jobs/{job_id}", tags=["الوظائف والتدريبات"], summary="تفاصيل الوظيفة: المشاهدات، المنصات المتاحة، اللوكيشن على الخريطة، وخارطة الكورسات")
def get_job(
    job_id: str,
    profile_id: Optional[str] = Query(default=None),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    effective_pid = current_user.id if current_user is not None else profile_id
    effective_email = current_user.email if current_user is not None else None
    return jobs_service.get_job_detail(db, job_id, profile_id=effective_pid, user_email=effective_email)


@router.post("/jobs", tags=["الوظائف والتدريبات"], summary="نشر وظيفة أو تدريب مجاني جديد (لوحة مسؤول التوظيف)")
def create_job(
    payload: schemas.JobPostingCreateIn,
    recruiter: Optional[UserProfile] = Depends(get_recruiter_or_legacy),
    db: Session = Depends(get_db),
):
    res = jobs_service.create_job_posting(db, payload, recruiter=recruiter)
    _log_user_action(
        db,
        recruiter,
        action="job_posted",
        entity_type="job",
        entity_id=res.get("id", "JOB"),
        summary=f"نشر وظيفة/تدريب جديد: {res.get('title', '')} — {res.get('company_name', '')}",
        details={"job_id": res.get("id")},
        fallback_actor=payload.company_name,
    )
    return res


@router.patch("/jobs/{job_id}", tags=["الوظائف والتدريبات"], summary="تعديل أو إغلاق/إعادة فتح وظيفة منشورة (مسؤول التوظيف فقط)")
def update_job(
    job_id: str,
    payload: schemas.JobPostingUpdateIn,
    recruiter: UserProfile = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    return jobs_service.update_job_posting(db, job_id, payload, recruiter=recruiter)


@router.delete("/jobs/{job_id}", tags=["الوظائف والتدريبات"], summary="إغلاق أو حذف وظيفة منشورة (مسؤول التوظيف فقط)")
def delete_job(
    job_id: str,
    hard: bool = Query(default=False, description="حذف نهائي من الجدول بدل الإغلاق الآمن"),
    recruiter: UserProfile = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    return jobs_service.delete_job_posting(db, job_id, recruiter=recruiter, hard=hard)


@router.post("/jobs/{job_id}/apply", tags=["الوظائف والتدريبات"], summary="التقديم السريع على وظيفة (مع منع التكرار 409 وإشعار مسؤول التوظيف)")
def apply_job(
    job_id: str,
    payload: schemas.JobApplyIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    res = jobs_service.apply_to_job(db, job_id, payload, current_user=current_user)
    _log_user_action(
        db,
        current_user,
        action="job_applied",
        entity_type="application",
        entity_id=res.get("id", job_id),
        summary=f"تقديم على وظيفة: {res.get('job_title', job_id)} ({res.get('company_name', '')})",
        details={"job_id": job_id, "email": payload.applicant_email or (current_user.email if current_user else "")},
        fallback_actor=payload.applicant_name,
    )
    return res


@router.get("/saved-jobs", tags=["الوظائف والتدريبات"], summary="عرض الوظائف المحفوظة في مفضلة المستخدم")
def get_saved_jobs(
    profile_id: Optional[str] = Query(default=None),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    pid = current_user.id if current_user is not None else profile_id
    return jobs_service.list_saved_jobs(db, pid)


@router.post("/saved-jobs/{job_id}", tags=["الوظائف والتدريبات"], summary="حفظ أو إزالة وظيفة من المفضلة (Bookmarks)")
def toggle_saved_job(
    job_id: str,
    profile_id: Optional[str] = Query(default=None),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    pid = current_user.id if current_user is not None else profile_id
    if not pid:
        raise HTTPException(status_code=401, detail="يلزم تسجيل الدخول لحفظ الوظائف في المفضلة.")
    return jobs_service.toggle_saved_job(db, job_id, pid)


@router.get("/job-applications", tags=["الوظائف والتدريبات"], summary="عرض طلبات التوظيف المقدمة (للمتقدم أو مسؤول التوظيف)")
def list_job_applications(
    job_id: Optional[str] = Query(default=None),
    profile_id: Optional[str] = Query(default=None),
    mine_only: bool = Query(default=False, description="تصفية بطلبات وظائف مسؤول التوظيف الحالي"),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    recruiter_pid = (
        current_user.id if (mine_only and current_user is not None and current_user.role == "recruiter") else None
    )
    effective_profile_id = profile_id
    if mine_only and current_user is not None and current_user.role == "job_seeker" and not effective_profile_id:
        effective_profile_id = current_user.id
    return jobs_service.list_job_applications(
        db,
        job_id=job_id,
        profile_id=effective_profile_id,
        recruiter_profile_id=recruiter_pid,
    )


@router.patch("/job-applications/{app_id}/status", tags=["الوظائف والتدريبات"], summary="تحديث حالة طلب التوظيف وإرسال موعد المقابلة ورسالة تقييم وإشعار للمتقدم")
def update_job_application_status(
    app_id: str,
    payload: schemas.JobAppStatusIn,
    recruiter: Optional[UserProfile] = Depends(get_recruiter_or_legacy),
    db: Session = Depends(get_db),
):
    return jobs_service.update_job_application_status(
        db,
        app_id,
        payload.status,
        recruiter_feedback=payload.recruiter_feedback,
        interview_date=payload.interview_date,
        recruiter=recruiter,
    )


@router.get("/courses/progress", tags=["الكورسات والتعلم"], summary="جلب تقدم المستخدم المحفوظ في قاعدة البيانات لكل الكورسات")
def get_courses_progress(
    profile_id: Optional[str] = Query(default=None),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    pid = current_user.id if current_user is not None else profile_id
    return courses_service.get_course_progress(db, pid)


@router.post("/courses/progress/toggle", tags=["الكورسات والتعلم"], summary="تبديل حالة إنجاز مهارة داخل كورس وحفظها في قاعدة البيانات")
def toggle_courses_progress(
    payload: schemas.CourseProgressToggleIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    pid = current_user.id if current_user is not None else payload.profile_id
    if not pid:
        raise HTTPException(status_code=401, detail="يلزم تسجيل الدخول لحفظ تقدم الكورسات.")
    return courses_service.toggle_course_progress(db, pid, payload.scope_id, payload.skill_key)


@router.get("/courses/roadmap/{career_id}", tags=["الكورسات والتعلم"], summary="تحليل خبرات الوظيفة وربط كل خبرة بأقوى كورسات يوتيوب للتشغيل على المنصة")
def get_course_roadmap(career_id: str):
    data = courses_service.analyze_job_roadmap(career_id)
    if not data:
        raise HTTPException(status_code=404, detail="المسار الوظيفي غير موجود")
    return data


@router.get("/courses/live", tags=["الكورسات والتعلم"], summary="جلب أقوى كورسات يوتيوب حيًا لأي خبرة أو مهارة")
def live_youtube_courses(
    q: str = Query(default="", description="اسم الخبرة أو المهارة مثل: React Hooks أو SQL"),
    limit: int = Query(default=5, ge=1, le=10),
):
    return courses_service.fetch_live_youtube_courses(q, limit=limit)


@router.get("/exams/catalog", tags=["الاختبارات والشهادات"], summary="قائمة الاختبارات الفنية المتاحة على المنصة")
def list_exams():
    return exams_service.list_exam_catalog()


@router.get("/exams/{career_id}", tags=["الاختبارات والشهادات"], summary="بدء اختبار فني مبني على متطلبات الوظيفة (شاملًا أسئلة الشركة المخصصة)")
def start_exam(
    career_id: str,
    job_id: Optional[str] = Query(default=None),
    job_title: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    return exams_service.get_exam_for_career(career_id, job_id=job_id, job_title=job_title, db=db)


@router.post("/exams/{career_id}/submit", tags=["الاختبارات والشهادات"], summary="تصحيح الاختبار وإصدار تقرير الاجتياز + رمز QR حقيقي + إشعار فوري")
def submit_exam(
    career_id: str,
    payload: schemas.ExamSubmitIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    effective_pid = payload.profile_id or (current_user.id if current_user is not None else None)
    effective_email = payload.candidate_email or (current_user.email if current_user is not None else "")
    res = exams_service.submit_exam(
        db,
        career_id=career_id,
        candidate_name=payload.candidate_name,
        candidate_email=effective_email,
        profile_id=effective_pid,
        job_id=payload.job_id,
        job_title=payload.job_title,
        answers=payload.answers,
        verify_base_url=payload.verify_origin or "http://127.0.0.1:8501",
    )
    _log_user_action(
        db,
        current_user,
        action="exam_submitted",
        entity_type="certificate",
        entity_id=res.get("cert_code", career_id),
        summary=f"اختبار {res.get('job_title', career_id)}: النتيجة {res.get('percentage', 0)}% ({res.get('cert_code', '')})",
        details={"email": effective_email, "passed": res.get("passed"), "percentage": res.get("percentage")},
        fallback_actor=payload.candidate_name,
    )
    return res


@router.get("/certificates", tags=["الاختبارات والشهادات"], summary="سجل الشهادات والتقارير الصادرة")
def list_certificates(
    profile_id: Optional[str] = Query(default=None),
    email: Optional[str] = Query(default=None),
    verify_origin: str = Query(default="http://127.0.0.1:8501"),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    effective_pid = profile_id or (current_user.id if current_user is not None and not email else None)
    return exams_service.list_certificates(db, profile_id=effective_pid, email=email, verify_base_url=verify_origin)


@router.get("/certificates/{cert_code}", tags=["الاختبارات والشهادات"], summary="التحقق العام من شهادة الاجتياز عبر رمز الـ QR")
def verify_certificate(
    cert_code: str,
    verify_origin: str = Query(default="http://127.0.0.1:8501"),
    db: Session = Depends(get_db),
):
    return exams_service.get_certificate(db, cert_code, verify_base_url=verify_origin)


@router.post("/profiles", tags=["الحساب والـ CV"], summary="تسجيل أو تحديث بيانات المستخدم (باحث عن عمل أو مسؤول توظيف)")
def save_profile(
    payload: schemas.UserProfileIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    if not payload.profile_id and current_user is not None:
        payload.profile_id = current_user.id
    return profiles_service.upsert_profile(db, payload)


@router.post("/profiles/me/avatar", tags=["الحساب والـ CV"], summary="رفع أو تحديث أو إزالة الصورة الشخصية للحساب الحالي")
def update_my_avatar(
    payload: schemas.AvatarUpdateIn,
    current_user: UserProfile = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    res = profiles_service.update_profile_avatar(db, current_user, payload.avatar_url)
    _log_user_action(
        db,
        current_user,
        action="profile_updated",
        entity_type="user",
        entity_id=current_user.id,
        summary="تحديث الصورة الشخصية للحساب" if payload.avatar_url else "إزالة الصورة الشخصية للحساب",
    )
    return res


@router.get("/profiles/{profile_id}", tags=["الحساب والـ CV"], summary="قراءة بيانات الحساب المسجّل")
def read_profile(profile_id: str, db: Session = Depends(get_db)):
    return profiles_service.get_profile(db, profile_id)


@router.post("/cv/generate", tags=["الحساب والـ CV"], summary="توليد سيرة ذاتية احترافية (ATS CV) مخصصة للوظيفة المطلوبة")
def generate_cv(
    payload: schemas.CvGenerateIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    if not payload.profile_id and current_user is not None:
        payload.profile_id = current_user.id
    res = profiles_service.generate_tailored_cv(db, payload)
    _log_user_action(
        db,
        current_user,
        action="cv_generated",
        entity_type="cv",
        entity_id=res.get("target_career_id", "cv"),
        summary=f"توليد CV ({res.get('language', 'en').upper()} / {res.get('template', 'executive')}): {res.get('target_title', '')} — ATS {res.get('ats_score', 0)}%",
        details={"ai_enhanced": res.get("ai_enhanced", False), "ats_score": res.get("ats_score", 0)},
        fallback_actor=payload.full_name or "مستخدم",
    )
    return res


# ---------------------------------------------------------------------------
# بوابة الشركات الموثّقة B2B، مسوغات التعيين، الأسئلة المخصصة، وتصدير Excel CSV (RULE BRIDGE 4.0)
# ---------------------------------------------------------------------------


@router.get("/companies", tags=["بوابة الشركات B2B"], summary="دليل الشركات والمؤسسات المصرية الموثّقة على المنصة")
def list_companies(
    q: Optional[str] = Query(default=None, description="بحث باسم الشركة أو القطاع أو المدينة"),
    db: Session = Depends(get_db),
):
    return enterprise_service.list_companies(db, q=q)


@router.put("/companies/me", tags=["بوابة الشركات B2B"], summary="إنشاء أو تحديث ملف الشركة الموثّق لمسؤول التوظيف وربط وظائفه تلقائيًا")
def upsert_my_company(
    payload: schemas.CompanyProfileUpsertIn,
    recruiter: UserProfile = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    res = enterprise_service.upsert_my_company(db, recruiter, payload)
    _log_user_action(
        db,
        recruiter,
        action="company_updated",
        entity_type="company",
        entity_id=res.get("id", "CMP"),
        summary=f"تحديث ملف الشركة الموثّقة: {res.get('name', '')}",
        details={"company_id": res.get("id")},
    )
    return res


@router.get("/companies/{company_id}", tags=["بوابة الشركات B2B"], summary="صفحة ملف الشركة الموثّقة بالخريطة والوظائف والتدريبات المفتوحة")
def get_company_detail(company_id: str, db: Session = Depends(get_db)):
    return enterprise_service.get_company_detail(db, company_id)


@router.get("/job-applications/{app_id}/onboarding", tags=["بوابة الشركات B2B"], summary="عرض قائمة الـ 8 مسوغات تعيين رسمية ونسبة الجاهزية والاعتماد الحي")
def get_application_onboarding(
    app_id: str,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    app_row = db.get(JobApplication, app_id)
    if app_row is None:
        raise HTTPException(status_code=404, detail="طلب التوظيف غير موجود.")
    if current_user is not None:
        if current_user.role == "job_seeker":
            is_owner = (app_row.profile_id and app_row.profile_id == current_user.id) or (
                app_row.applicant_email
                and app_row.applicant_email.strip().lower() == current_user.email.strip().lower()
            )
            if not is_owner:
                raise HTTPException(status_code=403, detail="يمكنك عرض مسوغات التعيين الخاصة بطلباتك فقط.")
        elif current_user.role == "recruiter":
            job = db.get(JobPosting, app_row.job_id)
            if job and job.posted_by_profile_id and job.posted_by_profile_id != current_user.id:
                raise HTTPException(status_code=403, detail="يمكنك عرض مسوغات التعيين لوظائفك فقط.")
    return enterprise_service.get_onboarding_checklist(db, app_id)


@router.post("/job-applications/{app_id}/onboarding/init", tags=["بوابة الشركات B2B"], summary="تفعيل قائمة الـ 8 مسوغات تعيين رسمية لطلب توظيف")
def init_application_onboarding(
    app_id: str,
    recruiter: Optional[UserProfile] = Depends(get_recruiter_or_legacy),
    db: Session = Depends(get_db),
):
    app_row = db.get(JobApplication, app_id)
    if app_row is None:
        raise HTTPException(status_code=404, detail="طلب التوظيف غير موجود.")
    if recruiter is not None and recruiter.role != "admin":
        job = db.get(JobPosting, app_row.job_id)
        if job and job.posted_by_profile_id and job.posted_by_profile_id != recruiter.id:
            raise HTTPException(status_code=403, detail="يمكنك تفعيل مسوغات التعيين لوظائفك فقط.")
    enterprise_service.ensure_onboarding_tasks(db, app_id, commit=True)
    return enterprise_service.get_onboarding_checklist(db, app_id)


@router.patch("/onboarding/{task_id}", tags=["بوابة الشركات B2B"], summary="تحديث حالة مستند في مسوغات التعيين (تجهيز من المرشح أو اعتماد من الـ HR)")
def update_onboarding_task(
    task_id: int,
    payload: schemas.OnboardingTaskUpdateIn,
    current_user: UserProfile = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    res = enterprise_service.update_onboarding_task(db, task_id, payload.status, current_user)
    _log_user_action(
        db,
        current_user,
        action="onboarding_updated",
        entity_type="onboarding",
        entity_id=str(task_id),
        summary=f"تحديث مستند مسوغات التعيين #{task_id} إلى الحالة: {payload.status}",
        details={"task_id": task_id, "status": payload.status},
    )
    return res


@router.get("/jobs/{job_id}/custom-questions", tags=["بوابة الشركات B2B"], summary="عرض أسئلة الاختبار المخصصة التي أضافتها الشركة لهذه الوظيفة")
def list_job_custom_questions(
    job_id: str,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    include_answers = bool(current_user is not None and current_user.role in {"recruiter", "admin"})
    return enterprise_service.list_custom_questions(db, job_id, include_answers=include_answers)


@router.post("/jobs/{job_id}/custom-questions", tags=["بوابة الشركات B2B"], summary="إضافة سؤال فني مخصص لوظيفة يُدمج تلقائيًا في اختبار الـ QR (مسؤول التوظيف فقط)")
def add_job_custom_question(
    job_id: str,
    payload: schemas.CustomJobQuestionIn,
    recruiter: UserProfile = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    return enterprise_service.add_custom_question(db, job_id, payload, recruiter_user=recruiter)


@router.delete("/jobs/{job_id}/custom-questions/{q_id}", tags=["بوابة الشركات B2B"], summary="حذف سؤال فني مخصص من وظيفة (مسؤول التوظيف فقط)")
def delete_job_custom_question(
    job_id: str,
    q_id: int,
    recruiter: UserProfile = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    return enterprise_service.delete_custom_question(db, job_id, q_id, recruiter_user=recruiter)


@router.post(
    "/jobs/live-search",
    tags=["الوظائف والتدريبات"],
    summary="بحث حي حقيقي وموثّق في الوظائف المنشورة فعليًا (شركات مصر + 4 منصات عالمية) مع بدائل Gemini AI عند عدم التوفر",
)
def live_verified_job_search(
    payload: schemas.LiveJobSearchIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    res = live_jobs_service.smart_live_job_search(
        db,
        query=payload.query,
        remote_only=payload.remote_only,
        include_external=payload.include_external,
        current_user=current_user,
    )
    _log_user_action(
        db,
        current_user,
        action="job_live_search",
        entity_type="job",
        entity_id="live-search",
        summary=f"بحث حي موثّق عن وظيفة «{payload.query[:70]}»: {res.get('total_count', 0)} إعلان فعلي",
        details={"query": payload.query, "total_count": res.get("total_count", 0), "found_exact": res.get("found_exact")},
    )
    return res


@router.post(
    "/ai/course-roadmap",
    tags=["الكورسات والتعلم"],
    summary="توليد خارطة كورس تأهيلي + قائمة تشغيل يوتيوب مرتّبة (Playlist) عبر Gemini AI لأي وظيفة",
)
def ai_course_roadmap(
    payload: schemas.AiCourseRoadmapIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    res = ai_studio_service.generate_ai_course_playlist(
        job_title=payload.job_title,
        required_skills=payload.required_skills,
        level=payload.level,
        fetch_live_youtube=payload.fetch_live_youtube,
    )
    _log_user_action(
        db,
        current_user,
        action="ai_course_generated",
        entity_type="course",
        entity_id=res.get("playlist_id", "PL"),
        summary=f"إعداد خارطة كورس + Playlist بالـ AI لوظيفة: {payload.job_title[:70]}",
        details={"modules": res.get("modules_count", 0), "ai_powered": res.get("ai_powered", False)},
    )
    return res


@router.post(
    "/ai/generate-exam",
    tags=["الاختبارات والشهادات"],
    summary="توليد اختبار فني واقعي جديد بالـ AI وفق متطلبات الوظيفة أو وحدات الكورس التأهيلي",
)
def ai_generate_exam(
    payload: schemas.AiExamGenerateIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    return ai_studio_service.generate_ai_role_exam(
        db,
        job_title=payload.job_title,
        company_name=payload.company_name,
        required_skills=payload.required_skills,
        course_modules=payload.course_modules,
        num_questions=payload.num_questions,
        current_user=current_user,
    )


@router.post(
    "/ai/exams/{exam_id}/submit",
    tags=["الاختبارات والشهادات"],
    summary="تصحيح اختبار الـ AI المولّد وإصدار شهادة QR رسمية قابلة للدمج التلقائي في Basic ATS CV",
)
def ai_submit_exam(
    exam_id: str,
    payload: schemas.AiExamSubmitIn,
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    return ai_studio_service.submit_generated_ai_exam(
        db,
        exam_id=exam_id,
        payload=payload,
        current_user=current_user,
    )


@router.get(
    "/recruiter/talents",
    tags=["بوابة الشركات B2B"],
    summary="اكتشاف مواهب جاهزة للعمل (ملفات قوية + شهادات QR + روابط LinkedIn وGitHub)",
)
def discover_recruiter_talents(
    q: str = Query(default=""),
    skill: str = Query(default=""),
    verified_only: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=60),
    recruiter: UserProfile = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    return enterprise_service.discover_talents(
        db,
        q=q,
        skill=skill,
        verified_only=verified_only,
        limit=limit,
    )


@router.get("/recruiter/candidates", tags=["بوابة الشركات B2B"], summary="ترتيب المرشحين آليًا بدرجة الملاءمة الكلية (المهارات + اختبار QR + مسوغات التعيين)")
def list_ranked_recruiter_candidates(
    job_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    min_fit: int = Query(default=0, ge=0, le=100),
    recruiter: UserProfile = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    return enterprise_service.list_ranked_candidates(
        db,
        recruiter_user=recruiter,
        job_id=job_id,
        status=status,
        min_fit=min_fit,
    )


@router.get("/recruiter/export-csv", tags=["بوابة الشركات B2B"], summary="تصدير قائمة المرشحين المرتبة كملف Excel CSV بالعربية (UTF-8 BOM)")
def export_recruiter_candidates_csv(
    job_id: Optional[str] = Query(default=None),
    token: Optional[str] = Query(default=None, description="توكن الجلسة اختياريًا للتحميل المباشر من المتصفح"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
):
    raw_token = extract_bearer_token(authorization) or (token.strip() if token else None)
    if not raw_token:
        raise HTTPException(status_code=401, detail="يلزم تسجيل الدخول بحساب مسؤول توظيف لتصدير ملف المرشحين.")
    user = _resolve_session_user(db, raw_token)
    if user is None:
        raise HTTPException(status_code=401, detail="انتهت صلاحية الجلسة — يرجى تسجيل الدخول مجددًا.")
    if user.role not in {"recruiter", "admin"}:
        raise HTTPException(status_code=403, detail="تصدير ملف المرشحين مخصص لمسؤولي التوظيف فقط.")

    csv_text = enterprise_service.export_candidates_csv(db, recruiter_user=user, job_id=job_id)
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8-sig",
        headers={"Content-Disposition": "attachment; filename=candidates.csv"},
    )


@router.get("/meta", tags=["عام"], summary="المجالات والقواعد الستة ومسمّيات الحالات")
def meta():
    return {
        "app": {"name": "RULE BRIDGE", "tagline": "بوابة الشركات والتوظيف والتأهيل والذكاء الاصطناعي للأوراق الرسمية في مصر", "version": "4.2.0"},
        "domains": [
            {
                "code": code,
                "label": meta_item["label"],
                "prefix": meta_item["prefix"],
                "icon": meta_item["icon"],
                "description": meta_item.get("description", ""),
                "color": meta_item.get("color", "#1b56d6"),
            }
            for code, meta_item in DOMAINS.items()
        ],
        "admin_pin_required": is_admin_pin_required(),
        "auth_required": is_auth_gate_enabled(),
        "domain_labels": DOMAIN_LABELS,
        "risk_labels": RISK_LABELS,
        "risk_approval": RISK_APPROVAL,
        "status_labels": STATUS_LABELS,
        "action_labels": ACTION_LABELS,
        "op_labels": OP_LABELS,
        "kind_labels": KIND_LABELS,
        "safety_rules": SAFETY_RULES,
    }


@router.get("/stats", tags=["عام"], summary="أرقام لوحة التحكم", response_model=schemas.StatsOut)
def stats(db: Session = Depends(get_db)):
    data = rules_service.stats(db)
    result = analysis_service.analysis(db)
    data["conflicts"] = result["counts"]["conflicts"]
    data["gaps"] = result["counts"]["gaps"]
    return data


@router.post("/auth/verify", tags=["عام"], summary="التحقق من رمز الإدارة (اختياري)")
def auth_verify(payload: schemas.PinVerifyIn):
    return {
        "required": is_admin_pin_required(),
        "valid": verify_pin(payload.pin),
    }


# ---------------------------------------------------------------------------
# دليل المستخدم النهائي (3 خطوات بسيطة للويب وتطبيق الموبايل)
# ---------------------------------------------------------------------------


@router.get("/guide/domains", tags=["دليل المستخدم"], summary="الخطوة 1: قائمة المجالات وعدد الخدمات المعتمدة")
def guide_domains(db: Session = Depends(get_db)):
    return guide_service.list_domains(db)


@router.get("/guide/services", tags=["دليل المستخدم"], summary="الخطوة 2: الخدمات المعتمدة في مجال أو بالبحث الذكي")
def guide_services(
    domain: Optional[str] = Query(default=None, description="كود المجال: education / health / ..."),
    q: Optional[str] = Query(default=None, description="بحث ذكي يفهم العامية المصرية واسم الخدمة أو المستند"),
    db: Session = Depends(get_db),
):
    items = guide_service.list_services(db, domain=domain, q=q)
    for item in items:
        item.pop("_match_score", None)
    return items


@router.get("/guide/smart-search", tags=["دليل المستخدم"], summary="البحث الذكي الموحد: يفهم العامية المصرية ويعرض الأوراق مع تحليل AI + RAG الحي")
def guide_smart_search(
    request: Request,
    q: str = Query(default="", description="اكتب اللي بتدور عليه بأي صيغة مثل: تغير بيانات البطاقه، ورق الجيش، فيش وتشبيه، رخصة سواقة"),
    domain: Optional[str] = Query(default=None, description="كود المجال (اختياري)"),
    use_ai: bool = Query(default=True, description="تفعيل التحليل الذكي الهجين AI + RAG"),
    current_user: Optional[UserProfile] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    client_ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()) or (
        request.client.host if request.client else ""
    )
    res = guide_service.smart_search(
        db,
        q=q,
        domain=domain,
        use_ai=use_ai,
        current_user=current_user,
        client_ip=client_ip,
    )
    if (q or "").strip() and current_user is not None:
        _log_user_action(
            db,
            current_user,
            action="docs_searched",
            entity_type="guide",
            entity_id=res.get("inferred_domain") or "docs",
            summary=f"بحث في الأوراق الرسمية: «{q.strip()[:80]}»",
            details={"domain": domain, "understood": res.get("understood", False)},
        )
    return res


# ---------------------------------------------------------------------------
# مركز إدارة النظام والصلاحيات ومراقبة الأنشطة (RULE BRIDGE 4.2 Admin Command Center)
# ---------------------------------------------------------------------------


@router.get("/admin/overview", tags=["إدارة النظام والصلاحيات"], summary="إحصائيات شاملة للمستخدمين والأنشطة والجلسات النشطة (للأدمن فقط)")
def admin_overview(
    _admin: UserProfile = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return admin_service.get_admin_overview(db)


@router.get("/admin/users", tags=["إدارة النظام والصلاحيات"], summary="قائمة جميع الحسابات المسجلة مع الصلاحيات وعدد مرات الدخول وآخر نشاط (للأدمن فقط)")
def admin_list_users(
    q: str = Query(default=""),
    role: str = Query(default=""),
    status: str = Query(default=""),
    _admin: UserProfile = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return admin_service.list_admin_users(db, q=q, role=role, status=status)


@router.get("/admin/users/{user_id}/activity", tags=["إدارة النظام والصلاحيات"], summary="السجل التفصيلي الكامل لكل ما قام به مستخدم محدد (للأدمن فقط)")
def admin_user_activity(
    user_id: str,
    limit: int = Query(default=80, ge=1, le=300),
    _admin: UserProfile = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return admin_service.get_user_activity_timeline(db, user_id, limit=limit)


@router.post("/admin/users", tags=["إدارة النظام والصلاحيات"], summary="إنشاء حساب جديد مباشرة بصلاحية محددة (باحث / شركة / أدمن)")
def admin_create_user(
    payload: schemas.AdminUserCreateIn,
    admin_user: UserProfile = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return admin_service.admin_create_user(db, payload, admin_user)


@router.patch("/admin/users/{user_id}", tags=["إدارة النظام والصلاحيات"], summary="تعديل صلاحية مستخدم أو إيقاف/تفعيل حسابه (للأدمن فقط)")
def admin_update_user(
    user_id: str,
    payload: schemas.AdminUserUpdateIn,
    admin_user: UserProfile = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return admin_service.admin_update_user(db, user_id, payload, admin_user)


@router.get("/admin/activity", tags=["إدارة النظام والصلاحيات"], summary="السجل الحي الشامل لجميع أنشطة المستخدمين على المنصة (للأدمن فقط)")
def admin_activity(
    q: str = Query(default=""),
    action: str = Query(default=""),
    limit: int = Query(default=150, ge=1, le=500),
    _admin: UserProfile = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return admin_service.list_admin_activity(db, q=q, action=action, limit=limit)


@router.get("/admin/export-users-csv", tags=["إدارة النظام والصلاحيات"], summary="تصدير جدول جميع المستخدمين المسجلين لملف Excel CSV بترميز عربي")
def admin_export_users_csv(
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
):
    raw_token = extract_bearer_token(authorization) or (token.strip() if token else None)
    if not raw_token:
        raise HTTPException(status_code=401, detail="يلزم تسجيل الدخول كمدير للنظام لتصدير المستخدمين.")
    user = _resolve_session_user(db, raw_token)
    if user is None:
        raise HTTPException(status_code=401, detail="جلسة الدخول غير صالحة أو منتهية.")
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="التصدير متاح لمدير النظام (Admin) فقط.")
    csv_text = admin_service.export_admin_users_csv(db)
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="rule-bridge-users.csv"'},
    )


# ---------------------------------------------------------------------------
# فريق التطوير وكروت الهوية الرسمية (Our Team & Printable ID Cards + Real QR)
# ---------------------------------------------------------------------------


@router.get("/team", tags=["فريق العمل"], summary="عرض قائمة أعضاء فريق التطوير (Easy Way Development Team) مع QR لكل عضو")
def list_team(
    origin: str = Query(default="", description="أصل رابط المنصة لتوليد كود QR المباشر"),
    db: Session = Depends(get_db),
):
    return team_service.list_team_members(db, origin=origin)


@router.get("/team/{slug}", tags=["فريق العمل"], summary="عرض الملف الشخصي وكارت الهوية والـ QR الحقيقي لعضو في الفريق")
def get_team_member_detail(
    slug: str,
    origin: str = Query(default=""),
    db: Session = Depends(get_db),
):
    return team_service.get_team_member(db, slug, origin=origin)


@router.post("/admin/team", tags=["إدارة النظام والصلاحيات"], summary="إضافة أو تحديث عضو في فريق العمل (للأدمن فقط)")
def admin_upsert_team(
    payload: schemas.TeamMemberUpsertIn,
    origin: str = Query(default=""),
    admin_user: UserProfile = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return team_service.admin_upsert_team_member(db, payload, admin_user, origin=origin)


@router.delete("/admin/team/{slug}", tags=["إدارة النظام والصلاحيات"], summary="حذف عضو من فريق العمل (للأدمن فقط)")
def admin_delete_team(
    slug: str,
    admin_user: UserProfile = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return team_service.admin_delete_team_member(db, slug, admin_user)


@router.get("/guide/services/{rule_id}", tags=["دليل المستخدم"], summary="الخطوة 3: الأوراق المطلوبة والشروط والخطوات السابقة")
def guide_service_detail(rule_id: str, db: Session = Depends(get_db)):
    return guide_service.get_service_detail(db, rule_id)


@router.post("/guide/self-check", tags=["دليل المستخدم"], summary="فحص فوري للأوراق الجاهزة مع المستخدم (بدون حفظ)")
def guide_self_check(payload: schemas.SelfCheckIn, db: Session = Depends(get_db)):
    return guide_service.self_check(
        db,
        rule_id=payload.rule_id,
        checked_doc_keys=payload.checked_doc_keys,
        applicant_age=payload.applicant_age,
    )


@router.get("/guide/bundle", tags=["دليل المستخدم"], summary="حزمة كاملة للتشغيل الأوفلاين والمزامنة في تطبيق الموبايل")
def guide_bundle(db: Session = Depends(get_db)):
    return guide_service.export_bundle(db)


# ---------------------------------------------------------------------------
# مسارات الوظائف والمهارات والشركات الموظّفة في مصر
# ---------------------------------------------------------------------------


@router.get("/careers/meta", tags=["المسارات المهنية"], summary="قوائم المؤهلات والمهارات والتصنيفات المتاحة للبحث")
def careers_meta():
    return careers_service.career_meta()


@router.get("/careers", tags=["المسارات المهنية"], summary="كل المسارات المهنية (Full Stack، Flutter، AI، أمن سيبراني...)")
def list_careers(
    q: Optional[str] = Query(default=None, description="فلترة باسم الوظيفة أو لغة برمجة"),
    category: Optional[str] = Query(default=None, description="فلترة بالتخصص"),
    entry_only: bool = Query(default=False, description="مناسب للمبتدئين وحديثي التخرج فقط"),
):
    return careers_service.list_careers(q=q, category=category, entry_only=entry_only)


@router.get("/careers/search", tags=["المسارات المهنية"], summary="بحث ذكي عن أي وظيفة (يدعم الأخطاء الإملائية والمؤهلات)")
def search_career(q: str = Query(default="", description="اسم الوظيفة أو مؤهلاتك مثل: Full stak أو خريج تجارة واعرف excel")):
    return careers_service.search_career(q)


@router.post("/careers/match", tags=["المسارات المهنية"], summary="اقتراح أنسب الوظائف حسب مؤهلاتك ومهاراتك مع نسبة التطابق %")
def match_careers_post(payload: schemas.CareerMatchIn):
    return careers_service.match_careers_by_qualifications(
        qualifications_text=payload.qualifications_text,
        skills=payload.skills,
        education=payload.education,
        category=payload.category,
        entry_only=payload.entry_only,
    )


@router.get("/careers/match", tags=["المسارات المهنية"], summary="اقتراح الوظائف حسب المؤهل والمهارات (GET)")
def match_careers_get(
    qualifications: str = Query(default="", description="المؤهل أو المهارات كنص حر"),
    skills: str = Query(default="", description="مهارات مفصولة بفاصلة مثل html_css,javascript"),
    education: str = Query(default="", description="كود المؤهل الدراسي"),
    category: str = Query(default="", description="التخصص (اختياري)"),
    entry_only: bool = Query(default=False, description="مناسب للمبتدئين فقط"),
):
    skill_list = [s.strip() for s in skills.split(",") if s.strip()]
    return careers_service.match_careers_by_qualifications(
        qualifications_text=qualifications,
        skills=skill_list,
        education=education,
        category=category,
        entry_only=entry_only,
    )


@router.get("/careers/{career_id}", tags=["المسارات المهنية"], summary="تفاصيل مسار وظيفة: اللغات، خارطة التعلم، والشركات الموظّفة")
def get_career(career_id: str):
    from fastapi import HTTPException

    item = careers_service.get_career(career_id)
    if not item:
        raise HTTPException(status_code=404, detail="المسار الوظيفي غير موجود")
    return item


# ---------------------------------------------------------------------------
# محرك المصادر الرسمية الحية (التحقق الحي + الاستخراج الذكي + اكتشاف المصادر)
# ---------------------------------------------------------------------------


@router.get("/sources/portals", tags=["المصادر الحية"], summary="دليل البوابات الحكومية والمصرية الرسمية الموثقة")
def list_official_portals(
    domain: Optional[str] = Query(default=None, description="فلترة بالمجال"),
):
    return sources_service.list_official_portals(domain=domain)


@router.get("/sources/discover", tags=["المصادر الحية"], summary="البحث الذكي عن المصدر الرسمي الحقيقي لأي خدمة")
def discover_sources(
    q: str = Query(default="", description="اسم الخدمة أو الكلمة البحثية"),
    domain: Optional[str] = Query(default=None, description="المجال (اختياري)"),
):
    return sources_service.discover_sources(query=q, domain=domain)


@router.post("/sources/verify", tags=["المصادر الحية"], summary="فحص حي لرابط مصدر والتأكد من كونه جهة رسمية تعمل الآن")
def verify_source(payload: schemas.SourceUrlIn):
    return sources_service.verify_url(payload.url)


@router.post("/sources/extract", tags=["المصادر الحية"], summary="قراءة رابط مصدر حقيقي واستخراج الأوراق والشروط تلقائيًا كمقترح")
def extract_source(payload: schemas.SourceUrlIn):
    return sources_service.extract_from_url(payload.url)


@router.get("/rules/{rule_id}/verify-source", tags=["المصادر الحية"], summary="تحقق حي الآن من رابط المصدر المسجل لقاعدة")
def verify_rule_source(rule_id: str, db: Session = Depends(get_db)):
    return sources_service.verify_rule_source(db, rule_id)


# ---------------------------------------------------------------------------
# القواعد والإصدارات
# ---------------------------------------------------------------------------


@router.get("/rules", tags=["القواعد"], summary="قائمة القواعد مع فلترة بالمجال والبحث")
def list_rules(
    domain: Optional[str] = Query(default=None, description="كود المجال: education / health / ..."),
    q: Optional[str] = Query(default=None, description="بحث في العنوان والخدمة ورقم القاعدة"),
    db: Session = Depends(get_db),
):
    return rules_service.list_rules(db, domain=domain, q=q)


@router.post(
    "/rules",
    tags=["القواعد"],
    summary="إضافة قاعدة جديدة (بتدخل بانتظار المراجعة)",
    dependencies=[Depends(require_admin)],
)
def create_rule(payload: schemas.RuleCreate, db: Session = Depends(get_db)):
    return rules_service.create_rule(db, payload, actor=payload.actor or "مستخدم النظام")


@router.get("/rules/{rule_id}", tags=["القواعد"], summary="تفاصيل قاعدة وكل إصداراتها وعلاقاتها")
def get_rule(rule_id: str, db: Session = Depends(get_db)):
    return rules_service.get_rule(db, rule_id)


@router.get("/rules/{rule_id}/versions", tags=["القواعد"], summary="إصدارات القاعدة")
def list_versions(rule_id: str, db: Session = Depends(get_db)):
    return rules_service.get_rule(db, rule_id)["versions"]


@router.post(
    "/rules/{rule_id}/versions",
    tags=["القواعد"],
    summary="تعديل قاعدة = إصدار جديد بانتظار المراجعة (القديم بيتحفظ)",
    dependencies=[Depends(require_admin)],
)
def create_version(rule_id: str, payload: schemas.VersionCreate, db: Session = Depends(get_db)):
    return rules_service.add_version(db, rule_id, payload, actor=payload.actor or "مستخدم النظام")


@router.get("/versions/{version_id}", tags=["القواعد"], summary="إصدار واحد بالتفصيل")
def get_version(version_id: int, db: Session = Depends(get_db)):
    return rules_service.get_version(db, version_id)


@router.get(
    "/rules/{rule_id}/diff",
    tags=["التحليل"],
    summary="مقارنة إصدارين: اللي اتضاف واللي اتشال واللي اتغير",
    response_model=schemas.DiffOut,
)
def diff_versions(
    rule_id: str,
    from_version: int = Query(description="رقم الإصدار القديم"),
    to_version: int = Query(description="رقم الإصدار الجديد"),
    db: Session = Depends(get_db),
):
    return diff_service.diff_versions(db, rule_id, from_version, to_version)


@router.get(
    "/rules/{rule_id}/impact",
    tags=["التحليل"],
    summary="مين بيتأثر لو القاعدة دي اتغيرت (بشكل متسلسل)",
    response_model=schemas.ImpactOut,
)
def impact(
    rule_id: str,
    version_id: Optional[int] = Query(default=None, description="إصدار معيّن تحت المراجعة"),
    db: Session = Depends(get_db),
):
    return impact_service.impact(db, rule_id, version_id)


@router.post(
    "/dependencies",
    tags=["التحليل"],
    summary="ربط قاعدة بقاعدة (القاعدة بتعتمد على التانية)",
    dependencies=[Depends(require_admin)],
)
def create_dependency(payload: schemas.DependencyIn, db: Session = Depends(get_db)):
    return rules_service.add_dependency(
        db,
        payload.dependent_rule_id,
        payload.prerequisite_rule_id,
        payload.note,
        actor=payload.actor or "مستخدم النظام",
    )


@router.delete(
    "/dependencies/{dependency_id}",
    tags=["التحليل"],
    summary="حذف علاقة بين قاعدتين",
    dependencies=[Depends(require_admin)],
)
def delete_dependency(
    dependency_id: int,
    actor: str = Query(default="مستخدم النظام"),
    db: Session = Depends(get_db),
):
    return rules_service.delete_dependency(db, dependency_id, actor=actor)


@router.get("/graph", tags=["التحليل"], summary="كل العلاقات بين القواعد كرسم بياني")
def graph(db: Session = Depends(get_db)):
    return impact_service.graph_data(db)


# ---------------------------------------------------------------------------
# المراجعة والاعتماد
# ---------------------------------------------------------------------------


@router.get("/reviews", tags=["المراجعة"], summary="كل التعديلات اللي بانتظار المراجعة")
def list_reviews(db: Session = Depends(get_db)):
    return rules_service.list_pending(db)


@router.post(
    "/versions/{version_id}/approve",
    tags=["المراجعة"],
    summary="اعتماد إصدار وبقاؤه ساري",
    dependencies=[Depends(require_admin)],
)
def approve(version_id: int, payload: schemas.DecisionIn, db: Session = Depends(get_db)):
    return rules_service.approve_version(db, version_id, payload.actor, payload.note)


@router.post(
    "/versions/{version_id}/reject",
    tags=["المراجعة"],
    summary="رفض إصدار بسبب مكتوب",
    dependencies=[Depends(require_admin)],
)
def reject(version_id: int, payload: schemas.DecisionIn, db: Session = Depends(get_db)):
    return rules_service.reject_version(db, version_id, payload.actor, payload.note)


# ---------------------------------------------------------------------------
# التعارضات والفجوات
# ---------------------------------------------------------------------------


@router.get("/analysis", tags=["التحليل"], summary="التعارضات والفجوات مع بعض")
def analysis(db: Session = Depends(get_db)):
    return analysis_service.analysis(db)


@router.get("/conflicts", tags=["التحليل"], summary="قواعد بتطلب حاجات متناقضة")
def conflicts(db: Session = Depends(get_db)):
    return analysis_service.find_conflicts(db)


@router.get("/gaps", tags=["التحليل"], summary="مستندات مطلوبة بدون قاعدة، أو قواعد بدون مستند رسمي")
def gaps(db: Session = Depends(get_db)):
    return analysis_service.find_gaps(db)


# ---------------------------------------------------------------------------
# قوائم المستندات الرسمية (بنستخدمها في كشف الفجوات)
# ---------------------------------------------------------------------------


@router.get("/checklists", tags=["التحليل"], summary="قوائم المستندات الرسمية للخدمات")
def list_checklists(db: Session = Depends(get_db)):
    return rules_service.list_checklists(db)


@router.post(
    "/checklists",
    tags=["التحليل"],
    summary="إضافة مستند لقائمة خدمة رسمية",
    dependencies=[Depends(require_admin)],
)
def create_checklist(payload: schemas.ChecklistIn, db: Session = Depends(get_db)):
    return rules_service.create_checklist(db, payload, actor=payload.actor or "مستخدم النظام")


@router.delete(
    "/checklists/{checklist_id}",
    tags=["التحليل"],
    summary="حذف مستند من قائمة خدمة رسمية",
    dependencies=[Depends(require_admin)],
)
def delete_checklist(
    checklist_id: int,
    actor: str = Query(default="مستخدم النظام"),
    db: Session = Depends(get_db),
):
    return rules_service.delete_checklist(db, checklist_id, actor=actor)


# ---------------------------------------------------------------------------
# الطلبات
# ---------------------------------------------------------------------------


@router.get("/applications", tags=["الطلبات"], summary="كل الطلبات المسجلة")
def list_applications(db: Session = Depends(get_db)):
    return applications_service.list_applications(db)


@router.post("/applications", tags=["الطلبات"], summary="تسجيل طلب جديد")
def create_application(payload: schemas.ApplicationCreate, db: Session = Depends(get_db)):
    return applications_service.create_application(db, payload, actor=payload.actor or "مستخدم النظام")


@router.get(
    "/applications/{application_id}/check",
    tags=["الطلبات"],
    summary="فحص الطلب: إيه الناقص (بدون حكم أهلية)",
    response_model=schemas.ApplicationCheckOut,
)
def check_application(application_id: str, db: Session = Depends(get_db)):
    return applications_service.check_application(db, application_id)


# ---------------------------------------------------------------------------
# سجل التغييرات
# ---------------------------------------------------------------------------


@router.get("/audit", tags=["السجل"], summary="سجل التغييرات", response_model=List[schemas.AuditOut])
def audit(
    limit: int = Query(default=100, ge=1, le=500),
    action: Optional[str] = Query(default=None, description="فلترة بنوع العملية"),
    q: Optional[str] = Query(default=None, description="بحث في السجل"),
    db: Session = Depends(get_db),
):
    return rules_service.list_audit(db, limit=limit, action=action, q=q)


# ---------------------------------------------------------------------------
# أدوات تطوير (مقفولة افتراضيًا)
# ---------------------------------------------------------------------------


@router.post(
    "/admin/reset",
    include_in_schema=False,
    summary="تصفير البيانات (للتجربة فقط، ومقفول إلا لو RULEBRIDGE_ALLOW_RESET=1)",
)
def reset_database():
    """
    بيمسح كل البيانات ويعيد بناء الجداول.
    مقفول افتراضيًا عشان محدش يمسح بيانات شغل حقيقية بالغلط.
    """
    import os

    from .db import engine
    from .models import Base

    if os.environ.get("RULEBRIDGE_ALLOW_RESET") != "1":
        from fastapi import HTTPException

        raise HTTPException(
            status_code=403,
            detail="التصفير مقفول. شغّل السيرفر بـ python run_api.py --dev لو أنت في وضع التجربة.",
        )

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    return {"status": "reset", "note": "كل البيانات اتمسحت والجداول اتبنت من جديد"}
