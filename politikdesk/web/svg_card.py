"""Paylaşılan SVG kartlarının ortak parçaları: marka, metin, kanıt işareti.

Kart uygulamanın dışında açılır: stil sayfası ve yazı tipi dosyası yanında gitmez.
Bu yüzden renkler `tokens.DARK`'tan değer olarak yazılır ve yazı tipi yedekli verilir.
"""

from __future__ import annotations

from html import escape
from typing import Any, Final

from politikdesk.web.ui.components import STATUS_LABELS, STATUS_TOKEN
from politikdesk.web.ui.tokens import DARK

FONT: Final = "font-family=\"'Schibsted Grotesk', 'Segoe UI', system-ui, -apple-system, sans-serif\""
BG: Final = DARK["color-bg"]
SURFACE: Final = DARK["color-surface"]
BORDER: Final = DARK["color-border"]
FG: Final = DARK["color-fg"]
MUTED: Final = DARK["color-fg-muted"]
SUBTLE: Final = DARK["color-fg-subtle"]


def text(
    x: float,
    y: float,
    content: str,
    *,
    size: int,
    fill: str = FG,
    weight: int = 400,
    anchor: str = "start",
) -> str:
    """Kaçışlanmış tek satır metin. Ham metin verilir; kaçış burada yapılır."""
    return (
        f'<text x="{x}" y="{y}" {FONT} font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" fill="{fill}">{escape(str(content))}</text>'
    )


def frame(width: int, height: int, body: str) -> str:
    """Düz zeminli kart belgesi."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">'
        f'<rect width="{width}" height="{height}" fill="{BG}"/>{body}</svg>'
    )


def panel(x: float, y: float, width: float, height: float) -> str:
    return (
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="14" '
        f'fill="{SURFACE}" stroke="{BORDER}"/>'
    )


def brand(x: float, y: float, *, scale: float = 1.0) -> str:
    """Uygulamadaki marka işareti ve adı; `y` adın taban çizgisidir."""
    return (
        f'<g transform="translate({x - 4 * scale} {y - 18 * scale}) scale({scale})">'
        f'<path fill="{FG}" d="M4 4h16v11H11l-5 5v-5H4z"/>'
        f'<path fill="none" stroke="{BG}" stroke-width="1.7" stroke-linecap="round" '
        'd="M8 8h8M8 11.3h5"/></g>'
        + text(x + 25 * scale, y, "PolitikDesk", size=round(18 * scale), weight=700)
    )


def status_name(status: str | None) -> str:
    """Durumun cümle başı adı; tanınmayan durum en temkinli ada düşer."""
    name = STATUS_LABELS.get(status or "", STATUS_LABELS["unverified"])
    return name[:1].upper() + name[1:]


def status_color(status: str | None) -> str:
    return DARK[f"color-{STATUS_TOKEN.get(status or '', 'unverified')}"]


def marker(status: str | None, x: float, y: float, r: float) -> str:
    """Kanıt işareti: ayrımı renkle birlikte biçim de taşır (`css.py`, `.ruled`)."""
    color = status_color(status)
    token = STATUS_TOKEN.get(status or "", "unverified")
    ring = f'<circle cx="{x}" cy="{y}" r="{r - 1}" fill="none" stroke="{color}" stroke-width="2"'
    if token == "contra":
        return (
            f'<rect x="{x - r * 0.8}" y="{y - r * 0.8}" width="{r * 1.6}" height="{r * 1.6}" '
            f'rx="1" fill="{color}" transform="rotate(45 {x} {y})"/>'
        )
    if token == "partial":
        return f'{ring}/><path d="M{x} {y - r}a{r} {r} 0 0 0 0 {2 * r}z" fill="{color}"/>'
    if token == "single":
        return f"{ring}/>"
    if token == "unverified":
        return f'{ring} stroke-dasharray="3 2.5"/>'
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>'


def hidden_note(claims: list[dict[str, Any]], shown: int) -> str:
    """Kartta gösterilmeyen iddialar ve içlerindeki çelişki sayısı; kart bunu saklamaz."""
    hidden = claims[shown:]
    if not hidden:
        return ""
    note = f"Burada olmayan {len(hidden)} iddia var"
    disputed = sum(1 for c in hidden if c.get("evidence_status") == "contradicted")
    return f"{note}, {disputed} tanesi çelişkili" if disputed else note
