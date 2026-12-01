"""WEATHER INTELLIGENCE — Dashboard prakiraan & analisis cuaca Prambanan dan seluruh DIY.

Jalankan:  streamlit run app.py
"""
from __future__ import annotations

import time as _time

import streamlit as st

from components import charts, forecast_cards, header, map_view, overview_panel, sidebar, warning_panel, weather_metrics
from components.ui import esc, fmt_dt, md, source_badge
from config.settings import (
    APP_NAME,
    APP_SUBTITLE,
    CSS_PATH,
    REFRESH_MIN_INTERVAL_SEC,
    REGIONS_PATH,
    SOURCE_BMKG,
    SOURCE_OPENMETEO,
)
from core.pipeline import AnalysisRequest, run_analysis
from core.validator import validate_inputs
from exports.csv_export import build_csv
from exports.excel_export import build_excel
from exports.pdf_export import build_pdf
from services import openmeteo_service
from services.region_service import (
    RegionDatasetInvalid,
    RegionDatasetMissing,
    RegionRepository,
    download_and_build,
)

st.set_page_config(page_title="Weather Intelligence — DIY", page_icon="🌤️", layout="wide",
                   initial_sidebar_state="collapsed")


# ---------------------------------------------------------------------------
# Utilitas
# ---------------------------------------------------------------------------
def load_css() -> None:
    try:
        st.markdown(f"<style>{CSS_PATH.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)
    except OSError:
        st.warning("assets/style.css tidak ditemukan — tampilan memakai gaya bawaan.")


@st.cache_resource(show_spinner=False)
def _load_repo(mtime: float) -> RegionRepository:
    return RegionRepository.load(REGIONS_PATH)


def get_repo() -> RegionRepository:
    mtime = REGIONS_PATH.stat().st_mtime if REGIONS_PATH.exists() else 0.0
    return _load_repo(mtime)


def setup_screen(err: str) -> None:
    """Ditampilkan bila dataset wilayah belum ada/invalid. Tidak ada kode wilayah yang dikarang."""
    md(st, f'<h2 style="margin-bottom:0">{APP_NAME}</h2><div class="an-note">{APP_SUBTITLE}</div>')
    md(st, f'<div class="notice warn" style="margin-top:14px">Dataset wilayah administrasi DIY belum tersedia '
           f'atau tidak valid: {esc(err)}</div>')
    st.write("Aplikasi memerlukan daftar resmi kode wilayah (Kepmendagri) hingga tingkat desa/kelurahan "
             "(ADM4) agar dapat memanggil API BMKG. Dataset akan diunduh dari repositori publik "
             "`cahyadsn/wilayah`, difilter untuk provinsi 34 (DIY), lalu divalidasi.")
    c1, c2 = st.columns(2)
    with c1:
        coords = st.checkbox("Sekaligus ambil koordinat setiap desa dari API BMKG (±8 menit, mematuhi rate limit)")
        if st.button("Unduh & validasi dataset wilayah", type="primary"):
            bar = st.progress(0.0, text="Mengunduh dataset kode wilayah…")
            try:
                def prog(i, n, d):
                    bar.progress(i / n, text=f"Koordinat BMKG {i}/{n}: {d['name']}")
                ds, warns = download_and_build(with_coords=coords, progress=prog)
                st.success(f"Dataset tersimpan: {ds['meta']['counts']}")
                for w in warns:
                    st.warning(w)
                st.cache_resource.clear()
                _time.sleep(0.6)
                st.rerun()
            except RegionDatasetInvalid as exc:
                st.error(str(exc))
    with c2:
        up = st.file_uploader("…atau unggah wilayah.sql / CSV (kode,nama) dari sumber resmi", type=["sql", "csv"])
        if up is not None and st.button("Proses berkas"):
            tmp = REGIONS_PATH.parent / f"_upload_{up.name}"
            tmp.write_bytes(up.getvalue())
            try:
                ds, warns = download_and_build(sql_path=str(tmp))
                st.success(f"Dataset tersimpan: {ds['meta']['counts']}")
                st.cache_resource.clear()
                st.rerun()
            except RegionDatasetInvalid as exc:
                st.error(str(exc))
            finally:
                tmp.unlink(missing_ok=True)


def current_request() -> AnalysisRequest:
    ss = st.session_state
    return AnalysisRequest(day=ss.inp_date, start=ss.inp_start, end=ss.inp_end, kab_code=ss.inp_kab,
                           kec_code=ss.inp_kec, allow_alt=ss.inp_alt)


def request_refresh() -> None:
    st.session_state.refresh_requested = True


def execute(repo, req: AnalysisRequest, force: bool, holder) -> None:
    with holder:
        bar = st.progress(0.0, text="Mengambil data BMKG per desa/kelurahan…")

        def prog(i, n, code):
            bar.progress(i / n, text=f"BMKG {i}/{n} desa · {code}")

        try:
            bundle = run_analysis(req, repo, force=force, progress=prog)
        except Exception as exc:  # error tak terduga ditampilkan, tidak disembunyikan
            bar.empty()
            st.error(f"Analisis gagal: {exc.__class__.__name__}: {exc}")
            return
        bar.empty()
    st.session_state.bundle = bundle
    st.session_state.exports = None
    st.session_state.pop("history_stats", None)
    sidebar.add_history(st, bundle)
    if force:
        st.session_state.last_forced = _time.time()


def get_exports(bundle) -> dict:
    cached = st.session_state.get("exports")
    if cached and cached[0] is bundle:
        return cached[1]
    slug = f"cuaca_{bundle.kecamatan.name.lower().replace(' ', '_')}_{bundle.request.day:%Y%m%d}"
    out = {}
    for label, fn, ext, mime in [
        ("CSV", build_csv, "csv", "text/csv"),
        ("Excel", build_excel, "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("PDF", build_pdf, "pdf", "application/pdf"),
    ]:
        try:
            out[label] = (fn(bundle), f"{slug}.{ext}", mime)
        except Exception as exc:
            st.toast(f"Ekspor {label} gagal: {exc}")
    st.session_state.exports = (bundle, out)
    return out


# ---------------------------------------------------------------------------
# Halaman
# ---------------------------------------------------------------------------
load_css()
try:
    repo = get_repo()
except (RegionDatasetMissing, RegionDatasetInvalid, FileNotFoundError, ValueError) as exc:
    setup_screen(str(exc) or "berkas config/regions.json tidak ditemukan")
    st.stop()

sidebar.init_state(st, repo)
ss = st.session_state
bundle = ss.get("bundle")

left, right = st.columns([27, 73], gap="medium")

# ============================ KOLOM KIRI ===================================
with left:
    with st.container(key="overview"):
        top = st.container()
        clicked = sidebar.search_panel(st, repo, expanded=bundle is None)
        status_holder = st.container()
        hero = st.container()

    # --- jalankan analisis (tombol / riwayat / refresh / pemuatan pertama)
    run_reason = None
    if clicked:
        run_reason = "button"
    elif ss.pop("run_requested", False):
        run_reason = "history"
    elif ss.pop("refresh_requested", False):
        run_reason = "refresh"
    elif bundle is None and not ss.get("auto_ran"):
        run_reason = "initial"
        ss.auto_ran = True

    if run_reason:
        req = bundle.request if (run_reason == "refresh" and bundle) else current_request()
        v = validate_inputs(req.day, req.start, req.end, req.kab_code, req.kec_code, repo=repo,
                            allow_alt=req.allow_alt)
        if not v.ok:
            with status_holder:
                for e in v.errors:
                    md(st, f'<div class="notice err">{esc(e)}</div>')
        else:
            force = False
            if run_reason == "refresh":
                since = _time.time() - ss.get("last_forced", 0)
                if since < REFRESH_MIN_INTERVAL_SEC:
                    with status_holder:
                        md(st, f'<div class="notice warn">Refresh terakhir {since:.0f} detik lalu. Untuk menjaga '
                               f'batas akses API, data dari cache dipakai; coba lagi setelah '
                               f'{REFRESH_MIN_INTERVAL_SEC - since:.0f} detik.</div>')
                else:
                    force = True
            for w in v.warnings:
                with status_holder:
                    md(st, f'<div class="notice">{esc(w)}</div>')
            execute(repo, req, force, status_holder)
            bundle = ss.get("bundle")

    if bundle is not None and (current_request() != bundle.request):
        with status_holder:
            md(st, '<div class="notice">Input berubah — tekan <b>ANALISIS CUACA</b> untuk memperbarui.</div>')

    exports = get_exports(bundle) if bundle is not None else None

    with top:
        c_menu, c_loc = st.columns([1, 3], vertical_alignment="center")
        with c_menu:
            sidebar.menu(st, bundle, request_refresh, exports)
        with c_loc:
            if bundle is not None:
                md(st, overview_panel.location_html(bundle.kecamatan.name, bundle.kecamatan.display_kab))
            else:
                kec = repo.get_kecamatan(ss.inp_kec)
                md(st, overview_panel.location_html(kec.name, kec.display_kab))

    with hero:
        selected_time = None
        if bundle is not None and not bundle.window.empty and len(bundle.window) > 1:
            times = list(bundle.window["time"])
            selected_time = st.select_slider(
                "Tampilkan kondisi pukul", options=times, value=times[0],
                format_func=lambda t: t.strftime("%H.%M"), key=f"sel_{id(bundle)}")
        overview_panel.render(st, bundle, selected_time)

# ============================ KOLOM KANAN ==================================
with right:
    tab = header.render(st)

    if bundle is None:
        md(st, '<div class="notice" style="margin-top:14px">Pilih kabupaten/kota, kecamatan, tanggal, dan jam, '
               'lalu tekan <b>ANALISIS CUACA</b>.</div>')
        st.stop()

    if bundle.decision.source is None:
        md(st, f'<div class="notice err" style="margin-top:12px">{esc(bundle.decision.reason)}</div>')

    # -------------------------------- HARIAN --------------------------------
    if tab == "Harian":
        if bundle.decision.source:
            forecast_cards.render(st, bundle, selected_time)
            c1, c2, c3 = st.columns([1.32, 1, 1], gap="small")
            with c1:
                with st.container(key="chartcard"):
                    charts.render_hourly(st, bundle)
            with c2:
                with st.container(key="extremecard"):
                    weather_metrics.render(st, bundle)
            with c3:
                with st.container(key="mapcard"):
                    map_view.render(st, bundle)
        else:
            with st.container(key="mapcard"):
                map_view.render(st, bundle)

    # ------------------------------- MINGGUAN -------------------------------
    elif tab == "Mingguan":
        with st.container(key="weekcard"):
            srcs = set(bundle.weekly["source"]) if not bundle.weekly.empty else set()
            badges = " ".join(source_badge(s) for s in sorted(srcs))
            md(st, f'<div class="section-title"><h4>Prakiraan 7 Hari &nbsp;{badges}</h4>'
                   f'<span class="hint">mulai {bundle.request.day:%d/%m/%Y}</span></div>')
            md(st, forecast_cards.weekly_cards_html(bundle.weekly))
            fig = charts.weekly_figure(bundle.weekly)
            if fig is not None:
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
            notes = ["Hari dengan label BMKG adalah agregasi kecamatan dari prakiraan resmi BMKG (interval 3 jam); "
                     "BMKG tidak menyediakan probabilitas hujan."]
            if SOURCE_OPENMETEO in srcs:
                notes.append("Hari berlabel Open-Meteo berasal dari model global pada titik grid terdekat — "
                             "bukan prakiraan BMKG. Ketidakpastian meningkat pada hari-hari yang lebih jauh.")
            n = len(bundle.weekly)
            if n < 7:
                notes.append(f"Hanya {n} hari yang tersedia dari sumber aktif"
                             + ("" if bundle.request.allow_alt else
                                " — aktifkan Open-Meteo untuk melengkapi 7 hari.") + ".")
            if not bundle.weekly.empty and bundle.weekly["partial"].any():
                notes.append("Hari bertanda 'parsial' tidak memiliki slot lengkap 24 jam pada data.")
            md(st, "".join(f'<div class="an-note">• {esc(x)}</div>' for x in notes))

    # -------------------------------- BULANAN -------------------------------
    else:
        with st.container(key="monthcard"):
            md(st, '<div class="section-title"><h4>Tren & Konteks Bulanan</h4>'
                   '<span class="hint">bukan prakiraan harian sebulan penuh</span></div>')
            md(st, '<div class="notice">Prakiraan cuaca harian yang tersedia maksimal 16 hari (Open-Meteo) dan '
                   '±3 hari (BMKG). Tab ini menampilkan tren prakiraan yang tersedia, ditambah statistik '
                   'historis sebagai konteks klimatologis — statistik historis BUKAN prakiraan.</div>')
            om = bundle.om
            if om is not None and om.ok:
                md(st, f'<div class="section-title" style="margin-top:8px"><h4>Tren prakiraan '
                       f'{len(om.daily)} hari</h4>{source_badge(SOURCE_OPENMETEO)}</div>')
                fig = charts.daily_trend_figure(om.daily)
                if fig is not None:
                    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
            else:
                md(st, '<div class="notice warn">Tren 16 hari memerlukan sumber Open-Meteo '
                       '(aktifkan pada panel pencarian) atau Open-Meteo gagal diambil.</div>')
                if not bundle.agg.df.empty:
                    md(st, f'<div class="section-title"><h4>Horizon BMKG</h4>{source_badge(SOURCE_BMKG)}</div>')
                    wfig = charts.weekly_figure(bundle.weekly)
                    if wfig is not None:
                        st.plotly_chart(wfig, use_container_width=True, config={"displayModeBar": False})

            month = bundle.request.day.month
            md(st, f'<div class="section-title" style="margin-top:10px"><h4>Statistik historis bulan '
                   f'{bundle.request.day:%m} (reanalisis ERA5)</h4><span class="badge muted">Klimatologi</span></div>')
            if bundle.point is None:
                md(st, '<div class="notice warn">Koordinat belum tersedia untuk statistik historis.</div>')
            else:
                key = (bundle.kecamatan.code, month)
                hist = ss.get("history_stats")
                if st.button("Muat statistik historis 10 tahun", key="load_hist") or (hist and hist[0] == key):
                    if not hist or hist[0] != key:
                        with st.spinner("Mengambil arsip Open-Meteo…"):
                            hist = (key, openmeteo_service.fetch_month_history(bundle.point[0], bundle.point[1], month))
                        ss.history_stats = hist
                    h = hist[1]
                    if not h.ok:
                        md(st, f'<div class="notice err">Statistik historis gagal: {esc(h.error)}</div>')
                    else:
                        s = h.summary
                        md(st, f'<div class="src-grid"><div><b>{s["tmax_mean"]:.1f}°C</b>rata-rata suhu maks harian</div>'
                               f'<div><b>{s["tmin_mean"]:.1f}°C</b>rata-rata suhu min harian</div>'
                               f'<div><b>{s["precip_total_mean"]:.0f} mm</b>rata-rata total hujan sebulan</div>'
                               f'<div><b>{s["rainy_days_mean"]:.0f} hari</b>rata-rata hari hujan (≥1 mm)</div></div>')
                        st.plotly_chart(charts.history_figure(h.table), use_container_width=True,
                                        config={"displayModeBar": False})
                        md(st, f'<div class="an-note">Periode {s["period"]}, titik grid reanalisis terdekat '
                               f'(Open-Meteo Historical Weather API). Diambil {fmt_dt(h.fetched_at)}'
                               f'{" (cache)" if h.from_cache else ""}. Ini konteks iklim, bukan prakiraan.</div>')

    # ---------------------- peringatan & sumber (semua tab) ------------------
    with st.container(key="warncard"):
        warning_panel.render(st, bundle.warnings)
    with st.container(key="sourcecard"):
        md(st, sidebar.source_info_html(bundle))
        if exports:
            cols = st.columns(len(exports))
            for col, (label, (data, fname, mime)) in zip(cols, exports.items()):
                with col:
                    st.download_button(f"Unduh {label}", data=data, file_name=fname, mime=mime,
                                       use_container_width=True, key=f"dl_{label}")
    md(st, f'<div class="an-note" style="text-align:center;margin-top:8px">{APP_NAME} · Sumber data: BMKG '
           f'(Badan Meteorologi, Klimatologi, dan Geofisika) & Open-Meteo · Zona waktu Asia/Jakarta (WIB)</div>')
