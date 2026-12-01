"""Peringatan dini cuaca BMKG (nowcast) dalam format RSS + CAP (Common Alerting Protocol).

Endpoint (data.bmkg.go.id/peringatan-dini-cuaca):
  daftar provinsi : https://www.bmkg.go.id/alerts/nowcast/{id|en}
  detail CAP      : https://www.bmkg.go.id/alerts/nowcast/{id|en}/{kode}_alert.xml

Item RSS: title, link, description, author, pubDate.
Elemen CAP: info/event, urgency, severity, certainty, effective, expires,
senderName, headline, description, web, area/areaDesc, area/polygon.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parsedate_to_datetime

import pandas as pd

from config.settings import (
    BMKG_WARNING_DETAIL_URL,
    BMKG_WARNING_LIST_URLS,
    BMKG_WARNING_TTL_SEC,
    TZ,
)
from services import http_client
from services.bmkg_service import BMKG_LIMITER
from services.cache_service import GLOBAL_CACHE, TTLCache
from services.http_client import ApiError

NO_WARNING_TEXT = "Tidak ditemukan peringatan dini yang sesuai dengan wilayah dan waktu pemeriksaan."
PROVINCE_KEYWORDS = ("yogyakarta", "diy", "d.i. yogyakarta", "di yogyakarta")

SEVERITY_LEVEL = {"Extreme": 3, "Severe": 2, "Moderate": 1, "Minor": 0, "Unknown": 0}
SEVERITY_ID = {"Extreme": "Ekstrem", "Severe": "Berat", "Moderate": "Sedang", "Minor": "Ringan",
               "Unknown": "Tidak diketahui"}
URGENCY_ID = {"Immediate": "Segera", "Expected": "Diperkirakan", "Future": "Akan datang",
              "Past": "Telah lewat", "Unknown": "Tidak diketahui"}


@dataclass
class Alert:
    event: str = ""
    headline: str = ""
    description: str = ""
    area_desc: str = ""
    effective: datetime | None = None
    expires: datetime | None = None
    urgency: str = ""
    severity: str = ""
    certainty: str = ""
    sender: str = ""
    web: str = ""
    polygons: list[list[tuple[float, float]]] = field(default_factory=list)
    source_url: str = ""
    match_reason: str = ""

    @property
    def severity_level(self) -> int:
        return SEVERITY_LEVEL.get(self.severity, 0)


@dataclass
class WarningResult:
    status: str                 # "ok" | "error"
    alerts: list[Alert] = field(default_factory=list)
    checked_at: datetime | None = None
    from_cache: bool = False
    error: str = ""
    feed_items: int = 0
    message: str = ""


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def _strip_ns(root: ET.Element) -> ET.Element:
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _text(el: ET.Element | None, tag: str) -> str:
    if el is None:
        return ""
    found = el.find(tag)
    return (found.text or "").strip() if found is not None and found.text else ""


def _parse_dt(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        ts = pd.to_datetime(value, errors="coerce", utc=False)
        if pd.isna(ts):
            return None
        dt = ts.to_pydatetime()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def parse_rss(xml_text: str) -> list[dict]:
    try:
        root = _strip_ns(ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text))
    except ET.ParseError as exc:
        raise ValueError(f"RSS peringatan dini tidak valid: {exc}") from exc
    items = []
    for it in root.iter("item"):
        items.append({
            "title": _text(it, "title"),
            "link": _text(it, "link"),
            "description": _text(it, "description"),
            "author": _text(it, "author"),
            "pubDate": _parse_dt(_text(it, "pubDate")),
        })
    return items


def _parse_polygon(text: str) -> list[tuple[float, float]]:
    pts = []
    for pair in text.split():
        try:
            lat, lon = pair.split(",")[:2]
            pts.append((float(lat), float(lon)))
        except ValueError:
            continue
    return pts


def parse_cap(xml_text: str, source_url: str = "") -> list[Alert]:
    try:
        root = _strip_ns(ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text))
    except ET.ParseError as exc:
        raise ValueError(f"CAP tidak valid: {exc}") from exc
    alerts = []
    for info in root.iter("info"):
        areas = info.findall("area")
        area_desc = "; ".join(_text(a, "areaDesc") for a in areas if _text(a, "areaDesc"))
        polys = []
        for a in areas:
            for p in a.findall("polygon"):
                if p.text:
                    pts = _parse_polygon(p.text)
                    if len(pts) >= 3:
                        polys.append(pts)
        alerts.append(Alert(
            event=_text(info, "event"),
            headline=_text(info, "headline"),
            description=_text(info, "description"),
            area_desc=area_desc,
            effective=_parse_dt(_text(info, "effective") or _text(info, "onset")),
            expires=_parse_dt(_text(info, "expires")),
            urgency=_text(info, "urgency"),
            severity=_text(info, "severity"),
            certainty=_text(info, "certainty"),
            sender=_text(info, "senderName"),
            web=_text(info, "web"),
            polygons=polys,
            source_url=source_url,
        ))
    return alerts


def point_in_polygon(lat: float, lon: float, poly: list[tuple[float, float]]) -> bool:
    """Ray casting; poly berupa daftar (lat, lon)."""
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        yi, xi = poly[i]
        yj, xj = poly[j]
        if (yi > lat) != (yj > lat):
            x_cross = (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
            if lon < x_cross:
                inside = not inside
        j = i
    return inside


def _mentions(text: str, name: str) -> bool:
    return bool(name) and re.search(rf"\b{re.escape(name)}\b", text or "", flags=re.IGNORECASE) is not None


def is_relevant(alert: Alert, kecamatan: str, kabupaten: str, point: tuple[float, float] | None,
                window_start: datetime | None, window_end: datetime | None) -> tuple[bool, str]:
    # Waktu: harus beririsan dengan jendela pemeriksaan (jika informasi tersedia)
    if window_start and alert.expires and alert.expires < window_start:
        return False, "kedaluwarsa"
    if window_end and alert.effective and alert.effective > window_end:
        return False, "belum berlaku"
    text = " ".join([alert.description, alert.area_desc, alert.headline])
    if point and any(point_in_polygon(point[0], point[1], poly) for poly in alert.polygons):
        return True, "Titik referensi kecamatan berada di dalam poligon peringatan"
    if _mentions(text, kecamatan):
        return True, f"Kecamatan {kecamatan} disebut dalam wilayah terdampak"
    kab_core = re.sub(r"^(kab\.?|kabupaten|kota)\s+", "", kabupaten or "", flags=re.IGNORECASE).strip()
    if kab_core and _mentions(text, kab_core) and not alert.polygons:
        return True, f"{kabupaten} disebut dalam wilayah terdampak (tanpa rincian kecamatan)"
    return False, "wilayah tidak sesuai"


# ---------------------------------------------------------------------------
# Pengambilan
# ---------------------------------------------------------------------------
def _detail_url(link: str, lang: str) -> str:
    if link.startswith("http"):
        return link
    code = link.strip("/").split("/")[-1].replace("_alert.xml", "")
    return BMKG_WARNING_DETAIL_URL.format(lang=lang, code=code)


def fetch_feed(lang: str = "id", force: bool = False, cache: TTLCache = GLOBAL_CACHE, getter=None):
    getter = getter or http_client.get_text
    errors = []
    for url in BMKG_WARNING_LIST_URLS[lang]:
        key = TTLCache.make_key("warn-feed", url)
        try:
            entry = cache.get_or_fetch(key, BMKG_WARNING_TTL_SEC,
                                       lambda u=url: getter(u, limiter=BMKG_LIMITER), force=force)
            items = parse_rss(entry.value)
            return items, entry, url
        except (ApiError, ValueError) as exc:
            errors.append(f"{url}: {exc}")
    raise ApiError("Feed peringatan dini BMKG tidak dapat diambil — " + " | ".join(errors))


def check_warnings(kecamatan: str, kabupaten: str, point: tuple[float, float] | None,
                   window_start: datetime | None, window_end: datetime | None,
                   lang: str = "id", force: bool = False, cache: TTLCache = GLOBAL_CACHE,
                   getter=None) -> WarningResult:
    getter = getter or http_client.get_text
    try:
        items, entry, _ = fetch_feed(lang, force=force, cache=cache, getter=getter)
    except ApiError as exc:
        return WarningResult(status="error", error=str(exc), checked_at=datetime.now(TZ))

    prov_items = [it for it in items
                  if any(k in (it["title"] + " " + it["description"]).lower() for k in PROVINCE_KEYWORDS)]
    relevant: list[Alert] = []
    detail_errors = []
    for it in prov_items:
        url = _detail_url(it["link"], lang)
        key = TTLCache.make_key("warn-cap", url)
        try:
            cap = cache.get_or_fetch(key, BMKG_WARNING_TTL_SEC,
                                     lambda u=url: getter(u, limiter=BMKG_LIMITER), force=force)
            alerts = parse_cap(cap.value, source_url=url)
        except (ApiError, ValueError) as exc:
            detail_errors.append(f"{url}: {exc}")
            continue
        for al in alerts:
            ok, reason = is_relevant(al, kecamatan, kabupaten, point, window_start, window_end)
            if ok:
                al.match_reason = reason
                relevant.append(al)

    relevant.sort(key=lambda a: (-a.severity_level, a.effective or datetime.max.replace(tzinfo=TZ)))
    msg = "" if relevant else NO_WARNING_TEXT
    res = WarningResult(status="ok", alerts=relevant, checked_at=entry.fetched_at,
                        from_cache=entry.from_cache, feed_items=len(items), message=msg)
    if detail_errors:
        res.error = "Sebagian detail CAP gagal diambil: " + " | ".join(detail_errors[:3])
    return res
