"""Olay denetimi: kuyruk, merge/split, geri alma (F2-04, F2-05).

F2-04 DoD: Belirsiz atamalar kuyrukta görünüyor; onayla/reddet/taşı
aksiyonları var.
F2-05 DoD: İki olay birleştirilebiliyor, bir olay bölünebiliyor; her
işlem `audit_log`'da; geri alınabiliyor.

`admin/router.py`'den ayrı bir dosyada tutulur: kaynak/makale ekranları
Faz 1'e, bu ekran Faz 2'ye aittir ve ikisi bağımsız değişir.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from politikdesk.clustering.merger import (
    MergeError,
    merge_events,
    resolve_review,
    reversible_actions,
    review_queue,
    split_event,
    undo_merge,
    undo_split,
)
from politikdesk.db import connection
from politikdesk.observability import get_logger

log = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin", "events"])


class ReviewDecision(BaseModel):
    decision: str = Field(pattern="^(verified|rejected)$")


class MergeRequest(BaseModel):
    source_event_id: int
    target_event_id: int


class SplitRequest(BaseModel):
    article_ids: list[int] = Field(min_length=1)


def _guard(fn: Any, *args: Any) -> Any:
    """`MergeError`'ı 400'e çevirir — kural ihlali sunucu hatası değildir."""
    try:
        return fn(*args)
    except MergeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------- olaylar
@router.get("/events")
def list_events(
    review_flag: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Olay listesi. Birleştirilmiş olaylar gizlenir."""
    conditions = ["e.merged_into_id IS NULL"]
    params: list[Any] = []
    if review_flag:
        conditions.append("e.review_flag = %s")
        params.append(review_flag)

    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT e.id, e.title, e.article_count, e.independent_count,
                   e.salience_score, e.review_flag, e.first_reported_at,
                   e.last_update_at
            FROM events e
            WHERE {" AND ".join(conditions)}
            ORDER BY e.last_update_at DESC
            LIMIT %s
            """,  # noqa: S608 — koşullar sabit parçalardan kuruluyor
            [*params, limit],
        )
        return [dict(r) for r in cur.fetchall()]


@router.get("/events/{event_id}")
def event_detail(event_id: int) -> dict[str, Any]:
    """Olayın makaleleri, varlıkları ve denetim geçmişi."""
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM events WHERE id = %s", (event_id,))
        event = cur.fetchone()
        if event is None:
            raise HTTPException(status_code=404, detail=f"Olay yok: {event_id}")

        cur.execute(
            """
            SELECT a.id, a.title, a.canonical_url, a.cluster_score,
                   a.published_at, s.slug AS source_slug, s.tier, s.kind
            FROM articles a JOIN sources s ON s.id = a.source_id
            WHERE a.event_id = %s ORDER BY a.published_at, a.id
            """,
            (event_id,),
        )
        articles = [dict(r) for r in cur.fetchall()]

        cur.execute(
            """
            SELECT e.canonical_name, e.entity_type, e.is_key_entity
            FROM event_entities ee JOIN entities e ON e.id = ee.entity_id
            WHERE ee.event_id = %s ORDER BY e.is_key_entity DESC, e.canonical_name
            """,
            (event_id,),
        )
        entities = [dict(r) for r in cur.fetchall()]

        cur.execute(
            """
            SELECT actor, action, payload, created_at FROM audit_log
            WHERE target = %s ORDER BY id DESC LIMIT 20
            """,
            (f"events/{event_id}",),
        )
        history = [dict(r) for r in cur.fetchall()]

    payload = dict(event)
    payload.pop("centroid_embedding", None)  # 1024 sayı JSON'a basılmaz
    return {
        "event": payload,
        "articles": articles,
        "entities": entities,
        "history": history,
    }


# --------------------------------------------------------- denetim kuyruğu
@router.get("/review")
def review_list(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    return [dict(r) for r in review_queue(limit)]


@router.post("/review/{event_id}")
def review_resolve(event_id: int, payload: ReviewDecision) -> dict[str, Any]:
    return _guard(resolve_review, event_id, payload.decision)


# ------------------------------------------------------------ merge / split
@router.post("/events/merge")
def merge(payload: MergeRequest) -> dict[str, Any]:
    result = _guard(merge_events, payload.source_event_id, payload.target_event_id)
    return result.as_dict()


@router.post("/events/{event_id}/undo-merge")
def undo_merge_endpoint(event_id: int) -> dict[str, Any]:
    return _guard(undo_merge, event_id).as_dict()


@router.post("/events/{event_id}/split")
def split(event_id: int, payload: SplitRequest) -> dict[str, Any]:
    return _guard(split_event, event_id, payload.article_ids).as_dict()


@router.post("/events/{event_id}/undo-split")
def undo_split_endpoint(event_id: int) -> dict[str, Any]:
    return _guard(undo_split, event_id).as_dict()


# ------------------------------------------------------------------- HTML
_SCRIPT = """
async function pdDecide(id, decision, btn) {
  // Buton genişliği değişmez (“Components”): metin yerinde kalır, yalnızca
  // devre dışı olur. Aynı karara iki kez basılmasını da bu engelliyor.
  var row = btn.closest('tr');
  row.querySelectorAll('button').forEach(function(b){ b.disabled = true; });
  var r = await window.pdPost(btn, '/admin/review/' + id, 'Karar kaydedilemedi.',
                              {decision: decision});
  if (r) { location.reload(); return; }
  row.querySelectorAll('button').forEach(function(b){ b.disabled = false; });
}

async function pdMerge(btn) {
  var src = document.getElementById('src').value;
  var tgt = document.getElementById('tgt').value;
  var note = document.getElementById('merge-status');
  if (!src || !tgt) {
    note.textContent = 'İki olay kimliği de gerekli.';
    return;
  }
  if (src === tgt) {
    note.textContent = 'Kaynak ve hedef aynı olay olamaz.';
    return;
  }
  note.textContent = '';
  var ok = await window.pdAsk({
    title: src + ' numaralı olay ' + tgt + ' içine taşınsın mı?',
    text: 'Haberleri ve iddiaları hedef olaya geçer, kanıt durumları yeniden hesaplanır. ' +
      'Aşağıdaki listeden geri alabilirsin.',
    ok: 'Olayları birleştir'
  });
  if (ok === null) return;
  note.textContent = 'Birleştiriliyor…';
  btn.disabled = true;
  try {
    var r = await fetch('/admin/events/merge', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({source_event_id: +src, target_event_id: +tgt})
    });
    if (r.ok) { location.reload(); return; }
    note.textContent = 'Birleştirilemedi. ' + await window.pdReason(r, '');
  } catch (e) {
    note.textContent = 'Sunucuya ulaşılamadı. Bağlantını kontrol et.';
  }
  btn.disabled = false;
}
window.pdAction('decide', pdDecide);
window.pdAction('merge', pdMerge);
window.pdAction('undo', async function(kind, id, el) {
  var merge = kind === 'merge';
  var ok = await window.pdAsk({
    title: merge ? 'Birleştirme geri alınsın mı?' : 'Bölme geri alınsın mı?',
    text: merge
      ? 'Taşınan haberler ve iddialar eski olayına döner; iki olay gündemde yeniden ayrı görünür.'
      : 'Ayrılan haberler ilk olayına döner ve yeni olay gündemden kalkar.',
    ok: merge ? 'Birleştirmeyi geri al' : 'Bölmeyi geri al'
  });
  if (ok === null) return;
  if (await window.pdPost(el, '/admin/events/' + id + '/undo-' + kind, 'Geri alınamadı.')) {
    window.pdToast('Geri alındı.');
    setTimeout(function(){ location.href = '/admin/review/'; }, 700);
  }
});
window.pdAction('split', async function(id, el) {
  var boxes = document.querySelectorAll('#bol input:checked');
  var picked = Array.from(boxes, function(i){ return +i.value; });
  var note = document.getElementById('bol-durum');
  var all = document.querySelectorAll('#bol input').length;
  if (!picked.length) { note.textContent = 'Ayrılacak haberleri işaretle.'; return; }
  if (picked.length === all) { note.textContent = 'En az bir haber bu olayda kalmalı.'; return; }
  note.textContent = '';
  var ok = await window.pdAsk({
    title: picked.length + ' haber yeni bir olaya ayrılsın mı?',
    text: 'Yeni olay denetim kuyruğuna düşer, iki olayın kanıt durumları yeniden ' +
      'hesaplanır. Sonra geri alabilirsin.',
    ok: 'Olayı böl'
  });
  if (ok === null) return;
  if (await window.pdPost(el, '/admin/events/' + id + '/split', 'Olay bölünemedi.',
                          {article_ids: picked}))
    location.href = '/admin/review/';
});
"""

# Kuyruğa düşme sebepleri — ham anahtar yerine ne olduğunu söyleyen cümle.
# "numeric_conflict" bir sistem dilidir (“Language”); kullanıcı "faiz %40 mı
# %42 mi" sorusuna bakıyor.
_REASON_LABELS = {
    "low_confidence": "Kümeleme skoru eşiğe yakın",
    "numeric_conflict": "Aynı göstergede farklı sayı",
    "entity_mismatch": "Anahtar varlık doğrulanamadı",
    "user_flag": "Kullanıcı işaretledi",
}


def _reason_of(row: dict[str, Any]) -> str:
    """Kuyruk sebebinin Türkçe adı.

    Atayıcı (`clustering/assigner.py`) sebepleri `similarity_between_thresholds(0.88<=sim<0.92)`
    ve `entity_constraint_unverifiable` adlarıyla yazıyor; sözlük eski adları
    (`low_confidence`, `entity_mismatch`) tanıdığı için ekrana ham kod düşüyordu
    (2026-11-13 denetimi). Eşik parantezi bilgi taşır, korunur.
    """
    if row.get("open_flags"):
        # Kullanıcının itirazı kümeleme gerekçesinden önce gelir.
        note = row.get("flag_note")
        return _REASON_LABELS["user_flag"] + (f": “{note}”" if note else "")
    payload = row.get("flag_payload") or {}
    raw = str(payload.get("reason", ""))
    if raw.startswith("similarity_between_thresholds"):
        aralik = raw[len("similarity_between_thresholds") :].strip("()")
        etiket = _REASON_LABELS["low_confidence"]
        return f"{etiket} ({aralik.replace('sim', 'benzerlik')})" if aralik else etiket
    if raw == "entity_constraint_unverifiable":
        return _REASON_LABELS["entity_mismatch"]
    return _REASON_LABELS.get(raw, raw or "—")


def _reversible_card() -> str:
    """Yürürlükteki birleştirme ve bölmeler; her satırda geri alma."""
    from politikdesk.web.ui import button, card, cell, esc, relative_time, table
    from politikdesk.web.ui import format as fmt

    rows = []
    for r in reversible_actions():
        merge = r["action"] == "merge_events"
        relation = "şunun içine taşındı" if merge else "şundan ayrıldı"
        rows.append(
            "<tr>"
            + cell(
                f"<b>{esc(fmt.shorten(r['undone_title'] or '', 90))}</b>"
                f'<div class="cell-sub">{relation}: <a href="/event/{r["other_id"]}">'
                f"{esc(fmt.shorten(r['other_title'] or '', 90))}</a></div>",
                label="Olay",
            )
            + cell("Birleştirme" if merge else "Bölme", label="İşlem")
            + cell(esc(fmt.number(r["article_count"] or 0)), label="Haber", cls="num")
            + cell(relative_time(r["created_at"]), label="Zaman")
            + cell(
                button(
                    "Geri al",
                    small=True,
                    icon_name="refresh",
                    action="undo",
                    action_args=("merge" if merge else "split", r["undone_id"]),
                ),
                label="Geri alma",
            )
            + "</tr>"
        )
    if not rows:
        return card(
            '<p class="subtle">Geri alınabilecek birleştirme ya da bölme yok. Yaptıkların '
            'burada birikir.</p>',
            title="Son birleştirme ve bölmeler",
        )
    return card(
        table(
            (("Olay", ""), ("İşlem", ""), ("Haber", "num"), ("Zaman", ""), ("Geri alma", "")),
            rows,
        ),
        title="Son birleştirme ve bölmeler",
    )


def _split_card(event_id: int | None) -> str:
    """Bölme: önce olay seçilir, sonra ayrılacak haberler işaretlenir."""
    from politikdesk.web.ui import button, card, esc
    from politikdesk.web.ui import format as fmt

    picker = (
        '<form method="get" action="/admin/review/" class="row form-row"><div class="field">'
        '<label for="bol-no">Olay numarası</label>'
        f'<input type="number" min="1" id="bol-no" name="bol" value="{event_id or ""}" '
        'required></div>'
        '<button type="submit" class="btn">Haberlerini getir</button></form>'
    )
    if event_id is None:
        return card(
            '<p class="subtle">İki ayrı gelişme tek olayda toplanmışsa haberlerin bir bölümünü '
            "yeni bir olaya ayırır. Olay numarası sayfa adresinin sonundadır.</p>" + picker,
            title="Olay böl",
        )
    try:
        detail = event_detail(event_id)
    except HTTPException:
        missing = f'<p class="subtle">{event_id} numaralı olay yok.</p>'
        return card(missing + picker, title="Olay böl")
    articles = detail["articles"]
    items = "".join(
        f'<label class="opt"><input type="checkbox" value="{a["id"]}"><span>{esc(a["title"])}'
        f'<small>{esc(a["source_slug"])} · '
        f'{esc(fmt.date_time(a["published_at"]))}</small></span></label>'
        for a in articles
    )
    return card(
        f'<p class="subtle"><b>{esc(detail["event"]["title"])}</b></p>'
        + (
            f'<p class="subtle">Yeni olaya ayrılacak haberleri işaretle; kalanlar bu olayda '
            'durur.</p>'
            f'<div id="bol" class="pick-list">{items}</div><div class="row">'
            + button("Seçilenleri ayır", variant="primary", action="split", action_args=(event_id,))
            + '<span id="bol-durum" class="subtle" role="status" aria-live="polite"></span></div>'
            if len(articles) > 1
            else '<p class="subtle">Bu olayda tek haber var, bölünemez.</p>'
        ),
        title="Olay böl",
    )


def _conflicts_of(row: dict[str, Any]) -> str:
    payload = row.get("flag_payload") or {}
    return ", ".join(payload.get("numeric_conflicts", []))


@router.get("/review/", response_class=HTMLResponse)
def review_dashboard(bol: int | None = Query(default=None, ge=1)) -> str:
    """Denetim kuyruğu ekranı (F2-04 görsel karşılığı).

    Bu sayfanın tek işi (BRIEF): *"Hangi kümeleme kararı benim onayımı
    bekliyor?"* — bu yüzden kuyruk ekranın tamamıdır ve merge aracı
    altta, ayrı bir kartta durur. Merge günde bir kez kullanılan bir
    araçtır; kuyruk her ziyaretin sebebidir.
    """
    from politikdesk.web.ui import (
        button,
        card,
        cell,
        empty_state,
        esc,
        page,
        page_head,
        table,
    )
    from politikdesk.web.ui import (
        format as fmt,
    )

    queue = review_queue(100)

    rows = []
    for r in queue:
        conflict = _conflicts_of(r)
        rows.append(
            "<tr>"
            + cell(
                f'<a class="mono" href="/event/{r["id"]}">#{r["id"]}</a>',
                label="Olay",
            )
            + cell(
                f'<a class="plain" href="/event/{r["id"]}">'
                f'{esc(fmt.shorten(r["title"] or "", 110))}</a>',
                label="Başlık",
            )
            + cell(esc(fmt.number(r["article_count"])), label="Makale", cls="num")
            + cell(f'<span class="subtle">{esc(_reason_of(r))}</span>', label="Sebep")
            + cell(
                f'<span class="badge contra">{esc(conflict)}</span>'
                if conflict
                else '<span class="subtle">—</span>',
                label="Sayısal çelişki",
            )
            + cell(
                '<div class="btn-row">'
                + button(
                    "Onayla",
                    small=True,
                    icon_name="check",
                    action="decide",
                    action_args=(r["id"], "verified"),
                )
                + button(
                    "Reddet",
                    small=True,
                    icon_name="close",
                    action="decide",
                    action_args=(r["id"], "rejected"),
                )
                + "</div>",
                label="Karar",
            )
            + "</tr>"
        )

    if queue:
        queue_card = card(
            table(
                (
                    ("Olay", ""),
                    ("Başlık", ""),
                    ("Makale", "num"),
                    ("Sebep", ""),
                    ("Sayısal çelişki", ""),
                    ("Karar", ""),
                ),
                rows,
            ),
            title=f"Bekleyen karar · {len(queue)}",
            actions='<span class="subtle" style="font-size:var(--text-xs)">'
            "onaylamak atamayı kalıcı kılar</span>",
        )
    else:
        # Boş durum (10.1) — burada boş olmak İYİ bir haberdir; metin de
        # öyle söylemeli, bir eksiklik gibi değil.
        queue_card = card(
            empty_state(
                "Bekleyen karar yok",
                "Kümeleme kararlarının hepsi net. Bir olay belirsiz kalırsa, "
                "sayısal çelişki içerirse veya sen “bu yanlış” dersen burada "
                "görünür.",
                action=button("Gündeme dön", href="/feed", variant="primary"),
                icon_name="check",
            )
        )

    merge_card = card(
        '<p class="subtle">Aynı gelişme iki olaya bölünmüşse kaynağın haberleri hedefe taşınır. '
        "Kaynak silinmez, birleştirildi diye işaretlenir; işlem geri alınabilir.</p>"
        '<div class="row form-row"><div class="field"><label for="src">Kaynak olay</label>'
        '<input type="number" min="1" id="src" placeholder="örn. 412"></div>'
        '<div class="field"><label for="tgt">Hedef olay</label>'
        '<input type="number" min="1" id="tgt" placeholder="örn. 398"></div>'
        + button("Birleştir", variant="primary", icon_name="review", action="merge")
        + '</div><p id="merge-status" class="subtle" role="status" aria-live="polite"></p>',
        title="Olay birleştir",
    )
    tools = f'<div class="halves">{merge_card}{_split_card(bol)}</div>'
    # Bölünecek olay seçildiyse iş oradadır; kuyruk alta iner.
    top = tools + queue_card if bol else queue_card + tools

    body = f"""
{
        page_head(
            "Denetim kuyruğu",
            lede="Kümeleme kararı belirsiz kalan, varlık kısıtı doğrulanamayan veya "
            "sayısal çelişki içeren olaylar.",
            actions=button("Boru hattı", href="/admin/", icon_name="pipeline"),
        )
    }
<div class="stack">{top}{_reversible_card()}</div>
"""
    return page(
        "Denetim kuyruğu",
        body,
        active="/admin/review/",
        crumbs=(("Denetim", None), ("Denetim kuyruğu", None)),
        extra_js=_SCRIPT,
    )
