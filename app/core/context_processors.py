from __future__ import annotations

from django.conf import settings


def app_context(request) -> dict:
    return {
        "organizer_id": request.session.get("organizer_id"),
        "organizer_name": request.session.get("organizer_name"),
        "organizer_email": request.session.get("organizer_email"),
        "public_static_url": settings.PUBLIC_STATIC_URL,
    }
