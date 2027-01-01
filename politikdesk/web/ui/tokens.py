"""Renk, ölçü ve yazı değerleri: arayüzün tek kaynağı.

Bu dosya dışında hiçbir `.py` dosyasında ham hex bulunmaz; denetimi
`tests/test_design_tokens.py` yapar. Stil dosyası (`ui/css.py`) buradan üretilir.

Görünüm kararları kökteki `DESIGN.md`'de. Kısaca:

  * Zemin ve yüzeyler nötrdür. Renk iki işe ayrılır: haberin konusu (küçük kare)
    ve iddianın kanıt durumu (simge + yazı).
  * Kanıt durumu hiçbir yerde yalnız renkle anlatılmaz; simge ve metin her zaman
    yanındadır, çünkü yeşil/kırmızı ayrımını göremeyen okur vardır.
  * Birincil düğme renkli değildir, metin rengiyle doludur: renk bilgiye ayrılır.
"""

from __future__ import annotations

from typing import Final

# ═══ Renk
# Anahtarlar CSS değişken adlarıdır (`--` öneki `css.py`'de eklenir). İki tema aynı
# adları taşır; kontrastları `tests/test_design_tokens.py` her koşumda yeniden ölçer.

LIGHT: Final[dict[str, str]] = {
    # Yüzeyler
    "color-bg": "#F4F5F7",
    "color-surface": "#FFFFFF",
    "color-surface-sunken": "#F7F8FA",  # giriş kutusu, alıntı
    "color-selected": "#EDF1F8",  # seçili satır, etkin sekme
    "color-overlay": "#FFFFFF",
    "shadow-card": "0 1px 2px rgb(20 23 28 / .07)",
    # Çizgiler
    "color-border": "#E3E6EB",
    "color-border-strong": "#7F8693",  # etkileşimli kenarlık, en az 3:1
    # Metin
    "color-fg": "#14171C",
    "color-fg-muted": "#4D545F",
    "color-fg-subtle": "#5F6672",
    "color-fg-on-accent": "#FFFFFF",
    # Bağlantı ve odak
    "color-accent": "#2458D6",
    "color-accent-hover": "#1B47B3",
    "color-accent-subtle": "#EAF0FD",
    # Kanıt durumu
    "color-strong": "#0B7A4B",
    "color-strong-subtle": "#E8F5EE",
    "color-partial": "#8F5400",
    "color-partial-subtle": "#FCF3E3",
    "color-single": "#B2460E",
    "color-single-subtle": "#FDF0E8",
    "color-contra": "#C22E3C",
    "color-contra-subtle": "#FCEDEE",
    "color-unverified": "#5F6672",  # renksiz: doğrulanmamış iddia ağırlık taşımaz
    "color-unverified-subtle": "#F1F3F6",
    # Haberin konusu. Siyasi yönle ilgisi yoktur.
    "color-cat-ekonomi": "#2560DA",
    "color-cat-politika": "#B32F7E",
    "color-cat-dis_politika": "#0A7183",
    "color-cat-guvenlik": "#A8412B",
    "color-cat-hukuk": "#7049D0",
    "color-cat-enerji": "#8F5B00",
    "color-cat-teknoloji": "#4554C4",
    "color-cat-saglik_toplum": "#427518",
    "color-cat-yerel": "#0B7772",
    "color-cat-diger": "#5F6672",
    # Grafik
    "color-chart-1": "#2E6BE6",
    "color-chart-2": "#0E8F8A",
    "color-chart-3": "#7A55D8",
    "color-chart-4": "#B96E00",
    "color-chart-5": "#4E8A1E",
    "color-chart-6": "#7F8693",
    # Yayın baş harfleri: renk adın özetinden seçilir, yayının duruşunu anlatmaz.
    "color-logo-fg": "#FFFFFF",
    "color-logo-0": "#B3282D",
    "color-logo-1": "#2F4B8F",
    "color-logo-2": "#1F6B57",
    "color-logo-3": "#A84A0B",
    "color-logo-4": "#5D3F94",
    "color-logo-5": "#7A5D0C",
    "color-logo-6": "#16697A",
    "color-logo-7": "#A12E6B",
}

DARK: Final[dict[str, str]] = {
    "color-bg": "#0E1013",
    "color-surface": "#16191E",
    "color-surface-sunken": "#1B1F25",
    "color-selected": "#212731",
    "color-overlay": "#1B1F25",
    "shadow-card": "inset 0 1px 0 rgb(255 255 255 / .04)",
    "color-border": "#262B33",
    "color-border-strong": "#6C7482",
    "color-fg": "#F0F2F5",
    "color-fg-muted": "#B1B8C4",
    "color-fg-subtle": "#98A0AD",
    "color-fg-on-accent": "#0E1013",
    "color-accent": "#8AB4FF",
    "color-accent-hover": "#A9C8FF",
    "color-accent-subtle": "#182338",
    "color-strong": "#58D39B",
    "color-strong-subtle": "#13271E",
    "color-partial": "#F3B557",
    "color-partial-subtle": "#2A2113",
    "color-single": "#FF9A62",
    "color-single-subtle": "#2C1C13",
    "color-contra": "#FF7D86",
    "color-contra-subtle": "#2E181B",
    "color-unverified": "#98A0AD",
    "color-unverified-subtle": "#1F242B",
    "color-cat-ekonomi": "#7FAAFF",
    "color-cat-politika": "#FF86C4",
    "color-cat-dis_politika": "#5CC9E0",
    "color-cat-guvenlik": "#FF9C86",
    "color-cat-hukuk": "#B79BFF",
    "color-cat-enerji": "#F5B14C",
    "color-cat-teknoloji": "#A3ADFF",
    "color-cat-saglik_toplum": "#9DD662",
    "color-cat-yerel": "#47CFC4",
    "color-cat-diger": "#98A0AD",
    "color-chart-1": "#6C9DFF",
    "color-chart-2": "#47CFC4",
    "color-chart-3": "#B79BFF",
    "color-chart-4": "#F5B14C",
    "color-chart-5": "#9DD662",
    "color-chart-6": "#7C8492",
    "color-logo-fg": "#FFFFFF",
    "color-logo-0": "#B3282D",
    "color-logo-1": "#3B5AA8",
    "color-logo-2": "#1F6B57",
    "color-logo-3": "#A84A0B",
    "color-logo-4": "#6A4BA6",
    "color-logo-5": "#7A5D0C",
    "color-logo-6": "#16697A",
    "color-logo-7": "#A12E6B",
}

# Rengi olan konular (`analysis.taxonomy.CATEGORIES`, "tümü" hariç).
CATEGORY_KEYS: Final[tuple[str, ...]] = tuple(
    name.removeprefix("color-cat-") for name in LIGHT if name.startswith("color-cat-")
)
LOGO_COLORS: Final[int] = 8

# Kanıt durumu -> token öneki. Bileşenler durumu buradan renge çevirir;
# hiçbir bileşen kendi eşlemesini tutmaz.
STATUS_TOKEN: Final[dict[str, str]] = {
    "strongly_corroborated": "strong",
    "partially_corroborated": "partial",
    "single_source": "single",
    "contradicted": "contra",
    "unverified": "unverified",
    "attribution_verified": "accent",
}

# ═══ Boşluk
SPACE: Final[dict[str, str]] = {
    "space-1": "4px",
    "space-2": "8px",
    "space-3": "12px",
    "space-4": "16px",
    "space-5": "20px",
    "space-6": "24px",
    "space-8": "32px",
    "space-12": "48px",
}

RADIUS: Final[dict[str, str]] = {
    "radius-sm": "6px",
    "radius-md": "8px",  # menü satırı, çip
    "radius-lg": "14px",  # kart
    "radius-xl": "16px",  # pencere
    "radius-full": "9999px",
}

# Kartın hafif gölgesi temaya göre değişir (`shadow-card`, yukarıda). Bunlar yalnız
# sayfanın üstünde açılan şeyler içindir.
SHADOW: Final[dict[str, str]] = {
    "shadow-sm": "0 1px 3px rgb(0 0 0 / .1)",
    "shadow-md": "0 6px 18px -4px rgb(0 0 0 / .2)",
    "shadow-lg": "0 20px 60px -12px rgb(0 0 0 / .45)",
}

# ═══ Yazı
# Tek aile, dosyaları `web/static/fonts/` altında; dış adresten yazı tipi çekilmez.
# Türkçe harfleri `test_fonts_cover_turkish_glyphs` denetler. Sabit genişlikli yazı
# yalnız kod ve kimlik numarası içindir.
_SANS = "'Schibsted Grotesk', 'Segoe UI', system-ui, -apple-system, Roboto, Arial, sans-serif"
FONT: Final[dict[str, str]] = {
    "font-display": _SANS,
    "font-body": _SANS,
    "font-mono": "'IBM Plex Mono', ui-monospace, SFMono-Regular, Consolas, monospace",
}

# (boyut, satır yüksekliği, harf aralığı)
TEXT: Final[dict[str, tuple[str, str, str]]] = {
    "text-xs": ("13px", "18px", "0"),
    "text-sm": ("14px", "20px", "0"),
    "text-base": ("15px", "1.5", "0"),
    "text-lg": ("16px", "22px", "-.01em"),
    "text-xl": ("20px", "27px", "-.018em"),
    "text-2xl": ("25px", "30px", "-.025em"),
    "text-3xl": ("26px", "34px", "-.03em"),
    "text-4xl": ("38px", "42px", "-.03em"),
}

WEIGHT: Final[dict[str, str]] = {
    "weight-normal": "450",
    "weight-medium": "550",
    "weight-semibold": "650",
    "weight-bold": "700",
}

# ═══ Yerleşim
LAYOUT: Final[dict[str, str]] = {
    "sidebar-w": "224px",
    "detail-w": "404px",
    "topbar-h": "62px",
    "content-max": "1320px",
    "content-pad-x": "24px",
    "prose-max": "68ch",
    "card-pad": "20px",
    "nav-item-h": "34px",
    "control-h": "38px",
}

# ═══ Hareket
MOTION: Final[dict[str, str]] = {
    "ease-out": "cubic-bezier(0, 0, .2, 1)",
    "ease-spring": "cubic-bezier(.16, 1, .3, 1)",
    "dur-hover": "120ms",
    "dur-press": "80ms",
    "dur-pop": "180ms",
}


# ═════════════════════════════════════════════ WCAG yardımcıları
def _srgb_to_linear(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    """WCAG 2.x bağıl parlaklık. Girdi `#RRGGBB`."""
    raw = hex_color.lstrip("#")
    r, g, b = (int(raw[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * _srgb_to_linear(r) + 0.7152 * _srgb_to_linear(g) + 0.0722 * _srgb_to_linear(b)


def contrast_ratio(fg: str, bg: str) -> float:
    """İki rengin WCAG kontrast oranı (1.0 – 21.0).

    `tests/test_design_tokens.py` bunu kullanarak paletin TAMAMINI her
    koşumda yeniden doğrular — palet bir iddia değil, ölçülen bir olgudur.
    """
    a, b = relative_luminance(fg), relative_luminance(bg)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)
