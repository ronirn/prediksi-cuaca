"""Panel peringatan dini cuaca BMKG."""
from __future__ import annotations

from components.ui import esc, fmt_dt, md
from services.warning_service import NO_WARNING_TEXT, SEVERITY_ID, URGENCY_ID


def warnings_html(res) -> str:
    head = '<div class="section-title"><h4>Peringatan Dini Cuaca</h4>'
    if res is None:
        return head + '</div><div class="warn-none">Pemeriksaan peringatan dini belum dijalankan.</div>'
    head += f'<span class="hint">diperiksa {fmt_dt(res.checked_at)}{" · cache" if res.from_cache else ""}</span></div>'
    if res.status == "error":
        return head + (f'<div class="notice err">Status API peringatan dini: gagal — {esc(res.error)}. '
                       'Ketiadaan data peringatan pada kondisi ini TIDAK berarti tidak ada risiko cuaca.</div>')
    body = ""
    for a in res.alerts:
        body += (
            f'<div class="warn-item sev-{a.severity_level}"><div class="t">{esc(a.event or a.headline)}</div>'
            f'<div class="m"><b>Wilayah:</b> {esc(a.area_desc or "-")} · <b>Berlaku:</b> {fmt_dt(a.effective)} – '
            f'{fmt_dt(a.expires)}<br><b>Urgensi:</b> {esc(URGENCY_ID.get(a.urgency, a.urgency or "-"))} · '
            f'<b>Keparahan:</b> {esc(SEVERITY_ID.get(a.severity, a.severity or "-"))}'
            f'{" · <b>Kepastian:</b> " + esc(a.certainty) if a.certainty else ""}<br>{esc(a.description)}'
            f'<br><i>{esc(a.match_reason)}</i>'
            f'{" · <a href=" + esc(a.web) + " target=_blank>infografis</a>" if a.web else ""}</div></div>'
        )
    if not res.alerts:
        body = (f'<div class="warn-none">{NO_WARNING_TEXT} Hal ini tidak berarti tidak ada risiko cuaca; '
                'tetap perhatikan perkembangan prakiraan dan informasi resmi BMKG.</div>')
    if res.error:
        body += f'<div class="an-note">{esc(res.error)}</div>'
    return head + body


def render(st, res) -> None:
    md(st, warnings_html(res))
