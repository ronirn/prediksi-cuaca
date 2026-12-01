"""Pengujian parser & validasi dataset wilayah (kode SINTETIS 34.90/34.91/33.90)."""
import json

import pytest

from services import region_service
from services.region_service import (
    RegionDatasetInvalid,
    RegionRepository,
    build_hierarchy,
    download_and_build,
    parse_wilayah_sql,
    validate_dataset,
)

SAMPLE_SQL = """
INSERT INTO wilayah (kode, nama) VALUES
('33','Jawa Tengah'),
('33.90','Kab. Uji Klaten'),
('33.90.01','Prambanan'),
('33.90.01.2001','Desa Klaten Satu'),
('34','Daerah Istimewa Yogyakarta'),
('34.90','Kab. Uji Sleman'),
('34.90.01','Prambanan'),
('34.90.01.2001','Desa Uji Satu'),
('34.90.01.2002','Desa D\\'Uji'),
('34.90.02','Kecamatan Lain'),
('34.90.02.2001','Desa Uji Tiga'),
('34.91','Kota Uji'),
('34.91.01','Kemantren Uji'),
('34.91.01.1001','Kelurahan Uji');
"""


def _patched_expected(monkeypatch):
    monkeypatch.setattr(region_service, "EXPECTED_KABKOTA_CODES", {"34.90", "34.91"})
    monkeypatch.setattr(region_service, "EXPECTED_DESA_RANGE", (1, 10))


def test_parse_sql_only_takes_province_34():
    rows = parse_wilayah_sql(SAMPLE_SQL, "34")
    codes = [c for c, _ in rows]
    assert all(c.startswith("34") for c in codes)
    assert "33.90.01" not in codes
    assert ("34.90.01.2002", "Desa D'Uji") in rows


def test_prambanan_sleman_not_klaten(monkeypatch):
    _patched_expected(monkeypatch)
    repo = RegionRepository(build_hierarchy(parse_wilayah_sql(SAMPLE_SQL, "34"), {"name": "uji"}))
    kec = repo.find_kecamatan("Prambanan", "34.90")
    assert kec.code == "34.90.01" and kec.kab_code == "34.90"
    assert [d["code"] for d in kec.desa] == ["34.90.01.2001", "34.90.01.2002"]
    assert all(d["code"].startswith("34.") for d in kec.desa)
    assert repo.kecamatan_belongs("34.90.01", "34.90")
    assert not repo.kecamatan_belongs("34.90.01", "34.91")


def test_validation_detects_unexpected_kabkota():
    ds = build_hierarchy(parse_wilayah_sql(SAMPLE_SQL, "34"), {"name": "uji"})
    errors, _ = validate_dataset(ds)
    assert any("Kode kabupaten/kota" in e for e in errors)
    with pytest.raises(RegionDatasetInvalid):
        RegionRepository(ds)


def test_validation_flags_coordinates_outside_diy(monkeypatch):
    _patched_expected(monkeypatch)
    ds = build_hierarchy(parse_wilayah_sql(SAMPLE_SQL, "34"), {"name": "uji"})
    ds["kabkota"][0]["kecamatan"][0]["desa"][0].update(lat=-6.2, lon=106.8)
    errors, warnings = validate_dataset(ds)
    assert not errors and any("bounding box" in w for w in warnings)


def test_download_and_build_writes_file(monkeypatch, tmp_path):
    _patched_expected(monkeypatch)
    out = tmp_path / "regions.json"
    ds, _ = download_and_build(out_path=out, getter=lambda url, **kw: SAMPLE_SQL)
    saved = json.loads(out.read_text())
    assert saved["meta"]["counts"] == {"kabkota": 2, "kecamatan": 3, "desa": 4}
    assert saved["meta"]["source_url"].startswith("https://raw.githubusercontent.com/cahyadsn/wilayah")


def test_download_failure_is_reported(monkeypatch, tmp_path):
    def boom(url, **kw):
        raise RuntimeError("offline")
    with pytest.raises(RegionDatasetInvalid, match="offline"):
        download_and_build(out_path=tmp_path / "r.json", getter=boom)


def test_reference_point_is_mean_of_bmkg_coords(monkeypatch):
    _patched_expected(monkeypatch)
    repo = RegionRepository(build_hierarchy(parse_wilayah_sql(SAMPLE_SQL, "34"), {"name": "uji"}))
    kec = repo.get_kecamatan("34.90.01")
    assert kec.reference_point() is None
    repo.update_desa_coords("34.90.01", {"34.90.01.2001": (-7.70, 110.40), "34.90.01.2002": (-7.80, 110.50)},
                            save=False)
    lat, lon = repo.get_kecamatan("34.90.01").reference_point()
    assert round(lat, 2) == -7.75 and round(lon, 2) == 110.45
