"""Resmî sitelerde içerik bağlantısını menü bağlantısından ayırır.

Sayfadaki her `<a>` haber değildir. "Son Tutanak", "Kanun Teklifleri" ya da "Denetim
Raporları" menü başlıklarıdır; bunlar birincil kaynağın açıklaması diye saklanınca
teyit kurallarına uydurma birincil kaynak girer (ölçüm 2026-12-31: TBMM'den toplanan
bütün kayıtlar menü bağlantısıydı).
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

_MIN_TITLE_WORDS = 4
_MIN_SLUG_WORDS = 4


def item_url(
    href: str, title: str, page_url: str, *, numbered: bool = False
) -> str | None:
    """Bağlantı tekil bir içeriğe gidiyorsa mutlak adresi, değilse `None`.

    Tekil içerik: aynı sitede, listeleme sayfasının kendisi olmayan, yolunda kayıt
    numarası ya da en az dört sözcüklük kısa ad taşıyan ve başlığı en az dört sözcük
    olan sayfa. `numbered`: site her kayda numara veriyorsa kısa ad yetmez.
    """
    if href.startswith("#") or len(title.split()) < _MIN_TITLE_WORDS:
        return None
    url = urljoin(page_url, href)
    parts, page = urlsplit(url), urlsplit(page_url)
    if parts.scheme not in ("http", "https"):
        return None
    if (parts.hostname or "").removeprefix("www.") != (page.hostname or "").removeprefix("www."):
        return None
    path = parts.path.rstrip("/")
    if not path or path.casefold() == page.path.rstrip("/").casefold():
        return None
    if re.search(r"\d", path):
        return url
    words = re.split(r"[-_]", path.rsplit("/", 1)[-1])
    return url if not numbered and len(words) >= _MIN_SLUG_WORDS else None
