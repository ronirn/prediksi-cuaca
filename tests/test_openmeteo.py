from datetime import date, datetime

import pytest

from config.settings import OPENMETEO_HOURLY
from core.data_processor import normalize_openmeteo
from services.openmeteo_service import (
    OpenMeteoParseError,
    build_params,
    fetch_forecast,
    fetch_month_history,
    parse_forecast,
)
from services.http_client import ApiError
from tests.conftest import make_openmeteo_payload

START = datetime(2026, 12, 1, 0, 0)


def test_build_params_contains_required_settings():
    p = build_params(-7.7512345, 110.4954321)
    assert p["timezone"] == "Asia/Jakarta"
    assert p["forecast_days"] == 16
    assert p["temperature_unit"] == "celsius"
    assert p["wind_speed_unit"] == "kmh"
    assert p["precipitation_unit"] == "mm"
    assert set(p["hourly"].split(",")) == set(OPENMETEO_HOURLY)
    assert p["latitude"] == -7.7512


def test_parse_forecast_hourly_and_daily():
    hourly, daily, meta, units = parse_forecast(make_openmeteo_payload(START))
    assert len(hourly) == 48 and len(daily) == 2
    assert str(hourly["time"].dt.tz) == "Asia/Jakarta"
    assert meta["latitude"] == -7.75 and meta["model"] == "best_match"


def test_parse_rejects_inconsistent_arrays():
    p = make_openmeteo_payload(START)
    p["hourly"]["temperature_2m"] = p["hourly"]["temperature_2m"][:-1]
    with pytest.raises(OpenMeteoParseError):
        parse_forecast(p)


def test_parse_rejects_wrong_units():
    p = make_openmeteo_payload(START)
    p["hourly_units"]["temperature_2m"] = "°F"
    with pytest.raises(OpenMeteoParseError):
        parse_forecast(p)


def test_parse_reports_api_error_reason():
    with pytest.raises(OpenMeteoParseError, match="Latitude"):
        parse_forecast({"error": True, "reason": "Latitude must be in range"})


def test_fetch_forecast_handles_failure(mem_cache):
    def getter(url, params=None, **kw):
        raise ApiError("Gagal terhubung: ConnectionError (setelah 3 percobaan)")

    r = fetch_forecast(-7.75, 110.5, cache=mem_cache, getter=getter)
    assert not r.ok and "Gagal terhubung" in r.error


def test_fetch_forecast_success_and_normalize(mem_cache):
    r = fetch_forecast(-7.75, 110.5, cache=mem_cache, getter=lambda u, params=None, **k: make_openmeteo_payload(START))
    assert r.ok and not r.from_cache
    df = normalize_openmeteo(r.hourly)
    assert (df["source"] == "Open-Meteo").all()
    assert df["interval_h"].iloc[0] == 1
    assert df.loc[4, "category"] == "rain_light" and df.loc[5, "category"] == "thunder"
    assert df["visibility_text"].iloc[0] == "24.0 km"
    r2 = fetch_forecast(-7.75, 110.5, cache=mem_cache, getter=lambda *a, **k: pytest.fail("harus dari cache"))
    assert r2.from_cache


def test_month_history_uses_complete_past_years(mem_cache):
    captured = {}

    def getter(url, params=None, **kw):
        captured.update(params)
        import pandas as pd
        days = pd.date_range(params["start_date"], params["end_date"], freq="D")
        return {"daily": {
            "time": [d.strftime("%Y-%m-%d") for d in days],
            "temperature_2m_max": [31.0] * len(days), "temperature_2m_min": [23.0] * len(days),
            "temperature_2m_mean": [27.0] * len(days),
            "precipitation_sum": [2.0 if d.day % 2 else 0.0 for d in days]}}

    h = fetch_month_history(-7.75, 110.5, 12, today=date(2026, 11, 30), years=3, cache=mem_cache, getter=getter)
    assert h.ok
    assert captured["end_date"] == "2025-12-31" and captured["start_date"] == "2023-01-01"
    assert h.years == [2023, 2024, 2025]
    assert h.summary["rainy_days_mean"] == 16
