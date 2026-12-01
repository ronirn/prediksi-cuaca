"""Orkestrasi analisis: ambil data → agregasi → pilih sumber → analisis → peringatan.

Modul ini tidak bergantung pada Streamlit sehingga dapat diuji & dipakai ulang.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time

import pandas as pd

from config.settings import SOURCE_BMKG, SOURCE_OPENMETEO, TZ
from core.aggregation import AggregationResult, aggregate
from core.data_processor import build_weekly, filter_window, normalize_openmeteo
from core.validator import SourceDecision, choose_source
from core.weather_analyzer import Analysis, analyze
from services import bmkg_service, openmeteo_service, warning_service
from services.openmeteo_service import OpenMeteoForecast
from services.region_service import Kecamatan, RegionRepository
from services.warning_service import WarningResult


@dataclass
class AnalysisRequest:
    day: date
    start: time
    end: time
    kab_code: str
    kec_code: str
    allow_alt: bool = True


@dataclass
class AnalysisBundle:
    request: AnalysisRequest
    kecamatan: Kecamatan
    created_at: datetime
    agg: AggregationResult
    om: OpenMeteoForecast | None
    decision: SourceDecision
    full: pd.DataFrame                      # seri penuh sumber terpilih
    window: pd.DataFrame                    # seri pada tanggal & jam terpilih
    approx: bool
    analysis: Analysis
    warnings: WarningResult | None
    weekly: pd.DataFrame
    point: tuple[float, float] | None
    om_hourly: pd.DataFrame = field(default_factory=pd.DataFrame)
    errors: list[str] = field(default_factory=list)

    @property
    def source(self) -> str | None:
        return self.decision.source

    @property
    def region_label(self) -> str:
        return f"{self.kecamatan.name}, {self.kecamatan.display_kab}"


def run_analysis(req: AnalysisRequest, repo: RegionRepository, force: bool = False,
                 progress=None, check_warnings: bool = True) -> AnalysisBundle:
    kec = repo.get_kecamatan(req.kec_code)
    errors: list[str] = []
    names = {d["code"]: d["name"] for d in kec.desa}

    # 1) BMKG per desa
    results = bmkg_service.fetch_many(list(names), force=force, progress=progress)
    agg = aggregate(results, names)
    if agg.success == 0:
        errors.append("Seluruh permintaan BMKG gagal: " + (agg.failed[0]["error"] if agg.failed else "-"))
    if agg.coords:
        repo.update_desa_coords(kec.code, agg.coords)

    # 2) titik referensi (rata-rata koordinat desa dari BMKG)
    point = repo.get_kecamatan(kec.code).reference_point()
    if point is None and agg.coords:
        lats = [c[0] for c in agg.coords.values()]
        lons = [c[1] for c in agg.coords.values()]
        point = (sum(lats) / len(lats), sum(lons) / len(lons))

    # 3) Open-Meteo (sumber alternatif + pelengkap parameter yang tidak ada di BMKG)
    om = None
    om_hourly = pd.DataFrame()
    if req.allow_alt:
        if point is None:
            errors.append("Open-Meteo tidak dapat dipanggil: koordinat kecamatan belum tersedia "
                          "(koordinat diambil dari respons BMKG yang gagal).")
        else:
            om = openmeteo_service.fetch_forecast(point[0], point[1], force=force)
            if om.ok:
                om_hourly = normalize_openmeteo(om.hourly)
            else:
                errors.append(f"Open-Meteo gagal: {om.error}")

    # 4) pemilihan sumber
    decision = choose_source(req.day, req.start, req.end, agg.df, req.allow_alt, bool(om and om.ok))
    if decision.source == SOURCE_BMKG:
        full = agg.df
    elif decision.source == SOURCE_OPENMETEO:
        full = om_hourly
    else:
        full = pd.DataFrame()
    window, approx = filter_window(full, req.day, req.start, req.end) if not full.empty else (pd.DataFrame(), False)
    if not window.empty:
        decision.approx = approx

    analysis = analyze(window, kec.name, decision.source or "")

    # 5) peringatan dini
    warns = None
    if check_warnings:
        w0 = datetime.combine(req.day, req.start, tzinfo=TZ)
        w1 = datetime.combine(req.day, req.end, tzinfo=TZ)
        warns = warning_service.check_warnings(kec.name, kec.kab_name, point, w0, w1, force=force)

    weekly = build_weekly(agg.df, om.daily if om and om.ok else None, req.day, req.allow_alt)

    return AnalysisBundle(
        request=req, kecamatan=kec, created_at=datetime.now(TZ), agg=agg, om=om, decision=decision,
        full=full, window=window, approx=approx, analysis=analysis, warnings=warns, weekly=weekly,
        point=point, om_hourly=om_hourly, errors=errors,
    )
