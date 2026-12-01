"""Laporan PDF (ReportLab) — identitas wilayah, sumber, ringkasan, grafik, tabel, peringatan, metodologi."""
from __future__ import annotations

import io

import pandas as pd
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, String
from reportlab.graphics.widgets.markers import makeMarker
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from config.settings import APP_NAME, APP_SUBTITLE
from core.data_processor import to_export_frame

TEXT = colors.HexColor("#202A35")
MUTED = colors.HexColor("#8A929B")
BLUE = colors.HexColor("#4C9BDD")
BLUE_L = colors.HexColor("#DCEEFF")
SUN = colors.HexColor("#F5B52E")


def _esc(s) -> str:
    return (str(s) if s is not None else "-").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def temperature_chart(df, width=25 * cm, height=6 * cm) -> Drawing | None:
    if df is None or df.empty or df["temp"].dropna().empty:
        return None
    d = df.dropna(subset=["temp"])
    t0 = d["time"].iloc[0]
    xs = [(t - t0).total_seconds() / 3600 for t in d["time"]]
    drawing = Drawing(width, height)
    lp = LinePlot()
    lp.x, lp.y = 40, 28
    lp.width, lp.height = width - 60, height - 48
    lp.data = [list(zip(xs, d["temp"].astype(float)))]
    lp.lines[0].strokeColor = SUN
    lp.lines[0].strokeWidth = 2
    lp.lines[0].symbol = makeMarker("FilledCircle", size=3, fillColor=SUN)
    lo, hi = float(d["temp"].min()), float(d["temp"].max())
    lp.yValueAxis.valueMin = int(lo) - 1
    lp.yValueAxis.valueMax = int(hi) + 2
    lp.yValueAxis.labels.fontSize = 7
    lp.yValueAxis.labelTextFormat = "%d°C"
    lp.yValueAxis.strokeColor = MUTED
    lp.xValueAxis.valueMin = 0
    lp.xValueAxis.valueMax = max(xs) if max(xs) > 0 else 1
    step = max(1, int(round((max(xs) or 1) / 8)))
    lp.xValueAxis.valueSteps = [x for x in xs if int(x) % step == 0] or xs
    lp.xValueAxis.labelTextFormat = lambda v: (t0 + pd.Timedelta(hours=v)).strftime("%H.%M")
    lp.xValueAxis.labels.fontSize = 7
    lp.xValueAxis.strokeColor = MUTED
    drawing.add(lp)
    drawing.add(String(40, height - 12, "Perubahan suhu (°C) pada rentang terpilih", fontSize=8, fillColor=TEXT))
    return drawing


def build_pdf(bundle) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.3 * cm, bottomMargin=1.3 * cm,
                            title=f"Laporan Cuaca {bundle.kecamatan.name}", author=APP_NAME)
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=18, textColor=TEXT, alignment=0, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, textColor=TEXT, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=13, textColor=TEXT)
    small = ParagraphStyle("s", parent=body, fontSize=7.5, leading=10, textColor=MUTED)
    r, a, an = bundle.request, bundle.agg, bundle.analysis
    el = [Paragraph(APP_NAME, h1), Paragraph(APP_SUBTITLE, small), Spacer(1, 8)]

    ident = [
        ["Wilayah", f"Kec. {bundle.kecamatan.name}, {bundle.kecamatan.display_kab}, Daerah Istimewa Yogyakarta"],
        ["Kode kecamatan", bundle.kecamatan.code],
        ["Tanggal & rentang", f"{r.day:%d/%m/%Y}, {r.start:%H:%M}–{r.end:%H:%M} WIB (Asia/Jakarta)"],
        ["Sumber data", bundle.decision.label or "-"],
        ["Alasan sumber", bundle.decision.reason],
        ["BMKG", f"{a.success}/{a.total} desa berhasil ({a.completeness:.0f}%); diambil {a.fetched_at_max or '-'}; "
                 f"produksi prakiraan {a.analysis_date or '-'}"],
    ]
    if bundle.om and bundle.om.ok:
        ident.append(["Open-Meteo", f"diambil {bundle.om.fetched_at}; model {bundle.om.meta.get('model')}; grid "
                                    f"{bundle.om.meta.get('latitude')}, {bundle.om.meta.get('longitude')}"])
    t = Table([[Paragraph(f"<b>{_esc(k)}</b>", body), Paragraph(_esc(v), body)] for k, v in ident],
              colWidths=[4.2 * cm, 22 * cm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, BLUE_L)]))
    el.append(t)

    el.append(Paragraph("Ringkasan Cuaca", h2))
    if an.ok:
        e = an.extremes
        el.append(Paragraph(f"Suhu tertinggi <b>{e['max']:.1f}°C</b> pukul {e['max_time']:%H.%M}; "
                            f"suhu terendah <b>{e['min']:.1f}°C</b> pukul {e['min_time']:%H.%M}.", body))
        for p in an.narrative:
            el.append(Paragraph(_esc(p), body))
        for n in an.notes:
            el.append(Paragraph(_esc(n), small))
    else:
        el.append(Paragraph("Tidak ada data pada rentang yang dipilih.", body))

    chart = temperature_chart(bundle.window)
    if chart:
        el += [Spacer(1, 6), chart]

    el.append(Paragraph("Tabel Prakiraan", h2))
    df = to_export_frame(bundle.window)
    if df.empty:
        el.append(Paragraph("Tidak ada data.", body))
    else:
        df = df.drop(columns=[c for c in ("Distribusi Kondisi",) if c in df.columns])
        data = [[Paragraph(f"<b>{_esc(c)}</b>", small) for c in df.columns]]
        data += [[Paragraph(_esc(v), small) for v in row] for row in df.astype(str).values.tolist()]
        tb = Table(data, repeatRows=1)
        tb.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), BLUE_L), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#E6E9EE")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F9FB")]),
        ]))
        el.append(tb)

    el.append(Paragraph("Peringatan Dini Cuaca (BMKG)", h2))
    w = bundle.warnings
    if w is None:
        el.append(Paragraph("Tidak diperiksa.", body))
    elif w.status == "error":
        el.append(Paragraph(f"Pemeriksaan gagal: {_esc(w.error)}. Ketiadaan peringatan pada kondisi ini tidak "
                            "berarti tidak ada risiko cuaca.", body))
    elif not w.alerts:
        el.append(Paragraph(_esc(w.message) + " Hal ini tidak berarti tidak ada risiko cuaca.", body))
    else:
        for al in w.alerts:
            el.append(Paragraph(f"<b>{_esc(al.event)}</b> — {_esc(al.area_desc)}; {al.effective} s.d. {al.expires}; "
                                f"urgensi {_esc(al.urgency)}, keparahan {_esc(al.severity)}. {_esc(al.description)}",
                                body))

    el.append(Paragraph("Metodologi & Keterbatasan", h2))
    el.append(Paragraph(_esc(a.method), body))
    if a.failed:
        el.append(Paragraph("Desa gagal diambil: " + _esc("; ".join(f"{f['desa'] or f['adm4']} ({f['error']})"
                                                                   for f in a.failed)), small))
    el.append(Paragraph("Prakiraan bukan kepastian; semakin jauh tanggal, semakin tinggi ketidakpastian. "
                        "Data Open-Meteo mewakili titik grid model terdekat, bukan seluruh kecamatan. "
                        "Sumber: BMKG (data.bmkg.go.id), Open-Meteo (open-meteo.com, CC BY 4.0).", small))
    el.append(Paragraph(f"Laporan dibuat {bundle.created_at:%d/%m/%Y %H:%M} WIB.", small))
    doc.build(el)
    return buf.getvalue()
