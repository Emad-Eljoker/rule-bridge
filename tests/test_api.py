"""
اختبارات الـ API.

بتشتغل على قاعدة بيانات مؤقتة لوحدها، ومش بتلمس بيانات التشغيل.

    python -m pytest tests -q
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

# قاعدة بيانات اختبار منفصلة تمامًا
TEST_DB = BASE_DIR / "data" / "test_rulebridge.db"
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ["RULEBRIDGE_DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["RULEBRIDGE_ALLOW_RESET"] = "1"
os.environ["RULEBRIDGE_DISABLE_DOTENV"] = "1"
os.environ["RULEBRIDGE_REQUIRE_AUTH"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from api.app import app  # noqa: E402
from api.db import engine, init_db  # noqa: E402

init_db()
client = TestClient(app)


def version_payload(**overrides) -> dict:
    payload = {
        "title": "قاعدة اختبار",
        "service": "خدمة اختبار",
        "summary": "وصف",
        "source_name": "مصدر اختباري",
        "source_url": "",
        "source_date": "2026-01-01",
        "effective_date": "2026-02-01",
        "expiry_date": None,
        "risk_level": "medium",
        "change_note": "الإصدار الأول",
        "requirements": [
            {"kind": "document", "key": "national_id", "label": "بطاقة الرقم القومي", "op": "require"},
        ],
    }
    payload.update(overrides)
    return payload


@pytest.fixture(scope="session", autouse=True)
def clean_database():
    yield
    # مهم على ويندوز: نقفل اتصالات SQLAlchemy قبل مسح ملف SQLite
    engine.dispose()
    if TEST_DB.exists():
        TEST_DB.unlink()


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_meta_has_domains_and_safety_rules():
    data = client.get("/api/meta").json()
    assert len(data["domains"]) == 5
    assert len(data["safety_rules"]) == 6
    assert "dependency_deleted" in data["action_labels"]


def test_rule_without_source_is_rejected():
    payload = version_payload()
    payload["source_name"] = ""
    response = client.post("/api/rules", json={"domain": "education", "version": payload})
    assert response.status_code == 422

    # مصدر مكون من مسافات فقط لازم يترفض برضه
    payload["source_name"] = "   "
    response2 = client.post("/api/rules", json={"domain": "education", "version": payload})
    assert response2.status_code == 422


def test_validation_dates_and_urls():
    # تاريخ انتهاء قبل السريان
    bad_dates = version_payload(effective_date="2026-05-01", expiry_date="2026-04-01")
    assert client.post("/api/rules", json={"domain": "education", "version": bad_dates}).status_code == 422

    # رابط غير آمن (javascript:)
    bad_url = version_payload(source_url="javascript:alert(1)")
    assert client.post("/api/rules", json={"domain": "education", "version": bad_url}).status_code == 422

    # نطاق مستحيل في نفس الإصدار
    bad_range = version_payload(
        requirements=[
            {"kind": "condition", "key": "min_age", "label": "حد أدنى", "op": "min", "value_num": 30},
            {"kind": "condition", "key": "max_age", "label": "حد أقصى", "op": "max", "value_num": 18},
        ]
    )
    assert client.post("/api/rules", json={"domain": "education", "version": bad_range}).status_code == 422


def test_full_lifecycle_add_edit_approve_and_diff():
    # 1) إضافة قاعدة جديدة -> بانتظار المراجعة
    created = client.post("/api/rules", json={"domain": "government", "version": version_payload()}).json()
    rule_id = created["id"]
    assert created["current_version"] is None
    assert created["pending_version"]["version_no"] == 1

    # 2) مفيش إصدار ساري قبل الاعتماد
    pending = client.get("/api/reviews").json()
    assert any(item["version"]["rule_id"] == rule_id for item in pending)

    # 3) الاعتماد
    version_id = created["pending_version"]["id"]
    approved = client.post(f"/api/versions/{version_id}/approve", json={"actor": "مراجع", "note": "تمام"}).json()
    assert approved["current_version"]["version_no"] == 1

    # 4) تعديل = إصدار جديد بانتظار المراجعة، والقديم يفضل موجود
    payload = version_payload(
        change_note="إضافة شرط سن",
        requirements=[
            {"kind": "document", "key": "national_id", "label": "بطاقة الرقم القومي", "op": "require"},
            {"kind": "document", "key": "photo", "label": "صورة شخصية", "op": "require"},
            {"kind": "condition", "key": "age", "label": "السن لا يقل عن", "op": "min", "value_num": 18},
        ],
    )
    edited = client.post(f"/api/rules/{rule_id}/versions", json=payload).json()
    assert edited["current_version"]["version_no"] == 1
    assert edited["pending_version"]["version_no"] == 2
    assert len(edited["versions"]) == 2

    # 5) ممنوع إصدار تالت قبل ما اللي قبله يتحسم
    blocked = client.post(f"/api/rules/{rule_id}/versions", json=payload)
    assert blocked.status_code == 409

    # 6) المقارنة
    diff = client.get(f"/api/rules/{rule_id}/diff", params={"from_version": 1, "to_version": 2}).json()
    assert diff["has_changes"] is True
    assert [item["key"] for item in diff["added"]] == ["photo", "age"]

    # 7) الاعتماد بيخلي القديم في التاريخ
    client.post(f"/api/versions/{edited['pending_version']['id']}/approve", json={"actor": "مراجع", "note": ""})
    final = client.get(f"/api/rules/{rule_id}").json()
    assert final["current_version"]["version_no"] == 2
    assert [v["status"] for v in final["versions"]].count("superseded") == 1


def test_reject_requires_reason_and_keeps_original_title():
    created = client.post(
        "/api/rules",
        json={"domain": "health", "version": version_payload(title="العنوان الأصلي", service="الخدمة الأصلية")},
    ).json()
    rule_id = created["id"]
    client.post(f"/api/versions/{created['pending_version']['id']}/approve", json={"actor": "مراجع", "note": ""})

    # تعديل مقترح بعنوان مختلف — لازم ميغيرش العنوان في الرسم البياني قبل الاعتماد
    edited = client.post(
        f"/api/rules/{rule_id}/versions",
        json=version_payload(title="عنوان مقترح مرفوض", service="خدمة مقترحة", change_note="تغيير مرفوض"),
    ).json()
    rejected_id = edited["pending_version"]["id"]

    graph_before = client.get("/api/graph").json()
    node = next(n for n in graph_before["nodes"] if n["id"] == rule_id)
    assert node["title"] == "العنوان الأصلي"

    # الرفض بدون سبب مرفوض بـ 422
    no_reason = client.post(f"/api/versions/{rejected_id}/reject", json={"actor": "مراجع", "note": "   "})
    assert no_reason.status_code == 422

    # الرفض بسبب مكتوب
    client.post(f"/api/versions/{rejected_id}/reject", json={"actor": "مراجع", "note": "المصدر ضعيف"})

    final = client.get(f"/api/rules/{rule_id}").json()
    assert final["title"] == "العنوان الأصلي"
    assert final["service"] == "الخدمة الأصلية"
    assert final["current_version"]["version_no"] == 1
    assert final["pending_version"] is None
    assert any(v["status"] == "rejected" for v in final["versions"])


def test_impact_transitive_cycle_protection_and_dependency_delete():
    # A -> B -> C
    ids = []
    for name in ["قاعدة أ", "قاعدة ب", "قاعدة ج"]:
        created = client.post("/api/rules", json={"domain": "employment", "version": version_payload(title=name)}).json()
        client.post(f"/api/versions/{created['pending_version']['id']}/approve", json={"actor": "مراجع", "note": ""})
        ids.append(created["id"])

    a, b, c = ids
    dep1 = client.post("/api/dependencies", json={"dependent_rule_id": b, "prerequisite_rule_id": a, "note": "ربط 1"}).json()
    dep2 = client.post("/api/dependencies", json={"dependent_rule_id": c, "prerequisite_rule_id": b, "note": "ربط 2"}).json()

    # منع الحلقة الدائرية: A تعتمد على C
    cycle_resp = client.post("/api/dependencies", json={"dependent_rule_id": a, "prerequisite_rule_id": c, "note": ""})
    assert cycle_resp.status_code == 422

    impact = client.get(f"/api/rules/{a}/impact").json()
    affected = {item["id"]: item["depth"] for item in impact["affected_rules"]}
    assert affected[b] == 1
    assert affected[c] == 2

    # حذف علاقة B -> C
    del_resp = client.delete(f"/api/dependencies/{dep2['id']}")
    assert del_resp.status_code == 200
    impact_after = client.get(f"/api/rules/{a}/impact").json()
    assert [item["id"] for item in impact_after["affected_rules"]] == [b]
    assert dep1["id"] > 0


def test_conflict_and_gap_detection_and_checklist_crud():
    domain, service = "finance", "خدمة متعارضة"

    def make(rule_id, requirements):
        created = client.post(
            "/api/rules",
            json={
                "domain": domain,
                "rule_id": rule_id,
                "version": version_payload(service=service, requirements=requirements),
            },
        ).json()
        client.post(f"/api/versions/{created['pending_version']['id']}/approve", json={"actor": "مراجع", "note": ""})

    # قاعدة تبدأ بـ forbid ثم قاعدة بـ require للتأكد من صحة اتجاه الشرح + شرطين لنفس المفتاح age
    make(
        "FIN-900",
        [
            {"kind": "document", "key": "income_proof", "label": "إثبات دخل", "op": "forbid"},
            {"kind": "condition", "key": "min_age", "label": "الحد الأدنى للسن", "op": "min", "value_num": 18},
            {"kind": "condition", "key": "max_age", "label": "الحد الأقصى للسن", "op": "max", "value_num": 25},
        ],
    )
    make(
        "FIN-901",
        [
            {"kind": "document", "key": "income_proof", "label": "إثبات دخل", "op": "require"},
            {"kind": "condition", "key": "min_age", "label": "الحد الأدنى للسن", "op": "min", "value_num": 30},
        ],
    )

    conflicts = client.get("/api/conflicts").json()
    doc_conflict = next(
        item for item in conflicts
        if set(item["rule_ids"]) == {"FIN-900", "FIN-901"} and "إثبات دخل" in item["title"]
    )
    # FIN-901 هي التي تطلب، وFIN-900 هي التي تمنع
    assert "FIN-901 بيطلب المستند، وFIN-900 بيعتبره غير مطلوب" in doc_conflict["explanation"]

    # اكتشاف النطاق المستحيل رغم وجود min_age وmax_age معًا في FIN-900
    assert any(
        set(item["rule_ids"]) == {"FIN-900", "FIN-901"} and "نطاق مستحيل" in item["title"]
        for item in conflicts
    )

    # فجوة: مستند في القائمة الرسمية ومفيش قاعدة بتعرّفه
    cl = client.post(
        "/api/checklists",
        json={
            "domain": domain,
            "service": service,
            "doc_key": "utility_bill",
            "doc_label": "إيصال مرافق",
            "source_name": "قائمة تجريبية",
            "source_date": "2026-01-01",
        },
    )
    assert cl.status_code == 200
    cl_id = cl.json()["id"]

    # منع تكرار نفس المستند لنفس الخدمة
    dup = client.post(
        "/api/checklists",
        json={
            "domain": domain,
            "service": service,
            "doc_key": "utility_bill",
            "doc_label": "إيصال مرافق",
            "source_name": "قائمة تجريبية",
            "source_date": "2026-01-01",
        },
    )
    assert dup.status_code == 409

    gaps = client.get("/api/gaps").json()
    assert any(item["service"] == service and "إيصال مرافق" in item["title"] for item in gaps)

    # حذف المستند من القائمة يزيل الفجوة
    assert client.delete(f"/api/checklists/{cl_id}").status_code == 200
    gaps_after = client.get("/api/gaps").json()
    assert not any(item["service"] == service and "إيصال مرافق" in item["title"] for item in gaps_after)


def test_application_check_reports_missing_forbidden_and_non_age_conditions():
    created = client.post(
        "/api/rules",
        json={
            "domain": "education",
            "version": version_payload(
                requirements=[
                    {"kind": "document", "key": "national_id", "label": "بطاقة الرقم القومي", "op": "require"},
                    {"kind": "document", "key": "old_paper", "label": "ورقة ملغاة", "op": "forbid"},
                    {"kind": "condition", "key": "min_age", "label": "السن لا يقل عن", "op": "min", "value_num": 18},
                    {"kind": "condition", "key": "min_grade", "label": "الحد الأدنى للنسبة", "op": "min", "value_num": 85},
                ]
            ),
        },
    ).json()
    rule_id = created["id"]
    client.post(f"/api/versions/{created['pending_version']['id']}/approve", json={"actor": "مراجع", "note": ""})

    application = client.post(
        "/api/applications",
        json={
            "applicant_name": "طالب اختبار",
            "applicant_age": 20,
            "rule_id": rule_id,
            "documents": [{"doc_key": "old_paper", "doc_label": "ورقة ملغاة"}],
        },
    ).json()

    check = client.get(f"/api/applications/{application['id']}/check").json()
    assert check["status"] == "incomplete"
    assert [doc["key"] for doc in check["documents_missing"]] == ["national_id"]
    assert [doc["key"] for doc in check["documents_forbidden"]] == ["old_paper"]
    assert "أهلية" in check["note"]

    conds = {c["key"]: c for c in check["conditions"]}
    assert conds["min_age"]["status"] == "مستوفى"
    # النسبة المئوية (85%) لا تُقارن بالسن (20) بل تتحول لمراجعة بشرية
    assert conds["min_grade"]["status"] == "يحتاج مراجعة بشرية"
    assert "السن المسجل" not in conds["min_grade"]["detail"]


def test_stats_and_analysis_do_not_fail():
    """حماية من خطأ كان بيوقع /api/stats لما التحليل بيشتغل."""
    assert client.get("/api/stats").status_code == 200
    assert client.get("/api/analysis").status_code == 200


def test_audit_log_records_and_filters_actions():
    events = client.get("/api/audit").json()
    actions = {event["action"] for event in events}
    assert "rule_created" in actions
    assert "version_approved" in actions
    assert "dependency_deleted" in actions
    assert "checklist_created" in actions

    filtered = client.get("/api/audit", params={"action": "version_approved"}).json()
    assert filtered and all(e["action"] == "version_approved" for e in filtered)


def test_citizen_guide_flow_and_self_check():
    # قاعدة معتمدة + قاعدة تحت المراجعة فقط (لازم الدليل يخفي غير المعتمدة)
    approved_rule = client.post(
        "/api/rules",
        json={
            "domain": "government",
            "version": version_payload(
                title="استخراج شهادة سكن",
                service="شهادة سكن",
                requirements=[
                    {"kind": "document", "key": "national_id", "label": "بطاقة الرقم القومي", "op": "require"},
                    {"kind": "document", "key": "lease", "label": "عقد إيجار", "op": "require"},
                    {"kind": "condition", "key": "min_age", "label": "السن", "op": "min", "value_num": 18},
                ],
            ),
        },
    ).json()
    client.post(f"/api/versions/{approved_rule['pending_version']['id']}/approve", json={"actor": "مراجع", "note": ""})

    draft_only = client.post(
        "/api/rules",
        json={"domain": "government", "version": version_payload(title="مسودة غير معتمدة", service="مسودة")},
    ).json()

    domains = client.get("/api/guide/domains").json()
    assert len(domains) == 5

    services = client.get("/api/guide/services", params={"domain": "government"}).json()
    service_ids = {s["rule_id"] for s in services}
    assert approved_rule["id"] in service_ids
    assert draft_only["id"] not in service_ids

    # مسودة غير معتمدة ترجع 404 في دليل المستخدم
    assert client.get(f"/api/guide/services/{draft_only['id']}").status_code == 404

    detail = client.get(f"/api/guide/services/{approved_rule['id']}").json()
    assert len(detail["required_documents"]) == 2
    assert detail["conditions"][0]["is_age"] is True

    # فحص فوري: مستند واحد جاهز من اتنين
    check1 = client.post(
        "/api/guide/self-check",
        json={"rule_id": approved_rule["id"], "checked_doc_keys": ["national_id"], "applicant_age": 22},
    ).json()
    assert check1["ready_count"] == 1
    assert check1["missing_count"] == 1
    assert check1["progress_percent"] == 50
    assert check1["ready_to_apply"] is False

    # كل الأوراق جاهزة والسن مستوفى
    check2 = client.post(
        "/api/guide/self-check",
        json={"rule_id": approved_rule["id"], "checked_doc_keys": ["national_id", "lease"], "applicant_age": 22},
    ).json()
    assert check2["ready_to_apply"] is True
    assert check2["progress_percent"] == 100

    # الحزمة الأوفلاين للموبايل
    bundle = client.get("/api/guide/bundle").json()
    assert len(bundle["domains"]) == 5
    assert any(s["rule_id"] == approved_rule["id"] for s in bundle["services"])


def test_optional_admin_pin_protection(monkeypatch):
    monkeypatch.setenv("RULEBRIDGE_ADMIN_PIN", "9876")
    # التحقق من الرمز
    assert client.post("/api/auth/verify", json={"pin": "0000"}).json()["valid"] is False
    assert client.post("/api/auth/verify", json={"pin": "9876"}).json()["valid"] is True

    # إنشاء قاعدة بدون الرمز يرجع 401
    resp_unauth = client.post("/api/rules", json={"domain": "education", "version": version_payload()})
    assert resp_unauth.status_code == 401

    # دليل المستخدم يظل مفتوحًا للناس بدون رمز
    assert client.get("/api/guide/domains").status_code == 200

    # إنشاء قاعدة بالرمز الصحيح ينجح
    resp_ok = client.post(
        "/api/rules",
        headers={"X-Admin-Pin": "9876"},
        json={"domain": "education", "version": version_payload(title="قاعدة محمية")},
    )
    assert resp_ok.status_code == 200


def test_source_intelligence_blocks_placeholders_and_discovers_official_portals():
    # 1) منع الروابط الوهمية مثل example.edu عند إنشاء قاعدة
    bad_placeholder = version_payload(source_url="https://example.edu/scholarships/2027")
    assert client.post("/api/rules", json={"domain": "education", "version": bad_placeholder}).status_code == 422

    # 2) فحص رابط وهمي يظهر محظورًا بوضوح
    verify_bad = client.post("/api/sources/verify", json={"url": "https://example.edu/test"}).json()
    assert verify_bad["trust_level"] == "placeholder_blocked"
    assert verify_bad["reachable"] is False

    # 3) حماية SSRF ضد الشبكة المحلية
    ssrf = client.post("/api/sources/verify", json={"url": "http://127.0.0.1:8000/api/health"})
    assert ssrf.status_code == 422

    # 4) اكتشاف البوابات الرسمية المصرية لخدمة حقيقية
    portals = client.get("/api/sources/portals", params={"domain": "government"}).json()
    assert any(p["host"] == "digital.gov.eg" for p in portals)

    disc = client.get("/api/sources/discover", params={"q": "بطاقة الرقم القومي"}).json()
    hosts = [p["host"] for p in disc["official_portals"]]
    assert "digital.gov.eg" in hosts or "moi.gov.eg" in hosts


def test_smart_source_extractor_parses_real_arabic_requirements(monkeypatch):
    import httpx
    from api.services import sources as sources_svc

    fake_html = """
    <html lang="ar">
      <head>
        <title>بوابة مصر الرقمية — تجديد بطاقة الرقم القومي</title>
        <meta name="description" content="شروط ومستندات تجديد بطاقة الرقم القومي للمواطنين في مصر." />
      </head>
      <body>
        <h1>المستندات المطلوبة</h1>
        <p>يشترط ألا يقل السن عن 16 سنة وتقديم بطاقة الرقم القومي السارية مع إيصال مرافق حديث وعقد إيجار موثق.</p>
      </body>
    </html>
    """
    fake_resp = httpx.Response(
        200,
        text=fake_html,
        request=httpx.Request("GET", "https://digital.gov.eg/categories/civil-status"),
    )
    monkeypatch.setattr(sources_svc, "_fetch_live_html", lambda url, timeout=12.0: (fake_resp, True, ""))
    monkeypatch.setattr(sources_svc, "_assert_safe_public_url", lambda url: url)

    res = client.post(
        "/api/sources/extract",
        json={"url": "https://digital.gov.eg/categories/civil-status"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["is_official"] is True
    assert data["detected_domain"] == "government"
    keys = {r["key"] for r in data["suggested_version"]["requirements"]}
    assert "national_id" in keys
    assert "utility_receipt" in keys
    assert "lease_contract" in keys
    assert "min_age" in keys
    assert len(data["evidence"]) >= 4


def test_smart_egyptian_colloquial_search_understands_unregistered_services():
    # 1) "ورق الجيش" — خدمة غير مسجلة في الـ DB لكن النظام يفهمها فورًا ويجلب أوراق التجنيد وبوابة tagned.mod.gov.eg
    res = client.get("/api/guide/smart-search", params={"q": "ورق الجيش"})
    assert res.status_code == 200
    data = res.json()
    assert data["understood"] is True
    assert data["smart_guide"] is not None
    assert "التجنيد" in data["smart_guide"]["title"]
    assert data["smart_guide"]["source_url"] == "https://tagned.mod.gov.eg"
    assert len(data["smart_guide"]["required_documents"]) >= 6
    assert any(p["host"] == "tagned.mod.gov.eg" for p in data["official_portals"])

    # 2) "فيش وتشبيه"
    res2 = client.get("/api/guide/smart-search", params={"q": "عايز اعمل فيش وتشبيه"}).json()
    assert res2["understood"] is True
    assert res2["smart_guide"] is not None
    assert "الجنائية" in res2["smart_guide"]["title"]

    # 3) "رخصة سواقة"
    res3 = client.get("/api/guide/smart-search", params={"q": "رخصة سواقة"}).json()
    assert res3["understood"] is True
    assert res3["smart_guide"] is not None
    assert "قيادة" in res3["smart_guide"]["title"]

    # 4) "باسبور" (عامية مصرية -> تطابق جواز السفر لو مسجل)
    passport_rule = client.post(
        "/api/rules",
        json={"domain": "government", "version": version_payload(title="تجديد جواز السفر", service="تجديد جواز السفر")},
    ).json()
    client.post(f"/api/versions/{passport_rule['pending_version']['id']}/approve", json={"actor": "مراجع", "note": ""})
    res4 = client.get("/api/guide/smart-search", params={"q": "باسبور"}).json()
    assert any(s["rule_id"] == passport_rule["id"] for s in res4["services"])


def test_career_roadmap_understands_typos_and_returns_languages_and_companies():
    # 1) خطأ إملائي شائع "Full stak" -> يفهم Full Stack Developer مباشرة من البحث الموحد
    smart = client.get("/api/guide/smart-search", params={"q": "Full stak"}).json()
    assert smart["understood"] is True
    cg = smart["career_guide"]
    assert cg is not None
    assert cg["id"] == "full_stack"
    assert len(cg["languages"]) >= 4
    assert len(cg["roadmap"]) >= 4
    assert len(cg["companies"]) >= 5
    assert any("wuzzuf.net" in jb["url"] for jb in cg["job_boards"])

    # 2) بحث بالعربي عن "فلاتر" و"أمن سيبراني"
    fl = client.get("/api/careers/search", params={"q": "فلاتر"}).json()
    assert fl["found"] is True
    assert fl["career"]["id"] == "mobile_flutter"

    sec = client.get("/api/careers/search", params={"q": "أمن سيبراني"}).json()
    assert sec["found"] is True
    assert sec["career"]["id"] == "cybersecurity"

    # 3) قائمة كل المسارات + حزمة الموبايل تحتوي careers
    all_careers = client.get("/api/careers").json()
    assert len(all_careers) >= 12
    bundle = client.get("/api/guide/bundle").json()
    assert len(bundle["careers"]) >= 12
    assert len(bundle["careers_meta"]["education_options"]) >= 6
    assert len(bundle["careers_meta"]["quick_skills"]) >= 12


def test_career_qualification_matching_and_semantic_icons():
    # 1) خيارات المؤهلات والمهارات والتصنيفات
    meta = client.get("/api/careers/meta").json()
    assert len(meta["categories"]) >= 4
    assert len(meta["education_options"]) >= 6
    assert len(meta["quick_skills"]) >= 12

    # 2) البحث بالمؤهلات والمهارات (POST): خريج تجارة ويعرف Excel و SQL -> محلل بيانات في المقدمة
    res = client.post(
        "/api/careers/match",
        json={"qualifications_text": "خريج تجارة واعرف excel و sql"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["count"] >= 1
    assert any("تجارة" in e for e in data["detected_education"])
    assert "SQL" in data["detected_skills"]
    top = data["matches"][0]
    assert top["id"] == "data_analyst"
    assert top["match_percent"] >= 75
    assert "SQL" in top["matched_skills"]
    assert len(top["matched_reasons"]) >= 1

    # 3) البحث بالمؤهل + أزرار المهارات (GET)
    res2 = client.get(
        "/api/careers/match",
        params={"education": "cs_it", "skills": "html_css,javascript", "entry_only": "true"},
    )
    assert res2.status_code == 200
    data2 = res2.json()
    top_ids = [m["id"] for m in data2["matches"][:3]]
    assert "frontend" in top_ids or "full_stack" in top_ids
    assert all(m["entry_friendly"] for m in data2["matches"])

    # 4) البحث الموحد الذكي يفهم المؤهلات والمهارات بدون ما يخرب خدمات الحكومة/التعليم
    smart_qual = client.get("/api/guide/smart-search", params={"q": "خريج تجارة واعرف excel و sql"}).json()
    assert smart_qual["understood"] is True
    assert smart_qual["career_guide"]["id"] == "data_analyst"
    assert len(smart_qual["career_matches"]) >= 1

    smart_army = client.get("/api/guide/smart-search", params={"q": "ورق الجيش"}).json()
    assert smart_army["career_guide"] is None
    assert smart_army["smart_guide"] is not None

    # 5) التأكد من عدم وجود أي إيموجي في أيقونات المجالات والوظائف (أسماء أيقونات نظيفة فقط)
    domains = client.get("/api/guide/domains").json()
    careers = client.get("/api/careers").json()
    for d in domains:
        assert d["icon"].isascii() and len(d["icon"]) >= 3
    for c in careers:
        assert c["icon"].isascii() and len(c["icon"]) >= 3


def test_platform_v2_jobs_courses_exams_qr_profiles_and_cv():
    # 1) البحث الفوري عن وظائف Frontend -> يطلع الوظائف المتاحة بالمنصات واللوكيشن
    jobs_res = client.get("/api/jobs", params={"q": "Frontend dev"})
    assert jobs_res.status_code == 200
    jdata = jobs_res.json()
    assert jdata["count"] >= 2
    first_job = jdata["jobs"][0]
    assert first_job["career_id"] == "frontend"
    # لا نعرض روابط بحث عشوائية لمنصات خارجية (Wuzzuf/LinkedIn/Forasna/Bayt) — فقط البوابة الرسمية الموثّقة
    assert len(first_job["platforms"]) >= 1
    assert all(p["id"] == "company" for p in first_job["platforms"])
    assert not any("wuzzuf.net/search" in p["url"] for p in first_job["platforms"])
    assert "openstreetmap.org" in first_job["map_embed_url"]
    assert "google.com/maps" in first_job["google_maps_url"]

    # 2) فلاتر الطلاب + أونلاين + ذوي الهمم + التدريبات المجانية
    students = client.get("/api/jobs", params={"student_only": "true"}).json()
    assert students["count"] >= 5 and all(j["is_student_friendly"] for j in students["jobs"])

    remote = client.get("/api/jobs", params={"remote_only": "true"}).json()
    assert remote["count"] >= 5 and all(j["is_remote"] or j["work_mode"] == "remote" for j in remote["jobs"])

    pwd = client.get("/api/jobs", params={"pwd_only": "true"}).json()
    assert pwd["count"] >= 5 and all(j["is_pwd_friendly"] for j in pwd["jobs"])

    trainings = client.get("/api/trainings").json()
    assert trainings["count"] >= 5 and all(j["is_free_training"] for j in trainings["jobs"])

    # 3) تفاصيل الوظيفة تشمل خارطة التعلم + الكورسات المدمجة على المنصة
    detail = client.get(f"/api/jobs/{first_job['id']}").json()
    rm = detail["learning_roadmap"]
    assert rm is not None and len(rm["skill_modules"]) >= 3
    first_skill = rm["skill_modules"][0]
    assert len(first_skill["courses"]) >= 1
    assert "youtube.com/embed/" in first_skill["courses"][0]["embed_url"]

    # 4) تسجيل حساب مستخدم (باحث عن عمل) + حفظه في قاعدة البيانات
    prof = client.post(
        "/api/profiles",
        json={
            "role": "job_seeker",
            "full_name": "أحمد محمد علي",
            "email": "ahmed.dev@test.eg",
            "phone": "01001234567",
            "city": "القاهرة",
            "education_code": "cs_it",
            "experience_level": "student",
            "skills": ["html_css", "javascript", "react"],
            "is_student": True,
            "is_pwd": False,
        },
    )
    assert prof.status_code == 200
    pdata = prof.json()
    assert pdata["id"].startswith("USR-")
    assert pdata["role"] == "job_seeker"

    # 5) إجراء اختبار فني على المنصة + إصدار تقرير الاجتياز + رمز QR حقيقي والتحقق منه
    exam = client.get("/api/exams/frontend", params={"job_id": first_job["id"]}).json()
    assert exam["questions_count"] >= 5
    # الإجابة على كل الأسئلة بالإجابات الصحيحة من بنك الأسئلة للتأكد من الاجتياز
    from api.services.exams import _questions_for_career

    answers = {q["id"]: q["correct"] for q in _questions_for_career("frontend")}
    cert = client.post(
        "/api/exams/frontend/submit",
        json={
            "candidate_name": pdata["full_name"],
            "candidate_email": pdata["email"],
            "profile_id": pdata["id"],
            "job_id": first_job["id"],
            "job_title": first_job["title"],
            "answers": answers,
            "verify_origin": "http://127.0.0.1:8501",
        },
    ).json()
    assert cert["passed"] is True
    assert cert["percentage"] == 100
    assert cert["cert_code"].startswith("RB-CERT-")
    assert "<svg" in cert["qr_svg"]
    assert len(cert["qr_matrix"]) >= 21
    assert f"#/verify/{cert['cert_code']}" in cert["verify_url"]

    # التحقق العام من الشهادة بكود الـ QR
    verified = client.get(f"/api/certificates/{cert['cert_code']}").json()
    assert verified["verified"] is True
    assert verified["candidate_name"] == "أحمد محمد علي"
    assert verified["passed"] is True

    # 6) توليد CV ذكي مخصص للوظيفة مع إرفاق شهادة الـ QR تلقائيًا
    cv_res = client.post(
        "/api/cv/generate",
        json={"profile_id": pdata["id"], "career_id": "frontend", "job_id": first_job["id"]},
    ).json()
    assert cv_res["ats_score"] >= 70
    assert cv_res["cv"]["full_name"] == "أحمد محمد علي"
    assert any(c["cert_code"] == cert["cert_code"] for c in cv_res["cv"]["verified_certificates"])

    # 7) مسؤول التوظيف ينشر وظيفة جديدة + المتقدم يقدم بضغطة واحدة + مسؤول التوظيف يقبل الطلب
    posted = client.post(
        "/api/jobs",
        json={
            "career_id": "frontend",
            "title": "Frontend Intern (React) — أونلاين",
            "company_name": "شركة النيل للتقنية",
            "work_mode": "remote",
            "job_type": "internship",
            "is_student_friendly": True,
            "is_remote": True,
            "is_pwd_friendly": True,
            "pwd_support_note": "عمل أونلاين مرن بالكامل",
            "city": "الإسكندرية",
            "address": "سموحة، الإسكندرية",
            "lat": 31.2156,
            "lng": 29.9553,
            "required_skills": ["HTML & CSS", "JavaScript", "React"],
            "posted_by_name": "سارة — HR",
        },
    )
    assert posted.status_code == 200
    new_job = posted.json()
    assert new_job["id"].startswith("JOB-R")

    applied = client.post(
        f"/api/jobs/{new_job['id']}/apply",
        json={"profile_id": pdata["id"], "note": "جاهز للمقابلة فورًا"},
    )
    assert applied.status_code == 200
    app_data = applied.json()
    assert app_data["applicant_name"] == "أحمد محمد علي"
    assert cert["cert_code"] in app_data["cert_codes"]

    updated = client.patch(f"/api/job-applications/{app_data['id']}/status", json={"status": "shortlisted"})
    assert updated.status_code == 200
    assert updated.json()["status"] == "shortlisted"


# ---------------------------------------------------------------------------
# اختبارات RULE BRIDGE 3.0 MVP (المصادقة، RBAC، لوحة التحكم، المفضلة، التقدم، الترحيل)
# ---------------------------------------------------------------------------


def test_v3_auth_register_login_me_logout_and_rbac():
    # 1) تسجيل الدخول بالحسابات التجريبية (باحث عن عمل + مسؤول توظيف)
    bad_login = client.post("/api/auth/login", json={"email": "seeker@rulebridge.eg", "password": "WrongPassword"})
    assert bad_login.status_code == 401

    seeker_login = client.post("/api/auth/login", json={"email": "seeker@rulebridge.eg", "password": "Seeker@123"})
    assert seeker_login.status_code == 200
    s_data = seeker_login.json()
    assert s_data["token"] and s_data["user"]["role"] == "job_seeker"
    assert "password_hash" not in s_data["user"]
    assert "password_salt" not in s_data["user"]

    hr_login = client.post("/api/auth/login", json={"email": "hr@paymob-demo.eg", "password": "Recruiter@123"})
    assert hr_login.status_code == 200
    hr_data = hr_login.json()
    assert hr_data["token"] and hr_data["user"]["role"] == "recruiter"
    assert hr_data["user"]["company_name"] == "Paymob Egypt"

    # 2) تسجيل حساب جديد حقيقي + منع التكرار 409 + /api/auth/me
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "مريم خالد إبراهيم",
            "email": "mariam.v3@test.eg",
            "password": "StrongPass@123",
            "role": "job_seeker",
            "phone": "01112223334",
            "city": "الإسكندرية",
            "education_code": "commerce_business",
            "experience_level": "fresh",
            "skills": ["accounting", "excel_bi"],
            "is_student": False,
            "is_pwd": False,
        },
    )
    assert reg.status_code == 200
    rdata = reg.json()
    m_token = rdata["token"]
    assert rdata["user"]["email"] == "mariam.v3@test.eg"
    assert rdata["user"]["unread_notifications"] >= 1

    dup_reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "مريم مكرر",
            "email": "mariam.v3@test.eg",
            "password": "StrongPass@123",
            "role": "job_seeker",
        },
    )
    assert dup_reg.status_code == 409

    me_ok = client.get("/api/auth/me", headers={"Authorization": f"Bearer {m_token}"})
    assert me_ok.status_code == 200
    assert me_ok.json()["email"] == "mariam.v3@test.eg"
    assert client.get("/api/auth/me").status_code == 401

    # 3) حماية RBAC: باحث العمل المسجّل يُرفض بـ 403 لو حاول نشر أو تعديل أو حذف وظيفة
    seeker_hdrs = {"Authorization": f"Bearer {m_token}"}
    assert (
        client.post(
            "/api/jobs",
            headers=seeker_hdrs,
            json={"title": "وظيفة غير مصرح بها", "company_name": "شركة"},
        ).status_code
        == 403
    )
    assert client.patch("/api/jobs/JOB-101", headers=seeker_hdrs, json={"salary_range": "99999"}).status_code == 403
    assert client.delete("/api/jobs/JOB-101", headers=seeker_hdrs).status_code == 403

    # 4) تسجيل الخروج يلغي التوكن فورًا
    assert client.post("/api/auth/logout", headers=seeker_hdrs).status_code == 200
    assert client.get("/api/auth/me", headers=seeker_hdrs).status_code == 401


def test_v3_non_tech_careers_jobs_and_zero_dead_end_search():
    careers = client.get("/api/careers").json()
    career_ids = {c["id"] for c in careers}
    assert len(careers) == 16
    assert {"accounting_finance", "graphic_design", "hr_specialist", "customer_success"}.issubset(career_ids)
    for c in careers:
        assert c["icon"].isascii() and len(c["icon"]) >= 3

    all_jobs = client.get("/api/jobs").json()
    assert all_jobs["counts"]["all"] >= 26

    # بحث عن الوظائف غير التقنية (محاسب، مصمم جرافيك، موارد بشرية، دعم عملاء)
    for q_term, expected_career in [
        ("محاسب", "accounting_finance"),
        ("مصمم جرافيك", "graphic_design"),
        ("موارد بشرية", "hr_specialist"),
        ("دعم عملاء", "customer_success"),
    ]:
        res = client.get("/api/jobs", params={"q": q_term}).json()
        assert res["count"] >= 1, f"Expected jobs for {q_term}"
        assert any(j["career_id"] == expected_career for j in res["jobs"])
        rm = client.get(f"/api/courses/roadmap/{expected_career}").json()
        assert len(rm["skill_modules"]) >= 2
        assert "youtube.com/embed/" in rm["skill_modules"][0]["courses"][0]["embed_url"]
        ex = client.get(f"/api/exams/{expected_career}").json()
        assert ex["questions_count"] >= 5

    # الصدق التام عند عدم توفر مسمى معين: «غير متاح الآن» + 0 كروت منصات عشوائية + 3 بدائل قريبة
    dyn_res = client.get("/api/jobs", params={"q": "مهندس طاقة نووية"}).json()
    dyn = dyn_res["dynamic_opportunity"]
    assert dyn is not None
    assert dyn["title"] == "مهندس طاقة نووية"
    assert dyn["available_now"] is False
    assert dyn["status_label"] == "غير متاح الآن"
    assert dyn["platforms"] == []
    assert len(dyn["alternatives"]) == 3


def test_v3_bookmarks_views_duplicate_apply_and_recruiter_pipeline_notifications():
    # دخول مسؤولة التوظيف وباحث العمل
    hr_token = client.post("/api/auth/login", json={"email": "hr@paymob-demo.eg", "password": "Recruiter@123"}).json()["token"]
    hr_hdrs = {"Authorization": f"Bearer {hr_token}"}

    seeker_reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "يوسف علاء الدين",
            "email": "youssef.v3@test.eg",
            "password": "UserPass@123",
            "role": "job_seeker",
            "phone": "01055556666",
            "city": "الجيزة",
            "education_code": "cs_it",
            "skills": ["html_css", "javascript", "react"],
            "is_student": True,
        },
    ).json()
    sk_token = seeker_reg["token"]
    sk_hdrs = {"Authorization": f"Bearer {sk_token}"}

    # 1) مسؤول التوظيف ينشر وظيفة جديدة ثم يعدّلها
    created_job = client.post(
        "/api/jobs",
        headers=hr_hdrs,
        json={
            "career_id": "frontend",
            "title": "مطور React مبتدئ — Paymob V3",
            "company_name": "Paymob Egypt",
            "work_mode": "remote",
            "job_type": "full_time",
            "is_student_friendly": True,
            "is_pwd_friendly": True,
            "city": "القاهرة الجديدة",
            "salary_range": "15,000 - 20,000 ج.م",
        },
    )
    assert created_job.status_code == 200
    job_id = created_job.json()["id"]
    assert created_job.json()["posted_by_profile_id"] == "USR-DEMO-HR"

    patched = client.patch(
        f"/api/jobs/{job_id}",
        headers=hr_hdrs,
        json={"salary_range": "17,000 - 23,000 ج.م", "description": "تحديث الوصف والمرتب"},
    )
    assert patched.status_code == 200
    assert patched.json()["salary_range"] == "17,000 - 23,000 ج.م"

    # 2) عداد المشاهدات الحقيقي + حفظ المفضلة (Bookmarks)
    detail1 = client.get(f"/api/jobs/{job_id}", headers=sk_hdrs).json()
    detail2 = client.get(f"/api/jobs/{job_id}", headers=sk_hdrs).json()
    assert detail2["views_count"] == detail1["views_count"] + 1
    assert detail2["is_saved"] is False
    assert detail2["already_applied"] is False

    bm_on = client.post(f"/api/saved-jobs/{job_id}", headers=sk_hdrs).json()
    assert bm_on["saved"] is True
    saved_list = client.get("/api/saved-jobs", headers=sk_hdrs).json()
    assert saved_list["count"] >= 1 and any(j["id"] == job_id for j in saved_list["jobs"])

    detail_saved = client.get(f"/api/jobs/{job_id}", headers=sk_hdrs).json()
    assert detail_saved["is_saved"] is True

    bm_off = client.post(f"/api/saved-jobs/{job_id}", headers=sk_hdrs).json()
    assert bm_off["saved"] is False

    # 3) التقديم السريع + منع التكرار 409 + إشعار لمسؤول التوظيف
    app_ok = client.post(f"/api/jobs/{job_id}/apply", headers=sk_hdrs, json={"note": "متحمس جدًا للانضمام"})
    assert app_ok.status_code == 200
    app_id = app_ok.json()["id"]
    assert app_ok.json()["applicant_name"] == "يوسف علاء الدين"

    app_dup = client.post(f"/api/jobs/{job_id}/apply", headers=sk_hdrs, json={"note": "محاولة مكررة"})
    assert app_dup.status_code == 409

    detail_applied = client.get(f"/api/jobs/{job_id}", headers=sk_hdrs).json()
    assert detail_applied["already_applied"] is True

    hr_notifs = client.get("/api/notifications", headers=hr_hdrs).json()
    assert hr_notifs["unread_count"] >= 1
    assert any("متقدم جديد" in n["title"] for n in hr_notifs["notifications"])

    # 4) مسؤول التوظيف يحدّث الحالة + موعد المقابلة + رسالة تقييم -> إشعار فوري للمتقدم
    upd = client.patch(
        f"/api/job-applications/{app_id}/status",
        headers=hr_hdrs,
        json={
            "status": "shortlisted",
            "interview_date": "2026-05-15 11:00 AM (Online Zoom)",
            "recruiter_feedback": "ملف ممتاز جدًا — يسعدنا تحديد مقابلة فنية معك.",
        },
    )
    assert upd.status_code == 200
    udata = upd.json()
    assert udata["status"] == "shortlisted"
    assert "Zoom" in udata["interview_date"]
    assert "ممتاز" in udata["recruiter_feedback"]

    # باحث العمل لا يستطيع تغيير حالة طلبه بنفسه (403)
    assert (
        client.patch(f"/api/job-applications/{app_id}/status", headers=sk_hdrs, json={"status": "accepted"}).status_code
        == 403
    )

    sk_notifs = client.get("/api/notifications", headers=sk_hdrs).json()
    assert sk_notifs["unread_count"] >= 1
    assert any("تم تحديث حالة طلبك" in n["title"] and "Zoom" in n["body"] for n in sk_notifs["notifications"])

    read_all = client.post("/api/notifications/read-all", headers=sk_hdrs).json()
    assert read_all["unread_count"] == 0
    assert client.get("/api/notifications", headers=sk_hdrs).json()["unread_count"] == 0

    # 5) إغلاق الوظيفة ثم إعادة فتحها
    closed = client.delete(f"/api/jobs/{job_id}", headers=hr_hdrs)
    assert closed.status_code == 200
    assert closed.json()["is_active"] is False
    public_ids = {j["id"] for j in client.get("/api/jobs").json()["jobs"]}
    assert job_id not in public_ids

    reopened = client.patch(f"/api/jobs/{job_id}", headers=hr_hdrs, json={"is_active": True})
    assert reopened.status_code == 200 and reopened.json()["is_active"] is True


def test_v3_course_progress_db_persistence_and_exam_certificate_notification():
    sk_token = client.post("/api/auth/login", json={"email": "seeker@rulebridge.eg", "password": "Seeker@123"}).json()["token"]
    sk_hdrs = {"Authorization": f"Bearer {sk_token}"}

    # 1) حفظ تقدم الكورسات في قاعدة البيانات وتبديله
    t1 = client.post(
        "/api/courses/progress/toggle",
        headers=sk_hdrs,
        json={"scope_id": "frontend", "skill_key": "html_css"},
    ).json()
    assert t1["completed"] is True
    assert "html_css" in t1["completed_skills"]

    t2 = client.post(
        "/api/courses/progress/toggle",
        headers=sk_hdrs,
        json={"scope_id": "frontend", "skill_key": "javascript"},
    ).json()
    assert t2["total_completed"] >= 2

    fetched = client.get("/api/courses/progress", headers=sk_hdrs).json()
    assert set(["html_css", "javascript"]).issubset(set(fetched["progress"].get("frontend", [])))

    # إلغاء التحديد يحفظه في الـ DB أيضًا
    t3 = client.post(
        "/api/courses/progress/toggle",
        headers=sk_hdrs,
        json={"scope_id": "frontend", "skill_key": "html_css"},
    ).json()
    assert t3["completed"] is False
    assert "html_css" not in t3["completed_skills"]

    # 2) اجتياز اختبار غير تقني (accounting_finance) -> يصدر شهادة QR + إشعار فوري
    from api.services.exams import _questions_for_career

    answers = {q["id"]: q["correct"] for q in _questions_for_career("accounting_finance")}
    cert = client.post(
        "/api/exams/accounting_finance/submit",
        headers=sk_hdrs,
        json={"candidate_name": "أحمد طارق محمد", "answers": answers},
    ).json()
    assert cert["passed"] is True
    assert cert["percentage"] == 100
    assert cert["cert_code"].startswith("RB-CERT-")

    notifs = client.get("/api/notifications", headers=sk_hdrs).json()
    assert any(n["kind"] == "certificate" and cert["cert_code"] in n["link"] for n in notifs["notifications"])


def test_v3_executive_dashboard_for_guest_seeker_and_recruiter():
    # 1) لوحة تحكم الزائر (Guest)
    guest_dash = client.get("/api/dashboard").json()
    assert guest_dash["mode"] == "guest"
    assert guest_dash["market_stats"]["total_jobs"] >= 26
    assert guest_dash["market_stats"]["total_careers"] == 16
    assert len(guest_dash["market_stats"]["jobs_by_category"]) >= 4
    assert len(guest_dash["guest_overview"]["featured_jobs"]) >= 4
    assert len(guest_dash["guest_overview"]["featured_trainings"]) >= 4

    # 2) لوحة تحكم الباحث عن عمل (Job Seeker)
    sk_token = client.post("/api/auth/login", json={"email": "seeker@rulebridge.eg", "password": "Seeker@123"}).json()["token"]
    sk_dash = client.get("/api/dashboard", headers={"Authorization": f"Bearer {sk_token}"}).json()
    assert sk_dash["mode"] == "job_seeker"
    p = sk_dash["personal"]
    assert 0 <= p["readiness_score"] <= 100
    assert p["passed_certs_count"] >= 1
    assert p["completed_skills_count"] >= 1
    assert len(p["recommended_jobs"]) >= 4

    # 3) لوحة تحكم مسؤول التوظيف (Recruiter)
    hr_token = client.post("/api/auth/login", json={"email": "hr@paymob-demo.eg", "password": "Recruiter@123"}).json()["token"]
    hr_dash = client.get("/api/dashboard", headers={"Authorization": f"Bearer {hr_token}"}).json()
    assert hr_dash["mode"] == "recruiter"
    rs = hr_dash["recruiter_stats"]
    assert rs["posted_jobs_count"] >= 3
    assert rs["total_applicants"] >= 1
    assert rs["funnel"]["shortlisted"] >= 1
    assert rs["total_views"] >= 1

    # 4) الحزمة الأوفلاين بإصدار 4.1.0
    bundle = client.get("/api/guide/bundle").json()
    assert bundle["version"] == "4.1.0"
    assert len(bundle["careers"]) == 16
    assert len(bundle["jobs"]) >= 26
    assert len(bundle["companies"]) >= 9
    assert len(bundle["onboarding_docs"]) == 8


def test_v3_sqlite_auto_migrator_upgrades_legacy_database(tmp_path):
    import sqlite3
    from sqlalchemy import create_engine
    from api.db import auto_migrate_sqlite
    from api.models import Base

    legacy_db = tmp_path / "legacy_v2.db"
    con = sqlite3.connect(str(legacy_db))
    con.executescript(
        """
        CREATE TABLE user_profiles (
            id VARCHAR(32) PRIMARY KEY,
            role VARCHAR(24) NOT NULL DEFAULT 'job_seeker',
            full_name VARCHAR(160) NOT NULL,
            email VARCHAR(180) NOT NULL
        );
        INSERT INTO user_profiles (id, role, full_name, email)
        VALUES ('USR-OLD1', 'job_seeker', 'مستخدم قديم', 'old@test.eg');

        CREATE TABLE job_postings (
            id VARCHAR(32) PRIMARY KEY,
            career_id VARCHAR(48) NOT NULL,
            title VARCHAR(200) NOT NULL,
            company_name VARCHAR(160) NOT NULL
        );
        INSERT INTO job_postings (id, career_id, title, company_name)
        VALUES ('JOB-OLD1', 'frontend', 'وظيفة قديمة', 'شركة قديمة');

        CREATE TABLE job_applications (
            id VARCHAR(32) PRIMARY KEY,
            job_id VARCHAR(32) NOT NULL,
            job_title VARCHAR(200) NOT NULL,
            company_name VARCHAR(160) NOT NULL,
            applicant_name VARCHAR(160) NOT NULL
        );
        INSERT INTO job_applications (id, job_id, job_title, company_name, applicant_name)
        VALUES ('JAPP-OLD1', 'JOB-OLD1', 'وظيفة قديمة', 'شركة قديمة', 'متقدم قديم');
        """
    )
    con.commit()
    con.close()

    tmp_engine = create_engine(f"sqlite:///{legacy_db.as_posix()}", future=True)
    Base.metadata.create_all(bind=tmp_engine)
    applied_first = auto_migrate_sqlite(tmp_engine)
    assert set(applied_first) == {
        "user_profiles.password_hash",
        "user_profiles.password_salt",
        "user_profiles.is_active",
        "user_profiles.last_login_at",
        "user_profiles.login_count",
        "user_profiles.avatar_url",
        "job_postings.views_count",
        "job_postings.company_id",
        "job_applications.recruiter_feedback",
        "job_applications.interview_date",
    }

    # تشغيل الترحيل مرة ثانية لا يُحدث أي أخطاء ولا يضيف شيئًا مكررًا (Idempotent)
    applied_second = auto_migrate_sqlite(tmp_engine)
    assert applied_second == []
    tmp_engine.dispose()

    # التأكد أن البيانات القديمة سليمة بالكامل وأن الجداول الجديدة أُنشئت
    con2 = sqlite3.connect(str(legacy_db))
    tables = {r[0] for r in con2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {
        "user_sessions",
        "saved_jobs",
        "course_progress",
        "notifications",
        "company_profiles",
        "onboarding_tasks",
        "custom_job_questions",
    }.issubset(tables)
    assert con2.execute("SELECT full_name, password_hash FROM user_profiles WHERE id='USR-OLD1'").fetchone() == (
        "مستخدم قديم",
        "",
    )
    assert con2.execute("SELECT title, views_count, company_id FROM job_postings WHERE id='JOB-OLD1'").fetchone() == (
        "وظيفة قديمة",
        0,
        None,
    )
    assert con2.execute(
        "SELECT applicant_name, recruiter_feedback, interview_date FROM job_applications WHERE id='JAPP-OLD1'"
    ).fetchone() == ("متقدم قديم", "", "")
    con2.close()


# ---------------------------------------------------------------------------
# اختبارات RULE BRIDGE 4.0 MVP (بوابة الشركات B2B + مسوغات التعيين + الأسئلة المخصصة + CSV)
# ---------------------------------------------------------------------------


def test_v4_egyptian_employment_paperwork_blueprints():
    # 1) كعب عمل / مكتب العمل
    r_wc = client.get("/api/guide/smart-search", params={"q": "كعب عمل"}).json()
    assert r_wc["understood"] is True
    assert r_wc["smart_guide"] is not None
    assert r_wc["smart_guide"]["concept"] == "work_cert"
    assert r_wc["smart_guide"]["domain"] == "employment"
    assert r_wc["smart_guide"]["source_url"] == "https://labour.gov.eg"
    assert r_wc["smart_guide"]["hotline"] == "19468"
    assert len(r_wc["smart_guide"]["required_documents"]) >= 5
    assert r_wc["career_guide"] is None

    # 2) نموذج 111 كشف طبي للتعيين (بعدة صيغ مصرية)
    for query in ("نموذج 111", "استمارة 111", "كشف طبي للتعيين"):
        r_m = client.get("/api/guide/smart-search", params={"q": query}).json()
        assert r_m["understood"] is True
        assert r_m["smart_guide"] is not None
        assert r_m["smart_guide"]["concept"] == "medical_111"
        assert r_m["smart_guide"]["domain"] == "health"
        assert r_m["smart_guide"]["source_url"] == "https://uhia.gov.eg"
        assert r_m["smart_guide"]["hotline"] == "15344"
        assert len(r_m["smart_guide"]["required_documents"]) >= 4

    # 3) مسوغات التعيين الكاملة في مصر
    for query in ("مسوغات التعيين", "ورق الشغل الجديد", "اوراق قبول الوظيفة"):
        r_hp = client.get("/api/guide/smart-search", params={"q": query}).json()
        assert r_hp["understood"] is True
        assert r_hp["smart_guide"] is not None
        assert r_hp["smart_guide"]["concept"] == "hiring_pack"
        assert r_hp["smart_guide"]["domain"] == "employment"
        assert r_hp["smart_guide"]["source_url"] == "https://labour.gov.eg"
        assert r_hp["smart_guide"]["hotline"] == "19468"
        assert len(r_hp["smart_guide"]["required_documents"]) == 8
        assert r_hp["career_guide"] is None

    # 4) إثبات القيد الجامعي (رابط مسوغات التعيين) + استمرار عمل العامية القديمة
    r_deg = client.get("/api/guide/smart-search", params={"q": "قيد جامعي"}).json()
    assert r_deg["smart_guide"] is not None
    assert r_deg["smart_guide"]["concept"] == "degree_cert"
    assert r_deg["smart_guide"]["domain"] == "education"

    r_ins = client.get("/api/guide/smart-search", params={"q": "برنت تأمينات"}).json()
    assert r_ins["smart_guide"] is not None
    assert r_ins["smart_guide"]["concept"] == "social_insurance"


def test_v4_verified_companies_directory_detail_and_recruiter_workspace():
    # 1) دليل الشركات الـ 9 الموثّقة
    listing = client.get("/api/companies").json()
    assert listing["count"] >= 9
    ids = {c["id"] for c in listing["companies"]}
    assert {
        "CMP-PAYMOB",
        "CMP-VODAFONE",
        "CMP-FAWRY",
        "CMP-LUCIQ",
        "CMP-VALEO",
        "CMP-ORANGE",
        "CMP-BANQUEMISR",
        "CMP-NBE",
        "CMP-ITI",
    }.issubset(ids)

    filtered = client.get("/api/companies", params={"q": "Paymob"}).json()
    assert filtered["count"] >= 1
    assert filtered["companies"][0]["id"] == "CMP-PAYMOB"
    assert filtered["companies"][0]["verified"] is True
    assert filtered["companies"][0]["open_jobs_count"] >= 3

    # 2) صفحة تفاصيل الشركة + الخريطة + الوظائف المفتوحة
    detail = client.get("/api/companies/CMP-PAYMOB").json()
    assert detail["id"] == "CMP-PAYMOB"
    assert "openstreetmap.org" in detail["map_embed_url"]
    assert "google.com/maps" in detail["google_maps_url"]
    assert len(detail["open_jobs"]) >= 3

    # تفاصيل الوظيفة تحتوي company_id + onboarding_preview + custom_questions_count
    job_detail = client.get("/api/jobs/JOB-101").json()
    assert job_detail["company_id"] == "CMP-PAYMOB"
    assert len(job_detail["onboarding_preview"]) == 8
    assert isinstance(job_detail["custom_questions_count"], int)

    # 3) حماية PUT /api/companies/me (401 للزائر، 403 لباحث العمل)
    assert client.put("/api/companies/me", json={"name": "شركة غير مصرحة"}).status_code == 401
    sk_token = client.post("/api/auth/login", json={"email": "seeker@rulebridge.eg", "password": "Seeker@123"}).json()["token"]
    assert (
        client.put(
            "/api/companies/me",
            headers={"Authorization": f"Bearer {sk_token}"},
            json={"name": "شركة باحث"},
        ).status_code
        == 403
    )

    # 4) مسؤول توظيف جديد ينشر وظيفة وينشئ ملف شركته الموثّق -> ربط تلقائي للوظيفة بالشركة
    rec_reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "كريم سامي — مدير توظيف",
            "email": "karim.hr.v4@delta-tech.eg",
            "password": "CompanyPass@123",
            "role": "recruiter",
            "company_name": "دلتا للحلول السحابية",
            "city": "الإسكندرية",
        },
    ).json()
    rec_hdrs = {"Authorization": f"Bearer {rec_reg['token']}"}

    posted = client.post(
        "/api/jobs",
        headers=rec_hdrs,
        json={
            "career_id": "backend",
            "title": "مطور Python FastAPI — دلتا كلاود",
            "company_name": "دلتا للحلول السحابية",
            "work_mode": "remote",
            "job_type": "full_time",
            "city": "الإسكندرية",
        },
    ).json()

    my_comp = client.put(
        "/api/companies/me",
        headers=rec_hdrs,
        json={
            "name": "دلتا للحلول السحابية (Delta Cloud)",
            "sector": "الحوسبة السحابية وتطوير الـ APIs",
            "company_size": "50 - 200 موظف",
            "city": "الإسكندرية",
            "address": "سموحة، الإسكندرية، مصر",
            "lat": 31.2156,
            "lng": 29.9553,
            "website": "https://deltacloud.eg",
            "description": "شركة برمجيات مصرية متخصصة في الأنظمة السحابية.",
            "pwd_policy": "عمل عن بُعد بالكامل وبيئة دامجة.",
        },
    )
    assert my_comp.status_code == 200
    cdata = my_comp.json()
    assert cdata["id"].startswith("CMP-")
    assert cdata["verified"] is True
    assert any(j["id"] == posted["id"] for j in cdata["open_jobs"])


def test_v4_custom_company_questions_merged_and_graded_in_qr_exam():
    hr_token = client.post("/api/auth/login", json={"email": "hr@paymob-demo.eg", "password": "Recruiter@123"}).json()["token"]
    hr_hdrs = {"Authorization": f"Bearer {hr_token}"}

    sk_token = client.post("/api/auth/login", json={"email": "seeker@rulebridge.eg", "password": "Seeker@123"}).json()["token"]
    sk_hdrs = {"Authorization": f"Bearer {sk_token}"}

    # 1) باحث العمل لا يستطيع إضافة أسئلة مخصصة (403)
    forbidden = client.post(
        "/api/jobs/JOB-101/custom-questions",
        headers=sk_hdrs,
        json={
            "skill_label": "Paymob API",
            "question": "كيف تؤمّن Webhook بوابة الدفع؟",
            "options": ["بدون تحقق", "التحقق بتوقيع HMAC", "تجاهل الطلب", "حذف المفاتيح"],
            "correct_idx": 1,
            "explanation": "توقيع HMAC يثبت أن الإشعار صادر فعلًا من بوابة الدفع.",
        },
    )
    assert forbidden.status_code == 403

    # 2) مسؤولة التوظيف في Paymob تضيف سؤالين مخصصين لوظيفة JOB-101
    q1 = client.post(
        "/api/jobs/JOB-101/custom-questions",
        headers=hr_hdrs,
        json={
            "skill_label": "Paymob Frontend Standards",
            "question": "ما أفضل ممارسة لحماية نماذج الدفع في واجهة Paymob؟",
            "options": [
                "تخزين رقم البطاقة في localStorage",
                "استخدام HTTPS وTokenization وعدم تخزين بيانات البطاقة بالمتصفح",
                "إرسال الرقم في رابط GET",
                "إظهار CVV في سجل الكونسول",
            ],
            "correct_idx": 1,
            "explanation": "التشفير والـ Tokenization يحميان بيانات الدفع وفق معايير PCI-DSS.",
        },
    )
    assert q1.status_code == 200
    q1_data = q1.json()
    assert q1_data["qid"] == f"cq_{q1_data['id']}"

    q2 = client.post(
        "/api/jobs/JOB-101/custom-questions",
        headers=hr_hdrs,
        json={
            "skill_label": "Paymob RTL & Accessibility",
            "question": "كيف نضمن عرض الأرقام الإنجليزية والاتجاه العربي بسلاسة داخل لوحة التاجر؟",
            "options": [
                "إزالة اللغة العربية",
                "ضبط dir='rtl' مع خصائص CSS المنطقية (margin-inline / padding-inline)",
                "استخدام صور بدل النصوص",
                "تعطيل التجاوب على الموبايل",
            ],
            "correct_idx": 1,
            "explanation": "خصائص CSS المنطقية تضمن تخطيطًا متناسقًا في RTL وLTR معًا.",
        },
    )
    assert q2.status_code == 200
    q2_data = q2.json()

    # القراءة العامة تخفي الإجابات الصحيحة بينما مسؤولة التوظيف تراها
    pub_qs = client.get("/api/jobs/JOB-101/custom-questions").json()
    assert pub_qs["count"] >= 2
    assert "correct_idx" not in pub_qs["questions"][0]

    hr_qs = client.get("/api/jobs/JOB-101/custom-questions", headers=hr_hdrs).json()
    assert hr_qs["questions"][0]["correct_idx"] == 1

    # 3) اختبار الوظيفة يدمج الأسئلة المخصصة تلقائيًا في المقدمة
    exam = client.get("/api/exams/frontend", params={"job_id": "JOB-101"}).json()
    assert exam["custom_questions_count"] >= 2
    assert exam["questions"][0]["id"] == q1_data["qid"]
    assert exam["questions"][0]["is_custom"] is True

    # 4) تقديم الاختبار يصحّح الأسئلة المخصصة والأساسية معًا ويُصدر شهادة QR
    from api.services.exams import _questions_for_career

    answers = {q["id"]: q["correct"] for q in _questions_for_career("frontend")}
    answers[q1_data["qid"]] = 1  # إجابة صحيحة
    answers[q2_data["qid"]] = 0  # إجابة خاطئة عمدًا للتحقق من التصحيح الفعلي

    cert = client.post(
        "/api/exams/frontend/submit",
        headers=sk_hdrs,
        json={
            "candidate_name": "أحمد طارق محمد",
            "job_id": "JOB-101",
            "answers": answers,
        },
    ).json()
    assert cert["total_questions"] == len(_questions_for_career("frontend")) + exam["custom_questions_count"]
    assert cert["score"] == cert["total_questions"] - 1
    assert cert["passed"] is True
    rev_map = {r["id"]: r for r in cert["answers_review"]}
    assert rev_map[q1_data["qid"]]["is_correct"] is True
    assert rev_map[q1_data["qid"]]["is_custom"] is True
    assert rev_map[q2_data["qid"]]["is_correct"] is False

    # 5) حذف سؤال مخصص ينقص العدد من الاختبار
    del_res = client.delete(f"/api/jobs/JOB-101/custom-questions/{q2_data['id']}", headers=hr_hdrs)
    assert del_res.status_code == 200 and del_res.json()["deleted"] is True
    exam_after = client.get("/api/exams/frontend", params={"job_id": "JOB-101"}).json()
    assert exam_after["custom_questions_count"] == exam["custom_questions_count"] - 1


def test_v4_onboarding_paperwork_bridge_end_to_end_and_notifications():
    hr_token = client.post("/api/auth/login", json={"email": "hr@paymob-demo.eg", "password": "Recruiter@123"}).json()["token"]
    hr_hdrs = {"Authorization": f"Bearer {hr_token}"}

    cand_reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "سلمى حسن محمود",
            "email": "salma.onboard.v4@test.eg",
            "password": "SalmaPass@123",
            "role": "job_seeker",
            "phone": "01223334455",
            "city": "القاهرة الجديدة",
            "education_code": "cs_it",
            "skills": ["html_css", "javascript", "react", "typescript", "git"],
            "is_student": False,
        },
    ).json()
    c_hdrs = {"Authorization": f"Bearer {cand_reg['token']}"}

    # 1) سلمى تجتاز اختبار الوظيفة وتقدم على JOB-105 (Paymob Flutter / Remote)
    applied = client.post(
        "/api/jobs/JOB-105/apply",
        headers=c_hdrs,
        json={"note": "متحمسة جدًا للانضمام لفريق باي موب"},
    )
    assert applied.status_code == 200
    app_id = applied.json()["id"]

    # 2) مسؤولة التوظيف ترشّح سلمى -> يُنشئ النظام تلقائيًا 8 مهام مسوغات تعيين رسمية!
    shortlisted = client.patch(
        f"/api/job-applications/{app_id}/status",
        headers=hr_hdrs,
        json={
            "status": "shortlisted",
            "interview_date": "2026-06-10 01:00 PM",
            "recruiter_feedback": "ملف ممتاز — يرجى تجهيز مسوغات التعيين.",
        },
    )
    assert shortlisted.status_code == 200
    s_body = shortlisted.json()
    assert s_body["onboarding"]["total"] == 8
    assert s_body["onboarding"]["ready_count"] == 0
    assert s_body["onboarding"]["verified_count"] == 0

    checklist = client.get(f"/api/job-applications/{app_id}/onboarding", headers=c_hdrs).json()
    assert checklist["total"] == 8
    doc_keys = {t["doc_key"] for t in checklist["tasks"]}
    assert {
        "national_id",
        "birth_certificate",
        "degree_cert",
        "criminal_record",
        "work_cert",
        "insurance_print",
        "military_cert",
        "medical_111",
    } == doc_keys
    work_task = next(t for t in checklist["tasks"] if t["doc_key"] == "work_cert")
    crim_task = next(t for t in checklist["tasks"] if t["doc_key"] == "criminal_record")
    assert work_task["doc_guide_query"] == "كعب عمل"

    # 3) سلمى تعلّم مستندين كـ "ready" -> النسبة تتحدث إلى 25% + إشعار لمسؤولة التوظيف
    u1 = client.patch(f"/api/onboarding/{work_task['id']}", headers=c_hdrs, json={"status": "ready"}).json()
    assert u1["task"]["status"] == "ready"
    assert u1["checklist"]["ready_count"] == 1

    u2 = client.patch(f"/api/onboarding/{crim_task['id']}", headers=c_hdrs, json={"status": "ready"}).json()
    assert u2["checklist"]["ready_count"] == 2
    assert u2["checklist"]["ready_percent"] == 25

    # سلمى لا تستطيع اعتماد المستند بنفسها (403)
    assert (
        client.patch(f"/api/onboarding/{work_task['id']}", headers=c_hdrs, json={"status": "verified_by_hr"}).status_code
        == 403
    )

    hr_notifs = client.get("/api/notifications", headers=hr_hdrs).json()
    assert any(n["kind"] == "onboarding_ready" for n in hr_notifs["notifications"])

    # 4) مسؤولة التوظيف تعتمد استلام كعب العمل -> verified_count = 1 + إشعار لسلمى
    v1 = client.patch(
        f"/api/onboarding/{work_task['id']}",
        headers=hr_hdrs,
        json={"status": "verified_by_hr"},
    ).json()
    assert v1["task"]["status"] == "verified_by_hr"
    assert v1["checklist"]["verified_count"] == 1
    assert v1["checklist"]["verified_percent"] == 12
    assert v1["checklist"]["ready_count"] == 2
    assert v1["checklist"]["ready_percent"] == 25

    c_notifs = client.get("/api/notifications", headers=c_hdrs).json()
    assert any(n["kind"] == "onboarding_verified" for n in c_notifs["notifications"])

    # 5) لوحة تحكم سلمى تعرض قائمة مسوغات التعيين الحية + official_docs_count
    c_dash = client.get("/api/dashboard", headers=c_hdrs).json()
    assert c_dash["market_stats"]["official_docs_count"] >= 10
    assert len(c_dash["personal"]["onboarding_checklists"]) >= 1
    assert c_dash["personal"]["onboarding_checklists"][0]["ready_percent"] == 25

    # 6) تفعيل يدوي متكرر آمن (Idempotent) ومرفوض من باحث العمل بـ 403
    assert client.post(f"/api/job-applications/{app_id}/onboarding/init", headers=c_hdrs).status_code == 403
    reinit = client.post(f"/api/job-applications/{app_id}/onboarding/init", headers=hr_hdrs).json()
    assert reinit["total"] == 8 and reinit["verified_count"] == 1


def test_v4_ranked_candidates_hiring_fit_score_and_excel_bom_csv_export():
    hr_token = client.post("/api/auth/login", json={"email": "hr@paymob-demo.eg", "password": "Recruiter@123"}).json()["token"]
    hr_hdrs = {"Authorization": f"Bearer {hr_token}"}

    # إنشاء وظيفة مخصصة للمقارنة العادلة بين مرشح قوي ومرشح أقل ملاءمة
    job = client.post(
        "/api/jobs",
        headers=hr_hdrs,
        json={
            "career_id": "frontend",
            "title": "مطور Frontend — مقارنة المرشحين V4",
            "company_name": "Paymob (باي موب)",
            "work_mode": "hybrid",
            "job_type": "full_time",
            "city": "القاهرة الجديدة",
            "required_skills": ["html_css", "javascript", "react"],
        },
    ).json()
    jid = job["id"]

    # مرشح أ (ممتاز: كل المهارات + اختبار 100%)
    top_cand = client.post(
        "/api/auth/register",
        json={
            "full_name": "عمر خالد المتميز",
            "email": "omar.top.v4@test.eg",
            "password": "OmarPass@123",
            "role": "job_seeker",
            "phone": "01099998888",
            "city": "القاهرة",
            "education_code": "cs_it",
            "skills": ["html_css", "javascript", "react"],
        },
    ).json()
    top_hdrs = {"Authorization": f"Bearer {top_cand['token']}"}

    from api.services.exams import _questions_for_career

    answers = {q["id"]: q["correct"] for q in _questions_for_career("frontend")}
    cert = client.post(
        "/api/exams/frontend/submit",
        headers=top_hdrs,
        json={"candidate_name": "عمر خالد المتميز", "job_id": jid, "answers": answers},
    ).json()
    assert cert["percentage"] == 100

    client.post(f"/api/jobs/{jid}/apply", headers=top_hdrs, json={"note": "جاهز للعمل"})

    # مرشح ب (بدون مهارات مطابقة وبدون اختبار)
    low_cand = client.post(
        "/api/auth/register",
        json={
            "full_name": "تامر مبتدئ",
            "email": "tamer.low.v4@test.eg",
            "password": "TamerPass@123",
            "role": "job_seeker",
            "skills": [],
        },
    ).json()
    low_hdrs = {"Authorization": f"Bearer {low_cand['token']}"}
    client.post(f"/api/jobs/{jid}/apply", headers=low_hdrs, json={"note": ""})

    # 1) باحث العمل مرفوض من قائمة المرشحين وتصدير CSV بـ 403
    assert client.get("/api/recruiter/candidates", headers=top_hdrs).status_code == 403
    assert client.get("/api/recruiter/export-csv", headers=top_hdrs).status_code == 403

    # 2) قائمة المرشحين المرتبة تنازليًا بدرجة الملاءمة (Hiring Fit Score %)
    ranked = client.get("/api/recruiter/candidates", headers=hr_hdrs, params={"job_id": jid}).json()
    assert ranked["count"] == 2
    first, second = ranked["candidates"][0], ranked["candidates"][1]
    assert first["applicant_name"] == "عمر خالد المتميز"
    assert first["skill_match_percent"] == 100
    assert first["best_exam_percent"] == 100
    assert first["best_cert_code"] == cert["cert_code"]
    assert first["hiring_fit_score"] > second["hiring_fit_score"]
    assert first["hiring_fit_score"] >= 90

    # فلتر min_fit يعيد المرشح الأعلى فقط
    high_only = client.get(
        "/api/recruiter/candidates",
        headers=hr_hdrs,
        params={"job_id": jid, "min_fit": 80},
    ).json()
    assert high_only["count"] == 1
    assert high_only["candidates"][0]["applicant_name"] == "عمر خالد المتميز"

    # 3) تصدير Excel CSV بترميز UTF-8 BOM وبالعناوين العربية السليمة
    csv_resp = client.get("/api/recruiter/export-csv", headers=hr_hdrs, params={"job_id": jid})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "candidates.csv" in csv_resp.headers["content-disposition"]
    assert csv_resp.content.startswith(b"\xef\xbb\xbf")
    assert not csv_resp.content.startswith(b"\xef\xbb\xbf\xef\xbb\xbf")
    csv_text = csv_resp.content.decode("utf-8-sig")
    expected_header = "رقم الطلب,الاسم,البريد,الهاتف,الوظيفة,الحالة,درجة الملاءمة %,نتيجة اختبار QR %,رمز الشهادة,جاهزية مسوغات التعيين %,موعد المقابلة,ملاحظات HR"
    assert csv_text.splitlines()[0] == expected_header
    assert "عمر خالد المتميز" in csv_text
    assert cert["cert_code"] in csv_text

    # دعم التحميل المباشر بالـ token query param أيضًا
    csv_q = client.get("/api/recruiter/export-csv", params={"job_id": jid, "token": hr_token})
    assert csv_q.status_code == 200 and csv_q.content.startswith(b"\xef\xbb\xbf")

    # 4) لوحة تحكم مسؤول التوظيف تحتوي my_company + ranked_applicants
    hr_dash = client.get("/api/dashboard", headers=hr_hdrs).json()
    assert hr_dash["recruiter_stats"]["my_company"]["id"] == "CMP-PAYMOB"
    assert len(hr_dash["recruiter_stats"]["ranked_applicants"]) >= 2


def test_v4_version_and_offline_bundle_contract():
    assert client.get("/api/health").json()["version"] == "4.2.0"
    assert client.get("/api/meta").json()["app"]["version"] == "4.2.0"
    bundle = client.get("/api/guide/bundle").json()
    assert bundle["version"] == "4.1.0"
    bp_concepts = {b["concept"] for b in bundle["smart_blueprints"]}
    assert len(bundle["smart_blueprints"]) >= 25
    assert {
        "national_id_update",
        "national_id_lost",
        "passport",
        "car_transfer",
        "birth_cert",
        "disability_card",
        "takaful_karama",
        "travel_permit",
        "company_setup",
        "utilities_meter",
        "health_insurance_card",
        "university_transfer",
        "work_cert",
        "medical_111",
        "hiring_pack",
        "military",
        "criminal_record",
    }.issubset(bp_concepts)
    for bp in bundle["smart_blueprints"]:
        assert isinstance(bp.get("cases_breakdown"), list)
        assert isinstance(bp.get("steps"), list) and len(bp["steps"]) >= 3
        assert isinstance(bp.get("fees_and_timing"), str) and len(bp["fees_and_timing"]) >= 10
        assert isinstance(bp.get("follow_up_questions"), list) and len(bp["follow_up_questions"]) >= 3
    assert len(bundle["companies"]) >= 9
    assert len(bundle["onboarding_docs"]) == 8


# ---------------------------------------------------------------------------
# اختبارات RULE BRIDGE 4.1 Hybrid AI + Deep Egyptian RAG Engine
# ---------------------------------------------------------------------------


def test_v41_national_id_update_and_new_egyptian_sub_intents(monkeypatch, tmp_path):
    from api.services import ai_engine

    monkeypatch.setattr(ai_engine, "CONFIG_PATH", tmp_path / "ai_config.json")
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(env_k, raising=False)

    # إضافة قاعدة عامة لبطاقة الرقم القومي للتأكد أن النية الفرعية لا تُبتلع أبدًا!
    generic_id = client.post(
        "/api/rules",
        json={
            "domain": "government",
            "version": version_payload(
                title="استخراج بطاقة رقم قومي لأول مرة",
                service="استخراج بطاقة رقم قومي",
                source_name="قطاع الأحوال المدنية",
                source_url="https://moi.gov.eg",
            ),
        },
    ).json()
    client.post(
        f"/api/versions/{generic_id['pending_version']['id']}/approve",
        json={"actor": "مراجع", "note": "اعتماد للاختبار"},
    )

    # 1) الاختبار الحرج: "تغير بيانات البطاقه" -> national_id_update كامل بـ 4 حالات + ai_analysis
    r_upd = client.get("/api/guide/smart-search", params={"q": "تغير بيانات البطاقه"}).json()
    assert r_upd["understood"] is True
    sg = r_upd["smart_guide"]
    assert sg is not None
    assert sg["concept"] == "national_id_update"
    assert sg["source_url"] == "https://digital.gov.eg"
    assert sg["hotline"] == "15340"
    assert len(sg["cases_breakdown"]) == 4
    case_titles = " ".join(c["title"] for c in sg["cases_breakdown"])
    assert "المهنة" in case_titles and "الإقامة" in case_titles and "الاجتماعية" in case_titles and "المؤهل" in case_titles
    assert len(sg["steps"]) >= 4
    assert "50" in sg["fees_and_timing"] and "175" in sg["fees_and_timing"]
    assert len(sg["follow_up_questions"]) >= 3
    assert r_upd["ai_status"]["active_engine"] == "builtin"
    assert r_upd["ai_analysis"] is not None
    assert r_upd["ai_analysis"]["category"] == "paperwork"
    assert len(r_upd["ai_analysis"]["cases_breakdown"]) == 4
    assert len(r_upd["ai_analysis"]["steps"]) >= 4

    # 2) بقية النيات الفرعية المصرية الجديدة
    expected_cases = [
        ("بطاقة الخدمات المتكاملة", "disability_card", "https://rdis.moss.gov.eg", "15044"),
        ("نقل ملكية عربية", "car_transfer", "https://digital.gov.eg", "15340"),
        ("بدل فاقد بطاقة", "national_id_lost", "https://digital.gov.eg", "15340"),
        ("تأسيس شركة", "company_setup", "https://gafi.gov.eg", "16035"),
        ("جواز سفر مستعجل", "passport", "https://moi.gov.eg", "15340"),
        ("معاش تكافل وكرامة", "takaful_karama", "https://moss.gov.eg", "19680"),
        ("عداد كهرباء", "utilities_meter", "https://eservices.eehc.gov.eg", "121"),
        ("التأمين الصحي الشامل", "health_insurance_card", "https://uhia.gov.eg", "15344"),
        ("تقليل الاغتراب", "university_transfer", "https://tansik.digital.gov.eg", "15999"),
        ("تصريح عمل بالخارج", "travel_permit", "https://moi.gov.eg", "15340"),
        ("شهادة ميلاد كمبيوتر", "birth_cert", "https://digital.gov.eg", "15999"),
    ]
    for query_text, concept, url, hotline in expected_cases:
        res = client.get("/api/guide/smart-search", params={"q": query_text}).json()
        assert res["understood"] is True, f"Failed understood for {query_text}"
        assert res["smart_guide"] is not None, f"Missing smart_guide for {query_text}"
        assert res["smart_guide"]["concept"] == concept, f"Expected {concept} for {query_text}, got {res['smart_guide']['concept']}"
        assert res["smart_guide"]["source_url"] == url
        assert res["smart_guide"]["hotline"] == hotline
        assert len(res["smart_guide"]["cases_breakdown"]) >= 2
        assert len(res["smart_guide"]["steps"]) >= 3
        assert res["ai_analysis"] is not None


def test_v41_ai_ask_rag_builtin_paperwork_career_and_general(monkeypatch, tmp_path):
    from api.services import ai_engine

    monkeypatch.setattr(ai_engine, "CONFIG_PATH", tmp_path / "ai_config.json")
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(env_k, raising=False)
    monkeypatch.setattr(ai_engine, "_probe_ollama", lambda url, force=False: (False, []))

    # 1) سؤال أوراق حكومية بتركيز على حالة فرعية ("تغيير المهنة في البطاقة")
    r1 = client.post("/api/ai/ask", json={"question": "عايز أغير المهنة في البطاقة لموظف قطاع خاص"}).json()
    assert r1["engine_used"] == "builtin"
    assert r1["category"] == "paperwork"
    assert "المهنة" in r1["cases_breakdown"][0]["title"]
    assert "برنت" in r1["direct_answer"] or "تأمينات" in r1["direct_answer"]
    assert len(r1["required_documents"]) >= 3
    assert len(r1["steps"]) >= 3
    assert "قرار أهلية" in r1["disclaimer"]
    assert any("digital.gov.eg" in lk["url"] for lk in r1["official_links"])

    # 2) سؤال مسار مهني + وظائف حية مع مستخدم مسجّل الدخول (Personal RAG)
    sk_token = client.post(
        "/api/auth/login",
        json={"email": "seeker@rulebridge.eg", "password": "Seeker@123"},
    ).json()["token"]
    r2 = client.post(
        "/api/ai/ask",
        headers={"Authorization": f"Bearer {sk_token}"},
        json={"question": "عايز أشتغل Frontend Developer إيه الوظائف والمهارات المطلوبة؟"},
    ).json()
    assert r2["category"] in ("career", "jobs")
    assert len(r2["matched_jobs"]) >= 1
    assert len(r2["steps"]) >= 3
    assert "أحمد" in r2["direct_answer"] or len(r2["direct_answer"]) >= 40

    # 3) سؤال مسوغات التعيين (Onboarding)
    r3 = client.post("/api/ai/ask", json={"question": "إيه مسوغات التعيين المطلوبة لما أتقبل في الشركة؟"}).json()
    assert r3["category"] == "onboarding"
    assert len(r3["required_documents"]) == 8
    assert any("labour.gov.eg" in lk["url"] for lk in r3["official_links"])

    # 4) سؤال عام مفتوح خارج الأدلة الـ 25
    r4 = client.post(
        "/api/ai/ask",
        json={"question": "ما هي شروط ترخيص محطة أبحاث فلكية على القمر؟"},
    ).json()
    assert r4["category"] == "general"
    assert "Gemini" in r4["direct_answer"] or "gemini-helium" in r4["direct_answer"]
    assert any("gov.eg" in lk["url"] for lk in r4["official_links"])
    assert all("example.com" not in lk["url"] and "example.edu" not in lk["url"] for lk in r4["official_links"])


def test_v41_ai_config_masking_ssrf_and_deprecated_model_upgrade(monkeypatch, tmp_path):
    from api.services import ai_engine

    cfg_file = tmp_path / "ai_config.json"
    monkeypatch.setattr(ai_engine, "CONFIG_PATH", cfg_file)
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "OLLAMA_HOST"):
        monkeypatch.delenv(env_k, raising=False)
    monkeypatch.setattr(ai_engine, "_probe_ollama", lambda url, force=False: (False, []))

    secret_key = "AIzaSySuperSecretRuleBridgeKey9876"
    upd = client.put(
        "/api/ai/config",
        json={
            "provider": "gemini",
            "gemini_api_key": secret_key,
            "gemini_model": "gemini-2.5-flash",
            "use_google_search": True,
        },
    )
    assert upd.status_code == 200
    body = upd.json()
    # ترقية تلقائية لأي موديل قديم إلى gemini-helium
    assert body["gemini_model"] == "gemini-helium"
    assert "gemini-helium" in body["notice"]
    # منع تسريب المفتاح الخام وإرجاع معاينة مقنّعة فقط
    assert secret_key not in upd.text
    assert body["gemini_configured"] is True
    assert body["gemini_key_preview"] == "AIza...9876"
    assert body["active_engine"] == "gemini"
    assert body["is_live_ai"] is True

    # التحقق من GET /api/ai/status أيضًا
    st = client.get("/api/ai/status")
    assert st.status_code == 200
    assert secret_key not in st.text
    assert st.json()["gemini_key_preview"] == "AIza...9876"

    # حماية SSRF على openai_base_url (HTTP غير مشفّر، metadata، loopback، RFC1918، روابط وهمية)
    for bad_base in (
        "http://api.openai.com/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://127.0.0.1:8080/v1",
        "https://10.0.0.1/v1",
        "https://172.16.0.5/v1",
        "https://192.168.1.10/v1",
        "https://example.com/v1",
        "https://metadata.google.internal/v1",
    ):
        r_bad = client.put("/api/ai/config", json={"openai_base_url": bad_base})
        assert r_bad.status_code == 422, f"SSRF URL should be blocked: {bad_base}"

    # حماية SSRF على ollama_url (مسموح 127.0.0.1 / localhost فقط)
    for bad_ollama in (
        "http://169.254.169.254:11434",
        "http://192.168.1.5:11434",
        "https://evil.org:11434",
    ):
        r_ol_bad = client.put("/api/ai/config", json={"ollama_url": bad_ollama})
        assert r_ol_bad.status_code == 422, f"Non-local Ollama URL should be blocked: {bad_ollama}"

    assert client.put("/api/ai/config", json={"ollama_url": "http://127.0.0.1:11434"}).status_code == 200

    # مسح المفتاح والرجوع للوضع المدمج + اختبار اتصال builtin
    cleared = client.put("/api/ai/config", json={"clear_gemini_key": True, "provider": "auto"}).json()
    assert cleared["gemini_configured"] is False
    assert cleared["gemini_key_preview"] == ""
    assert cleared["active_engine"] == "builtin"

    test_res = client.post("/api/ai/test", json={"provider": "builtin"}).json()
    assert test_res["ok"] is True
    assert test_res["engine"] == "builtin"


def test_v41_gemini_interactions_api_request_and_response_parser(monkeypatch, tmp_path):
    import json as _json
    import httpx
    from api.services import ai_engine

    monkeypatch.setattr(ai_engine, "CONFIG_PATH", tmp_path / "ai_config.json")
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(env_k, raising=False)

    mock_key = "AIzaSyGeminiInteractionsMockKey1234"
    client.put(
        "/api/ai/config",
        json={
            "provider": "gemini",
            "gemini_api_key": mock_key,
            "gemini_model": "gemini-helium",
            "use_google_search": True,
        },
    )

    captured_calls = []

    fake_structured_answer = {
        "understood_question": "تغيير المهنة في بطاقة الرقم القومي " + chr(0x1F680),
        "category": "paperwork",
        "direct_answer": "لتغيير المهنة في البطاقة لموظف قطاع خاص تحتاج برنت تأمينات حديث مختوم " + chr(0x2705),
        "cases_breakdown": [
            {"title": "القطاع الخاص", "details": "برنت تأمينات اجتماعية مختوم + خطاب جهة العمل."},
            {"title": "المهن النقابية", "details": "كارنيه النقابة الساري أو شهادة قيد نقابي."},
        ],
        "required_documents": ["بطاقة الرقم القومي", "برنت تأمينات اجتماعية مختوم"],
        "steps": ["استخرج برنت تأمينات مختوم", "توجه للسجل المدني باستمارة البطاقة"],
        "fees_and_timing": "عادية 50 ج / عاجلة 125 ج / VIP 175 ج",
        "warnings_and_tips": ["تجنب التأخير أكثر من 3 شهور لتفادي الغرامة."],
        "official_links": [
            {"label": "بوابة مصر الرقمية", "url": "https://digital.gov.eg"},
            {"label": "رابط تجريبي يجب حذفه", "url": "https://example.edu/fake-doc"},
        ],
        "follow_up_questions": ["كام غرامة تأخير تحديث البطاقة؟"],
    }

    fake_gemini_resp = {
        "id": "inter_test_001",
        "status": "completed",
        "steps": [
            {
                "type": "google_search_call",
                "id": "gs_1",
                "arguments": {"queries": ["تغيير المهنة في بطاقة الرقم القومي مصر"]},
            },
            {
                "type": "google_search_result",
                "call_id": "gs_1",
                "result": [
                    {"title": "وزارة الداخلية المصرية", "url": "https://moi.gov.eg"},
                    {"title": "رابط وهمي محظور", "url": "https://example.com/blocked"},
                ],
            },
            {
                "type": "model_output",
                "content": [
                    {
                        "type": "text",
                        "text": _json.dumps(fake_structured_answer, ensure_ascii=False),
                    }
                ],
            },
        ],
    }

    real_post = httpx.Client.post

    def fake_post(self, url, headers=None, json=None, **kwargs):
        if not str(url).startswith("https://generativelanguage.googleapis.com"):
            return real_post(self, url, headers=headers, json=json, **kwargs)
        captured_calls.append({"url": str(url), "headers": dict(headers or {}), "json": dict(json or {})})
        return httpx.Response(200, json=fake_gemini_resp, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    # 1) استدعاء /api/ai/ask والتحقق الصارم من عقد Gemini Interactions v1
    ask_res = client.post("/api/ai/ask", json={"question": "إزاي أغير المهنة في البطاقة؟"})
    assert ask_res.status_code == 200
    data = ask_res.json()

    assert len(captured_calls) == 1
    req = captured_calls[0]
    assert req["url"] == "https://generativelanguage.googleapis.com/v1/interactions"
    assert req["headers"]["x-goog-api-key"] == mock_key
    payload = req["json"]
    assert payload["model"] == "gemini-helium"
    assert payload["store"] is False
    assert payload["response_format"]["type"] == "text"
    assert payload["response_format"]["mime_type"] == "application/json"
    assert "schema" in payload["response_format"]
    assert payload["tools"] == [{"type": "google_search"}]
    assert "temperature" not in payload
    assert "top_p" not in payload
    assert "top_k" not in payload

    # التحقق من تحليل المخرجات وتطهير الروابط الوهمية والإيموجي واستخراج روابط google_search_result
    assert data["engine_used"] == "gemini"
    assert data["model_used"] == "gemini-helium"
    assert data["is_live_ai"] is True
    assert data["fallback_used"] is False
    assert data["category"] == "paperwork"
    assert chr(0x1F680) not in data["understood_question"]
    assert chr(0x2705) not in data["direct_answer"]
    assert len(data["cases_breakdown"]) == 2
    g_urls = [g["url"] for g in data["grounding_sources"]]
    assert "https://moi.gov.eg" in g_urls
    assert all("example.com" not in u and "example.edu" not in u for u in g_urls)
    o_urls = [lk["url"] for lk in data["official_links"]]
    assert "https://digital.gov.eg" in o_urls
    assert "https://moi.gov.eg" in o_urls
    assert all("example.com" not in u and "example.edu" not in u for u in o_urls)

    # 2) التحقق من إعادة المحاولة بدون tools عند رد HTTP 400
    retry_calls = []

    def fake_post_400_then_200(self, url, headers=None, json=None, **kwargs):
        if not str(url).startswith("https://generativelanguage.googleapis.com"):
            return real_post(self, url, headers=headers, json=json, **kwargs)
        retry_calls.append(dict(json or {}))
        if len(retry_calls) == 1:
            return httpx.Response(400, json={"error": {"message": "tools + schema unsupported"}}, request=httpx.Request("POST", url))
        return httpx.Response(200, json=fake_gemini_resp, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", fake_post_400_then_200)
    retry_res = client.post("/api/ai/ask", json={"question": "تغيير المهنة في البطاقة"})
    assert retry_res.status_code == 200
    assert retry_res.json()["engine_used"] == "gemini"
    assert len(retry_calls) == 2
    assert "tools" in retry_calls[0]
    assert "tools" not in retry_calls[1]

    # 3) التحقق من POST /api/ai/test مع Gemini Interactions API
    ping_calls = []

    def fake_ping(self, url, headers=None, json=None, **kwargs):
        if not str(url).startswith("https://generativelanguage.googleapis.com"):
            return real_post(self, url, headers=headers, json=json, **kwargs)
        ping_calls.append({"url": str(url), "headers": dict(headers or {}), "json": dict(json or {})})
        return httpx.Response(200, json={"id": "ping_1", "steps": []}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", fake_ping)
    ping_res = client.post("/api/ai/test").json()
    assert ping_res["ok"] is True
    assert ping_res["engine"] == "gemini"
    assert ping_res["model"] == "gemini-helium"
    assert ping_calls[0]["url"] == "https://generativelanguage.googleapis.com/v1/interactions"
    assert ping_calls[0]["json"]["store"] is False
    assert "temperature" not in ping_calls[0]["json"]


def test_v41_production_failover_lock_and_single_port_ui(monkeypatch, tmp_path):
    import json as _json
    import httpx
    from api.services import ai_engine

    monkeypatch.setattr(ai_engine, "CONFIG_PATH", tmp_path / "ai_config.json")
    ai_engine.clear_ai_runtime_caches()
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "GEMINI_MODEL", "RULEBRIDGE_AI_LOCKED"):
        monkeypatch.delenv(env_k, raising=False)

    # 1) الواجهة تُقدّم على نفس البورت (Single-Port Production Deployment)
    root_res = client.get("/")
    assert root_res.status_code == 200
    assert "RULE BRIDGE" in root_res.text

    # 2) اختبار Failover التلقائي من gemini-helium (503 ضغط عالٍ) إلى gemini-3.5-flash-lite (200)
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.TestFailoverKey123456")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-helium")
    monkeypatch.setenv("GEMINI_USE_GOOGLE_SEARCH", "false")

    attempted_models = []
    real_post = httpx.Client.post

    def fake_failover_post(self, url, headers=None, json=None, **kwargs):
        if not str(url).startswith("https://generativelanguage.googleapis.com"):
            return real_post(self, url, headers=headers, json=json, **kwargs)
        m = (json or {}).get("model", "")
        attempted_models.append(m)
        if m == "gemini-helium":
            return httpx.Response(503, json={"error": {"message": "high demand"}}, request=httpx.Request("POST", url))
        payload = {
            "understood_question": "شهادة بيانات سيارة من المرور",
            "category": "paperwork",
            "direct_answer": "تُستخرج شهادة البيانات من وحدة المرور التابع لها ترخيص السيارة.",
            "cases_breakdown": [{"title": "شهادة بيانات لنقل الملكية", "details": "تُقدم مع عقد البيع المسجل."}],
            "required_documents": ["بطاقة الرقم القومي", "رخصة السيارة أو محضر فقد"],
            "steps": ["التوجه لوحدة المرور", "سداد الرسوم واستلام الشهادة"],
            "fees_and_timing": "رسوم رمزية وتُستخرج في نفس اليوم",
            "warnings_and_tips": ["صلاحيتها محدودة عادة 15 يومًا."],
            "official_links": [{"label": "بوابة مصر الرقمية", "url": "https://digital.gov.eg"}],
            "follow_up_questions": ["ما هي خطوات نقل ملكية سيارة؟"],
        }
        return httpx.Response(
            200,
            json={"status": "completed", "steps": [{"type": "model_output", "content": [{"type": "text", "text": _json.dumps(payload, ensure_ascii=False)}]}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.Client, "post", fake_failover_post)
    res = client.post("/api/ai/ask", json={"question": "إزاي أطلع شهادة بيانات عربية من المرور؟"})
    assert res.status_code == 200
    body = res.json()
    assert attempted_models == ["gemini-helium", "gemini-3.5-flash-lite"]
    assert body["engine_used"] == "gemini"
    assert body["model_used"] == "gemini-3.5-flash-lite"
    assert body["is_live_ai"] is True
    assert body["fallback_used"] is False

    # 3) قفل إعدادات الـ AI في وضع الإنتاج (RULEBRIDGE_AI_LOCKED=1)
    monkeypatch.setenv("RULEBRIDGE_AI_LOCKED", "1")
    st_locked = client.get("/api/ai/status").json()
    assert st_locked["config_managed_by_server"] is True
    assert st_locked["can_edit_config"] is False
    lock_resp = client.put("/api/ai/config", json={"provider": "builtin"})
    assert lock_resp.status_code == 403

    # 4) تطبيع روابط Neon PostgreSQL تلقائيًا (مع الحفاظ على SQLite محليًا)
    from api.db import normalize_database_url

    assert normalize_database_url("postgres://u:p@ep-demo.eu-central-1.aws.neon.tech/neondb?sslmode=require").startswith(
        "postgresql+psycopg://u:p@ep-demo"
    )
    assert normalize_database_url("  'postgresql://u:p@host/db?sslmode=require'  ") == (
        "postgresql+psycopg://u:p@host/db?sslmode=require"
    )
    assert normalize_database_url("sqlite:///data/rulebridge.db") == "sqlite:///data/rulebridge.db"

    # 5) التحقق من رمز QR متجاوب (viewBox + quiet zone) ورابط التحقق الإنتاجي /verify/{code}
    ex_submit = client.post(
        "/api/exams/frontend/submit",
        json={
            "candidate_name": "مرشح اختبار QR",
            "candidate_email": "qr-test@rulebridge.eg",
            "answers": {"fe_html_1": 0},
            "verify_origin": "https://rule-bridge.vercel.app",
        },
    )
    assert ex_submit.status_code == 200
    cert_data = ex_submit.json()
    assert 'viewBox="0 0 ' in cert_data["qr_svg"]
    assert cert_data["verify_url"] == f"https://rule-bridge.vercel.app/verify/{cert_data['cert_code']}"
    redir = client.get(f"/verify/{cert_data['cert_code']}")
    assert redir.status_code == 200
    assert f"/#/verify/{cert_data['cert_code']}" in redir.text


def test_v42_rbac_mandatory_auth_gate_and_admin_command_center(monkeypatch):
    # تفعيل بوابة الإلزام بتسجيل الدخول (كما تعمل افتراضيًا في الإنتاج)
    monkeypatch.setenv("RULEBRIDGE_REQUIRE_AUTH", "1")
    monkeypatch.setenv("RULEBRIDGE_AI_PROVIDER", "builtin")

    # 1) بدون تسجيل دخول: أي خدمة محمية ترجع 401
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/meta").json()["auth_required"] is True
    for protected_url in (
        "/api/dashboard",
        "/api/jobs",
        "/api/guide/domains",
        "/api/guide/smart-search?q=كعب عمل",
        "/api/companies",
        "/api/admin/overview",
        "/api/admin/users",
    ):
        r = client.get(protected_url)
        assert r.status_code == 401, f"Expected 401 for guest on {protected_url}, got {r.status_code}"
    assert client.post("/api/ai/ask", json={"question": "كعب عمل"}).status_code == 401
    assert client.post("/api/cv/generate", json={"career_id": "frontend"}).status_code == 401

    # 2) تسجيل مستخدم جديد -> لا يمكن تسجيل نفسه كـ admin (422) ويسمح بـ job_seeker فقط
    bad_reg = client.post(
        "/api/auth/register",
        json={"full_name": "محاولة أدمن", "email": "hack@test.eg", "password": "Password123", "role": "admin"},
    )
    assert bad_reg.status_code == 422

    reg = client.post(
        "/api/auth/register",
        json={"full_name": "كريم يوسف", "email": "kareem.v42@test.eg", "password": "User@12345", "role": "job_seeker"},
    )
    assert reg.status_code == 200
    user_token = reg.json()["token"]
    user_id = reg.json()["user"]["id"]
    u_hdr = {"Authorization": f"Bearer {user_token}"}

    # المستخدم المسجّل يستخدم المنصة بحرية ويتم تسجيل نشاطه تلقائيًا
    assert client.get("/api/jobs", headers=u_hdr).status_code == 200
    assert client.post("/api/ai/ask", headers=u_hdr, json={"question": "تغيير بيانات البطاقة"}).status_code == 200
    assert client.post("/api/cv/generate", headers=u_hdr, json={"career_id": "frontend"}).status_code == 200

    # المستخدم العادي ممنوع من لوحة الأدمن (403)
    assert client.get("/api/admin/overview", headers=u_hdr).status_code == 403
    assert client.get("/api/admin/users", headers=u_hdr).status_code == 403

    # 3) تسجيل دخول الأدمن الرسمي + فحص لوحة الإدارة الشاملة
    admin_login = client.post(
        "/api/auth/login",
        json={"email": "admin@rulebridge.eg", "password": "Admin@RuleBridge2026"},
    )
    assert admin_login.status_code == 200
    assert admin_login.json()["user"]["role"] == "admin"
    a_hdr = {"Authorization": f"Bearer {admin_login.json()['token']}"}

    ov = client.get("/api/admin/overview", headers=a_hdr)
    assert ov.status_code == 200
    kpis = ov.json()["kpis"]
    assert kpis["total_users"] >= 4  # admin + seeker + recruiter + kareem
    assert kpis["admins_count"] >= 1
    assert kpis["active_sessions_count"] >= 2
    assert kpis["total_audit_events"] >= 3

    users_res = client.get("/api/admin/users", headers=a_hdr, params={"q": "kareem.v42"}).json()
    assert users_res["count"] == 1
    k_user = users_res["users"][0]
    assert k_user["login_count"] >= 1
    assert k_user["activity_count"] >= 2

    # تتبع كل ما قام به المستخدم بالتفصيل
    timeline = client.get(f"/api/admin/users/{user_id}/activity", headers=a_hdr).json()
    actions_done = {e["action"] for e in timeline["events"]}
    assert "user_registered" in actions_done
    assert "ai_question_asked" in actions_done
    assert "cv_generated" in actions_done

    # 4) الأدمن يوقف حساب المستخدم -> يتم طرده فورًا (401 على التوكن + 403 عند إعادة الدخول)
    susp = client.patch(f"/api/admin/users/{user_id}", headers=a_hdr, json={"is_active": False})
    assert susp.status_code == 200
    assert susp.json()["is_active"] is False
    assert client.get("/api/jobs", headers=u_hdr).status_code == 401
    relogin = client.post("/api/auth/login", json={"email": "kareem.v42@test.eg", "password": "User@12345"})
    assert relogin.status_code == 403

    # إعادة تفعيل وترقية الصلاحية إلى recruiter + تغيير كلمة المرور من الأدمن والتحقق الفوري من الدخول الجديد
    react = client.patch(
        f"/api/admin/users/{user_id}",
        headers=a_hdr,
        json={"is_active": True, "role": "recruiter", "new_password": "NewPass@2026"},
    )
    assert react.status_code == 200
    assert react.json()["role"] == "recruiter"
    assert client.post("/api/auth/login", json={"email": "kareem.v42@test.eg", "password": "User@12345"}).status_code == 401
    new_login = client.post("/api/auth/login", json={"email": "  KAREEM.V42@TEST.EG ", "password": "NewPass@2026"})
    assert new_login.status_code == 200

    # تغيير كلمة مرور الأدمن نفسه لا يُلغى حتى لو كان RULEBRIDGE_ADMIN_PASSWORD مضبوطًا في البيئة
    monkeypatch.setenv("RULEBRIDGE_ADMIN_PASSWORD", "Admin@RuleBridge2026")
    adm_pwd = client.patch(
        "/api/admin/users/USR-ADMIN-ROOT",
        headers=a_hdr,
        json={"new_password": "SuperAdmin@2026"},
    )
    assert adm_pwd.status_code == 200
    assert client.post("/api/auth/login", json={"email": "admin@rulebridge.eg", "password": "Admin@RuleBridge2026"}).status_code == 401
    adm_new_login = client.post("/api/auth/login", json={"email": "admin@rulebridge.eg", "password": "SuperAdmin@2026"})
    assert adm_new_login.status_code == 200
    # إعادة كلمة مرور الأدمن للافتراضية لسلامة أي اختبارات لاحقة
    client.patch(
        "/api/admin/users/USR-ADMIN-ROOT",
        headers={"Authorization": f"Bearer {adm_new_login.json()['token']}"},
        json={"new_password": "Admin@RuleBridge2026"},
    )

    # منع تكرار البريد الإلكتروني عبر تحديث الملف الشخصي
    dup_prof = client.post(
        "/api/profiles",
        headers=a_hdr,
        json={"profile_id": user_id, "full_name": "كريم يوسف", "email": "admin@rulebridge.eg"},
    )
    assert dup_prof.status_code == 409

    csv_resp = client.get("/api/admin/export-users-csv", headers=a_hdr)
    assert csv_resp.status_code == 200
    assert csv_resp.content.startswith(b"\xef\xbb\xbf")
    assert "kareem.v42@test.eg" in csv_resp.content.decode("utf-8-sig")

    # التحقق العام من شهادة QR متاح بدون تسجيل دخول حتى عند تفعيل Auth Gate!
    ex_res = client.post(
        "/api/exams/frontend/submit",
        headers=a_hdr,
        json={"candidate_name": "كريم", "answers": {"fe_html_1": 0}},
    ).json()
    assert client.get(f"/api/certificates/{ex_res['cert_code']}").status_code == 200


def test_v44_our_team_id_cards_real_qr_and_admin_crud(monkeypatch):
    # صفحة Our Team وملفات الأعضاء متاحة للعامة بدون تسجيل دخول لتمكين مسح الـ QR من الكارنيه المطبوع
    monkeypatch.setenv("RULEBRIDGE_REQUIRE_AUTH", "1")
    team_res = client.get("/api/team", params={"origin": "https://rule-bridge.vercel.app"})
    assert team_res.status_code == 200
    body = team_res.json()
    assert body["count"] >= 5
    slugs = {m["slug"] for m in body["members"]}
    assert {"emad-nagy", "shaza-mohamed", "retaj-eid", "jannat-mohamed", "malak-hamada"}.issubset(slugs)

    # فحص ملف عضو واحد ورمز QR الحقيقي (Vector SVG قابل للمسح + مسار التحويل القصير /team/{slug})
    emad = client.get("/api/team/emad-nagy", params={"origin": "https://rule-bridge.vercel.app"}).json()
    assert emad["name_en"] == "ENG. EMAD NAGY"
    assert emad["name_ar"] == "م. عماد ناجي"
    assert emad["profile_url"] == "https://rule-bridge.vercel.app/team/emad-nagy"
    assert "<svg" in emad["qr_svg"] and "viewBox=" in emad["qr_svg"]
    assert len(emad["skills"]) == 4

    redir = client.get("/team/shaza-mohamed")
    assert redir.status_code == 200
    assert "/#/team/shaza-mohamed" in redir.text

    # التأكد أن ملفات الصور والقالب داخل /team/*.jpg تُقدّم كصور JPEG فعلية وليست HTML!
    tpl_resp = client.get("/team/id-template.jpg")
    assert tpl_resp.status_code == 200
    assert "image/jpeg" in tpl_resp.headers.get("content-type", "")
    emad_img = client.get("/team/emad-nagy.jpg")
    assert emad_img.status_code == 200
    assert "image/jpeg" in emad_img.headers.get("content-type", "")

    # غير الأدمن ممنوع من تعديل فريق العمل (401 للزائر / 403 لغير الأدمن)
    assert client.post("/api/admin/team", json={
        "name_en": "TEST USER", "name_ar": "مستخدم", "title_en": "Dev", "title_ar": "مطور"
    }).status_code == 401

    adm_tok = client.post(
        "/api/auth/login",
        json={"email": "admin@rulebridge.eg", "password": "Admin@RuleBridge2026"},
    ).json()["token"]
    a_hdr = {"Authorization": f"Bearer {adm_tok}"}

    created = client.post(
        "/api/admin/team",
        headers=a_hdr,
        json={
            "slug": "khaled-saad-qa",
            "name_en": "ENG. KHALED SAAD",
            "name_ar": "م. خالد سعد",
            "title_en": "School Director",
            "title_ar": "إدارة المدرسة والمشرف العام",
            "project_role": "الإشراف العام ودعم طلاب مدرسة الأورمان حاسبات بالمعادي.",
            "skills": ["Leadership", "Education", "Mentorship", "Strategy"],
            "sort_order": 99,
        },
    )
    assert created.status_code == 200
    assert created.json()["slug"] == "khaled-saad-qa"
    assert client.delete("/api/admin/team/khaled-saad-qa", headers=a_hdr).status_code == 200


def test_v50_exhibition_live_jobs_ai_course_ai_exam_basic_ats_and_talents(monkeypatch, tmp_path):
    """اختبار شامل لرحلة v5.0 Exhibition Edition: البحث الحي الموثّق، بدائل AI، كورس Playlist، اختبار AI، Basic ATS CV، واستكشاف المواهب."""
    from api.services import ai_engine

    # عزل استدعاءات Gemini الخارجية في الاختبار الآلي ليبقى حتميًا وسريعًا بدون استهلاك حصة
    monkeypatch.setattr(ai_engine, "CONFIG_PATH", tmp_path / "ai_config.json")
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(env_k, raising=False)

    seeker = client.post(
        "/api/auth/register",
        json={
            "full_name": "يوسف محمود النجار",
            "email": "youssef.v50@test.eg",
            "password": "Youssef@123",
            "role": "job_seeker",
            "phone": "01055554444",
            "city": "القاهرة",
            "education_code": "cs_it",
            "skills": ["html_css", "javascript", "react"],
            "linkedin_url": "https://linkedin.com/in/youssef-v50",
            "github_url": "https://github.com/youssef-v50",
        },
    ).json()
    s_hdr = {"Authorization": f"Bearer {seeker['token']}"}

    # 1) بحث حي موثّق عن وظيفة موجودة -> يرجع إعلانات فعلية
    live_ok = client.post(
        "/api/jobs/live-search",
        headers=s_hdr,
        json={"query": "Frontend Developer", "include_external": False},
    )
    assert live_ok.status_code == 200
    live_data = live_ok.json()
    assert live_data["found_exact"] is True
    assert live_data["total_count"] >= 1
    assert all(j.get("verified_live") is True for j in live_data["jobs"])

    # 2) بحث عن مجال غير موجود حاليًا -> صدق كامل (0 إعلانات عشوائية) + 3 بدائل قريبة
    live_empty = client.post(
        "/api/jobs/live-search",
        headers=s_hdr,
        json={"query": "خبير زراعة في المريخ 2099", "include_external": False},
    )
    assert live_empty.status_code == 200
    empty_data = live_empty.json()
    assert empty_data["found_exact"] is False
    assert empty_data["total_count"] == 0
    assert empty_data["jobs"] == []
    assert len(empty_data["alternatives"]) == 3
    assert empty_data["no_results_message"]

    # 3) توليد خارطة كورس تأهيلي + قائمة تشغيل يوتيوب مرتّبة (Playlist)
    course_res = client.post(
        "/api/ai/course-roadmap",
        headers=s_hdr,
        json={
            "job_title": "Frontend Developer",
            "required_skills": ["HTML5", "CSS3", "JavaScript", "React"],
            "level": "beginner",
            "fetch_live_youtube": False,
        },
    )
    assert course_res.status_code == 200
    pl = course_res.json()
    assert pl["playlist_id"].startswith("PL-")
    assert pl["modules_count"] >= 3
    assert all(len(m.get("videos") or []) >= 1 for m in pl["modules"])

    # 4) توليد اختبار واقعي مبني على وحدات الكورس (بدون تسريب correct_idx!)
    gen_res = client.post(
        "/api/ai/generate-exam",
        headers=s_hdr,
        json={
            "job_title": "Cloud Solutions Architect",
            "course_modules": [m["title_ar"] for m in pl["modules"]],
            "num_questions": 6,
        },
    )
    assert gen_res.status_code == 200
    exam = gen_res.json()
    assert exam["exam_id"].startswith("AIEX-")
    assert exam["total_questions"] == 6
    assert all("correct_idx" not in q for q in exam["questions"])

    # استخراج الإجابات الصحيحة من السجل في قاعدة الاختبار لتجربة اجتياز 100%
    from api.db import SessionLocal
    from api.models import GeneratedExam
    import json as _json

    with SessionLocal() as db:
        row = db.get(GeneratedExam, exam["exam_id"])
        stored_qs = _json.loads(row.questions_json)
        correct_answers = {q["qid"]: q["correct_idx"] for q in stored_qs}

    # 5) تصحيح اختبار الـ AI وإصدار شهادة QR حقيقية
    sub_res = client.post(
        f"/api/ai/exams/{exam['exam_id']}/submit",
        headers=s_hdr,
        json={
            "candidate_name": "يوسف محمود النجار",
            "candidate_email": "youssef.v50@test.eg",
            "profile_id": seeker["user"]["id"],
            "answers": correct_answers,
            "verify_origin": "https://rule-bridge.vercel.app",
        },
    )
    assert sub_res.status_code == 200
    cert = sub_res.json()
    assert cert["cert_code"].startswith("RB-CERT-")
    assert cert["passed"] is True
    assert cert["percentage"] == 100
    assert "<svg" in cert["qr_svg"]

    # 6) توليد Basic ATS CV وإدراج نتيجة اختبار الـ AI تلقائيًا
    cv_res = client.post(
        "/api/cv/generate",
        headers=s_hdr,
        json={
            "profile_id": seeker["user"]["id"],
            "career_id": "frontend",
            "custom_job_title": "Cloud Solutions Architect",
            "language": "en",
            "template": "basic_ats",
            "verify_origin": "https://rule-bridge.vercel.app",
        },
    )
    assert cv_res.status_code == 200
    cv_body = cv_res.json()
    assert cv_body["template"] == "basic_ats"
    assert cv_body["target_title"] == "Cloud Solutions Architect"
    cert_codes_in_cv = [c["cert_code"] for c in cv_body["cv"]["verified_certificates"]]
    assert cert["cert_code"] in cert_codes_in_cv

    # 7) استكشاف المواهب لمسؤول التوظيف (ممنوع على باحث العمل 403 ومفتوح لمسؤول التوظيف 200)
    assert client.get("/api/recruiter/talents", headers=s_hdr).status_code == 403
    hr_tok = client.post(
        "/api/auth/login",
        json={"email": "hr@paymob-demo.eg", "password": "Recruiter@123"},
    ).json()["token"]
    hr_hdr = {"Authorization": f"Bearer {hr_tok}"}
    tal_res = client.get("/api/recruiter/talents", headers=hr_hdr, params={"verified_only": "true"})
    assert tal_res.status_code == 200
    tal_data = tal_res.json()
    assert tal_data["count"] >= 1
    found_youssef = [t for t in tal_data["talents"] if t["email"] == "youssef.v50@test.eg"]
    assert found_youssef and found_youssef[0]["best_exam_percent"] == 100
    assert found_youssef[0]["github_url"] == "https://github.com/youssef-v50"

    # 8) فحص Cache-Control لأصول الواجهة الثابتة لسرعة التحميل على Vercel CDN
    css_resp = client.get("/styles.css")
    assert css_resp.status_code == 200
    assert "max-age=" in css_resp.headers.get("cache-control", "")


def test_v60_user_avatar_upload_validation_and_persistence():
    # 1) غير مسجل -> 401
    assert client.post("/api/profiles/me/avatar", json={"avatar_url": ""}).status_code == 401

    # 2) تسجيل مستخدم جديد ورفع صورة JPEG Data URL صالحة
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "ندى طارق الشافعي",
            "email": "nada.avatar.v60@test.eg",
            "password": "AvatarPass@123",
            "role": "job_seeker",
            "city": "القاهرة",
            "skills": ["react", "typescript"],
        },
    ).json()
    hdr = {"Authorization": f"Bearer {reg['token']}"}
    assert reg["user"]["avatar_url"] == ""

    sample_jpeg = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=="
    up = client.post("/api/profiles/me/avatar", headers=hdr, json={"avatar_url": sample_jpeg})
    assert up.status_code == 200
    assert up.json()["avatar_url"] == sample_jpeg

    # 3) الثبات في /api/auth/me و /api/recruiter/talents و /api/admin/users
    me = client.get("/api/auth/me", headers=hdr)
    assert me.status_code == 200
    assert me.json()["avatar_url"] == sample_jpeg

    hr_tok = client.post(
        "/api/auth/login",
        json={"email": "hr@paymob-demo.eg", "password": "Recruiter@123"},
    ).json()["token"]
    talents = client.get("/api/recruiter/talents", headers={"Authorization": f"Bearer {hr_tok}"}).json()["talents"]
    matched = [t for t in talents if t["email"] == "nada.avatar.v60@test.eg"]
    assert matched and matched[0]["avatar_url"] == sample_jpeg

    # 4) رفض الصيغ غير الآمنة (SVG / JavaScript XSS) بـ 422
    bad_svg = client.post(
        "/api/profiles/me/avatar",
        headers=hdr,
        json={"avatar_url": "data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9YWxlcnQoMSk+PC9zdmc+"},
    )
    assert bad_svg.status_code == 422

    bad_js = client.post(
        "/api/profiles/me/avatar",
        headers=hdr,
        json={"avatar_url": "javascript:alert(1)"},
    )
    assert bad_js.status_code == 422

    # 5) حذف الصورة الشخصية وإعادتها فارغة بنجاح
    cleared = client.post("/api/profiles/me/avatar", headers=hdr, json={"avatar_url": ""})
    assert cleared.status_code == 200
    assert cleared.json()["avatar_url"] == ""
    assert client.get("/api/auth/me", headers=hdr).json()["avatar_url"] == ""


def test_v61_nova_voice_recruiter_agent_end_to_end():
    # 1) تسجيل مستخدم كفيف / ذوي همم لتجربة NOVA الكاملة (بحث + تقديم صوتي حقيقي + أوراق رسمية)
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "كريم طارق محمود",
            "email": "karim.nova.v61@test.eg",
            "password": "NovaPass@123",
            "role": "job_seeker",
            "city": "القاهرة",
            "skills": ["html_css", "javascript", "qa"],
            "is_pwd": True,
        },
    ).json()
    hdr = {"Authorization": f"Bearer {reg['token']}"}

    # 2) ترحيب NOVA باسم المستخدم وفريق Easy Way
    greet = client.post("/api/ai/nova/chat", headers=hdr, json={"message": "أهلاً يا نوفا"})
    assert greet.status_code == 200
    gdata = greet.json()
    assert gdata["intent"] == "greeting"
    assert "كريم" in gdata["reply_text"]
    assert "Easy Way" in gdata["reply_text"]
    assert gdata["speech_text"]

    # 3) سؤال صوتي عن وظائف ذوي الهمم -> يعرض وظائف حقيقية مخصصة لذوي الهمم فقط
    pwd_res = client.post(
        "/api/ai/nova/chat",
        headers=hdr,
        json={"message": "عايز وظائف لذوي الهمم والمكفوفين"},
    )
    assert pwd_res.status_code == 200
    pdata = pwd_res.json()
    assert pdata["intent"] == "search_jobs"
    assert len(pdata["jobs"]) >= 1
    assert all(j["is_pwd_friendly"] is True for j in pdata["jobs"])

    # 4) أمر صوتي مباشر للتقديم على الوظيفة الأولى -> ينفّذ تقديمًا فعليًا في قاعدة البيانات!
    apply_res = client.post(
        "/api/ai/nova/chat",
        headers=hdr,
        json={
            "message": "قدّم لي على الوظيفة الأولى",
            "last_jobs": pdata["jobs"],
        },
    )
    assert apply_res.status_code == 200
    adata = apply_res.json()
    assert adata["intent"] == "apply_job"
    assert adata["mood"] == "happy"
    assert adata["applied_application"]["id"].startswith("JAPP-")
    assert adata["applied_application"]["job_id"] == pdata["jobs"][0]["id"]

    # تكرار نفس الأمر الصوتي على نفس الوظيفة يُبلغ المستخدم بلطف دون خطأ 500
    dup_apply = client.post(
        "/api/ai/nova/chat",
        headers=hdr,
        json={
            "message": "قدّم لي على الأولى",
            "last_jobs": pdata["jobs"],
        },
    )
    assert dup_apply.status_code == 200
    assert "بالفعل" in dup_apply.json()["reply_text"]

    # 5) سؤال صوتي عن الأوراق الرسمية (كعب عمل) -> يرجع المستندات والخط الساخن
    doc_res = client.post("/api/ai/nova/chat", headers=hdr, json={"message": "عايز أعرف ورق كعب العمل"})
    assert doc_res.status_code == 200
    ddata = doc_res.json()
    assert ddata["intent"] == "official_docs"
    assert ddata["official_doc"] is not None
    assert ddata["official_doc"]["hotline"] == "19468"

    # 6) سؤال صوتي عن كورس تأهيلي + فحص أصل صورة NOVA وملف nova.js على الخادم
    course_res = client.post("/api/ai/nova/chat", headers=hdr, json={"message": "اعملي كورس تأهيلي لـ Frontend"})
    assert course_res.status_code == 200
    assert course_res.json()["action"]["type"] == "open_course"

    assert client.get("/nova.js").status_code == 200
    assert client.get("/assets/nova-avatar.jpg").status_code == 200


def test_v62_nova_live_tool_executor_and_endpoints():
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "سارة أحمد حسن",
            "email": "sara.novalive.v62@test.eg",
            "password": "NovaLive@123",
            "role": "job_seeker",
            "city": "القاهرة",
            "skills": ["react", "javascript"],
            "is_pwd": True,
        },
    ).json()
    hdr = {"Authorization": f"Bearer {reg['token']}"}

    # 1) أداة البحث الحقيقي التي يستدعيها Gemini Live عبر DataChannel
    t_search = client.post(
        "/api/ai/nova/tool",
        headers=hdr,
        json={"tool_name": "search_real_jobs", "arguments": {"query": "ذوي الهمم", "pwd_only": True}},
    )
    assert t_search.status_code == 200
    s_out = t_search.json()
    assert s_out["tool_result"]["found"] is True
    jobs = s_out["ui_payload"]["jobs"]
    assert len(jobs) >= 1 and all(j["is_pwd_friendly"] is True for j in jobs)

    # 2) أداة التقديم الفعلي بالصوت على الوظيفة رقم 1
    t_apply = client.post(
        "/api/ai/nova/tool",
        headers=hdr,
        json={"tool_name": "apply_to_job", "arguments": {"job_rank": 1}, "last_jobs": jobs},
    )
    assert t_apply.status_code == 200
    a_out = t_apply.json()
    assert a_out["tool_result"]["ok"] is True
    assert a_out["tool_result"]["application_id"].startswith("JAPP-")

    # 3) أداة حالة الطلبات والشهادات
    t_status = client.post(
        "/api/ai/nova/tool",
        headers=hdr,
        json={"tool_name": "get_my_status", "arguments": {}},
    )
    assert t_status.status_code == 200
    assert t_status.json()["tool_result"]["applications_count"] >= 1

    # 4) أداة الأوراق الرسمية المصرية
    t_docs = client.post(
        "/api/ai/nova/tool",
        headers=hdr,
        json={"tool_name": "get_official_docs", "arguments": {"query": "نموذج 111"}},
    )
    assert t_docs.status_code == 200
    assert t_docs.json()["tool_result"]["found"] is True
    assert t_docs.json()["tool_result"]["hotline"] == "15344"

    # 5) أداة فتح كورس تأهيلي
    t_feat = client.post(
        "/api/ai/nova/tool",
        headers=hdr,
        json={"tool_name": "open_platform_feature", "arguments": {"feature": "course", "job_title": "Flutter Developer"}},
    )
    assert t_feat.status_code == 200
    assert t_feat.json()["ui_payload"]["action"]["type"] == "open_course"


def test_v63_blind_voice_exam_qr_cert_and_auto_attach_apply():
    # 1) تسجيل مستخدم كفيف
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "عماد ناجي — مستخدم كفيف",
            "email": "emad.blind.v63@test.eg",
            "password": "BlindVoice@123",
            "role": "job_seeker",
            "city": "القاهرة",
            "skills": ["html_css", "javascript", "react"],
            "is_pwd": True,
        },
    ).json()
    hdr = {"Authorization": f"Bearer {reg['token']}"}

    # 2) طلب عام بالعامية "اظهرلي الوظايف في الشات" -> لا يعيد 0 أبدًا ويُرجع وظائف حقيقية مع اسم الموقع والشركة
    s_res = client.post(
        "/api/ai/nova/tool",
        headers=hdr,
        json={"tool_name": "search_real_jobs", "arguments": {"query": "اظهرلي الوظايف في الشات"}},
    )
    assert s_res.status_code == 200
    s_data = s_res.json()
    assert s_data["tool_result"]["found"] is True
    jobs = s_data["ui_payload"]["jobs"]
    assert len(jobs) >= 1
    assert jobs[0]["platform_label"]
    assert s_data["tool_result"]["jobs"][0]["platform"]

    # 3) بدء الاختبار الصوتي الكامل للوظيفة الأولى
    ex_start = client.post(
        "/api/ai/nova/tool",
        headers=hdr,
        json={"tool_name": "start_voice_exam", "arguments": {"job_rank": 1}, "last_jobs": jobs},
    )
    assert ex_start.status_code == 200
    st_body = ex_start.json()
    assert st_body["tool_result"]["ok"] is True
    exam_id = st_body["tool_result"]["exam_id"]
    assert exam_id.startswith("VEX-")
    total_q = st_body["tool_result"]["total_questions"]
    assert total_q == 4
    assert len(st_body["tool_result"]["current_question"]["options"]) == 4

    # قراءة الإجابات الصحيحة من جدول GeneratedExam لتجربة النجاح 100% بالصوت
    from api.db import SessionLocal
    from api.models import GeneratedExam
    import json as _json

    with SessionLocal() as db:
        row = db.get(GeneratedExam, exam_id)
        correct_list = [int(q["correct_idx"]) for q in _json.loads(row.questions_json)]

    # 4) الإجابة صوتيًا على الأسئلة الأربعة واحدًا تلو الآخر
    last_resp = None
    for idx, c_ans in enumerate(correct_list, start=1):
        ans_res = client.post(
            "/api/ai/nova/tool",
            headers=hdr,
            json={
                "tool_name": "answer_voice_exam_question",
                "arguments": {"exam_id": exam_id, "selected_option_index": c_ans, "question_number": idx},
                "last_jobs": jobs,
                "active_exam_id": exam_id,
                "verify_origin": "https://rule-bridge.vercel.app",
            },
        )
        assert ans_res.status_code == 200
        last_resp = ans_res.json()
        if idx < total_q:
            assert last_resp["tool_result"]["exam_finished"] is False
            assert last_resp["tool_result"]["next_question"]["question_number"] == idx + 1

    # 5) التأكد من إصدار شهادة QR حقيقية 100% في قاعدة البيانات
    assert last_resp is not None
    assert last_resp["tool_result"]["exam_finished"] is True
    assert last_resp["tool_result"]["passed"] is True
    assert last_resp["tool_result"]["percentage"] == 100
    cert_code = last_resp["tool_result"]["cert_code"]
    assert cert_code.startswith("RB-CERT-")
    assert "<svg" in last_resp["ui_payload"]["voice_exam"]["certificate"]["qr_svg"]

    # 6) التقديم الصوتي على نفس الوظيفة يرفق شهادة الـ QR الجديدة تلقائيًا!
    ap_res = client.post(
        "/api/ai/nova/tool",
        headers=hdr,
        json={"tool_name": "apply_to_job", "arguments": {"job_rank": 1}, "last_jobs": jobs},
    )
    assert ap_res.status_code == 200
    ap_data = ap_res.json()
    assert ap_data["tool_result"]["ok"] is True
    assert cert_code in ap_data["tool_result"]["cert_codes"]

    # 7) معرفة NOVA الكاملة بأعضاء فريق Easy Way Development Team وعرض بطاقاتهم
    tm_res = client.post("/api/ai/nova/tool", headers=hdr, json={"tool_name": "get_team_members", "arguments": {}})
    assert tm_res.status_code == 200
    tm_data = tm_res.json()
    assert tm_data["tool_result"]["count"] >= 5
    names_ar = {m["name_ar"] for m in tm_data["ui_payload"]["team_members"]}
    assert {"م. عماد ناجي", "شذى محمد", "ريتاج عيد", "جنات محمد", "ملك حماده"}.issubset(names_ar)


def test_v64_gemini_multi_key_failover_rotation(monkeypatch, tmp_path):
    import base64 as _b64
    import httpx
    from api.db import SessionLocal
    from api.services import ai_engine, nova

    monkeypatch.setattr(ai_engine, "CONFIG_PATH", tmp_path / "ai_config.json")
    for env_k in ("GEMINI_API_KEYS", "GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_BACKUP", "GOOGLE_API_KEY"):
        monkeypatch.delenv(env_k, raising=False)
    ai_engine.clear_ai_runtime_caches()
    nova._TTS_CACHE.clear()

    pro_key = "AQ.MockProKeyPrimary1111"
    backup_key = "AQ.MockBackupKeySecondary2222"
    monkeypatch.setenv("GEMINI_API_KEYS", f"{pro_key}, {backup_key}")

    st = ai_engine.get_ai_status(check_ollama=False)
    assert st["gemini_configured"] is True
    assert st["gemini_key_count"] == 2
    assert st["gemini_multi_key_enabled"] is True
    assert st["gemini_key_preview"] == "AQ.M...1111"
    assert pro_key not in str(st)
    assert backup_key not in str(st)

    seen_keys = []

    class _FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, headers=None, json=None):
            k = (headers or {}).get("x-goog-api-key", "")
            seen_keys.append((url, k))
            # محاكاة انتهاء حصة المفتاح الأول (429) ليتحول تلقائيًا إلى المفتاح الثاني!
            if k == pro_key:
                return _FakeResp(429, {"error": {"message": "RESOURCE_EXHAUSTED"}})
            if url.endswith("/auth_tokens"):
                return _FakeResp(200, {"auth_token": "ephem_tok_backup_ok", "expires_at": "2030-01-01T00:00:00Z"})
            if (json or {}).get("response_format", {}).get("type") == "audio":
                return _FakeResp(
                    200,
                    {
                        "steps": [
                            {
                                "content": [
                                    {
                                        "type": "audio",
                                        "mime_type": "audio/wav",
                                        "data": _b64.b64encode(b"RIFFWAVE").decode("ascii"),
                                    }
                                ]
                            }
                        ]
                    },
                )
            return _FakeResp(200, {"id": "inter_backup_live_1"})

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    # 1) جلسة Gemini Live الصوتية تنتقل تلقائيًا للمفتاح الاحتياطي عند 429 بدون أي خطأ للمستخدم
    with SessionLocal() as db:
        live_out = nova.create_nova_live_session(db, voice_gender="male")
    assert live_out["interaction_id"] == "inter_backup_live_1"
    assert live_out["auth_token"] == "ephem_tok_backup_ok"
    assert any(k == pro_key for _, k in seen_keys)
    assert any(k == backup_key for _, k in seen_keys)

    # 2) الآن المفتاح الأول في فترة تهدئة، فالطلب التالي (TTS) يذهب مباشرة للمفتاح الثاني السليم فورًا!
    pool_after, _ = ai_engine.get_gemini_runtime_key_pool()
    assert pool_after[0] == backup_key
    raw_audio, mime = nova.synthesize_nova_tts("أهلا بيك يا عماد في رول بريدج", voice_gender="male")
    assert raw_audio == b"RIFFWAVE"
    assert mime == "audio/wav"

    ai_engine.clear_ai_runtime_caches()


def test_v65_nova_loud_male_voice_wav_normalizer_and_barge_in():
    import io as _io
    import math as _math
    import struct as _struct
    import wave as _wave
    from api.db import SessionLocal
    from api.services import nova

    # 1) التأكد من ترقية الصوت الرجالي إلى الصوت المصري الجهوري ar-eg-advisor-6
    assert nova.NOVA_VOICES["male"]["id"] == "ar-eg-advisor-6"

    # 2) التحقق من تطبيع شدة الصوت WAV: رفع ملف صوتي هادئ (-25 dBFS) لمستوى واضح (~-14 dBFS) بلا تشويش
    sr = 16000
    n_samples = 4000
    quiet_amp = 2200  # ~ -23.5 dBFS
    samples = [int(quiet_amp * _math.sin(2.0 * _math.pi * 440.0 * i / sr)) for i in range(n_samples)]
    buf = _io.BytesIO()
    with _wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(_struct.pack(f"<{n_samples}h", *samples))
    quiet_wav = buf.getvalue()

    boosted_wav = nova._normalize_wav_loudness(quiet_wav, "audio/wav", target_dbfs=-14.0)
    with _wave.open(_io.BytesIO(boosted_wav), "rb") as wf2:
        out_samples = _struct.unpack(f"<{wf2.getnframes()}h", wf2.readframes(wf2.getnframes()))
    rms_before = _math.sqrt(sum(s * s for s in samples) / n_samples)
    rms_after = _math.sqrt(sum(s * s for s in out_samples) / len(out_samples))
    assert rms_after > rms_before * 2.0
    assert max(abs(s) for s in out_samples) <= 32767

    # 3) التأكد من وجود تعليمات المتابعة الصوتية (منع الصمت أثناء البحث) والمقاطعة في الـ System Instruction
    with SessionLocal() as db:
        sys_inst = nova.build_nova_system_instruction(None, db=db, for_live_voice=True)
        assert "خليك معايا" in sys_inst
        assert "مقاطعة" in sys_inst or "قاطعك" in sys_inst

        # 4) بحث سريع في قاعدة البيانات المحلية أولاً بدون تعليق على مواقع خارجية
        fast_out = nova.execute_nova_tool(db, tool_name="search_real_jobs", arguments={"query": "Frontend"})
        assert fast_out["tool_result"]["found"] is True
        assert len(fast_out["ui_payload"]["jobs"]) >= 1


def test_v70_nova4_cognitive_router_persistent_memory_and_sse_streaming():
    import json as _json
    from api.db import SessionLocal
    from api.services import nova, nova_memory

    # 1) موجّه الموديلات الذكي (Smart Cognitive Router)
    assert nova.classify_nova_task_tier("أهلاً يا نوفا", "auto") == "fast"
    assert nova.classify_nova_task_tier("اظهرلي الوظائف المتاحة", "auto") == "fast"
    assert nova.classify_nova_task_tier("اعمل لي خطة تطوير ومقارنة بين Frontend وBackend للإنترفيو", "auto") == "deep"
    assert nova.classify_nova_task_tier("أهلاً", "deep") == "deep"
    assert nova.classify_nova_task_tier("قارن بين المسارات بالتفصيل", "fast") == "fast"

    # 2) تسجيل مستخدم وتجربة الذاكرة المهنية الدائمة CRUD + حماية البيانات الحساسة
    email = "nova4.memory@rulebridge.eg"
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "سلمى طارق", "email": email, "password": "Password123!", "role": "job_seeker"},
    )
    if reg.status_code == 201:
        tok = reg.json()["token"]
    else:
        tok = client.post("/api/auth/login", json={"email": email, "password": "Password123!"}).json()["token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    # إضافة معلومة يدويًا + التحقق من حجب الرقم القومي ورفض كلمات المرور
    m_add = client.post(
        "/api/ai/nova/memories",
        headers=hdr,
        json={"category": "goal", "memory_key": "career_goal", "content": "أستهدف وظيفة Frontend React أونلاين ورقمي 29901011234567"},
    )
    assert m_add.status_code == 200
    saved_item = m_add.json()["saved"]
    assert "[رقم محجوب]" in saved_item["content"]
    assert "29901011234567" not in saved_item["content"]

    m_bad = client.post(
        "/api/ai/nova/memories",
        headers=hdr,
        json={"category": "fact", "content": "الباسورد بتاعي هو Secret123"},
    )
    assert m_bad.status_code == 422

    # 3) أداة save_user_memory داخل مكالمة NOVA الحية
    t_res = client.post(
        "/api/ai/nova/tool",
        headers=hdr,
        json={
            "tool_name": "save_user_memory",
            "arguments": {"category": "salary", "memory_key": "target_salary", "content": "الراتب المستهدف 18 ألف جنيه"},
        },
    )
    assert t_res.status_code == 200
    assert t_res.json()["tool_result"]["ok"] is True

    # التحقق من حقن الذاكرة الدائمة داخل System Instruction لـ NOVA
    with SessionLocal() as db:
        from api.models import UserProfile
        from sqlalchemy import select as _sel

        u = db.scalar(_sel(UserProfile).where(UserProfile.email == email))
        sys_prompt = nova.build_nova_system_instruction(u, db=db, for_live_voice=True)
        assert "الذاكرة المهنية الدائمة" in sys_prompt
        assert "18 ألف جنيه" in sys_prompt

    # 4) التحقق من البث الحي كلمة بكلمة SSE (POST /api/ai/nova/chat-stream) + الاستخراج التلقائي للذاكرة
    sse_res = client.post(
        "/api/ai/nova/chat-stream",
        headers=hdr,
        json={"message": "افتكر إني عايز شغل أونلاين فقط براتب 20000", "reasoning_mode": "auto"},
    )
    assert sse_res.status_code == 200
    assert "text/event-stream" in sse_res.headers.get("content-type", "")
    raw_sse = sse_res.text
    assert "event: meta" in raw_sse
    assert "event: delta" in raw_sse
    assert "event: done" in raw_sse

    # التحقق من حفظ الذاكرة تلقائيًا وإمكانية حذفها
    mem_list = client.get("/api/ai/nova/memories", headers=hdr).json()
    assert mem_list["count"] >= 2
    del_id = mem_list["items"][0]["id"]
    del_res = client.delete(f"/api/ai/nova/memories/{del_id}", headers=hdr)
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True







