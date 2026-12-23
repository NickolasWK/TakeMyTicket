from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


class DomainError(Exception):
    """Base error for domain rules."""


class NotFoundError(DomainError):
    """Raised when an entity does not exist."""


class OverbookingError(DomainError):
    """Raised when event capacity is exhausted."""


class DuplicateRegistrationError(DomainError):
    """Raised when email already holds an active ticket for this event."""


class InvalidStateError(DomainError):
    """Raised when an operation is invalid for the entity state."""


@dataclass
class Organizer:
    id: str
    email: str
    password_hash: str
    display_name: str
    created_at: datetime


CATEGORY_LABELS: dict[str, str] = {
    "meetup": "Митап",
    "lecture": "Лекция",
    "hackathon": "Хакатон",
    "workshop": "Воркшоп",
    "other": "Другое",
}

EVENT_STATUS_LABELS: dict[str, str] = {
    "DRAFT": "Черновик",
    "PUBLISHED": "Опубликовано",
    "ARCHIVED": "Архив",
}

REGISTRATION_STATUS_LABELS: dict[str, str] = {
    "ISSUED": "Действителен",
    "CHECKED_IN": "Использован",
    "CANCELLED": "Отменён",
}


@dataclass
class Event:
    id: str
    organizer_id: str
    slug: str
    title: str
    description: str
    category: str
    venue: str
    starts_at: datetime
    capacity: int
    registered_count: int
    status: str  # DRAFT | PUBLISHED | ARCHIVED
    cover_object_key: str
    cover_url: str
    created_at: datetime
    updated_at: datetime

    @property
    def seats_left(self) -> int:
        return max(0, self.capacity - self.registered_count)

    @property
    def category_label(self) -> str:
        return CATEGORY_LABELS.get(self.category, self.category)

    @property
    def status_label(self) -> str:
        return EVENT_STATUS_LABELS.get(self.status, self.status)


@dataclass
class Registration:
    id: str
    event_id: str
    ticket_code: str
    public_token: str
    full_name: str
    email: str
    comment: str
    status: str  # ISSUED | CHECKED_IN | CANCELLED
    qr_object_key: str
    checked_in_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime

    @property
    def status_label(self) -> str:
        return REGISTRATION_STATUS_LABELS.get(self.status, self.status)
