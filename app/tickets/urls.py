from __future__ import annotations

from django.urls import path

from tickets import views

urlpatterns = [
    path("events/<slug:slug>/register/", views.ticket_register, name="ticket_register"),
    path("tickets/<str:public_token>/", views.ticket_detail, name="ticket_detail"),
    path("tickets/<str:public_token>/edit/", views.ticket_edit, name="ticket_edit"),
    path("tickets/<str:public_token>/cancel/", views.ticket_cancel, name="ticket_cancel"),
    path(
        "organizer/events/<str:event_id>/registrations/",
        views.organizer_registrations,
        name="organizer_registrations",
    ),
    path(
        "organizer/registrations/<str:reg_id>/delete/",
        views.organizer_registration_delete,
        name="organizer_registration_delete",
    ),
    path(
        "organizer/events/<str:event_id>/export.csv",
        views.organizer_export_csv,
        name="organizer_export_csv",
    ),
    path("organizer/checkin/", views.organizer_checkin, name="organizer_checkin"),
]
