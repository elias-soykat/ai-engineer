"""Object storage abstraction for Neon Object Storage (S3 path-style + SigV4) and local fallback."""

from pathlib import Path
from typing import Protocol

import boto3
from botocore.config import Config

from backend.config import Settings


class StorageBackend(Protocol):
    """Unified byte storage interface for original documents and rendered page PNGs."""

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        ...

    def get_bytes(self, ref: str) -> bytes:
        ...

    def delete_refs(self, refs: list[str]) -> None:
        ...

    def presigned_url(self, ref: str, expires_in: int = 3600) -> str | None:
        ...


def parse_s3_ref(ref: str) -> tuple[str, str] | None:
    """Parse s3://bucket/key into (bucket, key), or return None for local paths."""
    if not ref.startswith("s3://"):
        return None
    without_scheme = ref.removeprefix("s3://")
    bucket, _, key = without_scheme.partition("/")
    return bucket, key


class NeonS3Storage:
    """S3-compatible storage wired to Neon Object Storage (path-style addressing + SigV4)."""

    def __init__(self, settings: Settings):
        self.bucket = settings.neon_storage_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.aws_endpoint_url_s3,
            region_name=settings.aws_region,
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
            config=Config(s3={"addressing_style": "path"}, signature_version="s3v4"),
        )

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        clean_key = key.lstrip("/")
        self.client.put_object(
            Bucket=self.bucket,
            Key=clean_key,
            Body=data,
            ContentType=content_type,
        )
        return f"s3://{self.bucket}/{clean_key}"

    def get_bytes(self, ref: str) -> bytes:
        parsed = parse_s3_ref(ref)
        if parsed is None:
            return Path(ref).read_bytes()
        bucket, key = parsed
        obj = self.client.get_object(Bucket=bucket, Key=key)
        return obj["Body"].read()

    def delete_refs(self, refs: list[str]) -> None:
        by_bucket: dict[str, list[dict[str, str]]] = {}
        for ref in refs:
            parsed = parse_s3_ref(ref)
            if parsed is None:
                path = Path(ref)
                if path.exists():
                    path.unlink(missing_ok=True)
            else:
                bucket, key = parsed
                by_bucket.setdefault(bucket, []).append({"Key": key})

        for bucket, objs in by_bucket.items():
            if objs:
                self.client.delete_objects(Bucket=bucket, Delete={"Objects": objs, "Quiet": True})

    def presigned_url(self, ref: str, expires_in: int = 3600) -> str | None:
        parsed = parse_s3_ref(ref)
        if parsed is None:
            return None
        bucket, key = parsed
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=expires_in,
        )


class LocalDiskStorage:
    """Local filesystem storage used only when Neon Object Storage env vars are not configured."""

    def __init__(self, settings: Settings):
        self.base_dir = settings.upload_dir.parent
        settings.ensure_directories()

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        clean_key = key.lstrip("/")
        base_resolved = self.base_dir.resolve()
        target = (base_resolved / clean_key).resolve()
        if not target.is_relative_to(base_resolved):
            raise ValueError(f"Unsafe storage key path: {key}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)

    def get_bytes(self, ref: str) -> bytes:
        return Path(ref).read_bytes()

    def delete_refs(self, refs: list[str]) -> None:
        for ref in refs:
            path = Path(ref)
            if path.exists():
                path.unlink(missing_ok=True)

    def presigned_url(self, ref: str, expires_in: int = 3600) -> str | None:
        return None


def get_storage(settings: Settings) -> StorageBackend:
    """Return NeonS3Storage when S3 credentials are configured, else LocalDiskStorage."""
    if settings.is_object_storage_configured:
        return NeonS3Storage(settings)
    return LocalDiskStorage(settings)
