"""`robots.txt` ayrıştırıcısı: RFC 9309 eşleşme kuralı.

Standart kütüphanenin `RobotFileParser`ı dosyadaki İLK eşleşen satırı alır ve
`*` / `$` kalıplarını bilmez. `Allow: /` + `Disallow: /api/` yazan bir site
yasakladığı yolu bize açık göstermiş oluyordu; `Disallow: /*?ara=` ise hiç
görülmüyordu. RFC 9309 §2.2.2: en UZUN eşleşme kazanır, eşitlikte izin.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from urllib.parse import quote, unquote, urlsplit


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)


@lru_cache(maxsize=2048)
def _compile(pattern: str) -> re.Pattern[str]:
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    # Ardışık yıldızlar tek yıldıza iner: `/***…` düzenli ifadeyi üstel yavaşlatır.
    regex = ".*".join(re.escape(part) for part in re.split(r"\*+", body))
    return re.compile(regex + ("$" if anchored else ""), re.S)


def _normalize(path: str) -> str:
    """Yüzde kodlamasını tek biçime getirir (`%c3%a7` ile `ç` aynı yol)."""
    return quote(unquote(path), safe="/*$?=&:;,@!'()+~%-._")


class RobotsRules:
    def __init__(self, text: str) -> None:
        self._groups: list[_Group] = []
        current: _Group | None = None
        last_was_agent = False
        for raw in text.lstrip("\ufeff").splitlines():
            line = raw.split("#", 1)[0].strip()
            key, sep, value = line.partition(":")
            if not sep:
                continue
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                if current is None or not last_was_agent:
                    current = _Group()
                    self._groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
            elif key in ("allow", "disallow"):
                last_was_agent = False
                if current is not None and value:
                    current.rules.append((key == "allow", _normalize(value)))

    def _rules_for(self, user_agent: str) -> list[tuple[bool, str]]:
        product = user_agent.split("/", 1)[0].strip().lower()
        named = [g for g in self._groups if product and product in g.agents]
        chosen = named or [g for g in self._groups if "*" in g.agents]
        return [rule for group in chosen for rule in group.rules]

    def allowed(self, user_agent: str, url: str) -> bool:
        parts = urlsplit(url)
        path = _normalize((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
        if path == "/robots.txt":
            return True
        best_len, verdict = -1, True
        for allow, pattern in self._rules_for(user_agent):
            if _compile(pattern).match(path) and (
                len(pattern) > best_len or (len(pattern) == best_len and allow)
            ):
                best_len, verdict = len(pattern), allow
        return verdict
