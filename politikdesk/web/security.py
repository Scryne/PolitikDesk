"""Oturum ve yönlendirme güvenliği yardımcıları (giriş ekranı ile ara katman paylaşır)."""

from __future__ import annotations

import secrets
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi import Response

DEFAULT_NEXT = "/feed"
SESSION_COOKIE = "pd_token"
SESSION_MAX_AGE = 30 * 86400


def tokens_match(provided: str, expected: str) -> bool:
    """Sabit süreli belirteç karşılaştırması.

    `compare_digest` ASCII dışı `str` görünce `TypeError` atar; "ş" yazan bir
    ziyaretçi 401 yerine 500 alıyordu. Bayt karşılaştırması her girdiyi kabul eder.
    """
    if not expected:
        return False
    return secrets.compare_digest(
        provided.encode("utf-8", "surrogateescape"), expected.encode("utf-8", "surrogateescape")
    )


def safe_next_path(value: str | None) -> str:
    """Giriş sonrası hedefi yalnız BU sitedeki bir yola izin verecek şekilde süzer.

    `//site` ve `/\\site` tarayıcıda başka bir alan adına gider; sekme ve satır
    sonu ise tarayıcı tarafından silindiği için aynı kapıyı aralar. Değer zaten
    bir kez çözülmüş gelir (sorgu/form ayrıştırıcısı), burada YENİDEN çözülmez:
    ikinci çözüm `/%2Fsite` girdisini `//site` yapar.
    """
    if not value or not value.startswith("/") or value.startswith("//"):
        return DEFAULT_NEXT
    if "\\" in value or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        return DEFAULT_NEXT
    try:
        parts = urlsplit(value)
    except ValueError:
        return DEFAULT_NEXT
    if parts.scheme or parts.netloc or parts.path.rstrip("/") in ("/login", "/logout"):
        return DEFAULT_NEXT
    return value


def strip_token(path: str, query: str) -> str:
    """Yol + sorgudan `token` parametresini çıkarır (geçmişte ve günlükte kalmasın)."""
    kept = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True) if k != "token"]
    return f"{path}?{urlencode(kept)}" if kept else path


def set_session_cookie(response: Response, token: str, *, secure: bool) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        secure=secure,
        max_age=SESSION_MAX_AGE,
        path="/",
    )
