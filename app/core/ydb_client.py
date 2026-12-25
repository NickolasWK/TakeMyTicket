from __future__ import annotations

import logging
import threading
from typing import Optional

import ydb
from django.conf import settings

logger = logging.getLogger(__name__)

_DRIVER_LOCK = threading.RLock()
_DRIVER: Optional[ydb.Driver] = None
_POOL: Optional[ydb.QuerySessionPool] = None

SCHEMA_DDL = [
    """
    CREATE TABLE organizers (
        id Utf8,
        email Utf8,
        password_hash Utf8,
        display_name Utf8,
        created_at Timestamp,
        PRIMARY KEY (id),
        INDEX idx_organizers_email GLOBAL ON (email)
    )
    """,
    """
    CREATE TABLE events (
        id Utf8,
        organizer_id Utf8,
        slug Utf8,
        title Utf8,
        description Utf8,
        category Utf8,
        venue Utf8,
        starts_at Timestamp,
        capacity Int32,
        registered_count Int32,
        status Utf8,
        cover_object_key Utf8,
        cover_url Utf8,
        created_at Timestamp,
        updated_at Timestamp,
        PRIMARY KEY (id),
        INDEX idx_events_slug GLOBAL ON (slug),
        INDEX idx_events_status_starts GLOBAL ON (status, starts_at)
    )
    """,
    """
    CREATE TABLE registrations (
        id Utf8,
        event_id Utf8,
        ticket_code Utf8,
        public_token Utf8,
        full_name Utf8,
        email Utf8,
        comment Utf8,
        status Utf8,
        qr_object_key Utf8,
        checked_in_at Timestamp,
        created_at Timestamp,
        updated_at Timestamp,
        PRIMARY KEY (id),
        INDEX idx_reg_event GLOBAL ON (event_id, status),
        INDEX idx_reg_code GLOBAL ON (ticket_code),
        INDEX idx_reg_token GLOBAL ON (public_token)
    )
    """,
]


def resolve_ydb_credentials():
    if settings.YDB_SA_KEY_FILE:
        return ydb.iam.ServiceAccountCredentials.from_file(settings.YDB_SA_KEY_FILE)
    if settings.YDB_ENDPOINT.startswith("grpcs://"):
        return ydb.iam.MetadataUrlCredentials()
    return ydb.AnonymousCredentials()


def get_ydb_driver() -> ydb.Driver:
    global _DRIVER
    with _DRIVER_LOCK:
        if _DRIVER is None:
            config = ydb.DriverConfig(
                endpoint=settings.YDB_ENDPOINT,
                database=settings.YDB_DATABASE,
                credentials=resolve_ydb_credentials(),
            )
            driver = ydb.Driver(config)
            driver.wait(fail_fast=True, timeout=10)
            _DRIVER = driver
        return _DRIVER


def get_ydb_pool() -> ydb.QuerySessionPool:
    global _POOL
    with _DRIVER_LOCK:
        if _POOL is None:
            driver = get_ydb_driver()
            _POOL = ydb.QuerySessionPool(driver, size=3)
        return _POOL


def ensure_schema(pool: Optional[ydb.QuerySessionPool] = None) -> None:
    """Create YDB tables idempotently if they do not exist."""
    pool = pool or get_ydb_pool()
    for ddl in SCHEMA_DDL:
        try:
            pool.execute_with_retries(ddl)
        except ydb.Error as exc:
            # YDB returns AlreadyExists / SchemeError when table already exists
            msg = str(exc).lower()
            if "already exists" in msg or "path exist" in msg:
                logger.info("YDB table already exists, skipping DDL.")
            else:
                raise
