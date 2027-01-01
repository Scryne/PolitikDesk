"""Gündem: haber listesi, sağda seçili haberin ayrıntısı, altta günün özeti.

  * Sıralama: önemli, en yeni, son güncellenen. Seçim tarayıcıda saklanır.
  * Süzgeçler (kategori, bölge, zaman, kaynak, durum, arama) adreste durur.
  * Yeni gelişme gelince liste kendiliğinden kaymaz; üstte "N yeni gelişmeyi göster" çıkar.

Ayrıntı paneli `feed_detail.py`, alttaki kutular `feed_side.py`, betik `feed_js.py`.
"""

from __future__ import annotations

import urllib.parse
from datetime import UTC, datetime
from functools import partial
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse

from politikdesk.analysis.taxonomy import CATEGORIES, CATEGORY_MAP, REGION_MAP, REGIONS
from politikdesk.editorial.generator import ANGLES
from politikdesk.ingestion.repository import list_sources
from politikdesk.users import current_user_id, touch_last_seen
from politikdesk.web import repository
from politikdesk.web.feed_detail import (
    breakdown_text,
    category_badge,
    detail_aside,
    detail_body,
    evidence_line,
    is_ready,
    region_badge,
    spread,
    tone_badge,
)
from politikdesk.web.feed_detail import tweet_module as _tweet_module  # noqa: F401
from politikdesk.web.feed_js import FEED_JS
from politikdesk.web.feed_side import side_panels
from politikdesk.web.ui import (
    ACTIVITY_JS,
    action_attrs,
    button,
    esc,
    filtered_empty_state,
    icon,
    keys,
    page,
    page_head,
    search_input,
    segment,
)
from politikdesk.web.ui import format as fmt
from politikdesk.web.ui.components import logo, script_json

router = APIRouter(tags=["web"])

REFRESH_SECONDS = 30
DEFAULT_LIMIT = 40
MAX_LIMIT = 200

FILTERS: tuple[tuple[str, str], ...] = (
    ("all", "Tümü"),
    ("ready", "Yazıma hazır"),
    ("drafts", "Tweeti hazır"),
    ("pending", "Teyit bekliyor"),
    ("review", "Denetimde"),
)

TIME_RANGES: tuple[tuple[str, str], ...] = (
    ("all", "Tüm Zamanlar"),
    ("15m", "Son 15 dakika"),
    ("1h", "Son 1 saat"),
    ("6h", "Son 6 saat"),
    ("24h", "Son 24 saat"),
    ("7d", "Son 7 gün"),
)

SORT_MODES: tuple[tuple[str, str, str, str], ...] = (
    ("important", "Önemli", "shield", "Editoryal önem ve etki sıralaması"),
    ("newest", "En Yeni", "clock", "İlk bildirilen en üstte (Kronolojik Akış)"),
    ("updated", "Son Güncellenen", "zap", "Son değişen en üstte (Tazelik Akışı)"),
)
SORT_MODE_MAP = {key: (label, name, hint) for key, label, name, hint in SORT_MODES}


def _matches(row: dict[str, Any], selected: str) -> bool:
    if selected == "ready":
        return is_ready(row)
    if selected == "drafts":
        return bool(row.get("latest_draft"))
    if selected == "pending":
        return bool(row.get("weak_claim_count")) or not row.get("claim_count")
    if selected == "review":
        return row.get("review_flag") == "needs_review"
    return True


def _card(row: dict[str, Any], *, graph: str = "") -> str:
    """Listedeki tek haber. Satırın tamamı başlık bağlantısıyla tıklanır."""
    category = str(row.get("category") or "ekonomi")
    region = str(row.get("region") or "turkiye")
    proof = evidence_line(row)
    summary = (row.get("summary") or "").strip()
    names = list(row.get("source_names") or [])
    updated = row["last_update_at"]

    flags = []
    if row.get("latest_draft"):
        flags.append('<span class="badge accent sm">Tweet hazır</span>')
    if row.get("review_flag") == "needs_review":
        flags.append('<span class="badge sm">Denetimde</span>')
    outlets = fmt.plural_count(int(row.get("source_count") or 0), "yayın")

    body = f"""<div class="feed-main">
  <div class="feed-meta">{'<span class="badge-new">Yeni</span>' if row.get("is_new") else ""}{category_badge(row)}
    {region_badge(row) if region != "turkiye" else ""}
    <time title="{esc(fmt.precise(updated))}">{esc(fmt.relative(updated))}</time>{"".join(flags)}</div>
  <h2 class="h3"><a class="plain" href="/event/{row["id"]}">{esc(row["title"])}</a></h2>
  <p class="claim-text">{esc(fmt.shorten(summary, 220) if summary else proof)}</p>
</div>
<div class="feed-aside">{tone_badge(row)}
  <span class="logos">{"".join(logo(name) for name in names[:4])}</span>
  <span title="{esc(breakdown_text(row.get("source_breakdown")))}">{esc(outlets)}</span></div>
{f'<div class="feed-graph">{graph}</div>' if graph else ""}"""

    blob = " ".join(
        (
            row["title"],
            summary,
            proof,
            CATEGORY_MAP.get(category, category),
            REGION_MAP.get(region, region),
            *names,
        )
    )
    return (
        f'<div data-event-id="{row["id"]}" data-search="{esc(blob)}">'
        f'<article class="card feed-card" id="event-card-{row["id"]}">{body}</article></div>'
    )


def _facts_line(summary: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    """Başlığın altındaki özet: bugün, son ziyaretten beri gelenler, bekleyen iddialar."""
    now = fmt.local(datetime.now(UTC))
    parts = [f"<span>{esc(fmt.long_day(now))}</span>"]
    total = summary.get("total", 0) if summary.get("available") else None
    if total:
        important = summary.get("important", 0)
        tail = f", <b>{fmt.number(important)}</b> tanesi önemli" if important else ""
        top = summary.get("top_title")
        hint = f' title="En önemlisi: {esc(top)}"' if top else ""
        parts.append(f"<span{hint}>Sen yokken <b>{fmt.number(total)}</b> yeni olay eklendi{tail}</span>")
    elif total == 0:
        parts.append("<span>Son ziyaretinden bu yana yeni olay yok</span>")
    weak = sum(int(row.get("weak_claim_count") or 0) for row in rows)
    if weak:
        parts.append(f'<a href="/feed?f=pending"><b>{fmt.number(weak)}</b> iddia teyit bekliyor</a>')
    parts.append(
        '<span id="pd-refreshed" aria-live="polite">'
        "</span>"
    )
    return f'<div class="feed-facts">{"".join(parts)}</div>'


def _cards_html(
    rows: list[dict[str, Any]], selected_filter: str, *, narrowed: bool = False
) -> str:
    """Liste ya da neden boş olduğu."""
    if not rows and narrowed:
        # Süzgeç boşluğu "hiç olay yok" değildir; kullanıcıyı terminale göndermez.
        return filtered_empty_state(
            "Seçtiğin kategori, bölge, zaman, kaynak ya da aramaya uyan olay yok.", "/feed"
        )
    if not rows:
        from politikdesk.web.ui import empty_state

        return empty_state(
            "Henüz aktif döngüde olay yok",
            "Boru hattı her 5 dakikada bir otomatik toplar. İlk turu başlatmak "
            "için terminalde `pd ingest` yaz; ardından `pd cluster` ile "
            "haberler doğrulanmış olaya dönüşür.",
            action=button("Boru hattını gör", href="/admin/", variant="primary"),
        )

    visible = [row for row in rows if _matches(row, selected_filter)]
    if not visible:
        label = dict(FILTERS).get(selected_filter, selected_filter)
        return filtered_empty_state(
            f"“{label}” filtresi {fmt.plural_count(len(rows), 'olayın')} hiçbiriyle "
            f"eşleşmedi. Gündem dolu, bu filtre şu an boş.",
            "/feed",
        )
    lead = spread(repository.event_moments(int(visible[0]["id"])))
    return _card(visible[0], graph=lead) + "".join(_card(row) for row in visible[1:])


_SHORTCUTS_MODAL = f"""
<div id="shortcuts-modal" class="shortcuts-backdrop"{action_attrs("shortcuts-backdrop")}>
  <div class="shortcuts-modal" role="dialog" aria-modal="true" aria-labelledby="shortcuts-title">
    <div class="card-head">
      <h2 class="h3" id="shortcuts-title">Klavye kısayolları</h2>
      <div class="actions"><button class="btn sm ghost icon" type="button" title="Kapat" aria-label="Kapat"
              {action_attrs("toggle-shortcuts")}>{icon("close", 16)}</button></div>
    </div>
    {keys.help_rows("/feed")}
  </div>
</div>
"""


def _is_narrowed(cat: str, reg: str, time_range: str, source: int | None, q: str | None) -> bool:
    return bool(source or (q and q.strip())) or (cat, reg, time_range) != ("all", "all", "all")


def _build_feed_url(
    *,
    sort: str = "important",
    f: str = "all",
    category: str = "all",
    region: str = "all",
    range_: str = "all",
    source: int | None = None,
    q: str | None = None,
    limit: int = DEFAULT_LIMIT,
    keep_default_sort: bool = False,
) -> str:
    params: list[str] = []
    if sort and (sort != "important" or keep_default_sort):
        params.append(f"sort={sort}")
    if f and f != "all":
        params.append(f"f={f}")
    if category and category != "all":
        params.append(f"category={category}")
    if region and region != "all":
        params.append(f"region={region}")
    if range_ and range_ != "all":
        params.append(f"range={range_}")
    if source:
        params.append(f"source={source}")
    if q and q.strip():
        params.append(f"q={urllib.parse.quote(q.strip())}")
    if limit != DEFAULT_LIMIT:
        params.append(f"limit={limit}")
    return "/feed" + ("?" + "&".join(params) if params else "")


def _active_filters_tray(
    selected_sort: str,
    selected_f: str,
    selected_cat: str,
    selected_reg: str,
    selected_range: str,
    source: int | None,
    sources_list: list[Any],
    q: str | None,
    limit: int = DEFAULT_LIMIT,
) -> str:
    """Etkin süzgeçler; her biri tek başına kaldırılabilir."""
    link = partial(
        _build_feed_url,
        sort=selected_sort,
        f=selected_f,
        category=selected_cat,
        region=selected_reg,
        range_=selected_range,
        source=source,
        q=q,
        limit=limit,
    )
    active: list[tuple[str, str, str]] = []
    if selected_cat != "all":
        active.append(("Kategori", CATEGORY_MAP.get(selected_cat, selected_cat), link(category="all")))
    if selected_reg != "all":
        active.append(("Bölge", REGION_MAP.get(selected_reg, selected_reg), link(region="all")))
    if selected_range != "all":
        label = dict(TIME_RANGES).get(selected_range, selected_range)
        active.append(("Zaman", label, link(range_="all")))
    if source is not None:
        found = next((s for s in sources_list if s.id == source), None)
        active.append(("Kaynak", found.name if found else f"Kaynak #{source}", link(source=None)))
    if q and q.strip():
        active.append(("Arama", f'"{q.strip()}"', link(q=None)))
    if selected_f != "all":
        active.append(("Durum", dict(FILTERS).get(selected_f, selected_f), link(f="all")))
    if not active:
        return ""

    pills = "".join(
        f'<span class="feed-active-pill"><span>{name}: <b>{esc(value)}</b></span>'
        f'<a class="feed-active-pill-remove" href="{esc(url)}" title="{name} filtresini kaldır" '
        f'aria-label="{name} filtresini kaldır">{icon("close", 14)}</a></span>'
        for name, value, url in active
    )
    clear_url = _build_feed_url(sort=selected_sort, limit=limit)
    return f"""<div class="feed-active-tray" role="group" aria-label="Etkin filtreler">
  {pills}<a href="{esc(clear_url)}" title="Tüm filtreleri sıfırla">Filtreleri Temizle</a>
</div>"""


def _discovery_bar(
    selected_sort: str,
    selected_f: str,
    selected_cat: str,
    selected_reg: str,
    selected_range: str,
    source: int | None,
    q: str | None,
    limit: int = DEFAULT_LIMIT,
) -> str:
    """Kategori ve bölge çipleri."""
    link = partial(
        _build_feed_url,
        sort=selected_sort,
        f=selected_f,
        category=selected_cat,
        region=selected_reg,
        range_=selected_range,
        source=source,
        q=q,
        limit=limit,
    )

    def chip_url(arg: str, key: str) -> str:
        changed: dict[str, Any] = {arg: key}
        return link(**changed)

    def group(name: str, arg: str, options: tuple[tuple[str, str], ...], selected: str) -> str:
        chips = "".join(
            f'<a class="feed-chip{" active" if key == selected else ""}" href="{esc(chip_url(arg, key))}"'
            f'{" aria-current=\"true\"" if key == selected else ""}>{esc(label)}</a>'
            for key, label in options
        )
        return (
            f'<div class="feed-discovery-section"><span class="feed-discovery-label">{name}</span>'
            f'<div class="feed-chip-group" role="group" aria-label="{name}">{chips}</div></div>'
        )

    return (
        '<div class="feed-discovery-bar">'
        + group("Kategori", "category", CATEGORIES, selected_cat)
        + group("Bölge", "region", REGIONS, selected_reg)
        + "</div>"
    )


@router.get("/", response_class=HTMLResponse)
@router.get("/feed", response_class=HTMLResponse)
@router.get("/gundem", response_class=HTMLResponse)
def feed_page(
    request: Request,
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    f: str = Query(default="all"),
    sort: str = Query(default="important"),
    category: str = Query(default="all"),
    region: str = Query(default="all"),
    range: str = Query(default="all"),
    source: int | None = Query(default=None),
    q: str | None = Query(default=None),
) -> str:
    from politikdesk.web.war_room import indicator_strip

    server_now = datetime.now(UTC).isoformat()
    selected_f = f if f in dict(FILTERS) else "all"
    selected_sort = sort if sort in SORT_MODE_MAP else "important"
    selected_cat = category if category in dict(CATEGORIES) else "all"
    selected_reg = region if region in dict(REGIONS) else "all"
    selected_range = range if range in dict(TIME_RANGES) else "all"

    user_id = current_user_id()
    previous_visit = touch_last_seen(user_id)
    summary = repository.since_last_visit(user_id, previous_visit)
    rows = repository.feed(
        user_id,
        limit=limit,
        sort=selected_sort,
        category=selected_cat,
        region=selected_reg,
        time_range=selected_range,
        source_id=source,
        query=q,
    )
    sources_list = list_sources(only_active=True)

    link = partial(
        _build_feed_url,
        sort=selected_sort,
        f=selected_f,
        category=selected_cat,
        region=selected_reg,
        range_=selected_range,
        source=source,
        q=q,
        limit=limit,
    )
    counts = {key: sum(1 for row in rows if _matches(row, key)) for key, _ in FILTERS}
    tabs = segment(
        tuple(
            (f"{label} {fmt.number(counts[key])}", link(f=key), key == selected_f)
            for key, label in FILTERS
        )
    )
    sort_links = "".join(
        f'<a class="feed-sort-btn" href="{esc(link(sort=key, keep_default_sort=True))}" title="{esc(hint)}"'
        f'{" aria-current=\"true\"" if key == selected_sort else ""}{action_attrs("save-sort-pref", key)}>'
        f"{esc(label)}</a>"
        for key, label, _icon, hint in SORT_MODES
    )
    time_options = "".join(
        f'<option value="{key}"{" selected" if key == selected_range else ""}>{esc(label)}</option>'
        for key, label in TIME_RANGES
    )
    source_options = '<option value="">Tüm Kaynaklar</option>' + "".join(
        f'<option value="{s.id}"{" selected" if source == s.id else ""}>{esc(s.name)}</option>'
        for s in sources_list
    )
    chosen: dict[str, Any] = {
        "selected_sort": selected_sort,
        "selected_f": selected_f,
        "selected_cat": selected_cat,
        "selected_reg": selected_reg,
        "selected_range": selected_range,
        "source": source,
        "q": q,
        "limit": limit,
    }
    actions = (
        f'<button class="btn sm ghost" type="button" id="view-toggle" aria-pressed="false"'
        f'{action_attrs("toggle-view")}>{icon("grid", 16)}<span id="view-mode-label">Kompakt</span></button>'
        f'<button class="btn sm ghost" type="button" title="Klavye kısayolları (?)"'
        f"{action_attrs('toggle-shortcuts')}>{icon('info', 16)}<span>Kısayollar</span></button>"
        + button("Yenile", icon_name="refresh", action="refresh", small=True)
    )

    more_html = ""
    if len(rows) >= limit and limit < MAX_LIMIT:
        more_html = (
            '<div class="feed-more">'
            f'<p class="subtle">Sayılar ve filtreler ilk {limit} olayı kapsar.</p>'
            f"{button('Daha fazla göster', href=link(limit=min(limit + DEFAULT_LIMIT, MAX_LIMIT)))}</div>"
        )

    narrowed = _is_narrowed(selected_cat, selected_reg, selected_range, source, q)
    visible = [row for row in rows if _matches(row, selected_f)]
    first_detail = ""
    if visible:
        data = repository.event_page(int(visible[0]["id"]), user_id)
        first_detail = detail_body(visible[0], data) if data else ""

    body = f"""{page_head("Gündem", actions=actions)}
{_facts_line(summary, rows)}
<div class="feed-layout">
  <div class="feed-wide">{indicator_strip(compact=True)}</div>
  <div class="stack">
    <div class="feed-toolbar">
      <div class="feed-toolbar-row">{tabs}
        <button class="btn sm ghost" type="button" id="feed-filter-toggle" aria-expanded="false"
                aria-controls="feed-filters"{action_attrs("toggle-filters")}>{icon("filter", 16)}<span>Filtreler</span></button>
      </div>
      <div class="feed-toolbar-row">
        <div class="feed-sort-group" role="group" aria-label="Sıralama">{sort_links}</div>
        <span class="feed-mode-tagline">{esc(SORT_MODE_MAP[selected_sort][2])}</span>
      </div>
      <div class="feed-filters" id="feed-filters" hidden>
        {_discovery_bar(**chosen)}
        <div class="feed-filter-line"><span class="feed-discovery-label">Diğer</span>
          <div class="feed-filter-bar">
            <select id="filter-range" class="feed-select" aria-label="Zaman aralığı"{action_attrs("apply-filters", event="change")}>{time_options}</select>
            <select id="filter-source" class="feed-select" aria-label="Haber kaynağı"{action_attrs("apply-filters", event="change")}>{source_options}</select>
          </div></div>
      </div>
    </div>
    {_active_filters_tray(**chosen, sources_list=sources_list)}
    <button id="feed-new-banner" class="feed-new-banner" type="button"{action_attrs("load-new-items")}>
      <span id="feed-new-banner-text">Yeni gelişmeleri göster</span></button>
    <div id="cards">{_cards_html(rows, selected_f, narrowed=narrowed)}</div>
    <div id="feed-search-empty" class="empty" style="display:none">
      <p>Ekrandaki haberlerde bu arama geçmiyor. Bütün kayıtlarda aramak için Enter'a bas.</p></div>
    {more_html}
  </div>
  {side_panels()}
</div>
{_SHORTCUTS_MODAL}"""

    config = {
        "limit": limit,
        "filter": selected_f,
        "sort": selected_sort,
        "category": selected_cat,
        "region": selected_reg,
        "range": selected_range,
        "source": source,
        "query": (q or "").strip(),
        # "Yeni" sayımı sayfanın üretildiği andan başlar.
        "since": server_now,
        "angles": {key: value[0] for key, value in ANGLES.items()},
        "refreshMs": REFRESH_SECONDS * 1000,
    }
    return page(
        "Gündem",
        body,
        active="/feed",
        search=search_input(
            "feed-search", "Haber, kişi, kurum ya da konu ara", value=q or "", action="search-feed"
        ),
        detail=detail_aside(first_detail),
        extra_js=f"{ACTIVITY_JS}\nwindow.PD_FEED = {script_json(config)};\n{FEED_JS}",
    )


@router.get("/feed/detail/{event_id}", response_class=HTMLResponse)
def feed_detail(event_id: int) -> HTMLResponse:
    """Sağdaki panelin içi: gündemde seçilen haber."""
    user_id = current_user_id()
    rows = repository.feed(user_id, limit=1, event_id=event_id)
    data = repository.event_page(event_id, user_id) if rows else None
    if not rows or data is None:
        raise HTTPException(status_code=404, detail="Olay bulunamadı.")
    return HTMLResponse(detail_body(rows[0], data))


@router.get("/api/feed/stream")
async def feed_stream_endpoint(request: Request) -> StreamingResponse:
    """Canlı haber ve iddia güncellemeleri için Server-Sent Events (SSE) akışı."""
    from politikdesk.events_stream import sse_event_stream

    return StreamingResponse(
        sse_event_stream(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/feed/cards", response_class=HTMLResponse)
def feed_cards(
    limit: int = Query(default=40, ge=1, le=200),
    f: str = Query(default="all"),
    sort: str = Query(default="important"),
    category: str = Query(default="all"),
    region: str = Query(default="all"),
    range: str = Query(default="all"),
    source: int | None = Query(default=None),
    q: str | None = Query(default=None),
) -> HTMLResponse:
    """Sessiz yenilemenin çektiği parça."""
    selected = f if f in dict(FILTERS) else "all"
    category = category if category in dict(CATEGORIES) else "all"
    region = region if region in dict(REGIONS) else "all"
    range = range if range in dict(TIME_RANGES) else "all"
    now = datetime.now(UTC).isoformat()
    rows = repository.feed(
        current_user_id(),
        limit=limit,
        sort=sort if sort in SORT_MODE_MAP else "important",
        category=category,
        region=region,
        time_range=range,
        source_id=source,
        query=q,
    )
    html = _cards_html(rows, selected, narrowed=_is_narrowed(category, region, range, source, q))
    return HTMLResponse(html, headers={"X-PD-Now": now})
