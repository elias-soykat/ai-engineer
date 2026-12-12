"""Deterministic + RapidFuzz supplier matching against the accounting API partner master."""

from dataclasses import dataclass
import re
import unicodedata
from rapidfuzz import fuzz

from backend.schemas import PartnerInfo, SupplierCandidate


LEGAL_ENTITY_TOKENS = (
    "株式会社",
    "有限会社",
    "合同会社",
    "合資会社",
    "合名会社",
    "(株)",
    "（株）",
    "(有)",
    "（有）",
    "(同)",
    "（同）",
    "㈱",
    "㈲",
)

HIGH_CONFIDENCE_THRESHOLD = 88.0
UNCERTAIN_THRESHOLD = 65.0
MIN_TOP_MARGIN = 8.0


@dataclass
class SupplierMatchResult:
    """Structured supplier matching outcome."""

    partner_code: str | None
    partner_name: str | None
    match_status: str  # exact_reg_no | exact_name | exact_alias | fuzzy_high | fuzzy_uncertain | no_match
    match_score: float
    candidates: list[SupplierCandidate]
    reg_no_name_conflict: bool = False


def normalize_text(value: str | None) -> str:
    """Normalize Japanese company strings via NFKC + whitespace stripping + lowercase."""
    if not value:
        return ""
    norm = unicodedata.normalize("NFKC", value).strip().lower()
    return re.sub(r"\s+", "", norm)


def strip_legal_form(value: str) -> str:
    """Remove Japanese corporate entity markers for fuzzy core-name comparison."""
    norm = normalize_text(value)
    for token in LEGAL_ENTITY_TOKENS:
        norm = norm.replace(normalize_text(token), "")
    return norm


def normalize_reg_no(value: str | None) -> str:
    """Normalize Japanese qualified invoice registration numbers (e.g. T1010001000101)."""
    if not value:
        return ""
    norm = unicodedata.normalize("NFKC", value).upper().strip()
    return re.sub(r"[\s-]+", "", norm)


def _score_partner(
    extracted_name: str | None,
    extracted_reg_no: str | None,
    partner: PartnerInfo,
) -> tuple[float, str]:
    """Return (score 0-100, method) for a single candidate partner."""
    norm_reg = normalize_reg_no(extracted_reg_no)
    partner_reg = normalize_reg_no(partner.registration_no)

    if norm_reg and partner_reg and norm_reg == partner_reg:
        return 100.0, "exact_reg_no"

    norm_extracted = normalize_text(extracted_name)
    if not norm_extracted:
        return 0.0, "no_name"

    norm_partner = normalize_text(partner.name)
    if norm_extracted == norm_partner:
        return 100.0, "exact_name"

    for alias in partner.aliases:
        if norm_extracted == normalize_text(alias):
            return 98.0, "exact_alias"

    core_extracted = strip_legal_form(extracted_name or "")
    best_score = 0.0
    best_method = "fuzzy"

    for label, target in [("fuzzy_name", partner.name), *[("fuzzy_alias", a) for a in partner.aliases]]:
        norm_target = normalize_text(target)
        core_target = strip_legal_form(target)
        scores = [
            fuzz.WRatio(norm_extracted, norm_target),
            fuzz.ratio(norm_extracted, norm_target),
        ]
        if core_extracted and core_target:
            scores.append(fuzz.ratio(core_extracted, core_target))
            scores.append(fuzz.WRatio(core_extracted, core_target))
        candidate_score = max(scores)
        if candidate_score > best_score:
            best_score = candidate_score
            best_method = label

    return round(float(best_score), 2), best_method


def match_supplier(
    extracted_name: str | None,
    extracted_reg_no: str | None,
    partners: list[PartnerInfo],
) -> SupplierMatchResult:
    """Match extracted supplier info against accounting API partners without guessing uncertain matches."""
    if not partners:
        return SupplierMatchResult(
            partner_code=None,
            partner_name=None,
            match_status="no_match",
            match_score=0.0,
            candidates=[],
        )

    scored: list[tuple[PartnerInfo, float, str]] = []
    for partner in partners:
        score, method = _score_partner(extracted_name, extracted_reg_no, partner)
        scored.append((partner, score, method))

    scored.sort(key=lambda item: item[1], reverse=True)
    candidates = [
        SupplierCandidate(
            partner_code=p.partner_code,
            name=p.name,
            aliases=p.aliases,
            registration_no=p.registration_no,
            score=s,
            match_method=m,
        )
        for p, s, m in scored[:5]
    ]

    top_partner, top_score, top_method = scored[0]
    second_score = scored[1][1] if len(scored) > 1 else 0.0

    # Check if reg_no matched a partner whose name strongly contradicts extracted_name
    reg_no_name_conflict = False
    if top_method == "exact_reg_no" and extracted_name:
        name_only_score, _ = _score_partner(extracted_name, None, top_partner)
        if name_only_score < 55.0:
            reg_no_name_conflict = True

    if top_method in ("exact_reg_no", "exact_name", "exact_alias"):
        if reg_no_name_conflict:
            return SupplierMatchResult(
                partner_code=None,
                partner_name=None,
                match_status="fuzzy_uncertain",
                match_score=top_score,
                candidates=candidates,
                reg_no_name_conflict=True,
            )
        return SupplierMatchResult(
            partner_code=top_partner.partner_code,
            partner_name=top_partner.name,
            match_status=top_method,
            match_score=top_score,
            candidates=candidates,
        )

    if top_score >= HIGH_CONFIDENCE_THRESHOLD and (top_score - second_score) >= MIN_TOP_MARGIN:
        return SupplierMatchResult(
            partner_code=top_partner.partner_code,
            partner_name=top_partner.name,
            match_status="fuzzy_high",
            match_score=top_score,
            candidates=candidates,
        )

    if top_score >= UNCERTAIN_THRESHOLD:
        return SupplierMatchResult(
            partner_code=None,
            partner_name=None,
            match_status="fuzzy_uncertain",
            match_score=top_score,
            candidates=candidates,
        )

    return SupplierMatchResult(
        partner_code=None,
        partner_name=None,
        match_status="no_match",
        match_score=top_score,
        candidates=candidates,
    )
