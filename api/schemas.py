"""
نماذج الإدخال والإخراج (Pydantic).

دي اللي بتظهر في صفحة /docs كعقد واضح لكل نقطة: إيه اللي بيتبعت وإيه اللي بيرجع.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

PLACEHOLDER_HOSTS = {"example.com", "example.edu", "example.org", "example.net", "test.local", "localhost"}

DomainCode = Literal["education", "health", "government", "employment", "finance"]
RequirementKind = Literal["document", "condition"]
RequirementOp = Literal["require", "forbid", "min", "max", "equals"]
RiskLevel = Literal["low", "medium", "high"]
VersionStatus = Literal["pending", "current", "superseded", "rejected"]

RULE_ID_PATTERN = re.compile(r"^[A-Z0-9_-]{2,24}$")


def _normalize_key(value: str) -> str:
    return re.sub(r"[\s-]+", "_", value.strip().lower())


# ---------------------------------------------------------------------------
# الإدخال
# ---------------------------------------------------------------------------


class RequirementIn(BaseModel):
    kind: RequirementKind = Field(description="نوع المتطلب: مستند أو شرط")
    key: str = Field(min_length=2, max_length=80, description="مفتاح ثابت للمقارنة، مثل national_id")
    label: str = Field(min_length=2, max_length=240, description="الوصف بالعربي")
    op: RequirementOp = "require"
    value_num: Optional[float] = None
    value_text: Optional[str] = None

    @field_validator("key")
    @classmethod
    def normalize_key(cls, v: str) -> str:
        cleaned = _normalize_key(v)
        if len(cleaned) < 2:
            raise ValueError("مفتاح المتطلب لازم يكون حرفين على الأقل")
        return cleaned

    @field_validator("label")
    @classmethod
    def clean_label(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("وصف المتطلب لازم يكون حرفين على الأقل")
        return cleaned

    @field_validator("value_text")
    @classmethod
    def clean_value_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None


class VersionIn(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    service: str = Field(min_length=2, max_length=160)
    summary: str = ""
    source_name: str = Field(min_length=2, max_length=240, description="اسم المصدر الرسمي")
    source_url: str = ""
    source_date: date = Field(description="تاريخ المصدر نفسه")
    effective_date: date = Field(description="تاريخ بداية السريان")
    expiry_date: Optional[date] = None
    risk_level: RiskLevel = "medium"
    change_note: str = ""
    actor: Optional[str] = Field(default=None, max_length=80)
    requirements: List[RequirementIn] = Field(default_factory=list)

    @field_validator("title", "service", "source_name")
    @classmethod
    def strip_required_text(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("الحقل المطلوب مينفعش يكون فاضي")
        return cleaned

    @field_validator("title")
    @classmethod
    def check_title_length(cls, v: str) -> str:
        if len(v.strip()) < 3:
            raise ValueError("عنوان القاعدة لازم يكون 3 حروف على الأقل")
        return v.strip()

    @field_validator("summary", "change_note")
    @classmethod
    def strip_optional_text(cls, v: str) -> str:
        return v.strip()

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            return ""
        if not cleaned.lower().startswith(("http://", "https://")):
            raise ValueError("رابط المصدر لازم يبدأ بـ http:// أو https://")
        host = (urlparse(cleaned).hostname or "").lower()
        if host in PLACEHOLDER_HOSTS or any(host.endswith("." + h) for h in PLACEHOLDER_HOSTS):
            raise ValueError("مينفعش تستخدم رابط أمثلة وهمي مثل example.edu — اكتب رابط جهة رسمية حقيقي.")
        return cleaned

    @model_validator(mode="after")
    def validate_dates(self) -> "VersionIn":
        if self.expiry_date and self.expiry_date < self.effective_date:
            raise ValueError("تاريخ الانتهاء لازم يكون بعد أو يساوي تاريخ السريان")
        return self


class RuleCreate(BaseModel):
    domain: DomainCode
    rule_id: Optional[str] = Field(
        default=None,
        description="اختياري. لو مش مبعوت، الـ API بيولّد رقم زي EDU-004",
        max_length=24,
    )
    version: VersionIn
    is_sample: bool = True
    actor: Optional[str] = Field(default=None, max_length=80)

    @field_validator("rule_id")
    @classmethod
    def validate_rule_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip().upper()
        if not cleaned:
            return None
        if not RULE_ID_PATTERN.match(cleaned):
            raise ValueError("رقم القاعدة لازم يحتوي على حروف إنجليزية وأرقام وشرطة فقط (مثل EDU-010)")
        return cleaned


class VersionCreate(VersionIn):
    """تعديل قاعدة = إصدار جديد بحالة (بانتظار المراجعة)."""


class DecisionIn(BaseModel):
    actor: str = Field(default="مراجع", max_length=80)
    note: str = ""

    @field_validator("actor")
    @classmethod
    def clean_actor(cls, v: str) -> str:
        return v.strip() or "مراجع"

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str) -> str:
        return v.strip()


class DependencyIn(BaseModel):
    dependent_rule_id: str
    prerequisite_rule_id: str
    note: str = ""
    actor: Optional[str] = Field(default=None, max_length=80)

    @field_validator("dependent_rule_id", "prerequisite_rule_id")
    @classmethod
    def clean_ids(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str) -> str:
        return v.strip()


class ApplicationDocumentIn(BaseModel):
    doc_key: str = Field(min_length=2, max_length=80)
    doc_label: str = Field(min_length=2, max_length=240)

    @field_validator("doc_key")
    @classmethod
    def normalize_doc_key(cls, v: str) -> str:
        cleaned = _normalize_key(v)
        if len(cleaned) < 2:
            raise ValueError("مفتاح المستند لازم يكون حرفين على الأقل")
        return cleaned

    @field_validator("doc_label")
    @classmethod
    def clean_doc_label(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("اسم المستند لازم يكون حرفين على الأقل")
        return cleaned


class ChecklistIn(BaseModel):
    domain: DomainCode
    service: str = Field(min_length=2, max_length=160)
    doc_key: str = Field(min_length=2, max_length=80)
    doc_label: str = Field(min_length=2, max_length=240)
    source_name: str = Field(min_length=2, max_length=240)
    source_date: date
    actor: Optional[str] = Field(default=None, max_length=80)

    @field_validator("doc_key")
    @classmethod
    def normalize_doc_key(cls, v: str) -> str:
        cleaned = _normalize_key(v)
        if len(cleaned) < 2:
            raise ValueError("مفتاح المستند لازم يكون حرفين على الأقل")
        return cleaned

    @field_validator("service", "doc_label", "source_name")
    @classmethod
    def clean_fields(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("الحقل المطلوب مينفعش يكون فاضي")
        return cleaned


class ApplicationCreate(BaseModel):
    applicant_name: str = Field(min_length=2, max_length=160)
    applicant_age: Optional[int] = Field(default=None, ge=0, le=150)
    rule_id: str
    reference: str = ""
    submitted_on: Optional[date] = None
    documents: List[ApplicationDocumentIn] = Field(default_factory=list)
    is_sample: bool = True
    actor: Optional[str] = Field(default=None, max_length=80)

    @field_validator("applicant_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("اسم مقدم الطلب لازم يكون حرفين على الأقل")
        return cleaned

    @field_validator("rule_id")
    @classmethod
    def clean_rule_id(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("reference")
    @classmethod
    def clean_reference(cls, v: str) -> str:
        return v.strip()


class SelfCheckIn(BaseModel):
    rule_id: str
    checked_doc_keys: List[str] = Field(default_factory=list)
    applicant_age: Optional[int] = Field(default=None, ge=0, le=150)

    @field_validator("rule_id")
    @classmethod
    def clean_rule_id(cls, v: str) -> str:
        return v.strip().upper()


class PinVerifyIn(BaseModel):
    pin: str = ""


class SourceUrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=600, description="رابط صفحة المصدر الرسمي الحقيقي")


class CareerMatchIn(BaseModel):
    qualifications_text: str = Field(default="", max_length=400, description="مؤهلك أو مهاراتك كنص حر")
    skills: List[str] = Field(default_factory=list, description="رموز المهارات المختارة مثل python, sql")
    education: str = Field(default="", max_length=60, description="كود المؤهل الدراسي")
    category: str = Field(default="", max_length=80, description="التخصص (اختياري)")
    entry_only: bool = Field(default=False, description="مناسب للمبتدئين وحديثي التخرج فقط")


# ---------------------------------------------------------------------------
# الإخراج
# ---------------------------------------------------------------------------


class RequirementOut(BaseModel):
    kind: str
    key: str
    label: str
    op: str
    value_num: Optional[float] = None
    value_text: Optional[str] = None


class VersionOut(BaseModel):
    id: int
    rule_id: str
    version_no: int
    title: str
    service: str
    summary: str = ""
    source_name: str
    source_url: str = ""
    source_date: date
    effective_date: date
    expiry_date: Optional[date] = None
    risk_level: str
    status: str
    change_note: str = ""
    created_at: datetime
    created_by: str
    decided_at: Optional[datetime] = None
    decided_by: Optional[str] = None
    decision_note: Optional[str] = None
    requirements: List[RequirementOut] = Field(default_factory=list)


class RuleSummary(BaseModel):
    id: str
    domain: str
    domain_label: str
    service: str
    title: str
    is_sample: bool
    current_version: Optional[VersionOut] = None
    pending_version: Optional[VersionOut] = None
    versions_count: int = 0
    status_label: str = ""
    effective_state: str = ""
    dependents_count: int = 0


class RuleDetail(RuleSummary):
    versions: List[VersionOut] = Field(default_factory=list)
    prerequisites: List[Dict] = Field(default_factory=list)
    dependents: List[Dict] = Field(default_factory=list)


class DiffField(BaseModel):
    field: str
    label: str
    old: Optional[str] = None
    new: Optional[str] = None


class DiffRequirement(BaseModel):
    kind: str
    key: str
    label: str
    old: Optional[str] = None
    new: Optional[str] = None


class DiffOut(BaseModel):
    rule_id: str
    from_version: int
    to_version: int
    from_version_id: int
    to_version_id: int
    fields: List[DiffField] = Field(default_factory=list)
    added: List[DiffRequirement] = Field(default_factory=list)
    removed: List[DiffRequirement] = Field(default_factory=list)
    changed: List[DiffRequirement] = Field(default_factory=list)
    summary: str = ""
    has_changes: bool = False


class AffectedRule(BaseModel):
    id: str
    title: str
    domain: str
    domain_label: str
    depth: int
    path: List[str] = Field(default_factory=list)


class AffectedApplication(BaseModel):
    id: str
    applicant_name: str
    rule_id: str
    rule_title: str


class ImpactOut(BaseModel):
    rule_id: str
    rule_title: str
    version_no: Optional[int] = None
    affected_rules: List[AffectedRule] = Field(default_factory=list)
    affected_applications: List[AffectedApplication] = Field(default_factory=list)
    note: str = ""


class Finding(BaseModel):
    id: str
    kind: str
    severity: str
    title: str
    explanation: str
    rule_ids: List[str] = Field(default_factory=list)
    domain: str
    domain_label: str
    service: str
    sources: List[str] = Field(default_factory=list)


class ApplicationCheckOut(BaseModel):
    application_id: str
    applicant_name: str
    applicant_age: Optional[int] = None
    rule_id: str
    rule_title: str
    rule_version: int
    source_name: str
    source_date: date
    documents_required: List[Dict] = Field(default_factory=list)
    documents_missing: List[Dict] = Field(default_factory=list)
    documents_forbidden: List[Dict] = Field(default_factory=list)
    documents_extra: List[Dict] = Field(default_factory=list)
    conditions: List[Dict] = Field(default_factory=list)
    status: str = ""
    status_label: str = ""
    note: str = ""


class AuditOut(BaseModel):
    id: int
    ts: datetime
    actor: str
    action: str
    action_label: str
    entity_type: str
    entity_id: str
    summary: str


class StatsOut(BaseModel):
    rules_total: int
    by_domain: List[Dict]
    pending_reviews: int
    conflicts: int
    gaps: int
    applications_total: int
    audit_events: int
    data_mode: str
    last_activity: Optional[datetime] = None


# ---------------------------------------------------------------------------
# منصة التوظيف والتأهيل الذكي (المستخدمون، الوظائف، التقديم، الاختبارات، الـ CV)
# ---------------------------------------------------------------------------

UserRole = Literal["job_seeker", "recruiter"]
WorkMode = Literal["onsite", "remote", "hybrid"]
JobType = Literal["full_time", "part_time", "internship", "free_training"]
JobAppStatus = Literal["submitted", "reviewed", "shortlisted", "accepted", "rejected"]


class UserProfileIn(BaseModel):
    profile_id: Optional[str] = Field(default=None, max_length=32)
    role: Literal["job_seeker", "recruiter", "admin"] = "job_seeker"
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=3, max_length=180)
    phone: str = Field(default="", max_length=40)
    city: str = Field(default="القاهرة", max_length=80)
    education_code: str = Field(default="cs_it", max_length=40)
    education_label: str = Field(default="", max_length=160)
    experience_level: str = Field(default="student", max_length=32)
    skills: List[str] = Field(default_factory=list)
    is_student: bool = False
    is_pwd: bool = False
    pwd_needs: str = Field(default="", max_length=240)
    company_name: str = Field(default="", max_length=160)
    headline: str = Field(default="", max_length=200)
    bio: str = Field(default="", max_length=1000)
    linkedin_url: str = Field(default="", max_length=300)
    github_url: str = Field(default="", max_length=300)
    portfolio_url: str = Field(default="", max_length=300)
    avatar_url: Optional[str] = Field(default=None, max_length=450000)


class AvatarUpdateIn(BaseModel):
    avatar_url: str = Field(default="", max_length=450000)


class JobPostingCreateIn(BaseModel):
    career_id: str = Field(default="frontend", max_length=48)
    title: str = Field(min_length=3, max_length=200)
    title_en: str = Field(default="", max_length=200)
    company_name: str = Field(min_length=2, max_length=160)
    company_sector: str = Field(default="التكنولوجيا والبرمجيات", max_length=160)
    company_url: str = Field(default="", max_length=360)
    description: str = Field(default="", max_length=1500)
    work_mode: WorkMode = "hybrid"
    job_type: JobType = "full_time"
    is_student_friendly: bool = False
    is_remote: bool = False
    is_pwd_friendly: bool = False
    pwd_support_note: str = Field(default="", max_length=260)
    is_free_training: bool = False
    city: str = Field(default="القاهرة", max_length=80)
    address: str = Field(default="القرية الذكية، الجيزة", max_length=240)
    lat: float = Field(default=30.0715)
    lng: float = Field(default=31.0170)
    salary_range: str = Field(default="", max_length=120)
    required_skills: List[str] = Field(default_factory=list)
    posted_by_profile_id: Optional[str] = Field(default=None, max_length=32)
    posted_by_name: str = Field(default="مسؤول توظيف", max_length=120)


class JobApplyIn(BaseModel):
    profile_id: Optional[str] = Field(default=None, max_length=32)
    applicant_name: str = Field(default="", max_length=160)
    applicant_email: str = Field(default="", max_length=180)
    applicant_phone: str = Field(default="", max_length=40)
    education: str = Field(default="", max_length=180)
    skills: List[str] = Field(default_factory=list)
    cert_codes: List[str] = Field(default_factory=list)
    is_student: bool = False
    is_pwd: bool = False
    note: str = Field(default="", max_length=1000)


class JobAppStatusIn(BaseModel):
    status: JobAppStatus
    recruiter_feedback: Optional[str] = Field(default=None, max_length=1000)
    interview_date: Optional[str] = Field(default=None, max_length=64)


class JobPostingUpdateIn(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=200)
    title_en: Optional[str] = Field(default=None, max_length=200)
    salary_range: Optional[str] = Field(default=None, max_length=120)
    work_mode: Optional[WorkMode] = None
    job_type: Optional[JobType] = None
    is_active: Optional[bool] = None
    description: Optional[str] = Field(default=None, max_length=1500)
    city: Optional[str] = Field(default=None, max_length=80)
    address: Optional[str] = Field(default=None, max_length=240)
    is_student_friendly: Optional[bool] = None
    is_remote: Optional[bool] = None
    is_pwd_friendly: Optional[bool] = None
    pwd_support_note: Optional[str] = Field(default=None, max_length=260)


class AuthRegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=4, max_length=180)
    password: str = Field(min_length=6, max_length=128)
    role: UserRole = "job_seeker"
    phone: str = Field(default="", max_length=40)
    city: str = Field(default="القاهرة", max_length=80)
    education_code: str = Field(default="cs_it", max_length=40)
    education_label: str = Field(default="", max_length=160)
    experience_level: str = Field(default="student", max_length=32)
    skills: List[str] = Field(default_factory=list)
    is_student: bool = False
    is_pwd: bool = False
    pwd_needs: str = Field(default="", max_length=240)
    company_name: str = Field(default="", max_length=160)
    headline: str = Field(default="", max_length=200)
    bio: str = Field(default="", max_length=1000)
    linkedin_url: str = Field(default="", max_length=300)
    github_url: str = Field(default="", max_length=300)
    portfolio_url: str = Field(default="", max_length=300)

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("يرجى إدخال بريد إلكتروني صحيح")
        return cleaned


class AuthLoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=180)
    password: str = Field(min_length=1, max_length=128)


class CourseProgressToggleIn(BaseModel):
    scope_id: str = Field(min_length=1, max_length=64)
    skill_key: str = Field(min_length=1, max_length=64)
    profile_id: Optional[str] = Field(default=None, max_length=32)


class ExamSubmitIn(BaseModel):
    candidate_name: str = Field(min_length=2, max_length=160)
    candidate_email: str = Field(default="", max_length=180)
    profile_id: Optional[str] = Field(default=None, max_length=32)
    job_id: Optional[str] = Field(default=None, max_length=32)
    job_title: Optional[str] = Field(default=None, max_length=200)
    answers: Dict[str, int] = Field(default_factory=dict, description="خريطة: رقم السؤال -> رقم الاختيار المختار (0..3)")
    verify_origin: Optional[str] = Field(default=None, max_length=240)


class CvGenerateIn(BaseModel):
    profile_id: Optional[str] = Field(default=None, max_length=32)
    career_id: str = Field(default="frontend", max_length=48)
    job_id: Optional[str] = Field(default=None, max_length=32)
    custom_job_title: str = Field(default="", max_length=200)
    language: Literal["en", "ar"] = "en"
    template: Literal["basic_ats", "executive", "harvard", "modern_split"] = "basic_ats"
    enhance_with_ai: bool = False
    full_name: str = Field(default="", max_length=160)
    email: str = Field(default="", max_length=180)
    phone: str = Field(default="", max_length=40)
    city: str = Field(default="القاهرة", max_length=80)
    education: str = Field(default="", max_length=180)
    education_institution: str = Field(default="", max_length=180)
    graduation_year: str = Field(default="", max_length=32)
    summary: str = Field(default="", max_length=1200)
    skills: List[str] = Field(default_factory=list)
    projects: List[str] = Field(default_factory=list)
    experience_items: List[str] = Field(default_factory=list)
    languages_spoken: List[str] = Field(default_factory=list)
    linkedin_url: str = Field(default="", max_length=300)
    github_url: str = Field(default="", max_length=300)
    portfolio_url: str = Field(default="", max_length=300)
    verify_origin: str = Field(default="", max_length=240)


# ---------------------------------------------------------------------------
# بوابة الشركات الموثّقة B2B، مسوغات التعيين، والأسئلة المخصصة (RULE BRIDGE 4.0)
# ---------------------------------------------------------------------------

OnboardingStatus = Literal["pending", "ready", "verified_by_hr"]


class CompanyProfileUpsertIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    sector: str = Field(default="", max_length=160)
    company_size: str = Field(default="50 - 200 موظف", max_length=64)
    city: str = Field(default="القاهرة", max_length=80)
    address: str = Field(default="", max_length=240)
    lat: float = Field(default=30.0444)
    lng: float = Field(default=31.2357)
    website: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=2000)
    pwd_policy: str = Field(default="", max_length=300)

    @field_validator("name")
    @classmethod
    def clean_company_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("اسم الشركة يجب أن يكون حرفين على الأقل")
        return cleaned


class OnboardingTaskUpdateIn(BaseModel):
    status: OnboardingStatus


class CustomJobQuestionIn(BaseModel):
    skill_label: str = Field(default="اختبار مخصص من الشركة", max_length=120)
    question: str = Field(min_length=5, max_length=1000)
    options: List[str] = Field(min_length=4, max_length=4, description="4 اختيارات نصية للسؤال")
    correct_idx: int = Field(default=0, ge=0, le=3)
    explanation: str = Field(default="", max_length=1000)

    @field_validator("question")
    @classmethod
    def clean_question(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 5:
            raise ValueError("نص السؤال يجب أن يكون 5 أحرف على الأقل")
        return cleaned

    @field_validator("options")
    @classmethod
    def clean_options(cls, v: List[str]) -> List[str]:
        cleaned = [item.strip() for item in v if item and item.strip()]
        if len(cleaned) != 4:
            raise ValueError("يجب إدخال 4 اختيارات نصية غير فارغة")
        return cleaned


# ---------------------------------------------------------------------------
# محرك الذكاء الاصطناعي الهجين والـ RAG الحي (RULE BRIDGE 4.1)
# ---------------------------------------------------------------------------

AIProviderCode = Literal["auto", "gemini", "openai_compat", "ollama", "builtin"]
AIAskMode = Literal["auto", "paperwork", "career", "jobs", "builtin"]
AIChatRole = Literal["user", "assistant"]


class AIChatTurnIn(BaseModel):
    role: AIChatRole
    content: str = Field(min_length=1, max_length=2500)

    @field_validator("content")
    @classmethod
    def clean_turn_content(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("محتوى الرسالة لا يمكن أن يكون فارغًا")
        return cleaned


class AIAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000, description="سؤال المستخدم بالعامية المصرية أو العربية")
    history: List[AIChatTurnIn] = Field(default_factory=list, description="سجل المحادثة السابق (اختياري)")
    mode: AIAskMode = Field(default="auto", description="نطاق التحليل: auto / paperwork / career / jobs / builtin")

    @field_validator("question")
    @classmethod
    def clean_question_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("يرجى كتابة سؤالك أولًا")
        return cleaned


class AIConfigUpdateIn(BaseModel):
    provider: Optional[AIProviderCode] = None
    gemini_api_key: Optional[str] = Field(default=None, max_length=1200)
    clear_gemini_key: bool = False
    gemini_model: Optional[str] = Field(default=None, max_length=80)
    use_google_search: Optional[bool] = None
    openai_base_url: Optional[str] = Field(default=None, max_length=300)
    openai_api_key: Optional[str] = Field(default=None, max_length=300)
    clear_openai_key: bool = False
    openai_model: Optional[str] = Field(default=None, max_length=120)
    ollama_url: Optional[str] = Field(default=None, max_length=200)
    ollama_model: Optional[str] = Field(default=None, max_length=120)


class AITestIn(BaseModel):
    provider: Optional[AIProviderCode] = None
    gemini_api_key: Optional[str] = Field(default=None, max_length=1200)
    gemini_model: Optional[str] = Field(default=None, max_length=80)
    openai_base_url: Optional[str] = Field(default=None, max_length=300)
    openai_api_key: Optional[str] = Field(default=None, max_length=300)
    openai_model: Optional[str] = Field(default=None, max_length=120)
    ollama_url: Optional[str] = Field(default=None, max_length=200)
    ollama_model: Optional[str] = Field(default=None, max_length=120)


# ---------------------------------------------------------------------------
# نظام الصلاحيات وإدارة المستخدمين (RULE BRIDGE 4.2 Admin RBAC)
# ---------------------------------------------------------------------------

AdminRoleChoice = Literal["job_seeker", "recruiter", "admin"]


class AdminUserUpdateIn(BaseModel):
    role: Optional[AdminRoleChoice] = None
    is_active: Optional[bool] = None
    new_password: Optional[str] = Field(default=None, min_length=6, max_length=128)


class AdminUserCreateIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=6, max_length=128)
    role: AdminRoleChoice = "job_seeker"
    phone: str = Field(default="", max_length=40)
    city: str = Field(default="القاهرة", max_length=80)
    company_name: str = Field(default="", max_length=160)

    @field_validator("email")
    @classmethod
    def clean_admin_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("يرجى إدخال بريد إلكتروني صحيح")
        return cleaned


class TeamMemberUpsertIn(BaseModel):
    slug: Optional[str] = Field(default=None, max_length=48)
    member_code: Optional[str] = Field(default=None, max_length=24)
    name_en: str = Field(min_length=2, max_length=120)
    name_ar: str = Field(min_length=2, max_length=120)
    title_en: str = Field(min_length=2, max_length=120)
    title_ar: str = Field(min_length=2, max_length=120)
    department: str = Field(default="Easy Way Development Team", max_length=140)
    project_role: str = Field(default="", max_length=1500)
    highlights: Optional[List[str]] = Field(default=None)
    skills: Optional[List[str]] = Field(default=None)
    photo_url: Optional[str] = Field(default=None)
    sort_order: int = Field(default=10, ge=1, le=999)
    is_active: bool = True


# ---------------------------------------------------------------------------
# RULE BRIDGE v5.0 — البحث الحي الموثّق، توليد الكورسات، واختبارات الـ AI الديناميكية
# ---------------------------------------------------------------------------


class LiveJobSearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    remote_only: bool = False
    include_external: bool = True


class AiCourseRoadmapIn(BaseModel):
    job_title: str = Field(min_length=2, max_length=200)
    required_skills: List[str] = Field(default_factory=list)
    level: Literal["beginner", "intermediate", "advanced"] = "beginner"
    fetch_live_youtube: bool = True


class AiExamGenerateIn(BaseModel):
    job_title: str = Field(min_length=2, max_length=200)
    company_name: str = Field(default="", max_length=160)
    required_skills: List[str] = Field(default_factory=list)
    course_modules: List[str] = Field(default_factory=list)
    num_questions: int = Field(default=6, ge=4, le=10)


class AiExamSubmitIn(BaseModel):
    candidate_name: str = Field(default="", max_length=160)
    candidate_email: str = Field(default="", max_length=180)
    profile_id: Optional[str] = Field(default=None, max_length=32)
    answers: Dict[str, int] = Field(default_factory=dict)
    verify_origin: Optional[str] = Field(default=None, max_length=240)


class NovaChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1200)
    history: List[AIChatTurnIn] = Field(default_factory=list)
    last_jobs: List[Dict[str, Any]] = Field(default_factory=list)
    active_exam_id: Optional[str] = Field(default=None, max_length=40)
    verify_origin: Optional[str] = Field(default=None, max_length=240)
    reasoning_mode: Literal["auto", "fast", "deep"] = "auto"

    @field_validator("message")
    @classmethod
    def clean_nova_message(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("يرجى قول أو كتابة رسالتك لنوفا أولاً")
        return cleaned


class NovaMemoryCreateIn(BaseModel):
    category: Literal["goal", "salary", "preference", "skill", "exam_note", "accessibility", "fact"] = "fact"
    memory_key: str = Field(default="", max_length=64)
    content: str = Field(min_length=4, max_length=280)


class NovaLiveSessionIn(BaseModel):
    voice_gender: Literal["male", "female"] = "male"
    last_jobs: List[Dict[str, Any]] = Field(default_factory=list)
    active_exam_id: Optional[str] = Field(default=None, max_length=40)


class NovaToolExecIn(BaseModel):
    tool_name: str = Field(min_length=2, max_length=64)
    arguments: Dict[str, Any] = Field(default_factory=dict)
    last_jobs: List[Dict[str, Any]] = Field(default_factory=list)
    active_exam_id: Optional[str] = Field(default=None, max_length=40)
    verify_origin: Optional[str] = Field(default=None, max_length=240)


class NovaTtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=900)
    voice_gender: Literal["male", "female"] = "male"
