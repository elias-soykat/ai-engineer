"""Shared pytest fixtures for database, settings, fake AI extractor, and TestClient."""

from pathlib import Path
from typing import Callable

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from backend.accounting_client import AccountingClient
from backend.ai_extractor import ExtractionError, ExtractionResult
from backend.config import Settings
from backend.db import Base, create_db_engine
from backend.main import app, get_accounting_client, get_extractor, get_storage_backend
from backend.db import get_db
from backend.schemas import ExtractedInvoice, PartnerInfo
from backend.storage import get_storage


SAMPLE_PARTNERS = [
    PartnerInfo(
        partner_code="P-1001",
        name="株式会社山田製作所",
        aliases=["ヤマダ製作所", "山田製作所"],
        registration_no="T1010001000101",
    ),
    PartnerInfo(
        partner_code="P-1002",
        name="有限会社佐藤商店",
        aliases=["佐藤商店"],
        registration_no="T2020002000202",
    ),
    PartnerInfo(
        partner_code="P-1003",
        name="東京フーズ株式会社",
        aliases=["東京フーズ"],
        registration_no="T3030003000303",
    ),
    PartnerInfo(
        partner_code="P-1004",
        name="大阪機械工業株式会社",
        aliases=["大阪機械", "大阪機械工業"],
        registration_no="T4040004000404",
    ),
    PartnerInfo(
        partner_code="P-1005",
        name="みらいITソリューションズ株式会社",
        aliases=["みらいIT", "みらいITソリューションズ"],
        registration_no="T5050005000505",
    ),
]


class FakeExtractor:
    """Deterministic fake AI extractor for testing workflow and validation logic."""

    def __init__(self, handler: Callable[[list[Path], str | None], ExtractedInvoice] | None = None):
        self.handler = handler
        self.should_fail: str | None = None

    def extract(self, rendered_page_paths: list[Path], extracted_text: str | None = None) -> ExtractionResult:
        if self.should_fail:
            raise ExtractionError(self.should_fail)
        assert self.handler is not None, "FakeExtractor requires a handler"
        extracted = self.handler(rendered_page_paths, extracted_text)
        return ExtractionResult(
            extracted=extracted,
            model="gpt-4.1-mini-test",
            input_tokens=1200,
            output_tokens=250,
            estimated_cost_usd=0.00088,
            processing_ms=320,
        )


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    db_path = tmp_path / "test.db"
    settings = Settings(
        openai_api_key="test-key",
        accounting_api_url="http://accounting.test",
        accounting_api_key="demo-key-1234",
        database_url=f"sqlite:///{db_path.as_posix()}",
        database_url_unpooled="",
        aws_access_key_id="",
        aws_secret_access_key="",
        aws_endpoint_url_s3="",
        upload_dir=tmp_path / "uploads",
        rendered_dir=tmp_path / "rendered",
    )
    settings.ensure_directories()
    return settings


@pytest.fixture
def db_session(test_settings: Settings):
    engine = create_db_engine(test_settings.database_url)
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def api_client_factory(test_settings: Settings, db_session: Session):
    def _factory(extractor: FakeExtractor):
        def _override_db():
            yield db_session

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_extractor] = lambda: extractor
        app.dependency_overrides[get_accounting_client] = lambda: AccountingClient(test_settings)
        app.dependency_overrides[get_storage_backend] = lambda: get_storage(test_settings)
        from backend.config import get_settings as _orig_get_settings

        app.dependency_overrides[_orig_get_settings] = lambda: test_settings
        return TestClient(app)

    yield _factory
    app.dependency_overrides.clear()
