"""Unit tests for OpenAIResponsesExtractor structured output and error handling."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.ai_extractor import ExtractionError, OpenAIResponsesExtractor, estimate_cost_usd
from backend.config import Settings
from backend.schemas import ExtractedInvoice, ExtractedLineItem


def _sample_parsed() -> ExtractedInvoice:
    return ExtractedInvoice(
        supplier_name="株式会社山田製作所",
        supplier_registration_no="T1010001000101",
        invoice_number="YM-2026-0107",
        issue_date_raw="2026年1月7日",
        issue_date_iso="2026-01-07",
        due_date_raw="2026年2月28日",
        due_date_iso="2026-02-28",
        currency="JPY",
        default_tax_rate_percent=10,
        lines=[
            ExtractedLineItem(
                description="精密部品A-100",
                quantity=120,
                unit="個",
                unit_price=1250,
                amount=150000,
                tax_rate_percent=10,
                raw_tax_rate_text="10%",
                confidence=0.98,
            )
        ],
        printed_subtotal=150000,
        printed_tax_amount=15000,
        printed_total_amount=165000,
        overall_confidence=0.98,
    )


class _StubResponses:
    def __init__(self, response):
        self._response = response
        self.last_kwargs = None

    def parse(self, **kwargs):
        self.last_kwargs = kwargs
        return self._response


class _StubOpenAIClient:
    def __init__(self, response):
        self.responses = _StubResponses(response)


def test_extractor_parses_responses_api_and_estimates_cost(tmp_path: Path):
    img = tmp_path / "page1.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")

    parsed = _sample_parsed()
    fake_resp = SimpleNamespace(
        output_parsed=parsed,
        usage=SimpleNamespace(input_tokens=2000, output_tokens=500),
        output=[],
    )
    stub_client = _StubOpenAIClient(fake_resp)
    settings = Settings(openai_api_key="sk-test", openai_model="gpt-4.1-mini")

    extractor = OpenAIResponsesExtractor(settings, client=stub_client)
    res = extractor.extract([img], extracted_text="請求書番号: YM-2026-0107")

    assert res.extracted.invoice_number == "YM-2026-0107"
    assert res.input_tokens == 2000
    assert res.output_tokens == 500
    assert res.estimated_cost_usd == estimate_cost_usd("gpt-4.1-mini", 2000, 500)
    assert stub_client.responses.last_kwargs["text_format"] is ExtractedInvoice


def test_extractor_raises_on_missing_api_key(tmp_path: Path):
    img = tmp_path / "page1.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    settings = Settings(openai_api_key="", openai_model="gpt-4.1-mini")
    extractor = OpenAIResponsesExtractor(settings)
    with pytest.raises(ExtractionError, match="OPENAI_API_KEY"):
        extractor.extract([img])


def test_extractor_handles_refusal_or_empty_parsed_output(tmp_path: Path):
    img = tmp_path / "page1.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    fake_resp = SimpleNamespace(
        output_parsed=None,
        output_text=None,
        output=[
            SimpleNamespace(content=[SimpleNamespace(type="refusal", refusal="Cannot read image")])
        ],
    )
    settings = Settings(openai_api_key="sk-test")
    extractor = OpenAIResponsesExtractor(settings, client=_StubOpenAIClient(fake_resp))
    with pytest.raises(ExtractionError, match="Cannot read image"):
        extractor.extract([img])
