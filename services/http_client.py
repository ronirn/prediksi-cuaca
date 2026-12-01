"""Klien HTTP dengan timeout, retry + backoff, dan rate limiting opsional."""
from __future__ import annotations

import time
from typing import Any

import requests

from config.settings import HTTP_BACKOFF, HTTP_RETRIES, HTTP_TIMEOUT, HTTP_USER_AGENT
from services.cache_service import RateLimiter


class ApiError(Exception):
    """Kesalahan pemanggilan API yang informatif untuk ditampilkan ke pengguna."""

    def __init__(self, message: str, url: str = "", status: int | None = None):
        super().__init__(message)
        self.url = url
        self.status = status


_RETRY_STATUS = {429, 500, 502, 503, 504}

_session = requests.Session()
_session.headers.update({"User-Agent": HTTP_USER_AGENT, "Accept": "*/*"})


def get(
    url: str,
    params: dict[str, Any] | None = None,
    limiter: RateLimiter | None = None,
    timeout=HTTP_TIMEOUT,
    retries: int = HTTP_RETRIES,
    session: requests.Session | None = None,
    sleep=time.sleep,
) -> requests.Response:
    sess = session or _session
    last_err: str = ""
    for attempt in range(1, retries + 1):
        if limiter is not None:
            limiter.acquire()
        try:
            resp = sess.get(url, params=params, timeout=timeout)
        except requests.Timeout:
            last_err = f"Timeout setelah {timeout} detik"
        except requests.ConnectionError as exc:
            last_err = f"Gagal terhubung: {exc.__class__.__name__}"
        except requests.RequestException as exc:
            last_err = f"Kesalahan permintaan: {exc}"
        else:
            if resp.status_code == 200:
                return resp
            if resp.status_code not in _RETRY_STATUS:
                raise ApiError(f"HTTP {resp.status_code} dari server", url=url, status=resp.status_code)
            last_err = f"HTTP {resp.status_code}"
            retry_after = resp.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                sleep(min(int(retry_after), 30))
                continue
        if attempt < retries:
            sleep(HTTP_BACKOFF ** attempt)
    raise ApiError(f"{last_err} (setelah {retries} percobaan)", url=url)


def get_json(url: str, params: dict[str, Any] | None = None, **kw) -> Any:
    resp = get(url, params=params, **kw)
    try:
        return resp.json()
    except ValueError as exc:
        raise ApiError("Respons bukan JSON yang valid", url=url) from exc


def get_text(url: str, params: dict[str, Any] | None = None, **kw) -> str:
    resp = get(url, params=params, **kw)
    resp.encoding = resp.encoding or "utf-8"
    return resp.text
