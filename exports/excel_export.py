"""Ekspor Excel multi-sheet (Prakiraan, Ringkasan, Mingguan, Desa, Peringatan, Metodologi)."""
from __future__ import annotations

import io

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core.data_processor import to_export_frame

HEAD_FILL = PatternFill("solid", fgColor="DCEEFF")


def _summary_rows(bundle) -> list[tuple[str, str]]:
    r, a, an = bundle.request, bundle.agg, bundle.analysis
    rows = [
        ("Wilayah", f"{bundle.region_label}, Daerah Istimewa Yogyakarta"),
        ("Kode kecamatan", bundle.kecamatan.code),
        ("Tanggal", f"{r.day:%d/%m/%Y}"),
        ("Rentang waktu", f"{r.start:%H:%M}–{r.end:%H:%M} WIB"),
        ("Sumber", bundle.decision.label or "-"),
        ("Alasan pemilihan sumber", bundle.decision.reason),
        ("BMKG desa berhasil", f"{a.success}/{a.total} ({a.completeness:.0f}%)"),
        ("BMKG waktu pengambilan", str(a.fetched_at_max or "-")),
        ("BMKG waktu produksi prakiraan", str(a.analysis_date or "-")),
    ]
    if bundle.om and bundle.om.ok:
        rows += [("Open-Meteo waktu pengambilan", str(bundle.om.fetched_at)),
                 ("Open-Meteo titik grid", f"{bundle.om.meta.get('latitude')}, {bundle.om.meta.get('longitude')}"),
                 ("Open-Meteo model", bundle.om.meta.get("model", "-"))]
    if an.ok:
        e = an.extremes
        rows += [("Suhu tertinggi", f"{e['max']:.1f} °C pukul {e['max_time']:%H:%M}"),
                 ("Suhu terendah", f"{e['min']:.1f} °C pukul {e['min_time']:%H:%M}")]
        rows += [(f"Analisis {i + 1}", p) for i, p in enumerate(an.narrative)]
    rows.append(("Dibuat", f"{bundle.created_at:%Y-%m-%d %H:%M} WIB"))
    return rows


def _style(ws):
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = HEAD_FILL
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for i, col in enumerate(ws.columns, 1):
        width = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, width + 2), 80)
    ws.freeze_panes = "A2"


def build_excel(bundle) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        to_export_frame(bundle.window).to_excel(xw, sheet_name="Prakiraan", index=False)
        pd.DataFrame(_summary_rows(bundle), columns=["Item", "Nilai"]).to_excel(xw, sheet_name="Ringkasan", index=False)
        if not bundle.weekly.empty:
            w = bundle.weekly.copy()
            w = w[["date", "source", "condition", "temp_min", "temp_max", "precip_prob_max", "precip_total",
                   "wind_max", "partial"]]
            w.columns = ["Tanggal", "Sumber", "Kondisi Dominan", "Suhu Min (°C)", "Suhu Maks (°C)",
                         "Prob. Hujan Maks (%)", "Total Hujan (mm)", "Angin Maks (km/jam)", "Data Parsial"]
            w.round(1).to_excel(xw, sheet_name="Mingguan", index=False)
        desa = [{"Kode ADM4": d["code"], "Desa/Kelurahan": d["name"],
                 "Lat (BMKG)": d.get("lat"), "Lon (BMKG)": d.get("lon"),
                 "Status": next((f"GAGAL: {f['error']}" for f in bundle.agg.failed if f["adm4"] == d["code"]),
                                "Berhasil")} for d in bundle.kecamatan.desa]
        pd.DataFrame(desa).to_excel(xw, sheet_name="Desa", index=False)
        warns = bundle.warnings
        if warns and warns.alerts:
            wd = pd.DataFrame([{"Jenis": a.event, "Wilayah": a.area_desc, "Mulai": str(a.effective),
                                "Berakhir": str(a.expires), "Urgensi": a.urgency, "Keparahan": a.severity,
                                "Deskripsi": a.description} for a in warns.alerts])
        else:
            msg = warns.message if warns and warns.status == "ok" else (warns.error if warns else "Tidak diperiksa")
            wd = pd.DataFrame([{"Keterangan": msg}])
        wd.to_excel(xw, sheet_name="Peringatan", index=False)
        pd.DataFrame([{"Metodologi": bundle.agg.method}]).to_excel(xw, sheet_name="Metodologi", index=False)
        for ws in xw.book.worksheets:
            _style(ws)
    return buf.getvalue()
