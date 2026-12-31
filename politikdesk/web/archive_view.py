"""Editoryal Yayın ve Kanıt Arşivi Ekranı (Spec v3.4 §14.4).

PolitikDesk üzerinden üretilip kabul edilen
tüm içeriklerin dayandığı kanıt bağlarını (`cited_claim_ids`),
model sürümlerini ve denetim kütüğünü gösterir.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from politikdesk.editorial.archive import list_archived_publications
from politikdesk.users import current_user_id, touch_last_seen
from politikdesk.web.ui import (
    ACTIVITY_JS,
    action_attrs,
    button,
    card,
    empty_state,
    esc,
    icon,
    kpi,
    page,
    page_head,
    ruled,
    search_input,
)
from politikdesk.web.ui import format as fmt

router = APIRouter(tags=["web"])

_ARCHIVE_JS = """
(function(){
  var currentAngle = 'all';
  var currentQuery = '';

  function applyFilters() {
    var cards = document.querySelectorAll('#archive-list [data-angle]');
    var visible = 0;
    var q = window.pdFold(currentQuery);

    cards.forEach(function(c) {
      var angle = c.dataset.angle;
      var text = window.pdFold(c.dataset.search);
      var matchesAngle = (currentAngle === 'all') || (currentAngle === angle);
      var matchesText = !q || text.indexOf(q) !== -1;

      if (matchesAngle && matchesText) {
        c.style.display = '';
        visible++;
      } else {
        c.style.display = 'none';
      }
    });

    var emptyEl = document.getElementById('archive-filter-empty');
    if (emptyEl) {
      emptyEl.style.display = (visible === 0 && cards.length > 0) ? '' : 'none';
    }
  }

  window.pdFilterArchive = function(angleKey, btn) {
    currentAngle = angleKey;
    document.querySelectorAll('#archive-tabs button').forEach(function(b) {
      b.removeAttribute('aria-current');
    });
    if (btn) btn.setAttribute('aria-current', 'true');
    applyFilters();
  };

  // Dağıtıcı `input` olayında (öğe, olay) geçer; arama metni öğeden okunur.
  window.pdSearchArchive = function(el) {
    currentQuery = el.value;
    applyFilters();
  };

  window.pdAction('filter-archive', window.pdFilterArchive);
  window.pdAction('search-archive', window.pdSearchArchive);
})();
"""


_ACTION_LABELS = {
    "accepted": "kabul edildi",
    "edited": "düzenlenerek kabul edildi",
    "published": "yayınlandı",
}


def _angle_label(angle: str) -> str:
    """Taslak açısının arayüz adı (`editorial.generator.ANGLES`)."""
    from politikdesk.editorial.generator import ANGLES

    return ANGLES[angle][0] if angle in ANGLES else angle


@router.get("/archive", response_class=HTMLResponse)
@router.get("/arsiv", response_class=HTMLResponse)
def archive_page() -> HTMLResponse:
    """Yayın Arşivi ana ekranı."""
    user_id = current_user_id()
    touch_last_seen(user_id)
    records = list_archived_publications(limit=100)


    total_records = len(records)
    edited_count = sum(1 for r in records if r.get("user_action") == "edited")
    grounded_count = sum(1 for r in records if r.get("is_grounded"))
    # Hiç metin yokken oran ÖLÇÜLEMEZ: %100 göstermek olmayan bir başarıyı iddia ederdi.
    # Bu depodaki ilke: ölçülemeyen değer sıfır ya da tam değil, boştur (—).
    grounded_label = (
        f"%{round(grounded_count / total_records * 100)}" if total_records > 0 else "—"
    )
    avg_claims = (
        round(sum(len(r.get("cited_claim_ids") or []) for r in records) / total_records, 1)
        if total_records > 0
        else None
    )

    kpis_html = f"""
    <div class="kpis" style="margin-bottom:var(--space-6)">
      {kpi("Kabul edilen metin", fmt.number(total_records), unit="metin", icon_name="archive")}
      {kpi("Kanıta bağlı metin", grounded_label, unit="oran", icon_name="check")}
      {kpi("Ortalama dayanak", fmt.EMPTY if avg_claims is None else fmt.number(avg_claims, 1), unit="iddia / metin", icon_name="shield")}
      {kpi("Düzenlenerek kabul", fmt.number(edited_count), unit="metin", icon_name="edit")}
    </div>
    """



    cards_html = []
    angles_present: set[str] = set()

    for r in records:
        angle_raw = (r.get("angle") or "inform").lower()
        angles_present.add(angle_raw)
        is_grounded = bool(r.get("is_grounded"))
        tone = "strong" if is_grounded else "contra"

        grounded_badge = (
            f'<span class="badge strong">{icon("check", 12)}Kanıta bağlı</span>'
            if is_grounded
            else f'<span class="badge contra">{icon("close", 12)}Kanıt uyarısı</span>'
        )

        # Ham ISO zaman damgası ve İngilizce enum'lar basılıyordu; "Kayıt No"
        # olmayan `id` alanını okuyup "#None" yazıyordu (2026-11-13 denetimi).
        created_raw = r.get("created_at")
        created_str = esc(fmt.date_time(created_raw)) if created_raw else "Tarihsiz"
        title_esc = esc(r.get("event_title") or "Olay")
        body_text = r.get("body") or ""
        body_esc = esc(body_text)
        action_raw = str(r.get("user_action") or "")
        action_esc = esc(_ACTION_LABELS.get(action_raw, action_raw or "üretildi"))
        cited_len = len(r.get("cited_claim_ids") or [])
        event_id = r.get("event_id")


        # Kaçış tek yerde, öznitelik yazılırken yapılır.
        search_blob = (
            f"{r.get('event_title') or ''} {body_text} {_angle_label(angle_raw)} "
            f"{_ACTION_LABELS.get(action_raw, action_raw)}"
        )

        card_body = f"""
        <div class="card" style="padding:var(--space-4)">
          <div class="row" style="justify-content:space-between;align-items:center;margin-bottom:var(--space-3)">
            <div class="row tight">
              <span class="badge neutral" style="font-weight:var(--weight-semibold)">Açı: {esc(_angle_label(angle_raw))}</span>
              <span class="num subtle" style="font-size:var(--text-xs)">{created_str}</span>
              {grounded_badge}
            </div>
            <div class="row tight">
              <button class="btn sm ghost" type="button"{action_attrs("copy", body_text, "Metin")}>
                {icon("copy", 13)}<span>Kopyala</span>
              </button>
              <a class="btn sm ghost" href="/event/{event_id}">
                {icon("arrow-right", 13)}<span>Olay</span>
              </a>
            </div>
          </div>

          <h2 class="h3" style="margin:0 0 var(--space-3);font-size:var(--text-lg)">
            <a class="plain" href="/event/{event_id}">{title_esc}</a>
          </h2>

          <div style="background:var(--color-surface-sunken);border:1px solid var(--color-border);padding:var(--space-3) var(--space-4);border-radius:var(--radius-md);margin-bottom:var(--space-3);font-family:var(--font-body);font-size:var(--text-sm);line-height:1.6;white-space:pre-wrap">{body_esc}</div>

          <div class="row" style="font-size:var(--text-xs);color:var(--color-fg-subtle)">
            <span>Kanıt Dayanağı: <b>{cited_len} iddia</b></span>
            <span>· Editoryal karar: <b>{action_esc}</b></span>
            <span>· Taslak <a class="num" href="/draft/{int(r.get("draft_id") or 0)}">#{esc(str(r.get("draft_id") or fmt.EMPTY))}</a></span>
          </div>
        </div>
        """

        cards_html.append(
            f'<div data-angle="{esc(angle_raw)}" data-search="{esc(search_blob)}">'
            + ruled(tone, card_body)
            + "</div>"
        )

    # PolitikDesk X'e göndermez; "yayınlandı" bilgisini yalnız kullanıcı bilir.
    empty_html = card(
        empty_state(
            "Arşiv henüz boş",
            "Bir taslağı kabul ettiğinde ya da düzenleyip kaydettiğinde metin, dayandığı "
            "iddialarla birlikte buraya düşer.",
            action=button("Gündemden bir olay seç", href="/feed", variant="primary"),
            icon_name="archive",
        )
    )

    tabs_items = [('Tümü', 'all')] + [(_angle_label(a), a) for a in sorted(angles_present)]
    filter_tabs_html = '<div id="archive-tabs" class="segment">' + "".join(
        f'<button type="button"{" aria-current=\"true\"" if key == "all" else ""}'
        f"{action_attrs('filter-archive', key)}>{esc(lbl)}</button>"
        for lbl, key in tabs_items
    ) + "</div>"

    body = f"""
    {page_head(
        "Editoryal Yayın ve Kanıt Arşivi",
        lede="Kabul ettiğin her metin: ne zaman, hangi açıyla ve hangi iddialara dayanarak yazıldı.",
        actions=search_input("archive-search", "Arşivde veya metinde ara…", action="search-archive"),
    )}

    {kpis_html}

    <div style="margin-bottom:var(--space-4)"{"" if records else " hidden"}>
      {filter_tabs_html}
    </div>

    <div id="archive-list" class="stack" style="gap:var(--space-4)">
      {''.join(cards_html) or empty_html}
    </div>
    <div id="archive-filter-empty" style="display:none;padding:var(--space-12);text-align:center">
      <p class="subtle">Arama ve filtre kriterinize uyan arşiv kaydı bulunamadı.</p>
    </div>
    """

    combined_js = ACTIVITY_JS + "\n" + _ARCHIVE_JS
    return HTMLResponse(
        page(
            "Yayın Arşivi",
            body,
            active="/archive",
            crumbs=(("Çalışma masası", None), ("Yayın Arşivi", None)),
            extra_js=combined_js,
        )
    )

