"""Konfigurasi global aplikasi Weather Intelligence."""
from __future__ import annotations

from pathlib import Path
from zoneinfo import ZoneInfo

# ---------------------------------------------------------------------------
# Identitas aplikasi
# ---------------------------------------------------------------------------
APP_NAME = "WEATHER INTELLIGENCE"
APP_SUBTITLE = "Weather Forecast & Meteorological Analysis — Yogyakarta Region"
APP_VERSION = "1.0.0"

TIMEZONE_NAME = "Asia/Jakarta"
TZ = ZoneInfo(TIMEZONE_NAME)

# ---------------------------------------------------------------------------
# Path
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
ASSETS_DIR = BASE_DIR / "assets"
WEATHER_ICON_DIR = ASSETS_DIR / "weather"
UI_ICON_DIR = ASSETS_DIR / "icons"
CSS_PATH = ASSETS_DIR / "style.css"
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
REGIONS_PATH = CONFIG_DIR / "regions.json"

# ---------------------------------------------------------------------------
# Wilayah
# ---------------------------------------------------------------------------
PROVINCE_CODE = "34"
PROVINCE_NAME = "Daerah Istimewa Yogyakarta"
# Kode kabupaten/kota DIY menurut Kepmendagri (dipakai untuk VALIDASI dataset
# yang diunduh, bukan sebagai sumber data wilayah).
EXPECTED_KABKOTA_CODES = {"34.01", "34.02", "34.03", "34.04", "34.71"}
DEFAULT_KABKOTA_CODE = "34.04"          # Kabupaten Sleman
DEFAULT_KECAMATAN_NAME = "Prambanan"    # Prambanan, Sleman (BUKAN Prambanan, Klaten 33.10)
# Rentang wajar jumlah desa/kelurahan DIY untuk pemeriksaan kewajaran dataset.
EXPECTED_DESA_RANGE = (400, 480)

# Sumber dataset kode wilayah administrasi (Kepmendagri), diurutkan prioritas.
# Repositori cahyadsn/wilayah menerbitkan dump SQL resmi Kepmendagri.
REGION_DATASET_SOURCES = [
    {
        "name": "cahyadsn/wilayah — db/wilayah.sql (Kepmendagri No 300.2.2-2138 Tahun 2025)",
        "url": "https://raw.githubusercontent.com/cahyadsn/wilayah/master/db/wilayah.sql",
    },
    {
        "name": "cahyadsn/wilayah — db/archive/wilayah_2023.sql (Kepmendagri No 100.1.1-6117 Tahun 2022)",
        "url": "https://raw.githubusercontent.com/cahyadsn/wilayah/master/db/archive/wilayah_2023.sql",
    },
]

# ---------------------------------------------------------------------------
# API BMKG
# ---------------------------------------------------------------------------
BMKG_FORECAST_URL = "https://api.bmkg.go.id/publik/prakiraan-cuaca"
BMKG_DOC_URL = "https://data.bmkg.go.id/prakiraan-cuaca/"
BMKG_RATE_LIMIT_PER_MIN = 55          # batas resmi 60/menit/IP; disisakan margin
BMKG_HORIZON_DAYS = 3
BMKG_FORECAST_TTL_SEC = 60 * 60       # data diperbarui 2x sehari; cache 1 jam
BMKG_MAX_WORKERS = 4

BMKG_WARNING_LIST_URLS = {
    "id": [
        "https://www.bmkg.go.id/alerts/nowcast/id",
        "https://www.bmkg.go.id/alerts/nowcast/id/rss.xml",
    ],
    "en": [
        "https://www.bmkg.go.id/alerts/nowcast/en",
        "https://www.bmkg.go.id/alerts/nowcast/en/rss.xml",
    ],
}
BMKG_WARNING_DETAIL_URL = "https://www.bmkg.go.id/alerts/nowcast/{lang}/{code}_alert.xml"
BMKG_WARNING_DOC_URL = "https://data.bmkg.go.id/peringatan-dini-cuaca/"
BMKG_WARNING_TTL_SEC = 10 * 60

# ---------------------------------------------------------------------------
# API Open-Meteo
# ---------------------------------------------------------------------------
OPENMETEO_URL = "https://api.open-meteo.com/v1/forecast"
OPENMETEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
OPENMETEO_DOC_URL = "https://open-meteo.com/en/docs"
OPENMETEO_HORIZON_DAYS = 16
OPENMETEO_TTL_SEC = 30 * 60
OPENMETEO_ARCHIVE_TTL_SEC = 24 * 60 * 60
OPENMETEO_MODEL = "best_match"
OPENMETEO_HOURLY = [
    "temperature_2m",
    "relative_humidity_2m",
    "apparent_temperature",
    "precipitation_probability",
    "precipitation",
    "rain",
    "showers",
    "weather_code",
    "surface_pressure",
    "cloud_cover",
    "visibility",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
]
OPENMETEO_DAILY = [
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "precipitation_probability_max",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
]
OPENMETEO_ARCHIVE_YEARS = 10

# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
HTTP_TIMEOUT = (6, 20)    # (connect, read) detik
HTTP_RETRIES = 3
HTTP_BACKOFF = 1.5
HTTP_USER_AGENT = f"WeatherIntelligence/{APP_VERSION} (+streamlit; edukasi/riset)"
REFRESH_MIN_INTERVAL_SEC = 90   # tombol refresh tidak boleh memaksa ambil ulang lebih cepat dari ini

# ---------------------------------------------------------------------------
# Label sumber
# ---------------------------------------------------------------------------
SOURCE_BMKG = "BMKG"
SOURCE_OPENMETEO = "Open-Meteo"
SOURCE_LABELS = {
    SOURCE_BMKG: "BMKG — Prakiraan Resmi",
    SOURCE_OPENMETEO: "Open-Meteo — Prakiraan Model Global",
}

# ---------------------------------------------------------------------------
# Palet warna (sinkron dengan assets/style.css)
# ---------------------------------------------------------------------------
COLORS = {
    "bg": "#F5F6F8",
    "card": "#FFFFFF",
    "text": "#202A35",
    "muted": "#8A929B",
    "blue": "#4C9BDD",
    "blue_light": "#DCEEFF",
    "sun": "#F5B52E",
    "warn_yellow": "#F2C94C",
    "warn_orange": "#F2994A",
    "warn_red": "#EB5757",
    "border": "#E6E9EE",
}
