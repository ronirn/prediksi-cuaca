from datetime import datetime

import pandas as pd

from core.aggregation import aggregate
from services.bmkg_service import DesaForecast, parse_forecast
from tests.conftest import make_bmkg_payload

START = datetime(2026, 12, 1, 1, 0)


def _ok(code, offset, lat):
    lokasi, df = parse_forecast(make_bmkg_payload(code, START, desa=f"Desa {code[-1]}", t_offset=offset, lat=lat))
    return DesaForecast(adm4=code, ok=True, df=df, lokasi=lokasi, fetched_at=datetime.now())


def test_aggregate_statistics_and_completeness():
    results = [
        _ok("34.90.01.2001", 0.0, -7.75),
        _ok("34.90.01.2002", 2.0, -7.76),
        DesaForecast(adm4="34.90.01.2003", ok=False, error="HTTP 404 dari server"),
    ]
    agg = aggregate(results, {"34.90.01.2003": "Desa Gagal"})
    assert agg.total == 3 and agg.success == 2
    assert round(agg.completeness, 1) == 66.7
    assert agg.failed == [{"adm4": "34.90.01.2003", "desa": "Desa Gagal", "error": "HTTP 404 dari server"}]
    row = agg.df.iloc[0]
    assert row["temp"] == 24.0          # (23 + 25)/2 untuk slot 01.00
    assert row["temp_min"] == 23.0 and row["temp_max"] == 25.0
    assert row["n_desa"] == 2
    assert row["source"] == "BMKG"
    assert pd.isna(row["precip_prob"]) and pd.isna(row["pressure"])
    assert len(agg.df) == 24
    assert set(agg.coords) == {"34.90.01.2001", "34.90.01.2002"}


def test_aggregate_dominant_category_and_distribution():
    a = _ok("34.90.01.2001", 0, -7.75)
    b = _ok("34.90.01.2002", 0, -7.76)
    c = _ok("34.90.01.2003", 0, -7.77)
    c.df.loc[0, "weather_desc"] = "Hujan Lebat"
    c.df.loc[0, "weather_desc_en"] = "Heavy Rain"
    agg = aggregate([a, b, c])
    first = agg.df.iloc[0]
    assert first["category"] == "clear"
    assert "Cerah 67%" in first["category_dist"] and "Hujan Lebat 33%" in first["category_dist"]


def test_aggregate_all_failed_returns_empty():
    agg = aggregate([DesaForecast(adm4="x", ok=False, error="e")])
    assert agg.df.empty and agg.success == 0 and agg.completeness == 0
