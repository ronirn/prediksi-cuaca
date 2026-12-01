"""Analisis meteorologi berbasis aturan. Seluruh angka dihitung dari data aktual.

Tidak ada model generatif yang dipakai: narasi dirangkai dari templat dengan
nilai hasil perhitungan.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta

import pandas as pd

from config.settings import SOURCE_BMKG
from core.weather_classifier import RAIN_CATEGORIES, label

RAIN_PROB_THRESHOLD = 50     # %
RAIN_MM_THRESHOLD = 0.5      # mm per slot
OUTDOOR_MAX_TEMP = 32.0      # °C
OUTDOOR_MAX_PROB = 30        # %


@dataclass
class Analysis:
    ok: bool
    extremes: dict = field(default_factory=dict)
    dominant: str = "unknown"
    dominant_share: float = 0.0
    humidity: dict = field(default_factory=dict)
    wind: dict = field(default_factory=dict)
    cloud: dict = field(default_factory=dict)
    rain_periods: list[str] = field(default_factory=list)
    good_periods: list[str] = field(default_factory=list)
    narrative: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _fmt_t(ts) -> str:
    return pd.Timestamp(ts).strftime("%H.%M")


def _ranges(times: list, interval_h: int) -> list[str]:
    if not times:
        return []
    times = sorted(times)
    out, start, prev = [], times[0], times[0]
    step = timedelta(hours=interval_h)
    for t in times[1:]:
        if t - prev > step:
            out.append((start, prev))
            start = t
        prev = t
    out.append((start, prev))
    res = []
    for a, b in out:
        end = b + step
        if a.date() != b.date() or a.date() != (end - timedelta(minutes=1)).date():
            res.append(f"{pd.Timestamp(a).strftime('%d/%m %H.%M')}–{pd.Timestamp(end).strftime('%d/%m %H.%M')}")
        else:
            res.append(f"{_fmt_t(a)}–{_fmt_t(end)}")
    return res


def humidity_level(v: float) -> str:
    if pd.isna(v):
        return "tidak tersedia"
    if v >= 85:
        return "sangat lembap"
    if v >= 70:
        return "lembap"
    if v >= 50:
        return "sedang"
    return "kering"


def wind_level(v: float) -> str:
    if pd.isna(v):
        return "tidak tersedia"
    if v < 6:
        return "tenang"
    if v < 20:
        return "lemah hingga sedang"
    if v < 39:
        return "cukup kencang"
    return "kencang"


def analyze(df: pd.DataFrame, region: str, source: str) -> Analysis:
    if df is None or df.empty or df["temp"].dropna().empty:
        return Analysis(ok=False, notes=["Tidak ada data pada rentang yang dipilih."])
    a = Analysis(ok=True)
    interval = int(df["interval_h"].iloc[0])
    d = df.sort_values("time").reset_index(drop=True)

    # --- suhu
    i_max, i_min = d["temp"].idxmax(), d["temp"].idxmin()
    a.extremes = {
        "max": float(d.loc[i_max, "temp"]), "max_time": d.loc[i_max, "time"],
        "min": float(d.loc[i_min, "temp"]), "min_time": d.loc[i_min, "time"],
        "range": float(d.loc[i_max, "temp"] - d.loc[i_min, "temp"]),
        "first": float(d["temp"].iloc[0]), "last": float(d["temp"].iloc[-1]),
        "spatial_max": float(d["temp_max"].max()) if d["temp_max"].notna().any() else None,
        "spatial_min": float(d["temp_min"].min()) if d["temp_min"].notna().any() else None,
    }
    a.extremes["trend"] = a.extremes["last"] - a.extremes["first"]

    # --- kondisi dominan
    cnt = Counter(d["category"])
    a.dominant, n = cnt.most_common(1)[0]
    a.dominant_share = n / len(d)

    # --- kelembapan
    hu = d["humidity"]
    if hu.notna().any():
        ih = hu.idxmax()
        a.humidity = {"mean": float(hu.mean()), "max": float(hu.max()), "max_time": d.loc[ih, "time"],
                      "min": float(hu.min()), "level": humidity_level(hu.mean())}

    # --- angin
    ws = d["wind_speed"]
    if ws.notna().any():
        dirs = Counter(x for x in d["wind_dir"] if x and x != "-")
        a.wind = {"mean": float(ws.mean()), "max": float(d["wind_speed_max"].max()
                  if d["wind_speed_max"].notna().any() else ws.max()),
                  "dir": dirs.most_common(1)[0][0] if dirs else "-", "level": wind_level(ws.mean())}

    # --- awan
    cc = d["cloud_cover"]
    if cc.notna().any():
        a.cloud = {"mean": float(cc.mean()), "max": float(cc.max()), "min": float(cc.min())}

    # --- hujan
    rainy = d["category"].isin(RAIN_CATEGORIES)
    if d["precip_prob"].notna().any():
        rainy |= d["precip_prob"].fillna(0) >= RAIN_PROB_THRESHOLD
    if d["precip"].notna().any():
        rainy |= d["precip"].fillna(0) >= RAIN_MM_THRESHOLD
    a.rain_periods = _ranges(list(d.loc[rainy, "time"]), interval)

    good = ~rainy & (d["temp"] <= OUTDOOR_MAX_TEMP)
    if d["precip_prob"].notna().any():
        good &= d["precip_prob"].fillna(100) < OUTDOOR_MAX_PROB
    a.good_periods = _ranges(list(d.loc[good, "time"]), interval)

    # --- narasi
    e = a.extremes
    first_day = d["time"].iloc[0].strftime("%d/%m/%Y")
    trend_txt = ("cenderung naik" if e["trend"] > 1 else "cenderung turun" if e["trend"] < -1 else "relatif stabil")
    p1 = (f"Pada periode prakiraan {first_day} pukul {_fmt_t(d['time'].iloc[0])}–{_fmt_t(d['time'].iloc[-1])} WIB, "
          f"wilayah {region} diperkirakan didominasi kondisi {label(a.dominant).lower()} "
          f"({a.dominant_share:.0%} slot waktu) dengan suhu berkisar {e['min']:.0f}–{e['max']:.0f}°C. "
          f"Suhu tertinggi {e['max']:.1f}°C sekitar pukul {_fmt_t(e['max_time'])} dan terendah {e['min']:.1f}°C "
          f"sekitar pukul {_fmt_t(e['min_time'])}; sepanjang rentang yang dipilih suhu {trend_txt}.")
    if source == SOURCE_BMKG and e["spatial_min"] is not None:
        p1 += (f" Antar-desa, nilai suhu prakiraan bervariasi antara {e['spatial_min']:.0f} dan "
               f"{e['spatial_max']:.0f}°C.")
    a.narrative.append(p1)

    parts = []
    if a.humidity:
        parts.append(f"Kelembapan rata-rata {a.humidity['mean']:.0f}% ({a.humidity['level']}), "
                     f"tertinggi {a.humidity['max']:.0f}% pada pukul {_fmt_t(a.humidity['max_time'])}.")
    if a.wind:
        parts.append(f"Angin {a.wind['level']} dengan rata-rata {a.wind['mean']:.0f} km/jam "
                     f"(maksimum {a.wind['max']:.0f} km/jam), dominan dari arah {a.wind['dir']}.")
    if a.cloud:
        parts.append(f"Tutupan awan rata-rata {a.cloud['mean']:.0f}% (rentang {a.cloud['min']:.0f}–{a.cloud['max']:.0f}%).")
    if parts:
        a.narrative.append(" ".join(parts))

    if a.rain_periods:
        basis = "deskripsi cuaca" if source == SOURCE_BMKG else "kode cuaca, probabilitas, dan jumlah hujan"
        a.narrative.append(f"Potensi hujan perlu diperhatikan pada {', '.join(a.rain_periods)} WIB "
                           f"(berdasarkan {basis} pada data prakiraan).")
    else:
        a.narrative.append("Data prakiraan pada rentang ini tidak menunjukkan slot waktu berkategori hujan"
                           + (" maupun probabilitas hujan ≥50%." if d["precip_prob"].notna().any() else "."))
    if a.good_periods:
        a.narrative.append(f"Periode yang relatif lebih baik untuk aktivitas luar ruangan: "
                           f"{', '.join(a.good_periods)} WIB (tanpa indikasi hujan, suhu ≤{OUTDOOR_MAX_TEMP:.0f}°C).")
    else:
        a.narrative.append("Tidak ada periode yang memenuhi kriteria nyaman untuk aktivitas luar ruangan "
                           "pada rentang ini.")
    if source == SOURCE_BMKG:
        a.notes.append("BMKG tidak menyediakan probabilitas hujan; potensi hujan dinilai dari deskripsi cuaca.")
    return a
