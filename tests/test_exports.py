"""Uji end-to-end pipeline (API di-mock) + ekspor CSV/Excel/PDF + HTML komponen."""
import io
from datetime import date, datetime, time

import openpyxl
import pytest

from core.pipeline import AnalysisRequest, run_analysis
from exports.csv_export import build_csv
from exports.excel_export import build_excel
from exports.pdf_export import build_pdf
from services import bmkg_service, openmeteo_service, warning_service
from services.bmkg_service import DesaForecast, parse_forecast
from services.openmeteo_service import OpenMeteoForecast, parse_forecast as om_parse
from services.region_service import RegionRepository, build_hierarchy, parse_wilayah_sql
from services.warning_service import WarningResult
from tests.conftest import make_bmkg_payload, make_openmeteo_payload
from tests.test_regions import SAMPLE_SQL, _patched_expected


@pytest.fixture
def bundle_factory(monkeypatch, tmp_path):
    _patched_expected(monkeypatch)
    repo = RegionRepository(build_hierarchy(parse_wilayah_sql(SAMPLE_SQL, "34"), {"name": "uji"}))
    # jangan menulis config/regions.json saat pengujian
    monkeypatch.setattr(RegionRepository, "update_desa_coords",
                        lambda self, k, c, save=True, path=None: _orig_update(self, k, c, save=False))

    def fake_many(codes, force=False, progress=None, **kw):
        out = []
        for i, c in enumerate(codes):
            if c.endswith("2002"):
                out.append(DesaForecast(c, False, error="HTTP 500 (setelah 3 percobaan)"))
                continue
            lok, df = parse_forecast(make_bmkg_payload(c, datetime(2026, 12, 1, 1), lat=-7.75 - i * 0.01))
            out.append(DesaForecast(c, True, df, lok, fetched_at=datetime(2026, 12, 1, 8)))
            if progress:
                progress(i + 1, len(codes), c)
        return out

    def fake_om(lat, lon, force=False, **kw):
        h, d, m, u = om_parse(make_openmeteo_payload(datetime(2026, 12, 1), hours=24 * 7))
        return OpenMeteoForecast(True, h, d, m, u, fetched_at=datetime(2026, 12, 1, 8))

    monkeypatch.setattr(bmkg_service, "fetch_many", fake_many)
    monkeypatch.setattr(openmeteo_service, "fetch_forecast", fake_om)
    monkeypatch.setattr(warning_service, "check_warnings",
                        lambda *a, **k: WarningResult(status="ok", message=warning_service.NO_WARNING_TEXT,
                                                      checked_at=datetime(2026, 12, 1, 8)))

    def make(day=date(2026, 12, 1), start=time(6), end=time(18), alt=True):
        return run_analysis(AnalysisRequest(day, start, end, "34.90", "34.90.01", alt), repo)
    return make


_orig_update = RegionRepository.update_desa_coords


def test_pipeline_bmkg_inside_horizon(bundle_factory):
    b = bundle_factory()
    assert b.source == "BMKG"
    assert b.agg.success == 1 and b.agg.total == 2 and b.agg.failed[0]["adm4"] == "34.90.01.2002"
    assert [t.hour for t in b.window["time"]] == [7, 10, 13, 16]
    assert b.point is not None and b.analysis.ok
    assert len(b.weekly) == 7


def test_pipeline_openmeteo_outside_horizon(bundle_factory):
    b = bundle_factory(day=date(2026, 12, 6))
    assert b.source == "Open-Meteo" and b.window["interval_h"].iloc[0] == 1
    assert len(b.window) == 13


def test_pipeline_no_alt_outside_horizon(bundle_factory):
    b = bundle_factory(day=date(2026, 12, 6), alt=False)
    assert b.source is None and b.window.empty and not b.analysis.ok


def test_csv_export(bundle_factory):
    data = build_csv(bundle_factory()).decode("utf-8-sig")
    assert "Sumber: BMKG — Prakiraan Resmi" in data
    assert "Waktu (WIB)" in data and "2026-12-01 07:00" in data


def test_excel_export(bundle_factory):
    wb = openpyxl.load_workbook(io.BytesIO(build_excel(bundle_factory())))
    assert {"Prakiraan", "Ringkasan", "Mingguan", "Desa", "Peringatan", "Metodologi"} <= set(wb.sheetnames)
    desa = list(wb["Desa"].values)
    assert any("GAGAL" in str(r[-1]) for r in desa[1:])


def test_pdf_export(bundle_factory):
    pdf = build_pdf(bundle_factory())
    assert pdf[:5] == b"%PDF-" and len(pdf) > 3000


def test_pdf_export_without_data(bundle_factory):
    pdf = build_pdf(bundle_factory(day=date(2026, 12, 6), alt=False))
    assert pdf[:5] == b"%PDF-"


def test_component_html_builders(bundle_factory):
    from components import forecast_cards, overview_panel, sidebar, warning_panel, weather_metrics
    b = bundle_factory()
    assert forecast_cards.cards_html(b.window).count('class="fc-card') == 4
    row = overview_panel.pick_slot(b.window)
    om_row = overview_panel.supplementary(b.om_hourly, row["time"])
    hero = overview_panel.hero_html(row, b.source, om_row)
    assert "via Open-Meteo" in hero          # tekanan dari Open-Meteo diberi label
    assert "Tidak tersedia" not in hero
    hero_no_om = overview_panel.hero_html(row, b.source, None)
    assert hero_no_om.count("Tidak tersedia") == 2   # tekanan & real feel tidak dikarang
    assert "Suhu Tertinggi" in weather_metrics.extremes_html(b.analysis)
    assert "Tidak ditemukan peringatan dini" in warning_panel.warnings_html(b.warnings)
    assert "1 dari 2 desa" in sidebar.source_info_html(b)
    assert forecast_cards.weekly_cards_html(b.weekly).count("wk-card") == 7
