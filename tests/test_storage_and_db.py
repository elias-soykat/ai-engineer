"""Unit tests for Neon Postgres URL normalization and Neon Object Storage (S3) adapter."""

from io import BytesIO
from types import SimpleNamespace

from backend.config import Settings
from backend.db import normalize_sqlalchemy_url
from backend.storage import LocalDiskStorage, NeonS3Storage, get_storage, parse_s3_ref


def test_normalize_sqlalchemy_url_uses_psycopg_for_postgres():
    assert (
        normalize_sqlalchemy_url('"postgresql://user:pass@host/db?sslmode=require"')
        == "postgresql+psycopg://user:pass@host/db?sslmode=require"
    )
    assert (
        normalize_sqlalchemy_url("postgres://user:pass@host/db")
        == "postgresql+psycopg://user:pass@host/db"
    )
    assert normalize_sqlalchemy_url("sqlite:///./data/test.db") == "sqlite:///./data/test.db"


def test_parse_s3_ref():
    assert parse_s3_ref("s3://uploads/invoices/123/page_1.png") == (
        "uploads",
        "invoices/123/page_1.png",
    )
    assert parse_s3_ref("C:/local/file.png") is None


def test_get_storage_selects_local_or_neon_s3(tmp_path):
    local_settings = Settings(
        upload_dir=tmp_path / "uploads",
        rendered_dir=tmp_path / "rendered",
        aws_access_key_id="",
        aws_secret_access_key="",
        aws_endpoint_url_s3="",
    )
    assert isinstance(get_storage(local_settings), LocalDiskStorage)

    s3_settings = Settings(
        upload_dir=tmp_path / "uploads",
        rendered_dir=tmp_path / "rendered",
        aws_access_key_id="AKIA_TEST",
        aws_secret_access_key="SECRET_TEST",
        aws_endpoint_url_s3="https://branch.storage.example.neon.tech",
        aws_region="ap-southeast-1",
        neon_storage_bucket="uploads",
    )
    store = get_storage(s3_settings)
    assert isinstance(store, NeonS3Storage)
    assert store.client._client_config.s3["addressing_style"] == "path"
    assert store.client._client_config.signature_version == "s3v4"


def test_neon_s3_storage_put_get_delete_roundtrip(tmp_path, monkeypatch):
    s3_settings = Settings(
        upload_dir=tmp_path / "uploads",
        rendered_dir=tmp_path / "rendered",
        aws_access_key_id="AKIA_TEST",
        aws_secret_access_key="SECRET_TEST",
        aws_endpoint_url_s3="https://branch.storage.example.neon.tech",
        aws_region="ap-southeast-1",
        neon_storage_bucket="uploads",
    )
    store = NeonS3Storage(s3_settings)
    objects: dict[tuple[str, str], bytes] = {}

    def fake_put_object(**kwargs):
        objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs["Body"]

    def fake_get_object(**kwargs):
        return {"Body": BytesIO(objects[(kwargs["Bucket"], kwargs["Key"])])}

    def fake_delete_objects(**kwargs):
        for item in kwargs["Delete"]["Objects"]:
            objects.pop((kwargs["Bucket"], item["Key"]), None)

    monkeypatch.setattr(store, "client", SimpleNamespace(
        put_object=fake_put_object,
        get_object=fake_get_object,
        delete_objects=fake_delete_objects,
        generate_presigned_url=lambda op, Params, ExpiresIn: f"https://signed/{Params['Bucket']}/{Params['Key']}?exp={ExpiresIn}",
    ))

    ref = store.put_bytes("invoices/abc/page_1.png", b"png-bytes", content_type="image/png")
    assert ref == "s3://uploads/invoices/abc/page_1.png"
    assert store.get_bytes(ref) == b"png-bytes"
    assert store.presigned_url(ref, 600) == "https://signed/uploads/invoices/abc/page_1.png?exp=600"
    store.delete_refs([ref])
    assert objects == {}
