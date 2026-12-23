from __future__ import annotations

import io
import json
import os

import boto3
import qrcode
from botocore.config import Config
from PIL import Image, ImageDraw


def _build_qr_png(ticket_code: str) -> bytes:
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
    canvas = Image.new("RGB", (width, height + 46), "#ffffff")
    canvas.paste(qr_img, (0, 0))
    draw = ImageDraw.Draw(canvas)
    bbox = draw.textbbox((0, 0), ticket_code)
    text_w = bbox[2] - bbox[0]
    x = max(8, (width - text_w) // 2)
    draw.text((x, height + 12), ticket_code, fill="#3b5bfd")

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


def _s3_client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ.get("S3_ENDPOINT_URL", "https://storage.yandexcloud.net"),
        region_name=os.environ.get("S3_REGION", "ru-central1"),
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4"),
    )


def handler(event, _context):
    """Yandex Cloud Function HTTP entrypoint for QR PNG generation."""
    raw_body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        import base64

        raw_body = base64.b64decode(raw_body).decode("utf-8")

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        return {
            "statusCode": 400,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"error": "Invalid JSON body"}),
        }

    ticket_code = str(payload.get("ticket_code", "")).strip()
    qr_object_key = str(payload.get("qr_object_key", "")).strip()
    if not ticket_code or not qr_object_key:
        return {
            "statusCode": 400,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"error": "ticket_code and qr_object_key are required"}),
        }

    bucket = os.environ["S3_PRIVATE_BUCKET"]
    png_bytes = _build_qr_png(ticket_code)
    _s3_client().put_object(
        Bucket=bucket,
        Key=qr_object_key,
        Body=png_bytes,
        ContentType="image/png",
    )

    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({"ok": True, "qr_object_key": qr_object_key}),
    }
