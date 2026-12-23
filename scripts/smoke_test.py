#!/usr/bin/env python
"""
Smoke test for deployed TakeMyTicket instance behind Yandex ALB.
Verifies /health, /health/ready, main page, static MIME types, and full CRUD via organizer flow.
"""
from __future__ import annotations

import argparse
import re
import sys
import uuid

import requests


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test TakeMyTicket deployment")
    parser.add_argument("--base-url", required=True, help="ALB base URL, e.g. http://158.160.x.x")
    parser.add_argument("--email", default="organizer@takemyticket.local")
    parser.add_argument("--password", default="ChangeMe123!")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    session = requests.Session()

    # 1. Health checks
    for path in ("/health", "/health/ready"):
        r = session.get(f"{base}{path}", timeout=10)
        assert r.status_code == 200, f"{path} failed: {r.status_code} {r.text}"
        print(f"[OK] {path} -> {r.json()}")

    # 2. Main page & CSS static asset MIME type
    r = session.get(f"{base}/", timeout=10)
    assert r.status_code == 200, f"/ failed: {r.status_code}"
    css_match = re.search(r'href="([^"]*app\.css[^"]*)"', r.text)
    assert css_match, "Could not find app.css link in HTML"
    css_url = css_match.group(1)
    if css_url.startswith("/"):
        css_url = f"{base}{css_url}"
    css_resp = session.get(css_url, timeout=10)
    assert css_resp.status_code == 200, f"CSS failed: {css_url} -> {css_resp.status_code}"
    ct = css_resp.headers.get("Content-Type", "")
    assert "text/css" in ct, f"Unexpected CSS Content-Type: {ct}"
    print(f"[OK] Static CSS {css_url} -> Content-Type: {ct}")

    # 3. Login as organizer and test Event CRUD
    login_page = session.get(f"{base}/organizer/login/", timeout=10)
    csrf_m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', login_page.text)
    assert csrf_m, "CSRF token missing on login page"
    r = session.post(
        f"{base}/organizer/login/",
        data={
            "csrfmiddlewaretoken": csrf_m.group(1),
            "email": args.email,
            "password": args.password,
        },
        headers={"Referer": f"{base}/organizer/login/"},
        timeout=10,
    )
    assert r.status_code == 200 and "Кабинет организатора" in r.text, "Organizer login failed"
    print("[OK] Organizer login succeeded")

    slug = f"smoke-{uuid.uuid4().hex[:8]}"
    new_page = session.get(f"{base}/organizer/events/new/", timeout=10)
    csrf_m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', new_page.text)
    r = session.post(
        f"{base}/organizer/events/new/",
        data={
            "csrfmiddlewaretoken": csrf_m.group(1),
            "title": f"Smoke Test Event {slug}",
            "slug": slug,
            "category": "meetup",
            "venue": "Online / Yandex Cloud",
            "starts_at": "2027-01-15T18:00",
            "capacity": "25",
            "status": "PUBLISHED",
            "description": "Smoke test event created by scripts/smoke_test.py",
        },
        headers={"Referer": f"{base}/organizer/events/new/"},
        timeout=15,
    )
    assert r.status_code == 200 and slug in r.text, "Event Create failed"
    print(f"[OK] CRUD Create event ({slug})")

    # 4. Read public page & register participant
    ev_page = session.get(f"{base}/events/{slug}/", timeout=10)
    assert ev_page.status_code == 200, "Event Read failed"
    csrf_m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', ev_page.text)
    reg_resp = session.post(
        f"{base}/events/{slug}/register/",
        data={
            "csrfmiddlewaretoken": csrf_m.group(1),
            "full_name": "Тестовый Участник",
            "email": f"smoke+{slug}@example.org",
            "comment": "Smoke check",
        },
        headers={"Referer": f"{base}/events/{slug}/"},
        timeout=15,
    )
    assert reg_resp.status_code == 200 and "TMT-" in reg_resp.text, "Ticket registration failed"
    print("[OK] Ticket issued with QR code")

    # 5. Delete created event via organizer dashboard
    dash = session.get(f"{base}/organizer/", timeout=10)
    del_m = re.search(
        rf'action="(/organizer/events/[^"]+/delete/)"[^>]*>.*?value="([^"]+)"[^>]*>.*?{re.escape(slug)}',
        dash.text,
        flags=re.S,
    )
    # Fallback regex matching row around slug
    row_m = re.search(
        rf'{re.escape(slug)}.*?action="(/organizer/events/[^"]+/delete/)".*?name="csrfmiddlewaretoken" value="([^"]+)"',
        dash.text,
        flags=re.S,
    )
    assert row_m, "Could not locate delete form for smoke event"
    del_action, del_csrf = row_m.group(1), row_m.group(2)
    del_resp = session.post(
        f"{base}{del_action}",
        data={"csrfmiddlewaretoken": del_csrf},
        headers={"Referer": f"{base}/organizer/"},
        timeout=15,
    )
    assert del_resp.status_code == 200 and slug not in del_resp.text, "Event Delete failed"
    print(f"[OK] CRUD Delete event ({slug})")
    print("All smoke tests passed!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
