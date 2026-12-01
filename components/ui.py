"""Helper format & HTML yang dipakai bersama seluruh komponen."""
from __future__ import annotations

import html as _html
import math
from datetime import datetime

import pandas as pd

from config.settings import SOURCE_BMKG, SOURCE_LABELS, SOURCE_OPENMETEO, TZ

HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
         "Oktober", "November", "Desember"]


def esc(x) -> str:
    return _html.escape("" if x is None else str(x))


def isnum(v) -> bool:
    try:
        return v is not None and not (isinstance(v, float) and math.isnan(v)) and not pd.isna(v)
    except (TypeError, ValueError):
        return False


def fmt(v, unit: str = "", nd: int = 0, na: str = "–") -> str:
    if not isnum(v):
        return na
    return f"{float(v):.{nd}f}{unit}"


def fmt_dt(dt, with_date: bool = True) -> str:
    if dt is None or (isinstance(dt, float) and math.isnan(dt)):
        return "–"
    ts = pd.Timestamp(dt)
    if ts.tzinfo is None:
        ts = ts.tz_localize(TZ)
    ts = ts.tz_convert(TZ)
    if with_date:
        return f"{ts.day} {BULAN[ts.month - 1][:3]} {ts.year}, {ts:%H.%M} WIB"
    return f"{ts:%H.%M}"


def long_date(d) -> str:
    ts = pd.Timestamp(d)
    return f"{HARI[ts.weekday()]}, {ts.day} {BULAN[ts.month - 1]} {ts.year}"


def now_local() -> datetime:
    return datetime.now(TZ)


def source_badge(source: str | None, short: bool = False) -> str:
    if source == SOURCE_BMKG:
        cls = "bmkg"
    elif source == SOURCE_OPENMETEO:
        cls = "om"
    else:
        return '<span class="badge muted">Sumber tidak tersedia</span>'
    text = source if short else SOURCE_LABELS[source]
    return f'<span class="badge {cls}"><span class="dot"></span>{esc(text)}</span>'


def compact(htm: str) -> str:
    """Hapus indentasi agar markdown Streamlit tidak menganggapnya blok kode."""
    return "".join(line.strip() for line in htm.splitlines())


def md(st, htm: str) -> None:
    st.markdown(compact(htm), unsafe_allow_html=True)
