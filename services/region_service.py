"""Dataset wilayah administrasi DIY (Provinsi → Kab/Kota → Kecamatan → Desa/Kelurahan).

Sumber kode wilayah: Kepmendagri tentang Pemberian dan Pemutakhiran Kode,
Data Wilayah Administrasi Pemerintahan (referensi yang ditunjuk dokumentasi
BMKG), diambil dari dump SQL repositori publik cahyadsn/wilayah.

Koordinat desa TIDAK dikarang: koordinat diambil dari field `lokasi.lat` /
`lokasi.lon` pada respons API BMKG untuk masing-masing kode ADM4 (opsional
saat build dengan --with-coords, atau otomatis saat analisis dijalankan).

Pemakaian CLI:
    python -m services.region_service --build            # unduh + validasi
    python -m services.region_service --build --with-coords
    python -m services.region_service --build --sql path/ke/wilayah.sql
    python -m services.region_service --validate
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from config.settings import (
    EXPECTED_DESA_RANGE,
    EXPECTED_KABKOTA_CODES,
    PROVINCE_CODE,
    PROVINCE_NAME,
    REGION_DATASET_SOURCES,
    REGIONS_PATH,
    TZ,
)

CODE_RE = re.compile(r"^\d{2}(\.\d{2}(\.\d{2}(\.\d{4})?)?)?$")
SQL_ROW_RE = re.compile(r"\(\s*'(\d{2}(?:\.\d{2}){0,2}(?:\.\d{4})?)'\s*,\s*'((?:[^'\\]|\\.|'')*)'")


class RegionDatasetMissing(FileNotFoundError):
    pass


class RegionDatasetInvalid(ValueError):
    pass


# ---------------------------------------------------------------------------
# Parsing & pembangunan hierarki
# ---------------------------------------------------------------------------
def parse_wilayah_sql(text: str, province_code: str = PROVINCE_CODE) -> list[tuple[str, str]]:
    rows = []
    prefix = province_code
    for code, name in SQL_ROW_RE.findall(text):
        if code == prefix or code.startswith(prefix + "."):
            name = name.replace("\\'", "'").replace("''", "'").strip()
            rows.append((code, name))
    return rows


def parse_wilayah_csv(text: str, province_code: str = PROVINCE_CODE) -> list[tuple[str, str]]:
    import csv
    import io
    rows = []
    reader = csv.reader(io.StringIO(text))
    for rec in reader:
        if len(rec) < 2:
            continue
        code, name = rec[0].strip(), rec[1].strip()
        if CODE_RE.match(code) and (code == province_code or code.startswith(province_code + ".")):
            rows.append((code, name))
    return rows


def build_hierarchy(rows: list[tuple[str, str]], source: dict) -> dict:
    by_code = dict(rows)
    kab = sorted(c for c in by_code if c.count(".") == 1)
    kec = sorted(c for c in by_code if c.count(".") == 2)
    desa = sorted(c for c in by_code if c.count(".") == 3)
    kab_list = []
    for kc in kab:
        kec_list = []
        for xc in (c for c in kec if c.startswith(kc + ".")):
            desa_list = [{"code": d, "name": by_code[d], "lat": None, "lon": None}
                         for d in desa if d.startswith(xc + ".")]
            kec_list.append({"code": xc, "name": by_code[xc], "desa": desa_list})
        kab_list.append({"code": kc, "name": by_code[kc], "kecamatan": kec_list})
    return {
        "meta": {
            "source": source.get("name", ""),
            "source_url": source.get("url", ""),
            "generated_at": datetime.now(TZ).isoformat(timespec="seconds"),
            "province_code": PROVINCE_CODE,
            "coords_source": None,
            "counts": {"kabkota": len(kab), "kecamatan": len(kec), "desa": len(desa)},
        },
        "province": {"code": PROVINCE_CODE, "name": by_code.get(PROVINCE_CODE, PROVINCE_NAME)},
        "kabkota": kab_list,
    }


def validate_dataset(ds: dict) -> tuple[list[str], list[str]]:
    """Mengembalikan (errors, warnings)."""
    errors, warnings = [], []
    if not isinstance(ds, dict) or "kabkota" not in ds:
        return ["Struktur dataset tidak dikenali"], warnings
    kab_codes = {k["code"] for k in ds["kabkota"]}
    if kab_codes != EXPECTED_KABKOTA_CODES:
        errors.append(f"Kode kabupaten/kota tidak sesuai harapan DIY: {sorted(kab_codes)}")
    n_desa = 0
    for k in ds["kabkota"]:
        if not k["code"].startswith(PROVINCE_CODE + "."):
            errors.append(f"Kab/kota di luar provinsi {PROVINCE_CODE}: {k['code']}")
        if not k["kecamatan"]:
            errors.append(f"{k['name']} tidak memiliki kecamatan")
        for x in k["kecamatan"]:
            if not x["code"].startswith(k["code"] + "."):
                errors.append(f"Kecamatan {x['code']} tidak berada di bawah {k['code']}")
            if not x["desa"]:
                errors.append(f"Kecamatan {x['name']} ({x['code']}) tidak memiliki desa")
            for d in x["desa"]:
                n_desa += 1
                if not CODE_RE.match(d["code"]) or d["code"].count(".") != 3:
                    errors.append(f"Format kode ADM4 tidak valid: {d['code']}")
                if not d["code"].startswith(x["code"] + "."):
                    errors.append(f"Desa {d['code']} tidak berada di bawah {x['code']}")
                lat, lon = d.get("lat"), d.get("lon")
                if lat is not None and not (-8.3 <= lat <= -7.4 and 109.9 <= lon <= 110.95):
                    warnings.append(f"Koordinat desa {d['name']} di luar bounding box DIY: {lat},{lon}")
    lo, hi = EXPECTED_DESA_RANGE
    if not lo <= n_desa <= hi:
        warnings.append(f"Jumlah desa/kelurahan ({n_desa}) di luar rentang wajar {lo}–{hi}")
    return errors, warnings


def enrich_coordinates(ds: dict, progress=None) -> dict:
    """Mengisi lat/lon desa dari respons BMKG (≈1 request per desa; mematuhi rate limit)."""
    from services.bmkg_service import fetch_desa

    all_desa = [d for k in ds["kabkota"] for x in k["kecamatan"] for d in x["desa"]]
    for i, d in enumerate(all_desa, 1):
        res = fetch_desa(d["code"])
        if res.ok and res.lokasi.get("lat") is not None:
            d["lat"] = float(res.lokasi["lat"])
            d["lon"] = float(res.lokasi["lon"])
            d["bmkg_name"] = res.lokasi.get("desa")
        else:
            d["bmkg_error"] = res.error or "tanpa koordinat"
        if progress:
            progress(i, len(all_desa), d)
    ds["meta"]["coords_source"] = "API BMKG (lokasi.lat/lokasi.lon per ADM4)"
    ds["meta"]["coords_generated_at"] = datetime.now(TZ).isoformat(timespec="seconds")
    return ds


def download_and_build(sql_path: str | None = None, with_coords: bool = False,
                       out_path: Path = REGIONS_PATH, progress=None, getter=None) -> tuple[dict, list[str]]:
    from services import http_client

    getter = getter or http_client.get_text
    rows, used, errs = [], None, []
    if sql_path:
        text = Path(sql_path).read_text(encoding="utf-8", errors="replace")
        rows = parse_wilayah_csv(text) if sql_path.lower().endswith(".csv") else parse_wilayah_sql(text)
        used = {"name": f"Berkas lokal: {Path(sql_path).name}", "url": str(sql_path)}
    else:
        for src in REGION_DATASET_SOURCES:
            try:
                text = getter(src["url"], timeout=(10, 120))
                rows = parse_wilayah_sql(text)
                if rows:
                    used = src
                    break
                errs.append(f"{src['url']}: tidak ada baris kode {PROVINCE_CODE}")
            except Exception as exc:
                errs.append(f"{src['url']}: {exc}")
    if not rows:
        raise RegionDatasetInvalid("Gagal memperoleh dataset wilayah. " + " | ".join(errs))
    ds = build_hierarchy(rows, used)
    errors, warnings = validate_dataset(ds)
    if errors:
        raise RegionDatasetInvalid("Validasi dataset gagal: " + "; ".join(errors[:10]))
    if with_coords:
        ds = enrich_coordinates(ds, progress=progress)
        errors, w2 = validate_dataset(ds)
        warnings += w2
    ds["meta"]["validation_warnings"] = warnings
    Path(out_path).write_text(json.dumps(ds, ensure_ascii=False, indent=1), encoding="utf-8")
    return ds, warnings


# ---------------------------------------------------------------------------
# Repositori
# ---------------------------------------------------------------------------
@dataclass
class Kecamatan:
    code: str
    name: str
    kab_code: str
    kab_name: str
    desa: list[dict]

    @property
    def display_kab(self) -> str:
        return re.sub(r"^Kab\.\s*", "Kabupaten ", self.kab_name)

    def reference_point(self) -> tuple[float, float] | None:
        pts = [(d["lat"], d["lon"]) for d in self.desa if d.get("lat") is not None]
        if not pts:
            return None
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


class RegionRepository:
    def __init__(self, data: dict):
        errors, _ = validate_dataset(data)
        if errors:
            raise RegionDatasetInvalid("; ".join(errors[:5]))
        self.data = data

    @classmethod
    def load(cls, path: Path = REGIONS_PATH) -> "RegionRepository":
        path = Path(path)
        if not path.exists():
            raise RegionDatasetMissing(str(path))
        return cls(json.loads(path.read_text(encoding="utf-8")))

    @property
    def meta(self) -> dict:
        return self.data.get("meta", {})

    @property
    def province_name(self) -> str:
        return PROVINCE_NAME

    def list_kabkota(self) -> list[dict]:
        return [{"code": k["code"], "name": k["name"]} for k in self.data["kabkota"]]

    def _kab(self, kab_code: str) -> dict:
        for k in self.data["kabkota"]:
            if k["code"] == kab_code:
                return k
        raise KeyError(f"Kab/kota {kab_code} tidak ada di dataset DIY")

    def list_kecamatan(self, kab_code: str) -> list[dict]:
        return [{"code": x["code"], "name": x["name"]} for x in self._kab(kab_code)["kecamatan"]]

    def get_kecamatan(self, kec_code: str) -> Kecamatan:
        kab_code = ".".join(kec_code.split(".")[:2])
        k = self._kab(kab_code)
        for x in k["kecamatan"]:
            if x["code"] == kec_code:
                return Kecamatan(x["code"], x["name"], k["code"], k["name"], x["desa"])
        raise KeyError(f"Kecamatan {kec_code} tidak ada di {k['name']}")

    def find_kecamatan(self, name: str, kab_code: str) -> Kecamatan | None:
        for x in self._kab(kab_code)["kecamatan"]:
            if x["name"].strip().lower() == name.strip().lower():
                return self.get_kecamatan(x["code"])
        return None

    def kecamatan_belongs(self, kec_code: str, kab_code: str) -> bool:
        return any(x["code"] == kec_code for x in self._kab(kab_code)["kecamatan"])

    def update_desa_coords(self, kec_code: str, coords: dict[str, tuple[float, float]], save: bool = True,
                           path: Path = REGIONS_PATH) -> None:
        """Menyimpan koordinat desa yang diperoleh dari respons BMKG ke dataset."""
        kec = self.get_kecamatan(kec_code)
        changed = False
        for d in kec.desa:
            if d["code"] in coords and d.get("lat") is None:
                d["lat"], d["lon"] = coords[d["code"]]
                changed = True
        if changed:
            self.data["meta"]["coords_source"] = "API BMKG (lokasi.lat/lokasi.lon per ADM4)"
            if save:
                try:
                    Path(path).write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
                except OSError:
                    pass


def _cli(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Bangun & validasi dataset wilayah DIY")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--with-coords", action="store_true", help="ambil koordinat setiap desa dari API BMKG")
    ap.add_argument("--sql", help="berkas wilayah.sql / .csv lokal (kode,nama)")
    args = ap.parse_args(argv)
    if args.build:
        def prog(i, n, d):
            print(f"\r[{i}/{n}] {d['code']} {d['name'][:30]:<30}", end="", flush=True)
        ds, warns = download_and_build(args.sql, args.with_coords, progress=prog)
        print()
        print("Dataset tersimpan:", REGIONS_PATH)
        print("Jumlah:", ds["meta"]["counts"])
        for w in warns:
            print("PERINGATAN:", w)
        return 0
    if args.validate:
        repo = RegionRepository.load()
        errs, warns = validate_dataset(repo.data)
        print("Valid" if not errs else "TIDAK VALID", repo.meta.get("counts"))
        for e in errs + warns:
            print(" -", e)
        return 1 if errs else 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
