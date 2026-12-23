from __future__ import annotations

from django.urls import path

from events import views

urlpatterns = [
    path("", views.event_list, name="event_list"),
    path("events/<slug:slug>/", views.event_detail, name="event_detail"),
    path("organizer/login/", views.organizer_login, name="organizer_login"),
    path("organizer/logout/", views.organizer_logout, name="organizer_logout"),
    path("organizer/", views.organizer_dashboard, name="organizer_dashboard"),
    path("organizer/events/new/", views.organizer_event_create, name="organizer_event_create"),
    path(
        "organizer/events/<str:event_id>/edit/",
        views.organizer_event_edit,
        name="organizer_event_edit",
    ),
    path(
        "organizer/events/<str:event_id>/delete/",
        views.organizer_event_delete,
        name="organizer_event_delete",
    ),
]
