"""Pemuat ikon SVG lokal sebagai data URI (mencegah bentrok id antar-SVG inline)."""
from __future__ import annotations

import base64
from functools import lru_cache

from config.settings import UI_ICON_DIR, WEATHER_ICON_DIR


@lru_cache(maxsize=64)
def _data_uri(path: str) -> str:
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return ""
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")


def weather_icon(name: str, size: int = 64, cls: str = "wi") -> str:
    uri = _data_uri(str(WEATHER_ICON_DIR / f"{name}.svg")) or _data_uri(str(WEATHER_ICON_DIR / "cloudy.svg"))
    return f'<img class="{cls}" src="{uri}" width="{size}" height="{size}" alt="{name}"/>'


def ui_icon(name: str, size: int = 18) -> str:
    uri = _data_uri(str(UI_ICON_DIR / f"{name}.svg"))
    return f'<img class="ui-ic" src="{uri}" width="{size}" height="{size}" alt=""/>' if uri else ""
