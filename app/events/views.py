from __future__ import annotations

import functools
import uuid
from datetime import timezone

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.hashers import check_password
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from core.models_types import InvalidStateError, NotFoundError
from core.s3_client import ALLOWED_COVER_CONTENT_TYPES, get_s3_client
from core.store import get_store
from events.forms import CATEGORY_CHOICES, EventForm, OrganizerLoginForm
from tickets.forms import RegistrationCreateForm


def organizer_required(view_func):
    @functools.wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.session.get("organizer_id"):
            messages.info(request, "Войдите в кабинет организатора.")
            return redirect("organizer_login")
        return view_func(request, *args, **kwargs)

    return wrapper


def event_list(request):
    query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    only_available = request.GET.get("only_available") == "1"

    events = get_store().list_public_events(
        query=query,
        category=category,
        only_available=only_available,
    )
    return render(
        request,
        "events/list.html",
        {
            "events": events,
            "query": query,
            "category": category,
            "only_available": only_available,
            "categories": CATEGORY_CHOICES,
        },
    )


def event_detail(request, slug: str):
    event = get_store().get_event_by_slug(slug)
    if not event or (
        event.status != "PUBLISHED"
        and event.organizer_id != request.session.get("organizer_id")
    ):
        raise Http404("Мероприятие не найдено")

    form = RegistrationCreateForm()
    return render(
        request,
        "events/detail.html",
        {
            "event": event,
            "form": form,
        },
    )


def organizer_login(request):
    if request.session.get("organizer_id"):
        return redirect("organizer_dashboard")

    form = OrganizerLoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].strip().lower()
        password = form.cleaned_data["password"]
        organizer = get_store().get_organizer_by_email(email)
        if organizer and check_password(password, organizer.password_hash):
            request.session["organizer_id"] = organizer.id
            request.session["organizer_name"] = organizer.display_name
            request.session["organizer_email"] = organizer.email
            messages.success(request, f"Добро пожаловать, {organizer.display_name}!")
            return redirect("organizer_dashboard")
        messages.error(request, "Неверный email или пароль.")

    return render(request, "organizer/login.html", {"form": form})


@require_POST
def organizer_logout(request):
    request.session.flush()
    messages.info(request, "Вы вышли из кабинета организатора.")
    return redirect("event_list")


@organizer_required
def organizer_dashboard(request):
    organizer_id = request.session["organizer_id"]
    events = get_store().list_organizer_events(organizer_id)
    total_capacity = sum(e.capacity for e in events)
    total_registered = sum(e.registered_count for e in events)
    published_count = sum(1 for e in events if e.status == "PUBLISHED")
    return render(
        request,
        "organizer/dashboard.html",
        {
            "events": events,
            "total_events": len(events),
            "published_count": published_count,
            "total_capacity": total_capacity,
            "total_registered": total_registered,
        },
    )


def _upload_cover_if_present(cover_file, event_id: str, old_key: str = "", old_url: str = ""):
    if not cover_file:
        return old_key, old_url
    ext = ALLOWED_COVER_CONTENT_TYPES[cover_file.content_type]
    new_key = f"covers/{event_id}/{uuid.uuid4().hex}{ext}"
    if settings.APP_STORAGE_BACKEND == "memory":
        return new_key, ""
    s3 = get_s3_client()
    new_url = s3.upload_public_object(
        key=new_key,
        data=cover_file.read(),
        content_type=cover_file.content_type,
    )
    if old_key:
        s3.delete_public_object(old_key)
    return new_key, new_url


def _ensure_utc(dt):
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@organizer_required
def organizer_event_create(request):
    organizer_id = request.session["organizer_id"]
    form = EventForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        event_id = str(uuid.uuid4())
        slug = data["slug"] or slugify(data["title"], allow_unicode=False) or f"event-{uuid.uuid4().hex[:8]}"
        cover_key, cover_url = _upload_cover_if_present(data.get("cover"), event_id)
        try:
            event = get_store().create_event(
                organizer_id=organizer_id,
                event_id=event_id,
                slug=slug,
                title=data["title"],
                description=data["description"],
                category=data["category"],
                venue=data["venue"],
                starts_at=_ensure_utc(data["starts_at"]),
                capacity=data["capacity"],
                status=data["status"],
                cover_object_key=cover_key,
                cover_url=cover_url,
            )
            messages.success(request, f"Мероприятие «{event.title}» создано.")
            return redirect("organizer_dashboard")
        except InvalidStateError as exc:
            messages.error(request, str(exc))

    return render(
        request,
        "organizer/event_form.html",
        {"form": form, "is_edit": False},
    )


@organizer_required
def organizer_event_edit(request, event_id: str):
    organizer_id = request.session["organizer_id"]
    store = get_store()
    event = store.get_event_by_id(event_id)
    if not event or event.organizer_id != organizer_id:
        raise Http404("Мероприятие не найдено")

    if request.method == "POST":
        form = EventForm(request.POST, request.FILES)
        if form.is_valid():
            data = form.cleaned_data
            slug = data["slug"] or slugify(data["title"], allow_unicode=False) or event.slug
            cover_key, cover_url = _upload_cover_if_present(
                data.get("cover"),
                event_id,
                old_key=event.cover_object_key,
                old_url=event.cover_url,
            )
            try:
                updated = store.update_event(
                    event_id=event_id,
                    organizer_id=organizer_id,
                    slug=slug,
                    title=data["title"],
                    description=data["description"],
                    category=data["category"],
                    venue=data["venue"],
                    starts_at=_ensure_utc(data["starts_at"]),
                    capacity=data["capacity"],
                    status=data["status"],
                    cover_object_key=cover_key,
                    cover_url=cover_url,
                )
                messages.success(request, f"Мероприятие «{updated.title}» обновлено.")
                return redirect("organizer_dashboard")
            except (InvalidStateError, NotFoundError) as exc:
                messages.error(request, str(exc))
    else:
        form = EventForm(
            initial={
                "title": event.title,
                "slug": event.slug,
                "category": event.category,
                "venue": event.venue,
                "starts_at": event.starts_at.astimezone().strftime("%Y-%m-%dT%H:%M"),
                "capacity": event.capacity,
                "status": event.status,
                "description": event.description,
            }
        )

    return render(
        request,
        "organizer/event_form.html",
        {"form": form, "event": event, "is_edit": True},
    )


@organizer_required
@require_POST
def organizer_event_delete(request, event_id: str):
    organizer_id = request.session["organizer_id"]
    store = get_store()
    event = store.get_event_by_id(event_id)
    if not event or event.organizer_id != organizer_id:
        raise Http404("Мероприятие не найдено")

    cover_key = event.cover_object_key
    try:
        qr_keys = store.delete_event(event_id=event_id, organizer_id=organizer_id)
        if settings.APP_STORAGE_BACKEND != "memory":
            s3 = get_s3_client()
            if cover_key:
                s3.delete_public_object(cover_key)
            for qk in qr_keys:
                s3.delete_private_object(qk)
        messages.success(request, f"Мероприятие «{event.title}» удалено.")
    except NotFoundError as exc:
        messages.error(request, str(exc))
    return redirect("organizer_dashboard")
