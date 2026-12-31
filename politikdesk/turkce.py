"""Türkçe metin ve yerel saat yardımcıları — tek doğruluk kaynağı.

Python'un `lower/upper/casefold` işlevleri Türkçe bilmez: "İhracat" →
"i̇hracat" (i + birleşen nokta), "FAİZ KARARI".casefold() → "karari".
`strftime("%B")` ise kapsayıcının yereline bağlıdır ve İngilizce döner.
"""

from __future__ import annotations

import unicodedata
from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

from politikdesk.config import get_settings

ISTANBUL: Final = ZoneInfo("Europe/Istanbul")

MONTHS_SHORT: Final[tuple[str, ...]] = (
    "Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara",
)  # fmt: skip
MONTHS_LONG: Final[tuple[str, ...]] = (
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
)  # fmt: skip


def fold_tr(text: str) -> str:
    """Büyük/küçük harf duyarsız karşılaştırma biçimi (aksanlar korunur)."""
    normalized = unicodedata.normalize("NFC", text)
    return normalized.replace("İ", "i").replace("I", "ı").casefold()


_SEARCH_FOLD: Final[dict[int, int]] = str.maketrans("İIıŞĞÜÖÇÂÎÛ", "iiişğüöçâîû")


def fold_search(text: str) -> str:
    """Arama biçimi: İ I ı i tek harfe iner. SQL'deki `pd_fold` ile AYNI kural."""
    return unicodedata.normalize("NFC", text).translate(_SEARCH_FOLD).lower()


def escape_like(text: str) -> str:
    """LIKE / ILIKE kalıbındaki özel karakterleri harf yapar."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def like_pattern(text: str) -> str:
    """`pd_fold(sütun) LIKE %s` için kalıp."""
    return f"%{escape_like(fold_search(text.strip()))}%"


def upper_tr(text: str) -> str:
    return text.replace("i", "İ").replace("ı", "I").upper()


def local(moment: datetime) -> datetime:
    """Saat dilimli anı kullanıcının dilimine çevirir; dilimsiz olana dokunmaz."""
    if moment.tzinfo is None:
        return moment
    return moment.astimezone(ZoneInfo(get_settings().timezone))


def today() -> date:
    """Uygulama saat diliminde bugün. Konteyner UTC koşsa da gün İstanbul'da döner."""
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


def long_date(day: date) -> str:
    """`25 Ağustos 2026`"""
    return f"{day.day} {MONTHS_LONG[day.month - 1]} {day.year}"


def short_datetime(moment: datetime) -> str:
    """`25 Ağu 14:32`, yerel saatle."""
    at = local(moment)
    return f"{at.day} {MONTHS_SHORT[at.month - 1]} {at:%H:%M}"


__all__ = [
    "MONTHS_LONG",
    "MONTHS_SHORT",
    "escape_like",
    "fold_search",
    "fold_tr",
    "like_pattern",
    "local",
    "long_date",
    "short_datetime",
    "upper_tr",
]
