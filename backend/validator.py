"""Deterministic financial recalculation, business rule validation, and duplicate checks."""

from dataclasses import dataclass
from datetime import date
import math
import re

from backend.date_utils import parse_japanese_date
from backend.schemas import DuplicateMatch, PartnerInfo, ValidationIssue


DEFAULT_TAX_RATES: dict[str, float] = {"T10": 0.10, "T08": 0.08}
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class LineInput:
    """Normalized line input for deterministic calculation and validation."""

    line_index: int
    description: str | None
    quantity: int | None
    unit: str | None
    unit_price: int | None
    amount: int | None
    tax_code: str | None
    confidence: float | None = None


@dataclass
class CalculationResult:
    """Independent Python financial totals matching accounting_api.py rounding rules."""

    subtotal: int
    tax_amount: int
    total_amount: int
    tax_breakdown: dict[str, dict[str, int]]


def map_tax_rate_to_code(
    line_rate_percent: int | None,
    default_rate_percent: int | None,
) -> str | None:
    """Map printed percentage to accounting tax code without inventing unknown rates."""
    rate = line_rate_percent if line_rate_percent is not None else default_rate_percent
    if rate == 10:
        return "T10"
    if rate == 8:
        return "T08"
    return None


def calculate_totals(
    lines: list[LineInput],
    tax_rates: dict[str, float] | None = None,
) -> CalculationResult:
    """Compute subtotal, per-code floored consumption tax, and total in Python."""
    rates = tax_rates or DEFAULT_TAX_RATES
    subtotal = sum(line.amount for line in lines if line.amount is not None)

    subtotal_by_code: dict[str, int] = {}
    for line in lines:
        if line.amount is None or line.tax_code not in rates:
            continue
        subtotal_by_code[line.tax_code] = subtotal_by_code.get(line.tax_code, 0) + line.amount

    breakdown: dict[str, dict[str, int]] = {}
    total_tax = 0
    for code, code_subtotal in sorted(subtotal_by_code.items()):
        tax_for_code = math.floor(code_subtotal * rates[code])
        total_tax += tax_for_code
        breakdown[code] = {"subtotal": code_subtotal, "tax": tax_for_code}

    return CalculationResult(
        subtotal=subtotal,
        tax_amount=total_tax,
        total_amount=subtotal + total_tax,
        tax_breakdown=breakdown,
    )


def validate_invoice(
    *,
    partner_code: str | None,
    supplier_match_status: str,
    partners: list[PartnerInfo],
    invoice_number: str | None,
    issue_date: str | None,
    issue_date_raw: str | None,
    due_date: str | None,
    due_date_raw: str | None,
    currency: str,
    lines: list[LineInput],
    printed_subtotal: int | None,
    printed_tax_amount: int | None,
    printed_total_amount: int | None,
    has_handwriting: bool,
    has_bank_detail_alteration: bool,
    handwritten_notes: list[str],
    overall_confidence: float | None,
    uncertain_fields: list[str],
    duplicate_matches: list[DuplicateMatch],
    tax_rates: dict[str, float] | None = None,
) -> tuple[CalculationResult, list[ValidationIssue]]:
    """Run all deterministic validation checks and return computed totals + issues."""
    rates = tax_rates or DEFAULT_TAX_RATES
    calc = calculate_totals(lines, rates)
    issues: list[ValidationIssue] = []

    known_partner_codes = {p.partner_code for p in partners}

    # 1. Supplier & partner master check
    if not partner_code:
        issues.append(
            ValidationIssue(
                code="PARTNER_UNMATCHED",
                severity="error",
                field="partner_code",
                message=(
                    "Supplier is not matched to a registered partner in the accounting master. "
                    "Select a valid partner or reject this invoice."
                ),
                details={"match_status": supplier_match_status},
            )
        )
    elif partners and partner_code not in known_partner_codes:
        issues.append(
            ValidationIssue(
                code="PARTNER_NOT_FOUND",
                severity="error",
                field="partner_code",
                message=f"Partner code '{partner_code}' does not exist in accounting master.",
                details={"partner_code": partner_code},
            )
        )
    elif supplier_match_status in ("exact_alias", "fuzzy_high"):
        issues.append(
            ValidationIssue(
                code="SUPPLIER_ALIAS_OR_FUZZY_MATCH",
                severity="warning",
                field="partner_code",
                message=(
                    f"Supplier matched via {supplier_match_status.replace('_', ' ')} "
                    f"to '{partner_code}'. Please confirm partner identity."
                ),
                details={"partner_code": partner_code, "match_status": supplier_match_status},
            )
        )

    # 2. Invoice number
    if not invoice_number or not invoice_number.strip():
        issues.append(
            ValidationIssue(
                code="MISSING_INVOICE_NUMBER",
                severity="error",
                field="invoice_number",
                message="Invoice number (請求書番号) is missing.",
            )
        )

    # 3. Dates (format, validity, ordering)
    parsed_issue = _validate_date_field("issue_date", "Issue date", issue_date, issue_date_raw, issues)
    parsed_due = _validate_date_field("due_date", "Due date", due_date, due_date_raw, issues)
    if parsed_issue and parsed_due and parsed_due < parsed_issue:
        issues.append(
            ValidationIssue(
                code="DUE_DATE_BEFORE_ISSUE_DATE",
                severity="error",
                field="due_date",
                message=f"Due date ({parsed_due.isoformat()}) precedes issue date ({parsed_issue.isoformat()}).",
                details={"issue_date": parsed_issue.isoformat(), "due_date": parsed_due.isoformat()},
            )
        )

    # 4. Currency
    if currency != "JPY":
        issues.append(
            ValidationIssue(
                code="UNSUPPORTED_CURRENCY",
                severity="error",
                field="currency",
                message=f"Accounting API supports JPY only (found '{currency}').",
                details={"currency": currency},
            )
        )

    # 5. Line items
    if not lines:
        issues.append(
            ValidationIssue(
                code="MISSING_LINES",
                severity="error",
                field="lines",
                message="Invoice must contain at least one line item.",
            )
        )
    else:
        for line in lines:
            idx = line.line_index
            if not line.description or not line.description.strip():
                issues.append(
                    ValidationIssue(
                        code="MISSING_LINE_DESCRIPTION",
                        severity="error",
                        field=f"lines[{idx}].description",
                        message=f"Line {idx + 1}: description is required.",
                    )
                )
            if not line.unit or not line.unit.strip():
                issues.append(
                    ValidationIssue(
                        code="MISSING_LINE_UNIT",
                        severity="error",
                        field=f"lines[{idx}].unit",
                        message=(
                            f"Line {idx + 1} ({line.description or 'item'}): unit (単位) is missing on the document "
                            "and is required by the accounting API."
                        ),
                    )
                )
            if line.amount is None:
                issues.append(
                    ValidationIssue(
                        code="MISSING_LINE_AMOUNT",
                        severity="error",
                        field=f"lines[{idx}].amount",
                        message=f"Line {idx + 1}: integer amount is required.",
                    )
                )
            if not line.tax_code or line.tax_code not in rates:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_TAX_CODE",
                        severity="error",
                        field=f"lines[{idx}].tax_code",
                        message=f"Line {idx + 1}: valid tax code (T10 or T08) is required.",
                        details={"received": line.tax_code},
                    )
                )
            if (
                line.quantity is not None
                and line.unit_price is not None
                and line.amount is not None
                and line.quantity * line.unit_price != line.amount
            ):
                issues.append(
                    ValidationIssue(
                        code="LINE_ARITHMETIC_MISMATCH",
                        severity="error",
                        field=f"lines[{idx}].amount",
                        message=(
                            f"Line {idx + 1}: quantity ({line.quantity}) × unit price ({line.unit_price}) "
                            f"= {line.quantity * line.unit_price:,} ≠ line amount ({line.amount:,})."
                        ),
                    )
                )
            if line.amount is not None and line.amount < 0:
                issues.append(
                    ValidationIssue(
                        code="NEGATIVE_LINE_AMOUNT",
                        severity="warning",
                        field=f"lines[{idx}].amount",
                        message=(
                            f"Line {idx + 1} ({line.description or 'discount'}): negative amount "
                            f"({line.amount:,} JPY) detected — confirm discount/credit."
                        ),
                    )
                )
            if line.confidence is not None and line.confidence < 0.80:
                issues.append(
                    ValidationIssue(
                        code="LOW_LINE_CONFIDENCE",
                        severity="warning",
                        field=f"lines[{idx}]",
                        message=f"Line {idx + 1}: low extraction confidence ({line.confidence:.0%}).",
                    )
                )

    # 6. Printed vs deterministically computed financial totals
    if printed_subtotal is not None and printed_subtotal != calc.subtotal:
        issues.append(
            ValidationIssue(
                code="PRINTED_SUBTOTAL_MISMATCH",
                severity="error",
                field="subtotal",
                message=(
                    f"Printed subtotal ({printed_subtotal:,} JPY) does not match sum of lines "
                    f"({calc.subtotal:,} JPY)."
                ),
                details={"printed": printed_subtotal, "computed": calc.subtotal},
            )
        )
    if printed_tax_amount is not None and printed_tax_amount != calc.tax_amount:
        issues.append(
            ValidationIssue(
                code="PRINTED_TAX_MISMATCH",
                severity="error",
                field="tax_amount",
                message=(
                    f"Printed tax ({printed_tax_amount:,} JPY) does not match recalculated floored tax "
                    f"({calc.tax_amount:,} JPY)."
                ),
                details={
                    "printed": printed_tax_amount,
                    "computed": calc.tax_amount,
                    "breakdown": calc.tax_breakdown,
                },
            )
        )
    if printed_total_amount is None:
        issues.append(
            ValidationIssue(
                code="MISSING_PRINTED_TOTAL",
                severity="warning",
                field="total_amount",
                message="Printed total amount was not extracted from the document; verify against original.",
            )
        )
    elif printed_total_amount != calc.total_amount:
        issues.append(
            ValidationIssue(
                code="PRINTED_TOTAL_MISMATCH",
                severity="error",
                field="total_amount",
                message=(
                    f"Printed total ({printed_total_amount:,} JPY) does not match computed total "
                    f"({calc.total_amount:,} JPY) — difference of "
                    f"{printed_total_amount - calc.total_amount:+,} JPY."
                ),
                details={
                    "printed": printed_total_amount,
                    "computed": calc.total_amount,
                    "difference": printed_total_amount - calc.total_amount,
                },
            )
        )

    # 7. Duplicates
    if duplicate_matches:
        blocking_dups = [
            d for d in duplicate_matches if d.match_type != "invoice_number_only" and d.blocks_registration
        ]
        if blocking_dups:
            first = blocking_dups[0]
            issues.append(
                ValidationIssue(
                    code="DUPLICATE_INVOICE_DETECTED",
                    severity="error",
                    field="invoice_number",
                    message=(
                        f"Duplicate invoice detected ({first.source}: {first.match_type}, "
                        f"matched {first.matched_filename or first.matched_accounting_id})."
                    ),
                    details={"matches": [m.model_dump() for m in blocking_dups]},
                )
            )
        else:
            first = duplicate_matches[0]
            issues.append(
                ValidationIssue(
                    code="POTENTIAL_OR_NEWER_DUPLICATE",
                    severity="warning",
                    field="invoice_number",
                    message=(
                        f"Another copy exists in queue ({first.matched_filename or first.matched_invoice_id}); "
                        "registering this invoice will block that copy as a duplicate."
                    ),
                    details={"matches": [m.model_dump() for m in duplicate_matches]},
                )
            )

    # 8. Handwriting, bank alteration, and low confidence
    if has_bank_detail_alteration:
        issues.append(
            ValidationIssue(
                code="BANK_DETAIL_ALTERATION",
                severity="warning",
                field="bank_details_raw",
                message=(
                    "Handwritten modification or strikethrough detected on bank transfer details (お振込先). "
                    "Verify with supplier before payment!"
                ),
                details={"handwritten_notes": handwritten_notes},
            )
        )
    if has_handwriting:
        notes_text = "; ".join(handwritten_notes) if handwritten_notes else "handwritten annotations present"
        issues.append(
            ValidationIssue(
                code="HANDWRITING_DETECTED",
                severity="warning",
                field="handwritten_notes",
                message=f"Handwriting/stamp detected on document: {notes_text}",
                details={"handwritten_notes": handwritten_notes},
            )
        )
    if overall_confidence is not None and overall_confidence < 0.85:
        issues.append(
            ValidationIssue(
                code="LOW_OVERALL_CONFIDENCE",
                severity="warning",
                field=None,
                message=f"Overall AI extraction confidence is {overall_confidence:.0%}; careful review advised.",
            )
        )
    if uncertain_fields:
        issues.append(
            ValidationIssue(
                code="UNCERTAIN_FIELDS",
                severity="warning",
                field=None,
                message=f"AI flagged uncertain fields: {', '.join(uncertain_fields)}",
                details={"uncertain_fields": uncertain_fields},
            )
        )

    return calc, issues


def _validate_date_field(
    field_name: str,
    label: str,
    iso_value: str | None,
    raw_value: str | None,
    issues: list[ValidationIssue],
) -> date | None:
    candidate = iso_value or parse_japanese_date(raw_value)
    if not candidate:
        issues.append(
            ValidationIssue(
                code=f"MISSING_{field_name.upper()}",
                severity="error",
                field=field_name,
                message=f"{label} is missing or could not be parsed (raw: '{raw_value or ''}').",
            )
        )
        return None
    if not DATE_PATTERN.match(candidate):
        issues.append(
            ValidationIssue(
                code=f"INVALID_{field_name.upper()}",
                severity="error",
                field=field_name,
                message=f"{label} must be YYYY-MM-DD (got '{candidate}').",
            )
        )
        return None
    try:
        return date.fromisoformat(candidate)
    except ValueError:
        issues.append(
            ValidationIssue(
                code=f"INVALID_{field_name.upper()}",
                severity="error",
                field=field_name,
                message=f"{label} '{candidate}' is not a valid calendar date.",
            )
        )
        return None
