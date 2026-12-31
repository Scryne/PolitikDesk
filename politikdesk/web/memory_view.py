"""Siyasi Aktör Hafıza ve Kronoloji Ekranı (Spec v3.4 §7.3 · B-15).

Belirli bir siyasi aktörün (bakan, milletvekili, parti sözcüsü vb.)
geçmiş beyanları, vaatleri ve bu beyanlara bağlı ilişki ağını sunar.
"""

from __future__ import annotations

import urllib.parse
from typing import Any

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from politikdesk.political_memory import service as mem_service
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
    notice,
    page,
    page_head,
    ruled,
    search_input,
    status_badge,
)
from politikdesk.web.ui import format as fmt
from politikdesk.web.ui.components import relation_label

router = APIRouter(tags=["web"])

_DIRECTORY_JS = """
(function(){
  // Dagitici `input` olayinda (oge, olay) gecer; arama metni ogeden okunur.
  window.pdSearchActors = function(el) {
    var q = window.pdFold(el.value);
    var cards = document.querySelectorAll('#actor-grid [data-actor-name]');
    var visible = 0;
    cards.forEach(function(c) {
      var name = window.pdFold(c.dataset.actorName);
      var type = window.pdFold(c.dataset.actorType);
      if (!q || name.indexOf(q) !== -1 || type.indexOf(q) !== -1) {
        c.style.display = '';
        visible++;
      } else {
        c.style.display = 'none';
      }
    });
    var emptyEl = document.getElementById('actor-search-empty');
    if (emptyEl) {
      emptyEl.style.display = (visible === 0 && cards.length > 0) ? '' : 'none';
    }
  };

  window.pdAction('search-actors', window.pdSearchActors);
})();
"""

_ACTOR_TIMELINE_JS = """
(function(){
  var currentFilter = 'all';

  window.pdFilterTimeline = function(kind, btn) {
    currentFilter = kind;
    document.querySelectorAll('#timeline-tabs button').forEach(function(b) {
      b.removeAttribute('aria-current');
    });
    if (btn) btn.setAttribute('aria-current', 'true');

    var items = document.querySelectorAll('#timeline-items [data-claim-type]');
    var visible = 0;
    items.forEach(function(it) {
      var type = it.dataset.claimType;
      var rel = it.dataset.rel;
      var match = (currentFilter === 'all') ||
        (currentFilter === 'promise' && type === 'promise') ||
        (currentFilter === 'attribution' && type !== 'promise') ||
        (currentFilter === 'contra' && (rel === 'contradicts' || rel === 'fails'));

      if (match) {
        it.style.display = '';
        visible++;
      } else {
        it.style.display = 'none';
      }
    });
    var emptyEl = document.getElementById('timeline-filter-empty');
    if (emptyEl) emptyEl.hidden = visible > 0 || items.length === 0;
  };

  window.pdAction('filter-timeline', window.pdFilterTimeline);
})();
"""


def _verified(entry: mem_service.MemoryEntry, relations: tuple[str, ...]) -> bool:
    """İlişki hem bu türde hem resmî atıfla doğrulanmış mı?"""
    return entry.relation_to_current in relations and entry.relation_status == "verified"


def _presence_line(actor: dict[str, object]) -> str:
    """Karttaki tek satır: aktörün gündemdeki gerçek izi (sabit bir davet cümlesi değil)."""
    count = int(actor.get("event_count") or 0)  # type: ignore[call-overload]
    if count == 0:
        return "Bu dönemde gündemde geçmedi"
    seen = actor.get("last_seen_at")
    last = f" · son {fmt.relative(seen)}" if seen else ""
    return f"{fmt.plural_count(count, 'olayda')} geçti{last}"


@router.get("/memory", response_class=HTMLResponse)
@router.get("/hafiza", response_class=HTMLResponse)
def memory_directory_page() -> HTMLResponse:
    """Siyasi Hafıza Dizin ve Aktör Listesi ana sayfası."""
    user_id = current_user_id()
    touch_last_seen(user_id)
    actors = mem_service.list_tracked_actors()


    total_actors = len(actors)
    key_actors = sum(1 for a in actors if a.get("is_key_entity"))
    institutions = sum(1 for a in actors if a.get("entity_type") == "institution")
    individuals = total_actors - institutions

    kpis_html = f"""
    <div class="kpis" style="margin-bottom:var(--space-6)">
      {kpi("İzlenen aktör", fmt.number(total_actors), unit="profil", icon_name="identity")}
      {kpi("Kilit aktör", fmt.number(key_actors), unit="aktör", icon_name="shield")}
      {kpi("Kurum", fmt.number(institutions), unit="kurum", icon_name="pipeline")}
      {kpi("Kişi", fmt.number(individuals), unit="kişi", icon_name="clock")}
    </div>
    """

    disclaimer_text = (
        "Siyasi Hafıza kayıtları, kamuoyuna açık resmî tutanaklar ve "
        "haber kaynaklarından derlenen beyan ve olay eşleşmelerini sunar; "
        "kişisel suçlama niteliği taşımaz."
    )
    disclaimer_html = notice(
        f"<p><b>Çekince:</b> {esc(disclaimer_text)}</p>"
    )



    empty_html = card(
        empty_state(
            "Henüz izlenen aktör yok",
            "Haberler işlendikçe adı geçen kişi ve kurumlar kendiliğinden profil olur.",
            action=button("Boru hattını gör", href="/admin/", variant="primary"),
            icon_name="identity",
        )
    )
    cards = []
    for a in actors:
        name_raw = a.get("name") or "İsimsiz Aktör"
        name_esc = esc(name_raw)
        encoded_name = urllib.parse.quote(name_raw)
        is_key = bool(a.get("is_key_entity"))
        is_inst = a.get("entity_type") == "institution"
        type_label = "Kurum / Parti" if is_inst else "Siyasi Aktör"

        # Yeşil `strong` kanıt skalasının rengidir ("güçlü teyitli"); bir aktörün
        # önemini o renkle göstermek kanıt anlamı taşıyordu. Kilit olmayan kartta
        # tür etiketi zaten solda yazıyor, sağda tekrar edilmez.
        badge_html = (
            f'<span class="badge accent">{icon("shield", 12)}Kilit aktör</span>'
            if is_key
            else ""
        )

        card_html = f"""
        <div class="card" style="height:100%;display:flex;flex-direction:column;justify-content:space-between;transition:border-color var(--dur-hover) var(--ease-out)">
          <div>
            <div class="row" style="justify-content:space-between;align-items:center;margin-bottom:var(--space-2)">
              <span class="subtle" style="font-size:var(--text-xs)">{type_label}</span>
              {badge_html}
            </div>
            <h2 class="h3" style="margin:0 0 var(--space-2);font-size:var(--text-lg);color:var(--color-fg)">
              {name_esc}
            </h2>
            <p class="subtle" style="margin:0;font-size:var(--text-sm)">
              {esc(_presence_line(a))}
            </p>
          </div>
          <div style="margin-top:var(--space-4);display:flex;align-items:center;justify-content:flex-end">
            <span class="btn sm ghost" style="color:var(--color-accent)">
              Profili Aç {icon("arrow-right", 14)}
            </span>
          </div>
        </div>
        """
        cards.append(
            f'<a href="/memory/{encoded_name}" class="plain" data-actor-name="{name_esc}" data-actor-type="{esc(type_label)}">'
            f"{card_html}</a>"
        )

    body = f"""
    {page_head(
        "Siyasi hafıza",
        lede="Siyasi aktörlerin, bakanların ve parti sözcülerinin geçmiş beyanları, kamuoyu vaatleri ve teyit zincirleri.",
        actions=search_input("actor-search", "Aktör veya kurum ara…", action="search-actors"),
    )}

    {kpis_html}
    <div style="margin-bottom:var(--space-6)">{disclaimer_html}</div>

    <div id="actor-grid" class="grid-auto">
      {''.join(cards) or empty_html}
    </div>
    <div id="actor-search-empty" style="display:none;padding:var(--space-12);text-align:center">
      <p class="subtle">Arama kriterinize uygun siyasi aktör bulunamadı.</p>
    </div>
    """

    combined_js = ACTIVITY_JS + "\n" + _DIRECTORY_JS
    return HTMLResponse(
        page(
            "Siyasi Hafıza",
            body,
            active="/memory",
            crumbs=(("Çalışma masası", None), ("Siyasi Hafıza", None)),
            extra_js=combined_js,
        )
    )


@router.get("/memory/{actor}", response_class=HTMLResponse)
@router.get("/hafiza/{actor}", response_class=HTMLResponse)
def actor_memory_page(actor: str) -> HTMLResponse:
    """Aktör hafıza ve interaktif zaman tüneli sayfası."""
    user_id = current_user_id()
    touch_last_seen(user_id)

    decoded_actor = urllib.parse.unquote(actor)
    memory = mem_service.get_actor_memory(decoded_actor)

    # ⛔ Sayılara yalnız SÖZÜN SAHİBİ bu aktör olan vaatler girer. "Aynı olayda adı
    # geçiyor" bağıyla gelen kayıt zaman tünelinde etiketiyle durur ama aktörün
    # karnesine yazılmaz (ADR-010 §6).
    own_promises = [p for p in memory.promises if p.attribution_strength == "strong"]
    p_count = len(own_promises)
    r_count = len(memory.relation_chains)
    fulfilled_count = sum(1 for p in own_promises if _verified(p, ("fulfils",)))
    contra_count = sum(1 for p in own_promises if _verified(p, ("contradicts", "fails")))
    pending_count = p_count - (fulfilled_count + contra_count)
    # Oran, SONUÇLANMIŞ vaatler üzerinden hesaplanır. Takipteki vaat ne tutulmuş ne
    # tutulmamıştır; paydaya girince tek bekleyen vaatli aktör "%0" görünüyordu.
    resolved_count = fulfilled_count + contra_count
    fulfil_rate_text = (
        fmt.percent(fulfilled_count / resolved_count * 100) if resolved_count else fmt.EMPTY
    )

    said = memory.promises + memory.attributions
    own_count = sum(1 for e in said if e.attribution_strength == "strong")
    mention_count = len(said) - own_count
    head = page_head(
        decoded_actor,
        lede=(
            f"Kendisine atfedilen {fmt.plural_count(own_count, 'kayıt')}, adının geçtiği "
            f"olaylardan {fmt.plural_count(mention_count, 'kayıt')}."
        ),
        actions=button("Tüm Aktörler", href="/memory", icon_name="identity"),
    )

    disclaimer_text = (
        "Kayıtlar haber ve resmî kaynak metinlerinden kuralla çıkarılır. “Adı geçiyor” "
        "etiketli kayıtta sözün bu aktöre ait olduğu bilinmiyor; sayılara girmez."
    )
    disclaimer_html = notice(
        f"<p><b>Çekince:</b> {esc(disclaimer_text)}</p>"
    )

    kpis_html = f"""
    <div class="kpis" style="margin-bottom:var(--space-6)">
      {kpi("Gerçekleşme oranı", fulfil_rate_text, unit="sonuçlanan vaatlerde", icon_name="promise")}
      {kpi("Gerçekleşen vaat", fmt.number(fulfilled_count), unit="vaat", icon_name="check")}
      {kpi("Gerçekleşmeyen vaat", fmt.number(contra_count), unit="vaat", icon_name="warning", higher_is_better=False)}
      {kpi("Takipteki vaat", fmt.number(pending_count), unit="vaat", icon_name="clock")}
    </div>
    """

    all_entries = sorted(
        memory.promises + memory.attributions,
        key=lambda e: e.first_reported_at,
        reverse=True,
    )

    timeline_items = []
    for entry in all_entries:
        is_promise = entry.claim_type == "promise"
        type_badge = (
            f'<span class="badge accent">{icon("promise", 12)}Siyasi Vaat</span>'
            if is_promise
            else f'<span class="badge neutral">{icon("identity", 12)}Siyasi Beyan</span>'
        )

        st_badge = status_badge(entry.evidence_status)
        rel = entry.relation_to_current or ""
        rel_text = relation_label(rel) if rel else ""
        rel_badge = (
            f'<span class="badge contra">{icon("warning", 12)}{esc(rel_text)}</span>'
            if _verified(entry, ("contradicts", "fails"))
            else (
                f'<span class="badge strong">{icon("check", 12)}{esc(rel_text)}</span>'
                if _verified(entry, ("fulfils",))
                else (f'<span class="badge outline">olası: {esc(rel_text)}</span>' if rel else "")
            )
        )
        owner_badge = (
            ""
            if entry.attribution_strength == "strong"
            else '<span class="badge neutral" title="Sözün bu aktöre ait olduğu bilinmiyor">'
            "adı geçiyor</span>"
        )

        date_str = (
            esc(fmt.full_date(entry.first_reported_at))
            if entry.first_reported_at
            else "Tarihsiz"
        )
        # Kart olayın kendisine gider; gündem araması başlığı bulamayabiliyordu
        # (arşivlenmiş ya da süzgeç dışı olay).
        feed_link = f"/event/{int(entry.event_id)}"
        tone = (
            "contra"
            if _verified(entry, ("contradicts", "fails"))
            else ("strong" if _verified(entry, ("fulfils",)) else "unverified")
        )

        item_body = f"""
        <div class="card" style="padding:var(--space-3) var(--space-4);margin-bottom:var(--space-3)">
          <div class="row" style="justify-content:space-between;align-items:center;margin-bottom:var(--space-2)">
            <div class="row tight">
              <span class="subtle num" style="font-size:var(--text-xs)">{date_str}</span>
              {type_badge}
              {owner_badge}
              {st_badge}
              {rel_badge}
            </div>
            <a class="btn sm ghost" href="{feed_link}">{icon("arrow-right", 12)}Olay</a>
          </div>
          <h3 style="margin:0 0 var(--space-2);font-size:var(--text-base)">
            <a class="plain" href="{feed_link}">{esc(entry.event_title)}</a>
          </h3>
          <p class="claim-text" style="margin:0;font-size:var(--text-sm);font-style:italic;color:var(--color-fg-muted)">
            “{esc(entry.claim_text)}”
          </p>
        </div>
        """

        timeline_items.append(
            f'<div data-claim-type="{esc(entry.claim_type)}" data-rel="{esc(rel)}">'
            + ruled(tone, item_body)
            + "</div>"
        )

    timeline_html = (
        "".join(timeline_items)
        if timeline_items
        else '<p class="subtle" style="padding:var(--space-6);text-align:center">Kayıtlı olay veya beyan bulunmuyor.</p>'
    )

    rel_contra_count = sum(
        1 for e in all_entries if e.relation_to_current in ("contradicts", "fails")
    )
    filter_tabs_html = f"""
    <div id="timeline-tabs" class="segment">
      <button type="button" aria-current="true"{action_attrs("filter-timeline", "all")}>Tümü ({len(all_entries)})</button>
      <button type="button"{action_attrs("filter-timeline", "promise")}>Vaatler ({len(memory.promises)})</button>
      <button type="button"{action_attrs("filter-timeline", "attribution")}>Beyanlar ({len(memory.attributions)})</button>
      <button type="button"{action_attrs("filter-timeline", "contra")}>Çelişkiler ({rel_contra_count})</button>
    </div>
    """

    relations_rows = []
    for r in memory.relation_chains:
        rel_str = r.get("relation", "ilişkili")
        badge = (
            f'<span class="badge contra">{esc(relation_label(rel_str))}</span>'
            if rel_str in ("contradicts", "fails")
            else f'<span class="badge neutral">{esc(relation_label(rel_str))}</span>'
        )
        relations_rows.append(
            f'<li style="margin-bottom:var(--space-3);font-size:var(--text-sm);list-style:none">'
            f'<div style="font-weight:var(--weight-medium);margin-bottom:2px">{esc(r["from_title"])}</div>'
            f'<div style="margin:4px 0">{badge}</div>'
            f'<div class="subtle" style="font-size:var(--text-xs)">{esc(r["to_title"])}</div>'
            f"</li>"
        )

    relations_content = (
        f'<ul style="margin:0;padding:0">{"".join(relations_rows)}</ul>'
        if relations_rows
        else '<p class="subtle" style="margin:0">Kayıtlı olay ilişkisi bulunmuyor.</p>'
    )

    from politikdesk.political_memory import shift_store
    from politikdesk.political_memory.stance_shift import detect_stance_shifts_from_memory
    from politikdesk.web.ui.charts import render_knowledge_graph

    # Bilgi grafı düğüm ve kenarları
    # İlişki iki OLAY arasındadır. Eskiden aktörden hedef olaya çiziliyordu ve
    # "aktör → vaadi karşılamıyor → olay" diye okunuyordu.
    graph_nodes = [{"id": "main_actor", "label": decoded_actor, "type": "actor"}]
    graph_links = []
    seen_nodes: set[str] = set()

    def _event_node(event_id: Any, title: Any) -> str:
        node_id = f"ev_{event_id}"
        if node_id not in seen_nodes:
            seen_nodes.add(node_id)
            graph_nodes.append(
                {"id": node_id, "label": fmt.shorten(str(title or "Olay"), 30), "type": "event"}
            )
        return node_id

    for rel_item in memory.relation_chains[:5]:
        from_id = _event_node(rel_item["from_event_id"], rel_item["from_title"])
        to_id = _event_node(rel_item["to_event_id"], rel_item["to_title"])
        relation = str(rel_item["relation"])
        graph_links.append(
            {
                "source": from_id,
                "target": to_id,
                "relation": relation,
                "label": relation_label(relation),
            }
        )
        anchor = {"source": "main_actor", "target": from_id, "relation": "", "label": ""}
        if anchor not in graph_links:
            graph_links.append(anchor)

    graph_html = (
        card(
            render_knowledge_graph(graph_nodes, graph_links, width=760, height=280),
            title="İlişki grafı",
        )
        if len(graph_nodes) > 1
        else ""
    )

    # Söylem Değişiklikleri ve Zıtlık Radarı
    #
    # ⛔ Bu sayfa dedektörü DOĞRUDAN çağırıyor, yani `shift_store` yayın
    # kapısını atlıyordu. Kapı ADR-010 ile kapatıldığında olay sayfası
    # temizlendi ama burası "180° Zıt Beyan" kartlarını üretmeye devam
    # ediyordu — aynı yanlış isnat, ikinci yoldan. Bir kapı, atlanabilen
    # her yolda kapalı değilse kapı değildir.
    shifts = (
        detect_stance_shifts_from_memory(memory) if shift_store.PUBLISH_GATE_OPEN else []
    )
    shift_cards = []
    for s in shifts:
        shift_tone = "bad" if s.shift_type in ("reversal", "broken_promise") else "warn"
        type_label = {
            "reversal": "180° Zıt Beyan",
            "broken_promise": "Tutulmayan Vaat",
            "numeric_divergence": "Sayısal Sapma",
            "policy_pivot": "Politika Değişimi",
        }.get(s.shift_type, s.shift_type)

        shift_cards.append(
            f'<div class="card" style="padding:var(--space-3) var(--space-4);margin-bottom:var(--space-2);border-left:3px solid var(--color-border-strong)">'
            f'<div class="row tight" style="justify-content:space-between;margin-bottom:6px">'
            f'<span class="badge {shift_tone}">{esc(type_label)}</span>'
            f'<span class="subtle mono" style="font-size:var(--text-xs)">{s.time_span_days} gün fark</span>'
            f'</div>'
            f'<div style="font-size:var(--text-sm);margin-bottom:4px"><b>Önceki:</b> “{esc(s.earlier_claim_text)}”</div>'
            f'<div style="font-size:var(--text-sm);color:var(--color-fg-muted)"><b>Sonraki:</b> “{esc(s.later_claim_text)}”</div>'
            f'</div>'
        )

    # Kapı kapalıyken "tespit edilmedi" demek YANLIŞ olurdu: tespit edildi,
    # güvenilmez olduğu için gösterilmiyor. İkisi aynı şey değil.
    if shift_cards:
        shifts_govde = "".join(shift_cards)
    elif not shift_store.PUBLISH_GATE_OPEN:
        shifts_govde = (
            '<p class="subtle" style="margin:0;font-size:var(--text-sm)">'
            "<b>Bu bölüm geçici olarak yayından kaldırıldı.</b></p>"
            '<p class="subtle" style="margin:var(--space-2) 0 0;font-size:var(--text-xs)">'
            "Söylem değişikliği tespiti denetlendiğinde, farklı konulardaki "
            "beyanları aynı konuymuş gibi karşılaştırdığı ve bir kişiye ait "
            "olmayan sözleri o kişiye atfedebildiği görüldü. Yanlış bir "
            "isnadı göstermektense hiçbir şey göstermemeyi seçiyoruz. "
            "Tespit çalışmaya devam ediyor; kayıtlar saklanıyor ama "
            "yayınlanmıyor.</p>"
        )
    else:
        shifts_govde = (
            '<p class="subtle" style="margin:0">Belirgin bir söylem '
            "değişikliği veya zıtlık tespit edilmedi.</p>"
        )

    shifts_html = card(
        shifts_govde,
        title=(
            "Söylem değişikliği"
            if not shift_store.PUBLISH_GATE_OPEN
            else f"Söylem değişikliği · {len(shifts)}"
        ),
    )

    body = f"""
    {head}
    {kpis_html}
    <div style="margin-bottom:var(--space-6)">{disclaimer_html}</div>
    {f'<div style="margin-bottom:var(--space-6)">{graph_html}</div>' if graph_html else ''}

    <div class="split">
      <div class="stack" style="gap:var(--space-4)">
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:var(--space-2)">
          <h2 class="h3" style="font-size:var(--text-lg)">Zaman tüneli</h2>
          {filter_tabs_html}
        </div>
        <div id="timeline-items" class="stack" style="gap:var(--space-2)">
          {timeline_html}
          <p id="timeline-filter-empty" class="subtle" hidden
             style="padding:var(--space-6);text-align:center">Bu türde kayıt yok.</p>
        </div>
      </div>

      <div class="stack">
        {shifts_html}
        {card(
            relations_content,
            title=f"Olay ilişkileri · {r_count}",
        )}
      </div>
    </div>
    """

    combined_js = ACTIVITY_JS + "\n" + _ACTOR_TIMELINE_JS
    return HTMLResponse(
        page(
            f"Hafıza: {decoded_actor}",
            body,
            active="/memory",
            crumbs=(("Çalışma masası", None), ("Siyasi Hafıza", "/memory"), (decoded_actor, None)),
            extra_js=combined_js,
        )
    )


