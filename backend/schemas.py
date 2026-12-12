"""Pydantic v2 schemas for AI structured extraction and REST API payloads."""

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


# --- AI Structured Output Schemas (OpenAI Responses API) ---


class ExtractedLineItem(BaseModel):
    """Structured line item extracted from an invoice without inventing missing fields."""

    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(
        default=None,
        description="Line item description (品名・摘要) exactly as printed, or null if unreadable.",
    )
    quantity: int | None = Field(
        default=None,
        description="Integer quantity (数量), or null if blank/lump-sum.",
    )
    unit: str | None = Field(
        default=None,
        description="Unit string (単位, e.g. 個, 式, 箱, セット, 時間), or null if NOT printed on the invoice.",
    )
    unit_price: int | None = Field(
        default=None,
        description="Integer unit price (単価) in JPY, or null if blank/lump-sum.",
    )
    amount: int | None = Field(
        default=None,
        description=(
            "Integer line amount (金額) in JPY. Use negative integer for discounts/credits "
            "(e.g. △30,000 or ▲30,000 or -30,000 -> -30000)."
        ),
    )
    tax_rate_percent: int | None = Field(
        default=None,
        description=(
            "Tax rate percentage explicitly printed for this line (e.g. 10 or 8), "
            "or null if not printed per line."
        ),
    )
    raw_tax_rate_text: str | None = Field(
        default=None,
        description="Raw tax rate text printed on the line (e.g. '8%', '10%', '※'), or null.",
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Model confidence (0.0-1.0) in the accuracy of this line item extraction.",
    )


class ExtractedInvoice(BaseModel):
    """Structured invoice payload extracted by AI before deterministic validation."""

    model_config = ConfigDict(extra="forbid")

    supplier_name: str | None = Field(
        default=None,
        description="Issuing supplier company name (e.g. 株式会社山田製作所), NOT the recipient (御中).",
    )
    supplier_registration_no: str | None = Field(
        default=None,
        description="Qualified invoice issuer registration number (登録番号, e.g. T1010001000101), or null.",
    )
    supplier_address: str | None = Field(default=None, description="Supplier address if printed.")
    supplier_phone: str | None = Field(default=None, description="Supplier phone number if printed.")
    invoice_number: str | None = Field(
        default=None,
        description="Invoice number (請求書番号) verbatim, or null if absent.",
    )
    issue_date_raw: str | None = Field(
        default=None,
        description="Issue date (発行日) verbatim as printed (e.g. '令和8年2月5日', '2026/01/18').",
    )
    issue_date_iso: str | None = Field(
        default=None,
        description="Issue date converted to YYYY-MM-DD if clearly determinable, else null.",
    )
    due_date_raw: str | None = Field(
        default=None,
        description="Payment due date (お支払期日) verbatim as printed, or null.",
    )
    due_date_iso: str | None = Field(
        default=None,
        description="Due date converted to YYYY-MM-DD if clearly determinable, else null.",
    )
    currency: str | None = Field(default="JPY", description="Currency code (e.g. JPY).")
    default_tax_rate_percent: int | None = Field(
        default=None,
        description="Overall consumption tax rate percentage if invoice uses a single rate (e.g. 10 or 8).",
    )
    lines: list[ExtractedLineItem] = Field(
        default_factory=list,
        description="All invoice line items across all pages in exact printed order.",
    )
    printed_subtotal: int | None = Field(
        default=None,
        description="Subtotal (小計) printed on the invoice as integer JPY, or null.",
    )
    printed_tax_amounts: list[int] = Field(
        default_factory=list,
        description=(
            "Each consumption tax amount (消費税) printed on the invoice summary rows verbatim as integers "
            "(e.g. [30400] for single rate, or [680, 8256] when 10% and 8% tax lines are printed separately). "
            "Do NOT mentally add them — list each printed tax row individually."
        ),
    )
    printed_tax_amount: int | None = Field(
        default=None,
        description="Total consumption tax printed if a single combined tax total is explicitly printed, else null.",
    )
    printed_total_amount: int | None = Field(
        default=None,
        description="Total billed amount (合計 / 御請求金額) printed on the invoice as integer JPY, or null.",
    )
    bank_details_raw: str | None = Field(
        default=None,
        description="Bank transfer details (お振込先) verbatim, including any handwritten edits.",
    )
    has_handwriting: bool = Field(
        default=False,
        description="True if any handwritten notes, stamps, strikethroughs, or manual edits appear.",
    )
    handwritten_notes: list[str] = Field(
        default_factory=list,
        description="Verbatim transcriptions/descriptions of handwritten annotations or stamps.",
    )
    has_bank_detail_alteration: bool = Field(
        default=False,
        description="True if bank account or transfer details appear crossed out, overwritten, or altered by hand.",
    )
    uncertain_fields: list[str] = Field(
        default_factory=list,
        description="Field names where OCR/reading was ambiguous, faded, partially obscured, or uncertain.",
    )
    overall_confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Overall extraction confidence (0.0-1.0).",
    )
    extraction_notes: str | None = Field(
        default=None,
        description="Short notes on layout quirks, multi-page continuation, or unreadable sections.",
    )


# --- Validation, Matching & API Schemas ---


class ValidationIssue(BaseModel):
    """Single deterministic validation error or warning."""

    code: str
    severity: Literal["error", "warning"]
    field: str | None = None
    message: str
    details: dict[str, Any] | None = None


class SupplierCandidate(BaseModel):
    """Candidate partner from the accounting API master."""

    partner_code: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    registration_no: str | None = None
    score: float
    match_method: str


class DuplicateMatch(BaseModel):
    """Detected local or remote duplicate invoice reference."""

    source: Literal["local", "accounting_api"]
    match_type: Literal["file_sha256", "partner_and_invoice_number", "invoice_number_only"]
    matched_invoice_id: str | None = None
    matched_filename: str | None = None
    matched_accounting_id: str | None = None
    partner_code: str | None = None
    invoice_number: str | None = None
    status: str | None = None
    blocks_registration: bool = True


class InvoiceLineDTO(BaseModel):
    """Line item returned to / edited from the frontend."""

    id: int | None = None
    line_index: int
    description: str | None = None
    quantity: int | None = None
    unit: str | None = None
    unit_price: int | None = None
    amount: int | None = None
    tax_code: str | None = None
    raw_tax_rate_text: str | None = None
    confidence: float | None = None
    ai_snapshot_json: dict[str, Any] | None = None


class AuditEventDTO(BaseModel):
    """Audit trail entry DTO."""

    id: int
    event_type: str
    actor: str
    summary: str
    details_json: dict[str, Any] | None = None
    created_at: datetime


class RegistrationAttemptDTO(BaseModel):
    """Accounting API registration attempt DTO."""

    id: str
    partner_code: str
    invoice_number: str
    status: str
    http_status: int | None = None
    response_json: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class InvoiceSummaryDTO(BaseModel):
    """Compact invoice summary for queue list and dashboard."""

    id: str
    source_filename: str
    source_type: str
    status: str
    supplier_name_extracted: str | None = None
    partner_code: str | None = None
    partner_name: str | None = None
    supplier_match_status: str
    supplier_match_score: float | None = None
    invoice_number: str | None = None
    issue_date: str | None = None
    due_date: str | None = None
    computed_total_amount: int | None = None
    printed_total_amount: int | None = None
    error_count: int = 0
    warning_count: int = 0
    is_duplicate: bool = False
    has_handwriting: bool = False
    has_bank_detail_alteration: bool = False
    overall_confidence: float | None = None
    accounting_id: str | None = None
    ai_estimated_cost_usd: float | None = None
    created_at: datetime
    updated_at: datetime


class InvoiceDetailDTO(BaseModel):
    """Full invoice detail including lines, validation issues, AI snapshot, and audit history."""

    id: str
    source_filename: str
    source_type: str
    file_sha256: str
    page_count: int
    rendered_page_urls: list[str]
    original_file_url: str
    extracted_text: str | None = None
    status: str

    ai_raw_json: dict[str, Any] | None = None
    ai_model: str | None = None
    ai_input_tokens: int | None = None
    ai_output_tokens: int | None = None
    ai_estimated_cost_usd: float | None = None
    ai_processing_ms: int | None = None
    extraction_error: str | None = None

    supplier_name_extracted: str | None = None
    supplier_registration_no: str | None = None
    partner_code: str | None = None
    partner_name: str | None = None
    supplier_match_status: str
    supplier_match_score: float | None = None
    supplier_match_candidates: list[dict[str, Any]] = Field(default_factory=list)

    invoice_number: str | None = None
    issue_date_raw: str | None = None
    issue_date: str | None = None
    due_date_raw: str | None = None
    due_date: str | None = None
    currency: str = "JPY"

    bank_details_raw: str | None = None
    handwritten_notes: list[str] = Field(default_factory=list)
    has_handwriting: bool = False
    has_bank_detail_alteration: bool = False

    printed_subtotal: int | None = None
    printed_tax_amount: int | None = None
    printed_total_amount: int | None = None
    computed_subtotal: int | None = None
    computed_tax_amount: int | None = None
    computed_total_amount: int | None = None
    tax_breakdown_json: dict[str, Any] | None = None

    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    is_duplicate_local: bool = False
    is_duplicate_remote: bool = False
    duplicate_matches: list[DuplicateMatch] = Field(default_factory=list)
    overall_confidence: float | None = None

    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None

    accounting_id: str | None = None
    accounting_response_json: dict[str, Any] | None = None
    registered_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    lines: list[InvoiceLineDTO] = Field(default_factory=list)
    audit_events: list[AuditEventDTO] = Field(default_factory=list)
    registration_attempts: list[RegistrationAttemptDTO] = Field(default_factory=list)


class InvoiceLineUpdate(BaseModel):
    """Editable line item payload."""

    description: str | None = None
    quantity: int | None = None
    unit: str | None = None
    unit_price: int | None = None
    amount: int | None = None
    tax_code: str | None = None


class InvoiceUpdateRequest(BaseModel):
    """Human edits to an extracted invoice."""

    partner_code: str | None = None
    invoice_number: str | None = None
    issue_date: str | None = None
    due_date: str | None = None
    currency: str | None = None
    bank_details_raw: str | None = None
    lines: list[InvoiceLineUpdate] | None = None
    actor: str = "accounting-staff"
    review_note: str | None = None


class ApprovalRequest(BaseModel):
    """Approve (and optionally register) request payload."""

    actor: str = "accounting-staff"
    review_note: str | None = None
    acknowledge_warnings: bool = True


class RejectRequest(BaseModel):
    """Reject invoice request payload."""

    actor: str = "accounting-staff"
    reason: str = Field(min_length=1)


class PartnerInfo(BaseModel):
    """Partner master entry from accounting API."""

    partner_code: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    registration_no: str | None = None


class TaxCodeInfo(BaseModel):
    """Tax code entry from accounting API."""

    tax_code: str
    rate: float
    label: str
