from __future__ import annotations

import base64
import io
import logging
import time
from typing import Optional

import qrcode
import requests
from django.conf import settings
from PIL import Image, ImageDraw, ImageFont

from core.s3_client import get_s3_client

logger = logging.getLogger(__name__)

_IAM_TOKEN_CACHE: dict[str, float | str] = {"token": "", "expires_at": 0.0}
_METADATA_TOKEN_URL = (
    "http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token"
)


def _get_metadata_iam_token() -> str:
    """Fetch IAM token from Yandex Cloud VM Metadata Service with in-memory caching."""
    now = time.time()
    cached = str(_IAM_TOKEN_CACHE.get("token", ""))
    if cached and float(_IAM_TOKEN_CACHE.get("expires_at", 0.0)) - 60 > now:
        return cached
    try:
        resp = requests.get(
            _METADATA_TOKEN_URL,
            headers={"Metadata-Flavor": "Google"},
            timeout=2,
        )
        resp.raise_for_status()
        data = resp.json()
        token = data["access_token"]
        expires_in = float(data.get("expires_in", 3600))
        _IAM_TOKEN_CACHE["token"] = token
        _IAM_TOKEN_CACHE["expires_at"] = now + expires_in
        return token
    except Exception as exc:
        logger.debug("Metadata IAM token unavailable (expected outside YC VM): %s", exc)
        return ""


def build_qr_png_bytes(ticket_code: str, event_title: str = "") -> bytes:
    """Generate a crisp QR PNG image with the ticket code caption."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr.add_data(ticket_code)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#111827", back_color="#ffffff").convert("RGB")

    width, height = qr_img.size
    footer_h = 48
    canvas = Image.new("RGB", (width, height + footer_h), "#ffffff")
    canvas.paste(qr_img, (0, 0))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.load_default(size=20)
    except TypeError:
        font = ImageFont.load_default()
    label = ticket_code
    text_bbox = draw.textbbox((0, 0), label, font=font)
    text_w = text_bbox[2] - text_bbox[0]
    text_h = text_bbox[3] - text_bbox[1]
    x = max(8, (width - text_w) // 2)
    y = height + max(4, (footer_h - text_h) // 2) - 4
    draw.text((x, y), label, fill="#3b5bfd", font=font)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


def generate_and_store_qr(ticket_code: str, event_title: str, qr_object_key: str) -> str:
    """
    Generate QR PNG via HTTP Cloud Function if QR_FUNCTION_URL is configured;
    otherwise generate locally and upload to the private Object Storage bucket.
    """
    if settings.QR_FUNCTION_URL:
        headers = {"Content-Type": "application/json"}
        token = settings.QR_FUNCTION_TOKEN or _get_metadata_iam_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = {
            "ticket_code": ticket_code,
            "event_title": event_title,
            "qr_object_key": qr_object_key,
        }
        resp = requests.post(settings.QR_FUNCTION_URL, json=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return data.get("qr_object_key", qr_object_key)

    png_bytes = build_qr_png_bytes(ticket_code=ticket_code, event_title=event_title)
    if settings.APP_STORAGE_BACKEND == "memory":
        return qr_object_key

    s3 = get_s3_client()
    return s3.upload_private_object(
        key=qr_object_key,
        data=png_bytes,
        content_type="image/png",
    )


def inline_qr_data_uri(ticket_code: str, event_title: str = "") -> str:
    """Fallback data URI for local in-memory preview mode without MinIO/S3."""
    png_bytes = build_qr_png_bytes(ticket_code=ticket_code, event_title=event_title)
    b64 = base64.b64encode(png_bytes).decode("ascii")
    return f"data:image/png;base64,{b64}"
