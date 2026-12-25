#!/usr/bin/env python
"""
Generate app/.env.cloud and scripts/.deploy_targets.json from `terraform output -json`.
Keeps secrets out of cloud-init user-data and Git.
"""
from __future__ import annotations

import json
import secrets
import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    tf_dir = root / "terraform"

    res = subprocess.run(
        ["terraform", "output", "-json"],
        cwd=str(tf_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        print(res.stderr or res.stdout, file=sys.stderr)
        return res.returncode

    outputs = json.loads(res.stdout)
    val = lambda key, default="": outputs.get(key, {}).get("value", default)

    alb_ip = val("alb_public_ip")
    alb_url = val("alb_url")
    pub_bucket = val("public_bucket_name")
    pub_bucket_url = val("public_bucket_base_url")
    priv_bucket = val("private_bucket_name")
    ydb_endpoint = val("ydb_api_endpoint"); ydb_endpoint = ydb_endpoint if ydb_endpoint.startswith("grpc") else f"grpcs://{ydb_endpoint}"; ydb_endpoint = ydb_endpoint if ydb_endpoint.startswith("grpc") else f"grpcs://{ydb_endpoint}"
    ydb_db = val("ydb_database_path")
    qr_fn_url = val("qr_function_url")
    s3_access = val("backend_s3_access_key")
    s3_secret = val("backend_s3_secret_key")

    django_secret = secrets.token_urlsafe(48)
    env_lines = [
        f"DJANGO_SECRET_KEY={django_secret}",
        "DJANGO_DEBUG=false",
        f"DJANGO_ALLOWED_HOSTS={alb_ip},localhost,127.0.0.1",
        f"CSRF_TRUSTED_ORIGINS={alb_url}",
        "APP_STORAGE_BACKEND=ydb",
        f"YDB_ENDPOINT={ydb_endpoint}",
        f"YDB_DATABASE={ydb_db}",
        "YDB_SA_KEY_FILE=",
        "S3_ENDPOINT_URL=https://storage.yandexcloud.net",
        "S3_PUBLIC_ENDPOINT_URL=https://storage.yandexcloud.net",
        "S3_REGION=ru-central1",
        f"S3_ACCESS_KEY_ID={s3_access}",
        f"S3_SECRET_ACCESS_KEY={s3_secret}",
        f"S3_PUBLIC_BUCKET={pub_bucket}",
        f"S3_PRIVATE_BUCKET={priv_bucket}",
        f"PUBLIC_STATIC_URL={pub_bucket_url}/static/",
        f"PUBLIC_BUCKET_BASE_URL={pub_bucket_url}",
        f"QR_FUNCTION_URL={qr_fn_url}",
        "QR_FUNCTION_TOKEN=",
        "DEFAULT_ORGANIZER_EMAIL=organizer@takemyticket.local",
        "DEFAULT_ORGANIZER_PASSWORD=ChangeMe123!",
        "DEFAULT_ORGANIZER_NAME=Команда TakeMyTicket",
    ]

    env_path = root / "app" / ".env.cloud"
    env_path.write_text("\n".join(env_lines) + "\n", encoding="utf-8")

    targets = {
        "alb_url": alb_url,
        "public_bucket": pub_bucket,
        "s3_access_key": s3_access,
        "s3_secret_key": s3_secret,
        "app_private_ips": val("app_private_ips", []),
        "app_public_ips": val("app_public_ips", []),
        "bastion_public_ip": val("bastion_public_ip", ""),
    }
    targets_path = root / "scripts" / ".deploy_targets.json"
    targets_path.write_text(json.dumps(targets, indent=2), encoding="utf-8")

    print(f"[OK] Generated {env_path}")
    print(f"[OK] Generated {targets_path}")
    print("Note: Change DEFAULT_ORGANIZER_PASSWORD in app/.env.cloud before deploying!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
