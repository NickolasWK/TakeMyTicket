from __future__ import annotations

from django.urls import include, path

from core.views import health_liveness, health_readiness

urlpatterns = [
    path("health", health_liveness, name="health"),
    path("health/ready", health_readiness, name="health_ready"),
    path("", include("events.urls")),
    path("", include("tickets.urls")),
]
