"""Integrasi Open-Meteo (prakiraan model global hingga 16 hari + arsip historis)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from config.settings import (
    OPENMETEO_ARCHIVE_TTL_SEC,
    OPENMETEO_ARCHIVE_URL,
    OPENMETEO_ARCHIVE_YEARS,
    OPENMETEO_DAILY,
    OPENMETEO_HORIZON_DAYS,
    OPENMETEO_HOURLY,
    OPENMETEO_MODEL,
    OPENMETEO_TTL_SEC,
    OPENMETEO_URL,
    TIMEZONE_NAME,
    TZ,
)
from services import http_client
from services.cache_service import GLOBAL_CACHE, TTLCache
from services.http_client import ApiError


class OpenMeteoParseError(ValueError):
    pass


@dataclass
class OpenMeteoForecast:
    ok: bool
    hourly: pd.DataFrame = field(default_factory=pd.DataFrame)
    daily: pd.DataFrame = field(default_factory=pd.DataFrame)
    meta: dict = field(default_factory=dict)
    units: dict = field(default_factory=dict)
    error: str = ""
    fetched_at: datetime | None = None
    from_cache: bool = False


def build_params(lat: float, lon: float) -> dict:
    return {
        "latitude": round(float(lat), 4),
        "longitude": round(float(lon), 4),
        "hourly": ",".join(OPENMETEO_HOURLY),
        "daily": ",".join(OPENMETEO_DAILY),
        "timezone": TIMEZONE_NAME,
        "forecast_days": OPENMETEO_HORIZON_DAYS,
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
        "models": OPENMETEO_MODEL,
    }


def _block_to_df(block: dict, name: str) -> pd.DataFrame:
    if not isinstance(block, dict) or "time" not in block:
        raise OpenMeteoParseError(f"Blok '{name}' tidak ditemukan pada respons Open-Meteo")
    n = len(block["time"])
    for k, v in block.items():
        if not isinstance(v, list) or len(v) != n:
            raise OpenMeteoParseError(f"Panjang array '{name}.{k}' tidak konsisten")
    df = pd.DataFrame(block)
    df["time"] = pd.to_datetime(df["time"]).dt.tz_localize(TZ)
    for c in df.columns:
        if c != "time":
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def parse_forecast(payload: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict, dict]:
    if not isinstance(payload, dict):
        raise OpenMeteoParseError("Respons Open-Meteo bukan objek JSON")
    if payload.get("error"):
        raise OpenMeteoParseError(f"Open-Meteo: {payload.get('reason', 'error')}")
    hourly = _block_to_df(payload.get("hourly"), "hourly")
    daily = _block_to_df(payload.get("daily"), "daily") if payload.get("daily") else pd.DataFrame()
    units = {"hourly": payload.get("hourly_units", {}), "daily": payload.get("daily_units", {})}
    # Validasi satuan yang diminta
    hu = units["hourly"]
    if hu.get("temperature_2m") not in (None, "°C"):
        raise OpenMeteoParseError(f"Satuan suhu tidak terduga: {hu.get('temperature_2m')}")
    if hu.get("wind_speed_10m") not in (None, "km/h"):
        raise OpenMeteoParseError(f"Satuan angin tidak terduga: {hu.get('wind_speed_10m')}")
    meta = {
        "latitude": payload.get("latitude"),
        "longitude": payload.get("longitude"),
        "elevation": payload.get("elevation"),
        "timezone": payload.get("timezone"),
        "generationtime_ms": payload.get("generationtime_ms"),
        "model": OPENMETEO_MODEL,
        "model_note": (
            "best_match: Open-Meteo memilih kombinasi model numerik terbaik untuk lokasi ini "
            "(nama model individual tidak dicantumkan dalam respons)."
        ),
    }
    return hourly, daily, meta, units


def fetch_forecast(lat: float, lon: float, force: bool = False, cache: TTLCache = GLOBAL_CACHE,
                   getter=None) -> OpenMeteoForecast:
    getter = getter or http_client.get_json
    params = build_params(lat, lon)
    key = TTLCache.make_key("openmeteo", params["latitude"], params["longitude"], params["hourly"])
    try:
        entry = cache.get_or_fetch(key, OPENMETEO_TTL_SEC,
                                   lambda: getter(OPENMETEO_URL, params=params), force=force)
        hourly, daily, meta, units = parse_forecast(entry.value)
    except (ApiError, OpenMeteoParseError) as exc:
        return OpenMeteoForecast(ok=False, error=str(exc))
    except Exception as exc:
        return OpenMeteoForecast(ok=False, error=f"{exc.__class__.__name__}: {exc}")
    meta["requested_latitude"] = params["latitude"]
    meta["requested_longitude"] = params["longitude"]
    return OpenMeteoForecast(ok=True, hourly=hourly, daily=daily, meta=meta, units=units,
                             fetched_at=entry.fetched_at, from_cache=entry.from_cache)


# ---------------------------------------------------------------------------
# Statistik historis (ERA5 reanalysis via Open-Meteo Archive) — BUKAN prakiraan
# ---------------------------------------------------------------------------
@dataclass
class HistoricalStats:
    ok: bool
    month: int = 0
    years: list[int] = field(default_factory=list)
    table: pd.DataFrame = field(default_factory=pd.DataFrame)   # per tahun
    summary: dict = field(default_factory=dict)
    error: str = ""
    fetched_at: datetime | None = None
    from_cache: bool = False


def fetch_month_history(lat: float, lon: float, month: int, today: date | None = None,
                        years: int = OPENMETEO_ARCHIVE_YEARS, force: bool = False,
                        cache: TTLCache = GLOBAL_CACHE, getter=None) -> HistoricalStats:
    getter = getter or http_client.get_json
    today = today or datetime.now(TZ).date()
    # Tahun terakhir di mana bulan tsb sudah lengkap dan tersedia di arsip
    # (arsip ERA5 tertinggal ±5 hari).
    last_year = today.year if month < today.month else today.year - 1
    if last_year == today.year and month == today.month - 1 and today.day < 8:
        last_year -= 1
    first_year = last_year - years + 1
    start = date(first_year, 1, 1)
    end = date(last_year, 12, 31)
    params = {
        "latitude": round(float(lat), 4),
        "longitude": round(float(lon), 4),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "daily": "temperature_2m_max,temperature_2m_min,temperature_2m_mean,precipitation_sum",
        "timezone": TIMEZONE_NAME,
    }
    key = TTLCache.make_key("archive", params["latitude"], params["longitude"], start, end)
    try:
        entry = cache.get_or_fetch(key, OPENMETEO_ARCHIVE_TTL_SEC,
                                   lambda: getter(OPENMETEO_ARCHIVE_URL, params=params), force=force)
        df = _block_to_df(entry.value.get("daily"), "daily")
    except (ApiError, OpenMeteoParseError, AttributeError) as exc:
        return HistoricalStats(ok=False, month=month, error=str(exc))
    df = df[df["time"].dt.month == month].copy()
    if df.empty:
        return HistoricalStats(ok=False, month=month, error="Tidak ada data historis untuk bulan ini")
    df["year"] = df["time"].dt.year
    per_year = df.groupby("year").agg(
        tmax_mean=("temperature_2m_max", "mean"),
        tmin_mean=("temperature_2m_min", "mean"),
        tmean=("temperature_2m_mean", "mean"),
        precip_total=("precipitation_sum", "sum"),
        rainy_days=("precipitation_sum", lambda s: int((s >= 1.0).sum())),
    ).reset_index()
    summary = {
        "tmax_mean": float(per_year["tmax_mean"].mean()),
        "tmin_mean": float(per_year["tmin_mean"].mean()),
        "precip_total_mean": float(per_year["precip_total"].mean()),
        "rainy_days_mean": float(per_year["rainy_days"].mean()),
        "period": f"{first_year}–{last_year}",
    }
    return HistoricalStats(ok=True, month=month, years=list(per_year["year"]), table=per_year,
                           summary=summary, fetched_at=entry.fetched_at, from_cache=entry.from_cache)
