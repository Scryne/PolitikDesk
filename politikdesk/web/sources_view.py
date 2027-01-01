"""Kaynak bakımı ekranı: toplama izni, aç/kapat, dosyayla eşitleme ve elle bağlantı.

Uçlar `admin/router.py` (`GET/PATCH /admin/sources`, `POST /admin/sources/sync`) ve
`api/ingest.py` (`POST /ingest/link`) dosyalarındadır; burada yalnız ekranları var.

⛔ Ekran kaynağın haberciliği hakkında bir şey söylemez (Spec §8.5): katman ve yayın
grubu yapısal bilgidir, "güvenilir/güvenilmez" gibi bir sütun eklenmez.
"""

from __future__ import annotations

from typing import Any, Final

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from politikdesk.ingestion import repository
from politikdesk.web.ui import (
    action_attrs,
    button,
    card,
    cell,
    esc,
    page,
    page_head,
    search_input,
    table,
)
from politikdesk.web.ui import format as fmt

router = APIRouter(prefix="/admin", tags=["admin"])

# `sources.tos_status` kısıtının dört değeri (migration 0001) ve sonucu.
TOS: Final[dict[str, tuple[str, str]]] = {
    "allowed": ("İzinli", "Haber toplanır ve kısa alıntı saklanır."),
    "restricted": ("Kısıtlı", "Haber toplanır ama alıntı saklanmaz."),
    "pending_review": ("Onay bekliyor", "Karar verilene kadar bu kaynaktan haber toplanmaz."),
    "forbidden": ("Yasak", "Bu kaynaktan haber toplanmaz."),
}

# Akışın teknik durumu. `filter` süzgeç düğmesinin anahtarıdır.
FLOW: Final[dict[str, tuple[str, str]]] = {
    "green": ("ok", "akıyor"),
    "amber": ("warn", "hata veriyor"),
    "red": ("bad", "durdu"),
    "blocked": ("single", "onay bekliyor"),
    "inactive": ("", "kapalı"),
}

_JS = """
(function(){
  var status = 'all', query = '';
  function apply() {
    var rows = document.querySelectorAll('#kaynaklar tbody tr'), seen = 0;
    var q = window.pdFold(query);
    rows.forEach(function(row) {
      var hit = (status === 'all' || row.dataset.durum === status) &&
                (!q || window.pdFold(row.dataset.ara).indexOf(q) !== -1);
      row.hidden = !hit;
      if (hit) seen++;
    });
    document.getElementById('kaynak-yok').hidden = seen > 0;
  }
  window.pdAction('filter-sources', function(key, el) {
    status = key;
    document.querySelectorAll('#kaynak-suzgec button').forEach(function(b) { b.removeAttribute('aria-current'); });
    el.setAttribute('aria-current', 'true');
    apply();
  });
  window.pdAction('search-sources', function(el) { query = el.value; apply(); });

  async function save(el, slug, change, ask) {
    if (await window.pdAsk(ask) === null) return false;
    var r = await window.pdPost(el, '/admin/sources/' + encodeURIComponent(slug),
                                'Kaynak güncellenemedi.', change, 'PATCH');
    if (!r) return false;
    window.pdToast('Kaydedildi. Karar denetim kaydına yazıldı.');
    setTimeout(function(){ location.reload(); }, 700);
    return true;
  }
  window.pdAction('source-tos', async function(el) {
    var option = el.selectedOptions[0];
    var ok = await save(el, el.dataset.slug, {tos_status: el.value}, {
      title: el.dataset.ad + ': toplama izni “' + option.textContent + '” olsun mu?',
      text: option.dataset.sonuc,
      ok: 'İzni değiştir'
    });
    if (!ok) el.value = el.dataset.eski;
  });
  window.pdAction('source-active', function(slug, name, active, el) {
    save(el, slug, {is_active: active}, active
      ? {title: name + ' yeniden açılsın mı?', text: 'Bir sonraki turda haber toplanmaya başlar.', ok: 'Kaynağı aç'}
      : {title: name + ' kapatılsın mı?', text: 'Yeni haber toplanmaz. Eldeki kayıtlar ve kanıtlar yerinde kalır.', ok: 'Kaynağı kapat'});
  });
  window.pdAction('source-sync', async function(el) {
    var ok = await window.pdAsk({
      title: 'Kaynak listesi dosyadan eşitlensin mi?',
      text: 'Yeni kaynaklar eklenir. Burada verdiğin izinler korunur; yalnız dosyadaki izin daha sıkıysa o uygulanır.',
      ok: 'Listeyi eşitle'
    });
    if (ok === null) return;
    var r = await window.pdPost(el, '/admin/sources/sync', 'Liste eşitlenemedi.');
    if (!r) return;
    var d = await r.json();
    window.pdToast((d.inserted || 0) + ' kaynak eklendi, ' + (d.updated || 0) + ' kaynak güncellendi.');
    setTimeout(function(){ location.reload(); }, 900);
  });

  var form = document.getElementById('baglanti');
  form.addEventListener('submit', async function(e) {
    e.preventDefault();
    var note = document.getElementById('baglanti-durum');
    var btn = form.querySelector('button'), url = form.url.value.trim();
    async function send(force) {
      btn.disabled = true;
      note.textContent = 'Sayfa okunuyor…';
      try {
        var r = await fetch('/ingest/link', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({url: url, force: force})
        });
        var d = await r.json().catch(function(){ return {}; });
        btn.disabled = false;
        if (r.ok) {
          note.textContent = '“' + d.title + '” eklendi. Bir sonraki kümeleme turunda bir olaya bağlanır.' +
                             (d.note ? ' ' + d.note : '');
          form.reset();
          return;
        }
        var detail = d.detail || {};
        if (r.status === 422 && detail.title && !force) {
          note.textContent = '';
          var ok = await window.pdAsk({
            title: 'Konu kapsamı dışında görünüyor. Yine de eklensin mi?',
            text: detail.title, ok: 'Yine de ekle'
          });
          if (ok !== null) send(true);
          return;
        }
        note.textContent = detail.message ||
          (r.status === 422 ? 'Geçerli bir adres yaz; https:// ile başlamalı.'
            : String(d.detail || 'Bağlantı eklenemedi, sunucu hata verdi. Biraz sonra tekrar dene.'));
      } catch (err) {
        btn.disabled = false;
        note.textContent = 'Sunucuya ulaşılamadı. Bağlantını kontrol et.';
      }
    }
    send(false);
  });
})();
"""


def _row(source: dict[str, Any], group: str) -> str:
    tone, label = FLOW[source["status"]]
    name, slug = str(source["name"]), str(source["slug"])
    active = bool(source["is_active"])
    options = "".join(
        f'<option value="{key}" data-sonuc="{esc(result)}"'
        f"{' selected' if key == source['tos_status'] else ''}>{esc(text)}</option>"
        for key, (text, result) in TOS.items()
    )
    hours = source["hours_since_success"]
    last = (
        fmt.relative(source["last_success_at"]) if hours is not None else "hiç veri gelmedi"
    )
    error = source["last_error"] if source["status"] in ("red", "amber") else None
    return (
        f'<tr data-durum="{source["status"]}" data-ara="{esc(f"{name} {slug} {group}")}">'
        + cell(
            f'<b>{esc(name)}</b><div class="cell-sub">T{source["tier"]} · {esc(group)}</div>',
            label="Kaynak",
        )
        + cell(
            f'<span class="badge {tone}">{label}</span>'
            + (
                f'<div class="cell-sub" title="{esc(error)}">{esc(fmt.shorten(str(error), 90))}</div>'
                if error
                else ""
            ),
            label="Akış",
        )
        + cell(esc(last), label="Son başarı")
        + cell(esc(fmt.number(source["articles_24h"])), label="24 saat", cls="num")
        + cell(
            f'<select aria-label="{esc(name)} toplama izni" data-slug="{esc(slug)}" '
            f'data-ad="{esc(name)}" data-eski="{esc(source["tos_status"])}"'
            f'{action_attrs("source-tos", event="change")}>{options}</select>',
            label="Toplama izni",
        )
        + cell(
            button(
                "Kapat" if active else "Aç",
                small=True,
                action="source-active",
                action_args=(slug, name, not active),
            ),
            label="Aç / kapat",
        )
        + "</tr>"
    )


@router.get("/sources-view", response_class=HTMLResponse)
def sources_page() -> str:
    """Kaynak bakımı: hangi kaynak akıyor, hangisinden ne kadar saklayabiliriz?"""
    from politikdesk.admin.router import _source_quality_card

    crumbs = (("Denetim", None), ("Kaynak bakımı", None))
    report = repository.health_report()
    groups = {
        s.slug: s.independence_group or s.slug for s in repository.list_sources(only_active=False)
    }

    counts = {key: sum(1 for s in report if s["status"] == key) for key in FLOW}
    # Bakım isteyen önce: duran, hata veren, onay bekleyen; akan ve kapalı sonda.
    order = ["red", "amber", "blocked", "green", "inactive"]
    report.sort(key=lambda s: (order.index(s["status"]), s["tier"], s["name"]))

    trouble = [
        f"{fmt.number(counts[key])} tanesi {text}"
        for key, text in (("red", "durdu"), ("amber", "hata veriyor"), ("blocked", "onay bekliyor"))
        if counts[key]
    ]
    says = (
        f"{fmt.number(len(report))} kaynaktan {fmt.number(counts['green'])} tanesi akıyor."
        if report
        else "Henüz kaynak tanımlı değil."
    )
    tabs = "".join(
        f'<button type="button"{current}{action_attrs("filter-sources", key)}>{text} {fmt.number(count)}</button>'
        for key, text, count, current in (
            ("all", "Tümü", len(report), ' aria-current="true"'),
            ("red", "Duran", counts["red"], ""),
            ("amber", "Hata veren", counts["amber"], ""),
            ("blocked", "Onay bekleyen", counts["blocked"], ""),
            ("green", "Akan", counts["green"], ""),
            ("inactive", "Kapalı", counts["inactive"], ""),
        )
    )
    listing = card(
        table(
            (
                ("Kaynak", ""),
                ("Akış", ""),
                ("Son başarı", ""),
                ("24 saat", "num"),
                ("Toplama izni", ""),
                ("Aç / kapat", ""),
            ),
            [_row(s, groups.get(str(s["slug"]), str(s["slug"]))) for s in report],
        )
        + '<p id="kaynak-yok" class="subtle" hidden>Bu arama ve filtreye uyan kaynak yok.</p>'
        + '<p class="subtle fine">Akış durumu tekniktir: veri geliyor mu, hata var mı. Katman (T1–T4) kaynağın '
        "türünü söyler, siyasi konumunu değil. Kaynağın haberciliği burada puanlanmaz.</p>",
        cls="sources-table",
    )
    add_link = card(
        '<form id="baglanti" class="row form-row"><div class="field"><label for="baglanti-url">Haber ya da gönderi '
        'adresi</label><input id="baglanti-url" name="url" type="url" required placeholder="https://" '
        'autocomplete="off"></div><button type="submit" class="btn primary">Bağlantıyı ekle</button></form>'
        '<p id="baglanti-durum" class="subtle" role="status" aria-live="polite"></p>'
        '<p class="subtle fine">Toplayıcının kaçırdığı haberi elle ekler. Web sayfası T3, sosyal gönderi T4 '
        "sayılır; yalnız sosyal gönderiye dayanan iddia en fazla “tek kaynaklı” olabilir.</p>",
        title="Elle bağlantı ekle",
    )
    body = f"""
{
        page_head(
            "Kaynak bakımı",
            lede=esc(f"{says} {', '.join(trouble) + '.' if trouble else 'Bakım isteyen kaynak yok.'}"),
            actions=button("Listeyi dosyadan eşitle", icon_name="refresh", action="source-sync"),
        )
    }
<div class="feed-toolbar-row source-tools"><div id="kaynak-suzgec" class="segment">{tabs}</div>
  {search_input("kaynak-ara", "Kaynak ya da yayın grubu ara…", action="search-sources")}</div>
<div class="stack"><div id="kaynaklar">{listing}</div>{add_link}{_source_quality_card()}</div>
"""
    return page(
        "Kaynak bakımı", body, active="/admin/sources-view", crumbs=crumbs, extra_js=_JS
    )
