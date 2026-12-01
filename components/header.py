"""Header kolom kanan: tab Harian/Mingguan/Bulanan + jam & tanggal lokal (WIB)."""
from __future__ import annotations

from components.ui import long_date, md, now_local

TABS = ["Harian", "Mingguan", "Bulanan"]


def clock_html() -> str:
    now = now_local()
    return (f'<div class="hdr-clock"><div class="time">{now:%H.%M} <span style="font-size:.75rem;'
            f'color:#8A929B;font-weight:500">WIB</span></div><div class="date">{long_date(now)}</div></div>')


def render(st) -> str:
    with st.container(key="headerbar"):
        c1, c2 = st.columns([3, 1.2], vertical_alignment="center")
        with c1:
            tab = st.radio("Tampilan", TABS, horizontal=True, key="view_tab", label_visibility="collapsed")
        with c2:
            fragment = getattr(st, "fragment", None)
            if fragment is not None:
                @fragment(run_every=30)
                def _clock():
                    md(st, clock_html())
                _clock()
            else:
                md(st, clock_html())
    return tab
