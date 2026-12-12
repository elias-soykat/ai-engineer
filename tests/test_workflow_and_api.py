"""End-to-end API, human edit/audit, duplicate, accounting error, and timeout recovery tests."""

import httpx
import respx

from backend.schemas import ExtractedInvoice, ExtractedLineItem
from tests.conftest import FakeExtractor, SAMPLE_PARTNERS


def _mock_accounting_base(respx_mock, registered: list[dict] | None = None):
    partners_json = [p.model_dump() for p in SAMPLE_PARTNERS]
    respx_mock.get("http://accounting.test/health").mock(
        return_value=httpx.Response(
            200, json={"success": True, "data": {"status": "ok", "registered_invoices": len(registered or [])}, "error": None}
        )
    )
    respx_mock.get("http://accounting.test/partners").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"partners": partners_json}, "error": None})
    )
    respx_mock.get("http://accounting.test/tax-codes").mock(
        return_value=httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "tax_codes": [
                        {"tax_code": "T10", "rate": 0.10, "label": "Consumption tax 10%"},
                        {"tax_code": "T08", "rate": 0.08, "label": "Consumption tax 8%"},
                    ]
                },
                "error": None,
            },
        )
    )
    respx_mock.get("http://accounting.test/invoices").mock(
        return_value=httpx.Response(
            200, json={"success": True, "data": {"invoices": registered or []}, "error": None}
        )
    )


def _sample_extracted_invoice(
    *,
    supplier_name="株式会社山田製作所",
    reg_no="T1010001000101",
    invoice_number="YM-2026-0107",
    issue_date_raw="2026年1月7日",
    due_date_raw="2026年2月28日",
    unit="個",
    printed_total=165000,
) -> ExtractedInvoice:
    return ExtractedInvoice(
        supplier_name=supplier_name,
        supplier_registration_no=reg_no,
        invoice_number=invoice_number,
        issue_date_raw=issue_date_raw,
        issue_date_iso="2026-01-07",
        due_date_raw=due_date_raw,
        due_date_iso="2026-02-28",
        currency="JPY",
        default_tax_rate_percent=10,
        lines=[
            ExtractedLineItem(
                description="精密部品A-100",
                quantity=120,
                unit=unit,
                unit_price=1250,
                amount=150000,
                tax_rate_percent=10,
                raw_tax_rate_text="10%",
                confidence=0.99,
            )
        ],
        printed_subtotal=150000,
        printed_tax_amount=15000,
        printed_total_amount=printed_total,
        bank_details_raw="架空銀行 丸の内支店 普通 1234567",
        has_handwriting=False,
        handwritten_notes=[],
        has_bank_detail_alteration=False,
        uncertain_fields=[],
        overall_confidence=0.99,
    )


class TestWorkflowAndAccountingIntegration:
    def test_requires_human_approval_before_registration(self, api_client_factory):
        extractor = FakeExtractor(lambda *_: _sample_extracted_invoice())
        client = api_client_factory(extractor)

        with respx.mock:
            _mock_accounting_base(respx)
            res = client.post(
                "/api/invoices/upload",
                files=[("files", ("inv1.png", _tiny_png_bytes(), "image/png"))],
            )
            assert res.status_code == 201
            inv = res.json()[0]
            assert inv["status"] == "ready_for_approval"

            # Direct register without approval must fail
            reg_res = client.post(f"/api/invoices/{inv['id']}/register")
            assert reg_res.status_code == 422

    def test_human_corrections_preserve_ai_snapshot_and_audit_trail(self, api_client_factory):
        # Simulate missing unit on extraction -> blocked -> human fills unit -> approved -> registered
        extractor = FakeExtractor(lambda *_: _sample_extracted_invoice(unit=None))
        client = api_client_factory(extractor)

        with respx.mock:
            _mock_accounting_base(respx)
            respx.post("http://accounting.test/invoices").mock(
                return_value=httpx.Response(
                    201,
                    json={
                        "success": True,
                        "data": {"accounting_id": "ACC-0001", "partner_code": "P-1001", "invoice_number": "YM-2026-0107"},
                        "error": None,
                    },
                )
            )
            up = client.post(
                "/api/invoices/upload",
                files=[("files", ("missing_unit.png", _tiny_png_bytes(), "image/png"))],
            )
            assert up.status_code == 201
            inv = up.json()[0]
            assert inv["status"] == "needs_review"
            assert any(i["code"] == "MISSING_LINE_UNIT" for i in inv["validation_issues"])

            # Cannot approve while unit is missing
            bad_app = client.post(f"/api/invoices/{inv['id']}/approve", json={"actor": "tanaka"})
            assert bad_app.status_code == 422

            # Human fixes unit
            patch = client.patch(
                f"/api/invoices/{inv['id']}",
                json={
                    "actor": "tanaka",
                    "lines": [
                        {
                            "description": "精密部品A-100",
                            "quantity": 120,
                            "unit": "個",
                            "unit_price": 1250,
                            "amount": 150000,
                            "tax_code": "T10",
                        }
                    ],
                },
            )
            assert patch.status_code == 200
            edited = patch.json()
            assert edited["status"] == "ready_for_approval"
            # Original AI line snapshot preserved with unit=None
            assert edited["lines"][0]["ai_snapshot_json"]["unit"] is None
            assert any(e["event_type"] == "human_edited" for e in edited["audit_events"])

            # Approve and register
            reg = client.post(
                f"/api/invoices/{inv['id']}/approve-and-register",
                json={"actor": "tanaka", "review_note": "Verified unit"},
            )
            assert reg.status_code == 200
            done = reg.json()
            assert done["status"] == "registered"
            assert done["accounting_id"] == "ACC-0001"

    def test_duplicate_detection_across_uploads_and_remote_ledger(self, api_client_factory):
        extractor = FakeExtractor(lambda *_: _sample_extracted_invoice(invoice_number="DUP-001"))
        client = api_client_factory(extractor)

        with respx.mock:
            _mock_accounting_base(respx)
            r1 = client.post(
                "/api/invoices/upload",
                files=[("files", ("first.png", _tiny_png_bytes((255, 255, 255)), "image/png"))],
            )
            assert r1.status_code == 201

            # Second file with different bytes/hash but same supplier + invoice_number
            r2 = client.post(
                "/api/invoices/upload",
                files=[("files", ("second.png", _tiny_png_bytes((250, 250, 250)), "image/png"))],
            )
            assert r2.status_code == 201
            dup = r2.json()[0]
            assert dup["is_duplicate_local"] is True
            assert any(i["code"] == "DUPLICATE_INVOICE_DETECTED" for i in dup["validation_issues"])

    def test_accounting_api_error_handling_and_timeout_reconciliation(self, api_client_factory):
        extractor = FakeExtractor(lambda *_: _sample_extracted_invoice(invoice_number="TMO-99"))
        client = api_client_factory(extractor)

        with respx.mock:
            _mock_accounting_base(respx, registered=[])
            up = client.post(
                "/api/invoices/upload",
                files=[("files", ("timeout.png", _tiny_png_bytes(), "image/png"))],
            )
            inv_id = up.json()[0]["id"]
            client.post(f"/api/invoices/{inv_id}/approve", json={"actor": "tanaka"})

            # Simulate read timeout on POST /invoices
            respx.post("http://accounting.test/invoices").mock(
                side_effect=httpx.ReadTimeout("timed out")
            )
            reg_tmo = client.post(f"/api/invoices/{inv_id}/register")
            assert reg_tmo.status_code == 200
            uncertain = reg_tmo.json()
            assert uncertain["status"] == "registration_uncertain"

            # Blind retry must be blocked!
            retry_blocked = client.post(f"/api/invoices/{inv_id}/register")
            assert retry_blocked.status_code == 409

            # Reconcile finds that server actually created ACC-0042 before timeout
            respx.get("http://accounting.test/invoices").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "success": True,
                        "data": {
                            "invoices": [
                                {
                                    "accounting_id": "ACC-0042",
                                    "partner_code": "P-1001",
                                    "invoice_number": "TMO-99",
                                }
                            ]
                        },
                        "error": None,
                    },
                )
            )
            rec = client.post(f"/api/invoices/{inv_id}/reconcile")
            assert rec.status_code == 200
            reconciled = rec.json()
            assert reconciled["status"] == "registered"
            assert reconciled["accounting_id"] == "ACC-0042"

    def test_accounting_api_422_rejection_transitions_to_registration_failed(self, api_client_factory):
        extractor = FakeExtractor(lambda *_: _sample_extracted_invoice(invoice_number="ERR-422"))
        client = api_client_factory(extractor)

        with respx.mock:
            _mock_accounting_base(respx)
            respx.post("http://accounting.test/invoices").mock(
                return_value=httpx.Response(
                    422,
                    json={
                        "success": False,
                        "data": None,
                        "error": {"code": "AMOUNT_MISMATCH", "message": "Mismatch", "details": {}},
                    },
                )
            )
            up = client.post(
                "/api/invoices/upload",
                files=[("files", ("err422.png", _tiny_png_bytes(), "image/png"))],
            )
            inv_id = up.json()[0]["id"]
            res = client.post(f"/api/invoices/{inv_id}/approve-and-register", json={"actor": "tanaka"})
            assert res.status_code == 200
            data = res.json()
            assert data["status"] == "registration_failed"
            assert data["registration_attempts"][0]["http_status"] == 422

    def test_ai_extraction_failure_handled_gracefully(self, api_client_factory):
        extractor = FakeExtractor()
        extractor.should_fail = "Malformed structured output"
        client = api_client_factory(extractor)

        with respx.mock:
            _mock_accounting_base(respx)
            res = client.post(
                "/api/invoices/upload",
                files=[("files", ("bad_ai.png", _tiny_png_bytes(), "image/png"))],
            )
            assert res.status_code == 201
            inv = res.json()[0]
            assert inv["status"] == "failed"
            assert "Malformed structured output" in inv["extraction_error"]


def _tiny_png_bytes(color: tuple[int, int, int] = (245, 245, 245)) -> bytes:
    from io import BytesIO
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, format="PNG")
    return buf.getvalue()
