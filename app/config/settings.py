from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-insecure-secret-key-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "false").lower() in ("1", "true", "yes")

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if h.strip()
]

CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "CSRF_TRUSTED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000"
    ).split(",")
    if o.strip()
]

INSTALLED_APPS = [
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "events",
    "tickets",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.app_context",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Signed-cookie sessions keep the Django tier 100% stateless with zero SQLite/Postgres dependency
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 12

# ALB proxy headers
USE_X_FORWARDED_HOST = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

LANGUAGE_CODE = "ru-ru"
TIME_ZONE = os.environ.get("APP_TIME_ZONE", "Asia/Yekaterinburg")
USE_I18N = True
USE_TZ = True

# Static files: locally served from /static/, in Yandex Cloud served from Object Storage (or ALB /static/)
PUBLIC_STATIC_URL = os.environ.get("PUBLIC_STATIC_URL", "/static/")
if not PUBLIC_STATIC_URL.endswith("/"):
    PUBLIC_STATIC_URL += "/"
STATIC_URL = PUBLIC_STATIC_URL
STATICFILES_DIRS = [BASE_DIR / "static"]

# Application-specific settings
APP_STORAGE_BACKEND = os.environ.get("APP_STORAGE_BACKEND", "ydb").strip().lower()

YDB_ENDPOINT = os.environ.get("YDB_ENDPOINT", "grpc://localhost:2136").strip()
YDB_DATABASE = os.environ.get("YDB_DATABASE", "/local").strip()
YDB_SA_KEY_FILE = os.environ.get("YDB_SA_KEY_FILE", "").strip()

S3_ENDPOINT_URL = os.environ.get("S3_ENDPOINT_URL", "http://localhost:9000").strip()
S3_PUBLIC_ENDPOINT_URL = os.environ.get("S3_PUBLIC_ENDPOINT_URL", "").strip() or S3_ENDPOINT_URL
S3_REGION = os.environ.get("S3_REGION", "us-east-1").strip()
S3_ACCESS_KEY_ID = os.environ.get("S3_ACCESS_KEY_ID", "minioadmin").strip()
S3_SECRET_ACCESS_KEY = os.environ.get("S3_SECRET_ACCESS_KEY", "minioadmin").strip()
S3_PUBLIC_BUCKET = os.environ.get("S3_PUBLIC_BUCKET", "takemyticket-public-local").strip()
S3_PRIVATE_BUCKET = os.environ.get("S3_PRIVATE_BUCKET", "takemyticket-private-local").strip()
PUBLIC_BUCKET_BASE_URL = os.environ.get(
    "PUBLIC_BUCKET_BASE_URL", f"{S3_ENDPOINT_URL.rstrip('/')}/{S3_PUBLIC_BUCKET}"
).strip().rstrip("/")

QR_FUNCTION_URL = os.environ.get("QR_FUNCTION_URL", "").strip()
QR_FUNCTION_TOKEN = os.environ.get("QR_FUNCTION_TOKEN", "").strip()

DEFAULT_ORGANIZER_EMAIL = os.environ.get(
    "DEFAULT_ORGANIZER_EMAIL", "organizer@takemyticket.local"
).strip()
DEFAULT_ORGANIZER_PASSWORD = os.environ.get("DEFAULT_ORGANIZER_PASSWORD", "ChangeMe123!")
DEFAULT_ORGANIZER_NAME = os.environ.get("DEFAULT_ORGANIZER_NAME", "Команда TakeMyTicket").strip()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {
            "format": "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "simple",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
}
