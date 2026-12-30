"""
جداول قاعدة البيانات.

كل جدول مكتوب بأنواع عامة (String / Integer / Date / Text / Boolean) عشان
يشتغل على SQLite دلوقتي وعلى PostgreSQL بعدين من غير إعادة كتابة.

المجالات (domains) بتتخزن بكود إنجليزي ثابت، والاسم العربي في الكود:
education / health / government / employment / finance
"""

from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.utcnow()


# ---------------------------------------------------------------------------
# القواعد
# ---------------------------------------------------------------------------


class Rule(Base):
    """القاعدة نفسها: الهوية الثابتة. المحتوى بيتغير في الجدول اللي بعده."""

    __tablename__ = "rules"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    domain: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    service: Mapped[str] = mapped_column(String(160), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    # كل البيانات اللي جاية من ملف التجربة متعلمة إنها تجريبية، وممنوع تختلط بالرسمي.
    is_sample: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    versions: Mapped[List["RuleVersion"]] = relationship(
        back_populates="rule",
        cascade="all, delete-orphan",
        order_by="RuleVersion.version_no",
    )


class RuleVersion(Base):
    """
    إصدار من القاعدة.

    status:
      pending     = مستني مراجعة واعتماد (مش ساري)
      current     = الإصدار الساري حاليًا
      superseded  = إصدار قديم اتستبدل، محفوظ في التاريخ
      rejected    = اتقدم واترفض في المراجعة
    """

    __tablename__ = "rule_versions"
    __table_args__ = (UniqueConstraint("rule_id", "version_no", name="uq_rule_version_no"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[str] = mapped_column(ForeignKey("rules.id", ondelete="CASCADE"), index=True, nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)

    title: Mapped[str] = mapped_column(String(240), nullable=False)
    service: Mapped[str] = mapped_column(String(160), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)

    source_name: Mapped[str] = mapped_column(String(240), nullable=False)
    source_url: Mapped[str] = mapped_column(String(400), default="", nullable=False)
    source_date: Mapped[date] = mapped_column(Date, nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    risk_level: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True, nullable=False)

    change_note: Mapped[str] = mapped_column(Text, default="", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    created_by: Mapped[str] = mapped_column(String(80), default="system", nullable=False)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    decided_by: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    decision_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    rule: Mapped[Rule] = relationship(back_populates="versions")
    requirements: Mapped[List["Requirement"]] = relationship(
        back_populates="version", cascade="all, delete-orphan", order_by="Requirement.id"
    )


class Requirement(Base):
    """
    متطلب واحد جوه إصدار: إما مستند مطلوب، أو شرط عددي.

    kind = document  ->  op = require | forbid
    kind = condition ->  op = min | max | equals
    """

    __tablename__ = "requirements"
    __table_args__ = (UniqueConstraint("version_id", "kind", "key", name="uq_requirement_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("rule_versions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    label: Mapped[str] = mapped_column(String(240), nullable=False)
    op: Mapped[str] = mapped_column(String(16), default="require", nullable=False)
    value_num: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    value_text: Mapped[Optional[str]] = mapped_column(String(240), nullable=True)

    version: Mapped[RuleVersion] = relationship(back_populates="requirements")


# ---------------------------------------------------------------------------
# العلاقات بين القواعد
# ---------------------------------------------------------------------------


class Dependency(Base):
    """
    علاقة: القاعدة (dependent) بتعتمد على القاعدة (prerequisite).
    يعني لو الـ prerequisite اتغير، الـ dependent ممكن يتأثر.
    """

    __tablename__ = "dependencies"
    __table_args__ = (
        UniqueConstraint("dependent_rule_id", "prerequisite_rule_id", name="uq_dependency"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dependent_rule_id: Mapped[str] = mapped_column(
        ForeignKey("rules.id", ondelete="CASCADE"), index=True, nullable=False
    )
    prerequisite_rule_id: Mapped[str] = mapped_column(
        ForeignKey("rules.id", ondelete="CASCADE"), index=True, nullable=False
    )
    note: Mapped[str] = mapped_column(String(400), default="", nullable=False)


# ---------------------------------------------------------------------------
# الطلبات (للفحص) وقوائم المستندات الرسمية (لكشف الفجوات)
# ---------------------------------------------------------------------------


class Application(Base):
    """طلب تجريبي: شخص + خدمة + المستندات اللي معاه."""

    __tablename__ = "applications"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    applicant_name: Mapped[str] = mapped_column(String(160), nullable=False)
    applicant_age: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rule_id: Mapped[str] = mapped_column(ForeignKey("rules.id", ondelete="CASCADE"), index=True, nullable=False)
    reference: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    submitted_on: Mapped[date] = mapped_column(Date, nullable=False)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    documents: Mapped[List["ApplicationDocument"]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )


class ApplicationDocument(Base):
    __tablename__ = "application_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True, nullable=False
    )
    doc_key: Mapped[str] = mapped_column(String(80), nullable=False)
    doc_label: Mapped[str] = mapped_column(String(240), nullable=False)

    application: Mapped[Application] = relationship(back_populates="documents")


class ServiceChecklist(Base):
    """
    قائمة المستندات الرسمية لخدمة (زي الورقة اللي على شباك الخدمة).
    بنقارنها بالقواعد عشان نكتشف الفجوات في الاتجاهين.
    """

    __tablename__ = "service_checklists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    service: Mapped[str] = mapped_column(String(160), nullable=False)
    doc_key: Mapped[str] = mapped_column(String(80), nullable=False)
    doc_label: Mapped[str] = mapped_column(String(240), nullable=False)
    source_name: Mapped[str] = mapped_column(String(240), nullable=False)
    source_date: Mapped[date] = mapped_column(Date, nullable=False)


# ---------------------------------------------------------------------------
# سجل التغييرات
# ---------------------------------------------------------------------------


class AuditEvent(Base):
    """كل تغيير في النظام بيتسجل هنا، ومفيش أي تعديل بيمسح اللي قبله."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)
    actor: Mapped[str] = mapped_column(String(80), default="system", nullable=False)
    action: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(48), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[str] = mapped_column(Text, default="", nullable=False)


# ---------------------------------------------------------------------------
# منصة التوظيف والتأهيل الذكي (المستخدمون، الوظائف، التقديمات، وشهادات QR)
# ---------------------------------------------------------------------------


class UserProfile(Base):
    """ملف المستخدم المسجل (باحث عن عمل أو مسؤول توظيف) يُستخدم تلقائيًا في التقديم والـ CV والشهادات."""

    __tablename__ = "user_profiles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    role: Mapped[str] = mapped_column(String(24), default="job_seeker", index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(180), index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    password_salt: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    city: Mapped[str] = mapped_column(String(80), default="القاهرة", nullable=False)
    education_code: Mapped[str] = mapped_column(String(40), default="cs_it", nullable=False)
    education_label: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    experience_level: Mapped[str] = mapped_column(String(32), default="student", nullable=False)
    skills_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    is_student: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_pwd: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    pwd_needs: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    company_name: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    headline: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)
    linkedin_url: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    github_url: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    portfolio_url: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    avatar_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class JobPosting(Base):
    """الوظائف والتدريبات المجانية المتاحة على المنصة (بالموقع الجغرافي والمنصات والمهارات المطلوبة)."""

    __tablename__ = "job_postings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    company_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    career_id: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    title_en: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    company_name: Mapped[str] = mapped_column(String(160), nullable=False)
    company_sector: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    company_url: Mapped[str] = mapped_column(String(360), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    work_mode: Mapped[str] = mapped_column(String(24), default="hybrid", index=True, nullable=False)
    job_type: Mapped[str] = mapped_column(String(24), default="full_time", index=True, nullable=False)
    is_student_friendly: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_remote: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_pwd_friendly: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    pwd_support_note: Mapped[str] = mapped_column(String(260), default="", nullable=False)
    is_free_training: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)

    city: Mapped[str] = mapped_column(String(80), default="القاهرة", nullable=False)
    address: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    lat: Mapped[float] = mapped_column(Float, default=30.0444, nullable=False)
    lng: Mapped[float] = mapped_column(Float, default=31.2357, nullable=False)
    salary_range: Mapped[str] = mapped_column(String(120), default="", nullable=False)

    required_skills_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    platforms_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    posted_by_profile_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    posted_by_name: Mapped[str] = mapped_column(String(120), default="RULE BRIDGE", nullable=False)
    views_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)


class JobApplication(Base):
    """التقديم السريع على الوظائف والتدريبات ببيانات المستخدم المسجلة + شهادات الـ QR."""

    __tablename__ = "job_applications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    job_title: Mapped[str] = mapped_column(String(200), nullable=False)
    company_name: Mapped[str] = mapped_column(String(160), nullable=False)
    profile_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    applicant_name: Mapped[str] = mapped_column(String(160), nullable=False)
    applicant_email: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    applicant_phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    education: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    skills_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    cert_codes_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    is_student: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_pwd: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="submitted", index=True, nullable=False)
    recruiter_feedback: Mapped[str] = mapped_column(Text, default="", nullable=False)
    interview_date: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)


class ExamAttempt(Base):
    """نتائج الاختبارات الفنية على المنصة وشهادات الاجتياز الموثّقة برمز QR."""

    __tablename__ = "exam_attempts"

    cert_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    career_id: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    career_title: Mapped[str] = mapped_column(String(200), nullable=False)
    job_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    job_title: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    profile_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    candidate_name: Mapped[str] = mapped_column(String(160), nullable=False)
    candidate_email: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False)
    percentage: Mapped[int] = mapped_column(Integer, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    skill_breakdown_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    answers_review_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)


class UserSession(Base):
    """جلسات تسجيل الدخول الموثّقة (Bearer Tokens) بانتهاء صلاحية 30 يومًا."""

    __tablename__ = "user_sessions"

    token: Mapped[str] = mapped_column(String(96), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("user_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)


class SavedJob(Base):
    """الوظائف والتدريبات المحفوظة في مفضلة المستخدم (Bookmarks)."""

    __tablename__ = "saved_jobs"
    __table_args__ = (UniqueConstraint("profile_id", "job_id", name="uq_saved_job"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    job_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class CourseProgress(Base):
    """تقدم المستخدم في مهارات الكورسات المدمجة محفوظًا في قاعدة البيانات."""

    __tablename__ = "course_progress"
    __table_args__ = (UniqueConstraint("profile_id", "scope_id", "skill_key", name="uq_course_progress"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    scope_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    skill_key: Mapped[str] = mapped_column(String(64), nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Notification(Base):
    """إشعارات حقيقية للمتقدمين ومسؤولي التوظيف (مواعيد مقابلات، تحديث حالات، شهادات QR)."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), default="info", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    link: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)


# ---------------------------------------------------------------------------
# بوابة الشركات الموثّقة B2B وجسر مسوغات التعيين والأسئلة المخصصة (RULE BRIDGE 4.0)
# ---------------------------------------------------------------------------


class CompanyProfile(Base):
    """ملفات الشركات والمؤسسات الموثّقة على المنصة (بوابة الشركات B2B)."""

    __tablename__ = "company_profiles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    owner_profile_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    sector: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    company_size: Mapped[str] = mapped_column(String(64), default="50 - 200 موظف", nullable=False)
    city: Mapped[str] = mapped_column(String(80), default="القاهرة", nullable=False)
    address: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    lat: Mapped[float] = mapped_column(Float, default=30.0444, nullable=False)
    lng: Mapped[float] = mapped_column(Float, default=31.2357, nullable=False)
    website: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    pwd_policy: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class OnboardingTask(Base):
    """مهام تجهيز واعتماد مسوغات التعيين الرسمية للمتقدم المرشّح أو المقبول."""

    __tablename__ = "onboarding_tasks"
    __table_args__ = (
        UniqueConstraint("application_id", "doc_key", name="uq_onboarding_app_doc"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(
        ForeignKey("job_applications.id", ondelete="CASCADE"), index=True, nullable=False
    )
    doc_key: Mapped[str] = mapped_column(String(64), nullable=False)
    doc_label: Mapped[str] = mapped_column(String(240), nullable=False)
    doc_guide_query: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CustomJobQuestion(Base):
    """أسئلة الاختبارات الفنية المخصصة التي يضيفها مسؤول التوظيف لفرصة عمل معينة."""

    __tablename__ = "custom_job_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("job_postings.id", ondelete="CASCADE"), index=True, nullable=False
    )
    skill_label: Mapped[str] = mapped_column(String(120), default="اختبار مخصص من الشركة", nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[str] = mapped_column(Text, nullable=False)
    correct_idx: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by_profile_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class TeamMember(Base):
    """أعضاء فريق التطوير (Easy Way Development Team) لصفحة Our Team وكروت الـ ID بـ QR حقيقي."""

    __tablename__ = "team_members"

    slug: Mapped[str] = mapped_column(String(48), primary_key=True)
    member_code: Mapped[str] = mapped_column(String(24), default="EW-001", nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_ar: Mapped[str] = mapped_column(String(120), nullable=False)
    title_en: Mapped[str] = mapped_column(String(120), nullable=False)
    title_ar: Mapped[str] = mapped_column(String(120), nullable=False)
    department: Mapped[str] = mapped_column(String(140), default="Easy Way Development Team", nullable=False)
    project_role: Mapped[str] = mapped_column(Text, default="", nullable=False)
    highlights_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    skills_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    photo_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class GeneratedExam(Base):
    """اختبارات فنية واقعية مُولّدة ديناميكيًا بالذكاء الاصطناعي (Gemini AI) لكل وظيفة أو كورس."""

    __tablename__ = "generated_exams"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    job_title: Mapped[str] = mapped_column(String(200), nullable=False)
    company_name: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), default="job", nullable=False)
    skills_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    questions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    ai_powered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by_profile_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)


class NovaMemory(Base):
    """الذاكرة المهنية الدائمة لمساعد NOVA لكل مستخدم (تُحفظ في SQLite / Neon PostgreSQL عبر الجلسات)."""

    __tablename__ = "nova_memories"
    __table_args__ = (
        UniqueConstraint("profile_id", "memory_key", name="uq_nova_memory_user_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), default="goal", index=True, nullable=False)
    memory_key: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(24), default="auto", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, index=True, nullable=False)
