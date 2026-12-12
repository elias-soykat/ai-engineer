"""Comprehensive failure-scenario, security, concurrency, and validation edge-case tests."""

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import respx
from PIL import Image

from backend.ai_extractor import ExtractionError, OpenAIResponsesExtractor
from backend.config import Settings
from backend.schemas import ExtractedInvoice, ExtractedLineItem
from backend.storage import LocalDiskStorage
from tests.conftest import FakeExtractor, SAMPLE_PARTNERS
from tests.test_workflow_and_api import _mock_accounting_base, _sample_extracted_invoice


def _tiny_png_bytes(color: tuple[int, int, int] = (240, 240, 240)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, format="PNG")
    return buf.getvalue()


class TestUploadAndIngestionFailures:
    def test_rejects_unsupported_file_extension(self, api_client_factory):
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice()))
        with respx.mock:
            _mock_accounting_base(respx)
            res = client.post(
                "/api/invoices/upload",
                files=[("files", ("script.exe", b"MZ...", "application/octet-stream"))],
            )
        assert res.status_code == 400
        assert "Unsupported file type" in res.json()["detail"]

    def test_rejects_corrupted_pdf_and_corrupted_image_cleanly_with_400(
        self, api_client_factory, test_settings: Settings
    ):
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice()))
        with respx.mock:
            _mock_accounting_base(respx)
            bad_pdf = client.post(
                "/api/invoices/upload",
                files=[("files", ("broken.pdf", b"not-a-real-pdf-header", "application/pdf"))],
            )
            bad_jpg = client.post(
                "/api/invoices/upload",
                files=[("files", ("broken.jpg", b"not-a-real-jpg", "image/jpeg"))],
            )
        assert bad_pdf.status_code == 400
        assert "Invalid or corrupted PDF" in bad_pdf.json()["detail"]
        assert bad_jpg.status_code == 400
        assert "Invalid or corrupted image" in bad_jpg.json()["detail"]
        # Ensure no orphaned files were persisted before validation failed
        assert list(test_settings.upload_dir.rglob("*")) == []

    def test_rejects_empty_file_and_oversized_file(self, api_client_factory, test_settings: Settings):
        test_settings.max_upload_bytes = 1024
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice()))
        with respx.mock:
            _mock_accounting_base(respx)
            empty_res = client.post(
                "/api/invoices/upload",
                files=[("files", ("empty.pdf", b"", "application/pdf"))],
            )
            big_res = client.post(
                "/api/invoices/upload",
                files=[("files", ("huge.png", b"x" * 2048, "image/png"))],
            )
        assert empty_res.status_code == 400
        assert "empty" in empty_res.json()["detail"].lower()
        assert big_res.status_code == 400
        assert "maximum allowed size" in big_res.json()["detail"].lower()

    def test_multiple_file_upload_in_single_request(self, api_client_factory):
        counter = {"n": 0}

        def _handler(_pages, _text):
            counter["n"] += 1
            return _sample_extracted_invoice(invoice_number=f"MULTI-{counter['n']}")

        client = api_client_factory(FakeExtractor(_handler))
        with respx.mock:
            _mock_accounting_base(respx)
            res = client.post(
                "/api/invoices/upload",
                files=[
                    ("files", ("a.png", _tiny_png_bytes((255, 255, 255)), "image/png")),
                    ("files", ("b.png", _tiny_png_bytes((200, 200, 200)), "image/png")),
                ],
            )
        assert res.status_code == 201
        items = res.json()
        assert len(items) == 2
        assert {i["invoice_number"] for i in items} == {"MULTI-1", "MULTI-2"}


class TestExtractorFailures:
    def test_extractor_handles_openai_timeout_and_malformed_response(self, tmp_path: Path):
        img = tmp_path / "p1.png"
        img.write_bytes(_tiny_png_bytes())
        settings = Settings(openai_api_key="sk-test", openai_model="gpt-4.1-mini")

        class _TimeoutResponses:
            def parse(self, **_kwargs):
                raise TimeoutError("OpenAI request timed out")

        timeout_client = SimpleNamespace(responses=_TimeoutResponses())
        extractor = OpenAIResponsesExtractor(settings, client=timeout_client)
        with pytest.raises(ExtractionError, match="timed out"):
            extractor.extract([img])

        class _MalformedResponses:
            def parse(self, **_kwargs):
                return SimpleNamespace(output_parsed=None, output_text="{bad json", output=[])

        malformed_client = SimpleNamespace(responses=_MalformedResponses())
        extractor2 = OpenAIResponsesExtractor(settings, client=malformed_client)
        with pytest.raises(ExtractionError, match="malformed or refused"):
            extractor2.extract([img])


class TestAccountingAndDatabaseFailures:
    def test_accounting_api_unavailable_adds_warning_and_blocks_registration(self, api_client_factory):
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice()))
        with respx.mock:
            respx.get("http://accounting.test/partners").mock(side_effect=httpx.ConnectError("down"))
            respx.get("http://accounting.test/tax-codes").mock(side_effect=httpx.ConnectError("down"))
            respx.get("http://accounting.test/invoices").mock(side_effect=httpx.ConnectError("down"))

            up = client.post(
                "/api/invoices/upload",
                files=[("files", ("offline.png", _tiny_png_bytes(), "image/png"))],
            )
            assert up.status_code == 201
            inv = up.json()[0]
            assert inv["status"] == "needs_review"
            codes = {i["code"] for i in inv["validation_issues"]}
            assert "ACCOUNTING_API_UNREACHABLE" in codes
            assert "PARTNER_UNMATCHED" in codes

            # Cannot approve without a matched partner
            assert client.post(f"/api/invoices/{inv['id']}/approve", json={"actor": "tanaka"}).status_code == 422

        # Now upload while online, approve, then accounting API goes offline before register
        with respx.mock:
            _mock_accounting_base(respx)
            up2 = client.post(
                "/api/invoices/upload",
                files=[("files", ("online_then_down.png", _tiny_png_bytes((210, 210, 210)), "image/png"))],
            ).json()[0]
            app_res = client.post(f"/api/invoices/{up2['id']}/approve", json={"actor": "tanaka"})
            assert app_res.status_code == 200

        with respx.mock:
            respx.get("http://accounting.test/partners").mock(side_effect=httpx.ConnectError("down"))
            respx.get("http://accounting.test/tax-codes").mock(side_effect=httpx.ConnectError("down"))
            respx.get("http://accounting.test/invoices").mock(side_effect=httpx.ConnectError("down"))
            respx.post("http://accounting.test/invoices").mock(side_effect=httpx.ConnectError("down"))
            reg_res = client.post(f"/api/invoices/{up2['id']}/register")
            assert reg_res.status_code == 200
            assert reg_res.json()["status"] == "registration_failed"

    def test_timeout_reconciliation_not_found_allows_retry(self, api_client_factory):
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice(invoice_number="TMO-NOTFOUND")))
        with respx.mock:
            _mock_accounting_base(respx, registered=[])
            up = client.post(
                "/api/invoices/upload",
                files=[("files", ("tmo2.png", _tiny_png_bytes(), "image/png"))],
            )
            inv_id = up.json()[0]["id"]
            client.post(f"/api/invoices/{inv_id}/approve", json={"actor": "tanaka"})

            respx.post("http://accounting.test/invoices").mock(side_effect=httpx.ReadTimeout("timeout"))
            tmo = client.post(f"/api/invoices/{inv_id}/register")
            assert tmo.json()["status"] == "registration_uncertain"

            # Deleting an uncertain invoice must be blocked!
            del_res = client.delete(f"/api/invoices/{inv_id}")
            assert del_res.status_code == 409

            # Reconcile finds nothing on server -> back to approved so user can safely retry
            rec = client.post(f"/api/invoices/{inv_id}/reconcile")
            assert rec.status_code == 200
            assert rec.json()["status"] == "approved"

    def test_concurrent_or_duplicate_register_does_not_clobber_registered_status(self, api_client_factory):
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice(invoice_number="CONC-01")))
        with respx.mock:
            _mock_accounting_base(respx)
            respx.post("http://accounting.test/invoices").mock(
                return_value=httpx.Response(
                    201,
                    json={
                        "success": True,
                        "data": {"accounting_id": "ACC-0001", "partner_code": "P-1001", "invoice_number": "CONC-01"},
                        "error": None,
                    },
                )
            )
            up = client.post(
                "/api/invoices/upload",
                files=[("files", ("conc.png", _tiny_png_bytes(), "image/png"))],
            )
            inv_id = up.json()[0]["id"]
            client.post(f"/api/invoices/{inv_id}/approve", json={"actor": "tanaka"})

            first = client.post(f"/api/invoices/{inv_id}/register")
            assert first.status_code == 200
            assert first.json()["status"] == "registered"

            second = client.post(f"/api/invoices/{inv_id}/register")
            assert second.status_code == 409

    def test_database_failure_raises_error_cleanly(self, api_client_factory, db_session, monkeypatch):
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice()))

        def _broken_scalars(*_args, **_kwargs):
            raise RuntimeError("DB connection lost")

        monkeypatch.setattr(db_session, "scalars", _broken_scalars)
        with pytest.raises(RuntimeError, match="DB connection lost"):
            client.get("/api/invoices")


class TestHumanEditValidationAndDuplicateLifecycle:
    def test_clearing_issue_date_or_entering_invalid_values_blocks_approval(self, api_client_factory):
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice()))
        with respx.mock:
            _mock_accounting_base(respx)
            up = client.post(
                "/api/invoices/upload",
                files=[("files", ("edit_bad.png", _tiny_png_bytes(), "image/png"))],
            )
            inv_id = up.json()[0]["id"]

            # Clearing issue_date even when issue_date_raw exists must fail validation
            cleared = client.patch(f"/api/invoices/{inv_id}", json={"issue_date": ""})
            assert cleared.status_code == 200
            codes = {i["code"] for i in cleared.json()["validation_issues"]}
            assert "MISSING_ISSUE_DATE" in codes
            assert client.post(f"/api/invoices/{inv_id}/approve", json={"actor": "tanaka"}).status_code == 422

            # Invalid calendar date + line arithmetic mismatch + unknown partner
            bad_edit = client.patch(
                f"/api/invoices/{inv_id}",
                json={
                    "partner_code": "P-9999",
                    "issue_date": "2026-02-30",
                    "lines": [
                        {
                            "description": "Item",
                            "quantity": 2,
                            "unit": "個",
                            "unit_price": 1000,
                            "amount": 9999,
                            "tax_code": "T10",
                        }
                    ],
                },
            )
            assert bad_edit.status_code == 200
            bad_data = bad_edit.json()
            assert bad_data["partner_name"] is None
            bad_codes = {i["code"] for i in bad_data["validation_issues"]}
            assert {"PARTNER_NOT_FOUND", "INVALID_ISSUE_DATE", "LINE_ARITHMETIC_MISMATCH"}.issubset(bad_codes)

    def test_rejecting_primary_duplicate_revalidates_sibling_invoice(self, api_client_factory):
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice(invoice_number="SIB-01")))
        with respx.mock:
            _mock_accounting_base(respx)
            r1 = client.post(
                "/api/invoices/upload",
                files=[("files", ("s1.png", _tiny_png_bytes((255, 255, 255)), "image/png"))],
            ).json()[0]
            r2 = client.post(
                "/api/invoices/upload",
                files=[("files", ("s2.png", _tiny_png_bytes((220, 220, 220)), "image/png"))],
            ).json()[0]
            assert any(i["code"] == "DUPLICATE_INVOICE_DETECTED" for i in r2["validation_issues"])

            # Reject r1 -> r2 should automatically become ready_for_approval
            rej = client.post(f"/api/invoices/{r1['id']}/reject", json={"actor": "tanaka", "reason": "Bad scan"})
            assert rej.status_code == 200
            r2_after = client.get(f"/api/invoices/{r2['id']}").json()
            assert r2_after["is_duplicate_local"] is False
            assert r2_after["status"] == "ready_for_approval"

    def test_acknowledge_warnings_false_blocks_approval_for_bank_alteration(self, api_client_factory):
        def _altered(*_):
            inv = _sample_extracted_invoice(invoice_number="BANK-08")
            inv.has_handwriting = True
            inv.has_bank_detail_alteration = True
            inv.handwritten_notes = ["口座番号 5 に変更"]
            return inv

        client = api_client_factory(FakeExtractor(_altered))
        with respx.mock:
            _mock_accounting_base(respx)
            up = client.post(
                "/api/invoices/upload",
                files=[("files", ("inv08.png", _tiny_png_bytes(), "image/png"))],
            ).json()[0]
            assert up["status"] == "needs_review"

            blocked = client.post(
                f"/api/invoices/{up['id']}/approve",
                json={"actor": "tanaka", "acknowledge_warnings": False},
            )
            assert blocked.status_code == 422

            ok = client.post(
                f"/api/invoices/{up['id']}/approve",
                json={"actor": "tanaka", "acknowledge_warnings": True},
            )
            assert ok.status_code == 200
            assert ok.json()["status"] == "approved"

    def test_saving_review_note_with_unchanged_partner_preserves_match_status(self, api_client_factory):
        client = api_client_factory(FakeExtractor(lambda *_: _sample_extracted_invoice(invoice_number="KEEP-MATCH")))
        with respx.mock:
            _mock_accounting_base(respx)
            up = client.post(
                "/api/invoices/upload",
                files=[("files", ("keep.png", _tiny_png_bytes(), "image/png"))],
            ).json()[0]
            assert up["supplier_match_status"] == "exact_reg_no"

            patched = client.patch(
                f"/api/invoices/{up['id']}",
                json={"partner_code": "P-1001", "review_note": "Verified note"},
            )
            assert patched.status_code == 200
            assert patched.json()["supplier_match_status"] == "exact_reg_no"


def test_local_storage_blocks_path_traversal(test_settings: Settings):
    store = LocalDiskStorage(test_settings)
    with pytest.raises(ValueError, match="Unsafe storage key path"):
        store.put_bytes("../../outside.txt", b"evil")
