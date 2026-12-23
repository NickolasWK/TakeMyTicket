from __future__ import annotations

import os
import secrets
import threading
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import ydb
from django.conf import settings

from core.models_types import (
    DuplicateRegistrationError,
    Event,
    InvalidStateError,
    NotFoundError,
    Organizer,
    OverbookingError,
    Registration,
)
from core.ydb_client import get_ydb_pool

TICKET_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_ticket_code() -> str:
    p1 = "".join(secrets.choice(TICKET_ALPHABET) for _ in range(4))
    p2 = "".join(secrets.choice(TICKET_ALPHABET) for _ in range(4))
    return f"TMT-{p1}-{p2}"


def generate_public_token() -> str:
    return secrets.token_urlsafe(24)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_ydb_ts(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return int(dt.timestamp() * 1_000_000)


def _from_ydb_ts(val) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if isinstance(val, (int, float)):
        return datetime.fromtimestamp(val / 1_000_000, tz=timezone.utc)
    return None


def _tx_exec(tx, query: str, parameters: Optional[dict] = None):
    """Execute a query inside a YDB QueryTxContext and drain/aggregate result sets."""
    with tx.execute(query, parameters) as it:
        return ydb.convert.aggregate_result_sets_by_index(it)


def _row_to_organizer(row) -> Organizer:
    return Organizer(
        id=row["id"],
        email=row["email"],
        password_hash=row["password_hash"],
        display_name=row["display_name"],
        created_at=_from_ydb_ts(row["created_at"]) or _utcnow(),
    )


def _row_to_event(row) -> Event:
    return Event(
        id=row["id"],
        organizer_id=row["organizer_id"],
        slug=row["slug"],
        title=row["title"],
        description=row["description"] or "",
        category=row["category"] or "other",
        venue=row["venue"] or "",
        starts_at=_from_ydb_ts(row["starts_at"]) or _utcnow(),
        capacity=int(row["capacity"]),
        registered_count=int(row["registered_count"]),
        status=row["status"],
        cover_object_key=row["cover_object_key"] or "",
        cover_url=row["cover_url"] or "",
        created_at=_from_ydb_ts(row["created_at"]) or _utcnow(),
        updated_at=_from_ydb_ts(row["updated_at"]) or _utcnow(),
    )


def _row_to_registration(row) -> Registration:
    return Registration(
        id=row["id"],
        event_id=row["event_id"],
        ticket_code=row["ticket_code"],
        public_token=row["public_token"],
        full_name=row["full_name"],
        email=row["email"],
        comment=row["comment"] or "",
        status=row["status"],
        qr_object_key=row["qr_object_key"] or "",
        checked_in_at=_from_ydb_ts(row["checked_in_at"]),
        created_at=_from_ydb_ts(row["created_at"]) or _utcnow(),
        updated_at=_from_ydb_ts(row["updated_at"]) or _utcnow(),
    )


class YdbStore:
    """Data access repository backed by Yandex Serverless YDB (YQL + ACID transactions)."""

    def __init__(self, pool: Optional[ydb.QuerySessionPool] = None) -> None:
        self._pool = pool

    @property
    def pool(self) -> ydb.QuerySessionPool:
        if self._pool is None:
            self._pool = get_ydb_pool()
        return self._pool

    def ping(self) -> bool:
        try:
            self.pool.execute_with_retries("SELECT 1 AS ok;")
            return True
        except Exception:
            return False

    # --- Organizers ---

    def get_organizer_by_email(self, email: str) -> Optional[Organizer]:
        query = """
            DECLARE $email AS Utf8;
            SELECT id, email, password_hash, display_name, created_at
            FROM organizers VIEW idx_organizers_email
            WHERE email = $email
            LIMIT 1;
        """
        res = self.pool.execute_with_retries(
            query,
            {"$email": ydb.TypedValue(email.strip().lower(), ydb.PrimitiveType.Utf8)},
        )
        rows = res[0].rows if res else []
        return _row_to_organizer(rows[0]) if rows else None

    def get_organizer_by_id(self, org_id: str) -> Optional[Organizer]:
        query = """
            DECLARE $id AS Utf8;
            SELECT id, email, password_hash, display_name, created_at
            FROM organizers
            WHERE id = $id
            LIMIT 1;
        """
        res = self.pool.execute_with_retries(
            query,
            {"$id": ydb.TypedValue(org_id, ydb.PrimitiveType.Utf8)},
        )
        rows = res[0].rows if res else []
        return _row_to_organizer(rows[0]) if rows else None

    def upsert_organizer(self, email: str, password_hash: str, display_name: str) -> Organizer:
        norm_email = email.strip().lower()
        existing = self.get_organizer_by_email(norm_email)
        org_id = existing.id if existing else str(uuid.uuid4())
        created_at = existing.created_at if existing else _utcnow()

        query = """
            DECLARE $id AS Utf8;
            DECLARE $email AS Utf8;
            DECLARE $password_hash AS Utf8;
            DECLARE $display_name AS Utf8;
            DECLARE $created_at AS Timestamp;
            UPSERT INTO organizers (id, email, password_hash, display_name, created_at)
            VALUES ($id, $email, $password_hash, $display_name, $created_at);
        """
        self.pool.execute_with_retries(
            query,
            {
                "$id": ydb.TypedValue(org_id, ydb.PrimitiveType.Utf8),
                "$email": ydb.TypedValue(norm_email, ydb.PrimitiveType.Utf8),
                "$password_hash": ydb.TypedValue(password_hash, ydb.PrimitiveType.Utf8),
                "$display_name": ydb.TypedValue(display_name, ydb.PrimitiveType.Utf8),
                "$created_at": ydb.TypedValue(_to_ydb_ts(created_at), ydb.PrimitiveType.Timestamp),
            },
        )
        return Organizer(
            id=org_id,
            email=norm_email,
            password_hash=password_hash,
            display_name=display_name,
            created_at=created_at,
        )

    # --- Events ---

    def list_public_events(
        self, query: str = "", category: str = "", only_available: bool = False
    ) -> List[Event]:
        yql = """
            SELECT id, organizer_id, slug, title, description, category, venue,
                   starts_at, capacity, registered_count, status,
                   cover_object_key, cover_url, created_at, updated_at
            FROM events VIEW idx_events_status_starts
            WHERE status = 'PUBLISHED'
            ORDER BY starts_at ASC;
        """
        res = self.pool.execute_with_retries(yql)
        events = [_row_to_event(r) for r in (res[0].rows if res else [])]
        return _filter_events(events, query=query, category=category, only_available=only_available)

    def list_organizer_events(self, organizer_id: str) -> List[Event]:
        yql = """
            DECLARE $organizer_id AS Utf8;
            SELECT id, organizer_id, slug, title, description, category, venue,
                   starts_at, capacity, registered_count, status,
                   cover_object_key, cover_url, created_at, updated_at
            FROM events
            WHERE organizer_id = $organizer_id
            ORDER BY starts_at DESC;
        """
        res = self.pool.execute_with_retries(
            yql,
            {"$organizer_id": ydb.TypedValue(organizer_id, ydb.PrimitiveType.Utf8)},
        )
        return [_row_to_event(r) for r in (res[0].rows if res else [])]

    def get_event_by_slug(self, slug: str) -> Optional[Event]:
        yql = """
            DECLARE $slug AS Utf8;
            SELECT id, organizer_id, slug, title, description, category, venue,
                   starts_at, capacity, registered_count, status,
                   cover_object_key, cover_url, created_at, updated_at
            FROM events VIEW idx_events_slug
            WHERE slug = $slug
            LIMIT 1;
        """
        res = self.pool.execute_with_retries(
            yql,
            {"$slug": ydb.TypedValue(slug, ydb.PrimitiveType.Utf8)},
        )
        rows = res[0].rows if res else []
        return _row_to_event(rows[0]) if rows else None

    def get_event_by_id(self, event_id: str) -> Optional[Event]:
        yql = """
            DECLARE $id AS Utf8;
            SELECT id, organizer_id, slug, title, description, category, venue,
                   starts_at, capacity, registered_count, status,
                   cover_object_key, cover_url, created_at, updated_at
            FROM events
            WHERE id = $id
            LIMIT 1;
        """
        res = self.pool.execute_with_retries(
            yql,
            {"$id": ydb.TypedValue(event_id, ydb.PrimitiveType.Utf8)},
        )
        rows = res[0].rows if res else []
        return _row_to_event(rows[0]) if rows else None

    def create_event(
        self,
        organizer_id: str,
        event_id: str,
        slug: str,
        title: str,
        description: str,
        category: str,
        venue: str,
        starts_at: datetime,
        capacity: int,
        status: str,
        cover_object_key: str = "",
        cover_url: str = "",
    ) -> Event:
        now = _utcnow()

        def txn(session):
            with session.transaction(ydb.QuerySerializableReadWrite()).begin() as tx:
                check_res = _tx_exec(tx, 
                    "DECLARE $slug AS Utf8; SELECT id FROM events VIEW idx_events_slug WHERE slug = $slug LIMIT 1;",
                    {"$slug": ydb.TypedValue(slug, ydb.PrimitiveType.Utf8)},
                )
                if check_res[0].rows:
                    raise InvalidStateError(f"Мероприятие со slug «{slug}» уже существует.")
                _tx_exec(tx, 
                    """
                    DECLARE $id AS Utf8;
                    DECLARE $organizer_id AS Utf8;
                    DECLARE $slug AS Utf8;
                    DECLARE $title AS Utf8;
                    DECLARE $description AS Utf8;
                    DECLARE $category AS Utf8;
                    DECLARE $venue AS Utf8;
                    DECLARE $starts_at AS Timestamp;
                    DECLARE $capacity AS Int32;
                    DECLARE $registered_count AS Int32;
                    DECLARE $status AS Utf8;
                    DECLARE $cover_object_key AS Utf8;
                    DECLARE $cover_url AS Utf8;
                    DECLARE $created_at AS Timestamp;
                    DECLARE $updated_at AS Timestamp;

                    INSERT INTO events (
                        id, organizer_id, slug, title, description, category, venue,
                        starts_at, capacity, registered_count, status,
                        cover_object_key, cover_url, created_at, updated_at
                    ) VALUES (
                        $id, $organizer_id, $slug, $title, $description, $category, $venue,
                        $starts_at, $capacity, $registered_count, $status,
                        $cover_object_key, $cover_url, $created_at, $updated_at
                    );
                    """,
                    {
                        "$id": ydb.TypedValue(event_id, ydb.PrimitiveType.Utf8),
                        "$organizer_id": ydb.TypedValue(organizer_id, ydb.PrimitiveType.Utf8),
                        "$slug": ydb.TypedValue(slug, ydb.PrimitiveType.Utf8),
                        "$title": ydb.TypedValue(title, ydb.PrimitiveType.Utf8),
                        "$description": ydb.TypedValue(description, ydb.PrimitiveType.Utf8),
                        "$category": ydb.TypedValue(category, ydb.PrimitiveType.Utf8),
                        "$venue": ydb.TypedValue(venue, ydb.PrimitiveType.Utf8),
                        "$starts_at": ydb.TypedValue(_to_ydb_ts(starts_at), ydb.PrimitiveType.Timestamp),
                        "$capacity": ydb.TypedValue(int(capacity), ydb.PrimitiveType.Int32),
                        "$registered_count": ydb.TypedValue(0, ydb.PrimitiveType.Int32),
                        "$status": ydb.TypedValue(status, ydb.PrimitiveType.Utf8),
                        "$cover_object_key": ydb.TypedValue(cover_object_key, ydb.PrimitiveType.Utf8),
                        "$cover_url": ydb.TypedValue(cover_url, ydb.PrimitiveType.Utf8),
                        "$created_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                        "$updated_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                    },
                )
                tx.commit()

        self.pool.retry_operation_sync(txn)
        return self.get_event_by_id(event_id)  # type: ignore[return-value]

    def update_event(
        self,
        event_id: str,
        organizer_id: str,
        slug: str,
        title: str,
        description: str,
        category: str,
        venue: str,
        starts_at: datetime,
        capacity: int,
        status: str,
        cover_object_key: str,
        cover_url: str,
    ) -> Event:
        now = _utcnow()

        def txn(session):
            with session.transaction(ydb.QuerySerializableReadWrite()).begin() as tx:
                ev_res = _tx_exec(tx, 
                    "DECLARE $id AS Utf8; SELECT * FROM events WHERE id = $id LIMIT 1;",
                    {"$id": ydb.TypedValue(event_id, ydb.PrimitiveType.Utf8)},
                )
                rows = ev_res[0].rows if ev_res else []
                if not rows or rows[0]["organizer_id"] != organizer_id:
                    raise NotFoundError("Мероприятие не найдено.")
                current = _row_to_event(rows[0])
                if capacity < current.registered_count:
                    raise InvalidStateError(
                        f"Нельзя уменьшить лимит ({capacity}) ниже числа уже зарегистрированных ({current.registered_count})."
                    )
                if slug != current.slug:
                    slug_res = _tx_exec(tx, 
                        "DECLARE $slug AS Utf8; SELECT id FROM events VIEW idx_events_slug WHERE slug = $slug LIMIT 1;",
                        {"$slug": ydb.TypedValue(slug, ydb.PrimitiveType.Utf8)},
                    )
                    if slug_res[0].rows:
                        raise InvalidStateError(f"Slug «{slug}» уже занят другим мероприятием.")

                _tx_exec(tx, 
                    """
                    DECLARE $id AS Utf8;
                    DECLARE $slug AS Utf8;
                    DECLARE $title AS Utf8;
                    DECLARE $description AS Utf8;
                    DECLARE $category AS Utf8;
                    DECLARE $venue AS Utf8;
                    DECLARE $starts_at AS Timestamp;
                    DECLARE $capacity AS Int32;
                    DECLARE $status AS Utf8;
                    DECLARE $cover_object_key AS Utf8;
                    DECLARE $cover_url AS Utf8;
                    DECLARE $updated_at AS Timestamp;

                    UPDATE events SET
                        slug = $slug,
                        title = $title,
                        description = $description,
                        category = $category,
                        venue = $venue,
                        starts_at = $starts_at,
                        capacity = $capacity,
                        status = $status,
                        cover_object_key = $cover_object_key,
                        cover_url = $cover_url,
                        updated_at = $updated_at
                    WHERE id = $id;
                    """,
                    {
                        "$id": ydb.TypedValue(event_id, ydb.PrimitiveType.Utf8),
                        "$slug": ydb.TypedValue(slug, ydb.PrimitiveType.Utf8),
                        "$title": ydb.TypedValue(title, ydb.PrimitiveType.Utf8),
                        "$description": ydb.TypedValue(description, ydb.PrimitiveType.Utf8),
                        "$category": ydb.TypedValue(category, ydb.PrimitiveType.Utf8),
                        "$venue": ydb.TypedValue(venue, ydb.PrimitiveType.Utf8),
                        "$starts_at": ydb.TypedValue(_to_ydb_ts(starts_at), ydb.PrimitiveType.Timestamp),
                        "$capacity": ydb.TypedValue(int(capacity), ydb.PrimitiveType.Int32),
                        "$status": ydb.TypedValue(status, ydb.PrimitiveType.Utf8),
                        "$cover_object_key": ydb.TypedValue(cover_object_key, ydb.PrimitiveType.Utf8),
                        "$cover_url": ydb.TypedValue(cover_url, ydb.PrimitiveType.Utf8),
                        "$updated_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                    },
                )
                tx.commit()

        self.pool.retry_operation_sync(txn)
        return self.get_event_by_id(event_id)  # type: ignore[return-value]

    def delete_event(self, event_id: str, organizer_id: str) -> List[str]:
        qr_keys: List[str] = []

        def txn(session):
            nonlocal qr_keys
            with session.transaction(ydb.QuerySerializableReadWrite()).begin() as tx:
                ev_res = _tx_exec(tx, 
                    "DECLARE $id AS Utf8; SELECT organizer_id FROM events WHERE id = $id LIMIT 1;",
                    {"$id": ydb.TypedValue(event_id, ydb.PrimitiveType.Utf8)},
                )
                rows = ev_res[0].rows if ev_res else []
                if not rows or rows[0]["organizer_id"] != organizer_id:
                    raise NotFoundError("Мероприятие не найдено.")

                reg_res = _tx_exec(tx, 
                    "DECLARE $event_id AS Utf8; SELECT qr_object_key FROM registrations VIEW idx_reg_event WHERE event_id = $event_id;",
                    {"$event_id": ydb.TypedValue(event_id, ydb.PrimitiveType.Utf8)},
                )
                qr_keys = [r["qr_object_key"] for r in (reg_res[0].rows if reg_res else []) if r["qr_object_key"]]

                _tx_exec(tx, 
                    "DECLARE $event_id AS Utf8; DELETE FROM registrations WHERE event_id = $event_id;",
                    {"$event_id": ydb.TypedValue(event_id, ydb.PrimitiveType.Utf8)},
                )
                _tx_exec(tx, 
                    "DECLARE $id AS Utf8; DELETE FROM events WHERE id = $id;",
                    {"$id": ydb.TypedValue(event_id, ydb.PrimitiveType.Utf8)},
                )
                tx.commit()

        self.pool.retry_operation_sync(txn)
        return qr_keys

    # --- Registrations & Tickets ---

    def register_for_event(
        self, slug: str, full_name: str, email: str, comment: str = ""
    ) -> Registration:
        norm_email = email.strip().lower()
        now = _utcnow()
        reg_id = str(uuid.uuid4())
        ticket_code = generate_ticket_code()
        public_token = generate_public_token()
        created_reg: Optional[Registration] = None

        def txn(session):
            nonlocal created_reg
            with session.transaction(ydb.QuerySerializableReadWrite()).begin() as tx:
                ev_res = _tx_exec(tx, 
                    "DECLARE $slug AS Utf8; SELECT * FROM events VIEW idx_events_slug WHERE slug = $slug LIMIT 1;",
                    {"$slug": ydb.TypedValue(slug, ydb.PrimitiveType.Utf8)},
                )
                rows = ev_res[0].rows if ev_res else []
                if not rows:
                    raise NotFoundError("Мероприятие не найдено.")
                event = _row_to_event(rows[0])
                if event.status != "PUBLISHED":
                    raise InvalidStateError("Регистрация на это мероприятие закрыта.")
                if event.registered_count >= event.capacity:
                    raise OverbookingError("К сожалению, все места на мероприятие уже заняты.")

                dup_res = _tx_exec(tx, 
                    """
                    DECLARE $event_id AS Utf8;
                    DECLARE $email AS Utf8;
                    SELECT id FROM registrations VIEW idx_reg_event
                    WHERE event_id = $event_id AND status <> 'CANCELLED' AND email = $email
                    LIMIT 1;
                    """,
                    {
                        "$event_id": ydb.TypedValue(event.id, ydb.PrimitiveType.Utf8),
                        "$email": ydb.TypedValue(norm_email, ydb.PrimitiveType.Utf8),
                    },
                )
                if dup_res[0].rows:
                    raise DuplicateRegistrationError(
                        "На этот email уже оформлен активный билет на данное мероприятие."
                    )

                qr_key = f"qr/{event.id}/{ticket_code}.png"
                _tx_exec(tx, 
                    """
                    DECLARE $id AS Utf8;
                    DECLARE $event_id AS Utf8;
                    DECLARE $ticket_code AS Utf8;
                    DECLARE $public_token AS Utf8;
                    DECLARE $full_name AS Utf8;
                    DECLARE $email AS Utf8;
                    DECLARE $comment AS Utf8;
                    DECLARE $status AS Utf8;
                    DECLARE $qr_object_key AS Utf8;
                    DECLARE $created_at AS Timestamp;
                    DECLARE $updated_at AS Timestamp;

                    INSERT INTO registrations (
                        id, event_id, ticket_code, public_token, full_name, email,
                        comment, status, qr_object_key, created_at, updated_at
                    ) VALUES (
                        $id, $event_id, $ticket_code, $public_token, $full_name, $email,
                        $comment, $status, $qr_object_key, $created_at, $updated_at
                    );
                    """,
                    {
                        "$id": ydb.TypedValue(reg_id, ydb.PrimitiveType.Utf8),
                        "$event_id": ydb.TypedValue(event.id, ydb.PrimitiveType.Utf8),
                        "$ticket_code": ydb.TypedValue(ticket_code, ydb.PrimitiveType.Utf8),
                        "$public_token": ydb.TypedValue(public_token, ydb.PrimitiveType.Utf8),
                        "$full_name": ydb.TypedValue(full_name, ydb.PrimitiveType.Utf8),
                        "$email": ydb.TypedValue(norm_email, ydb.PrimitiveType.Utf8),
                        "$comment": ydb.TypedValue(comment, ydb.PrimitiveType.Utf8),
                        "$status": ydb.TypedValue("ISSUED", ydb.PrimitiveType.Utf8),
                        "$qr_object_key": ydb.TypedValue(qr_key, ydb.PrimitiveType.Utf8),
                        "$created_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                        "$updated_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                    },
                )
                _tx_exec(tx, 
                    """
                    DECLARE $event_id AS Utf8;
                    DECLARE $updated_at AS Timestamp;
                    UPDATE events
                    SET registered_count = registered_count + 1, updated_at = $updated_at
                    WHERE id = $event_id;
                    """,
                    {
                        "$event_id": ydb.TypedValue(event.id, ydb.PrimitiveType.Utf8),
                        "$updated_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                    },
                )
                tx.commit()
                created_reg = Registration(
                    id=reg_id,
                    event_id=event.id,
                    ticket_code=ticket_code,
                    public_token=public_token,
                    full_name=full_name,
                    email=norm_email,
                    comment=comment,
                    status="ISSUED",
                    qr_object_key=qr_key,
                    checked_in_at=None,
                    created_at=now,
                    updated_at=now,
                )

        self.pool.retry_operation_sync(txn)
        return created_reg  # type: ignore[return-value]

    def get_registration_by_token(
        self, public_token: str
    ) -> Optional[Tuple[Registration, Event]]:
        res = self.pool.execute_with_retries(
            """
            DECLARE $public_token AS Utf8;
            SELECT * FROM registrations VIEW idx_reg_token WHERE public_token = $public_token LIMIT 1;
            """,
            {"$public_token": ydb.TypedValue(public_token, ydb.PrimitiveType.Utf8)},
        )
        rows = res[0].rows if res else []
        if not rows:
            return None
        reg = _row_to_registration(rows[0])
        event = self.get_event_by_id(reg.event_id)
        if not event:
            return None
        return reg, event

    def update_registration_details(
        self, public_token: str, full_name: str, comment: str
    ) -> Registration:
        now = _utcnow()
        updated: Optional[Registration] = None

        def txn(session):
            nonlocal updated
            with session.transaction(ydb.QuerySerializableReadWrite()).begin() as tx:
                res = _tx_exec(tx, 
                    "DECLARE $public_token AS Utf8; SELECT * FROM registrations VIEW idx_reg_token WHERE public_token = $public_token LIMIT 1;",
                    {"$public_token": ydb.TypedValue(public_token, ydb.PrimitiveType.Utf8)},
                )
                rows = res[0].rows if res else []
                if not rows:
                    raise NotFoundError("Билет не найден.")
                reg = _row_to_registration(rows[0])
                if reg.status != "ISSUED":
                    raise InvalidStateError("Нельзя редактировать отменённый или уже использованный билет.")
                _tx_exec(tx, 
                    """
                    DECLARE $id AS Utf8;
                    DECLARE $full_name AS Utf8;
                    DECLARE $comment AS Utf8;
                    DECLARE $updated_at AS Timestamp;
                    UPDATE registrations
                    SET full_name = $full_name, comment = $comment, updated_at = $updated_at
                    WHERE id = $id;
                    """,
                    {
                        "$id": ydb.TypedValue(reg.id, ydb.PrimitiveType.Utf8),
                        "$full_name": ydb.TypedValue(full_name, ydb.PrimitiveType.Utf8),
                        "$comment": ydb.TypedValue(comment, ydb.PrimitiveType.Utf8),
                        "$updated_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                    },
                )
                tx.commit()
                reg.full_name = full_name
                reg.comment = comment
                reg.updated_at = now
                updated = reg

        self.pool.retry_operation_sync(txn)
        return updated  # type: ignore[return-value]

    def cancel_registration_by_token(self, public_token: str) -> Registration:
        now = _utcnow()
        cancelled: Optional[Registration] = None

        def txn(session):
            nonlocal cancelled
            with session.transaction(ydb.QuerySerializableReadWrite()).begin() as tx:
                res = _tx_exec(tx, 
                    "DECLARE $public_token AS Utf8; SELECT * FROM registrations VIEW idx_reg_token WHERE public_token = $public_token LIMIT 1;",
                    {"$public_token": ydb.TypedValue(public_token, ydb.PrimitiveType.Utf8)},
                )
                rows = res[0].rows if res else []
                if not rows:
                    raise NotFoundError("Билет не найден.")
                reg = _row_to_registration(rows[0])
                if reg.status != "ISSUED":
                    raise InvalidStateError("Отменить можно только активный неиспользованный билет.")

                _tx_exec(tx, 
                    """
                    DECLARE $id AS Utf8;
                    DECLARE $updated_at AS Timestamp;
                    UPDATE registrations SET status = 'CANCELLED', updated_at = $updated_at WHERE id = $id;
                    """,
                    {
                        "$id": ydb.TypedValue(reg.id, ydb.PrimitiveType.Utf8),
                        "$updated_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                    },
                )
                _tx_exec(tx, 
                    """
                    DECLARE $event_id AS Utf8;
                    DECLARE $updated_at AS Timestamp;
                    UPDATE events
                    SET registered_count = IF(registered_count > 0, registered_count - 1, 0),
                        updated_at = $updated_at
                    WHERE id = $event_id;
                    """,
                    {
                        "$event_id": ydb.TypedValue(reg.event_id, ydb.PrimitiveType.Utf8),
                        "$updated_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                    },
                )
                tx.commit()
                reg.status = "CANCELLED"
                reg.updated_at = now
                cancelled = reg

        self.pool.retry_operation_sync(txn)
        return cancelled  # type: ignore[return-value]

    def list_event_registrations(
        self, event_id: str, organizer_id: str, query: str = "", status: str = ""
    ) -> List[Registration]:
        event = self.get_event_by_id(event_id)
        if not event or event.organizer_id != organizer_id:
            raise NotFoundError("Мероприятие не найдено.")
        res = self.pool.execute_with_retries(
            """
            DECLARE $event_id AS Utf8;
            SELECT * FROM registrations VIEW idx_reg_event
            WHERE event_id = $event_id
            ORDER BY created_at DESC;
            """,
            {"$event_id": ydb.TypedValue(event_id, ydb.PrimitiveType.Utf8)},
        )
        regs = [_row_to_registration(r) for r in (res[0].rows if res else [])]
        return _filter_registrations(regs, query=query, status=status)

    def delete_registration(self, reg_id: str, organizer_id: str) -> Tuple[str, str]:
        now = _utcnow()
        deleted_event_id = ""
        qr_key = ""

        def txn(session):
            nonlocal deleted_event_id, qr_key
            with session.transaction(ydb.QuerySerializableReadWrite()).begin() as tx:
                res = _tx_exec(tx, 
                    "DECLARE $id AS Utf8; SELECT * FROM registrations WHERE id = $id LIMIT 1;",
                    {"$id": ydb.TypedValue(reg_id, ydb.PrimitiveType.Utf8)},
                )
                rows = res[0].rows if res else []
                if not rows:
                    raise NotFoundError("Регистрация не найдена.")
                reg = _row_to_registration(rows[0])

                ev_res = _tx_exec(tx, 
                    "DECLARE $id AS Utf8; SELECT organizer_id FROM events WHERE id = $id LIMIT 1;",
                    {"$id": ydb.TypedValue(reg.event_id, ydb.PrimitiveType.Utf8)},
                )
                ev_rows = ev_res[0].rows if ev_res else []
                if not ev_rows or ev_rows[0]["organizer_id"] != organizer_id:
                    raise NotFoundError("Регистрация не найдена.")

                deleted_event_id = reg.event_id
                qr_key = reg.qr_object_key
                _tx_exec(tx, 
                    "DECLARE $id AS Utf8; DELETE FROM registrations WHERE id = $id;",
                    {"$id": ydb.TypedValue(reg.id, ydb.PrimitiveType.Utf8)},
                )
                if reg.status in ("ISSUED", "CHECKED_IN"):
                    _tx_exec(tx, 
                        """
                        DECLARE $event_id AS Utf8;
                        DECLARE $updated_at AS Timestamp;
                        UPDATE events
                        SET registered_count = IF(registered_count > 0, registered_count - 1, 0),
                            updated_at = $updated_at
                        WHERE id = $event_id;
                        """,
                        {
                            "$event_id": ydb.TypedValue(reg.event_id, ydb.PrimitiveType.Utf8),
                            "$updated_at": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                        },
                    )
                tx.commit()

        self.pool.retry_operation_sync(txn)
        return deleted_event_id, qr_key

    def checkin_by_code(
        self, ticket_code: str, organizer_id: str
    ) -> Tuple[str, Optional[Registration], Optional[Event]]:
        norm_code = ticket_code.strip().upper()
        now = _utcnow()
        result_tuple: Tuple[str, Optional[Registration], Optional[Event]] = ("NOT_FOUND", None, None)

        def txn(session):
            nonlocal result_tuple
            with session.transaction(ydb.QuerySerializableReadWrite()).begin() as tx:
                res = _tx_exec(tx, 
                    "DECLARE $code AS Utf8; SELECT * FROM registrations VIEW idx_reg_code WHERE ticket_code = $code LIMIT 1;",
                    {"$code": ydb.TypedValue(norm_code, ydb.PrimitiveType.Utf8)},
                )
                rows = res[0].rows if res else []
                if not rows:
                    result_tuple = ("NOT_FOUND", None, None)
                    tx.commit()
                    return
                reg = _row_to_registration(rows[0])

                ev_res = _tx_exec(tx, 
                    "DECLARE $id AS Utf8; SELECT * FROM events WHERE id = $id LIMIT 1;",
                    {"$id": ydb.TypedValue(reg.event_id, ydb.PrimitiveType.Utf8)},
                )
                ev_rows = ev_res[0].rows if ev_res else []
                if not ev_rows:
                    result_tuple = ("NOT_FOUND", None, None)
                    tx.commit()
                    return
                event = _row_to_event(ev_rows[0])
                if event.organizer_id != organizer_id:
                    result_tuple = ("NOT_FOUND", None, None)
                    tx.commit()
                    return

                if reg.status == "CANCELLED":
                    result_tuple = ("CANCELLED", reg, event)
                    tx.commit()
                    return
                if reg.status == "CHECKED_IN":
                    result_tuple = ("ALREADY_USED", reg, event)
                    tx.commit()
                    return

                _tx_exec(tx, 
                    """
                    DECLARE $id AS Utf8;
                    DECLARE $now AS Timestamp;
                    UPDATE registrations
                    SET status = 'CHECKED_IN', checked_in_at = $now, updated_at = $now
                    WHERE id = $id;
                    """,
                    {
                        "$id": ydb.TypedValue(reg.id, ydb.PrimitiveType.Utf8),
                        "$now": ydb.TypedValue(_to_ydb_ts(now), ydb.PrimitiveType.Timestamp),
                    },
                )
                tx.commit()
                reg.status = "CHECKED_IN"
                reg.checked_in_at = now
                reg.updated_at = now
                result_tuple = ("OK", reg, event)

        self.pool.retry_operation_sync(txn)
        return result_tuple


class InMemoryStore:
    """Thread-safe in-memory store with identical invariants for unit tests and zero-Docker preview."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.organizers: Dict[str, Organizer] = {}
        self.events: Dict[str, Event] = {}
        self.registrations: Dict[str, Registration] = {}

    def clear(self) -> None:
        with self._lock:
            self.organizers.clear()
            self.events.clear()
            self.registrations.clear()

    def ping(self) -> bool:
        return True

    def get_organizer_by_email(self, email: str) -> Optional[Organizer]:
        norm = email.strip().lower()
        with self._lock:
            for org in self.organizers.values():
                if org.email == norm:
                    return org
            return None

    def get_organizer_by_id(self, org_id: str) -> Optional[Organizer]:
        with self._lock:
            return self.organizers.get(org_id)

    def upsert_organizer(self, email: str, password_hash: str, display_name: str) -> Organizer:
        norm = email.strip().lower()
        with self._lock:
            existing = self.get_organizer_by_email(norm)
            org_id = existing.id if existing else str(uuid.uuid4())
            created_at = existing.created_at if existing else _utcnow()
            org = Organizer(
                id=org_id,
                email=norm,
                password_hash=password_hash,
                display_name=display_name,
                created_at=created_at,
            )
            self.organizers[org_id] = org
            return org

    def list_public_events(
        self, query: str = "", category: str = "", only_available: bool = False
    ) -> List[Event]:
        with self._lock:
            events = sorted(
                (e for e in self.events.values() if e.status == "PUBLISHED"),
                key=lambda e: e.starts_at,
            )
            return _filter_events(events, query=query, category=category, only_available=only_available)

    def list_organizer_events(self, organizer_id: str) -> List[Event]:
        with self._lock:
            return sorted(
                (e for e in self.events.values() if e.organizer_id == organizer_id),
                key=lambda e: e.starts_at,
                reverse=True,
            )

    def get_event_by_slug(self, slug: str) -> Optional[Event]:
        with self._lock:
            for e in self.events.values():
                if e.slug == slug:
                    return e
            return None

    def get_event_by_id(self, event_id: str) -> Optional[Event]:
        with self._lock:
            return self.events.get(event_id)

    def create_event(
        self,
        organizer_id: str,
        event_id: str,
        slug: str,
        title: str,
        description: str,
        category: str,
        venue: str,
        starts_at: datetime,
        capacity: int,
        status: str,
        cover_object_key: str = "",
        cover_url: str = "",
    ) -> Event:
        now = _utcnow()
        with self._lock:
            if any(e.slug == slug for e in self.events.values()):
                raise InvalidStateError(f"Мероприятие со slug «{slug}» уже существует.")
            ev = Event(
                id=event_id,
                organizer_id=organizer_id,
                slug=slug,
                title=title,
                description=description,
                category=category,
                venue=venue,
                starts_at=starts_at,
                capacity=int(capacity),
                registered_count=0,
                status=status,
                cover_object_key=cover_object_key,
                cover_url=cover_url,
                created_at=now,
                updated_at=now,
            )
            self.events[event_id] = ev
            return ev

    def update_event(
        self,
        event_id: str,
        organizer_id: str,
        slug: str,
        title: str,
        description: str,
        category: str,
        venue: str,
        starts_at: datetime,
        capacity: int,
        status: str,
        cover_object_key: str,
        cover_url: str,
    ) -> Event:
        with self._lock:
            ev = self.events.get(event_id)
            if not ev or ev.organizer_id != organizer_id:
                raise NotFoundError("Мероприятие не найдено.")
            if capacity < ev.registered_count:
                raise InvalidStateError(
                    f"Нельзя уменьшить лимит ({capacity}) ниже числа уже зарегистрированных ({ev.registered_count})."
                )
            if slug != ev.slug and any(e.slug == slug for e in self.events.values()):
                raise InvalidStateError(f"Slug «{slug}» уже занят другим мероприятием.")
            ev.slug = slug
            ev.title = title
            ev.description = description
            ev.category = category
            ev.venue = venue
            ev.starts_at = starts_at
            ev.capacity = int(capacity)
            ev.status = status
            ev.cover_object_key = cover_object_key
            ev.cover_url = cover_url
            ev.updated_at = _utcnow()
            return ev

    def delete_event(self, event_id: str, organizer_id: str) -> List[str]:
        with self._lock:
            ev = self.events.get(event_id)
            if not ev or ev.organizer_id != organizer_id:
                raise NotFoundError("Мероприятие не найдено.")
            to_del = [rid for rid, r in self.registrations.items() if r.event_id == event_id]
            qr_keys = [self.registrations[rid].qr_object_key for rid in to_del if self.registrations[rid].qr_object_key]
            for rid in to_del:
                del self.registrations[rid]
            del self.events[event_id]
            return qr_keys

    def register_for_event(
        self, slug: str, full_name: str, email: str, comment: str = ""
    ) -> Registration:
        norm_email = email.strip().lower()
        now = _utcnow()
        with self._lock:
            ev = self.get_event_by_slug(slug)
            if not ev:
                raise NotFoundError("Мероприятие не найдено.")
            if ev.status != "PUBLISHED":
                raise InvalidStateError("Регистрация на это мероприятие закрыта.")
            if ev.registered_count >= ev.capacity:
                raise OverbookingError("К сожалению, все места на мероприятие уже заняты.")
            if any(
                r.event_id == ev.id and r.status != "CANCELLED" and r.email == norm_email
                for r in self.registrations.values()
            ):
                raise DuplicateRegistrationError(
                    "На этот email уже оформлен активный билет на данное мероприятие."
                )

            reg_id = str(uuid.uuid4())
            ticket_code = generate_ticket_code()
            reg = Registration(
                id=reg_id,
                event_id=ev.id,
                ticket_code=ticket_code,
                public_token=generate_public_token(),
                full_name=full_name,
                email=norm_email,
                comment=comment,
                status="ISSUED",
                qr_object_key=f"qr/{ev.id}/{ticket_code}.png",
                checked_in_at=None,
                created_at=now,
                updated_at=now,
            )
            self.registrations[reg_id] = reg
            ev.registered_count += 1
            ev.updated_at = now
            return reg

    def get_registration_by_token(
        self, public_token: str
    ) -> Optional[Tuple[Registration, Event]]:
        with self._lock:
            for r in self.registrations.values():
                if r.public_token == public_token:
                    ev = self.events.get(r.event_id)
                    return (r, ev) if ev else None
            return None

    def update_registration_details(
        self, public_token: str, full_name: str, comment: str
    ) -> Registration:
        with self._lock:
            pair = self.get_registration_by_token(public_token)
            if not pair:
                raise NotFoundError("Билет не найден.")
            reg, _ = pair
            if reg.status != "ISSUED":
                raise InvalidStateError("Нельзя редактировать отменённый или уже использованный билет.")
            reg.full_name = full_name
            reg.comment = comment
            reg.updated_at = _utcnow()
            return reg

    def cancel_registration_by_token(self, public_token: str) -> Registration:
        with self._lock:
            pair = self.get_registration_by_token(public_token)
            if not pair:
                raise NotFoundError("Билет не найден.")
            reg, ev = pair
            if reg.status != "ISSUED":
                raise InvalidStateError("Отменить можно только активный неиспользованный билет.")
            reg.status = "CANCELLED"
            reg.updated_at = _utcnow()
            if ev.registered_count > 0:
                ev.registered_count -= 1
            return reg

    def list_event_registrations(
        self, event_id: str, organizer_id: str, query: str = "", status: str = ""
    ) -> List[Registration]:
        with self._lock:
            ev = self.events.get(event_id)
            if not ev or ev.organizer_id != organizer_id:
                raise NotFoundError("Мероприятие не найдено.")
            regs = sorted(
                (r for r in self.registrations.values() if r.event_id == event_id),
                key=lambda r: r.created_at,
                reverse=True,
            )
            return _filter_registrations(regs, query=query, status=status)

    def delete_registration(self, reg_id: str, organizer_id: str) -> Tuple[str, str]:
        with self._lock:
            reg = self.registrations.get(reg_id)
            if not reg:
                raise NotFoundError("Регистрация не найдена.")
            ev = self.events.get(reg.event_id)
            if not ev or ev.organizer_id != organizer_id:
                raise NotFoundError("Регистрация не найдена.")
            if reg.status in ("ISSUED", "CHECKED_IN") and ev.registered_count > 0:
                ev.registered_count -= 1
            qr_key = reg.qr_object_key
            del self.registrations[reg_id]
            return ev.id, qr_key

    def checkin_by_code(
        self, ticket_code: str, organizer_id: str
    ) -> Tuple[str, Optional[Registration], Optional[Event]]:
        norm_code = ticket_code.strip().upper()
        with self._lock:
            reg = next((r for r in self.registrations.values() if r.ticket_code == norm_code), None)
            if not reg:
                return ("NOT_FOUND", None, None)
            ev = self.events.get(reg.event_id)
            if not ev or ev.organizer_id != organizer_id:
                return ("NOT_FOUND", None, None)
            if reg.status == "CANCELLED":
                return ("CANCELLED", reg, ev)
            if reg.status == "CHECKED_IN":
                return ("ALREADY_USED", reg, ev)
            reg.status = "CHECKED_IN"
            reg.checked_in_at = _utcnow()
            reg.updated_at = reg.checked_in_at
            return ("OK", reg, ev)


def _filter_events(
    events: List[Event], query: str = "", category: str = "", only_available: bool = False
) -> List[Event]:
    q = query.strip().lower()
    cat = category.strip()
    out = []
    for e in events:
        if cat and e.category != cat:
            continue
        if only_available and e.seats_left <= 0:
            continue
        if q and q not in e.title.lower() and q not in e.description.lower() and q not in e.venue.lower():
            continue
        out.append(e)
    return out


def _filter_registrations(
    regs: List[Registration], query: str = "", status: str = ""
) -> List[Registration]:
    q = query.strip().lower()
    st = status.strip()
    out = []
    for r in regs:
        if st and r.status != st:
            continue
        if (
            q
            and q not in r.full_name.lower()
            and q not in r.email.lower()
            and q not in r.ticket_code.lower()
        ):
            continue
        out.append(r)
    return out


_YDB_STORE: Optional[YdbStore] = None
_MEM_STORE: Optional[InMemoryStore] = None


def seed_memory_demo(store: InMemoryStore) -> None:
    from datetime import timedelta
    from django.contrib.auth.hashers import make_password
    from django.utils import timezone as dj_tz

    if store.organizers:
        return
    org = store.upsert_organizer(
        email=settings.DEFAULT_ORGANIZER_EMAIL,
        password_hash=make_password(settings.DEFAULT_ORGANIZER_PASSWORD),
        display_name=settings.DEFAULT_ORGANIZER_NAME,
    )
    local_now = _utcnow().astimezone(dj_tz.get_current_timezone())
    base_noon = local_now.replace(hour=12, minute=0, second=0, microsecond=0)
    store.create_event(
        organizer_id=org.id,
        event_id=str(uuid.uuid4()),
        slug="yandex-cloud-meetup-2026",
        title="Yandex Cloud Meetup: Serverless и IaC",
        description="Разбираем архитектуру на Serverless YDB, Object Storage, ALB и Terraform.",
        category="meetup",
        venue="Екатеринбург, ул. Мира, 32",
        starts_at=(base_noon + timedelta(days=7)).astimezone(timezone.utc),
        capacity=50,
        status="PUBLISHED",
    )
    store.create_event(
        organizer_id=org.id,
        event_id=str(uuid.uuid4()),
        slug="python-ydb-workshop",
        title="Воркшоп: Python + Serverless YDB",
        description="Практика по транзакциям YQL и защите от овербукинга.",
        category="workshop",
        venue="Онлайн / Коворкинг",
        starts_at=(base_noon + timedelta(days=14)).astimezone(timezone.utc),
        capacity=30,
        status="PUBLISHED",
    )


def get_store():
    global _YDB_STORE, _MEM_STORE
    if settings.APP_STORAGE_BACKEND == "memory":
        if _MEM_STORE is None:
            _MEM_STORE = InMemoryStore()
            if os.environ.get("APP_DEMO_SEED", "").lower() in ("1", "true", "yes"):
                seed_memory_demo(_MEM_STORE)
        return _MEM_STORE
    if _YDB_STORE is None:
        _YDB_STORE = YdbStore()
    return _YDB_STORE
