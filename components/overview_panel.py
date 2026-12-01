"""Panel kiri: lokasi, ilustrasi cuaca, suhu besar, 3 kartu metrik, info pembaruan."""
from __future__ import annotations

import pandas as pd

from components.icons import ui_icon, weather_icon
from components.ui import esc, fmt, fmt_dt, isnum, md, source_badge
from config.settings import PROVINCE_NAME, SOURCE_BMKG, SOURCE_OPENMETEO
from core.weather_classifier import icon_name, is_night


def pick_slot(window: pd.DataFrame, selected_time=None) -> pd.Series | None:
    if window is None or window.empty:
        return None
    if selected_time is not None:
        m = window[window["time"] == selected_time]
        if not m.empty:
            return m.iloc[0]
    return window.iloc[0]


def supplementary(om_hourly: pd.DataFrame, ts) -> pd.Series | None:
    """Nilai Open-Meteo pada jam terdekat (untuk parameter yang tidak disediakan BMKG)."""
    if om_hourly is None or om_hourly.empty or ts is None:
        return None
    diffs = (om_hourly["time"] - ts).abs()
    i = diffs.idxmin()
    if diffs.loc[i] > pd.Timedelta(minutes=90):
        return None
    return om_hourly.loc[i]


def _metric(icon: str, label: str, value: str, src: str = "", na: bool = False) -> str:
    return (f'<div class="ov-metric{" na" if na else ""}">{ui_icon(icon, 20)}'
            f'<div class="val">{value}</div><div class="lbl">{esc(label)}</div>'
            f'{f"<div class=src>{esc(src)}</div>" if src else ""}</div>')


def metrics_html(row: pd.Series | None, source: str | None, om_row: pd.Series | None) -> str:
    def pick(col, unit, nd=0):
        if row is not None and isnum(row.get(col)):
            return fmt(row[col], unit, nd), "", False
        if source == SOURCE_BMKG and om_row is not None and isnum(om_row.get(col)):
            return fmt(om_row[col], unit, nd), "via Open-Meteo", False
        return "Tidak tersedia", "", True

    p, ps, pn = pick("pressure", " hPa")
    r, rs, rn = pick("apparent", "°", 0)
    h, hs, hn = pick("humidity", "%")
    return ('<div class="ov-metrics">'
            + _metric("pressure", "Tekanan Udara", p, ps, pn)
            + _metric("thermo", "Real Feel", r, rs, rn)
            + _metric("humidity", "Kelembapan", h, hs, hn)
            + "</div>")


def location_html(kec_name: str, kab_name: str) -> str:
    return (f'<div class="ov-loc"><div class="name">{ui_icon("pin", 16)} {esc(kec_name)}</div>'
            f'<div class="sub">{esc(kab_name)}, {esc(PROVINCE_NAME)}</div></div>')


def hero_html(row: pd.Series | None, source: str | None, om_row: pd.Series | None) -> str:
    if row is None:
        return ('<div class="ov-hero">' + weather_icon("cloudy", 190, "wi-hero") + '</div>'
                '<div class="ov-temp">–</div><div class="ov-desc">Data belum tersedia</div>'
                + metrics_html(None, None, None))
    ts = pd.Timestamp(row["time"])
    ill = weather_icon(icon_name(row["category"], is_night(ts.hour)), 190, "wi-hero")
    temp = f'{float(row["temp"]):.0f}<sup>°C</sup>' if isnum(row["temp"]) else "–"
    rng = ""
    if source == SOURCE_BMKG and isnum(row.get("temp_min")):
        rng = f' · rentang antar-desa {row["temp_min"]:.0f}–{row["temp_max"]:.0f}°C'
    return (f'<div class="ov-hero">{ill}</div><div class="ov-temp">{temp}</div>'
            f'<div class="ov-desc">{esc(row["weather_desc"])}</div>'
            f'<div class="ov-when">{fmt_dt(ts)}{rng}</div>'
            + metrics_html(row, source, om_row))


def footer_html(bundle) -> str:
    if bundle is None:
        return ""
    agg = bundle.agg
    src = bundle.decision.source
    lines = [f"<div>{source_badge(src)}</div>"]
    if src == SOURCE_BMKG:
        cache_note = f" ({agg.from_cache} dari cache)" if agg.from_cache else ""
        lines.append(f"<div>Data diambil: <b>{fmt_dt(agg.fetched_at_max)}</b>{cache_note}</div>")
        lines.append(f"<div>Produksi prakiraan BMKG: <b>{fmt_dt(agg.analysis_date)}</b></div>")
        lines.append(f"<div>Agregasi {agg.success}/{agg.total} desa/kelurahan "
                     f"(<b>{agg.completeness:.0f}%</b> lengkap)</div>")
    elif src == SOURCE_OPENMETEO and bundle.om:
        om = bundle.om
        tag = "dari cache" if om.from_cache else "baru diambil"
        lines.append(f"<div>Data diambil: <b>{fmt_dt(om.fetched_at)}</b> ({tag})</div>")
        lines.append(f"<div>Model: <b>{esc(om.meta.get('model'))}</b> · grid "
                     f"{om.meta.get('latitude')}, {om.meta.get('longitude')}</div>")
    lines.append(f"<div>Analisis dibuat: {fmt_dt(bundle.created_at)}</div>")
    return '<div class="ov-foot">' + "".join(lines) + "</div>"


def render(st, bundle, selected_time=None) -> None:
    if bundle is None:
        md(st, hero_html(None, None, None))
        return
    row = pick_slot(bundle.window, selected_time)
    om_row = supplementary(bundle.om_hourly, row["time"] if row is not None else None)
    md(st, hero_html(row, bundle.decision.source, om_row))
    md(st, footer_html(bundle))
