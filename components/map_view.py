"""Peta lokasi kecamatan (Folium + OpenStreetMap)."""
from __future__ import annotations

from components.ui import esc, md


def build_map(bundle):
    import folium

    point = bundle.point
    if point is None:
        return None
    m = folium.Map(location=point, zoom_start=13, tiles="OpenStreetMap", control_scale=True,
                   zoom_control=True, attribution_control=True)
    pts = []
    for d in bundle.agg.lokasi:
        pts.append((d["lat"], d["lon"]))
        folium.CircleMarker(
            (d["lat"], d["lon"]), radius=5, color="#4C9BDD", weight=2, fill=True, fill_color="#FFFFFF",
            fill_opacity=1, tooltip=f"{d['desa']} ({d['adm4']})",
            popup=folium.Popup(f"<b>{esc(d['desa'])}</b><br>ADM4 {esc(d['adm4'])}<br>"
                               f"{d['lat']:.5f}, {d['lon']:.5f}<br><i>Koordinat: API BMKG</i>", max_width=220),
        ).add_to(m)
    folium.Marker(
        point,
        tooltip=f"{bundle.kecamatan.name} — titik referensi",
        popup=folium.Popup(
            f"<b>{esc(bundle.kecamatan.name)}</b><br>{esc(bundle.kecamatan.display_kab)}<br>"
            f"Titik referensi = rata-rata koordinat desa (BMKG).<br><i>Bukan batas administrasi kecamatan.</i>",
            max_width=240),
        icon=folium.Icon(color="blue", icon="info-sign"),
    ).add_to(m)
    if bundle.om and bundle.om.ok and bundle.om.meta.get("latitude") is not None:
        g = (bundle.om.meta["latitude"], bundle.om.meta["longitude"])
        folium.CircleMarker(g, radius=6, color="#F5B52E", weight=3, fill=False,
                            tooltip="Titik grid model Open-Meteo").add_to(m)
        pts.append(g)
    if len(pts) >= 2:
        lats, lons = [p[0] for p in pts], [p[1] for p in pts]
        m.fit_bounds([(min(lats), min(lons)), (max(lats), max(lons))], padding=(18, 18))
    return m


def render(st, bundle) -> None:
    md(st, f'<div class="section-title"><h4>Lokasi</h4><span class="hint">{esc(bundle.kecamatan.name)}</span></div>')
    m = build_map(bundle)
    if m is None:
        md(st, '<div class="notice warn">Koordinat belum tersedia (diperoleh dari respons BMKG). '
               'Peta tidak ditampilkan agar tidak memakai koordinat karangan.</div>')
        return
    try:
        from streamlit_folium import st_folium
        st_folium(m, height=300, use_container_width=True, returned_objects=[], key=f"map_{bundle.kecamatan.code}")
    except ImportError:
        st.components.v1.html(m.get_root().render(), height=300)
    md(st, '<div class="an-note">● Biru: titik desa/kelurahan (koordinat BMKG) · Penanda: titik referensi '
           'kecamatan (rata-rata), bukan batas wilayah · ○ Kuning: titik grid model Open-Meteo.</div>')
