"""Omnichannel Editoryal Yayın Formatlayıcı ve Dejavu Koruması (Spec §12.4, B-29).

Üretilen editoryal analizleri, teyitli olayları ve taslakları tek tıkla 4 temel
platform formatına dönüştürür ve editoryal tekrar/dejavu denetimi yapar:
  1. X (Twitter) Thread Dizisi
  2. LinkedIn Analitik Gönderi
  3. Telegram / WhatsApp Bülten Notu
  4. Newsletter / Web Yayını Markdown/HTML
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from politikdesk.db import connection
from politikdesk.editorial.social_publisher import evaluate_social_safety_gate, format_x_thread
from politikdesk.observability import get_logger
from politikdesk.turkce import fold_tr
from politikdesk.web.export_formats import public_event_url, status_label

log = get_logger(__name__)


@dataclass(frozen=True)
class RepetitionAlert:
    """Tekrarlayan içerik uyarısı."""

    is_duplicate_risk: bool
    similarity_score: float
    matched_draft_id: int | None = None
    matched_title: str | None = None
    days_ago: int | None = None
    warning_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class OmnichannelPackage:
    """4 platform için hazırlanmış çoklu yayın paketi."""

    event_id: int
    draft_id: int | None
    title: str
    lead: str
    x_thread: list[str]
    linkedin_post: str
    telegram_note: str
    newsletter_markdown: str
    safety_gate: dict[str, Any]
    repetition_alert: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_anti_repetition(
    title: str,
    body: str,
    *,
    event_id: int | None = None,
    days_window: int = 30,
) -> RepetitionAlert:
    """Son 30 gündeki taslaklarla benzerlik karşılaştırması yapar."""
    sql = """
        SELECT d.id, e.title, d.created_at,
               EXTRACT(DAY FROM (now() - d.created_at))::int AS days_ago
        FROM drafts d JOIN events e ON e.id = d.event_id
        WHERE d.created_at >= now() - make_interval(days => %s)
          AND (%s::bigint IS NULL OR d.event_id != %s)
          AND COALESCE(d.user_action, '') NOT IN ('rejected', 'regenerated')
        ORDER BY d.created_at DESC
        LIMIT 50
    """
    title_words = set(fold_tr(title).split())

    try:
        with connection() as conn, conn.cursor() as cur:
            cur.execute(sql, (days_window, event_id, event_id))
            rows = cur.fetchall()
    except Exception as exc:
        log.warning("anti_repetition_db_error", error=str(exc))
        return RepetitionAlert(
            is_duplicate_risk=False,
            similarity_score=0.0,
            warning_message="Tekrar kontrolü yapılamadı (veritabanı erişilemez).",
        )

    for r in rows:
        past_title = r.get("title") or ""
        past_words = set(fold_tr(past_title).split())
        if not past_words or not title_words:
            continue
        intersection = title_words.intersection(past_words)
        jaccard = len(intersection) / len(title_words.union(past_words))

        if jaccard >= 0.35:
            days = r.get("days_ago") or 0
            return RepetitionAlert(
                is_duplicate_risk=True,
                similarity_score=round(jaccard, 2),
                matched_draft_id=r["id"],
                matched_title=past_title,
                days_ago=days,
                warning_message=(
                    f"Bu konu ve benzer başlık {days} gün önce '{past_title}' "
                    f"taslağında işlenmiş görünüyor (Benzerlik: %{int(jaccard * 100)})."
                ),
            )

    return RepetitionAlert(
        is_duplicate_risk=False,
        similarity_score=0.0,
        warning_message=f"Son {days_window} günde benzer başlıklı taslak yok.",
    )


def _event_link(event_id: int, base_url: str | None) -> str | None:
    return f"{base_url.rstrip('/')}/event/{event_id}" if base_url else public_event_url(event_id)


def _claim_text(claim: dict[str, Any]) -> tuple[str, str]:
    return str(claim.get("claim_text") or "").strip(), str(claim.get("speaker") or "").strip()


def format_linkedin_post(
    title: str,
    lead: str,
    claims: list[dict[str, Any]],
    event_id: int,
    *,
    base_url: str | None = None,
) -> str:
    """LinkedIn bilgi notu: özet, iddialar ve kanıt durumları."""
    lines = [title, "", "Özet:", lead, "", "İddialar ve kanıt durumu:"]
    for c in claims:
        text, speaker = _claim_text(c)
        lines.append(f"• [{status_label(c)}]{f' {speaker}:' if speaker else ''} {text}")
    if not claims:
        lines.append("• Bu olaydan henüz iddia çıkarılmadı.")
    if url := _event_link(event_id, base_url):
        lines += ["", f"Kanıt kütüğü: {url}"]
    lines += ["", "#PolitikDesk"]
    return "\n".join(lines)


def format_telegram_note(
    title: str,
    lead: str,
    claims: list[dict[str, Any]],
    event_id: int,
    *,
    base_url: str | None = None,
) -> str:
    """Telegram / WhatsApp için hızlı okunabilir bülten bilgi notu."""
    lines = [f"*{title}*", "", f"_{lead}_", "", "*İddialar ve kanıt durumu:*"]
    lines += [f"• [{status_label(c)}] {_claim_text(c)[0]}" for c in claims]
    if not claims:
        lines.append("• Bu olaydan henüz iddia çıkarılmadı.")
    if url := _event_link(event_id, base_url):
        lines += ["", f"[Kanıt kütüğü]({url})"]
    return "\n".join(lines)


def format_newsletter_markdown(
    title: str,
    lead: str,
    claims: list[dict[str, Any]],
    event_id: int,
    *,
    base_url: str | None = None,
) -> str:
    """Newsletter / E-posta bülteni için Markdown formatı."""
    lines = [
        f"# {title}",
        "",
        f"> {lead}",
        "",
        "## İddialar ve kanıt durumu",
        "",
        "| # | İddia / Beyan | Konuşmacı | Kanıt Durumu |",
        "|---|---|---|---|",
    ]
    for idx, c in enumerate(claims, 1):
        text, speaker = (part.replace("|", "/").replace("\n", " ") for part in _claim_text(c))
        lines.append(f"| {idx} | {text} | {speaker or '—'} | {status_label(c)} |")
    url = _event_link(event_id, base_url)
    lines += ["", f"[Kanıt kütüğü]({url})" if url else "Kaynak: PolitikDesk kanıt kütüğü"]
    return "\n".join(lines)


def build_omnichannel_package_from_event(
    event_id: int,
    *,
    draft_id: int | None = None,
    custom_title: str | None = None,
    custom_body: str | None = None,
) -> OmnichannelPackage:
    """Bir olay veya taslak için 4 platformluk yayın paketini üretir.

    Olay yoksa `LookupError`: içeriği olmayan bir pakete başlık uydurulmaz.
    Veritabanı hatası yutulmaz; "olay yok" ile "okunamadı" ayrı şeylerdir.
    """
    sql = """
        SELECT e.id, e.title, e.summary,
               COALESCE((SELECT json_agg(json_build_object(
                   'claim_text', c.claim_text,
                   'speaker', c.speaker,
                   'claim_type', c.claim_type,
                   'evidence_status', c.evidence_status,
                   'source_names', ARRAY(
                       SELECT DISTINCT s.name FROM evidence ev
                       JOIN articles a ON a.id = ev.article_id
                       JOIN sources s ON s.id = a.source_id
                       WHERE ev.claim_id = c.id AND ev.stance = 'supports')
               ) ORDER BY CASE c.evidence_status
                   WHEN 'strongly_corroborated' THEN 0 WHEN 'attribution_verified' THEN 1
                   WHEN 'partially_corroborated' THEN 2 WHEN 'contradicted' THEN 3
                   WHEN 'single_source' THEN 4 ELSE 5 END, c.id)
                 FROM claims c WHERE c.event_id = e.id), '[]'::json) AS claims_json
        FROM events e
        WHERE e.id = %s AND e.merged_into_id IS NULL
    """
    with connection() as conn, conn.cursor() as cur:
        cur.execute(sql, (event_id,))
        row = cur.fetchone()
    if not row:
        raise LookupError(f"Olay yok: {event_id}")

    title = str(custom_title or row["title"])
    lead = str(custom_body or row["summary"] or row["title"])
    claims_list: list[dict[str, Any]] = row["claims_json"] or []

    # Formatlamalar
    x_thread = format_x_thread(title, lead, claims_list, event_id)
    linkedin_post = format_linkedin_post(title, lead, claims_list, event_id)
    telegram_note = format_telegram_note(title, lead, claims_list, event_id)
    newsletter_md = format_newsletter_markdown(title, lead, claims_list, event_id)

    # Güvenlik kapısı denetimi
    combined_text = f"{title} {lead} " + " ".join(x_thread)
    # Metin bütün iddiaları taşır; kapı en zayıf olanına göre karar verir.
    weak = [
        c
        for c in claims_list
        if c.get("evidence_status") in ("unverified", "contradicted")
        and c.get("claim_type") != "attribution"
    ]
    top = (weak or claims_list or [{}])[0]
    gate = evaluate_social_safety_gate(
        combined_text,
        evidence_status=str(top.get("evidence_status") or "unverified"),
        is_attribution=top.get("claim_type") == "attribution",
    )

    # Dejavu / Tekrar koruması
    rep_alert = check_anti_repetition(title, lead, event_id=event_id)

    return OmnichannelPackage(
        event_id=event_id,
        draft_id=draft_id,
        title=title,
        lead=lead,
        x_thread=x_thread,
        linkedin_post=linkedin_post,
        telegram_note=telegram_note,
        newsletter_markdown=newsletter_md,
        safety_gate=asdict(gate),
        repetition_alert=rep_alert.to_dict(),
    )
