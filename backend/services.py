"""Core invoice intake orchestration, validation persistence, audit logging, and registration."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import unicodedata
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from backend.accounting_client import (
    AccountingAPIError,
    AccountingClient,
    AccountingError,
    AccountingTimeoutError,
)
from backend.ai_extractor import ExtractionError, InvoiceExtractor
from backend.config import Settings
from backend.date_utils import parse_japanese_date
from backend.ingestion import ingest_bytes
from backend.storage import StorageBackend, get_storage
from backend.models import (
    AuditEventRecord,
    InvoiceLineRecord,
    InvoiceRecord,
    RegistrationAttemptRecord,
)
from backend.schemas import (
    DuplicateMatch,
    ExtractedInvoice,
    InvoiceDetailDTO,
    InvoiceLineDTO,
    InvoiceSummaryDTO,
    InvoiceUpdateRequest,
    PartnerInfo,
    ValidationIssue,
)
from backend.supplier_matcher import match_supplier
from backend.validator import LineInput, map_tax_rate_to_code, validate_invoice


class BusinessRuleError(Exception):
    """Raised when an operation violates workflow or validation constraints."""

    def __init__(self, message: str, status_code: int = 422, details: Any = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def add_audit_event(
    db: Session,
    invoice_id: str,
    event_type: str,
    actor: str,
    summary: str,
    details: dict[str, Any] | None = None,
) -> AuditEventRecord:
    """Append an immutable audit trail event."""
    event = AuditEventRecord(
        invoice_id=invoice_id,
        event_type=event_type,
        actor=actor,
        summary=summary,
        details_json=details,
    )
    db.add(event)
    return event


def _load_partners_safe(accounting_client: AccountingClient) -> tuple[list[PartnerInfo], bool]:
    try:
        return accounting_client.list_partners(), True
    except AccountingError:
        return [], False


def _load_tax_rates_safe(accounting_client: AccountingClient) -> dict[str, float]:
    try:
        codes = accounting_client.list_tax_codes()
        if codes:
            return {c.tax_code: c.rate for c in codes}
    except AccountingError:
        pass
    return {"T10": 0.10, "T08": 0.08}


def _naive_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.min
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def _normalize_invoice_number(value: str | None) -> str:
    if not value:
        return ""
    return unicodedata.normalize("NFKC", value).strip().upper()


def detect_duplicates(
    db: Session,
    invoice: InvoiceRecord,
    accounting_client: AccountingClient,
) -> tuple[list[DuplicateMatch], bool, bool]:
    """Check local database and accounting API for duplicate documents or invoice numbers."""
    matches: list[DuplicateMatch] = []
    is_local = False
    is_remote = False

    others = db.scalars(
        select(InvoiceRecord).where(
            InvoiceRecord.id != invoice.id,
            InvoiceRecord.status != "rejected",
        )
    ).all()

    for other in others:
        other_is_primary_or_settled = (
            other.status in ("approved", "registered", "registration_uncertain")
            or (_naive_utc(other.created_at), other.id) < (_naive_utc(invoice.created_at), invoice.id)
        )
        inv_num_norm = _normalize_invoice_number(invoice.invoice_number)
        other_num_norm = _normalize_invoice_number(other.invoice_number)
        if other.file_sha256 == invoice.file_sha256:
            is_local = True
            matches.append(
                DuplicateMatch(
                    source="local",
                    match_type="file_sha256",
                    matched_invoice_id=other.id,
                    matched_filename=other.source_filename,
                    matched_accounting_id=other.accounting_id,
                    partner_code=other.partner_code,
                    invoice_number=other.invoice_number,
                    status=other.status,
                    blocks_registration=other_is_primary_or_settled,
                )
            )
        elif inv_num_norm and other_num_norm == inv_num_norm:
            if invoice.partner_code and other.partner_code == invoice.partner_code:
                is_local = True
                matches.append(
                    DuplicateMatch(
                        source="local",
                        match_type="partner_and_invoice_number",
                        matched_invoice_id=other.id,
                        matched_filename=other.source_filename,
                        matched_accounting_id=other.accounting_id,
                        partner_code=other.partner_code,
                        invoice_number=other.invoice_number,
                        status=other.status,
                        blocks_registration=other_is_primary_or_settled,
                    )
                )
            elif not invoice.partner_code or not other.partner_code:
                matches.append(
                    DuplicateMatch(
                        source="local",
                        match_type="invoice_number_only",
                        matched_invoice_id=other.id,
                        matched_filename=other.source_filename,
                        matched_accounting_id=other.accounting_id,
                        partner_code=other.partner_code,
                        invoice_number=other.invoice_number,
                        status=other.status,
                        blocks_registration=False,
                    )
                )

    if invoice.partner_code and invoice.invoice_number:
        try:
            remote_records = accounting_client.list_registered_invoices()
            for rec in remote_records:
                if (
                    rec.get("partner_code") == invoice.partner_code
                    and rec.get("invoice_number") == invoice.invoice_number
                ):
                    # Avoid flagging self if already registered
                    if invoice.accounting_id and rec.get("accounting_id") == invoice.accounting_id:
                        continue
                    is_remote = True
                    matches.append(
                        DuplicateMatch(
                            source="accounting_api",
                            match_type="partner_and_invoice_number",
                            matched_accounting_id=rec.get("accounting_id"),
                            partner_code=rec.get("partner_code"),
                            invoice_number=rec.get("invoice_number"),
                            status="registered",
                        )
                    )
        except AccountingError:
            pass

    return matches, is_local, is_remote


def revalidate_invoice(
    db: Session,
    invoice: InvoiceRecord,
    accounting_client: AccountingClient,
    *,
    partners: list[PartnerInfo] | None = None,
    tax_rates: dict[str, float] | None = None,
    accounting_reachable: bool | None = None,
    update_status: bool = True,
) -> list[ValidationIssue]:
    """Run deterministic financial calculation, duplicate check, and rule validation."""
    if partners is None:
        partners, loaded_reachable = _load_partners_safe(accounting_client)
        if accounting_reachable is None:
            accounting_reachable = loaded_reachable
    elif accounting_reachable is None:
        accounting_reachable = True

    if tax_rates is None:
        tax_rates = _load_tax_rates_safe(accounting_client)

    line_inputs = [
        LineInput(
            line_index=line.line_index,
            description=line.description,
            quantity=line.quantity,
            unit=line.unit,
            unit_price=line.unit_price,
            amount=line.amount,
            tax_code=line.tax_code,
            confidence=line.confidence,
        )
        for line in sorted(invoice.lines, key=lambda l: l.line_index)
    ]

    dups, is_local_dup, is_remote_dup = detect_duplicates(db, invoice, accounting_client)
    uncertain_fields = list((invoice.ai_raw_json or {}).get("uncertain_fields", []))

    calc, issues = validate_invoice(
        partner_code=invoice.partner_code,
        supplier_match_status=invoice.supplier_match_status,
        partners=partners,
        invoice_number=invoice.invoice_number,
        issue_date=invoice.issue_date,
        issue_date_raw=invoice.issue_date_raw,
        due_date=invoice.due_date,
        due_date_raw=invoice.due_date_raw,
        currency=invoice.currency,
        lines=line_inputs,
        printed_subtotal=invoice.printed_subtotal,
        printed_tax_amount=invoice.printed_tax_amount,
        printed_total_amount=invoice.printed_total_amount,
        has_handwriting=invoice.has_handwriting,
        has_bank_detail_alteration=invoice.has_bank_detail_alteration,
        handwritten_notes=invoice.handwritten_notes or [],
        overall_confidence=invoice.overall_confidence,
        uncertain_fields=uncertain_fields,
        duplicate_matches=dups,
        tax_rates=tax_rates,
    )

    if not accounting_reachable:
        issues.append(
            ValidationIssue(
                code="ACCOUNTING_API_UNREACHABLE",
                severity="warning",
                field=None,
                message="Accounting API could not be reached for live partner/duplicate lookup.",
            )
        )

    invoice.computed_subtotal = calc.subtotal
    invoice.computed_tax_amount = calc.tax_amount
    invoice.computed_total_amount = calc.total_amount
    invoice.tax_breakdown_json = calc.tax_breakdown
    invoice.validation_issues_json = [i.model_dump() for i in issues]
    invoice.is_duplicate_local = is_local_dup
    invoice.is_duplicate_remote = is_remote_dup
    invoice.duplicate_matches_json = [d.model_dump() for d in dups]

    if update_status and invoice.status not in (
        "approved",
        "registering",
        "registered",
        "rejected",
        "registration_uncertain",
        "failed",
    ):
        has_errors = any(i.severity == "error" for i in issues)
        has_warnings = any(i.severity == "warning" for i in issues)
        invoice.status = "needs_review" if (has_errors or has_warnings) else "ready_for_approval"

    return issues


def _apply_extraction_to_invoice(
    invoice: InvoiceRecord,
    extracted: ExtractedInvoice,
    partners: list[PartnerInfo],
) -> None:
    """Populate working invoice fields and line snapshots from AI output without fabricating missing data."""
    invoice.ai_raw_json = extracted.model_dump()
    invoice.supplier_name_extracted = extracted.supplier_name
    invoice.supplier_registration_no = extracted.supplier_registration_no
    invoice.invoice_number = extracted.invoice_number
    invoice.issue_date_raw = extracted.issue_date_raw
    invoice.due_date_raw = extracted.due_date_raw

    # Prefer deterministic Python date parsing on raw text; fall back to AI ISO only if valid YYYY-MM-DD
    invoice.issue_date = parse_japanese_date(extracted.issue_date_raw) or parse_japanese_date(
        extracted.issue_date_iso
    )
    invoice.due_date = parse_japanese_date(extracted.due_date_raw) or parse_japanese_date(
        extracted.due_date_iso
    )
    invoice.currency = (extracted.currency or "JPY").upper()
    invoice.bank_details_raw = extracted.bank_details_raw
    notes = list(extracted.handwritten_notes or [])
    invoice.handwritten_notes = notes
    invoice.has_handwriting = bool(extracted.has_handwriting or notes)
    bank_keywords = ("変更", "訂正", "修正", "口座", "振込")
    notes_joined = " ".join(notes)
    invoice.has_bank_detail_alteration = bool(
        extracted.has_bank_detail_alteration
        or (notes and any(kw in notes_joined for kw in bank_keywords))
    )

    invoice.printed_subtotal = extracted.printed_subtotal
    if extracted.printed_tax_amounts:
        invoice.printed_tax_amount = sum(extracted.printed_tax_amounts)
    else:
        invoice.printed_tax_amount = extracted.printed_tax_amount
    invoice.printed_total_amount = extracted.printed_total_amount
    invoice.overall_confidence = extracted.overall_confidence

    match = match_supplier(extracted.supplier_name, extracted.supplier_registration_no, partners)
    invoice.partner_code = match.partner_code
    invoice.partner_name = match.partner_name
    invoice.supplier_match_status = match.match_status
    invoice.supplier_match_score = match.match_score
    invoice.supplier_match_candidates = [c.model_dump() for c in match.candidates]

    invoice.lines.clear()
    for idx, item in enumerate(extracted.lines):
        tax_code = map_tax_rate_to_code(item.tax_rate_percent, extracted.default_tax_rate_percent)
        snapshot = {
            **item.model_dump(),
            "mapped_tax_code": tax_code,
        }
        invoice.lines.append(
            InvoiceLineRecord(
                line_index=idx,
                description=item.description,
                quantity=item.quantity,
                unit=item.unit,
                unit_price=item.unit_price,
                amount=item.amount,
                tax_code=tax_code,
                raw_tax_rate_text=item.raw_tax_rate_text,
                confidence=item.confidence,
                ai_snapshot_json=snapshot,
            )
        )


def import_and_process_invoice(
    db: Session,
    *,
    filename: str,
    content: bytes,
    settings: Settings,
    extractor: InvoiceExtractor,
    accounting_client: AccountingClient,
    storage: StorageBackend | None = None,
    actor: str = "accounting-staff",
) -> InvoiceRecord:
    """Ingest a file, run AI extraction, run deterministic validation, and persist audit trail."""
    invoice_id = str(uuid.uuid4())
    store = storage or get_storage(settings)
    ingested = ingest_bytes(invoice_id, filename, content, settings, storage=store)

    invoice = InvoiceRecord(
        id=invoice_id,
        source_filename=ingested.source_filename,
        source_type=ingested.source_type,
        file_sha256=ingested.file_sha256,
        stored_file_path=ingested.stored_file_ref,
        page_count=ingested.page_count,
        rendered_page_paths=ingested.rendered_page_refs,
        extracted_text=ingested.extracted_text,
        status="processing",
    )
    db.add(invoice)
    db.flush()

    add_audit_event(
        db,
        invoice.id,
        "uploaded",
        actor,
        f"Uploaded '{ingested.source_filename}' ({ingested.source_type}, {ingested.page_count} page(s)).",
        {
            "file_sha256": ingested.file_sha256,
            "source_type": ingested.source_type,
            "storage_ref": ingested.stored_file_ref,
        },
    )

    try:
        extraction = extractor.extract(ingested.rendered_page_bytes, ingested.extracted_text)
    except ExtractionError as exc:
        invoice.status = "failed"
        invoice.extraction_error = str(exc)
        add_audit_event(
            db,
            invoice.id,
            "ai_failed",
            "system",
            f"AI extraction failed: {exc}",
        )
        db.commit()
        db.refresh(invoice)
        return invoice

    invoice.ai_model = extraction.model
    invoice.ai_input_tokens = extraction.input_tokens
    invoice.ai_output_tokens = extraction.output_tokens
    invoice.ai_estimated_cost_usd = extraction.estimated_cost_usd
    invoice.ai_processing_ms = extraction.processing_ms
    invoice.extraction_error = None

    partners, accounting_reachable = _load_partners_safe(accounting_client)
    tax_rates = _load_tax_rates_safe(accounting_client)
    _apply_extraction_to_invoice(invoice, extraction.extracted, partners)

    add_audit_event(
        db,
        invoice.id,
        "ai_extracted",
        f"ai:{extraction.model}",
        (
            f"Extracted {len(extraction.extracted.lines)} line(s) in {extraction.processing_ms} ms "
            f"(tokens: {extraction.input_tokens} in / {extraction.output_tokens} out, "
            f"est. ${extraction.estimated_cost_usd:.5f})."
        ),
        {
            "supplier_name": extraction.extracted.supplier_name,
            "invoice_number": extraction.extracted.invoice_number,
            "supplier_match_status": invoice.supplier_match_status,
            "partner_code": invoice.partner_code,
        },
    )

    issues = revalidate_invoice(
        db,
        invoice,
        accounting_client,
        partners=partners,
        tax_rates=tax_rates,
        accounting_reachable=accounting_reachable,
        update_status=True,
    )
    add_audit_event(
        db,
        invoice.id,
        "validated",
        "system",
        (
            f"Validation finished with {sum(1 for i in issues if i.severity == 'error')} error(s) "
            f"and {sum(1 for i in issues if i.severity == 'warning')} warning(s)."
        ),
        {"computed_total_amount": invoice.computed_total_amount, "status": invoice.status},
    )

    db.commit()
    return get_invoice_or_404(db, invoice.id)


def reprocess_invoice(
    db: Session,
    invoice_id: str,
    *,
    settings: Settings,
    extractor: InvoiceExtractor,
    accounting_client: AccountingClient,
    storage: StorageBackend | None = None,
    actor: str = "accounting-staff",
) -> InvoiceRecord:
    """Re-run AI extraction and validation on an existing uploaded document."""
    invoice = get_invoice_or_404(db, invoice_id)
    if invoice.status in ("registered", "registration_uncertain", "registering"):
        raise BusinessRuleError("Cannot reprocess a registered, in-flight, or pending-reconciliation invoice.", 409)

    store = storage or get_storage(settings)
    page_bytes = [store.get_bytes(ref) for ref in invoice.rendered_page_paths]
    try:
        extraction = extractor.extract(page_bytes, invoice.extracted_text)
    except ExtractionError as exc:
        invoice.status = "failed"
        invoice.extraction_error = str(exc)
        add_audit_event(db, invoice.id, "ai_failed", "system", f"Reprocess failed: {exc}")
        db.commit()
        return get_invoice_or_404(db, invoice.id)

    invoice.ai_model = extraction.model
    invoice.ai_input_tokens = extraction.input_tokens
    invoice.ai_output_tokens = extraction.output_tokens
    invoice.ai_estimated_cost_usd = extraction.estimated_cost_usd
    invoice.ai_processing_ms = extraction.processing_ms
    invoice.extraction_error = None
    invoice.reviewed_by = None
    invoice.reviewed_at = None

    partners, accounting_reachable = _load_partners_safe(accounting_client)
    tax_rates = _load_tax_rates_safe(accounting_client)
    _apply_extraction_to_invoice(invoice, extraction.extracted, partners)
    invoice.status = "processing"

    add_audit_event(db, invoice.id, "reprocessed", actor, "Re-ran AI extraction and validation.")
    revalidate_invoice(
        db,
        invoice,
        accounting_client,
        partners=partners,
        tax_rates=tax_rates,
        accounting_reachable=accounting_reachable,
        update_status=True,
    )
    db.commit()
    return get_invoice_or_404(db, invoice.id)


def update_invoice(
    db: Session,
    invoice_id: str,
    payload: InvoiceUpdateRequest,
    accounting_client: AccountingClient,
) -> InvoiceRecord:
    """Apply human corrections to invoice fields/lines while preserving AI originals and recording diffs."""
    invoice = get_invoice_or_404(db, invoice_id)
    if invoice.status in ("registered", "registration_uncertain", "registering"):
        raise BusinessRuleError(
            "Cannot edit an invoice that is already registered, in flight, or awaiting timeout reconciliation.",
            409,
        )

    partners, accounting_reachable = _load_partners_safe(accounting_client)
    partner_by_code = {p.partner_code: p for p in partners}
    diffs: dict[str, dict[str, Any]] = {}

    def track_change(field: str, new_val: Any) -> None:
        old_val = getattr(invoice, field)
        if old_val != new_val:
            diffs[field] = {"before": old_val, "after": new_val}
            setattr(invoice, field, new_val)

    if payload.partner_code is not None:
        new_code = payload.partner_code.strip() or None
        track_change("partner_code", new_code)
        if "partner_code" in diffs:
            if new_code and new_code in partner_by_code:
                invoice.partner_name = partner_by_code[new_code].name
                invoice.supplier_match_status = "manual_selected"
                invoice.supplier_match_score = 100.0
            else:
                invoice.partner_name = None
                invoice.supplier_match_status = "no_match"
                invoice.supplier_match_score = 0.0

    if payload.invoice_number is not None:
        track_change("invoice_number", payload.invoice_number.strip() or None)
    if payload.issue_date is not None:
        raw = payload.issue_date.strip()
        normalized = parse_japanese_date(raw) or raw or None
        track_change("issue_date", normalized)
    if payload.due_date is not None:
        raw = payload.due_date.strip()
        normalized = parse_japanese_date(raw) or raw or None
        track_change("due_date", normalized)
    if payload.currency is not None:
        track_change("currency", payload.currency.strip().upper() or "JPY")
    if payload.bank_details_raw is not None:
        track_change("bank_details_raw", payload.bank_details_raw.strip() or None)
    if payload.review_note is not None:
        track_change("review_note", payload.review_note)

    if payload.lines is not None:
        before_lines = [
            {
                "line_index": l.line_index,
                "description": l.description,
                "quantity": l.quantity,
                "unit": l.unit,
                "unit_price": l.unit_price,
                "amount": l.amount,
                "tax_code": l.tax_code,
            }
            for l in sorted(invoice.lines, key=lambda x: x.line_index)
        ]
        existing_snapshots = {l.line_index: l.ai_snapshot_json for l in invoice.lines}
        existing_confs = {l.line_index: l.confidence for l in invoice.lines}
        existing_raw_tax = {l.line_index: l.raw_tax_rate_text for l in invoice.lines}

        invoice.lines.clear()
        after_lines = []
        for idx, line_upd in enumerate(payload.lines):
            record = InvoiceLineRecord(
                line_index=idx,
                description=line_upd.description.strip() if line_upd.description else None,
                quantity=line_upd.quantity,
                unit=line_upd.unit.strip() if line_upd.unit else None,
                unit_price=line_upd.unit_price,
                amount=line_upd.amount,
                tax_code=line_upd.tax_code.strip().upper() if line_upd.tax_code else None,
                raw_tax_rate_text=existing_raw_tax.get(idx),
                confidence=existing_confs.get(idx),
                ai_snapshot_json=existing_snapshots.get(idx),
            )
            invoice.lines.append(record)
            after_lines.append(
                {
                    "line_index": idx,
                    "description": record.description,
                    "quantity": record.quantity,
                    "unit": record.unit,
                    "unit_price": record.unit_price,
                    "amount": record.amount,
                    "tax_code": record.tax_code,
                }
            )
        if before_lines != after_lines:
            diffs["lines"] = {"before": before_lines, "after": after_lines}

    # Any human edit clears prior approval so it must be explicitly re-approved
    if invoice.status == "approved":
        invoice.reviewed_by = None
        invoice.reviewed_at = None
        invoice.status = "needs_review"

    tax_rates = _load_tax_rates_safe(accounting_client)
    revalidate_invoice(
        db,
        invoice,
        accounting_client,
        partners=partners,
        tax_rates=tax_rates,
        accounting_reachable=accounting_reachable,
        update_status=True,
    )

    if diffs:
        changed_fields = ", ".join(diffs.keys())
        add_audit_event(
            db,
            invoice.id,
            "human_edited",
            payload.actor,
            f"Human updated field(s): {changed_fields}.",
            diffs,
        )

    db.commit()
    return get_invoice_or_404(db, invoice.id)


def approve_invoice(
    db: Session,
    invoice_id: str,
    *,
    actor: str,
    review_note: str | None,
    accounting_client: AccountingClient,
    acknowledge_warnings: bool = True,
) -> InvoiceRecord:
    """Approve a validated invoice for accounting registration."""
    invoice = get_invoice_or_404(db, invoice_id)
    if invoice.status == "registered":
        raise BusinessRuleError("Invoice is already registered.", 409)
    if invoice.status == "registering":
        raise BusinessRuleError("Invoice registration is currently in progress.", 409)
    if invoice.status == "registration_uncertain":
        raise BusinessRuleError(
            "Invoice has an uncertain registration attempt; reconcile with accounting API first.",
            409,
        )

    issues = revalidate_invoice(db, invoice, accounting_client, update_status=False)
    blocking = [i for i in issues if i.severity == "error"]
    if blocking:
        db.commit()
        raise BusinessRuleError(
            "Cannot approve invoice with unresolved validation errors.",
            status_code=422,
            details={"errors": [e.model_dump() for e in blocking]},
        )
    warnings = [i for i in issues if i.severity == "warning"]
    if warnings and not acknowledge_warnings:
        db.commit()
        raise BusinessRuleError(
            "Validation warnings (such as bank detail alterations or handwriting) must be explicitly acknowledged before approval.",
            status_code=422,
            details={"warnings": [w.model_dump() for w in warnings]},
        )

    invoice.status = "approved"
    invoice.reviewed_by = actor
    invoice.reviewed_at = utcnow()
    if review_note is not None:
        invoice.review_note = review_note

    add_audit_event(
        db,
        invoice.id,
        "approved",
        actor,
        f"Approved invoice for accounting registration ({invoice.partner_code} / {invoice.invoice_number}).",
        {"review_note": review_note, "computed_total_amount": invoice.computed_total_amount},
    )
    db.commit()
    return get_invoice_or_404(db, invoice.id)


def revalidate_matching_siblings(
    db: Session,
    *,
    exclude_invoice_id: str,
    file_sha256: str,
    invoice_number: str | None,
    accounting_client: AccountingClient,
) -> None:
    """Revalidate remaining local invoices that may have been blocked as duplicates of a rejected/deleted record."""
    norm_num = _normalize_invoice_number(invoice_number)
    candidates = db.scalars(
        select(InvoiceRecord)
        .options(
            selectinload(InvoiceRecord.lines),
            selectinload(InvoiceRecord.audit_events),
            selectinload(InvoiceRecord.registration_attempts),
        )
        .where(
            InvoiceRecord.id != exclude_invoice_id,
            InvoiceRecord.status != "rejected",
        )
    ).all()
    partners, accounting_reachable = _load_partners_safe(accounting_client)
    tax_rates = _load_tax_rates_safe(accounting_client)
    for sib in candidates:
        if sib.file_sha256 == file_sha256 or (norm_num and _normalize_invoice_number(sib.invoice_number) == norm_num):
            revalidate_invoice(
                db,
                sib,
                accounting_client,
                partners=partners,
                tax_rates=tax_rates,
                accounting_reachable=accounting_reachable,
                update_status=True,
            )


def reject_invoice(
    db: Session,
    invoice_id: str,
    *,
    actor: str,
    reason: str,
    accounting_client: AccountingClient | None = None,
) -> InvoiceRecord:
    """Reject an invoice so it cannot be registered."""
    invoice = get_invoice_or_404(db, invoice_id)
    if invoice.status in ("registered", "registering", "registration_uncertain"):
        raise BusinessRuleError("Cannot reject a registered, in-flight, or pending-reconciliation invoice.", 409)

    invoice.status = "rejected"
    invoice.reviewed_by = actor
    invoice.reviewed_at = utcnow()
    invoice.review_note = reason

    add_audit_event(
        db,
        invoice.id,
        "rejected",
        actor,
        f"Rejected invoice: {reason}",
        {"reason": reason},
    )
    db.flush()
    if accounting_client is not None:
        revalidate_matching_siblings(
            db,
            exclude_invoice_id=invoice.id,
            file_sha256=invoice.file_sha256,
            invoice_number=invoice.invoice_number,
            accounting_client=accounting_client,
        )
    db.commit()
    return get_invoice_or_404(db, invoice.id)


def build_accounting_payload(invoice: InvoiceRecord) -> dict[str, Any]:
    """Build exact POST /invoices payload using deterministically computed totals."""
    return {
        "partner_code": invoice.partner_code,
        "invoice_number": invoice.invoice_number,
        "issue_date": invoice.issue_date,
        "due_date": invoice.due_date,
        "currency": invoice.currency,
        "lines": [
            {
                "description": line.description,
                "quantity": line.quantity,
                "unit": line.unit,
                "unit_price": line.unit_price,
                "amount": line.amount,
                "tax_code": line.tax_code,
            }
            for line in sorted(invoice.lines, key=lambda x: x.line_index)
        ],
        "subtotal": invoice.computed_subtotal,
        "tax_amount": invoice.computed_tax_amount,
        "total_amount": invoice.computed_total_amount,
    }


def register_invoice(
    db: Session,
    invoice_id: str,
    *,
    actor: str,
    accounting_client: AccountingClient,
) -> InvoiceRecord:
    """Register an approved, error-free invoice in the accounting system with timeout safety."""
    invoice = get_invoice_or_404(db, invoice_id)

    if invoice.status == "registered" or invoice.accounting_id:
        raise BusinessRuleError(
            f"Invoice is already registered (accounting_id={invoice.accounting_id}).",
            409,
        )
    if invoice.status == "registering":
        raise BusinessRuleError(
            "Invoice registration is already in progress.",
            409,
        )
    if invoice.status == "registration_uncertain":
        raise BusinessRuleError(
            "Previous registration timed out with unknown outcome. Reconcile before retrying.",
            409,
        )
    if invoice.status not in ("approved", "registration_failed"):
        raise BusinessRuleError(
            "Human approval is required before registering an invoice.",
            422,
        )

    # Ensure human-approved invoice still passes all deterministic checks & duplicate check
    issues = revalidate_invoice(db, invoice, accounting_client, update_status=False)
    blocking = [i for i in issues if i.severity == "error"]
    if blocking:
        db.commit()
        raise BusinessRuleError(
            "Cannot register invoice with unresolved validation errors.",
            status_code=422,
            details={"errors": [e.model_dump() for e in blocking]},
        )

    # Atomically claim the invoice for registration so concurrent requests cannot double-POST
    claim = db.execute(
        update(InvoiceRecord)
        .where(
            InvoiceRecord.id == invoice.id,
            InvoiceRecord.status.in_(("approved", "registration_failed")),
            InvoiceRecord.accounting_id.is_(None),
        )
        .values(status="registering")
    )
    if claim.rowcount != 1:
        db.rollback()
        raise BusinessRuleError(
            "Invoice registration is already in progress or already completed.",
            409,
        )
    invoice.status = "registering"

    payload = build_accounting_payload(invoice)
    attempt = RegistrationAttemptRecord(
        invoice_id=invoice.id,
        partner_code=payload["partner_code"],
        invoice_number=payload["invoice_number"],
        payload_json=payload,
        status="pending",
    )
    db.add(attempt)
    db.flush()

    add_audit_event(
        db,
        invoice.id,
        "registration_started",
        actor,
        f"Sending registration to accounting API for {payload['partner_code']} / {payload['invoice_number']}.",
        {"attempt_id": attempt.id, "payload": payload},
    )
    db.commit()

    try:
        data = accounting_client.register_invoice(payload)
    except AccountingTimeoutError as exc:
        attempt.status = "timeout_uncertain"
        attempt.error_message = str(exc)
        attempt.completed_at = utcnow()
        invoice.status = "registration_uncertain"
        add_audit_event(
            db,
            invoice.id,
            "registration_timeout",
            "system",
            (
                "Accounting API timed out; outcome uncertain. Automatic retry blocked — "
                "use Reconcile to check GET /invoices before retrying."
            ),
            {"attempt_id": attempt.id, "error": str(exc)},
        )
        db.commit()
        return get_invoice_or_404(db, invoice.id)
    except AccountingAPIError as exc:
        attempt.status = "failed"
        attempt.http_status = exc.http_status
        attempt.response_json = exc.raw_body
        attempt.error_message = str(exc)
        attempt.completed_at = utcnow()
        invoice.status = "registration_failed"
        invoice.accounting_response_json = exc.raw_body
        add_audit_event(
            db,
            invoice.id,
            "registration_failed",
            "system",
            f"Accounting API rejected registration ({exc.http_status} {exc.code}): {exc.message}",
            {"attempt_id": attempt.id, "error": exc.raw_body},
        )
        db.commit()
        return get_invoice_or_404(db, invoice.id)
    except AccountingError as exc:
        attempt.status = "failed"
        attempt.error_message = str(exc)
        attempt.completed_at = utcnow()
        invoice.status = "registration_failed"
        add_audit_event(
            db,
            invoice.id,
            "registration_failed",
            "system",
            f"Accounting API connection failed before registration: {exc}",
            {"attempt_id": attempt.id, "error": str(exc)},
        )
        db.commit()
        return get_invoice_or_404(db, invoice.id)

    attempt.status = "succeeded"
    attempt.http_status = 201
    attempt.response_json = data
    attempt.completed_at = utcnow()

    invoice.status = "registered"
    invoice.accounting_id = data.get("accounting_id")
    invoice.accounting_response_json = data
    invoice.registered_at = utcnow()

    add_audit_event(
        db,
        invoice.id,
        "registration_succeeded",
        "system",
        f"Registered in accounting system as {invoice.accounting_id}.",
        {"attempt_id": attempt.id, "accounting_response": data},
    )
    db.commit()
    return get_invoice_or_404(db, invoice.id)


def reconcile_registration(
    db: Session,
    invoice_id: str,
    *,
    actor: str,
    accounting_client: AccountingClient,
) -> InvoiceRecord:
    """Reconcile a timed-out registration by querying GET /invoices rather than blindly retrying POST."""
    invoice = get_invoice_or_404(db, invoice_id)
    if not invoice.partner_code or not invoice.invoice_number:
        raise BusinessRuleError("Cannot reconcile without partner_code and invoice_number.", 422)

    try:
        existing = accounting_client.find_registered_invoice(
            invoice.partner_code, invoice.invoice_number
        )
    except AccountingError as exc:
        raise BusinessRuleError(f"Failed to query accounting API for reconciliation: {exc}", 502) from exc

    latest_attempt = (
        invoice.registration_attempts[-1] if invoice.registration_attempts else None
    )

    if existing:
        invoice.status = "registered"
        invoice.accounting_id = existing.get("accounting_id")
        invoice.accounting_response_json = existing
        invoice.registered_at = invoice.registered_at or utcnow()
        if latest_attempt and latest_attempt.status in ("pending", "timeout_uncertain"):
            latest_attempt.status = "reconciled_registered"
            latest_attempt.response_json = existing
            latest_attempt.completed_at = utcnow()
        add_audit_event(
            db,
            invoice.id,
            "registration_reconciled",
            actor,
            f"Reconciled against GET /invoices: already registered as {invoice.accounting_id}.",
            {"accounting_record": existing},
        )
    else:
        if latest_attempt and latest_attempt.status in ("pending", "timeout_uncertain"):
            latest_attempt.status = "reconciled_not_found"
            latest_attempt.completed_at = utcnow()
        if invoice.status in ("registration_uncertain", "registering"):
            invoice.status = "approved"
        add_audit_event(
            db,
            invoice.id,
            "registration_reconciled",
            actor,
            "Reconciled against GET /invoices: not found on server; safe to retry registration.",
        )

    db.commit()
    return get_invoice_or_404(db, invoice.id)


def get_invoice_or_404(db: Session, invoice_id: str) -> InvoiceRecord:
    """Load an invoice with all relationships or raise BusinessRuleError(404)."""
    stmt = (
        select(InvoiceRecord)
        .options(
            selectinload(InvoiceRecord.lines),
            selectinload(InvoiceRecord.audit_events),
            selectinload(InvoiceRecord.registration_attempts),
        )
        .where(InvoiceRecord.id == invoice_id)
        .execution_options(populate_existing=True)
    )
    invoice = db.scalar(stmt)
    if invoice is None:
        raise BusinessRuleError(f"Invoice '{invoice_id}' not found.", status_code=404)
    return invoice


def to_summary_dto(invoice: InvoiceRecord) -> InvoiceSummaryDTO:
    """Convert ORM InvoiceRecord to list summary DTO."""
    issues = [ValidationIssue.model_validate(i) for i in (invoice.validation_issues_json or [])]
    return InvoiceSummaryDTO(
        id=invoice.id,
        source_filename=invoice.source_filename,
        source_type=invoice.source_type,
        status=invoice.status,
        supplier_name_extracted=invoice.supplier_name_extracted,
        partner_code=invoice.partner_code,
        partner_name=invoice.partner_name,
        supplier_match_status=invoice.supplier_match_status,
        supplier_match_score=invoice.supplier_match_score,
        invoice_number=invoice.invoice_number,
        issue_date=invoice.issue_date,
        due_date=invoice.due_date,
        computed_total_amount=invoice.computed_total_amount,
        printed_total_amount=invoice.printed_total_amount,
        error_count=sum(1 for i in issues if i.severity == "error"),
        warning_count=sum(1 for i in issues if i.severity == "warning"),
        is_duplicate=bool(invoice.is_duplicate_local or invoice.is_duplicate_remote),
        has_handwriting=invoice.has_handwriting,
        has_bank_detail_alteration=invoice.has_bank_detail_alteration,
        overall_confidence=invoice.overall_confidence,
        accounting_id=invoice.accounting_id,
        ai_estimated_cost_usd=invoice.ai_estimated_cost_usd,
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
    )


def to_detail_dto(invoice: InvoiceRecord) -> InvoiceDetailDTO:
    """Convert ORM InvoiceRecord to full detail DTO."""
    issues = [ValidationIssue.model_validate(i) for i in (invoice.validation_issues_json or [])]
    dups = [DuplicateMatch.model_validate(d) for d in (invoice.duplicate_matches_json or [])]
    page_urls = [
        f"/api/invoices/{invoice.id}/pages/{idx}"
        for idx in range(1, len(invoice.rendered_page_paths) + 1)
    ]

    return InvoiceDetailDTO(
        id=invoice.id,
        source_filename=invoice.source_filename,
        source_type=invoice.source_type,
        file_sha256=invoice.file_sha256,
        page_count=invoice.page_count,
        rendered_page_urls=page_urls,
        original_file_url=f"/api/invoices/{invoice.id}/original",
        extracted_text=invoice.extracted_text,
        status=invoice.status,
        ai_raw_json=invoice.ai_raw_json,
        ai_model=invoice.ai_model,
        ai_input_tokens=invoice.ai_input_tokens,
        ai_output_tokens=invoice.ai_output_tokens,
        ai_estimated_cost_usd=invoice.ai_estimated_cost_usd,
        ai_processing_ms=invoice.ai_processing_ms,
        extraction_error=invoice.extraction_error,
        supplier_name_extracted=invoice.supplier_name_extracted,
        supplier_registration_no=invoice.supplier_registration_no,
        partner_code=invoice.partner_code,
        partner_name=invoice.partner_name,
        supplier_match_status=invoice.supplier_match_status,
        supplier_match_score=invoice.supplier_match_score,
        supplier_match_candidates=list(invoice.supplier_match_candidates or []),
        invoice_number=invoice.invoice_number,
        issue_date_raw=invoice.issue_date_raw,
        issue_date=invoice.issue_date,
        due_date_raw=invoice.due_date_raw,
        due_date=invoice.due_date,
        currency=invoice.currency,
        bank_details_raw=invoice.bank_details_raw,
        handwritten_notes=list(invoice.handwritten_notes or []),
        has_handwriting=invoice.has_handwriting,
        has_bank_detail_alteration=invoice.has_bank_detail_alteration,
        printed_subtotal=invoice.printed_subtotal,
        printed_tax_amount=invoice.printed_tax_amount,
        printed_total_amount=invoice.printed_total_amount,
        computed_subtotal=invoice.computed_subtotal,
        computed_tax_amount=invoice.computed_tax_amount,
        computed_total_amount=invoice.computed_total_amount,
        tax_breakdown_json=invoice.tax_breakdown_json,
        validation_issues=issues,
        is_duplicate_local=invoice.is_duplicate_local,
        is_duplicate_remote=invoice.is_duplicate_remote,
        duplicate_matches=dups,
        overall_confidence=invoice.overall_confidence,
        reviewed_by=invoice.reviewed_by,
        reviewed_at=invoice.reviewed_at,
        review_note=invoice.review_note,
        accounting_id=invoice.accounting_id,
        accounting_response_json=invoice.accounting_response_json,
        registered_at=invoice.registered_at,
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
        lines=[
            InvoiceLineDTO(
                id=l.id,
                line_index=l.line_index,
                description=l.description,
                quantity=l.quantity,
                unit=l.unit,
                unit_price=l.unit_price,
                amount=l.amount,
                tax_code=l.tax_code,
                raw_tax_rate_text=l.raw_tax_rate_text,
                confidence=l.confidence,
                ai_snapshot_json=l.ai_snapshot_json,
            )
            for l in sorted(invoice.lines, key=lambda x: x.line_index)
        ],
        audit_events=[
            {
                "id": e.id,
                "event_type": e.event_type,
                "actor": e.actor,
                "summary": e.summary,
                "details_json": e.details_json,
                "created_at": e.created_at,
            }
            for e in invoice.audit_events
        ],
        registration_attempts=[
            {
                "id": a.id,
                "partner_code": a.partner_code,
                "invoice_number": a.invoice_number,
                "status": a.status,
                "http_status": a.http_status,
                "response_json": a.response_json,
                "error_message": a.error_message,
                "created_at": a.created_at,
                "completed_at": a.completed_at,
            }
            for a in invoice.registration_attempts
        ],
    )
