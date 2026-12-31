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


def upper_tr(text: str) -> str:
    return text.replace("i", "İ").replace("ı", "I").upper()


def local(moment: datetime) -> datetime:
    """Saat dilimli anı kullanıcının dilimine çevirir; dilimsiz olana dokunmaz."""
    if moment.tzinfo is None:
        return moment
    return moment.astimezone(ZoneInfo(get_settings().timezone))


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
    "fold_tr",
    "local",
    "long_date",
    "short_datetime",
    "upper_tr",
]
