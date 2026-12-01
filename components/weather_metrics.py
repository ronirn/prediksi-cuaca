"""Panel suhu maksimum/minimum dan analisis cuaca otomatis."""
from __future__ import annotations

from components.ui import esc, fmt_dt, md


def extremes_html(analysis) -> str:
    if not analysis.ok:
        return '<div class="notice warn">Suhu maksimum/minimum tidak dapat dihitung — data kosong.</div>'
    e = analysis.extremes
    trend = e["trend"]
    arrow = "naik" if trend > 0.5 else "turun" if trend < -0.5 else "stabil"
    return (
        '<div class="section-title"><h4>Suhu Maksimum & Minimum</h4></div>'
        '<div class="ext-grid">'
        f'<div class="ext-box hi"><div class="lbl">Suhu Tertinggi</div><div class="val">{e["max"]:.1f}°C</div>'
        f'<div class="at">Pukul {fmt_dt(e["max_time"], False)}</div></div>'
        f'<div class="ext-box lo"><div class="lbl">Suhu Terendah</div><div class="val">{e["min"]:.1f}°C</div>'
        f'<div class="at">Pukul {fmt_dt(e["min_time"], False)}</div></div></div>'
        f'<div class="ext-delta">Selisih {e["range"]:.1f}°C · dari awal ke akhir rentang {arrow} '
        f'({trend:+.1f}°C)</div>'
    )


def analysis_html(analysis) -> str:
    paras = "".join(f"<p>{esc(p)}</p>" for p in analysis.narrative)
    notes = "".join(f'<div class="an-note">• {esc(n)}</div>' for n in analysis.notes)
    return ('<div class="section-title" style="margin-top:12px"><h4>Analisis Cuaca</h4>'
            '<span class="hint">berbasis aturan · dari data</span></div>'
            f'<div class="an-text">{paras}</div>{notes}')


def render(st, bundle) -> None:
    md(st, extremes_html(bundle.analysis))
    if bundle.analysis.ok:
        md(st, analysis_html(bundle.analysis))
