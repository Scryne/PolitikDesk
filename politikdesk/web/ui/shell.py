"""Sayfa kabuğu: sol menü, üst çubuk, içerik. Yönetim ekranları dahil bütün sayfalar kullanır.

Tema üç durumludur: koyu (varsayılan), açık, sistem. Seçim `localStorage`'da tutulur ve
`<head>` içindeki senkron betikle uygulanır; sonraya bırakılırsa sayfa bir kare yanlış
temada çizilir.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Final

from politikdesk.web.ui import keys
from politikdesk.web.ui.components import esc, script_json
from politikdesk.web.ui.css import stylesheet
from politikdesk.web.ui.icons import icon
from politikdesk.web.ui.nonce import nonce_attr
from politikdesk.web.ui.tokens import DARK

STATIC_BASE: Final[str] = "/static"

# (grup başlığı, ((href, etiket, ikon), ...))
NAV: Final[tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...]] = (
    (
        "Masa",
        (
            ("/feed", "Gündem", "feed"),
            ("/war-room", "Kumanda odası", "zap"),
            ("/briefing", "Brifingler", "briefing"),
            ("/archive", "Yayın arşivi", "archive"),
        ),
    ),
    (
        "Hafıza",
        (
            ("/promises", "Vaat takibi", "promise"),
            ("/accountability", "Hesap sor", "accountability"),
            ("/memory", "Siyasi hafıza", "clock"),
            ("/memory/compare", "Söylem karşılaştır", "filter"),
            ("/graph", "İlişki grafı", "graph"),
        ),
    ),
    (
        "Denetim",
        (
            ("/admin/", "Boru hattı", "pipeline"),
            ("/admin/review/", "Denetim kuyruğu", "review"),
            ("/admin/sources-view", "Kaynak bakımı", "link"),
            ("/admin/calendar/", "Beklenen gelişmeler", "calendar"),
            ("/admin/metrics", "Metrikler", "metrics"),
        ),
    ),
    (
        "Ayarlar",
        (("/onboarding/profile", "Editoryal kimlik", "identity"),),
    ),
)

# Menüde sayısı gösterilen ekranlar: `/api/nav-summary` yanıtındaki anahtar ve okunuşu.
NAV_COUNTS: Final[dict[str, tuple[str, str]]] = {
    "/admin/review/": ("review", "kayıt bekliyor"),
    "/admin/calendar/": ("expected", "yayın 48 saat içinde bekleniyor"),
}

# Yanıp sönmeyi önler: `<head>` içinde, stil dosyasından ÖNCE koşar. Sayfa koyu gelir
# (`<html data-theme="dark">`); betik yalnız kullanıcının kayıtlı seçimini uygular.
THEME_BOOT: Final[str] = (
    "(function(){try{var t=localStorage.getItem('pd-theme'),r=document.documentElement;"
    "if(t==='light')r.dataset.theme=t;else if(t==='system')delete r.dataset.theme;}"
    "catch(e){}})()"
)

# Uygulamanın işareti; `static/icon-*.svg` ile aynı çizim.
BRAND_MARK: Final[str] = (
    '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
    '<path fill="currentColor" d="M4 4h16v11H11l-5 5v-5H4z"/>'
    '<path fill="none" stroke="var(--color-bg)" stroke-width="1.7" stroke-linecap="round" '
    'd="M8 8h8M8 11.3h5"/></svg>'
)

# ── Eylem dağıtıcısı (Faz 7 / ADR-011) ──────────────────────────────────
#
# `onclick="pdX()"` özniteliklerinin yerini alır. CSP'de `'unsafe-inline'`
# kalktığı an satır içi öznitelik işleyicileri tarayıcı tarafından SESSİZCE
# çalıştırılmaz — nonce onları KURTARMAZ, çünkü nonce yalnızca `<script>`
# etiketine uygulanır. Bu yüzden hepsi buraya taşındı.
#
# ### Neden delegasyon, neden öğe başına addEventListener değil
#
# `feed.py::pdRefresh` canlı yenilemede `box.innerHTML = await r.text()` ile
# kart listesinin TAMAMINI değiştirir. Yükleme anında tek tek bağlanan
# dinleyiciler o değişimde kaybolurdu ve yenilemeden sonra hiçbir kart
# düğmesi çalışmazdı. `document` üzerinde tek bir dinleyici DOM değişse de
# ayakta kalır.
#
# ### Neden `window[isim]` değil, açık allowlist
#
# Eylem adını `window` üzerinde çözmek gerçek bir CSP bypass'ı açardı:
# `data-pd-click="eval"` + `data-pd-args='["...kod..."]'` yazabilen bir
# enjeksiyon, dağıtıcıyı kendi kodunu çalıştıran bir gadget'a çevirirdi.
# `pdActions` prototipsiz (`Object.create(null)`) bir kayıt defteridir;
# yalnızca `pdAction()` ile AÇIKÇA kaydedilmiş fonksiyonlar çağrılabilir.
# Prototipsiz olması `__proto__`/`constructor` gibi adların da boş dönmesini
# garanti eder.
#
# ### Argüman sözleşmesi
#
#     fn.apply(öğe, [...data-pd-args] + [öğe, olay])
#
# Yani veri argümanları önce, sonra öğenin kendisi, en sonda olay nesnesi.
# Bu sıra bilinçli seçildi: eski `pdFilterAcc('all', this)` çağrısı
# `('all', öğe, olay)` olur ve `function(filterKey, btn)` imzası HİÇ
# DEĞİŞMEDEN doğru argümanları alır. Fazla argüman JavaScript'te yok
# sayılır. Böylece 50 işleyici taşınırken tek bir fonksiyon gövdesi
# değiştirilmedi — regresyon yüzeyi işaretlemeyle sınırlı kaldı.
_DISPATCH_JS: Final[str] = """
window.pdActions = Object.create(null);
window.pdAction = function(name, fn){ window.pdActions[name] = fn; };
(function(){
  function dispatch(ev, attr){
    var target = ev.target;
    if (!target || typeof target.closest !== 'function') return;
    var el = target.closest('[' + attr + ']');
    if (!el) return;
    var fn = window.pdActions[el.getAttribute(attr)];
    if (typeof fn !== 'function') return;
    var args = [];
    var raw = el.getAttribute('data-pd-args');
    if (raw) {
      try { args = JSON.parse(raw); } catch (e) { return; }
      if (!Array.isArray(args)) return;
    }
    fn.apply(el, args.concat([el, ev]));
  }
  document.addEventListener('click', function(ev){ dispatch(ev, 'data-pd-click'); });
  document.addEventListener('input', function(ev){ dispatch(ev, 'data-pd-input'); });
  document.addEventListener('change', function(ev){ dispatch(ev, 'data-pd-change'); });
})();
"""

_THEME_JS: Final[str] = """
(function(){
  var root = document.documentElement;
  var btn  = document.getElementById('pd-theme');
  if (!btn) return;
  var ORDER = ['dark','light','system'];
  var LABEL = {system:'Tema: sistem', light:'Tema: açık', dark:'Tema: koyu'};
  function current(){ return root.dataset.theme || 'system'; }
  function paint(){
    var mode = current();
    btn.title = LABEL[mode] + ' — değiştirmek için tıkla';
    btn.setAttribute('aria-label', btn.title);
    btn.querySelectorAll('[data-mode]').forEach(function(el){
      el.hidden = el.dataset.mode !== mode;
    });
  }
  btn.addEventListener('click', function(){
    var next = ORDER[(ORDER.indexOf(current()) + 1) % ORDER.length];
    if (next === 'system') { delete root.dataset.theme; }
    else { root.dataset.theme = next; }
    try {
      localStorage.setItem('pd-theme', next);
    } catch (e) {}
    paint();
  });
  paint();
})();
// Bildirim kutusu sayfayla birlikte gelir (`#pd-toast`, role=status): canlı bölge
// sonradan eklenirse ekran okuyucu ilk mesajı okumaz.
window.pdToast = function(msg) {
  var t = document.getElementById('pd-toast');
  if (!t) return;
  var s = document.createElement('span');
  s.textContent = msg;
  t.replaceChildren(s);
  t.classList.add('show');
  clearTimeout(window._pdToastTimer);
  window._pdToastTimer = setTimeout(function(){ t.classList.remove('show'); },
    Math.max(2600, Math.min(8000, String(msg).length * 70)));
};
window.pdCopy = function(text, label) {
  var ok = function() { window.pdToast((label || 'Metin') + ' kopyalandı.'); };
  // Pano izni reddedilebilir (odaksız pencere, http adresi). Başarısızlık
  // sessiz kalırsa kullanıcı eski pano içeriğini yapıştırır.
  var legacy = function() {
    var active = document.activeElement;
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.cssText = 'position:fixed;top:0;opacity:0';
    document.body.appendChild(ta);
    ta.select();
    var done = false;
    try { done = document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(ta);
    if (active && active.focus) active.focus();
    if (done) ok();
    else window.pdToast('Kopyalanamadı. Metni seçip Ctrl+C ile kopyala.');
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(ok, legacy);
  } else {
    legacy();
  }
};

// Sunucudaki `turkce.fold_search` ile AYNI kural: dört "i" harfi (İ I ı i) tek
// harfe indirgenir. Bütün ekran içi aramalar bunu kullanır; düz `toLowerCase`
// "İstanbul"u "istanbul" aramasında bulamaz.
window.pdFold = function(s) {
  return String(s == null ? '' : s).replace(/[İIı]/g, 'i').toLowerCase().trim();
};

// Sunucunun reddi düz metin, nesne ya da doğrulama listesi olabilir.
window.pdReason = async function(r, fallback) {
  try {
    var d = (await r.json()).detail;
    if (typeof d === 'string') return d;
    if (d && typeof d.message === 'string') return d.message;
  } catch (e) {}
  return fallback;
};

// `prompt()`/`confirm()` yerine ürünün kendi penceresi. Söz, iptalde `null`,
// onayda metin (alan yoksa boş dizge) ile sonuçlanır.
window.pdAsk = function(opts) {
  return new Promise(function(resolve) {
    var dlg = document.getElementById('pd-ask');
    if (!dlg || dlg.open) { resolve(null); return; }
    var field = document.getElementById('pd-ask-field');
    var input = document.getElementById('pd-ask-input');
    document.getElementById('pd-ask-title').textContent = opts.title;
    document.getElementById('pd-ask-text').textContent = opts.text || '';
    document.getElementById('pd-ask-ok').textContent = opts.ok;
    field.hidden = !opts.label;
    document.getElementById('pd-ask-label').textContent = opts.label || '';
    input.value = '';
    dlg.returnValue = '';
    dlg.addEventListener('close', function() {
      resolve(dlg.returnValue === 'ok' ? input.value.trim() : null);
    }, {once: true});
    dlg.showModal();
  });
};

// Yazan düğmelerin ortak yolu: kilitle, gönder, hata olursa söyle ve kilidi aç.
window.pdPost = async function(btn, url, failText, payload, method) {
  btn.disabled = true;
  try {
    var opts = {method: method || 'POST'};
    if (payload !== undefined) {
      opts.headers = {'Content-Type': 'application/json'};
      opts.body = JSON.stringify(payload);
    }
    var r = await fetch(url, opts);
    if (r.ok) return r;
    window.pdToast(failText + ' ' + await window.pdReason(r, 'Sunucu ' + r.status + ' döndü.'));
  } catch (e) {
    window.pdToast(failText + ' Sunucuya ulaşılamadı.');
  }
  btn.disabled = false;
  return null;
};

// Kabuk düzeyindeki eylemler. `pdCopy` her ekranda kullanılıyor; `print` ve
// `select-all` ise eskiden satır içi tıklama özniteliğinde duran iki tek
// satırlık ifadeydi (window.print / this.select).
window.pdAction('copy', window.pdCopy);
window.pdAction('print', function(){ window.print(); });
window.pdAction('select-all', function(el){ el.select(); });
"""

# Kullanım izleme: sayfa açılışı + aktif olunduğunda 60 sn'de bir kalp atışı (F3-19).
# `sendBeacon` sayfa kapanırken de gider; `fetch` gitmezdi.
# Boşta bekleme (idle suppression): Son 65 saniyede kullanıcı etkileşimi
# yoksa heartbeat atılmaz; böylece arkada açık kalan sekmeler aktif dakika
# sayılmaz (Spec §13.3).
ACTIVITY_JS: Final[str] = """
(function(){
  var path = location.pathname;
  var eventId = document.body.dataset.eventId || null;
  var lastActive = Date.now();
  function onUserActive(){ lastActive = Date.now(); }
  ['mousemove','keydown','scroll','touchstart','click'].forEach(function(ev){
    window.addEventListener(ev, onUserActive, {passive:true});
  });
  document.addEventListener('visibilitychange', function(){
    if (!document.hidden) lastActive = Date.now();
  });
  function ping(kind, extra){
    var payload = Object.assign({kind:kind, path:path, event_id:eventId}, extra||{});
    var blob = new Blob([JSON.stringify(payload)], {type:'application/json'});
    if (navigator.sendBeacon) { navigator.sendBeacon('/api/activity', blob); }
  }
  ping(eventId ? 'event_open' : 'page_view');
  var t = setInterval(function(){
    if (!document.hidden && (Date.now() - lastActive < 65000)) {
      ping('heartbeat');
    }
  }, 60000);
  window.addEventListener('pagehide', function(){ clearInterval(t); });
  window.pdPing = ping;
  window.pdOpenedAt = Date.now();
})();
"""


# Menü sayıları ve kaynak durumu sayfadan SONRA gelir: her sayfanın açılışı bu sorguyu
# beklemez, sorgu düşerse sayfa etkilenmez. Okunamayan sayı hiç gösterilmez.
_NAV_SUMMARY_JS: Final[str] = """
(function(){
  var box = document.getElementById('pd-health');
  if (!box) return;
  async function load(){
    try {
      var r = await fetch('/api/nav-summary');
      if (!r.ok) return;
      var d = await r.json();
      document.querySelectorAll('[data-nav-count]').forEach(function(el){
        var n = d.counts[el.dataset.navCount];
        el.hidden = !n;
        if (!n) return;
        el.textContent = n;
        el.title = n + ' ' + el.dataset.navNote;
      });
      if (!d.sources.total) return;
      var meter = box.querySelector('meter');
      meter.max = d.sources.total;
      meter.value = d.sources.working;
      box.querySelector('b').textContent = d.sources.working;
      box.querySelector('[data-total]').textContent = d.sources.total;
      box.querySelector('small').textContent = d.sources.checked
        ? 'Son tarama ' + d.sources.checked : 'Henüz tarama yapılmadı';
      box.hidden = false;
    } catch (e) {}
  }
  load();
  setInterval(function(){ if (!document.hidden) load(); }, 120000);
})();
(function(){
  var clock = document.getElementById('pd-clock');
  if (!clock) return;
  function tick(){
    clock.textContent = new Date().toLocaleTimeString('tr-TR',
      {hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Istanbul'});
  }
  tick();
  setInterval(tick, 10000);
})();
"""


def _nav_link(href: str, label: str, icon_name: str, active: str) -> str:
    current = ' aria-current="page"' if href == active else ""
    count = ""
    if href in NAV_COUNTS:
        key, note = NAV_COUNTS[href]
        count = f'<b class="nav-count" data-nav-count="{key}" data-nav-note="{esc(note)}" hidden></b>'
    return (
        f'<a class="nav-item" href="{esc(href)}" aria-label="{esc(label)}"{current}>'
        f"{icon(icon_name, 18)}<span>{esc(label)}</span>{count}</a>"
    )


def _sidebar(active: str) -> str:
    """Sol menü. `aria-label` görünür etiketin aynısıdır (WCAG 2.5.3)."""
    from politikdesk.config import get_settings

    groups = "".join(
        f'<div class="nav-group"><p class="eyebrow">{esc(title)}</p>'
        + "".join(_nav_link(href, label, name, active) for href, label, name in items)
        + "</div>"
        for title, items in NAV
    )
    # Oturum yalnız belirteç tanımlıysa vardır; yoksa çıkılacak bir şey de yoktur.
    logout = (
        '<a class="side-logout" href="/logout">Oturumu kapat</a>'
        if get_settings().api_token
        else ""
    )
    return f"""<aside class="side" id="pd-sidebar">
  <div class="side-head">
    <a class="brand" href="/feed" aria-label="PolitikDesk, gündeme dön">
      <span class="brand-mark">{BRAND_MARK}</span>
      <span class="brand-name">PolitikDesk</span>
    </a>
  </div>
  <nav class="side-nav" aria-label="Ana gezinme">{groups}</nav>
  <div class="side-foot">
    <a class="side-health" id="pd-health" href="/admin/" hidden>
      <span><b></b> / <span data-total></span> kaynak çalışıyor</span>
      <meter min="0" aria-label="Çalışan kaynak"></meter>
      <small></small>
    </a>
    {logout}
  </div>
</aside>"""


def _crumbs(trail: tuple[tuple[str, str | None], ...]) -> str:
    """`((etiket, href|None), ...)`. Tek adımlı yol sayfa başlığını yineler, basılmaz."""
    if len(trail) < 2:
        return ""
    parts: list[str] = []
    for index, (label, href) in enumerate(trail):
        if index:
            parts.append('<span class="sep" aria-hidden="true">/</span>')
        if href:
            parts.append(f'<a href="{esc(href)}">{esc(label)}</a>')
        else:
            here = ' class="here" aria-current="page"' if index == len(trail) - 1 else ""
            parts.append(f"<span{here}>{esc(label)}</span>")
    return f'<nav class="crumbs" aria-label="Konum">{"".join(parts)}</nav>'


def _topbar(search: str = "") -> str:
    """Üst çubuk. `search` verilirse sayfanın kendi araması solda durur, palet küçülür."""
    menu_btn = (
        '<button class="btn ghost icon sm mobile-menu-btn" id="pd-menu-btn" type="button" '
        'aria-label="Menüyü aç" aria-controls="pd-sidebar" aria-expanded="false" title="Menü">'
        f'{icon("menu", 18)}</button>'
    )
    if search:
        palette = (
            '<button class="btn ghost sm topbar-palette" id="pd-cmd-btn" type="button" '
            'title="Bütün sayfalarda ve kayıtlarda ara (Ctrl+K)">'
            '<span>Her yerde ara</span><kbd class="shortcut-key">Ctrl + K</kbd></button>'
        )
    else:
        palette = (
            '<button class="topbar-search" id="pd-cmd-btn" type="button" '
            'title="Bütün sayfalarda ve kayıtlarda ara (Ctrl+K)">'
            f'{icon("search", 16)}<span>Sayfa, olay, kişi ya da kaynak ara</span>'
            '<kbd class="shortcut-key">Ctrl + K</kbd></button>'
        )
    theme_button = (
        '<button class="btn ghost icon sm" id="pd-theme" type="button" '
        'title="Tema" aria-label="Tema">'
        f'<span data-mode="system" hidden>{icon("system", 18)}</span>'
        f'<span data-mode="light" hidden>{icon("sun", 18)}</span>'
        f'<span data-mode="dark" hidden>{icon("moon", 18)}</span>'
        "</button>"
    )
    return (
        f'<header class="topbar">{menu_btn}{search}{palette}'
        '<span class="topbar-clock"><time id="pd-clock"></time></span>'
        f"{theme_button}</header>"
    )


# Paletin boşken gösterdiği gezinme listesi — `NAV`'dan TÜRETİLİR.
#
# Bu satır bir kopyayı siliyor: liste eskiden `_CMD_JS` içinde elle
# yazılmış 11 nesneydi. Nav'a bir sayfa eklendiğinde palette görünmüyor,
# nav'dan bir sayfa kalktığında palette kırık bağlantı olarak kalıyordu.
# İkisi de sessiz arızadır — kimse "palette eksik" diye şikâyet etmez,
# özelliğin var olduğunu bilmez.
#
# Sözleşme `web/search.py::SearchHit` ile aynı: {title, subtitle, href}.
# `group` alanı paletin grup başlığıdır ve sunucu tarafındaki arama da
# aynı başlıkları üretir; iki kaynak aynı ekranda buluştuğunda başlıklar
# tutmazsa kullanıcı iki ayrı "Sayfalar" grubu görürdü.
@lru_cache(maxsize=1)
def _nav_items_js() -> str:
    # Geç içe aktarma: `web.search` bu modülün `NAV`ını okur, bu modül de
    # onun `page_hits`ini. Modül düzeyinde içe aktarılsaydı döngü olurdu.
    from politikdesk.web.search import page_hits

    items = [hit.as_dict() for hit in page_hits()]
    return f"window.pdNavItems = {script_json(items)};\n"


_CMD_PALETTE_HTML = """
<div id="pd-cmd-dialog" class="cmd-backdrop" role="dialog" aria-modal="true" aria-label="Komuta Paleti">
  <div class="cmd-box">
    <div class="cmd-header">
      """ + icon("search", 18) + """
      <label class="sr" for="pd-cmd-input">Sayfa, olay, aktör, iddia, kaynak veya gösterge ara</label>
      <input type="text" id="pd-cmd-input" class="cmd-input" autocomplete="off" spellcheck="false"
             role="combobox" aria-expanded="true" aria-autocomplete="list" aria-controls="pd-cmd-body"
             placeholder="Sayfa, olay, aktör, iddia, kaynak, gösterge ara…">
      <kbd class="shortcut-key">Esc</kbd>
    </div>
    <div id="pd-cmd-body" class="cmd-body" role="listbox" aria-label="Arama sonuçları"></div>
    <div class="cmd-footer">
      <span>↑↓ ile gezin, ↵ ile seç</span>
      <span>En az 2 harf</span>
    </div>
  </div>
</div>
"""

# Açıklama metni `aria-describedby` ile okunur; `<dialog>` odak tuzağını ve Esc'yi
# tarayıcıdan alır.
_ASK_HTML = """
<dialog id="pd-ask" class="ask" aria-labelledby="pd-ask-title" aria-describedby="pd-ask-text">
  <form method="dialog">
    <h2 class="h3" id="pd-ask-title"></h2>
    <p id="pd-ask-text" class="subtle"></p>
    <div class="field" id="pd-ask-field">
      <label for="pd-ask-input" id="pd-ask-label"></label>
      <textarea id="pd-ask-input" rows="3" maxlength="500"></textarea>
    </div>
    <div class="btn-row">
      <button class="btn" type="submit" value="" formnovalidate>Vazgeç</button>
      <button class="btn primary" type="submit" value="ok" id="pd-ask-ok">Onayla</button>
    </div>
  </form>
</dialog>
"""

_CMD_JS = """
(function(){
  var dialog = document.getElementById('pd-cmd-dialog');
  var input = document.getElementById('pd-cmd-input');
  var body = document.getElementById('pd-cmd-body');
  var btn = document.getElementById('pd-cmd-btn');
  if (!dialog || !input || !body) return;

  // Boş paletin gösterdiği gezinme listesi. SUNUCUDAN gelir
  // (`window.pdNavItems`, `shell.NAV`'dan türetilir). Bir dönem burada
  // elle yazılmış 11 satırlık bir kopya duruyordu; nav'a eklenen sayfa
  // palette görünmüyordu ve kimse fark etmiyordu.
  var DEFAULT_ITEMS = window.pdNavItems || [];

  var pdFold = window.pdFold;
  var opener = null;

  // Odak girişte kalır, seçili satır `aria-activedescendant` ile duyurulur.
  function mark(item){
    body.querySelectorAll('.cmd-item').forEach(function(el){
      var on = el === item;
      el.classList.toggle('selected', on);
      el.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    if (item) {
      input.setAttribute('aria-activedescendant', item.id);
      item.scrollIntoView({ block: 'nearest' });
    } else {
      input.removeAttribute('aria-activedescendant');
    }
  }

  function openDialog(){
    opener = document.activeElement;
    dialog.classList.add('open');
    input.value = '';
    renderItems(DEFAULT_ITEMS);
    input.focus();  // gecikince ilk harfler sayfanın kısayollarına düşüyordu
  }

  function closeDialog(){
    dialog.classList.remove('open');
    if (opener && opener.focus) opener.focus();
    opener = null;
  }

  if (btn) btn.addEventListener('click', openDialog);

  window.addEventListener('keydown', function(e){
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      dialog.classList.contains('open') ? closeDialog() : openDialog();
    } else if (e.key === 'Escape' && dialog.classList.contains('open')) {
      closeDialog();
    }
  });

  dialog.addEventListener('click', function(e){
    if (e.target === dialog) closeDialog();
  });

  function emptyMessage(text){
    var box = document.createElement('div');
    box.className = 'cmd-empty';
    box.textContent = text;
    body.replaceChildren(box);
    mark(null);
  }

  function renderItems(items){
    if (!items.length) {
      emptyMessage('Eşleşen kayıt yok. Aktör, olay, iddia, kaynak veya gösterge adı deneyin.');
      return;
    }
    var frag = document.createDocumentFragment();
    var currentGroup = '';
    items.forEach(function(item, idx){
      if (item.group && item.group !== currentGroup) {
        currentGroup = item.group;
        var grp = document.createElement('div');
        grp.className = 'cmd-group-label';
        grp.textContent = currentGroup;
        frag.appendChild(grp);
      }
      var a = document.createElement('a');
      a.className = 'cmd-item';
      a.id = 'pd-cmd-opt-' + idx;
      a.tabIndex = -1;
      a.setAttribute('role', 'option');
      a.href = item.href;
      // innerHTML DEĞİL: `item.title` aktör ve iddia aramasında
      // veritabanından gelir ve o metinler NER/LLM ile DIŞ KAYNAKLI
      // makale gövdesinden çıkarılır. Kaynağı güvenilmez bir dizeyi
      // innerHTML'e vermek saklı XSS'tir.
      var left = document.createElement('div');
      left.className = 'cmd-item-left';
      var titleEl = document.createElement('span');
      titleEl.textContent = item.title;
      left.appendChild(titleEl);
      a.appendChild(left);
      if (item.subtitle) {
        var hintEl = document.createElement('span');
        hintEl.className = 'cmd-item-hint';
        hintEl.textContent = item.subtitle;
        a.appendChild(hintEl);
      }
      a.addEventListener('click', closeDialog);
      frag.appendChild(a);
    });
    body.replaceChildren(frag);
    mark(body.querySelector('.cmd-item'));
  }

  // Sunucudaki aramanın en son hangi harf dizisi için istendiği. Ağdan
  // geç dönen bir yanıt, kullanıcının o sırada yazdığı YENİ sorgunun
  // sonucunu ezmemeli — yoksa hızlı yazan biri kendi sorgusunun değil
  // iki harf öncesinin sonuçlarını görür.
  var inFlightFor = '';
  var searchTimer = null;

  input.addEventListener('input', function(){
    var q = input.value.trim();
    if (!q) { inFlightFor = ''; renderItems(DEFAULT_ITEMS); return; }

    // Anında geri bildirim: sayfa listesi istemcide filtrelenir, ağ
    // beklenmez. Sunucu yanıtı gelince yerini tam sonuç listesine bırakır.
    var needle = pdFold(q);
    var local = DEFAULT_ITEMS.filter(function(i){
      return pdFold(i.title).indexOf(needle) !== -1;
    });
    renderItems(local);

    clearTimeout(searchTimer);
    if (q.length < 2) { inFlightFor = ''; return; }
    searchTimer = setTimeout(function(){
      inFlightFor = q;
      // Tek uç, tek sözleşme: {results: [{kind, group, title, subtitle, href}]}.
      // Türe göre ayrı uç ve ayrı okuma kodu, D-02'deki sessiz arızanın
      // yedi kopyası olurdu (gerekçe: politikdesk/web/search.py başlığı).
      fetch('/api/search?q=' + encodeURIComponent(q))
        .then(function(r){ return r.ok ? r.json() : null; })
        .then(function(data){
          if (!data || inFlightFor !== q) return;
          if (!data.results || !data.results.length) {
            if (!local.length) emptyMessage('“' + q + '” ile eşleşen kayıt yok.');
            return;
          }
          renderItems(data.results);
        })
        .catch(function(){
          // Ağ düştüyse istemcide filtrelenmiş gezinme listesi ekranda
          // KALIR; palet gezinme aracı olmaya devam eder.
        });
    }, 150);
  });

  input.addEventListener('keydown', function(e){
    // Pencere açıkken Tab arkadaki sayfaya kaçmaz.
    if (e.key === 'Tab') { e.preventDefault(); return; }
    var items = body.querySelectorAll('.cmd-item');
    if (!items.length) return;
    var selected = body.querySelector('.cmd-item.selected');
    var idx = Array.prototype.indexOf.call(items, selected);

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      mark(items[(idx + 1) % items.length]);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      mark(items[(idx - 1 + items.length) % items.length]);
    } else if (e.key === 'Enter') {
      if (selected) {
        e.preventDefault();
        selected.click();
      }
    }
  });
})();
"""


_DRAWER_JS: Final[str] = """
(function(){
  var menuBtn = document.getElementById('pd-menu-btn');
  var side = document.getElementById('pd-sidebar');
  var backdrop = document.getElementById('pd-side-backdrop');
  if (!menuBtn || !side || !backdrop) return;

  function openDrawer(){
    side.classList.add('open');
    backdrop.classList.add('open');
    menuBtn.setAttribute('aria-expanded', 'true');
    var first = side.querySelector('.nav-item[aria-current]') || side.querySelector('a');
    if (first) first.focus();
  }
  function closeDrawer(){
    side.classList.remove('open');
    backdrop.classList.remove('open');
    menuBtn.setAttribute('aria-expanded', 'false');
    if (side.contains(document.activeElement)) menuBtn.focus();
  }

  menuBtn.addEventListener('click', function(){
    side.classList.contains('open') ? closeDrawer() : openDrawer();
  });
  backdrop.addEventListener('click', closeDrawer);
  window.addEventListener('keydown', function(e){
    if (e.key === 'Escape' && side.classList.contains('open')) closeDrawer();
  });
})();
"""


def page(
    title: str,
    body: str,
    *,
    active: str = "",
    crumbs: tuple[tuple[str, str | None], ...] = (),
    extra_js: str = "",
    body_attrs: str = "",
    search: str = "",
    detail: str = "",
) -> str:
    """Sayfayı ortak kabuğa sarar.

    `title` tarayıcı sekmesindedir; sayfanın görünen H1'i `body` içindedir
    (`components.page_head`). `search` üst çubuktaki sayfaya özel arama,
    `detail` sağdaki ayrıntı sütunudur (`<aside class="detail">`).
    """
    from config.election_mode import banner

    trail = crumbs or ((title, None),)
    # `_DISPATCH_JS` EN BAŞTA: kayıt defterini (`window.pdAction`) o kurar,
    # sonraki her blok ona eylem kaydeder. Sıra bozulursa kayıtlar
    # `undefined is not a function` ile düşer.
    #
    # Kısayol tablosu (Faz 8.3) `active` rotasından OTOMATİK gelir. Sayfa
    # modülü kendi tablosunu yazmaz — yazabilseydi sözleşme yine ikiye
    # bölünürdü. Tablo dağıtıcıdan ÖNCE gelir; dağıtıcı onu okur.
    _SW_REGISTER_JS = (
        "if('serviceWorker' in navigator){window.addEventListener('load',function(){"
        "navigator.serviceWorker.register('/static/sw.js',{scope:'/'}).catch(function(){});});}"
    )

    scripts = "\n".join(
        part
        for part in (
            _DISPATCH_JS,
            _SW_REGISTER_JS,
            keys.keymap_js(active),
            keys.DISPATCH_JS,
            _THEME_JS,
            _DRAWER_JS,
            _nav_items_js(),
            _CMD_JS,
            _NAV_SUMMARY_JS,
            extra_js,
        )
        if part
    )
    # Bu isteğin nonce'u. Her iki `<script>` etiketi de AYNI değeri taşır ve
    # o değer yanıtın CSP başlığındakiyle birebir aynıdır.
    nonce = nonce_attr()
    election = banner()
    election_html = (
        f'<div style="margin-bottom:var(--space-6)">{election}</div>' if election else ""
    )

    return f"""<!doctype html>
<html lang="tr" data-theme="dark"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="{DARK["color-bg"]}">
<link rel="manifest" href="{STATIC_BASE}/manifest.webmanifest">
<link rel="icon" type="image/svg+xml" href="{STATIC_BASE}/icon-192.svg">
<link rel="apple-touch-icon" href="{STATIC_BASE}/icon-192.svg">
<title>{esc(title)} · PolitikDesk</title>
<script{nonce}>{THEME_BOOT}</script>
<style>{stylesheet(STATIC_BASE)}</style>
</head>
<body{body_attrs}>
<a class="sr" href="#main">İçeriğe atla</a>
<div class="side-backdrop" id="pd-side-backdrop" aria-hidden="true"></div>
<div class="app{" has-detail" if detail else ""}">
{_sidebar(active)}
<div class="main">
{_topbar(search)}
<main class="content" id="main" tabindex="-1">{_crumbs(trail)}{election_html}{body}</main>
</div>
{detail}
</div>
{_CMD_PALETTE_HTML}
{_ASK_HTML}
<div class="toast" id="pd-toast" role="status" aria-live="polite"></div>
<script{nonce}>{scripts}</script>
</body></html>"""

