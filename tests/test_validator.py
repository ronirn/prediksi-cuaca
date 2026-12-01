from datetime import date, datetime, time

from config.settings import TZ
from core.aggregation import aggregate
from core.validator import choose_source, validate_inputs
from services.bmkg_service import DesaForecast, parse_forecast
from services.region_service import RegionRepository, build_hierarchy, parse_wilayah_sql
from tests.conftest import make_bmkg_payload
from tests.test_regions import SAMPLE_SQL, _patched_expected

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=TZ)


def _repo(monkeypatch):
    _patched_expected(monkeypatch)
    return RegionRepository(build_hierarchy(parse_wilayah_sql(SAMPLE_SQL, "34"), {"name": "uji"}))


def test_rejects_past_date():
    v = validate_inputs(date(2026, 11, 30), time(6), time(9), "34.90", "34.90.01", now=NOW)
    assert any("masa lalu" in e for e in v.errors)


def test_rejects_end_before_start():
    v = validate_inputs(date(2026, 12, 2), time(12), time(9), "34.90", "34.90.01", now=NOW)
    assert any("Jam selesai" in e for e in v.errors)


def test_rejects_passed_range_today():
    v = validate_inputs(date(2026, 12, 1), time(3), time(6), "34.90", "34.90.01", now=NOW)
    assert any("sudah lewat" in e for e in v.errors)


def test_horizon_limits():
    v = validate_inputs(date(2026, 12, 20), time(6), time(9), "34.90", "34.90.01", allow_alt=True, now=NOW)
    assert any("horizon" in e for e in v.errors)
    v = validate_inputs(date(2026, 12, 5), time(6), time(9), "34.90", "34.90.01", allow_alt=False, now=NOW)
    assert any("BMKG" in e for e in v.errors)
    v = validate_inputs(date(2026, 12, 5), time(6), time(9), "34.90", "34.90.01", allow_alt=True, now=NOW)
    assert v.ok and v.warnings


def test_kecamatan_must_match_kabupaten(monkeypatch):
    repo = _repo(monkeypatch)
    ok = validate_inputs(date(2026, 12, 2), time(6), time(9), "34.90", "34.90.01", repo=repo, now=NOW)
    assert ok.ok
    bad = validate_inputs(date(2026, 12, 2), time(6), time(9), "34.91", "34.90.01", repo=repo, now=NOW)
    assert any("tidak sesuai" in e for e in bad.errors)


def _bm():
    lokasi, df = parse_forecast(make_bmkg_payload("34.90.01.2001", datetime(2026, 12, 1, 1, 0)))
    return aggregate([DesaForecast("34.90.01.2001", True, df, lokasi)]).df


def test_choose_source_prefers_bmkg_inside_horizon():
    d = choose_source(date(2026, 12, 2), time(6), time(12), _bm(), allow_alt=True, om_available=True)
    assert d.source == "BMKG" and "Resmi" in d.label


def test_choose_source_falls_back_to_openmeteo():
    d = choose_source(date(2026, 12, 8), time(6), time(12), _bm(), allow_alt=True, om_available=True)
    assert d.source == "Open-Meteo" and "Model Global" in d.label


def test_choose_source_without_alt_reports_unavailable():
    d = choose_source(date(2026, 12, 8), time(6), time(12), _bm(), allow_alt=False, om_available=False)
    assert d.source is None and "tidak tersedia" in d.reason
