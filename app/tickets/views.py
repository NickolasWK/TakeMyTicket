from __future__ import annotations

import csv
import io
import logging

from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from core.models_types import (
    DuplicateRegistrationError,
    InvalidStateError,
    NotFoundError,
    OverbookingError,
)
from core.qr_service import generate_and_store_qr, inline_qr_data_uri
from core.s3_client import get_s3_client
from core.store import get_store
from events.views import organizer_required
from tickets.forms import CheckinForm, RegistrationCreateForm, RegistrationUpdateForm

logger = logging.getLogger(__name__)


@require_POST
def ticket_register(request, slug: str):
    store = get_store()
    event = store.get_event_by_slug(slug)
    if not event or event.status != "PUBLISHED":
        raise Http404("Мероприятие не найдено")

    form = RegistrationCreateForm(request.POST)
    if not form.is_valid():
        return render(request, "events/detail.html", {"event": event, "form": form}, status=400)

    data = form.cleaned_data
    try:
        reg = store.register_for_event(
            slug=slug,
            full_name=data["full_name"].strip(),
            email=data["email"].strip().lower(),
            comment=data.get("comment", "").strip(),
        )
    except OverbookingError as exc:
        messages.error(request, str(exc))
        return redirect("event_detail", slug=slug)
    except DuplicateRegistrationError as exc:
        messages.warning(request, str(exc))
        return redirect("event_detail", slug=slug)
    except (NotFoundError, InvalidStateError) as exc:
        messages.error(request, str(exc))
        return redirect("event_detail", slug=slug)

    try:
        generate_and_store_qr(
            ticket_code=reg.ticket_code,
            event_title=event.title,
            qr_object_key=reg.qr_object_key,
        )
    except Exception as exc:
        logger.exception("QR generation failed for %s: %s", reg.ticket_code, exc)
        # Compensate seat reservation so no orphan ISSUED ticket without QR remains
        try:
            store.cancel_registration_by_token(reg.public_token)
        except Exception:
            logger.exception("Compensation cancel failed for %s", reg.public_token)
        messages.error(
            request,
            "Не удалось сформировать QR-билет. Пожалуйста, повторите регистрацию.",
        )
        return redirect("event_detail", slug=slug)

    messages.success(request, "Регистрация подтверждена! Ваш электронный QR-билет готов.")
    return redirect("ticket_detail", public_token=reg.public_token)


def ticket_detail(request, public_token: str):
    result = get_store().get_registration_by_token(public_token)
    if not result:
        raise Http404("Билет не найден")
    reg, event = result

    qr_url = None
    if reg.status in ("ISSUED", "CHECKED_IN"):
        if settings.APP_STORAGE_BACKEND == "memory":
            qr_url = inline_qr_data_uri(reg.ticket_code, event.title)
        else:
            qr_url = get_s3_client().generate_private_presigned_url(reg.qr_object_key, expires_in=900)

    edit_form = RegistrationUpdateForm(
        initial={"full_name": reg.full_name, "comment": reg.comment}
    )
    return render(
        request,
        "tickets/detail.html",
        {
            "reg": reg,
            "event": event,
            "qr_url": qr_url,
            "qr_is_inline": bool(qr_url and qr_url.startswith("data:")),
            "edit_form": edit_form,
        },
    )


@require_POST
def ticket_edit(request, public_token: str):
    store = get_store()
    result = store.get_registration_by_token(public_token)
    if not result:
        raise Http404("Билет не найден")

    form = RegistrationUpdateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Проверьте корректность имени и комментария.")
        return redirect("ticket_detail", public_token=public_token)

    try:
        store.update_registration_details(
            public_token=public_token,
            full_name=form.cleaned_data["full_name"].strip(),
            comment=form.cleaned_data.get("comment", "").strip(),
        )
        messages.success(request, "Данные участника в билете обновлены.")
    except (InvalidStateError, NotFoundError) as exc:
        messages.error(request, str(exc))

    return redirect("ticket_detail", public_token=public_token)


@require_POST
def ticket_cancel(request, public_token: str):
    try:
        get_store().cancel_registration_by_token(public_token)
        messages.info(request, "Билет отменён, место освобождено.")
    except (InvalidStateError, NotFoundError) as exc:
        messages.error(request, str(exc))
    return redirect("ticket_detail", public_token=public_token)


@organizer_required
def organizer_registrations(request, event_id: str):
    organizer_id = request.session["organizer_id"]
    store = get_store()
    event = store.get_event_by_id(event_id)
    if not event or event.organizer_id != organizer_id:
        raise Http404("Мероприятие не найдено")

    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    registrations = store.list_event_registrations(
        event_id=event_id,
        organizer_id=organizer_id,
        query=query,
        status=status_filter,
    )
    all_regs = store.list_event_registrations(event_id=event_id, organizer_id=organizer_id)
    stats = {
        "issued": sum(1 for r in all_regs if r.status == "ISSUED"),
        "checked_in": sum(1 for r in all_regs if r.status == "CHECKED_IN"),
        "cancelled": sum(1 for r in all_regs if r.status == "CANCELLED"),
    }
    return render(
        request,
        "organizer/registrations.html",
        {
            "event": event,
            "registrations": registrations,
            "query": query,
            "status_filter": status_filter,
            "stats": stats,
        },
    )


@organizer_required
@require_POST
def organizer_registration_delete(request, reg_id: str):
    organizer_id = request.session["organizer_id"]
    event_id = request.POST.get("event_id", "")
    try:
        deleted_event_id, qr_key = get_store().delete_registration(
            reg_id=reg_id,
            organizer_id=organizer_id,
        )
        if qr_key and settings.APP_STORAGE_BACKEND != "memory":
            get_s3_client().delete_private_object(qr_key)
        messages.success(request, "Регистрация удалена.")
        return redirect("organizer_registrations", event_id=deleted_event_id)
    except NotFoundError as exc:
        messages.error(request, str(exc))
        if event_id:
            return redirect("organizer_registrations", event_id=event_id)
        return redirect("organizer_dashboard")


@organizer_required
def organizer_export_csv(request, event_id: str):
    organizer_id = request.session["organizer_id"]
    store = get_store()
    event = store.get_event_by_id(event_id)
    if not event or event.organizer_id != organizer_id:
        raise Http404("Мероприятие не найдено")

    regs = store.list_event_registrations(event_id=event_id, organizer_id=organizer_id)
    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8 BOM for clean Excel opening on Windows
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Код билета", "ФИО", "Email", "Комментарий", "Статус", "Check-in", "Создан"])
    for r in regs:
        writer.writerow(
            [
                r.ticket_code,
                r.full_name,
                r.email,
                r.comment,
                r.status,
                r.checked_in_at.isoformat() if r.checked_in_at else "",
                r.created_at.isoformat(),
            ]
        )

    response = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{event.slug}-participants.csv"'
    return response


@organizer_required
def organizer_checkin(request):
    organizer_id = request.session["organizer_id"]
    form = CheckinForm(request.POST or None)
    outcome = None
    reg = None
    event = None

    if request.method == "POST" and form.is_valid():
        code = form.cleaned_data["ticket_code"]
        outcome, reg, event = get_store().checkin_by_code(
            ticket_code=code,
            organizer_id=organizer_id,
        )
        form = CheckinForm()  # Ready for next scan

    return render(
        request,
        "organizer/checkin.html",
        {
            "form": form,
            "outcome": outcome,
            "reg": reg,
            "event": event,
        },
    )
