"""Unit tests for Japanese date conversion and RapidFuzz supplier matching."""

from backend.date_utils import parse_japanese_date
from backend.supplier_matcher import match_supplier
from tests.conftest import SAMPLE_PARTNERS


class TestJapaneseDateParser:
    def test_parses_western_japanese_and_slash_dates(self):
        assert parse_japanese_date("2026年1月7日") == "2026-01-07"
        assert parse_japanese_date("2026/01/18") == "2026-01-18"
        assert parse_japanese_date("2026-02-28") == "2026-02-28"
        assert parse_japanese_date("２０２６年２月２０日") == "2026-02-20"

    def test_parses_wareki_dates(self):
        assert parse_japanese_date("令和8年2月5日") == "2026-02-05"
        assert parse_japanese_date("令和8年3月31日") == "2026-03-31"
        assert parse_japanese_date("令和元年5月1日") == "2019-05-01"
        assert parse_japanese_date("平成31年4月30日") == "2019-04-30"
        assert parse_japanese_date("R8.2.5") == "2026-02-05"

    def test_rejects_invalid_calendar_dates(self):
        assert parse_japanese_date("2026-02-30") is None
        assert parse_japanese_date("令和8年13月1日") is None
        assert parse_japanese_date("not a date") is None
        assert parse_japanese_date(None) is None


class TestSupplierMatching:
    def test_matches_by_exact_registration_no(self):
        res = match_supplier("株式会社山田製作所", "T1010001000101", SAMPLE_PARTNERS)
        assert res.partner_code == "P-1001"
        assert res.match_status == "exact_reg_no"
        assert res.match_score == 100.0

    def test_matches_by_exact_alias(self):
        res = match_supplier("ヤマダ製作所", None, SAMPLE_PARTNERS)
        assert res.partner_code == "P-1001"
        assert res.match_status == "exact_alias"

    def test_matches_fuzzy_high_confidence(self):
        res = match_supplier("株式会社 東京フーズ", None, SAMPLE_PARTNERS)
        assert res.partner_code == "P-1003"
        assert res.match_status in ("exact_alias", "fuzzy_high")

    def test_does_not_auto_select_uncertain_or_unregistered_supplier(self):
        res = match_supplier("新星ロジスティクス株式会社", "T9090009000909", SAMPLE_PARTNERS)
        assert res.partner_code is None
        assert res.match_status == "no_match"

    def test_flags_conflict_between_reg_no_and_name(self):
        res = match_supplier("まったく別の会社", "T1010001000101", SAMPLE_PARTNERS)
        assert res.partner_code is None
        assert res.match_status == "fuzzy_uncertain"
        assert res.reg_no_name_conflict is True
