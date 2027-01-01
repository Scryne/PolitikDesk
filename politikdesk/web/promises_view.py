"""Vaat Takibi (Promise Tracker) Ekranı (Spec v3.4 §7.3, §14.1).

Siyasi aktörlerin, liderlerin ve hükümet sözcülerinin verdikleri
vaatleri, kanunlaşma / gerçekleşme durumlarını ve resmi kaynak
teyitlerini tablo/kart görünümünde listeler.
"""

from __future__ import annotations

import urllib.parse
from typing import Any

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from politikdesk.political_memory import service as mem_service
from politikdesk.political_memory.accountability import LEGAL_DISCLAIMER
from politikdesk.users import current_user_id, touch_last_seen
from politikdesk.web.ui import (
    ACTIVITY_JS,
    action_attrs,
    cell,
    esc,
    icon,
    kpi,
    notice,
    page,
    page_head,
    search_input,
)
from politikdesk.web.ui import format as fmt

router = APIRouter(tags=["web"])


# Vaadin ekrandaki dört hâli. Kesin hüküm yalnız ilişki `verified` ise verilir;
# skorla kurulmuş eşleşme "olabilir"dir (bulgu 50).
_OUTCOMES = {
    "fulfils": ("strong", "check", "Gerçekleşti"),
    "contradicts": ("contra", "close", "Gerçekleşmedi ya da çelişti"),
    "possible": ("partial", "clock", "Olası eşleşme"),
    "pending": ("neutral", "clock", "Takipte"),
}


def _outcome_key(promise: dict[str, Any]) -> str:
    relation = promise.get("outcome_relation")
    if relation not in ("fulfils", "fails", "contradicts"):
        return "pending"
    if promise.get("relation_status") != "verified":
        return "possible"
    return "fulfils" if relation == "fulfils" else "contradicts"


def outcome_mark(promise: dict[str, Any]) -> str:
    """Sözün durumu: simge ve metin."""
    tone, icon_name, label = _OUTCOMES[_outcome_key(promise)]
    return f'<span class="badge {tone}">{icon(icon_name, 14)}{esc(label)}</span>'


def _outcome_badge(promise: dict[str, Any]) -> str:
    key = _outcome_key(promise)
    badge = outcome_mark(promise)
    if key != "possible":
        return badge
    direction = (
        "karşılanmış olabilir"
        if promise.get("outcome_relation") == "fulfils"
        else "karşılanmamış olabilir"
    )
    return badge + f'<div class="cell-sub">{direction}, doğrulanmadı</div>'


_PROMISES_JS = """
(function(){
  var currentFilter = 'all';
  var currentQuery = '';

  function applyFilters() {
    var rows = document.querySelectorAll('#promises-table-body tr[data-outcome]');
    var visible = 0;
    var q = window.pdFold(currentQuery);

    rows.forEach(function(r) {
      var outcome = r.dataset.outcome;
      var text = window.pdFold(r.dataset.search);
      var matchesOutcome = currentFilter === 'all' || currentFilter === outcome;
      var matchesText = !q || text.indexOf(q) !== -1;

      if (matchesOutcome && matchesText) {
        r.style.display = '';
        visible++;
      } else {
        r.style.display = 'none';
      }
    });

    var emptyEl = document.getElementById('promises-filter-empty');
    if (emptyEl) {
      emptyEl.style.display = (visible === 0 && rows.length > 0) ? '' : 'none';
    }
  }

  window.pdFilterPromises = function(filterKey, btn) {
    currentFilter = filterKey;
    document.querySelectorAll('#promises-tabs button').forEach(function(b) {
      b.removeAttribute('aria-current');
    });
    if (btn) btn.setAttribute('aria-current', 'true');
    applyFilters();
  };

  // Dagitici `input` olayinda (oge, olay) gecer; arama metni ogeden okunur.
  window.pdSearchPromises = function(el) {
    currentQuery = el.value;
    applyFilters();
  };

  window.pdAction('filter-promises', window.pdFilterPromises);
  window.pdAction('search-promises', window.pdSearchPromises);
})();
"""


def _empty_row(colspan: int) -> str:
    """Kayıt yokken başlık satırı tek başına kalmasın: neden boş ve ne zaman dolacağı yazılır."""
    return (
        f'<tr><td colspan="{colspan}" class="subtle" '
        'style="padding:var(--space-8) var(--space-4);text-align:center">'
        "Henüz takip edilen vaat yok. Siyasi hafıza adımı bir aktörün taahhüdünü "
        "kanun, karar ya da oylamayla eşleştirdiğinde burada listelenir."
        "</td></tr>"
    )


@router.get("/promises", response_class=HTMLResponse)
@router.get("/vaatler", response_class=HTMLResponse)
def promises_page() -> HTMLResponse:
    """Vaat Takibi ana ekranı."""
    user_id = current_user_id()
    touch_last_seen(user_id)
    promises = mem_service.get_promise_tracker()


    total_count = len(promises)
    outcomes = [_outcome_key(p) for p in promises]
    fulfilled_count = outcomes.count("fulfils")
    contra_count = outcomes.count("contradicts")
    possible_count = outcomes.count("possible")
    pending_count = outcomes.count("pending")

    kpis_html = f"""
    <div class="kpis" style="margin-bottom:var(--space-6)">
      {kpi("Takipte", fmt.number(pending_count), unit="vaat", icon_name="clock", delta_note=f"son {fmt.number(total_count)} vaat içinde")}
      {kpi("Gerçekleşen", fmt.number(fulfilled_count), unit="vaat", icon_name="check", delta_note="resmî atıfla doğrulandı")}
      {kpi("Gerçekleşmeyen", fmt.number(contra_count), unit="vaat", icon_name="warning", delta_note="resmî atıfla doğrulandı")}
      {kpi("Olası eşleşme", fmt.number(possible_count), unit="vaat", icon_name="link", delta_note="skorla kuruldu, doğrulanmadı")}
    </div>
    """

    disclaimer_html = notice(
        f"<p><b>Çekince:</b> {esc(LEGAL_DISCLAIMER)}</p>"
    )



    rows_html = []
    for p in promises:
        outcome = _outcome_key(p)
        badge = _outcome_badge(p)
        reported_date = esc(fmt.full_date(p.get("first_reported_at")))
        speaker_known = p.get("speaker")
        speaker_raw = speaker_known or "Belirtilmedi"
        speaker_esc = esc(speaker_raw)
        speaker_encoded = urllib.parse.quote(speaker_raw)
        # Konuşanı bilinmeyen vaatte profil bağlantısı "/memory/Belirtilmedi"
        # adında var olmayan bir aktöre gidiyordu.
        profile_link = (
            f'<a href="/memory/{speaker_encoded}" class="subtle" style="font-size:var(--text-xs);display:inline-flex;align-items:center;gap:4px;margin-top:4px">'
            f'{icon("clock", 12)}Hafıza profili &rarr;</a>'
            if speaker_known
            else '<div class="subtle" style="font-size:var(--text-xs);margin-top:4px">konuşan cümlede açık değil</div>'
        )
        title_esc = esc(p.get("event_title") or "Olay")
        claim_esc = esc(p.get("claim_text") or "")
        event_id = p.get("event_id")

        search_blob = f"{speaker_raw} {p.get('event_title', '')} {p.get('claim_text', '')}"

        rows_html.append(
            f'<tr data-outcome="{esc(outcome)}" data-search="{esc(search_blob)}">'
            + cell(
                f'<div style="font-weight:var(--weight-medium)">{speaker_esc}</div>'
                + profile_link,
                label="Aktör",
            )
            + cell(
                f'<a class="plain" href="/event/{event_id}" style="font-weight:var(--weight-medium)">{title_esc}</a>'
                f'<div class="claim-text" style="font-size:var(--text-xs);color:var(--color-fg-muted);margin-top:6px;font-style:italic">'
                f'“{claim_esc}”</div>',
                label="Vaat / Taahhüt",
            )
            + cell(badge, label="Durum")
            + cell(f'<span class="subtle num">{reported_date}</span>', label="Tarih")
            + cell(
                f'<a class="btn sm ghost" href="/event/{event_id}">{icon("arrow-right", 14)}Olay</a>',
                label="İşlem",
            )
            + "</tr>"
        )

    filter_tabs_html = f"""
    <div class="row tight" style="align-items:center">
      <span class="subtle" style="font-size:var(--text-xs);display:flex;align-items:center;gap:4px">
        {icon("filter", 12)}Filtrele:
      </span>
      <div id="promises-tabs" class="segment">
        <button type="button" aria-current="true"{action_attrs("filter-promises", "all")}>Tümü ({total_count})</button>
        <button type="button"{action_attrs("filter-promises", "fulfils")}>Gerçekleşen ({fulfilled_count})</button>
        <button type="button"{action_attrs("filter-promises", "contradicts")}>Gerçekleşmeyen ({contra_count})</button>
        <button type="button"{action_attrs("filter-promises", "possible")}>Olası ({possible_count})</button>
        <button type="button"{action_attrs("filter-promises", "pending")}>Takipte ({pending_count})</button>
      </div>
    </div>
    """

    headers = (
        ("Aktör", ""),
        ("Vaat ve olay", ""),
        ("Durum", ""),
        ("İlk kayıt", ""),
        ("İşlem", ""),
    )

    body = f"""
    {page_head(
        "Vaat takibi",
        lede="Kim ne söz verdi, sonra ne oldu? Her vaat, kayda geçtiği olaya ve varsa onu karşılayan karara bağlanır.",
        actions=search_input("promise-search", "Aktör veya vaat ara…", action="search-promises"),
    )}

    {kpis_html}
    <div style="margin-bottom:var(--space-4)">{disclaimer_html}</div>

    <div class="card flush">
      <div style="padding:var(--space-3) var(--space-4);border-bottom:1px solid var(--color-border);display:flex;align-items:center;gap:var(--space-3);flex-wrap:wrap">
        {filter_tabs_html}
      </div>
      <div class="table-wrap">
        <table class="table-cards">
          <thead>
            <tr>{''.join(f'<th class="{cls}">{esc(h)}</th>' for h, cls in headers)}</tr>
          </thead>
          <tbody id="promises-table-body">
            {''.join(rows_html) or _empty_row(len(headers))}
          </tbody>
        </table>
      </div>
      <div id="promises-filter-empty" style="display:none;padding:var(--space-8);text-align:center">
        <p class="subtle">Arama kriterlerine uygun vaat kaydı bulunamadı.</p>
      </div>
    </div>
    """

    combined_js = ACTIVITY_JS + "\n" + _PROMISES_JS
    return HTMLResponse(
        page(
            "Vaat Takibi",
            body,
            active="/promises",
            crumbs=(("Hafıza", None), ("Vaat takibi", None)),
            extra_js=combined_js,
        )
    )
