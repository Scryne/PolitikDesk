"""Gündemin sağ sütunu: seçili haberin bilgileri, kaynakları ve tweet taslağı.

Aynı parça iki yerden basılır: sayfa açılırken ilk haber için sunucuda, kullanıcı başka
satıra geçince `/feed/detail/{id}` ile.
"""

from __future__ import annotations

import urllib.parse
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

from politikdesk.analysis.taxonomy import CATEGORY_MAP, REGION_MAP
from politikdesk.editorial.generator import ANGLES
from politikdesk.evidence.explain import KIND_LABELS, explain
from politikdesk.web.ui import action_attrs, esc, event_badge, icon, panel
from politikdesk.web.ui import format as fmt
from politikdesk.web.ui.components import STATUS_LABELS, esc_url, evidence_tone, logo
from politikdesk.web.ui.icons import status_icon
from politikdesk.web.ui.tokens import CATEGORY_KEYS, STATUS_TOKEN

COMPONENT_LABELS = {
    "independent_sources": "Bağımsız kaynak sayısı",
    "tier_weight": "Kaynak kalitesi (en iyi katman)",
    "velocity": "Yayılma hızı (ilk 60 dk)",
    "key_entity": "Anahtar varlık",
    "primary_source": "Birincil kaynak",
    "freshness": "Tazelik",
}

PENALTY_LABELS = {
    "weak_evidence_and_stale": "Zayıf kanıt + bayatlama",
    "weak_evidence": "Zayıf kanıt",
    "stale": "Bayatlama",
}

# "Teyitli bilgiler" başlığına girecek durumlar; gerisi "henüz kesin değil"dir.
KNOWN_STATUSES = ("strongly_corroborated", "partially_corroborated", "attribution_verified")

# Bir olayın kanıt durumu (`components.evidence_tone`) gündem satırında nasıl okunur.
TONE_LABELS = {
    "strongly_corroborated": "Teyitli",
    "partially_corroborated": "Kısmen teyitli",
    "contradicted": "Çelişkili",
}


def is_ready(row: dict[str, Any]) -> bool:
    """Üretim kapısının gündemden görülebilen iki koşulu (`guards.py`)."""
    return bool(row.get("claim_count")) and bool(row.get("evidence_count"))


def category_badge(row: dict[str, Any]) -> str:
    key = str(row.get("category") or "ekonomi")
    tone = key if key in CATEGORY_KEYS else "diger"
    return f'<span class="badge-category cat-{tone}">{esc(CATEGORY_MAP.get(key, key))}</span>'


def region_badge(row: dict[str, Any]) -> str:
    key = str(row.get("region") or "turkiye")
    return f'<span class="badge-region">{esc(REGION_MAP.get(key, key))}</span>'


def tone_badge(row: dict[str, Any]) -> str:
    """Olayın kanıt durumu: simge + metin."""
    tone = evidence_tone(row)
    label = TONE_LABELS.get(tone, "Teyit bekliyor")
    token = STATUS_TOKEN.get(tone, "unverified") if tone in TONE_LABELS else "unverified"
    name = tone if tone in TONE_LABELS else "unverified"
    return f'<span class="badge {token}">{status_icon(name, 14)}{label}</span>'


def breakdown_text(raw: dict[str, Any] | None) -> str:
    """`{'official':1,'media':3}` → `Resmî 1 · Medya 3`."""
    if not raw:
        return "kaynak kırılımı yok"
    return " · ".join(
        f"{KIND_LABELS.get(kind, kind)} {count}" for kind, count in sorted(raw.items()) if count
    )


def evidence_line(row: dict[str, Any]) -> str:
    """Kanıt durumunun kesin ifadesi."""
    claims = int(row.get("claim_count") or 0)
    weak = int(row.get("weak_claim_count") or 0)
    contra = int(row.get("contradicted_count") or 0)
    groups = int(row.get("independence_groups") or 0)

    parts: list[str] = []
    if not claims:
        parts.append("iddia çıkarılmadı")
    elif weak == 0:
        parts.append(f"{claims} iddia · tümü teyitli")
    else:
        parts.append(f"{claims} iddia · {claims - weak} teyitli")
    if contra:
        parts.append(f"{contra} çelişkili")
    if groups < 2:
        parts.append("tek yayın grubu")
    if row.get("review_flag") == "needs_review":
        parts.append("denetimde")
    return " · ".join(parts)


# ═══════════════════════════════════════════════ saatlik yayılma

_STEPS = tuple(timedelta(minutes=m) for m in (15, 30, 60, 120, 180, 360, 720, 1440, 2880))


def bars(
    columns: Sequence[tuple[str, Iterable[tuple[str, int]]]], *, label: str, title: str = ""
) -> str:
    """Sütun grafiği. `columns`: (eksen yazısı, ((konu anahtarı ya da "", sayı), ...)).

    Sayılar sütunun üstünde yazılıdır; renk yalnız konuyu ayırır.
    """
    data = [(text, [(k, n) for k, n in parts if n]) for text, parts in columns]
    top = max((sum(n for _, n in parts) for _, parts in data), default=0)
    if not top:
        return ""
    items = []
    for text, parts in data:
        total = sum(n for _, n in parts)
        stack = "".join(
            f'<i{f' class="cat-{k}"' if k else ""} style="height:{n / top * 78:.1f}%"></i>'
            for k, n in parts
        )
        items.append(
            f"<li>{f'<b>{total}</b>' if total else ''}{stack}{f'<em>{esc(text)}</em>' if text else ''}</li>"
        )
    heading = f'<p class="bars-title">{esc(title)}</p>' if title else ""
    return f'{heading}<ol class="bars" aria-label="{esc(label)}">{"".join(items)}</ol>'


def spread(moments: Sequence[datetime], *, minimum: int = 4) -> str:
    """Haberin yayınlara zaman içinde yayılması. Anlamlı seyir yoksa boş döner."""
    times = sorted(fmt.local(m) for m in moments if m)
    if len(times) < minimum or times[-1] - times[0] < timedelta(minutes=45):
        return ""
    step = next((s for s in _STEPS if (times[-1] - times[0]) / s <= 11), None)
    if step is None:
        return ""
    base = times[0].replace(hour=0, minute=0, second=0, microsecond=0)
    start = base + ((times[0] - base) // step) * step
    count = (times[-1] - start) // step + 1
    if count < 3:
        return ""
    totals = [0] * count
    for moment in times:
        totals[(moment - start) // step] += 1
    every = 1 if count <= 4 else 3
    daily = step >= timedelta(hours=12)
    columns = [
        (
            (fmt.day_month(start + i * step) if daily else f"{start + i * step:%H:%M}")
            if i % every == 0
            else "",
            (("", n),),
        )
        for i, n in enumerate(totals)
    ]
    return bars(columns, label="Zamana göre haber sayısı", title="Zamana göre haber sayısı")


# ═══════════════════════════════════════════════ bilgiler


def _claim(claim: dict[str, Any]) -> str:
    status = claim["evidence_status"]
    token = STATUS_TOKEN.get(status, "unverified")
    names = list(claim.get("source_names") or [])
    support = f", {fmt.plural_count(len(names), 'yayın')}" if names else ""
    detail = explain(status, claim.get("status_reason"))
    speaker = f"<p>Söyleyen: {esc(claim['speaker'])}</p>" if claim.get("speaker") else ""
    sources = f"<p>Aktaran: {esc(', '.join(names))}</p>" if names else ""
    return (
        f'<li class="{token}"><details><summary>{status_icon(status, 16)}'
        f"<span>{esc(claim['claim_text'])}"
        f"<small>{esc(STATUS_LABELS.get(status, status))}{support}</small></span></summary>"
        f'<div class="why"><p>{esc(detail["sentence"])}</p>{speaker}{sources}</div></details></li>'
    )


def _facts(claims: list[dict[str, Any]]) -> str:
    if not claims:
        return (
            '<p class="subtle">Bu haberden henüz iddia çıkarılmadı. Kaynaklar sekmesinde '
            "haberin kendisini okuyabilirsin.</p>"
        )
    known = [c for c in claims if c["evidence_status"] in KNOWN_STATUSES]
    contra = [c for c in claims if c["evidence_status"] == "contradicted"]
    open_ = [c for c in claims if c not in known and c not in contra]
    groups = (
        ("Kaynaklar burada ayrılıyor", contra),
        ("Teyitli bilgiler", known),
        ("Henüz kesin değil", open_),
    )
    return "".join(
        f'<h3>{title}<small>{len(items)}</small></h3><ul class="facts">'
        f"{''.join(_claim(c) for c in items)}</ul>"
        for title, items in groups
        if items
    )


def salience_panel(row: dict[str, Any]) -> str:
    """Önem puanının kırılımı (F3-07)."""
    breakdown = row.get("salience_breakdown") or {}
    rows = "".join(
        f"<tr><td>{esc(COMPONENT_LABELS.get(key, key))}</td>"
        f"<td class='num'>{esc(fmt.number(float(value), 2))}</td></tr>"
        for key, value in sorted((breakdown.get("components") or {}).items())
        if isinstance(value, int | float)
    )
    rows += "".join(
        f"<tr><td>{esc(PENALTY_LABELS.get(key, key))}</td>"
        f"<td class='num'>−{esc(fmt.number(float(value), 2))}</td></tr>"
        for key, value in sorted((breakdown.get("penalties") or {}).items())
        if isinstance(value, int | float)
    )
    body = f"""<table>
  <thead><tr><th>Bileşen</th><th class="num">Puan</th></tr></thead>
  <tbody>
  {rows or "<tr><td colspan='2' class='subtle'>Kırılım henüz hesaplanmadı.</td></tr>"}
  <tr><td><b>Genel toplam</b> <span class="subtle">(0–90)</span></td>
      <td class="num"><b>{esc(fmt.number(row["global_salience"]))}</b></td></tr>
  <tr><td>Senin önceliklerin <span class="subtle">(0–10, saklanmaz)</span></td>
      <td class="num">+{esc(fmt.number(row["personal_salience"]))}</td></tr>
  </tbody>
</table>
<p class="subtle fine">Bu bir <b>önem</b> puanıdır, <b>doğruluk skoru değildir.</b> Haberin gündemde
  ne kadar yer tuttuğunu gösterir; iddianın doğru olduğu anlamına gelmez. Kuralla hesaplanır; beğeni
  ve paylaşım gibi etkileşim girdisi içermez.</p>"""
    score = esc(fmt.number(row["displayed_salience"]))
    return panel(f"<span>Önem puanı neden {score}?</span>", body, cls="quiet")


# ═══════════════════════════════════════════════ kaynaklar


def _outlets(articles: list[dict[str, Any]], row: dict[str, Any]) -> str:
    if not articles:
        return '<p class="subtle">Bu olaya bağlı haber yok.</p>'
    items = []
    for a in articles:
        seen = a["published_at"] or a["first_seen_at"]
        title = esc(a["title"])
        link = (
            f'<a href="{esc_url(a["canonical_url"])}" target="_blank" rel="noopener noreferrer">{title}</a>'
            if a.get("canonical_url")
            else title
        )
        copy = " · aynı metin" if a.get("near_duplicate_of_id") else ""
        items.append(
            f"<li>{logo(a['source_name'])}<span><b>{esc(a['source_name'])}</b>"
            f'<time title="{esc(fmt.precise(seen))}">{esc(fmt.date_time(seen))}</time>'
            f"<small>{esc(KIND_LABELS.get(a['kind'], a['kind']))}{copy}</small><br>{link}</span></li>"
        )
    counts = (
        f"{fmt.plural_count(len(articles), 'haber')}, "
        f"{fmt.plural_count(int(row.get('independent_count') or 0), 'bağımsız teyit')}"
    )
    graph = spread([a["published_at"] or a["first_seen_at"] for a in articles])
    return (
        f'<p class="subtle">{counts}. {esc(breakdown_text(row.get("source_breakdown")))}</p>'
        f'{graph}<ul class="outlets">{"".join(items)}</ul>'
    )


# ═══════════════════════════════════════════════ tweet


def tweet_module(row: dict[str, Any]) -> str:
    """Hazır taslak, üretim seçenekleri ya da neden üretilemediği."""
    event_id = row["id"]
    latest = row.get("latest_draft")

    if latest and latest.get("is_grounded"):
        body_text = latest.get("body") or ""
        angle_key = latest.get("angle") or "inform"
        length = len(body_text)
        over = length > 280
        intent_url = f"https://x.com/intent/tweet?text={urllib.parse.quote(body_text)}"
        return f"""
<div class="feed-tweet-box" id="tweet-box-{event_id}" data-has-draft="true">
  <p class="tweet-state"><span class="badge strong">{icon("check", 14)}Tweet hazır</span>
    <span class="subtle">Açı: {esc(ANGLES.get(angle_key, (angle_key, ""))[0])}</span></p>
  <div class="tweet-paper">
    <textarea class="feed-tweet-textarea" readonly{action_attrs("select-all")} aria-label="Tweet taslağı">{esc(body_text)}</textarea>
    <p class="tweet-foot"><span>Her cümle bir iddiaya bağlı; doğruluk hükmü değildir</span>
      <span>{f"{length} karakter, zincir" if over else f"{length} / 280"}</span></p>
  </div>
  <div class="btn-row">
    <button class="btn primary" type="button"{action_attrs("copy", body_text, "X Tweeti")}>{icon("copy", 16)}<span>Kopyala</span></button>
    <a class="btn" href="{intent_url}" target="_blank" rel="noopener noreferrer">{icon("share", 16)}<span>X'te paylaş</span></a>
  </div>
  <p class="tweet-links"><a href="/draft/{latest["id"]}">Stüdyoda düzenle</a>
    <a href="/api/events/{event_id}/card.svg" target="_blank" rel="noopener noreferrer">Görsel kartı aç</a></p>
</div>"""

    if not is_ready(row):
        return (
            f'<div class="feed-tweet-box" id="tweet-box-{event_id}" data-has-draft="false">'
            '<p class="subtle">Yeterli kanıt oluşmadan paylaşım taslağı üretilmez. En az bir iddianın '
            "kaynağa bağlanması gerekiyor.</p></div>"
        )

    angles = "".join(
        f'<button class="btn{" primary" if key == "inform" else ""}" type="button" title="{esc(hint)}"'
        f'{action_attrs("quick-draft", event_id, key)}>{esc(label)}</button>'
        for key, (label, hint) in ANGLES.items()
    )
    return f"""
<div class="feed-tweet-box" id="tweet-box-{event_id}" data-has-draft="false">
  <p class="subtle">Bir açı seç; taslak yalnız bu haberin kanıtlarından yazılır.</p>
  <div class="angles">{angles}</div>
</div>"""


# ═══════════════════════════════════════════════ panel

TABS = (("facts", "Bilgiler"), ("sources", "Kaynaklar"), ("tweet", "Tweet yaz"))


def detail_body(row: dict[str, Any], data: dict[str, Any]) -> str:
    """Panelin içi. `row`: gündem satırı, `data`: `repository.event_page` çıktısı."""
    event_id = row["id"]
    first = row.get("first_reported_at") or row.get("created_at")
    moment = fmt.local(first) if first else None
    today = moment is not None and moment.date() == fmt.local(datetime.now(moment.tzinfo)).date()
    first_text = f"{moment:%H:%M}" if moment and today else fmt.day_month(first)
    ready = (
        '<span class="badge strong">Yazıma hazır</span>'
        if is_ready(row)
        else '<span class="badge">Kanıt bekliyor</span>'
    )
    summary = (row.get("summary") or "").strip()
    numbers = (
        ("Yayın", fmt.number(int(row.get("source_count") or 0)), "Haberi veren yayın sayısı"),
        (
            "Bağımsız",
            fmt.number(int(row.get("independence_groups") or 0)),
            "Aynı gruba ait yayınlar tek sayılır",
        ),
        ("İlk haber", first_text, fmt.precise(first)),
        ("Önem", fmt.number(row["displayed_salience"]), "Önem puanıdır, doğruluk skoru değildir"),
    )
    stats = "".join(
        f'<div title="{esc(hint)}"><dt>{name}</dt><dd>{esc(value)}</dd></div>'
        for name, value, hint in numbers
    )
    tabs = "".join(
        f'<button type="button" role="tab" id="tab-{key}" aria-controls="pane-{key}" '
        f'aria-selected="{"true" if key == "facts" else "false"}"'
        f'{"" if key == "facts" else " tabindex=\"-1\""}{action_attrs("detail-tab", key)}>{label}</button>'
        for key, label in TABS
    )
    panes = {
        "facts": f'<p class="subtle fine">{esc(evidence_line(row))}</p>{_facts(data["claims"])}{salience_panel(row)}',
        "sources": _outlets(data["articles"], row),
        "tweet": tweet_module(row),
    }
    pane_html = "".join(
        f'<div role="tabpanel" id="pane-{key}" aria-labelledby="tab-{key}"'
        f"{'' if key == 'facts' else ' hidden'}>{panes[key]}</div>"
        for key, _ in TABS
    )
    return f"""<div class="detail-in" data-detail-id="{event_id}">
  <div class="feed-meta">{category_badge(row)}{region_badge(row)}{event_badge(row["status"])}{ready}</div>
  <h2 class="detail-title"><a href="/event/{event_id}">{esc(row["title"])}</a></h2>
  {f'<p class="detail-sum">{esc(summary)}</p>' if summary else ""}
  <dl class="detail-facts">{stats}</dl>
  <div class="detail-tabs" role="tablist" aria-label="Haber ayrıntısı">{tabs}</div>
  {pane_html}
  <a class="btn detail-open" href="/event/{event_id}">Olay sayfasını aç{icon("arrow-right", 16)}</a>
</div>"""


def detail_aside(body: str) -> str:
    """Sağ sütunun kabuğu. Dar ekranda listeye dönüş düğmesi taşır."""
    content = body or (
        '<div class="empty"><p>Bir haber seçince bilgileri, kaynakları ve tweet taslağı '
        "burada açılır.</p></div>"
    )
    return (
        '<aside class="detail" id="feed-detail" aria-label="Seçili haber">'
        f'<button class="btn ghost detail-close" type="button"{action_attrs("close-detail")}>'
        f'{icon("arrow-left", 16)}<span>Listeye dön</span></button>'
        f'<div id="feed-detail-body">{content}</div></aside>'
    )
