"""Çok Kanallı (Omnichannel) Editoryal Dışa Aktarım Motoru.

PolitikDesk olaylarından farklı editoryal ve sosyal medya kanalları için
insan denetimli, kurala dayalı ve yapılandırılmış metinler üretir.

Üç kural (Spec §15 madde 3, §8.2, §8.4):
  * Metnin bütünü "doğrulanmış" diye sunulmaz; her iddia KENDİ kanıt
    durumunu taşır. Aynı olayda çelişkili iddia da bulunabilir.
  * Haber sayısı "bağımsız kaynak" değildir; yayın grubu sayısı ayrı yazılır.
  * Önem skoru geçen her metin, bunun doğruluk ölçüsü olmadığını söyler.
Otomatik yayın YAPMAZ; editörün kopyalayıp veya Web Intent ile inceleyip
yayımlaması için hazır taslaklar sunar (Spec §15/6).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from politikdesk.briefing.audio_compiler import STATUS_NARRATION
from politikdesk.config import get_settings

# Markdown bağlantısı HTML kaçış katmanının DIŞINDADIR. `esc_url()` yalnızca
# sunucu-üretimi HTML'i korur; buradan çıkan metin Substack/e-bülten gibi
# başka bir işleyiciye gider ve orada bizim kaçışımız devrede değildir.
#
# İki ayrı risk kapatılır:
#   1. Şema — bağlantı `http`/`https` değilse hiç yazılmaz.
#   2. Sözdizimi kaçışı — başlıktaki `]` veya URL'deki `)` bağlantıyı
#      erken kapatıp arkasına serbest Markdown yazılmasına izin verirdi.
_SAFE_LINK_SCHEMES = ("http://", "https://")


def _safe_link_url(raw: object) -> str | None:
    """Markdown bağlantısına yazılabilir bir URL mi? Değilse `None`."""
    url = str(raw or "").strip()
    if not url.lower().startswith(_SAFE_LINK_SCHEMES):
        return None
    # Parantez ve boşluk bağlantı sözdizimini bozar; `<...>` biçimi de
    # `>` içeren bir URL'de kırılır, o yüzden doğrudan kodlanır.
    return url.replace("(", "%28").replace(")", "%29").replace(" ", "%20").replace(">", "%3E")


def _md_text(raw: object) -> str:
    """Markdown bağlantı ETİKETİ için: köşeli parantezleri etkisizleştirir."""
    return str(raw or "").replace("[", r"\[").replace("]", r"\]")


STATUS_LABELS: dict[str, str] = {
    "strongly_corroborated": "GÜÇLÜ TEYİTLİ",
    "partially_corroborated": "KISMEN TEYİTLİ",
    "single_source": "TEK KAYNAKLI",
    "contradicted": "ÇELİŞKİLİ",
    "unverified": "DOĞRULANMAMIŞ",
    "attribution_verified": "BEYAN SABİT",
}


# Dışa aktarılan metnin sonundaki tek cümlelik okuma anahtarı.
EVIDENCE_NOTE = (
    "Köşeli parantezdeki etiket her iddianın kendi kanıt durumudur; "
    "önem skoru doğruluk ölçüsü değildir."
)
_SCORE_NOTE = "önem, doğruluk ölçüsü değildir"


def status_label(claim: dict[str, Any]) -> str:
    """Bilinmeyen durum olumluya değil, en temkinli etikete düşer."""
    return STATUS_LABELS.get(str(claim.get("evidence_status")), STATUS_LABELS["unverified"])


def clip(text: str, limit: int) -> str:
    """Metni sözcük sınırında keser ve kesildiğini gösterir."""
    text = text.strip()
    if len(text) <= limit:
        return text
    head = text[: max(limit - 1, 1)]
    cut = head.rfind(" ")
    return (head[:cut] if cut > limit // 2 else head).rstrip(" ,;:.") + "…"


def wrap_lines(text: str, width: int, max_lines: int) -> list[str]:
    """Metni sözcük sınırından satırlara böler; sığmayan son satır "…" ile biter."""
    words, lines = text.split(), [""]
    for i, word in enumerate(words):
        candidate = f"{lines[-1]} {word}".strip()
        if len(candidate) <= width:
            lines[-1] = candidate
        elif len(lines) == max_lines:
            lines[-1] = clip(f"{lines[-1]} {' '.join(words[i:])}", width)
            break
        else:
            lines.append(word)
    return [clip(line, width) for line in lines if line]


def public_event_url(event_id: Any) -> str | None:
    """Dışarıdan açılabilen olay adresi; yoksa `None`.

    Adres `PD_PUBLIC_BASE_URL`'den gelir. Yerel kurulumun `localhost` adresi
    başkasına gönderilen metne yazılmaz: okur için ölü bağlantıdır.
    """
    base = get_settings().public_base_url.rstrip("/")
    host = (urlsplit(base).hostname or "").lower()
    if not host or host == "localhost" or host.startswith("127."):
        return None
    return f"{base}/event/{event_id}"


def source_names(articles: Sequence[dict[str, Any]], limit: int | None = None) -> list[str]:
    """Yinelenmeyen kaynak adları; aynı yayının beş haberi tek addır."""
    names = dict.fromkeys(
        str(a.get("source_name") or a.get("source_slug") or a.get("slug") or "Kaynak")
        for a in articles
    )
    return list(names)[:limit]


def _groups(ev: dict[str, Any], articles: Sequence[dict[str, Any]]) -> int:
    counted = ev.get("independence_groups")
    if counted is not None:
        return int(counted)
    return len({a.get("independence_group") or name for a in articles for name in source_names([a])})


def coverage_text(ev: dict[str, Any], articles: Sequence[dict[str, Any]]) -> str:
    """`5 haber · 3 yayın grubu`"""
    return f"{len(articles)} haber · {_groups(ev, articles)} yayın grubu"


def score_text(ev: dict[str, Any]) -> str:
    score = ev.get("salience_score")
    return "Önem skoru: —" if score is None else f"Önem skoru: {int(score)}/90 ({_SCORE_NOTE})"


def _claim_lines(claims: Sequence[dict[str, Any]], limit: int | None, bullet: str) -> list[str]:
    shown = claims[:limit] if limit else claims
    if not shown:
        return [f"{bullet}Bu olaydan henüz iddia çıkarılmadı."]
    lines = [f"{bullet}[{status_label(c)}] {str(c.get('claim_text') or '').strip()}" for c in shown]
    if len(claims) > len(shown):
        lines.append(f"{bullet}ve {len(claims) - len(shown)} iddia daha")
    return lines


def to_x_thread(
    ev: dict[str, Any], claims: list[dict[str, Any]], articles: list[dict[str, Any]]
) -> list[str]:
    """Olayı X için 280 karakter sınırına uyumlu zincire böler."""
    title = str(ev.get("title", "Gelişme"))
    footer = f"\n\n{coverage_text(ev, articles)}\n{score_text(ev)}"
    tweets = [f"PolitikDesk kanıt dökümü\n\n{clip(title, 250 - len(footer))}{footer}"]

    shown = claims[:5]
    for idx, c in enumerate(shown, start=1):
        prefix = f"({idx}/{len(shown)}) [{status_label(c)}] "
        tweets.append(prefix + clip(str(c.get("claim_text") or ""), 280 - len(prefix)))

    rest = f"\nBu dizide yer almayan iddia: {len(claims) - 5}" if len(claims) > 5 else ""
    url = public_event_url(ev.get("id"))
    link = f"\n{url}" if url else ""
    names = ", ".join(source_names(articles, 4)) or "—"
    tail = f"{rest}\n\nKöşeli parantez, iddianın kendi kanıt durumudur.{link}"
    tweets.append(f"Haberin yer aldığı kaynaklar: {clip(names, 245 - len(tail))}{tail}")
    return tweets


def to_linkedin_brief(
    ev: dict[str, Any], claims: list[dict[str, Any]], articles: list[dict[str, Any]]
) -> str:
    """LinkedIn bilgi notu: iddialar, durumları ve kaynakça. Yorum eklemez."""
    lines = [
        f"MAKRO GÜNDEM ÖZETİ: {ev.get('title', 'Gelişme')}"
        if ev.get("vertical", "macro_economy") == "macro_economy"
        else f"GÜNDEM ÖZETİ: {ev.get('title', 'Gelişme')}",
        "",
        f"Kapsam: {coverage_text(ev, articles)}",
        score_text(ev),
        "",
        "İDDİALAR VE KANIT DURUMU:",
        *_claim_lines(claims, 4, "• "),
        "",
        "KAYNAKÇA:",
    ]
    for a in articles[:4]:
        lines.append(f"- {source_names([a])[0]}: {a.get('title', '')}")
    if len(articles) > 4:
        lines.append(f"- ve {len(articles) - 4} haber daha")
    lines += ["", EVIDENCE_NOTE]
    if url := public_event_url(ev.get("id")):
        lines.append(f"Kanıt dosyası: {url}")
    lines += ["", "#PolitikDesk"]
    return "\n".join(lines)


def to_instant_dispatch(
    ev: dict[str, Any], claims: list[dict[str, Any]], articles: list[dict[str, Any]]
) -> str:
    """Telegram ve WhatsApp için madde işaretli kısa bülten."""
    return "\n".join(
        [
            f"POLİTİKDESK ANLIK BÜLTEN (#{ev.get('id', '')})",
            f"*{ev.get('title', 'Gelişme')}*",
            f"_{coverage_text(ev, articles)}_",
            f"_{score_text(ev)}_",
            "",
            "*İddialar ve kanıt durumu:*",
            *_claim_lines(claims, 4, "• "),
            "",
            f"*Haberin yer aldığı kaynaklar:* {', '.join(source_names(articles, 4)) or '—'}",
        ]
    )


def to_audio_script(
    ev: dict[str, Any], claims: list[dict[str, Any]], articles: list[dict[str, Any]]
) -> str:
    """Yaklaşık 60 saniyelik seslendirme metni; her iddianın durumu söylenir."""
    spoken = [
        f"{str(c.get('claim_text') or '').strip().rstrip('.')}. "
        + STATUS_NARRATION.get(str(c.get("evidence_status")), STATUS_NARRATION["unverified"])
        for c in claims[:3]
    ] or ["Bu olaydan henüz iddia çıkarılmadı."]
    title = str(ev.get("title", "Gelişme")).rstrip(". ")
    return (
        f"PolitikDesk hızlı gündem bülteni. {title}. "
        f"Gelişmeyi {_groups(ev, articles)} yayın grubu, toplam {len(articles)} haberle işledi. "
        + " ".join(spoken)
    )


def to_bluesky_post(
    ev: dict[str, Any], claims: list[dict[str, Any]], articles: list[dict[str, Any]]
) -> str:
    """Bluesky için azami 300 karakter."""
    footer = f"\n\n{coverage_text(ev, articles)}\n{score_text(ev)}"
    title = clip(str(ev.get("title", "Gelişme")), 110)
    text = f"PolitikDesk kanıt dökümü\n\n{title}"
    if claims:
        prefix = f"\n[{status_label(claims[0])}] "
        room = 300 - len(text) - len(prefix) - len(footer)
        text += prefix + clip(str(claims[0].get("claim_text") or ""), room)
    return text + footer


def to_mastodon_post(
    ev: dict[str, Any], claims: list[dict[str, Any]], articles: list[dict[str, Any]]
) -> str:
    """Mastodon için azami 500 karakter. Sığmayan iddia yarım değil, hiç yazılmaz."""
    head = [
        f"PolitikDesk kanıt dökümü: {clip(str(ev.get('title', 'Gelişme')), 130)}",
        coverage_text(ev, articles),
        score_text(ev),
        "",
    ]
    tail = ["", f"Kaynaklar: {clip(', '.join(source_names(articles, 3)) or '—', 80)}", "#PolitikDesk"]
    room = 500 - len("\n".join(head + tail)) - 1
    body: list[str] = []
    for line in _claim_lines(claims, 3, "• "):
        line = clip(line, 160)
        if len(line) + 1 > room:
            break
        body.append(line)
        room -= len(line) + 1
    return "\n".join(head + body + tail)


def to_newsletter_markdown(
    ev: dict[str, Any], claims: list[dict[str, Any]], articles: list[dict[str, Any]]
) -> str:
    """E-bülten için Markdown bloğu."""
    lines = [
        f"### {ev.get('title', 'Gelişme')}",
        "",
        f"> **Kapsam:** {coverage_text(ev, articles)}  ",
        f"> {score_text(ev)}",
        "",
        "**İddialar ve kanıt durumu:**",
        "",
    ]
    for idx, c in enumerate(claims, start=1):
        lines.append(f"{idx}. **[{status_label(c)}]** {c.get('claim_text')}")
    if not claims:
        lines.append("Bu olaydan henüz iddia çıkarılmadı.")

    lines += ["", "**Kaynakça:**", ""]
    for a in articles:
        label = _md_text(a.get("title", ""))
        source_name = _md_text(source_names([a])[0])
        url = _safe_link_url(a.get("canonical_url") or a.get("url"))
        if url:
            lines.append(f"- *{source_name}* — [{label}]({url})")
        else:
            # Bağlantı kullanılamıyor: kaynak ve başlık YİNE DE yazılır.
            # Kaynağın nereden geldiğini düşürmek, bozuk bir bağlantıyı
            # düşürmekten daha kötüdür (Spec §9.3 kaynak gösterimi).
            lines.append(f"- *{source_name}* — {label}")

    lines.append(f"\n_{EVIDENCE_NOTE}_\n\n---\n")
    return "\n".join(lines)
