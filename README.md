# WEATHER INTELLIGENCE
**Weather Forecast & Meteorological Analysis — Yogyakarta Region**

Dashboard Streamlit untuk memantau, menganalisis, dan melaporkan prakiraan cuaca tingkat kecamatan di seluruh Daerah Istimewa Yogyakarta (5 kabupaten/kota), dengan fokus Kecamatan Prambanan, Kabupaten Sleman.

## Fitur
- **BMKG (sumber utama)**: prakiraan 3 hari, interval 3 jam, per desa/kelurahan (ADM4). Data diagregasi ke tingkat kecamatan dengan laporan kelengkapan (berhasil/gagal per desa).
- **Open-Meteo (sumber alternatif)**: dipakai bila tanggal/jam di luar horizon BMKG, dan untuk melengkapi tekanan udara & suhu terasa (selalu diberi label "via Open-Meteo"). Hingga 16 hari, interval 1 jam.
- **Tab Harian / Mingguan / Bulanan**: kartu per waktu, ringkasan 7 hari berlabel sumber per hari, tren 16 hari + statistik historis 10 tahun (ERA5, ditandai sebagai klimatologi, bukan prakiraan).
- Grafik Plotly (suhu + rentang antar-desa, kelembapan, angin, awan, curah & probabilitas hujan); panel suhu maks/min; analisis otomatis berbasis aturan (tanpa AI generatif).
- **Peringatan dini BMKG** (RSS + CAP): dicocokkan per kecamatan melalui poligon CAP atau nama wilayah, serta jendela waktu.
- Peta Folium/OpenStreetMap: titik desa (koordinat dari API BMKG), titik referensi kecamatan, dan titik grid Open-Meteo.
- Ekspor CSV, Excel (6 sheet), PDF; refresh data dengan batas interval; riwayat analisis per sesi.
- Timeout, retry + backoff, cache memori/disk (umur cache selalu ditampilkan), rate limit BMKG 55 req/menit.

## Instalasi
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Dataset wilayah (wajib, sekali saja)
Aplikasi **tidak** menyertakan kode wilayah yang ditulis tangan. Pada saat pertama dijalankan, aplikasi menampilkan layar penyiapan untuk mengunduh dataset resmi. Cara lain lewat CLI:

```bash
python -m services.region_service --build                # unduh kode Kepmendagri (cahyadsn/wilayah), filter prov 34, validasi
python -m services.region_service --build --with-coords  # + koordinat tiap desa dari API BMKG (±8 menit)
python -m services.region_service --build --sql wilayah.sql   # dari berkas lokal (.sql atau .csv kode,nama)
python -m services.region_service --validate
```
Validasi memeriksa: hanya provinsi 34, tepat 5 kab/kota (34.01, 34.02, 34.03, 34.04, 34.71), hierarki kode konsisten, format ADM4, jumlah desa wajar, dan koordinat di dalam bounding box DIY. Karena hanya kode `34.*` yang dimuat, Prambanan Sleman (`34.04.*`) tidak dapat tertukar dengan Prambanan Klaten (`33.10.*`, Jawa Tengah).

Koordinat yang belum ada akan terisi otomatis dari respons BMKG saat kecamatan dianalisis.

## Menjalankan
```bash
streamlit run app.py
```

## Pengujian
```bash
pytest -q
```
63 pengujian otomatis memakai mock API (hanya di `tests/`): parsing JSON BMKG & Open-Meteo, parsing XML RSS/CAP, dataset wilayah, agregasi, zona waktu, filter tanggal/jam, timeout & retry, data kosong, pemilihan sumber, pembangun HTML komponen, serta ekspor CSV/Excel/PDF.

## Struktur
```
app.py                  orkestrasi UI
config/                 settings.py, regions.json (dihasilkan)
services/               bmkg, openmeteo, warning, region, cache, http_client
core/                   aggregation, data_processor, weather_analyzer, weather_classifier, validator, pipeline
components/             overview_panel, header, forecast_cards, charts, weather_metrics, warning_panel, map_view, sidebar, ui, icons
exports/                csv, excel, pdf
assets/                 style.css, weather/*.svg, icons/*.svg
tests/
```

## Metodologi & batasan
- Agregasi kecamatan memakai rata-rata sederhana antar-desa (tanpa pembobotan luas). Hasilnya adalah ringkasan statistik dari prakiraan titik desa, bukan pengukuran seluruh wilayah.
- BMKG tidak menyediakan probabilitas hujan, tekanan, maupun suhu terasa. Nilai tersebut ditampilkan "Tidak tersedia" atau diambil dari Open-Meteo dengan label sumber.
- Data BMKG berinterval 3 jam dan tidak diinterpolasi menjadi per jam.
- Open-Meteo `best_match` mewakili titik grid model terdekat. Ketidakpastian bertambah seiring jauhnya tanggal.
- Tidak adanya peringatan aktif tidak berarti tidak ada risiko cuaca.

Atribusi: **BMKG** (Badan Meteorologi, Klimatologi, dan Geofisika), **Open-Meteo** (CC BY 4.0), **© kontributor OpenStreetMap**.
