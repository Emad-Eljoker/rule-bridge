"""تطبيق FastAPI: نقطة التشغيل الموحدة للـ API والواجهة (جاهز للتشغيل المحلي والنشر السحابي)."""

from __future__ import annotations

import html as _html
import os
import re as _re
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

try:
    from dotenv import load_dotenv as _load_dotenv
except ImportError:
    _load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent.parent
UI_DIR = BASE_DIR / "ui"

if _load_dotenv is not None and os.environ.get("RULEBRIDGE_DISABLE_DOTENV") != "1" and (BASE_DIR / ".env").exists():
    _load_dotenv(BASE_DIR / ".env", override=False)

from .db import SessionLocal, init_db
from .routes import router
from .services.auth_service import ensure_demo_accounts
from .services.enterprise import ensure_seeded_companies
from .services.jobs import ensure_seeded_jobs
from .services.rules import ensure_seeded_rules

DESCRIPTION = """
**RULE BRIDGE 4.1** أول منصة مصرية متكاملة تجمع محرك الذكاء الاصطناعي الهجين (Gemini Interactions + Deep Egyptian RAG)،
بوابة الشركات الموثّقة B2B، التوظيف والتأهيل المهني، مشغّل الكورسات داخل المنصة، اختبارات الشركات المخصصة بشهادات QR موثّقة،
التصنيف الآلي للمرشحين وتصدير Excel CSV، وجسر «مسوغات التعيين» ودليل 25+ خدمة وإجراء مصري رسمي.
"""


_BOOTSTRAP_LOCK = threading.Lock()
_BOOTSTRAPPED = False


def ensure_app_bootstrapped() -> None:
    """تهيئة آمنة مرة واحدة فقط للخادم (تعمل سواء في Uvicorn الدائم أو Vercel Serverless)."""
    global _BOOTSTRAPPED
    if _BOOTSTRAPPED:
        return
    with _BOOTSTRAP_LOCK:
        if _BOOTSTRAPPED:
            return
        init_db()
        with SessionLocal() as db:
            for fn in (
                (ensure_seeded_rules if (os.environ.get("RULEBRIDGE_AUTO_SEED") == "1" or os.environ.get("VERCEL")) else None),
                ensure_demo_accounts,
                ensure_seeded_jobs,
                ensure_seeded_companies,
            ):
                if fn is None:
                    continue
                try:
                    fn(db)
                except Exception:
                    db.rollback()
        _BOOTSTRAPPED = True


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """بننشئ الجداول ونرقّي SQLite ونحمّل الحسابات التجريبية والوظائف والشركات الموثّقة أول ما السيرفر يقوم."""
    ensure_app_bootstrapped()
    yield


app = FastAPI(
    title="RULE BRIDGE API",
    lifespan=lifespan,
    description=DESCRIPTION,
    version="4.1.0",
    contact={"name": "RULE BRIDGE"},
    openapi_tags=[
        {"name": "المساعد الذكي AI", "description": "محرك الذكاء الاصطناعي الهجين (Gemini Interactions v1 / OpenAI-compat / Ollama / Deep Egyptian RAG)"},
        {"name": "لوحة التحكم", "description": "لوحة تحكم تنفيذية ذكية حسب الدور والإشعارات الحية"},
        {"name": "بوابة الشركات B2B", "description": "ملفات الشركات الموثّقة، جسر مسوغات التعيين المصرية، الأسئلة المخصصة، ترتيب المرشحين، وتصدير Excel CSV"},
        {"name": "المصادقة والحساب", "description": "تسجيل الدخول، إنشاء الحسابات، الجلسات الموقّعة، وصلاحيات RBAC"},
        {"name": "الوظائف والتدريبات", "description": "الوظائف المتاحة، المفضلة، وظائف الطلاب، شغل أونلاين، ذوي الهمم، التدريبات المجانية، ولوحة مسؤول التوظيف"},
        {"name": "الكورسات والتعلم", "description": "تحليل خبرات الوظيفة وتشغيل أقوى كورسات يوتيوب مع حفظ التقدم في قاعدة البيانات"},
        {"name": "الاختبارات والشهادات", "description": "اختبارات فنية بناءً على متطلبات الوظيفة + أسئلة الشركات المخصصة + تقارير اجتياز موثّقة برمز QR حقيقي"},
        {"name": "الحساب والـ CV", "description": "تحديث البيانات وتوليد سيرة ذاتية احترافية ATS مخصصة لكل وظيفة"},
        {"name": "المسارات المهنية", "description": "اكتب أي وظيفة أو مؤهلاتك لمعرفة أنسب المسارات المهنية"},
        {"name": "دليل المستخدم", "description": "دليل الأوراق والخدمات الرسمية المصرية بالبحث الذكي بالعامية"},
        {"name": "المصادر الحية", "description": "التحقق الحي من البوابات الرسمية (.gov.eg)"},
        {"name": "عام", "description": "فحص السيرفر والبيانات الأساسية"},
    ],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _ensure_serverless_bootstrap(request: Request, call_next):
    if not _BOOTSTRAPPED and request.url.path.startswith("/api"):
        ensure_app_bootstrapped()
    return await call_next(request)

# أولًا: كل مسارات الـ API (/api/*) والتوثيق (/docs, /openapi.json)
app.include_router(router)


# رابط التحقق النظيف لرموز الـ QR (/verify/RB-CERT-...) -> يحوّل فورًا لشاشة الشهادة الموثّقة
@app.get("/verify/{cert_code}", include_in_schema=False)
def qr_verify_redirect(cert_code: str):
    safe_code = _re.sub(r"[^A-Za-z0-9_-]", "", (cert_code or "").strip().upper())[:32]
    target = f"/#/verify/{safe_code}" if safe_code else "/#/exams"
    escaped = _html.escape(target, quote=True)
    code_disp = _html.escape(safe_code or "RULE BRIDGE")
    return HTMLResponse(
        content=(
            "<!DOCTYPE html><html lang='ar' dir='rtl'><head>"
            "<meta charset='utf-8'/>"
            f"<title>تحقق رسمي من شهادة RULE BRIDGE — {code_disp}</title>"
            f"<meta http-equiv='refresh' content='0;url={escaped}'/>"
            "<style>body{font-family:system-ui,sans-serif;background:#0f172a;color:#fff;"
            "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;text-align:center}"
            "a{color:#7dd3fc;font-weight:700}</style></head><body>"
            f"<div><h2>جارٍ فتح شهادة التحقق الموثّقة ({code_disp})…</h2>"
            f"<p><a href='{escaped}'>اضغط هنا إذا لم يتم التحويل تلقائيًا</a></p></div>"
            f"<script>window.location.replace({target!r});</script>"
            "</body></html>"
        ),
        status_code=200,
    )


# ثانيًا: تقديم واجهة RULE BRIDGE Web/PWA مباشرة على نفس البورت لسهولة النشر السحابي (Render / Railway / Cloud Run / VPS)
if UI_DIR.exists():
    app.mount("/", StaticFiles(directory=str(UI_DIR), html=True), name="ui")
