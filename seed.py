"""
تحميل البيانات التجريبية.

مهم: السكربت ده بيكلم الـ API نفسه (HTTP)، ومبيكتبش في قاعدة البيانات مباشرة.
يعني البيانات بتدخل بنفس الطريق اللي أي مستخدم أو تطبيق تاني بيدخل منه.

الاستخدام:
    python seed.py
    python seed.py --reset        (يمسح البيانات الأول — لازم السيرفر يشتغل بوضع التجربة)
"""

from __future__ import annotations

import argparse
import sys
import time

import httpx

from api.seed_data import APPLICATIONS, CHECKLISTS, DEPENDENCIES, RULES

DEFAULT_API = "http://127.0.0.1:8000"

try:
    sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
except Exception:
    pass


def wait_for_api(client: httpx.Client, tries: int = 20) -> None:
    for attempt in range(tries):
        try:
            response = client.get("/api/health", timeout=2)
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    print("[ERROR] Cannot reach API. Start `python run_api.py` in another window first.")
    sys.exit(1)


def create_rule(client: httpx.Client, spec: dict) -> None:
    first = spec["versions"][0]
    response = client.post(
        "/api/rules",
        json={"domain": spec["domain"], "rule_id": spec["rule_id"], "version": first["version"]},
    )
    if response.status_code >= 400:
        print(f"  [ERR] {spec['rule_id']}: {response.text}")
        return

    detail = response.json()
    version = detail["versions"][0]
    apply_state(client, spec["rule_id"], version["id"], first["state"], 1)

    for index, item in enumerate(spec["versions"][1:], start=2):
        response = client.post(f"/api/rules/{spec['rule_id']}/versions", json=item["version"])
        if response.status_code >= 400:
            print(f"  [ERR] {spec['rule_id']} v{index}: {response.text}")
            continue
        detail = response.json()
        version = next(v for v in detail["versions"] if v["version_no"] == index)
        apply_state(client, spec["rule_id"], version["id"], item["state"], index)

    print(f"  [OK] {spec['rule_id']} ({spec['domain']}, {len(spec['versions'])} version(s))")


def apply_state(client: httpx.Client, rule_id: str, version_id: int, state: str, version_no: int) -> None:
    if state == "approved":
        resp = client.post(
            f"/api/versions/{version_id}/approve",
            json={"actor": "مراجع البيانات التجريبية", "note": "اعتماد بيانات تجريبية للعرض"},
        )
        if resp.status_code >= 400:
            print(f"    [ERR] approve {rule_id} v{version_no}: {resp.text}")
    elif state == "rejected":
        resp = client.post(
            f"/api/versions/{version_id}/reject",
            json={"actor": "مراجع البيانات التجريبية", "note": "مصدر غير كافٍ — مرفوض"},
        )
        if resp.status_code >= 400:
            print(f"    [ERR] reject {rule_id} v{version_no}: {resp.text}")
    else:
        print(f"    - {rule_id} v{version_no} left pending review")


def main() -> None:
    parser = argparse.ArgumentParser(description="Load RULE BRIDGE sample data via API")
    parser.add_argument("--api", default=DEFAULT_API, help="API base URL")
    parser.add_argument("--reset", action="store_true", help="Reset database before seeding")
    args = parser.parse_args()

    with httpx.Client(base_url=args.api, timeout=30) as client:
        wait_for_api(client)

        if args.reset:
            response = client.post("/api/admin/reset")
            if response.status_code == 403:
                print("[ERROR] Database reset is locked. Start the API in dev mode:")
                print("    python run_api.py --dev")
                sys.exit(1)
            print("- Database cleared, starting fresh")

        existing = client.get("/api/rules").json()
        if existing and not args.reset:
            print(f"- {len(existing)} rules already exist. Use --reset to reload.")
            sys.exit(0)

        print("\n1) Rules & Versions")
        for spec in RULES:
            create_rule(client, spec)

        print("\n2) Dependencies")
        for dep in DEPENDENCIES:
            response = client.post("/api/dependencies", json=dep)
            if response.status_code >= 400:
                print(f"  [ERR] {dep['dependent_rule_id']} -> {dep['prerequisite_rule_id']}: {response.text}")
        print(f"  [OK] {len(DEPENDENCIES)} dependencies")

        print("\n3) Service Checklists")
        for item in CHECKLISTS:
            resp = client.post("/api/checklists", json=item)
            if resp.status_code >= 400:
                print(f"  [ERR] {item['doc_key']}: {resp.text}")
        print(f"  [OK] {len(CHECKLISTS)} checklist items")

        print("\n4) Sample Applications")
        for item in APPLICATIONS:
            payload = dict(item)
            payload.setdefault("is_sample", True)
            response = client.post("/api/applications", json=payload)
            if response.status_code >= 400:
                print(f"  [ERR] application ({item['rule_id']}): {response.text}")
            else:
                print(f"  [OK] {response.json()['id']} ({item['rule_id']})")

        stats = client.get("/api/stats").json()
        print("\nSeed completed:")
        print(f"  Rules           : {stats['rules_total']}")
        print(f"  Pending reviews : {stats['pending_reviews']}")
        print(f"  Conflicts       : {stats['conflicts']}")
        print(f"  Gaps            : {stats['gaps']}")
        print(f"  Applications    : {stats['applications_total']}")
        print(f"  Audit events    : {stats['audit_events']}")


if __name__ == "__main__":
    main()
