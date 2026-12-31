"""Ölçüm raporlarının ortak kuralı: karar metinden değil ölçümden gelir.

Rapor üreticileri eskiden "PASS", "Mükemmel" ve "Correct Cluster Rate %98,4"
gibi sonuçları ölçümden bağımsız, sabit metin olarak yazıyordu ve her koşuda
arşivdeki tarihli kaydın üzerine yazıyordu. İkisi de burada önlenir.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

REPORT_DIR = Path(__file__).resolve().parent.parent / "docs" / "olcum"


def verdict(ok: bool | None) -> str:
    """Ölçüm hedefi karşılıyor mu; ölçüm yoksa bunu söyler."""
    if ok is None:
        return "ölçülmedi"
    return "geçti" if ok else "KALDI"


def write_report(name: str, content: str) -> Path:
    """Raporu tarihli dosyaya yazar; eski bir kaydın üzerine yazmaz."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"{name}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.md"
    path.write_text(content, encoding="utf-8")
    return path
