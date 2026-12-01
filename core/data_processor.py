"""Normalisasi skema data, filter tanggal/jam, dan ringkasan harian."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd

from config.settings import SOURCE_OPENMETEO, TZ
from core.weather_classifier import classify_wmo, compass_id, label, wetness

COMMON_COLUMNS = [
    "time", "source", "temp", "temp_min", "temp_max", "humidity", "wind_speed", "wind_speed_max",
    "wind_dir", "wind_deg", "cloud_cover", "precip", "precip_prob", "pressure", "apparent",
    "visibility_text", "weather_desc", "category", "category_dist", "n_desa", "interval_h",
]

UNITS = {
    "temp": "°C", "temp_min": "°C", "temp_max": "°C", "humidity": "%", "wind_speed": "km/jam",
    "wind_speed_max": "km/jam", "cloud_cover": "%", "precip": "mm", "precip_prob": "%",
    "pressure": "hPa", "apparent": "°C",
}

EXPORT_LABELS = {
    "time": "Waktu (WIB)", "source": "Sumber", "temp": "Suhu (°C)", "temp_min": "Suhu Min Antar-Desa (°C)",
    "temp_max": "Suhu Maks Antar-Desa (°C)", "humidity": "Kelembapan (%)", "wind_speed": "Kec. Angin (km/jam)",
    "wind_speed_max": "Kec. Angin Maks (km/jam)", "wind_dir": "Arah Angin", "cloud_cover": "Tutupan Awan (%)",
    "precip": "Curah Hujan (mm)", "precip_prob": "Prob. Hujan (%)", "pressure": "Tekanan (hPa)",
    "apparent": "Suhu Terasa (°C)", "visibility_text": "Jarak Pandang", "weather_desc": "Kondisi Cuaca",
    "category_dist": "Distribusi Kondisi", "n_desa": "Jumlah Desa",
}


def normalize_openmeteo(hourly: pd.DataFrame) -> pd.DataFrame:
    if hourly is None or hourly.empty:
        return pd.DataFrame(columns=COMMON_COLUMNS)
    cats = [classify_wmo(c) for c in hourly["weather_code"]]
    out = pd.DataFrame({
        "time": hourly["time"],
        "source": SOURCE_OPENMETEO,
        "temp": hourly["temperature_2m"],
        "temp_min": np.nan,
        "temp_max": np.nan,
        "humidity": hourly["relative_humidity_2m"],
        "wind_speed": hourly["wind_speed_10m"],
        "wind_speed_max": hourly["wind_gusts_10m"],
        "wind_dir": [compass_id(d) for d in hourly["wind_direction_10m"]],
        "wind_deg": hourly["wind_direction_10m"],
        "cloud_cover": hourly["cloud_cover"],
        "precip": hourly["precipitation"],
        "precip_prob": hourly["precipitation_probability"],
        "pressure": hourly["surface_pressure"],
        "apparent": hourly["apparent_temperature"],
        "visibility_text": [f"{v / 1000:.1f} km" if pd.notna(v) else "-" for v in hourly["visibility"]],
        "weather_desc": [c[1] for c in cats],
        "category": [c[0] for c in cats],
        "category_dist": "",
        "n_desa": np.nan,
        "interval_h": 1,
    })
    return out.reset_index(drop=True)


def filter_window(df: pd.DataFrame, day: date, start: time, end: time) -> tuple[pd.DataFrame, bool]:
    """Memfilter baris pada tanggal & rentang jam. Mengembalikan (df, approx).

    Jika data berinterval 3 jam dan tidak ada slot di dalam rentang, slot
    terdekat sebelum jam mulai disertakan dan `approx=True`.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=COMMON_COLUMNS), False
    t0 = datetime.combine(day, start, tzinfo=TZ)
    t1 = datetime.combine(day, end, tzinfo=TZ)
    sel = df[(df["time"] >= t0) & (df["time"] <= t1)]
    if not sel.empty:
        return sel.reset_index(drop=True), False
    interval = int(df["interval_h"].iloc[0]) if "interval_h" in df else 1
    near = df[(df["time"] > t0 - timedelta(hours=interval)) & (df["time"] <= t1)]
    if near.empty:
        near = df[(df["time"].dt.date == day)]
        if near.empty:
            return near.reset_index(drop=True), False
        near = near.iloc[[int(np.argmin([abs((t - t0).total_seconds()) for t in near["time"]]))]]
    return near.reset_index(drop=True), True


def available_dates(df: pd.DataFrame) -> list[date]:
    if df is None or df.empty:
        return []
    return sorted(set(df["time"].dt.date))


def covers(df: pd.DataFrame, day: date, start: time, end: time) -> bool:
    """True jika df memiliki setidaknya satu slot yang relevan dengan rentang."""
    sub, _ = filter_window(df, day, start, end)
    return not sub.empty


def _dominant(series: pd.Series) -> str:
    c = Counter(series.dropna())
    if not c:
        return "unknown"
    # Jika ada kategori hujan yang muncul ≥25%, tonjolkan kategori hujan terberat
    total = sum(c.values())
    wet = [(k, v) for k, v in c.items() if wetness(k) > 0 and v / total >= 0.25]
    if wet:
        return max(wet, key=lambda kv: (wetness(kv[0]), kv[1]))[0]
    return c.most_common(1)[0][0]


def daily_summary(df: pd.DataFrame, expected_slots: int | None = None) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    d = df.copy()
    d["date"] = d["time"].dt.date
    rows = []
    for day, g in d.groupby("date"):
        interval = int(g["interval_h"].iloc[0])
        exp = expected_slots or (24 // interval)
        tmin_col = g["temp_min"] if g["temp_min"].notna().any() else g["temp"]
        tmax_col = g["temp_max"] if g["temp_max"].notna().any() else g["temp"]
        cat = _dominant(g["category"])
        rows.append({
            "date": day,
            "source": g["source"].iloc[0],
            "category": cat,
            "condition": label(cat),
            "temp_min": tmin_col.min(),
            "temp_max": tmax_col.max(),
            "precip_prob_max": g["precip_prob"].max() if g["precip_prob"].notna().any() else np.nan,
            "precip_total": g["precip"].sum(min_count=1) if g["precip"].notna().any() else np.nan,
            "wind_max": (g["wind_speed_max"] if g["wind_speed_max"].notna().any() else g["wind_speed"]).max(),
            "slots": len(g),
            "partial": len(g) < exp,
        })
    return pd.DataFrame(rows)


def normalize_openmeteo_daily(daily: pd.DataFrame) -> pd.DataFrame:
    if daily is None or daily.empty:
        return pd.DataFrame()
    cats = [classify_wmo(c)[0] for c in daily["weather_code"]]
    return pd.DataFrame({
        "date": daily["time"].dt.date,
        "source": SOURCE_OPENMETEO,
        "category": cats,
        "condition": [label(c) for c in cats],
        "temp_min": daily["temperature_2m_min"],
        "temp_max": daily["temperature_2m_max"],
        "precip_prob_max": daily["precipitation_probability_max"],
        "precip_total": daily["precipitation_sum"],
        "wind_max": daily["wind_speed_10m_max"],
        "slots": 24,
        "partial": False,
    })


def build_weekly(bmkg_df: pd.DataFrame | None, om_daily: pd.DataFrame | None, start: date,
                 allow_alt: bool, days: int = 7) -> pd.DataFrame:
    """Tabel 7 hari: BMKG untuk hari yang tercakup penuh, Open-Meteo untuk sisanya.

    Setiap baris memiliki kolom `source` sehingga sumber tidak pernah tercampur tanpa label.
    """
    bm = daily_summary(bmkg_df) if bmkg_df is not None and not bmkg_df.empty else pd.DataFrame()
    om = normalize_openmeteo_daily(om_daily) if allow_alt and om_daily is not None else pd.DataFrame()
    rows = []
    for i in range(days):
        day = start + timedelta(days=i)
        b = bm[bm["date"] == day] if not bm.empty else bm
        o = om[om["date"] == day] if not om.empty else om
        if not b.empty and (not b.iloc[0]["partial"] or o.empty):
            rows.append(b.iloc[0].to_dict())
        elif not o.empty:
            rows.append(o.iloc[0].to_dict())
    return pd.DataFrame(rows)


def to_export_frame(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    cols = [c for c in EXPORT_LABELS if c in df.columns]
    out = df[cols].copy()
    out["time"] = out["time"].dt.strftime("%Y-%m-%d %H:%M")
    for c in out.columns:
        if out[c].dtype.kind == "f":
            out[c] = out[c].round(1)
    out = out.dropna(axis=1, how="all")
    return out.rename(columns=EXPORT_LABELS)
