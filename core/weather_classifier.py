"""Klasifikasi kondisi cuaca ke kategori ikon yang konsisten.

BMKG diklasifikasikan dari teks deskripsi (weather_desc / weather_desc_en)
agar tidak bergantung pada tabel kode yang dapat berubah. Open-Meteo memakai
kode cuaca WMO 4677 sesuai dokumentasi Open-Meteo.
"""
from __future__ import annotations

import math

# kategori -> (label Indonesia, nama ikon siang, nama ikon malam, tingkat basah 0-3)
CATEGORIES = {
    "clear": ("Cerah", "clear-day", "clear-night", 0),
    "partly": ("Cerah Berawan", "partly-day", "partly-night", 0),
    "cloudy": ("Berawan", "cloudy", "cloudy", 0),
    "overcast": ("Berawan Tebal", "overcast", "overcast", 0),
    "haze": ("Udara Kabur / Asap", "haze", "haze", 0),
    "fog": ("Kabut", "fog", "fog", 0),
    "drizzle": ("Gerimis", "drizzle", "drizzle", 1),
    "rain_light": ("Hujan Ringan", "rain", "rain", 1),
    "rain": ("Hujan Sedang", "rain", "rain", 2),
    "rain_heavy": ("Hujan Lebat", "heavy-rain", "heavy-rain", 3),
    "thunder": ("Hujan Petir", "thunder", "thunder", 3),
    "unknown": ("Tidak diketahui", "cloudy", "cloudy", 0),
}
RAIN_CATEGORIES = {"drizzle", "rain_light", "rain", "rain_heavy", "thunder"}

# Urutan pencocokan penting: yang lebih spesifik lebih dulu.
_KEYWORDS = [
    ("thunder", ["petir", "thunder", "badai"]),
    ("rain_heavy", ["hujan lebat", "heavy rain", "hujan sangat lebat", "hujan ekstrem"]),
    ("rain", ["hujan sedang", "moderate rain"]),
    ("drizzle", ["gerimis", "drizzle"]),
    ("rain_light", ["hujan ringan", "light rain", "hujan lokal", "isolated", "local rain", "hujan"]),
    ("fog", ["kabut", "fog", "mist"]),
    ("haze", ["udara kabur", "haze", "asap", "smoke"]),
    ("overcast", ["berawan tebal", "overcast", "mostly cloudy"]),
    ("partly", ["cerah berawan", "partly cloudy", "mostly clear"]),
    ("cloudy", ["berawan", "cloudy"]),
    ("clear", ["cerah", "clear", "sunny"]),
]


def classify_text(desc_id: str | None, desc_en: str | None = None) -> str:
    text = " ".join(str(x) for x in (desc_id, desc_en) if x and not (isinstance(x, float) and math.isnan(x)))
    text = text.lower()
    if not text.strip():
        return "unknown"
    for cat, words in _KEYWORDS:
        if any(w in text for w in words):
            return cat
    return "unknown"


# WMO weather interpretation codes (dokumentasi Open-Meteo)
_WMO = {
    0: "clear", 1: "partly", 2: "cloudy", 3: "overcast",
    45: "fog", 48: "fog",
    51: "drizzle", 53: "drizzle", 55: "drizzle", 56: "drizzle", 57: "drizzle",
    61: "rain_light", 63: "rain", 65: "rain_heavy", 66: "rain_light", 67: "rain_heavy",
    71: "unknown", 73: "unknown", 75: "unknown", 77: "unknown",
    80: "rain_light", 81: "rain", 82: "rain_heavy",
    85: "unknown", 86: "unknown",
    95: "thunder", 96: "thunder", 99: "thunder",
}
_WMO_DESC = {
    0: "Cerah", 1: "Sebagian besar cerah", 2: "Berawan sebagian", 3: "Berawan tebal",
    45: "Kabut", 48: "Kabut beku", 51: "Gerimis ringan", 53: "Gerimis sedang", 55: "Gerimis lebat",
    61: "Hujan ringan", 63: "Hujan sedang", 65: "Hujan lebat", 80: "Hujan lokal ringan",
    81: "Hujan lokal sedang", 82: "Hujan lokal lebat", 95: "Hujan petir",
    96: "Hujan petir disertai es", 99: "Hujan petir disertai es lebat",
}


def classify_wmo(code) -> tuple[str, str]:
    try:
        c = int(code)
    except (TypeError, ValueError):
        return "unknown", "Tidak diketahui"
    cat = _WMO.get(c, "unknown")
    return cat, _WMO_DESC.get(c, CATEGORIES[cat][0])


def label(cat: str) -> str:
    return CATEGORIES.get(cat, CATEGORIES["unknown"])[0]


def icon_name(cat: str, is_night: bool = False) -> str:
    c = CATEGORIES.get(cat, CATEGORIES["unknown"])
    return c[2] if is_night else c[1]


def wetness(cat: str) -> int:
    return CATEGORIES.get(cat, CATEGORIES["unknown"])[3]


def is_night(hour: int) -> bool:
    return hour >= 18 or hour < 6


def compass_id(deg) -> str:
    try:
        d = float(deg)
    except (TypeError, ValueError):
        return "-"
    if math.isnan(d):
        return "-"
    names = ["Utara", "Timur Laut", "Timur", "Tenggara", "Selatan", "Barat Daya", "Barat", "Barat Laut"]
    return names[int(((d % 360) + 22.5) // 45) % 8]


_BMKG_WD = {"N": "Utara", "NE": "Timur Laut", "E": "Timur", "SE": "Tenggara", "S": "Selatan",
            "SW": "Barat Daya", "W": "Barat", "NW": "Barat Laut", "NNE": "Utara-Timur Laut",
            "ENE": "Timur-Timur Laut", "ESE": "Timur-Tenggara", "SSE": "Selatan-Tenggara",
            "SSW": "Selatan-Barat Daya", "WSW": "Barat-Barat Daya", "WNW": "Barat-Barat Laut",
            "NNW": "Utara-Barat Laut", "VARIABLE": "Berubah-ubah", "CALM": "Tenang"}


def wind_dir_id(code) -> str:
    if code is None or (isinstance(code, float) and math.isnan(code)):
        return "-"
    return _BMKG_WD.get(str(code).upper().strip(), str(code))
