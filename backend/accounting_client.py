"""HTTPX client for communicating with the unmodified accounting system API."""

from typing import Any
import httpx

from backend.config import Settings
from backend.schemas import PartnerInfo, TaxCodeInfo


class AccountingError(Exception):
    """Base accounting API client error."""


class AccountingTimeoutError(AccountingError):
    """Raised on read/write/connect timeout where server outcome may be uncertain."""


class AccountingConnectionError(AccountingError):
    """Raised when the accounting API is unreachable."""


class AccountingAPIError(AccountingError):
    """Raised when the accounting API returns a structured 4xx/5xx error envelope."""

    def __init__(
        self,
        http_status: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        raw_body: dict[str, Any] | None = None,
    ):
        super().__init__(f"[{http_status} {code}] {message}")
        self.http_status = http_status
        self.code = code
        self.message = message
        self.details = details
        self.raw_body = raw_body


class AccountingClient:
    """Thin typed HTTPX wrapper around the accounting system API."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.settings = settings
        self._injected_client = client

    def _make_client(self) -> httpx.Client:
        if self._injected_client is not None:
            return self._injected_client
        return httpx.Client(
            base_url=self.settings.accounting_api_url.rstrip("/"),
            headers={"X-API-Key": self.settings.accounting_api_key},
            timeout=self.settings.accounting_api_timeout_seconds,
        )

    def _request(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> dict[str, Any]:
        close_after = self._injected_client is None
        client = self._make_client()
        try:
            response = client.request(method, path, json=json_body)
        except httpx.TimeoutException as exc:
            raise AccountingTimeoutError(f"Request {method} {path} timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise AccountingConnectionError(f"Failed to reach accounting API at {path}: {exc}") from exc
        finally:
            if close_after:
                client.close()

        try:
            body = response.json()
        except ValueError as exc:
            raise AccountingAPIError(
                http_status=response.status_code,
                code="INVALID_JSON",
                message=f"Accounting API returned non-JSON response ({response.status_code}).",
            ) from exc

        if response.status_code >= 400 or not body.get("success", False):
            err = body.get("error") or {}
            raise AccountingAPIError(
                http_status=response.status_code,
                code=err.get("code", "API_ERROR"),
                message=err.get("message", f"Accounting API error ({response.status_code})"),
                details=err.get("details"),
                raw_body=body,
            )

        return body.get("data") or {}

    def health(self) -> dict[str, Any]:
        """Call GET /health."""
        return self._request("GET", "/health")

    def list_partners(self) -> list[PartnerInfo]:
        """Fetch partner master list from GET /partners."""
        data = self._request("GET", "/partners")
        return [PartnerInfo.model_validate(item) for item in data.get("partners", [])]

    def list_tax_codes(self) -> list[TaxCodeInfo]:
        """Fetch tax code list from GET /tax-codes."""
        data = self._request("GET", "/tax-codes")
        return [TaxCodeInfo.model_validate(item) for item in data.get("tax_codes", [])]

    def list_registered_invoices(self) -> list[dict[str, Any]]:
        """Fetch registered invoices from GET /invoices."""
        data = self._request("GET", "/invoices")
        return list(data.get("invoices", []))

    def register_invoice(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Register an approved invoice via POST /invoices."""
        return self._request("POST", "/invoices", json_body=payload)

    def find_registered_invoice(self, partner_code: str, invoice_number: str) -> dict[str, Any] | None:
        """Look up an invoice on the accounting API by (partner_code, invoice_number)."""
        invoices = self.list_registered_invoices()
        for record in invoices:
            if (
                record.get("partner_code") == partner_code
                and record.get("invoice_number") == invoice_number
            ):
                return record
        return None
