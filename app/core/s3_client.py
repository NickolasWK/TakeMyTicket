from __future__ import annotations

import logging
from typing import Optional

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

logger = logging.getLogger(__name__)

ALLOWED_COVER_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


class S3StorageClient:
    """Wrapper over boto3 S3 client for Yandex Object Storage / MinIO."""

    def __init__(self) -> None:
        self._client = None
        self._presign_client = None

    def _build_client(self, endpoint_url: str):
        return boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=settings.S3_REGION,
            aws_access_key_id=settings.S3_ACCESS_KEY_ID,
            aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path" if "localhost" in endpoint_url or "minio" in endpoint_url else "virtual"},
            ),
        )

    @property
    def client(self):
        if self._client is None:
            self._client = self._build_client(settings.S3_ENDPOINT_URL)
        return self._client

    @property
    def presign_client(self):
        if self._presign_client is None:
            self._presign_client = self._build_client(settings.S3_PUBLIC_ENDPOINT_URL)
        return self._presign_client

    def upload_public_object(
        self,
        key: str,
        data: bytes,
        content_type: str,
        cache_control: str = "public, max-age=86400",
    ) -> str:
        self.client.put_object(
            Bucket=settings.S3_PUBLIC_BUCKET,
            Key=key,
            Body=data,
            ContentType=content_type,
            CacheControl=cache_control,
        )
        return f"{settings.PUBLIC_BUCKET_BASE_URL}/{key.lstrip('/')}"

    def upload_private_object(self, key: str, data: bytes, content_type: str) -> str:
        self.client.put_object(
            Bucket=settings.S3_PRIVATE_BUCKET,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    def delete_public_object(self, key: str) -> None:
        if not key:
            return
        try:
            self.client.delete_object(Bucket=settings.S3_PUBLIC_BUCKET, Key=key)
        except (BotoCoreError, ClientError) as exc:
            logger.warning("Failed to delete public S3 object %s: %s", key, exc)

    def delete_private_object(self, key: str) -> None:
        if not key:
            return
        try:
            self.client.delete_object(Bucket=settings.S3_PRIVATE_BUCKET, Key=key)
        except (BotoCoreError, ClientError) as exc:
            logger.warning("Failed to delete private S3 object %s: %s", key, exc)

    def generate_private_presigned_url(self, key: str, expires_in: int = 900) -> Optional[str]:
        if not key:
            return None
        try:
            return self.presign_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": settings.S3_PRIVATE_BUCKET, "Key": key},
                ExpiresIn=expires_in,
            )
        except (BotoCoreError, ClientError) as exc:
            logger.warning("Failed to presign S3 object %s: %s", key, exc)
            return None


_s3_client: Optional[S3StorageClient] = None


def get_s3_client() -> S3StorageClient:
    global _s3_client
    if _s3_client is None:
        _s3_client = S3StorageClient()
    return _s3_client
