"""Tests for AccountingClient error handling across all accounting_api.py error codes."""

import httpx
import pytest
import respx

from backend.accounting_client import (
    AccountingAPIError,
    AccountingClient,
    AccountingConnectionError,
    AccountingTimeoutError,
)
from backend.config import Settings


@pytest.fixture
def accounting_client():
    settings = Settings(
        accounting_api_url="http://accounting.test",
        accounting_api_key="demo-key-1234",
        accounting_api_timeout_seconds=2.0,
    )
    return AccountingClient(settings)


@pytest.mark.parametrize(
    ("status", "code", "message"),
    [
        (401, "UNAUTHORIZED", "Missing or invalid X-API-Key header"),
        (400, "PARTNER_NOT_FOUND", "Unknown partner code: P-9999"),
        (400, "UNKNOWN_TAX_CODE", "Unknown tax code(s): T05"),
        (400, "DUE_DATE_BEFORE_ISSUE_DATE", "due_date is earlier than issue_date"),
        (409, "DUPLICATE_INVOICE", "This invoice number is already registered for this partner"),
        (422, "AMOUNT_MISMATCH", "total_amount does not match the amount recalculated from the lines"),
    ],
)
def test_accounting_client_raises_structured_api_error(
    accounting_client: AccountingClient, status: int, code: str, message: str
):
    with respx.mock:
        respx.post("http://accounting.test/invoices").mock(
            return_value=httpx.Response(
                status,
                json={
                    "success": False,
                    "data": None,
                    "error": {"code": code, "message": message, "details": {}},
                },
            )
        )
        with pytest.raises(AccountingAPIError) as exc_info:
            accounting_client.register_invoice({"partner_code": "P-1001"})

    assert exc_info.value.http_status == status
    assert exc_info.value.code == code
    assert message in exc_info.value.message


def test_accounting_client_raises_timeout_and_connection_errors(accounting_client: AccountingClient):
    with respx.mock:
        respx.post("http://accounting.test/invoices").mock(side_effect=httpx.ReadTimeout("timeout"))
        with pytest.raises(AccountingTimeoutError):
            accounting_client.register_invoice({"partner_code": "P-1001"})

    with respx.mock:
        respx.get("http://accounting.test/health").mock(
            side_effect=httpx.ConnectError("connection refused")
        )
        with pytest.raises(AccountingConnectionError):
            accounting_client.health()
