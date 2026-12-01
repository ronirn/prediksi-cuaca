"""Integrasi API Prakiraan Cuaca BMKG (tingkat desa/kelurahan, ADM4).

Struktur respons (diverifikasi dari dokumentasi data.bmkg.go.id dan contoh
respons publik):

    {
      "lokasi": {"adm1","adm2","adm3","adm4","provinsi","kotkab","kecamatan",
                 "desa","lon","lat","timezone"},
      "data": [
        {"lokasi": {...},
         "cuaca": [[{item}, {item}, ...],   # hari ke-1, interval 3 jam
                   [...], [...]]}
      ]
    }

Setiap item memuat antara lain: utc_datetime, local_datetime, t, hu,
weather, weather_desc, weather_desc_en, ws, wd, wd_deg, tcc, tp (jika ada),
vs, vs_text, analysis_date, image.

Parser di bawah TIDAK bergantung pada kedalaman nesting tertentu: seluruh
dict yang memuat kunci waktu diratakan secara rekursif.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable

import pandas as pd

from config.settings import (
    BMKG_FORECAST_TTL_SEC,
    BMKG_FORECAST_URL,
    BMKG_MAX_WORKERS,
    BMKG_RATE_LIMIT_PER_MIN,
    TZ,
)
from services import http_client
from services.cache_service import GLOBAL_CACHE, RateLimiter, TTLCache
from services.http_client import ApiError

BMKG_LIMITER = RateLimiter(BMKG_RATE_LIMIT_PER_MIN, 60.0)

NUMERIC_FIELDS = ["t", "hu", "ws", "tcc", "tp", "vs", "wd_deg", "weather"]
TEXT_FIELDS = ["weather_desc", "weather_desc_en", "wd", "wd_to", "vs_text", "image", "time_index"]
REQUIRED_FIELDS = ["t", "hu", "weather_desc"]


class BMKGParseError(ValueError):
    pass


@dataclass
class DesaForecast:
    adm4: str
    ok: bool
    df: pd.DataFrame = field(default_factory=pd.DataFrame)
    lokasi: dict = field(default_factory=dict)
    error: str = ""
    fetched_at: datetime | None = None
    from_cache: bool = False
    analysis_date: datetime | None = None


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def _iter_forecast_items(node: Any) -> Iterable[dict]:
    if isinstance(node, dict):
        if "local_datetime" in node or "utc_datetime" in node or ("datetime" in node and "t" in node):
            yield node
            return
        for v in node.values():
            if isinstance(v, (list, dict)):
                yield from _iter_forecast_items(v)
    elif isinstance(node, list):
        for v in node:
            yield from _iter_forecast_items(v)


def _parse_local_dt(item: dict) -> pd.Timestamp | None:
    local = item.get("local_datetime")
    if local:
        ts = pd.to_datetime(local, errors="coerce")
        if pd.notna(ts):
            return ts.tz_localize(TZ) if ts.tzinfo is None else ts.tz_convert(TZ)
    utc = item.get("utc_datetime") or item.get("datetime")
    if utc:
        ts = pd.to_datetime(utc, errors="coerce", utc=True)
        if pd.notna(ts):
            return ts.tz_convert(TZ)
    return None


def _parse_analysis_date(value: Any) -> pd.Timestamp | None:
    if not value:
        return None
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        return None
    # Dokumentasi: analysis_date dalam UTC
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    return ts.tz_convert(TZ)


def parse_forecast(payload: Any, expected_adm4: str | None = None) -> tuple[dict, pd.DataFrame]:
    """Mengubah respons JSON BMKG menjadi (lokasi, DataFrame).

    Kolom DataFrame: time (tz Asia/Jakarta), t, hu, ws, wd, wd_deg, tcc, tp,
    vs, vs_text, weather, weather_desc, weather_desc_en, analysis_date.
    """
    if not isinstance(payload, dict):
        raise BMKGParseError("Respons BMKG bukan objek JSON")
    lokasi = payload.get("lokasi") or {}
    if not lokasi and isinstance(payload.get("data"), list) and payload["data"]:
        lokasi = payload["data"][0].get("lokasi") or {}
    if expected_adm4 and lokasi.get("adm4") and lokasi.get("adm4") != expected_adm4:
        raise BMKGParseError(
            f"Kode ADM4 pada respons ({lokasi.get('adm4')}) tidak sesuai permintaan ({expected_adm4})"
        )

    rows = []
    for item in _iter_forecast_items(payload.get("data", payload)):
        ts = _parse_local_dt(item)
        if ts is None:
            continue
        row = {"time": ts}
        for f in NUMERIC_FIELDS:
            v = item.get(f)
            row[f] = pd.to_numeric(v, errors="coerce") if v is not None else float("nan")
        for f in TEXT_FIELDS:
            row[f] = item.get(f)
        row["analysis_date"] = _parse_analysis_date(item.get("analysis_date"))
        rows.append(row)

    if not rows:
        raise BMKGParseError("Respons BMKG tidak memuat data prakiraan")
    df = pd.DataFrame(rows)
    missing = [f for f in REQUIRED_FIELDS if df[f].isna().all()]
    if missing:
        raise BMKGParseError(f"Kolom wajib kosong pada respons BMKG: {', '.join(missing)}")
    df = df.drop_duplicates(subset="time").sort_values("time").reset_index(drop=True)
    # Validasi rentang fisik sederhana — nilai di luar rentang dianggap tidak valid (NaN)
    df.loc[~df["t"].between(-10, 50), "t"] = float("nan")
    df.loc[~df["hu"].between(0, 100), "hu"] = float("nan")
    df.loc[~df["tcc"].between(0, 100), "tcc"] = float("nan")
    df.loc[df["ws"] < 0, "ws"] = float("nan")
    return lokasi, df


# ---------------------------------------------------------------------------
# Pengambilan data
# ---------------------------------------------------------------------------
def fetch_desa(adm4: str, force: bool = False, cache: TTLCache = GLOBAL_CACHE,
               limiter: RateLimiter = BMKG_LIMITER, getter=None) -> DesaForecast:
    getter = getter or http_client.get_json
    key = TTLCache.make_key("bmkg", adm4)
    try:
        entry = cache.get_or_fetch(
            key,
            BMKG_FORECAST_TTL_SEC,
            lambda: getter(BMKG_FORECAST_URL, params={"adm4": adm4}, limiter=limiter),
            force=force,
        )
    except ApiError as exc:
        return DesaForecast(adm4=adm4, ok=False, error=str(exc))
    except Exception as exc:  # jaringan / tak terduga
        return DesaForecast(adm4=adm4, ok=False, error=f"{exc.__class__.__name__}: {exc}")
    try:
        lokasi, df = parse_forecast(entry.value, expected_adm4=adm4)
    except BMKGParseError as exc:
        return DesaForecast(adm4=adm4, ok=False, error=str(exc), fetched_at=entry.fetched_at,
                            from_cache=entry.from_cache)
    analysis = df["analysis_date"].dropna()
    return DesaForecast(
        adm4=adm4,
        ok=True,
        df=df,
        lokasi=lokasi,
        fetched_at=entry.fetched_at,
        from_cache=entry.from_cache,
        analysis_date=analysis.max().to_pydatetime() if not analysis.empty else None,
    )


def fetch_many(adm4_codes: list[str], force: bool = False, progress=None, **kw) -> list[DesaForecast]:
    """Mengambil banyak desa secara paralel terbatas, tetap mematuhi rate limit."""
    results: dict[str, DesaForecast] = {}
    with ThreadPoolExecutor(max_workers=BMKG_MAX_WORKERS) as pool:
        futures = {pool.submit(fetch_desa, code, force, **kw): code for code in adm4_codes}
        for i, fut in enumerate(futures, 1):
            code = futures[fut]
            results[code] = fut.result()
            if progress:
                progress(i, len(adm4_codes), code)
    return [results[c] for c in adm4_codes]


def horizon(df: pd.DataFrame) -> tuple[datetime, datetime] | None:
    if df is None or df.empty:
        return None
    return df["time"].min().to_pydatetime(), df["time"].max().to_pydatetime()
