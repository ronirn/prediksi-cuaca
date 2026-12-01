"""Agregasi prakiraan BMKG tingkat desa/kelurahan menjadi ringkasan tingkat kecamatan."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from config.settings import SOURCE_BMKG
from core.weather_classifier import classify_text, label, wind_dir_id
from services.bmkg_service import DesaForecast

METHOD_TEXT = (
    "Agregasi rata-rata sederhana (tanpa pembobotan luas wilayah, karena data luas desa "
    "tidak diintegrasikan). Untuk setiap jam prakiraan BMKG: suhu = rata-rata, minimum, dan "
    "maksimum antar-desa; kelembapan dan tutupan awan = rata-rata; kecepatan angin = rata-rata "
    "dan maksimum; kondisi cuaca = kategori dominan (modus) beserta distribusinya; arah angin dan "
    "jarak pandang = nilai yang paling sering muncul. Hasil merupakan ringkasan statistik dari "
    "prakiraan titik desa/kelurahan, bukan pengukuran langsung seluruh wilayah kecamatan."
)


@dataclass
class AggregationResult:
    df: pd.DataFrame
    total: int
    success: int
    failed: list[dict] = field(default_factory=list)
    from_cache: int = 0
    fetched_at_min: object = None
    fetched_at_max: object = None
    analysis_date: object = None
    coords: dict = field(default_factory=dict)
    lokasi: list[dict] = field(default_factory=list)
    method: str = METHOD_TEXT

    @property
    def completeness(self) -> float:
        return 100.0 * self.success / self.total if self.total else 0.0


def _mode(series: pd.Series):
    s = series.dropna()
    s = s[s.astype(str).str.strip() != ""]
    if s.empty:
        return None
    return Counter(s.astype(str)).most_common(1)[0][0]


def _distribution(series: pd.Series) -> str:
    c = Counter(series.dropna().astype(str))
    total = sum(c.values())
    return ", ".join(f"{label(k)} {v / total:.0%}" for k, v in c.most_common()) if total else ""


def aggregate(results: list[DesaForecast], desa_names: dict[str, str] | None = None) -> AggregationResult:
    desa_names = desa_names or {}
    ok = [r for r in results if r.ok and not r.df.empty]
    failed = [{"adm4": r.adm4, "desa": desa_names.get(r.adm4, ""), "error": r.error or "data kosong"}
              for r in results if not (r.ok and not r.df.empty)]
    res = AggregationResult(df=pd.DataFrame(), total=len(results), success=len(ok), failed=failed)
    if not ok:
        return res

    frames = []
    for r in ok:
        d = r.df.copy()
        d["adm4"] = r.adm4
        d["category"] = [classify_text(a, b) for a, b in zip(d["weather_desc"], d["weather_desc_en"])]
        frames.append(d)
        if r.lokasi.get("lat") is not None:
            res.coords[r.adm4] = (float(r.lokasi["lat"]), float(r.lokasi["lon"]))
            res.lokasi.append({"adm4": r.adm4, "desa": r.lokasi.get("desa") or desa_names.get(r.adm4, ""),
                               "lat": float(r.lokasi["lat"]), "lon": float(r.lokasi["lon"])})
    allf = pd.concat(frames, ignore_index=True)

    rows = []
    for t, g in allf.groupby("time", sort=True):
        dom_cat = _mode(g["category"]) or "unknown"
        desc_in_dom = g.loc[g["category"] == dom_cat, "weather_desc"]
        rows.append({
            "time": t,
            "source": SOURCE_BMKG,
            "temp": g["t"].mean(),
            "temp_min": g["t"].min(),
            "temp_max": g["t"].max(),
            "humidity": g["hu"].mean(),
            "wind_speed": g["ws"].mean(),
            "wind_speed_max": g["ws"].max(),
            "wind_dir": wind_dir_id(_mode(g["wd"])),
            "wind_deg": g["wd_deg"].mean() if g["wd_deg"].notna().any() else np.nan,
            "cloud_cover": g["tcc"].mean(),
            "precip": g["tp"].mean() if g["tp"].notna().any() else np.nan,
            "precip_prob": np.nan,      # BMKG tidak menyediakan probabilitas hujan
            "pressure": np.nan,         # tidak tersedia di BMKG
            "apparent": np.nan,         # tidak tersedia di BMKG
            "visibility_text": _mode(g["vs_text"]) or "-",
            "weather_desc": _mode(desc_in_dom) or label(dom_cat),
            "category": dom_cat,
            "category_dist": _distribution(g["category"]),
            "n_desa": int(g["adm4"].nunique()),
            "interval_h": 3,
        })
    res.df = pd.DataFrame(rows)
    res.from_cache = sum(1 for r in ok if r.from_cache)
    fetched = [r.fetched_at for r in ok if r.fetched_at]
    if fetched:
        res.fetched_at_min, res.fetched_at_max = min(fetched), max(fetched)
    analyses = [r.analysis_date for r in ok if r.analysis_date]
    if analyses:
        res.analysis_date = max(analyses)
    return res
