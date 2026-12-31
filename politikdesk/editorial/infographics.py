"""Sosyal Medya Doğruluk İnfografik Kartı Üreticisi (SVG Fact-Check Card Generator).

Teyit edilen iddialar, kanıtlar ve olaylar için Twitter/LinkedIn/Instagram
standartlarında (1200x675, 16:9) bağımsız, şık ve vektörel doğruluk kartları üretir.
Tüm renkler DESIGN.md Bölüm 5.1 gereğince tokens.DARK sözlüğünden okunur.
"""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any

from politikdesk.turkce import local
from politikdesk.web import repository
from politikdesk.web.export_formats import clip, status_label, wrap_lines
from politikdesk.web.ui.tokens import DARK

_FONT = 'font-family="system-ui, -apple-system, sans-serif"'

BG_COLOR = DARK["color-bg"]
SURFACE_COLOR = DARK["color-surface"]
SURFACE_SUNKEN = DARK["color-surface-sunken"]
BORDER_COLOR = DARK["color-border"]
BORDER_STRONG = DARK["color-border-strong"]
FG_COLOR = DARK["color-fg"]
FG_MUTED = DARK["color-fg-muted"]
FG_SUBTLE = DARK["color-fg-subtle"]
ACCENT_COLOR = DARK["color-accent"]
STRONG_COLOR = DARK["color-strong"]
STRONG_SUBTLE = DARK["color-strong-subtle"]
PARTIAL_COLOR = DARK["color-partial"]
PARTIAL_SUBTLE = DARK["color-partial-subtle"]
CONTRA_COLOR = DARK["color-contra"]
CONTRA_SUBTLE = DARK["color-contra-subtle"]
UNVERIFIED_COLOR = DARK["color-unverified"]
UNVERIFIED_SUBTLE = DARK["color-unverified-subtle"]


# (zemin, kenar, metin)
_BADGE_COLORS: dict[str, tuple[str, str, str]] = {
    "strongly_corroborated": (STRONG_SUBTLE, STRONG_COLOR, STRONG_COLOR),
    "partially_corroborated": (PARTIAL_SUBTLE, PARTIAL_COLOR, PARTIAL_COLOR),
    "attribution_verified": (SURFACE_SUNKEN, ACCENT_COLOR, ACCENT_COLOR),
    "single_source": (DARK["color-single-subtle"], DARK["color-single"], DARK["color-single"]),
    "contradicted": (CONTRA_SUBTLE, CONTRA_COLOR, CONTRA_COLOR),
    "unverified": (UNVERIFIED_SUBTLE, BORDER_STRONG, FG_MUTED),
}
_READING_NOTE = (
    "Etiket yalnız bu iddianın kanıt durumudur. Önem skoru doğruluk ölçüsü değildir."
)
_VERTICAL_LABELS = {"macro_economy": "EKONOMİ", "legislation": "SİYASET"}


def _escape(text: str) -> str:
    return html.escape(str(text or ""), quote=True)


def generate_event_svg_card(event: dict[str, Any], claims: list[dict[str, Any]]) -> str:
    """1200x675 boyutlarında koyu temalı, pürüzsüz vektörel SVG doğruluk kartı oluşturur."""
    title = str(event.get("title", "PolitikDesk Olayı"))
    event_id = event.get("id", 0)
    category = _VERTICAL_LABELS.get(str(event.get("vertical")), "GÜNDEM")
    score = event.get("displayed_salience", event.get("salience_score"))
    score_text = "Önem: —" if score is None else f"Önem: {int(score)}/90"

    # Tarihi bilinmeyen olaya bugünün tarihi yazılmaz.
    date_str = "Tarih bilinmiyor"
    if event.get("first_reported_at"):
        dt = event["first_reported_at"]
        if isinstance(dt, str):
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        date_str = f"{local(dt):%d.%m.%Y}"

    title_lines = wrap_lines(title, 50, 2)

    # İddialardan en güçlüsünü seç
    best_claim = claims[0] if claims else {}
    claim_status = str(best_claim.get("evidence_status") or "unverified")
    claim_text = best_claim.get("claim_text") or "Bu olaydan henüz iddia çıkarılmadı."
    speaker = best_claim.get("speaker") or ""

    badge_bg, badge_border, badge_text = _BADGE_COLORS.get(
        claim_status, _BADGE_COLORS["unverified"]
    )
    badge_label = status_label(best_claim) if best_claim else "İDDİA YOK"

    claim_lines = wrap_lines(claim_text, 60, 3)

    names = best_claim.get("source_names") or [
        str(ev.get("source_name") or ev.get("source_slug") or "Kaynak")
        for ev in best_claim.get("evidence") or []
    ]
    sources_str = clip(", ".join(names), 100) if names else "Bağlı kaynak yok"

    title_svg = ""
    y_pos = 185
    for line in title_lines:
        title_svg += (
            f'<text x="80" y="{y_pos}" fill="{FG_COLOR}" {_FONT} font-size="34" '
            f'font-weight="700">{_escape(line)}</text>\n'
        )
        y_pos += 44

    claim_svg = ""
    cy_pos = 380
    for line in claim_lines:
        claim_svg += (
            f'<text x="120" y="{cy_pos}" fill="{FG_COLOR}" {_FONT} font-size="22" '
            f'font-weight="400" font-style="italic">{_escape(line)}</text>\n'
        )
        cy_pos += 34

    speaker_svg = ""
    if speaker:
        speaker_svg = (
            f'<text x="120" y="340" fill="{ACCENT_COLOR}" {_FONT} font-size="18" '
            f'font-weight="600">{_escape(speaker)}</text>'
        )

    date_salience_text = f"{_escape(date_str)} · {_escape(score_text)}"
    badge_rect = (
        f'<rect x="40" y="26" width="240" height="34" rx="8" '
        f'fill="{badge_bg}" stroke="{badge_border}" stroke-width="1.5" />'
    )
    badge_txt = (
        f'<text x="160" y="49" fill="{badge_text}" {_FONT} font-size="13" '
        f'font-weight="800" text-anchor="middle">{_escape(badge_label)}</text>'
    )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg"
     viewBox="0 0 1200 675" width="1200" height="675">
  <defs>
    <linearGradient id="bg-grad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{BG_COLOR}" />
      <stop offset="100%" stop-color="{SURFACE_SUNKEN}" />
    </linearGradient>
    <linearGradient id="card-grad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{SURFACE_COLOR}" />
      <stop offset="100%" stop-color="{BG_COLOR}" />
    </linearGradient>
  </defs>

  <rect width="1200" height="675" fill="url(#bg-grad)" />

  <g opacity="0.04" stroke="{FG_COLOR}" stroke-width="1">
    <line x1="0" y1="135" x2="1200" y2="135" />
    <line x1="0" y1="270" x2="1200" y2="270" />
    <line x1="0" y1="405" x2="1200" y2="405" />
    <line x1="0" y1="540" x2="1200" y2="540" />
    <line x1="240" y1="0" x2="240" y2="675" />
    <line x1="480" y1="0" x2="480" y2="675" />
    <line x1="720" y1="0" x2="720" y2="675" />
    <line x1="960" y1="0" x2="960" y2="675" />
  </g>

  <g transform="translate(80, 60)">
    <rect x="0" y="0" width="32" height="32" rx="8" fill="{ACCENT_COLOR}" />
    <text x="16" y="22" fill="{FG_COLOR}" {_FONT} font-size="18"
          font-weight="900" text-anchor="middle">P</text>
    <text x="44" y="23" fill="{FG_COLOR}" {_FONT} font-size="20"
          font-weight="800">POLITIK<tspan fill="{ACCENT_COLOR}">DESK</tspan></text>

    <rect x="230" y="2" width="110" height="26" rx="6"
          fill="{SURFACE_SUNKEN}" stroke="{BORDER_COLOR}" />
    <text x="285" y="19" fill="{FG_MUTED}" {_FONT} font-size="12"
          font-weight="700" text-anchor="middle">{_escape(category)}</text>

    <text x="1040" y="22" fill="{FG_SUBTLE}" {_FONT} font-size="14"
          font-weight="500" text-anchor="end">{date_salience_text}</text>
  </g>

  {title_svg}

  <g transform="translate(80, 260)">
    <rect width="1040" height="260" rx="16" fill="url(#card-grad)"
          stroke="{BORDER_COLOR}" stroke-width="1.5" />
    <rect x="0" y="0" width="1040" height="6" rx="3" fill="{ACCENT_COLOR}" />
    {badge_rect}
    {badge_txt}
  </g>

  {speaker_svg}
  {claim_svg}

  <g transform="translate(120, 475)">
    <text x="0" y="0" fill="{FG_MUTED}" {_FONT} font-size="13"
          font-weight="600">KAYNAKLAR:</text>
    <text x="140" y="0" fill="{ACCENT_COLOR}" {_FONT} font-size="13"
          font-weight="600">{_escape(sources_str)}</text>
  </g>

  <g transform="translate(80, 580)">
    <line x1="0" y1="0" x2="1040" y2="0" stroke="{BORDER_COLOR}" stroke-width="1" />
    <text x="0" y="38" fill="{FG_MUTED}" {_FONT} font-size="13"
          font-weight="600">{_READING_NOTE}</text>
    <text x="1040" y="38" fill="{FG_SUBTLE}" {_FONT} font-size="13"
          font-weight="500" text-anchor="end">PolitikDesk #{event_id}</text>
  </g>
</svg>"""
    return svg


def render_event_card_svg(event_id: int) -> str | None:
    """Veritabanından olayı ve iddialarını çekerek SVG kartı döner."""
    data = repository.event_page(event_id, user_id=0)
    if not data or not data.get("event"):
        return None
    return generate_event_svg_card(data["event"], data.get("claims", []))
