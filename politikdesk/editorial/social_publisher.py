"""Editoryal Taslakların X Paylaşımı ve Aşılmaz Güvenlik Kapısı (Spec §12.4, TCK 217/A).

İlkeler:
  - Hiçbir taslak, zorunlu Güvenlik Kapısından (`SocialSecurityGate`) geçmeden X'e gönderilemez.
  - TCK 217/A (Halkı Yanıltıcı Bilgiyi Alenen Yayma) ve Hakaret/İsnat denetimi zorunludur.
  - Epistemik bütünlük: Yalnızca teyitli veya açık 'attribution' şerhi taşıyan
    taslaklar yayınlanabilir.
  - Canlı X API kimlik bilgisi yoksa mock/dry-run modunda çalışır; test edilebilirdir.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from politikdesk.observability import get_logger
from politikdesk.turkce import fold_tr

log = get_logger(__name__)

# Yasaklı veya suç isnadı oluşturan hakaret ve dezenformasyon kalıpları
_DEFAMATION_PATTERNS = (
    r"\b(hain|vatan\s*haini|hırsız|şerefsiz|alçak|teröristtir)\b",
    r"\b(kesinlikle\s*suçlu|yargılanmadan\s*hüküm|rüşvetçi)\b",
)

# TCK 217/A dezenformasyon / infial tetikleyici panik ifadeleri
_PANIC_DISINFO_PATTERNS = (
    r"\b(büyük\s*felaket\s*gizleniyor|savaş\s*başladı|tüm\s*bankalar\s*battı)\b",
    r"\b(nükleer\s*sızıntı\s*var|seçimler\s*iptal\s*edildi|olağanüstü\s*hal\s*ilan\s*edildi)\b",
)


class UnsafeSocialPublicationError(Exception):
    """Güvenlik kapısını geçemeyen taslakların yayınlanmasını engelleyen istisna."""


@dataclass(frozen=True)
class SafetyGateResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)
    has_tck217a_risk: bool = False
    has_defamation_risk: bool = False
    epistemic_verified: bool = True


def evaluate_social_safety_gate(
    text: str,
    *,
    evidence_status: str = "unverified",
    is_attribution: bool = False,
) -> SafetyGateResult:
    """Aşılmaz güvenlik kapısı: TCK 217/A, hakaret, isnat ve epistemik tavan denetimi."""
    reasons: list[str] = []
    has_defamation = False
    has_panic = False

    # `casefold()` "SAVAŞ BAŞLADI" yazımındaki I harfini "i" yapar ve kalıp
    # eşleşmez; büyük harfle yazmak kapıyı atlatırdı.
    lowered = fold_tr(text)

    # 1. Hakaret ve isnat denetimi
    for pat in _DEFAMATION_PATTERNS:
        if match := re.search(pat, lowered):
            has_defamation = True
            reasons.append(f"Hakaret / hukuka aykırı isnat riski tespit edildi: {match.group(0)}")

    # 2. TCK 217/A panik ve dezenformasyon denetimi
    for pat in _PANIC_DISINFO_PATTERNS:
        if match := re.search(pat, lowered):
            has_panic = True
            reasons.append(
                f"TCK 217/A kamu barışını bozucu yanıltıcı bilgi riski: {match.group(0)}"
            )

    # 3. Epistemik doğruluk denetimi
    epistemic_ok = True
    if evidence_status in ("unverified", "contradicted") and not is_attribution:
        epistemic_ok = False
        reasons.append(
            f"Kanıt durumu yetersiz ({evidence_status}); 'attribution' şerhi olmadan paylaşılamaz."
        )

    passed = (not has_defamation) and (not has_panic) and epistemic_ok

    return SafetyGateResult(
        passed=passed,
        reasons=reasons,
        has_tck217a_risk=has_panic,
        has_defamation_risk=has_defamation,
        epistemic_verified=epistemic_ok,
    )


def format_x_thread(
    title: str,
    lead: str,
    claims: list[dict[str, Any]],
    event_id: int,
    *,
    base_url: str | None = None,
    max_tweet_len: int = 280,
) -> list[str]:
    """Editoryal taslağı X thread dizisine dönüştürür (tek uygulama).

    Her iddia kendi kanıt durumunu ve kendi kaynaklarını taşır; kaynağı
    bilinmeyen iddiaya kaynak adı uydurulmaz. Olay adresi yalnız dışarıdan
    açılabilen bir adres tanımlıysa yazılır.
    """
    from politikdesk.web.export_formats import clip, public_event_url, status_label

    url = f"{base_url.rstrip('/')}/event/{event_id}" if base_url else public_event_url(event_id)
    link = f"\n\nKanıt kütüğü: {url}" if url else ""
    head = clip(title, 110)
    room = max_tweet_len - len(head) - len(link) - 2
    tweets = [f"{head}\n\n{clip(lead, room)}{link}"]

    for i, c in enumerate(claims, 1):
        speaker = str(c.get("speaker") or "").strip()
        names = c.get("source_names") or ([c["source"]] if c.get("source") else [])
        prefix = f"{i}/{len(claims)} [{status_label(c)}] " + (f"{speaker}: " if speaker else "")
        suffix = f"\n\nKaynak: {clip(', '.join(map(str, names)), 80)}" if names else ""
        text = clip(str(c.get("claim_text") or ""), max_tweet_len - len(prefix) - len(suffix) - 2)
        tweets.append(f"{prefix}“{text}”{suffix}")

    return tweets


class XPublisherClient:
    """X / Twitter API entegrasyonu (Mock / Üretim arayüzü)."""

    def __init__(self, api_key: str | None = None, api_secret: str | None = None) -> None:
        self.api_key = api_key
        self.api_secret = api_secret
        self.published_threads: list[list[str]] = []
        self.blocked_attempts: list[dict[str, Any]] = []

    def publish_thread(
        self,
        thread: list[str],
        *,
        gate_result: SafetyGateResult | None = None,
        evidence_status: str = "unverified",
        is_attribution: bool = False,
    ) -> dict[str, Any]:
        """Güvenlik kapısını geçemeyen hiçbir taslağı yayınlamaz."""
        from politikdesk.feature_flags import is_social_publish_enabled

        if not is_social_publish_enabled():
            raise UnsafeSocialPublicationError(
                "Sosyal medya yayınlama özelliği sistem yöneticisi tarafından devre dışı bırakıldı."
            )

        combined_text = " ".join(thread)

        # 1. Aşama: Birleşik metin üzerinden zorunlu iç güvenlik kapısı değerlendirmesi
        internal_check = evaluate_social_safety_gate(
            combined_text,
            evidence_status=evidence_status,
            is_attribution=is_attribution,
        )

        # 2. Aşama: Dışarıdan iletilen gate_result varsa onunla tutarlılık kontrolü
        external_passed = gate_result.passed if gate_result is not None else True

        if not (internal_check.passed and external_passed):
            ext_reasons = gate_result.reasons if gate_result else []
            all_reasons = list(set(internal_check.reasons + ext_reasons))
            log.warning(
                "social_publish_blocked_by_safety_gate",
                reasons=all_reasons,
                tweet_count=len(thread),
                has_tck217a=internal_check.has_tck217a_risk,
                has_defamation=internal_check.has_defamation_risk,
            )
            self.blocked_attempts.append({
                "thread": thread,
                "reasons": all_reasons,
            })
            raise UnsafeSocialPublicationError(
                f"Güvenlik kapısı ihlali! Nedenler: {', '.join(all_reasons)}"
            )

        # Mock / Gerçek gönderim
        self.published_threads.append(thread)
        log.info("social_thread_published", tweet_count=len(thread))
        return {
            "status": "success",
            "tweet_count": len(thread),
            "thread_id": f"x-mock-{len(self.published_threads)}",
        }
