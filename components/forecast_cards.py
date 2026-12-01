"""Kartu prakiraan per slot waktu (horizontal, dapat digeser)."""
from __future__ import annotations

import pandas as pd

from components.icons import weather_icon
from components.ui import esc, fmt, isnum, md, source_badge
from config.settings import SOURCE_BMKG
from core.weather_classifier import icon_name, is_night


def card_html(r: pd.Series, active: bool = False) -> str:
    ts = pd.Timestamp(r["time"])
    ill = weather_icon(icon_name(r["category"], is_night(ts.hour)), 64)
    rng = ""
    if r["source"] == SOURCE_BMKG and isnum(r.get("temp_min")) and r["temp_min"] != r["temp_max"]:
        rng = f' <span class="rng">({r["temp_min"]:.0f}–{r["temp_max"]:.0f})</span>'
    extra = ""
    if isnum(r.get("precip_prob")):
        extra += f'<div class="fc-row">Prob. Hujan <b>{fmt(r["precip_prob"], "%")}</b></div>'
    if isnum(r.get("precip")):
        extra += f'<div class="fc-row">Curah Hujan <b>{fmt(r["precip"], " mm", 1)}</b></div>'
    return (
        f'<div class="fc-card{" active" if active else ""}">'
        f'<div class="fc-time">{ts:%H.%M}<span>{ts:%d/%m}</span></div>'
        f'<div class="fc-ill">{ill}</div>'
        f'<div class="fc-desc">{esc(r["weather_desc"])}</div><hr/>'
        f'<div class="fc-row">Suhu <b>{fmt(r["temp"], "°C")}{rng}</b></div>'
        f'<div class="fc-row">Kelembapan <b>{fmt(r["humidity"], "%")}</b></div>'
        f'<div class="fc-row">Angin <b>{fmt(r["wind_speed"], " km/j")}</b></div>'
        f'<div class="fc-row">Arah <b>{esc(r.get("wind_dir") or "-")}</b></div>'
        f'<div class="fc-row">Tutupan Awan <b>{fmt(r["cloud_cover"], "%")}</b></div>'
        f'{extra}</div>'
    )


def cards_html(df: pd.DataFrame, selected_time=None) -> str:
    if df is None or df.empty:
        return '<div class="notice warn">Tidak ada slot prakiraan pada rentang waktu yang dipilih.</div>'
    cards = "".join(card_html(r, selected_time is not None and r["time"] == selected_time)
                    for _, r in df.iterrows())
    return f'<div class="fc-wrap">{cards}</div>'


def weekly_cards_html(weekly: pd.DataFrame) -> str:
    from components.ui import HARI

    if weekly is None or weekly.empty:
        return '<div class="notice warn">Ringkasan harian tidak tersedia.</div>'
    cards = ""
    for _, r in weekly.iterrows():
        d = pd.Timestamp(r["date"])
        meta = []
        if isnum(r.get("precip_prob_max")):
            meta.append(f'Prob. hujan {r["precip_prob_max"]:.0f}%')
        if isnum(r.get("precip_total")):
            meta.append(f'Hujan {r["precip_total"]:.1f} mm')
        if isnum(r.get("wind_max")):
            meta.append(f'Angin maks {r["wind_max"]:.0f} km/j')
        if r.get("partial"):
            meta.append(f'<i>parsial: {int(r["slots"])} slot</i>')
        cards += (
            f'<div class="wk-card"><div class="d">{HARI[d.weekday()]}</div><div class="dt">{d:%d/%m/%Y}</div>'
            f'{weather_icon(icon_name(r["category"]), 52)}<div class="c">{esc(r["condition"])}</div>'
            f'<div class="t">{fmt(r["temp_max"], "°")} <span>/ {fmt(r["temp_min"], "°")}</span></div>'
            f'<div class="m">{"<br>".join(meta)}</div>{source_badge(r["source"], short=True)}</div>'
        )
    return f'<div class="wk-grid">{cards}</div>'


def title_html(bundle) -> str:
    n = len(bundle.window)
    iv = int(bundle.window["interval_h"].iloc[0]) if n else 0
    hint = f"{n} slot · interval {iv} jam"
    if bundle.decision.approx:
        hint += " · slot terdekat sebelum jam mulai"
    return (f'<div class="section-title"><h4>Prakiraan per Waktu &nbsp;{source_badge(bundle.decision.source)}</h4>'
            f'<span class="hint">{hint}</span></div>')


def render(st, bundle, selected_time=None) -> None:
    md(st, title_html(bundle))
    md(st, cards_html(bundle.window, selected_time))
