"""Grafik Plotly interaktif bergaya minimal."""
from __future__ import annotations

import pandas as pd

from components.ui import md, source_badge
from config.settings import COLORS, SOURCE_BMKG

PARAMS = {
    "Suhu": ("temp", "°C", "line"),
    "Kelembapan": ("humidity", "%", "line"),
    "Kecepatan Angin": ("wind_speed", "km/jam", "line"),
    "Tutupan Awan": ("cloud_cover", "%", "line"),
    "Curah Hujan": ("precip", "mm", "bar"),
    "Probabilitas Hujan": ("precip_prob", "%", "bar"),
}


def _layout(fig, height=340, yunit=""):
    fig.update_layout(
        height=height, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", font=dict(family="Inter, sans-serif", size=12, color=COLORS["text"]),
        hovermode="x unified", showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0, font=dict(size=11)),
        hoverlabel=dict(bgcolor="white", bordercolor=COLORS["border"], font_size=12),
    )
    fig.update_xaxes(showgrid=False, linecolor=COLORS["border"], tickfont=dict(color=COLORS["muted"], size=11),
                     tickformat="%H.%M\n%d/%m")
    fig.update_yaxes(gridcolor="#EEF1F4", zeroline=False, tickfont=dict(color=COLORS["muted"], size=11),
                     ticksuffix=f" {yunit}" if yunit and yunit not in ("°C", "%") else yunit)
    return fig


def hourly_figure(df: pd.DataFrame, param: str):
    import plotly.graph_objects as go

    col, unit, kind = PARAMS[param]
    fig = go.Figure()
    if df is None or df.empty or col not in df or df[col].dropna().empty:
        return None
    src = df["source"].iloc[0]
    iv = int(df["interval_h"].iloc[0])
    name = f"{param} ({src}, interval {iv} jam)"
    if col == "temp" and src == SOURCE_BMKG and df["temp_min"].notna().any():
        fig.add_trace(go.Scatter(x=df["time"], y=df["temp_max"], mode="lines", line=dict(width=0),
                                 hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=df["time"], y=df["temp_min"], mode="lines", line=dict(width=0),
                                 fill="tonexty", fillcolor="rgba(76,155,221,0.12)",
                                 name="Rentang antar-desa", hovertemplate="%{y:.1f} °C<extra>min antar-desa</extra>"))
    if kind == "bar":
        fig.add_trace(go.Bar(x=df["time"], y=df[col], name=name, marker_color=COLORS["blue"],
                             marker_line_width=0, hovertemplate=f"%{{y:.1f}} {unit}<extra></extra>"))
    else:
        color = COLORS["sun"] if col == "temp" else COLORS["blue"]
        fig.add_trace(go.Scatter(x=df["time"], y=df[col], name=name, mode="lines+markers",
                                 line=dict(color=color, width=2.6, shape="spline", smoothing=0.6),
                                 marker=dict(size=6, color="white", line=dict(color=color, width=2)),
                                 hovertemplate=f"%{{y:.1f}} {unit}<extra></extra>"))
    return _layout(fig, yunit=unit)


def weekly_figure(weekly: pd.DataFrame):
    import plotly.graph_objects as go

    if weekly is None or weekly.empty:
        return None
    fig = go.Figure()
    x = pd.to_datetime(weekly["date"])
    for src, g in weekly.assign(x=x).groupby("source"):
        dash = "solid" if src == SOURCE_BMKG else "dot"
        fig.add_trace(go.Scatter(x=g["x"], y=g["temp_max"], name=f"Maks ({src})", mode="lines+markers",
                                 line=dict(color=COLORS["sun"], width=2.4, dash=dash)))
        fig.add_trace(go.Scatter(x=g["x"], y=g["temp_min"], name=f"Min ({src})", mode="lines+markers",
                                 line=dict(color=COLORS["blue"], width=2.4, dash=dash)))
    if weekly["precip_total"].notna().any():
        fig.add_trace(go.Bar(x=x, y=weekly["precip_total"], name="Curah hujan (mm)", yaxis="y2",
                             marker_color="rgba(76,155,221,0.25)"))
        fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False, title=None,
                                      tickfont=dict(color=COLORS["muted"], size=11), ticksuffix=" mm"))
    _layout(fig, 300, "°C")
    fig.update_xaxes(tickformat="%a\n%d/%m")
    return fig


def daily_trend_figure(daily: pd.DataFrame):
    """Tren prakiraan harian (hingga 16 hari) dari Open-Meteo."""
    import plotly.graph_objects as go

    if daily is None or daily.empty:
        return None
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=daily["time"], y=daily["temperature_2m_max"], name="Suhu maks (°C)",
                             line=dict(color=COLORS["sun"], width=2.4), mode="lines+markers"))
    fig.add_trace(go.Scatter(x=daily["time"], y=daily["temperature_2m_min"], name="Suhu min (°C)",
                             line=dict(color=COLORS["blue"], width=2.4), mode="lines+markers"))
    fig.add_trace(go.Bar(x=daily["time"], y=daily["precipitation_sum"], name="Curah hujan (mm)", yaxis="y2",
                         marker_color="rgba(76,155,221,0.25)"))
    fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False,
                                  tickfont=dict(color=COLORS["muted"], size=11), ticksuffix=" mm"))
    _layout(fig, 320, "°C")
    fig.update_xaxes(tickformat="%d/%m")
    return fig


def history_figure(table: pd.DataFrame):
    import plotly.graph_objects as go

    if table is None or table.empty:
        return None
    fig = go.Figure()
    fig.add_trace(go.Bar(x=table["year"].astype(str), y=table["precip_total"], name="Total hujan bulan ini (mm)",
                         marker_color="rgba(76,155,221,0.55)"))
    _layout(fig, 260, "mm")
    fig.update_xaxes(tickformat=None)
    return fig


def render_hourly(st, bundle) -> None:
    head_l, head_r = st.columns([1.3, 1])
    with head_l:
        md(st, '<div class="section-title"><h4>Data Prakiraan</h4></div>')
    with head_r:
        param = st.selectbox("Parameter", list(PARAMS), key="chart_param", label_visibility="collapsed")
    fig = hourly_figure(bundle.window, param)
    if fig is None:
        md(st, f'<div class="notice warn">{param} tidak disediakan oleh sumber '
               f'{bundle.decision.source or "-"} untuk rentang ini — tidak ditampilkan angka pengganti.</div>')
    else:
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    md(st, f'<div style="margin-top:-6px">{source_badge(bundle.decision.source)}</div>')
