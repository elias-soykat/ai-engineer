"""Deterministic Japanese date normalization (Gregorian & Wareki -> YYYY-MM-DD)."""

from datetime import date
import re
import unicodedata


ERA_BASE_YEAR = {
    "令和": 2018,  # 令和1年 / 元年 = 2019
    "平成": 1988,  # 平成1年 / 元年 = 1989
    "昭和": 1925,  # 昭和1年 / 元年 = 1926
    "大正": 1911,  # 大正1年 / 元年 = 1912
    "R": 2018,
    "H": 1988,
    "S": 1925,
    "T": 1911,
}

ISO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
SLASH_RE = re.compile(r"^(\d{4})[/.](\d{1,2})[/.](\d{1,2})$")
JP_WESTERN_RE = re.compile(r"^(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日?$")
WAREKI_RE = re.compile(r"^(令和|平成|昭和|大正)\s*(元|\d{1,2})年\s*(\d{1,2})月\s*(\d{1,2})日?$")
WAREKI_SHORT_RE = re.compile(r"^([RHST])\s*(\d{1,2})[./-](\d{1,2})[./-](\d{1,2})$", re.IGNORECASE)


def _safe_iso(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def parse_japanese_date(raw: str | None) -> str | None:
    """Convert Japanese Western or Wareki date strings into YYYY-MM-DD, or return None."""
    if not raw:
        return None

    text = unicodedata.normalize("NFKC", raw).strip()
    text = re.sub(r"\s+", "", text)
    # Strip trailing day-of-week markers like (水) or （水）
    text = re.sub(r"\([^)]*\)$", "", text)

    for pattern in (ISO_RE, SLASH_RE, JP_WESTERN_RE):
        match = pattern.match(text)
        if match:
            year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
            return _safe_iso(year, month, day)

    match = WAREKI_RE.match(text)
    if match:
        era, year_token, month_s, day_s = match.groups()
        era_year = 1 if year_token == "元" else int(year_token)
        if era_year < 1:
            return None
        year = ERA_BASE_YEAR[era] + era_year
        return _safe_iso(year, int(month_s), int(day_s))

    match = WAREKI_SHORT_RE.match(text)
    if match:
        era, year_s, month_s, day_s = match.groups()
        era_year = int(year_s)
        if era_year < 1:
            return None
        year = ERA_BASE_YEAR[era.upper()] + era_year
        return _safe_iso(year, int(month_s), int(day_s))

    return None
