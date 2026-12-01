"""Ekspor CSV tabel prakiraan (dengan header metadata sebagai komentar)."""
from __future__ import annotations

import io

from core.data_processor import to_export_frame


def build_csv(bundle) -> bytes:
    df = to_export_frame(bundle.window)
    buf = io.StringIO()
    r = bundle.request
    buf.write(f"# Weather Intelligence — {bundle.region_label}, DIY\n")
    buf.write(f"# Tanggal {r.day:%d/%m/%Y}, {r.start:%H:%M}–{r.end:%H:%M} WIB (Asia/Jakarta)\n")
    buf.write(f"# Sumber: {bundle.decision.label}\n")
    if bundle.decision.source == "BMKG":
        a = bundle.agg
        buf.write(f"# Agregasi {a.success}/{a.total} desa; produksi prakiraan {a.analysis_date}\n")
    buf.write(f"# Dibuat: {bundle.created_at:%Y-%m-%d %H:%M} WIB\n")
    df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig")
