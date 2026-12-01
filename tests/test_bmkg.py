from datetime import datetime

import pandas as pd
import pytest
import requests

from config.settings import TZ
from services import bmkg_service, http_client
from services.bmkg_service import BMKGParseError, fetch_desa, fetch_many, parse_forecast
from services.cache_service import RateLimiter
from services.http_client import ApiError
from tests.conftest import make_bmkg_payload

START = datetime(2026, 12, 1, 1, 0)


def test_parse_flattens_nested_cuaca_and_localizes_time():
    lokasi, df = parse_forecast(make_bmkg_payload("34.90.01.2001", START), expected_adm4="34.90.01.2001")
    assert lokasi["adm4"] == "34.90.01.2001"
    assert len(df) == 24
    assert str(df["time"].dt.tz) == "Asia/Jakarta"
    assert df["time"].iloc[0] == pd.Timestamp(START).tz_localize(TZ)
    assert (df["time"].diff().dropna() == pd.Timedelta(hours=3)).all()
    assert {"t", "hu", "ws", "tcc", "weather_desc", "vs_text", "analysis_date"} <= set(df.columns)
    assert df["analysis_date"].iloc[0].tzinfo is not None


def test_parse_uses_utc_when_local_missing():
    p = make_bmkg_payload("34.90.01.2001", START)
    for day in p["data"][0]["cuaca"]:
        for it in day:
            it.pop("local_datetime")
    _, df = parse_forecast(p)
    assert df["time"].iloc[0] == pd.Timestamp(START).tz_localize(TZ)


def test_parse_rejects_mismatched_adm4():
    with pytest.raises(BMKGParseError):
        parse_forecast(make_bmkg_payload("34.90.01.2001", START), expected_adm4="34.90.01.2002")


def test_parse_rejects_empty_payload():
    with pytest.raises(BMKGParseError):
        parse_forecast({"lokasi": {}, "data": []})
    with pytest.raises(BMKGParseError):
        parse_forecast(["not", "a", "dict"])


def test_parse_invalidates_out_of_range_values():
    p = make_bmkg_payload("34.90.01.2001", START)
    p["data"][0]["cuaca"][0][0]["hu"] = 140
    p["data"][0]["cuaca"][0][1]["t"] = None
    _, df = parse_forecast(p)
    assert pd.isna(df["hu"].iloc[0])
    assert pd.isna(df["t"].iloc[1])


def test_fetch_desa_success_and_cache(mem_cache):
    calls = []

    def getter(url, params=None, **kw):
        calls.append(params["adm4"])
        return make_bmkg_payload(params["adm4"], START)

    r1 = fetch_desa("34.90.01.2001", cache=mem_cache, getter=getter)
    r2 = fetch_desa("34.90.01.2001", cache=mem_cache, getter=getter)
    assert r1.ok and not r1.from_cache
    assert r2.ok and r2.from_cache
    assert calls == ["34.90.01.2001"]
    r3 = fetch_desa("34.90.01.2001", force=True, cache=mem_cache, getter=getter)
    assert not r3.from_cache and len(calls) == 2


def test_fetch_desa_reports_api_error(mem_cache):
    def getter(url, params=None, **kw):
        raise ApiError("Timeout setelah 20 detik (setelah 3 percobaan)", url=url)

    r = fetch_desa("34.90.01.2001", cache=mem_cache, getter=getter)
    assert not r.ok and "Timeout" in r.error and r.df.empty


def test_fetch_many_keeps_order_and_partial_failures(mem_cache):
    def getter(url, params=None, **kw):
        if params["adm4"].endswith("2002"):
            raise ApiError("HTTP 404 dari server", status=404)
        return make_bmkg_payload(params["adm4"], START)

    codes = ["34.90.01.2001", "34.90.01.2002", "34.90.01.2003"]
    res = fetch_many(codes, cache=mem_cache, getter=getter)
    assert [r.adm4 for r in res] == codes
    assert [r.ok for r in res] == [True, False, True]


class _FakeResp:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._p = payload
        self.headers = {}

    def json(self):
        return self._p


class _FakeSession:
    def __init__(self, seq):
        self.seq = list(seq)
        self.n = 0

    def get(self, url, params=None, timeout=None):
        self.n += 1
        item = self.seq.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_http_retry_on_timeout_then_success(no_sleep):
    sess = _FakeSession([requests.Timeout(), _FakeResp(503), _FakeResp(200, {"ok": 1})])
    assert http_client.get_json("https://x", session=sess, sleep=no_sleep) == {"ok": 1}
    assert sess.n == 3


def test_http_timeout_exhausts_retries(no_sleep):
    sess = _FakeSession([requests.Timeout()] * 3)
    with pytest.raises(ApiError) as e:
        http_client.get("https://x", session=sess, sleep=no_sleep)
    assert "Timeout" in str(e.value)


def test_http_non_retryable_status_raises_immediately(no_sleep):
    sess = _FakeSession([_FakeResp(404)])
    with pytest.raises(ApiError) as e:
        http_client.get("https://x", session=sess, sleep=no_sleep)
    assert e.value.status == 404 and sess.n == 1


def test_rate_limiter_blocks_after_quota():
    slept = []
    rl = RateLimiter(3, 60.0, sleep=lambda s: (slept.append(s), rl._calls.clear()))
    for _ in range(3):
        assert rl.acquire() == 0
    rl.acquire()
    assert slept and slept[0] > 0


def test_horizon():
    _, df = parse_forecast(make_bmkg_payload("34.90.01.2001", START))
    lo, hi = bmkg_service.horizon(df)
    assert (hi - lo).total_seconds() == 23 * 3 * 3600
