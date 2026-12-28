"""
إعداد الاتصال بقاعدة البيانات.

الفكرة المهمة: كل الكود بيتكلم مع قاعدة البيانات من خلال SQLAlchemy فقط،
ومفيش أي مكان تاني في المشروع بيفتح ملف قاعدة البيانات مباشرة.

عشان كده لو حبينا نبدل SQLite بـ PostgreSQL بعدين، بنغيّر متغير البيئة
RULEBRIDGE_DATABASE_URL بس، ومش بنلمس أي كود في الـ API.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional, Tuple

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .models import Base

# مسار قاعدة البيانات الافتراضي: مجلد data محليًا، أو /tmp على Vercel في حال عدم ضبط Neon بعد
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path("/tmp/rulebridge_data") if os.environ.get("VERCEL") else (BASE_DIR / "data")

DEFAULT_SQLITE_URL = f"sqlite:///{(DATA_DIR / 'rulebridge.db').as_posix()}"


def normalize_database_url(raw_url: str) -> str:
    """
    يطبع رابط قاعدة البيانات ليعمل بسلاسة مع SQLite محليًا ومع Neon / Render PostgreSQL سحابيًا:
      - يزيل أي مسافات أو علامات اقتباس زائدة عند النسخ
      - يحوّل postgres:// أو postgresql:// إلى postgresql+psycopg:// (مشغّل psycopg v3)
    """
    cleaned = (raw_url or "").strip().strip('"').strip("'")
    if not cleaned:
        return DEFAULT_SQLITE_URL
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    return cleaned


# مثال للانتقال لـ PostgreSQL (مثل Neon.tech):
#   RULEBRIDGE_DATABASE_URL=postgresql://user:pass@ep-xxx.eu-central-1.aws.neon.tech/neondb?sslmode=require
DATABASE_URL = normalize_database_url(os.environ.get("RULEBRIDGE_DATABASE_URL", DEFAULT_SQLITE_URL))

if DATABASE_URL.startswith("sqlite"):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False}, future=True)
else:
    # إعدادات إنتاجية مستقرة مع قواعد PostgreSQL السحابية مثل Neon Pooler (PgBouncer):
    # تعطيل prepare_threshold في psycopg v3 يمنع خطأ DuplicatePreparedStatement مع Neon -pooler
    pg_connect_args = {"prepare_threshold": None} if DATABASE_URL.startswith("postgresql+psycopg://") else {}
    engine = create_engine(
        DATABASE_URL,
        connect_args=pg_connect_args,
        pool_pre_ping=True,
        pool_recycle=300,
        future=True,
    )


if DATABASE_URL.startswith("sqlite"):
    # SQLite مش بيطبّق المفاتيح الأجنبية تلقائيًا، ونفعّل WAL عشان يتحمل عدة مستخدمين معًا.
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _record):  # pragma: no cover
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


SQLITE_COLUMN_MIGRATIONS: List[Tuple[str, str, str]] = [
    ("user_profiles", "password_hash", "VARCHAR(128) NOT NULL DEFAULT ''"),
    ("user_profiles", "password_salt", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("user_profiles", "is_active", "BOOLEAN NOT NULL DEFAULT 1"),
    ("user_profiles", "last_login_at", "DATETIME"),
    ("user_profiles", "login_count", "INTEGER NOT NULL DEFAULT 0"),
    ("user_profiles", "avatar_url", "TEXT NOT NULL DEFAULT ''"),
    ("job_postings", "views_count", "INTEGER NOT NULL DEFAULT 0"),
    ("job_postings", "company_id", "VARCHAR(32)"),
    ("job_applications", "recruiter_feedback", "TEXT NOT NULL DEFAULT ''"),
    ("job_applications", "interview_date", "VARCHAR(64) NOT NULL DEFAULT ''"),
]

POSTGRES_COLUMN_MIGRATIONS: List[Tuple[str, str, str]] = [
    ("user_profiles", "password_hash", "VARCHAR(128) NOT NULL DEFAULT ''"),
    ("user_profiles", "password_salt", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("user_profiles", "is_active", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ("user_profiles", "last_login_at", "TIMESTAMP"),
    ("user_profiles", "login_count", "INTEGER NOT NULL DEFAULT 0"),
    ("user_profiles", "avatar_url", "TEXT NOT NULL DEFAULT ''"),
    ("job_postings", "views_count", "INTEGER NOT NULL DEFAULT 0"),
    ("job_postings", "company_id", "VARCHAR(32)"),
    ("job_applications", "recruiter_feedback", "TEXT NOT NULL DEFAULT ''"),
    ("job_applications", "interview_date", "VARCHAR(64) NOT NULL DEFAULT ''"),
]


def auto_migrate_postgres(target_engine: Optional[Engine] = None) -> List[str]:
    """ترحيل تلقائي آمن (Idempotent) لجداول PostgreSQL (مثل Neon) بإضافة أي أعمدة جديدة."""
    eng = target_engine or engine
    if eng.dialect.name != "postgresql":
        return []

    applied: List[str] = []
    with eng.begin() as conn:
        for table_name, col_name, col_def in POSTGRES_COLUMN_MIGRATIONS:
            conn.execute(
                text(f'ALTER TABLE "{table_name}" ADD COLUMN IF NOT EXISTS "{col_name}" {col_def}')
            )
            applied.append(f"{table_name}.{col_name}")
    return applied


def auto_migrate_sqlite(target_engine: Optional[Engine] = None) -> List[str]:
    """
    ترحيل تلقائي آمن (Idempotent) لقاعدة SQLite القائمة:
    يفحص الأعمدة الموجودة عبر PRAGMA table_info ويضيف أي عمود جديد بدون فقدان أي بيانات.
    """
    eng = target_engine or engine
    if eng.dialect.name != "sqlite":
        return []

    applied: List[str] = []
    with eng.begin() as conn:
        existing_tables = {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            ).fetchall()
        }
        table_cols_cache = {}
        for table_name, col_name, col_def in SQLITE_COLUMN_MIGRATIONS:
            if table_name not in existing_tables:
                continue
            if table_name not in table_cols_cache:
                info = conn.execute(text(f'PRAGMA table_info("{table_name}")')).fetchall()
                table_cols_cache[table_name] = {row[1] for row in info}
            if col_name not in table_cols_cache[table_name]:
                conn.execute(
                    text(f'ALTER TABLE "{table_name}" ADD COLUMN "{col_name}" {col_def}')
                )
                table_cols_cache[table_name].add(col_name)
                applied.append(f"{table_name}.{col_name}")
    return applied


def init_db() -> None:
    """إنشاء الجداول لو مش موجودة وترقية أعمدة SQLite وPostgreSQL (Neon) تلقائيًا."""
    Base.metadata.create_all(bind=engine)
    auto_migrate_sqlite(engine)
    auto_migrate_postgres(engine)


def get_db():
    """اعتماد FastAPI: بيدّي جلسة قاعدة بيانات لكل طلب ويقفلها بعده."""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
