"""Panel pencarian (input pengguna) dan menu (refresh, riwayat, informasi sumber).

Nama modul dipertahankan sesuai struktur proyek; panel ditampilkan di dalam
panel kiri (bukan sidebar standar Streamlit) agar sesuai desain referensi.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from components.ui import esc, fmt_dt, md
from config.settings import (
    BMKG_DOC_URL,
    BMKG_WARNING_DOC_URL,
    DEFAULT_KABKOTA_CODE,
    DEFAULT_KECAMATAN_NAME,
    OPENMETEO_DOC_URL,
    PROVINCE_NAME,
    TZ,
)


def default_window(now: datetime | None = None):
    now = now or datetime.now(TZ)
    if now.hour >= 21:
        return (now + timedelta(days=1)).date(), time(0, 0), time(23, 0)
    return now.date(), time(now.hour, 0), time(23, 0)


def init_state(st, repo) -> None:
    ss = st.session_state
    if "inp_kab" not in ss:
        d, s, e = default_window()
        ss.inp_kab = DEFAULT_KABKOTA_CODE
        kec = repo.find_kecamatan(DEFAULT_KECAMATAN_NAME, DEFAULT_KABKOTA_CODE)
        ss.inp_kec = kec.code if kec else repo.list_kecamatan(DEFAULT_KABKOTA_CODE)[0]["code"]
        ss.inp_date, ss.inp_start, ss.inp_end = d, s, e
        ss.inp_alt = True
    ss.setdefault("history", [])


def search_panel(st, repo, expanded: bool) -> bool:
    """Menampilkan input; mengembalikan True bila tombol ANALISIS CUACA ditekan."""
    ss = st.session_state
    kabs = repo.list_kabkota()
    kab_names = {k["code"]: k["name"] for k in kabs}
    with st.expander("Cari wilayah & waktu prakiraan", expanded=expanded):
        st.selectbox("Provinsi", [PROVINCE_NAME], disabled=True, key="inp_prov")
        st.selectbox("Kabupaten/Kota", list(kab_names), format_func=lambda c: kab_names[c], key="inp_kab")
        kecs = repo.list_kecamatan(ss.inp_kab)
        kec_names = {k["code"]: k["name"] for k in kecs}
        if ss.get("inp_kec") not in kec_names:
            ss.inp_kec = next(iter(kec_names))
        st.selectbox("Kecamatan", list(kec_names), format_func=lambda c: f"{kec_names[c]}", key="inp_kec")
        st.caption(f"Kode wilayah: {ss.inp_kec} · {len(repo.get_kecamatan(ss.inp_kec).desa)} desa/kelurahan")
        st.date_input("Tanggal prakiraan", key="inp_date", format="DD/MM/YYYY",
                      min_value=datetime.now(TZ).date())
        c1, c2 = st.columns(2)
        with c1:
            st.time_input("Jam mulai", key="inp_start", step=timedelta(hours=1))
        with c2:
            st.time_input("Jam selesai", key="inp_end", step=timedelta(hours=1))
        st.toggle("Gunakan Open-Meteo di luar horizon BMKG", key="inp_alt",
                  help="BMKG menyediakan prakiraan ±3 hari. Open-Meteo (model global) hingga 16 hari "
                       "dan juga melengkapi tekanan udara & suhu terasa yang tidak tersedia di BMKG.")
        return st.button("ANALISIS CUACA", key="analyze_btn", use_container_width=True)


def _restore(entry: dict):
    import streamlit as st
    ss = st.session_state
    ss.inp_kab, ss.inp_kec = entry["kab"], entry["kec"]
    today = datetime.now(TZ).date()
    ss.inp_date = max(entry["date"], today)
    ss.inp_start, ss.inp_end = entry["start"], entry["end"]
    ss.inp_alt = entry["alt"]
    ss.run_requested = True


def menu(st, bundle, refresh_cb, exports: dict | None) -> None:
    with st.popover("☰", use_container_width=False):
        md(st, '<div class="section-title"><h4>Menu</h4></div>')
        disabled = bundle is None
        st.button("⟳  Refresh data", key="refresh_btn", on_click=refresh_cb, disabled=disabled,
                  use_container_width=True,
                  help="Mengambil ulang data dari API dengan tetap mematuhi batas akses (≤55 request/menit BMKG).")
        if exports:
            st.markdown("**Unduh laporan**")
            for label, (data, fname, mime) in exports.items():
                st.download_button(label, data=data, file_name=fname, mime=mime, use_container_width=True,
                                   key=f"dl_menu_{label}")
        st.markdown("**Riwayat analisis (sesi ini)**")
        hist = st.session_state.get("history", [])
        if not hist:
            st.caption("Belum ada riwayat.")
        for i, h in enumerate(reversed(hist[-10:])):
            st.button(f"{h['label']} · {h['date']:%d/%m} {h['start']:%H.%M}–{h['end']:%H.%M}",
                      key=f"hist_{i}", on_click=_restore, args=(h,), use_container_width=True)
        st.markdown("**Sumber data**")
        md(st, f'<div class="an-note">BMKG — <a href="{BMKG_DOC_URL}" target="_blank">Prakiraan Cuaca</a> · '
               f'<a href="{BMKG_WARNING_DOC_URL}" target="_blank">Peringatan Dini</a><br>'
               f'Open-Meteo — <a href="{OPENMETEO_DOC_URL}" target="_blank">Forecast API</a> (CC BY 4.0)<br>'
               f'Peta © kontributor OpenStreetMap</div>')


def add_history(st, bundle) -> None:
    r = bundle.request
    entry = {"label": f"{bundle.kecamatan.name}", "kab": r.kab_code, "kec": r.kec_code, "date": r.day,
             "start": r.start, "end": r.end, "alt": r.allow_alt, "at": bundle.created_at,
             "source": bundle.decision.source}
    hist = st.session_state.setdefault("history", [])
    hist[:] = [h for h in hist if (h["kec"], h["date"], h["start"], h["end"]) !=
               (entry["kec"], entry["date"], entry["start"], entry["end"])]
    hist.append(entry)


def source_info_html(bundle) -> str:
    agg = bundle.agg
    bm_status = ("status-ok", "Berhasil") if agg.success == agg.total else \
        ("status-warn", "Sebagian gagal") if agg.success else ("status-err", "Gagal")
    if bundle.om is None:
        om_status = ("status-warn", "Tidak digunakan")
    elif bundle.om.ok:
        om_status = ("status-ok", "Berhasil" + (" (cache)" if bundle.om.from_cache else ""))
    else:
        om_status = ("status-err", "Gagal")
    w = bundle.warnings
    w_status = ("status-warn", "Tidak diperiksa") if w is None else \
        ("status-ok", "Berhasil") if w.status == "ok" else ("status-err", "Gagal")
    om_meta = ""
    if bundle.om and bundle.om.ok:
        m = bundle.om.meta
        om_meta = (f"<div><b>Open-Meteo</b>Diambil {fmt_dt(bundle.om.fetched_at)}<br>Model {esc(m.get('model'))}"
                   f" · grid {m.get('latitude')}, {m.get('longitude')} · elevasi {m.get('elevation')} m</div>")
    failed = ""
    if agg.failed:
        lst = "; ".join(f"{esc(f['desa'] or f['adm4'])} ({esc(f['error'])})" for f in agg.failed[:8])
        failed = f'<div class="notice warn" style="margin-top:10px">Desa gagal diambil ({len(agg.failed)}): {lst}</div>'
    approx = ""
    if bundle.decision.approx:
        approx = ('<div class="notice">Rentang jam lebih sempit daripada interval data; '
                  'ditampilkan slot terdekat sebelum jam mulai.</div>')
    errs = "".join(f'<div class="notice err">{esc(e)}</div>' for e in bundle.errors)
    cache_txt = (f"{agg.from_cache} dari cache" if agg.from_cache else "semua baru diambil")
    return (
        '<div class="section-title"><h4>Informasi Sumber & Status</h4></div>'
        '<div class="src-grid">'
        f'<div><b>Sumber terpilih</b>{esc(bundle.decision.label or "-")}<br>{esc(bundle.decision.reason)}</div>'
        f'<div><b>Status API</b>BMKG prakiraan: <span class="{bm_status[0]}">{bm_status[1]}</span><br>'
        f'Open-Meteo: <span class="{om_status[0]}">{om_status[1]}</span><br>'
        f'BMKG peringatan dini: <span class="{w_status[0]}">{w_status[1]}</span></div>'
        f'<div><b>BMKG — data diproses</b>{agg.success} dari {agg.total} desa/kelurahan '
        f'({agg.completeness:.0f}%)<br>{cache_txt}<br>Diambil {fmt_dt(agg.fetched_at_max)}</div>'
        f'<div><b>Waktu produksi prakiraan BMKG</b>{fmt_dt(agg.analysis_date)}</div>'
        f'{om_meta}</div>{failed}{approx}{errs}'
        f'<div class="an-note" style="margin-top:10px"><b>Metodologi agregasi:</b> {esc(agg.method)}</div>'
        + ('<div class="an-note">Open-Meteo dihitung pada titik grid model terdekat dari titik referensi '
           'kecamatan; nilainya mewakili titik/grid tersebut, bukan seluruh kecamatan. Semakin jauh tanggal '
           'prakiraan, semakin tinggi ketidakpastiannya.</div>' if bundle.om and bundle.om.ok else "")
    )
