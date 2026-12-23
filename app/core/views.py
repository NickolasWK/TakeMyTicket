from __future__ import annotations

from django.http import JsonResponse

from core.store import get_store


def health_liveness(_request):
    """Lightweight liveness check used by Yandex ALB."""
    return JsonResponse({"status": "ok"})


def health_readiness(_request):
    """Readiness check verifying connectivity to Serverless YDB / store."""
    ok = get_store().ping()
    if ok:
        return JsonResponse({"status": "ok", "database": "ok"})
    return JsonResponse({"status": "error", "database": "unavailable"}, status=503)
