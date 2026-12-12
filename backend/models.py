"""SQLAlchemy 2.0 ORM models for invoices, line items, audit history, and registration attempts."""

from datetime import datetime, timezone
import uuid
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class InvoiceRecord(Base):
    """Persistent invoice intake record preserving AI snapshot, human edits, and registration state."""

    __tablename__ = "invoices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    stored_file_path: Mapped[str] = mapped_column(Text, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    rendered_page_paths: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded", index=True)

    # Immutable AI extraction snapshot & telemetry
    ai_raw_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ai_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_processing_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extraction_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Working fields (normalized from AI + human-editable)
    supplier_name_extracted: Mapped[str | None] = mapped_column(String(255), nullable=True)
    supplier_registration_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    partner_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    partner_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    supplier_match_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unmatched")
    supplier_match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    supplier_match_candidates: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)

    invoice_number: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    issue_date_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    issue_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    due_date_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    due_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    currency: Mapped[str] = mapped_column(String(16), nullable=False, default="JPY")

    bank_details_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    handwritten_notes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    has_handwriting: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_bank_detail_alteration: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Printed totals from invoice vs independent deterministic Python calculation
    printed_subtotal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    printed_tax_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    printed_total_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)

    computed_subtotal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    computed_tax_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    computed_total_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tax_breakdown_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Validation & duplicates
    validation_issues_json: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    is_duplicate_local: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_duplicate_remote: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duplicate_matches_json: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    overall_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Human review & accounting registration
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    accounting_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    accounting_response_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    registered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    lines: Mapped[list["InvoiceLineRecord"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="InvoiceLineRecord.line_index",
    )
    audit_events: Mapped[list["AuditEventRecord"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="AuditEventRecord.created_at",
    )
    registration_attempts: Mapped[list["RegistrationAttemptRecord"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="RegistrationAttemptRecord.created_at",
    )


class InvoiceLineRecord(Base):
    """Line item belonging to an invoice, preserving original AI values alongside human edits."""

    __tablename__ = "invoice_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    line_index: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unit_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tax_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    raw_tax_rate_text: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_snapshot_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    invoice: Mapped["InvoiceRecord"] = relationship(back_populates="lines")


class AuditEventRecord(Base):
    """Append-only audit trail entry recording AI extraction, validation, human edits, and API calls."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    invoice: Mapped["InvoiceRecord"] = relationship(back_populates="audit_events")


class RegistrationAttemptRecord(Base):
    """Tracks every accounting API registration attempt for idempotency and timeout recovery."""

    __tablename__ = "registration_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    invoice_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    partner_code: Mapped[str] = mapped_column(String(64), nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    invoice: Mapped["InvoiceRecord"] = relationship(back_populates="registration_attempts")
