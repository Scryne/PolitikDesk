"""Olayın paylaşım kartı (1200x675, 16:9): başlık, en güçlü iddia, kanıt durumu, kaynaklar.

Renk, marka ve kanıt işareti `web/svg_card.py`'den gelir; kanıt kartıyla aynı görünür.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final

from politikdesk.turkce import local
from politikdesk.web import repository
from politikdesk.web import svg_card as sc
from politikdesk.web.export_formats import clip, wrap_lines

_READING_NOTE: Final = (
    "Etiket yalnız bu iddianın kanıt durumudur. Önem skoru doğruluk ölçüsü değildir."
)
_VERTICAL_LABELS: Final = {"macro_economy": "Ekonomi", "legislation": "Siyaset"}


def generate_event_svg_card(event: dict[str, Any], claims: list[dict[str, Any]]) -> str:
    """Olayın ve ilk iddiasının kartını SVG olarak derler."""
    score = event.get("displayed_salience", event.get("salience_score"))
    # Tarihi bilinmeyen olaya bugünün tarihi yazılmaz.
    date_str = "Tarih bilinmiyor"
    if event.get("first_reported_at"):
        dt = event["first_reported_at"]
        if isinstance(dt, str):
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        date_str = f"{local(dt):%d.%m.%Y}"
    facts = [
        _VERTICAL_LABELS.get(str(event.get("vertical")), "Gündem"),
        date_str,
        "önem —" if score is None else f"önem {int(score)}/90",
    ]

    parts = [
        sc.brand(80, 92, scale=1.5),
        sc.text(1120, 92, " · ".join(facts), size=18, fill=sc.MUTED, anchor="end"),
    ]
    y = 176
    for line in wrap_lines(str(event.get("title", "PolitikDesk Olayı")), 46, 2):
        parts.append(sc.text(80, y, line, size=44, weight=700))
        y += 54

    claim = claims[0] if claims else {}
    status = claim.get("evidence_status")
    lines = wrap_lines(claim.get("claim_text") or "Bu olaydan henüz iddia çıkarılmadı.", 72, 3)
    top = y - 14
    parts.append(sc.panel(56, top, 1088, 552 - top))
    parts.append(sc.marker(status, 92, top + 44, 9))
    label = sc.status_name(status) if claim else "İddia yok"
    parts.append(
        sc.text(112, top + 51, label, size=21, weight=700, fill=sc.status_color(status))
    )
    if claim.get("speaker"):
        parts.append(
            sc.text(1116, top + 51, str(claim["speaker"]), size=18, fill=sc.MUTED, anchor="end")
        )
    for index, line in enumerate(lines):
        parts.append(sc.text(84, top + 102 + index * 38, line, size=27, weight=500))
    names = claim.get("source_names") or [
        str(ev.get("source_name") or ev.get("source_slug") or "Kaynak")
        for ev in claim.get("evidence") or []
    ]
    sources = clip(", ".join(names), 110) if names else "Bağlı kaynak yok"
    parts.append(sc.text(84, 526, sources, size=17, fill=sc.MUTED))

    more = sc.hidden_note(claims, 1)
    parts.append(sc.text(80, 594, more, size=17, weight=600, fill=sc.MUTED))
    parts.append(sc.text(80, 626, _READING_NOTE, size=16, fill=sc.SUBTLE))
    parts.append(
        sc.text(1120, 626, f"Olay {event.get('id', 0)}", size=16, fill=sc.SUBTLE, anchor="end")
    )
    return sc.frame(1200, 675, "".join(parts))


def render_event_card_svg(event_id: int) -> str | None:
    """Veritabanından olayı ve iddialarını çekerek SVG kartı döner."""
    data = repository.event_page(event_id, user_id=0)
    if not data or not data.get("event"):
        return None
    return generate_event_svg_card(data["event"], data.get("claims", []))
