from datetime import date, datetime, time

from core.aggregation import aggregate
from core.data_processor import (
    build_weekly,
    daily_summary,
    filter_window,
    normalize_openmeteo,
    to_export_frame,
)
from core.weather_analyzer import analyze
from core.weather_classifier import classify_text, classify_wmo, compass_id, icon_name
from services.bmkg_service import DesaForecast, parse_forecast
from services.openmeteo_service import parse_forecast as om_parse
from tests.conftest import make_bmkg_payload, make_openmeteo_payload

START = datetime(2026, 12, 1, 1, 0)


def _bmkg_df():
    lokasi, df = parse_forecast(make_bmkg_payload("34.90.01.2001", START))
    return aggregate([DesaForecast("34.90.01.2001", True, df, lokasi)]).df


def test_filter_window_exact_slots():
    df = _bmkg_df()
    sub, approx = filter_window(df, date(2026, 12, 1), time(6, 0), time(15, 0))
    assert not approx
    assert [t.hour for t in sub["time"]] == [7, 10, 13]


def test_filter_window_narrow_range_uses_preceding_slot():
    df = _bmkg_df()
    sub, approx = filter_window(df, date(2026, 12, 1), time(11, 0), time(12, 0))
    assert approx and [t.hour for t in sub["time"]] == [10]


def test_filter_window_outside_data():
    sub, approx = filter_window(_bmkg_df(), date(2026, 12, 10), time(0, 0), time(23, 0))
    assert sub.empty


def test_timezone_conversion_from_utc():
    df = _bmkg_df()
    assert df["time"].iloc[0].utcoffset().total_seconds() == 7 * 3600
    assert df["time"].iloc[0].hour == 1


def test_classifier_text_and_wmo():
    assert classify_text("Hujan Petir", "Thunderstorm") == "thunder"
    assert classify_text("Cerah Berawan", None) == "partly"
    assert classify_text("Berawan Tebal") == "overcast"
    assert classify_text("Udara Kabur") == "haze"
    assert classify_text(None, None) == "unknown"
    assert classify_wmo(63)[0] == "rain"
    assert classify_wmo(None)[0] == "unknown"
    assert icon_name("clear", is_night=True) == "clear-night"
    assert compass_id(135) == "Tenggara"


def test_daily_summary_and_weekly_labels_sources():
    bm = _bmkg_df()
    hourly, daily, _, _ = om_parse(make_openmeteo_payload(datetime(2026, 12, 1), hours=24 * 7))
    weekly = build_weekly(bm, daily, date(2026, 12, 1), allow_alt=True)
    assert len(weekly) == 7
    # 01/12 dan 02/12 tercakup penuh BMKG (8 slot)
    assert list(weekly["source"][:2]) == ["BMKG", "BMKG"]
    assert set(weekly["source"][3:]) == {"Open-Meteo"}
    weekly_no_alt = build_weekly(bm, daily, date(2026, 12, 1), allow_alt=False)
    assert set(weekly_no_alt["source"]) == {"BMKG"} and len(weekly_no_alt) == 3
    ds = daily_summary(bm)
    assert ds.iloc[0]["temp_max"] == 30.0


def test_analyze_produces_data_driven_narrative():
    om = normalize_openmeteo(om_parse(make_openmeteo_payload(datetime(2026, 12, 1)))[0])
    sub, _ = filter_window(om, date(2026, 12, 1), time(6, 0), time(20, 0))
    a = analyze(sub, "Uji", "Open-Meteo")
    assert a.ok
    assert a.extremes["max"] == 30 and a.extremes["min"] == 24
    assert any("14.00" in p for p in a.rain_periods)
    assert "Uji" in a.narrative[0]
    assert a.good_periods


def test_analyze_empty():
    a = analyze(normalize_openmeteo(None), "Uji", "BMKG")
    assert not a.ok


def test_export_frame_labels():
    out = to_export_frame(_bmkg_df())
    assert "Waktu (WIB)" in out.columns and "Suhu (°C)" in out.columns
    assert "Prob. Hujan (%)" not in out.columns   # kolom kosong dibuang, tidak diisi angka palsu
