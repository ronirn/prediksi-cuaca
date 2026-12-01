"""Pengujian parsing XML RSS + CAP peringatan dini (contoh XML sintetis berformat CAP 1.2)."""
from datetime import datetime

from config.settings import TZ
from services.http_client import ApiError
from services.warning_service import (
    NO_WARNING_TEXT,
    check_warnings,
    is_relevant,
    parse_cap,
    parse_rss,
    point_in_polygon,
)

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Peringatan Dini</title>
<item><title>Hujan Lebat dan Petir di DI Yogyakarta</title>
<link>https://www.bmkg.go.id/alerts/nowcast/id/CJUJI_alert.xml</link>
<description>Sleman, Bantul</description><author>BMKG</author>
<pubDate>Tue, 01 Dec 2026 13:00:00 +0700</pubDate></item>
<item><title>Hujan Sedang di Jawa Tengah</title>
<link>https://www.bmkg.go.id/alerts/nowcast/id/CJTENG_alert.xml</link>
<description>Klaten: Prambanan</description><author>BMKG</author>
<pubDate>Tue, 01 Dec 2026 13:00:00 +0700</pubDate></item>
</channel></rss>"""

CAP = """<?xml version="1.0" encoding="UTF-8"?>
<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">
<identifier>uji</identifier><sender>bmkg</sender><status>Actual</status><msgType>Alert</msgType>
<info><language>id</language><event>Hujan Lebat disertai Petir</event>
<urgency>Immediate</urgency><severity>Severe</severity><certainty>Likely</certainty>
<effective>2026-12-01T13:00:00+07:00</effective><expires>2026-12-01T16:00:00+07:00</expires>
<senderName>BMKG</senderName><headline>Peringatan Dini Cuaca DIY</headline>
<description>Berpotensi terjadi hujan lebat di Prambanan, Kalasan dan Depok.</description>
<web>https://example.invalid/infografis</web>
<area><areaDesc>Sleman</areaDesc>
<polygon>-7.70,110.40 -7.70,110.60 -7.85,110.60 -7.85,110.40 -7.70,110.40</polygon></area>
</info></alert>"""


def test_parse_rss_items():
    items = parse_rss(RSS)
    assert len(items) == 2
    assert items[0]["pubDate"].tzinfo is not None
    assert items[0]["link"].endswith("_alert.xml")


def test_parse_cap_fields():
    al = parse_cap(CAP)[0]
    assert al.event.startswith("Hujan Lebat") and al.severity == "Severe" and al.urgency == "Immediate"
    assert al.effective.hour == 13 and al.expires.hour == 16
    assert al.area_desc == "Sleman" and len(al.polygons[0]) == 5


def test_point_in_polygon():
    poly = parse_cap(CAP)[0].polygons[0]
    assert point_in_polygon(-7.75, 110.49, poly)
    assert not point_in_polygon(-7.95, 110.49, poly)


def test_relevance_time_and_area():
    al = parse_cap(CAP)[0]
    w0 = datetime(2026, 12, 1, 12, tzinfo=TZ)
    w1 = datetime(2026, 12, 1, 18, tzinfo=TZ)
    assert is_relevant(al, "Prambanan", "Kab. Sleman", None, w0, w1)[0]
    assert is_relevant(al, "Gamping", "Kab. Sleman", (-7.75, 110.49), w0, w1)[0]
    assert not is_relevant(al, "Gamping", "Kab. Sleman", (-7.79, 110.30), w0, w1)[0]
    late = datetime(2026, 12, 1, 17, tzinfo=TZ)
    assert not is_relevant(al, "Prambanan", "Kab. Sleman", None, late, w1)[0]


def test_check_warnings_filters_province_and_matches(mem_cache):
    fetched = []

    def getter(url, **kw):
        fetched.append(url)
        if url.endswith("CJUJI_alert.xml"):
            return CAP
        if url.endswith("CJTENG_alert.xml"):
            raise AssertionError("feed Jawa Tengah tidak boleh diproses")
        return RSS

    res = check_warnings("Prambanan", "Kab. Sleman", (-7.75, 110.49),
                         datetime(2026, 12, 1, 12, tzinfo=TZ), datetime(2026, 12, 1, 18, tzinfo=TZ),
                         cache=mem_cache, getter=getter)
    assert res.status == "ok" and len(res.alerts) == 1 and res.alerts[0].match_reason


def test_check_warnings_none_relevant(mem_cache):
    def getter(url, **kw):
        return CAP if url.endswith("_alert.xml") else RSS

    res = check_warnings("Temon", "Kab. Kulon Progo", (-7.89, 110.05),
                         datetime(2026, 12, 1, 12, tzinfo=TZ), datetime(2026, 12, 1, 18, tzinfo=TZ),
                         cache=mem_cache, getter=getter)
    assert res.status == "ok" and not res.alerts and res.message == NO_WARNING_TEXT


def test_check_warnings_feed_error(mem_cache):
    def getter(url, **kw):
        raise ApiError("HTTP 503 (setelah 3 percobaan)")

    res = check_warnings("Prambanan", "Kab. Sleman", None, None, None, cache=mem_cache, getter=getter)
    assert res.status == "error" and "503" in res.error
