#!/usr/bin/env python
"""
Initialize Serverless YDB (or ydb-local) schema and seed a default organizer + demo events.
Safe to run multiple times (idempotent).
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_DIR = ROOT_DIR / "app"
sys.path.insert(0, str(APP_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth.hashers import make_password  # noqa: E402

from core.store import get_store  # noqa: E402
from core.ydb_client import ensure_schema  # noqa: E402


def main() -> None:
    if settings.APP_STORAGE_BACKEND != "ydb":
        print("APP_STORAGE_BACKEND is not 'ydb'; skipping YDB initialization.")
        return

    print(f"Connecting to YDB: {settings.YDB_ENDPOINT} ({settings.YDB_DATABASE})...")
    ensure_schema()
    print("[OK] YDB schema ensured.")

    store = get_store()
    org = store.upsert_organizer(
        email=settings.DEFAULT_ORGANIZER_EMAIL,
        password_hash=make_password(settings.DEFAULT_ORGANIZER_PASSWORD),
        display_name=settings.DEFAULT_ORGANIZER_NAME,
    )
    print(f"[OK] Organizer ready: {org.email}")

    now = datetime.now(timezone.utc)
    demo_events = [
        {
            "slug": "yandex-cloud-meetup-2026",
            "title": "Yandex Cloud Meetup: Serverless и IaC на практике",
            "category": "meetup",
            "venue": "Екатеринбург, ул. Мира, 32, ауд. И-420",
            "starts_at": now + timedelta(days=7),
            "capacity": 60,
            "status": "PUBLISHED",
            "description": (
                "Разбираем архитектуру веб-сервисов на Yandex Cloud: VPC, Application Load Balancer, "
                "Object Storage, Serverless YDB и автоматизацию через Terraform."
            ),
        },
        {
            "slug": "python-ydb-workshop",
            "title": "Воркшоп: Python + Serverless YDB за один вечер",
            "category": "workshop",
            "venue": "Онлайн-трансляция + коворкинг",
            "starts_at": now + timedelta(days=14),
            "capacity": 40,
            "status": "PUBLISHED",
            "description": (
                "Практическое занятие по транзакциям YQL, вторичным индексам и защите от овербукинга."
            ),
        },
        {
            "slug": "urfu-cloud-hackathon",
            "title": "Студенческий Cloud Hackathon 2027",
            "category": "hackathon",
            "venue": "Технопарк, главный зал",
            "starts_at": now + timedelta(days=25),
            "capacity": 120,
            "status": "PUBLISHED",
            "description": "48-часовой хакатон по облачным технологиям и отказоустойчивой инфраструктуре.",
        },
    ]

    for ev in demo_events:
        if store.get_event_by_slug(ev["slug"]):
            print(f"[SKIP] Event already exists: {ev['slug']}")
            continue
        store.create_event(
            organizer_id=org.id,
            event_id=str(uuid.uuid4()),
            slug=ev["slug"],
            title=ev["title"],
            description=ev["description"],
            category=ev["category"],
            venue=ev["venue"],
            starts_at=ev["starts_at"],
            capacity=ev["capacity"],
            status=ev["status"],
        )
        print(f"[OK] Seeded demo event: {ev['slug']}")


if __name__ == "__main__":
    main()
