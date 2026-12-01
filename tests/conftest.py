"""Fixture MOCK untuk automated testing saja.

Seluruh kode wilayah di sini SINTETIS (kab/kota 34.90 & 33.90 tidak ada di
Kepmendagri) dan nilai cuaca dibangkitkan secara deterministik. Data ini
tidak pernah dipakai oleh aplikasi produksi.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services.cache_service import TTLCache  # noqa: E402

DESCS = [
    ("Cerah", "Sunny"), ("Cerah Berawan", "Partly Cloudy"), ("Berawan", "Mostly Cloudy"),
    ("Berawan Tebal", "Overcast"), ("Hujan Ringan", "Light Rain"), ("Hujan Petir", "Thunderstorm"),
]


def make_bmkg_payload(adm4: str, start_local: datetime, desa: str = "Desa Uji", t_offset: float = 0.0,
                      lat: float = -7.75, lon: float = 110.49, days: int = 3) -> dict:
    cuaca = []
    for d in range(days):
        day = []
        for s in range(8):
            lt = start_local + timedelta(hours=24 * d + 3 * s)
            ut = lt - timedelta(hours=7)
            hour = lt.hour
            t = 23 + (7 if 9 <= hour <= 15 else 2 if 6 <= hour < 9 or 15 < hour <= 18 else 0) + t_offset
            desc = DESCS[(d * 8 + s) % len(DESCS)]
            day.append({
                "datetime": ut.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "t": t, "tcc": 20 + 10 * s, "tp": 0.0 if "Hujan" not in desc[0] else 1.2,
                "weather": 0, "weather_desc": desc[0], "weather_desc_en": desc[1],
                "wd_deg": 135, "wd": "SE", "wd_to": "NW", "ws": 8.5 + s, "hu": 70 + s * 2,
                "vs": 9000, "vs_text": "> 8 km", "time_index": f"{d}-{s}",
                "analysis_date": (start_local - timedelta(hours=7)).strftime("%Y-%m-%dT%H:%M:%S"),
                "image": "", "utc_datetime": ut.strftime("%Y-%m-%d %H:%M:%S"),
                "local_datetime": lt.strftime("%Y-%m-%d %H:%M:%S"),
            })
        cuaca.append(day)
    lokasi = {"adm1": adm4[:2], "adm2": adm4[:5], "adm3": adm4[:8], "adm4": adm4, "provinsi": "Uji",
              "kotkab": "Uji", "kecamatan": "Uji", "desa": desa, "lon": lon, "lat": lat, "timezone": "+0700"}
    return {"lokasi": lokasi, "data": [{"lokasi": lokasi, "cuaca": cuaca}]}


def make_openmeteo_payload(start_local: datetime, hours: int = 48) -> dict:
    times = [(start_local + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(hours)]
    codes = [0, 1, 2, 3, 61, 95]
    hourly = {
        "time": times,
        "temperature_2m": [24 + (h % 24 > 8 and h % 24 < 16) * 6 for h in range(hours)],
        "relative_humidity_2m": [75] * hours,
        "apparent_temperature": [27.0] * hours,
        "precipitation_probability": [60 if h % 24 in (14, 15, 16) else 10 for h in range(hours)],
        "precipitation": [1.5 if h % 24 in (14, 15, 16) else 0.0 for h in range(hours)],
        "rain": [0.0] * hours, "showers": [0.0] * hours,
        "weather_code": [codes[h % len(codes)] for h in range(hours)],
        "surface_pressure": [1008.5] * hours, "cloud_cover": [50] * hours,
        "visibility": [24000] * hours, "wind_speed_10m": [9.0] * hours,
        "wind_direction_10m": [135] * hours, "wind_gusts_10m": [18.0] * hours,
    }
    ndays = hours // 24
    days = [(start_local + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(ndays)]
    daily = {
        "time": days, "weather_code": [61] * ndays, "temperature_2m_max": [31.0] * ndays,
        "temperature_2m_min": [23.0] * ndays, "precipitation_sum": [4.5] * ndays,
        "precipitation_probability_max": [70] * ndays, "wind_speed_10m_max": [15.0] * ndays,
        "wind_gusts_10m_max": [30.0] * ndays,
    }
    return {
        "latitude": -7.75, "longitude": 110.5, "elevation": 150.0, "timezone": "Asia/Jakarta",
        "generationtime_ms": 1.0,
        "hourly_units": {"temperature_2m": "°C", "wind_speed_10m": "km/h"},
        "hourly": hourly, "daily_units": {}, "daily": daily,
    }


@pytest.fixture
def mem_cache(tmp_path):
    return TTLCache(directory=tmp_path, use_disk=False)


@pytest.fixture
def no_sleep():
    return lambda s: None
