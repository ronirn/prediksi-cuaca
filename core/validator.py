"""Validasi input pengguna dan aturan pemilihan sumber data."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

import pandas as pd

from config.settings import (
    BMKG_HORIZON_DAYS,
    OPENMETEO_HORIZON_DAYS,
    SOURCE_BMKG,
    SOURCE_LABELS,
    SOURCE_OPENMETEO,
    TZ,
)
from core.data_processor import filter_window


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_inputs(day: date, start: time, end: time, kab_code: str | None, kec_code: str | None,
                    repo=None, allow_alt: bool = True, now: datetime | None = None) -> ValidationResult:
    now = (now or datetime.now(TZ)).astimezone(TZ)
    v = ValidationResult()
    today = now.date()
    if day is None:
        v.errors.append("Tanggal prakiraan wajib diisi.")
        return v
    if day < today:
        v.errors.append("Tanggal tidak boleh di masa lalu untuk mode prakiraan.")
    if start is None or end is None:
        v.errors.append("Jam mulai dan jam selesai wajib diisi.")
    elif end <= start:
        v.errors.append("Jam selesai harus lebih besar daripada jam mulai.")
    elif day == today and datetime.combine(day, end, tzinfo=TZ) < now:
        v.errors.append("Rentang jam yang dipilih sudah lewat untuk hari ini.")
    max_day = today + timedelta(days=(OPENMETEO_HORIZON_DAYS - 1) if allow_alt else (BMKG_HORIZON_DAYS - 1))
    if day > max_day:
        if allow_alt:
            v.errors.append(f"Tanggal di luar horizon data (maks. {max_day:%d/%m/%Y}, "
                            f"{OPENMETEO_HORIZON_DAYS} hari Open-Meteo).")
        else:
            v.errors.append(f"Tanggal di luar horizon prakiraan BMKG (maks. {max_day:%d/%m/%Y}). "
                            "Aktifkan sumber alternatif Open-Meteo untuk tanggal yang lebih jauh.")
    if not kab_code:
        v.errors.append("Kabupaten/kota wajib dipilih.")
    if not kec_code:
        v.errors.append("Kecamatan wajib dipilih.")
    if repo is not None and kab_code and kec_code:
        try:
            if not repo.kecamatan_belongs(kec_code, kab_code):
                v.errors.append("Kecamatan tidak sesuai dengan kabupaten/kota yang dipilih.")
        except KeyError as exc:
            v.errors.append(str(exc))
    if not v.errors and day > today + timedelta(days=BMKG_HORIZON_DAYS - 1):
        v.warnings.append("Tanggal kemungkinan di luar horizon BMKG (3 hari); sistem akan memeriksa data aktual.")
    return v


@dataclass
class SourceDecision:
    source: str | None
    label: str
    reason: str
    approx: bool = False


def choose_source(day: date, start: time, end: time, bmkg_df: pd.DataFrame | None,
                  allow_alt: bool, om_available: bool) -> SourceDecision:
    """BMKG diutamakan bila tanggal/jam tercakup data BMKG aktual; jika tidak, Open-Meteo (bila aktif)."""
    if bmkg_df is not None and not bmkg_df.empty:
        sub, approx = filter_window(bmkg_df, day, start, end)
        if not sub.empty:
            return SourceDecision(SOURCE_BMKG, SOURCE_LABELS[SOURCE_BMKG],
                                  "Tanggal dan jam berada dalam horizon prakiraan BMKG.", approx)
    if allow_alt and om_available:
        reason = ("Tanggal/jam di luar horizon BMKG; menggunakan sumber alternatif."
                  if bmkg_df is not None and not bmkg_df.empty
                  else "Data BMKG tidak tersedia; menggunakan sumber alternatif.")
        return SourceDecision(SOURCE_OPENMETEO, SOURCE_LABELS[SOURCE_OPENMETEO], reason)
    if allow_alt and not om_available:
        return SourceDecision(None, "", "BMKG tidak mencakup tanggal ini dan Open-Meteo gagal diambil.")
    return SourceDecision(None, "", "Prakiraan BMKG tidak tersedia untuk tanggal/jam tersebut. "
                                     "Aktifkan sumber alternatif Open-Meteo untuk melihat prakiraan model global.")
