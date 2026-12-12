"""Tests for document ingestion (PDF/image) and deterministic financial validation."""

from pathlib import Path

from backend.config import BASE_DIR, Settings
from backend.ingestion import ingest_bytes, sanitize_filename
from backend.validator import LineInput, calculate_totals, validate_invoice
from tests.conftest import SAMPLE_PARTNERS


class TestDocumentIngestion:
    def test_ingests_multipage_text_pdf(self, test_settings: Settings):
        pdf_path = BASE_DIR / "invoices" / "invoice_02.pdf"
        doc = ingest_bytes("inv-02", pdf_path.name, pdf_path.read_bytes(), test_settings)
        assert doc.source_type == "pdf_text"
        assert doc.page_count == 2
        assert len(doc.rendered_page_refs) == 2
        assert all(Path(p).exists() for p in doc.rendered_page_refs)
        assert doc.extracted_text is not None
        assert "OSK-26-0112" in doc.extracted_text
        assert "No.026" in doc.extracted_text

    def test_ingests_scanned_pdf_without_text_layer(self, test_settings: Settings):
        pdf_path = BASE_DIR / "invoices" / "invoice_09.pdf"
        doc = ingest_bytes("inv-09", pdf_path.name, pdf_path.read_bytes(), test_settings)
        assert doc.source_type == "pdf_scanned"
        assert doc.page_count == 1
        assert len(doc.rendered_page_refs) == 1
        assert Path(doc.rendered_page_refs[0]).exists()

    def test_ingests_scanned_jpg_image(self, test_settings: Settings):
        jpg_path = BASE_DIR / "invoices" / "invoice_08.jpg"
        doc = ingest_bytes("inv-08", jpg_path.name, jpg_path.read_bytes(), test_settings)
        assert doc.source_type == "image"
        assert doc.page_count == 1
        assert Path(doc.rendered_page_refs[0]).exists()

    def test_sanitize_filename_preserves_extension_for_japanese_names(self):
        assert sanitize_filename("請求書.pdf") == "invoice.pdf"
        assert sanitize_filename("御請求書_2026.JPG") == "2026.jpg"
        assert sanitize_filename("../../evil.pdf") == "evil.pdf"


class TestFinancialCalculationAndValidation:
    def test_mixed_tax_rates_floor_rounding_per_tax_code(self):
        # Mirrors invoice_03.pdf: 8% (67200 + 8640 = 75840 -> floor(6067.2) = 6067)
        # and 10% (36000 + 3500 = 39500 -> 3950)
        lines = [
            LineInput(0, "コーヒー豆", 24, "袋", 2800, 67200, "T08"),
            LineInput(1, "紙コップ", 30, "箱", 1200, 36000, "T10"),
            LineInput(2, "水", 48, "本", 180, 8640, "T08"),
            LineInput(3, "配送料", None, "式", None, 3500, "T10"),
        ]
        calc = calculate_totals(lines)
        assert calc.subtotal == 115340
        assert calc.tax_breakdown["T08"] == {"subtotal": 75840, "tax": 6067}
        assert calc.tax_breakdown["T10"] == {"subtotal": 39500, "tax": 3950}
        assert calc.tax_amount == 10017
        assert calc.total_amount == 125357

    def test_negative_discount_line_calculation(self):
        # Mirrors invoice_12.jpg: 450000 + 120000 - 30000 = 540000
        lines = [
            LineInput(0, "業務システム改修", None, "式", None, 450000, "T10"),
            LineInput(1, "追加ライセンス", 5, "本", 24000, 120000, "T10"),
            LineInput(2, "値引き", None, "式", None, -30000, "T10"),
        ]
        calc, issues = validate_invoice(
            partner_code="P-1005",
            supplier_match_status="exact_reg_no",
            partners=SAMPLE_PARTNERS,
            invoice_number="MIT-2026-014",
            issue_date="2026-02-10",
            issue_date_raw="2026年2月10日",
            due_date="2026-03-31",
            due_date_raw="2026年3月31日",
            currency="JPY",
            lines=lines,
            printed_subtotal=540000,
            printed_tax_amount=54000,
            printed_total_amount=594000,
            has_handwriting=False,
            has_bank_detail_alteration=False,
            handwritten_notes=[],
            overall_confidence=0.98,
            uncertain_fields=[],
            duplicate_matches=[],
        )
        assert calc.total_amount == 594000
        assert [i for i in issues if i.severity == "error"] == []
        assert any(i.code == "NEGATIVE_LINE_AMOUNT" for i in issues)

    def test_detects_one_yen_printed_total_discrepancy(self):
        # Mirrors invoice_09.pdf: 134,088 + floor(13,408.8)=13,408 = 147,496 != printed 147,497
        lines = [
            LineInput(0, "シャフト加工", 37, "個", 2733, 101121, "T10"),
            LineInput(1, "熱処理", 37, "個", 891, 32967, "T10"),
        ]
        calc, issues = validate_invoice(
            partner_code="P-1004",
            supplier_match_status="exact_reg_no",
            partners=SAMPLE_PARTNERS,
            invoice_number="OSK-26-0128",
            issue_date="2026-01-28",
            issue_date_raw="2026年1月28日",
            due_date="2026-02-20",
            due_date_raw="2026年2月20日",
            currency="JPY",
            lines=lines,
            printed_subtotal=134088,
            printed_tax_amount=13408,
            printed_total_amount=147497,
            has_handwriting=False,
            has_bank_detail_alteration=False,
            handwritten_notes=[],
            overall_confidence=0.97,
            uncertain_fields=[],
            duplicate_matches=[],
        )
        assert calc.total_amount == 147496
        codes = {i.code for i in issues if i.severity == "error"}
        assert "PRINTED_TOTAL_MISMATCH" in codes

    def test_detects_missing_required_fields_and_invalid_dates(self):
        lines = [LineInput(0, "品目", 2, None, 500, 1200, None)]
        _, issues = validate_invoice(
            partner_code=None,
            supplier_match_status="no_match",
            partners=SAMPLE_PARTNERS,
            invoice_number=None,
            issue_date="2026-02-20",
            issue_date_raw="2026-02-20",
            due_date="2026-02-10",
            due_date_raw="2026-02-10",
            currency="USD",
            lines=lines,
            printed_subtotal=1200,
            printed_tax_amount=120,
            printed_total_amount=1320,
            has_handwriting=True,
            has_bank_detail_alteration=True,
            handwritten_notes=["至急", "振込先変更"],
            overall_confidence=0.70,
            uncertain_fields=["unit"],
            duplicate_matches=[],
        )
        error_codes = {i.code for i in issues if i.severity == "error"}
        warning_codes = {i.code for i in issues if i.severity == "warning"}
        assert {
            "PARTNER_UNMATCHED",
            "MISSING_INVOICE_NUMBER",
            "DUE_DATE_BEFORE_ISSUE_DATE",
            "UNSUPPORTED_CURRENCY",
            "MISSING_LINE_UNIT",
            "UNKNOWN_TAX_CODE",
            "LINE_ARITHMETIC_MISMATCH",
        }.issubset(error_codes)
        assert {"BANK_DETAIL_ALTERATION", "HANDWRITING_DETECTED", "LOW_OVERALL_CONFIDENCE"}.issubset(
            warning_codes
        )
