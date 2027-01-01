"""Gündemin altındaki dört kutu: haber yoğunluğu, beklenen yayınlar, konular, sözler.

Her kutu kendi verisini okur; biri düşerse yalnız o kutu hata gösterir. Okunamayan veri
sıfır ya da "yok" diye basılmaz.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from politikdesk.analysis.taxonomy import CATEGORY_MAP
from politikdesk.observability import get_logger
from politikdesk.web import repository
from politikdesk.web.feed_detail import bars
from politikdesk.web.ui import card, esc
from politikdesk.web.ui import format as fmt
from politikdesk.web.ui.tokens import CATEGORY_KEYS

log = get_logger(__name__)

HOURS = 12
HORIZON_HOURS = 48

# `ingestion.topics.TOPIC_KEYWORDS` anahtarlarının okunuşu.
TOPIC_LABELS = {
    "enflasyon": "Enflasyon",
    "politika_faizi": "Politika faizi",
    "kur_ve_rezervler": "Kur ve rezervler",
    "butce_ve_hazine": "Bütçe ve hazine",
    "issizlik_ve_istihdam": "İşsizlik ve istihdam",
    "buyume": "Büyüme",
    "asgari_ucret_ve_zamlar": "Asgari ücret ve zamlar",
    "vergi_ve_harclar": "Vergi ve harçlar",
    "kamu_borclanmasi": "Kamu borçlanması",
    "derecelendirme": "Derecelendirme",
}


def _empty(text: str) -> str:
    return f'<p class="subtle">{esc(text)}</p>'


def _volume() -> str:
    rows = repository.article_volume(hours=HOURS)
    if not rows:
        return _empty(f"Son {HOURS} saatte haber toplanmadı.")
    now = fmt.local(datetime.now(UTC)).replace(minute=0, second=0, microsecond=0)
    hours = [now - timedelta(hours=HOURS - 1 - i) for i in range(HOURS)]
    counts: dict[datetime, dict[str, int]] = {h: {} for h in hours}
    totals: dict[str, int] = {}
    for row in rows:
        slot = counts.get(fmt.local(row["hour"]))
        if slot is None:
            continue
        key = row["category"] if row["category"] in CATEGORY_KEYS else "diger"
        slot[key] = slot.get(key, 0) + row["n"]
        totals[key] = totals.get(key, 0) + row["n"]
    order = sorted(totals, key=lambda k: totals[k], reverse=True)
    columns = [
        (f"{h:%H}.00" if i % 3 == 2 else "", tuple((k, counts[h].get(k, 0)) for k in order))
        for i, h in enumerate(hours)
    ]
    keys = "".join(f'<li class="cat-{k}">{esc(CATEGORY_MAP[k])}</li>' for k in order)
    return bars(columns, label=f"Son {HOURS} saatte saat başına haber") + f'<ul class="keys">{keys}</ul>'


def _expected() -> str:
    from politikdesk.analysis import expected_events

    late = expected_events.delayed(limit=2)
    coming = expected_events.upcoming(hours=HORIZON_HOURS, limit=5 - len(late))
    if not late and not coming:
        return _empty(f"Önümüzdeki {HORIZON_HOURS} saatte takvimde resmî yayın yok.")
    today = fmt.local(datetime.now(UTC)).date()

    def item(signal: Any, *, is_late: bool) -> str:
        moment = fmt.local(signal.expected_at)
        day = "" if moment.date() == today else f", {fmt.day_month(moment)}"
        note = f"{signal.institution or 'Kurum belirtilmedi'}{day}"
        if is_late:
            note += ", gecikti"
        return (
            f"<li{' class="late"' if is_late else ''}><time>{moment:%H:%M}</time>"
            f'<div><b title="{esc(signal.title)}">{esc(fmt.shorten(signal.title, 80))}</b>'
            f"<span>{esc(note)}</span></div></li>"
        )

    return (
        '<ul class="agenda">'
        + "".join(item(s, is_late=True) for s in late)
        + "".join(item(s, is_late=False) for s in coming)
        + "</ul>"
    )


def _topics() -> str:
    rows = repository.topic_counts()
    if not rows:
        return _empty("Son 24 saatte konu etiketi alan haber yok.")
    top = max(max(r["now"], r["before"]) for r in rows) or 1
    return (
        '<ul class="rise">'
        + "".join(
            f"<li><span>{esc(TOPIC_LABELS.get(r['topic'], r['topic'].replace('_', ' ')))}</span>"
            f"<b>{r['now']}<small>önceki gün {r['before']}</small></b>"
            f'<i style="--now:{r["now"] / top:.3f};--before:{r["before"] / top:.3f}"></i></li>'
            for r in rows
        )
        + '</ul><p class="subtle fine">Çubuk son 24 saati, çentik önceki 24 saati gösterir.</p>'
    )


def _promises() -> str:
    from politikdesk.political_memory.service import get_promise_tracker
    from politikdesk.web.promises_view import outcome_mark

    promises = get_promise_tracker(limit=4)
    if not promises:
        return _empty("Haberlerden çıkarılmış söz yok.")
    return (
        '<ul class="pledges">'
        + "".join(
            f'<li><p><a class="plain" href="/event/{p["event_id"]}">{esc(fmt.shorten(p["claim_text"], 130))}</a></p>'
            f"<div><span>{esc(p['speaker'] or 'Söyleyen belirtilmedi')}, "
            f"{esc(fmt.day_month(p['first_reported_at']))}</span>{outcome_mark(p)}</div></li>"
            for p in promises
        )
        + "</ul>"
    )


def _box(title: str, build: Callable[[], str], *, actions: str = "") -> str:
    try:
        body = build()
    except Exception as exc:  # noqa: BLE001
        log.warning("feed_side_failed", panel=title, error=str(exc))
        body = '<p class="subtle" role="alert">Bu kutu okunamadı. Sayfayı yenile.</p>'
    return card(body, title=title, actions=actions)


def side_panels() -> str:
    return (
        '<div class="feed-more-panels">'
        + _box("Haber yoğunluğu", _volume, actions=f'<span class="subtle">son {HOURS} saat</span>')
        + _box(
            "Beklenen yayınlar", _expected, actions='<a href="/admin/calendar/">Takvimi aç</a>'
        )
        + _box("Konuşulan konular", _topics, actions='<span class="subtle">son 24 saat</span>')
        + _box("Verilen sözler", _promises, actions='<a href="/promises">Hepsini gör</a>')
        + "</div>"
    )
