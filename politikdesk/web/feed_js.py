"""Gündem sayfasının istemci betiği. Değerler `window.PD_FEED` içinden okunur (`feed.py`)."""

from __future__ import annotations

from typing import Final

FEED_JS: Final[str] = """
var F = window.PD_FEED;
var selectedIndex = -1;
var listBox = document.getElementById('cards');
var detailBox = document.getElementById('feed-detail');
var detailBody = document.getElementById('feed-detail-body');

function stored(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch (e) {}
  return null;
}

// Kayıtlı sıralama: adreste sıra yoksa son seçilen uygulanır.
(function(){
  var params = new URLSearchParams(location.search);
  var saved = stored('pd-feed-sort');
  if (params.has('sort') || !saved || saved === F.sort) return;
  if (['important', 'newest', 'updated'].indexOf(saved) === -1) return;
  params.set('sort', saved);
  location.replace(location.pathname + '?' + params.toString());
})();

// ── Görünüm ve süzgeçler ──
function applyView(compact) {
  listBox.classList.toggle('feed-compact', compact);
  var btn = document.getElementById('view-toggle');
  btn.setAttribute('aria-pressed', compact ? 'true' : 'false');
  document.getElementById('view-mode-label').textContent = compact ? 'Detaylı' : 'Kompakt';
}
window.pdToggleView = function() {
  var compact = !listBox.classList.contains('feed-compact');
  applyView(compact);
  stored('pd-feed-view', compact ? 'compact' : 'full');
};
applyView(stored('pd-feed-view') === 'compact');

function showFilters(open) {
  document.getElementById('feed-filters').hidden = !open;
  document.getElementById('feed-filter-toggle').setAttribute('aria-expanded', open ? 'true' : 'false');
}
// Süzgeç seçince sayfa yenilenir; panel açık kalsın ki ikinci süzgeç de seçilebilsin.
try { showFilters(sessionStorage.getItem('pd-feed-filters') === '1'); } catch (e) {}
function toggleFilters() {
  var open = document.getElementById('feed-filters').hidden;
  showFilters(open);
  try { sessionStorage.setItem('pd-feed-filters', open ? '1' : '0'); } catch (e) {}
}

window.pdApplyFilters = function() {
  var params = new URLSearchParams();
  var q = document.getElementById('feed-search').value.trim();
  var range = document.getElementById('filter-range').value;
  var src = document.getElementById('filter-source').value;
  if (F.sort !== 'important') params.set('sort', F.sort);
  if (F.filter !== 'all') params.set('f', F.filter);
  if (F.category !== 'all') params.set('category', F.category);
  if (F.region !== 'all') params.set('region', F.region);
  if (range !== 'all') params.set('range', range);
  if (src) params.set('source', src);
  if (q) params.set('q', q);
  if (F.limit !== 40) params.set('limit', F.limit);
  var tail = params.toString();
  location.href = '/feed' + (tail ? '?' + tail : '');
};

window.pdSearchFeed = function(el) {
  var val = window.pdFold(el.value);
  var rows = listBox.querySelectorAll('[data-search]');
  var visible = 0;
  rows.forEach(function(row) {
    var hit = !val || window.pdFold(row.dataset.search).indexOf(val) !== -1;
    row.style.display = hit ? '' : 'none';
    if (hit) visible++;
  });
  document.getElementById('feed-search-empty').style.display =
    (visible === 0 && rows.length > 0) ? '' : 'none';
  // Sıra görünen satırlara göredir; güncellenmezse X, C ve Enter başka habere uygulanır.
  syncIndex();
};
// Yazarken ekrandakiler süzülür, Enter bütün kayıtlarda arar.
document.getElementById('feed-search').addEventListener('keydown', function(e) {
  if (e.key === 'Enter') window.pdApplyFilters();
});

// ── Kısayol penceresi ──
var shortcutsOpener = null;
window.pdToggleShortcuts = function() {
  var modal = document.getElementById('shortcuts-modal');
  if (modal.classList.toggle('open')) {
    shortcutsOpener = document.activeElement;
    modal.querySelector('button').focus();
  } else if (shortcutsOpener) {
    shortcutsOpener.focus();
    shortcutsOpener = null;
  }
};
document.addEventListener('keydown', function(e) {
  var modal = document.getElementById('shortcuts-modal');
  if (!modal.classList.contains('open')) return;
  if (e.key === 'Escape') window.pdToggleShortcuts();
  if (e.key === 'Tab') e.preventDefault();  // pencerede tek düğme var
});

// ── Sağdaki ayrıntı ──
var detailCache = new Map();
var detailWanted = null;
var detailTab = 'facts';
var narrow = window.matchMedia('(max-width:1100px)');

function shownId() {
  var el = detailBody.querySelector('[data-detail-id]');
  return el ? el.dataset.detailId : null;
}
function showTab(name, focus) {
  detailBody.querySelectorAll('[role=tab]').forEach(function(tab) {
    var on = tab.id === 'tab-' + name;
    tab.setAttribute('aria-selected', on ? 'true' : 'false');
    tab.tabIndex = on ? 0 : -1;
    document.getElementById(tab.getAttribute('aria-controls')).hidden = !on;
    if (on && focus) tab.focus();
  });
}
detailBody.addEventListener('keydown', function(e) {
  if (e.target.getAttribute('role') !== 'tab') return;
  var order = ['facts', 'sources', 'tweet'];
  var step = {ArrowRight: 1, ArrowLeft: -1}[e.key];
  if (!step) return;
  e.preventDefault();
  detailTab = order[(order.indexOf(detailTab) + step + order.length) % order.length];
  showTab(detailTab, true);
});

function detailError(id) {
  var box = document.createElement('div');
  box.className = 'empty';
  var p = document.createElement('p');
  p.textContent = 'Haberin ayrıntısı alınamadı. Bağlantını kontrol edip yeniden dene.';
  var a = document.createElement('a');
  a.className = 'btn';
  a.href = '/event/' + encodeURIComponent(id);
  a.textContent = 'Olay sayfasını aç';
  box.append(p, a);
  detailBody.replaceChildren(box);
}
async function loadDetail(id, fresh) {
  detailWanted = id;
  // Yarım kalan önceki isteğin "yükleniyor" hâli yeni seçimin üstünde kalmasın.
  detailBox.removeAttribute('aria-busy');
  if (!fresh && shownId() === id) return;
  var html = fresh ? null : detailCache.get(id);
  if (!html) {
    detailBox.setAttribute('aria-busy', 'true');
    try {
      var r = await fetch('/feed/detail/' + encodeURIComponent(id));
      if (!r.ok) throw new Error(r.status);
      html = await r.text();
      detailCache.set(id, html);
    } catch (e) {
      if (detailWanted === id) { detailBox.removeAttribute('aria-busy'); if (!fresh) detailError(id); }
      return;
    }
    // Hızlı gezinmede geç gelen yanıt yeni seçimi ezmez.
    if (detailWanted !== id) return;
    detailBox.removeAttribute('aria-busy');
  }
  detailBody.innerHTML = html;
  detailBox.scrollTop = 0;
  showTab(detailTab, false);
}

// Dar ekranda ayrıntı tam ekran açılır; telefonun geri tuşu listeye döndürür.
function openSheet() {
  if (!narrow.matches || detailBox.classList.contains('open')) return;
  detailBox.classList.add('open');
  document.body.classList.add('detail-lock');
  history.pushState({pdDetail: true}, '');
  detailBox.querySelector('.detail-close').focus();
}
function hideSheet() {
  if (!detailBox.classList.contains('open')) return;
  detailBox.classList.remove('open');
  document.body.classList.remove('detail-lock');
  var row = selectedRow();
  if (row) row.querySelector('.h3 a').focus({preventScroll: true});
}
function closeSheet() {
  if (history.state && history.state.pdDetail) history.back();
  else hideSheet();
}
window.addEventListener('popstate', hideSheet);
narrow.addEventListener('change', function() { if (!narrow.matches) closeSheet(); });
document.addEventListener('keydown', function(e) {
  if (e.key === 'Escape' && detailBox.classList.contains('open')) closeSheet();
});

function rows() {
  return Array.from(listBox.querySelectorAll('[data-event-id]')).filter(function(el) {
    return el.style.display !== 'none';
  });
}
function selectedRow() { return listBox.querySelector('[data-event-id]:has(.is-selected)'); }
function syncIndex() { selectedIndex = rows().indexOf(selectedRow()); }
function markRow(row) {
  listBox.querySelectorAll('.feed-card').forEach(function(card) {
    var on = row !== null && row.contains(card);
    card.classList.toggle('is-selected', on);
    var link = card.querySelector('.h3 a');
    if (on) link.setAttribute('aria-current', 'true'); else link.removeAttribute('aria-current');
  });
}
var loadTimer = null;
function selectRow(list, index, viaKeys) {
  selectedIndex = index;
  var row = list[index];
  markRow(row);
  clearTimeout(loadTimer);
  if (viaKeys) {
    row.scrollIntoView({block: 'nearest'});
    loadTimer = setTimeout(function(){ loadDetail(row.dataset.eventId); }, 120);
  } else {
    loadDetail(row.dataset.eventId);
  }
}
listBox.addEventListener('click', function(e) {
  var link = e.target.closest('.h3 a');
  if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button) return;
  e.preventDefault();
  var list = rows();
  selectRow(list, list.indexOf(link.closest('[data-event-id]')), false);
  openSheet();
});

// ── Tweet üretimi ──
function el(tag, cls, text) {
  var node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
function drawDraft(box, eventId, angle, draftId, body) {
  box.replaceChildren();
  var state = el('p', 'tweet-state');
  state.append(el('span', 'badge strong', 'Tweet hazır'), el('span', 'subtle', 'Açı: ' + (F.angles[angle] || angle)));
  var paper = el('div', 'tweet-paper');
  var area = el('textarea', 'feed-tweet-textarea');
  area.readOnly = true;
  area.value = body;
  area.setAttribute('aria-label', 'Tweet taslağı');
  area.addEventListener('click', function(){ area.select(); });
  var foot = el('p', 'tweet-foot');
  foot.append(el('span', '', 'Her cümle bir iddiaya bağlı; doğruluk hükmü değildir'),
    el('span', '', body.length > 280 ? body.length + ' karakter, zincir' : body.length + ' / 280'));
  paper.append(area, foot);
  var actions = el('div', 'btn-row');
  var copy = el('button', 'btn primary', 'Kopyala');
  copy.type = 'button';
  copy.addEventListener('click', function(){ window.pdCopy(body, 'X Tweeti'); });
  var share = el('a', 'btn', "X'te paylaş");
  share.href = 'https://x.com/intent/tweet?text=' + encodeURIComponent(body);
  share.target = '_blank';
  share.rel = 'noopener noreferrer';
  actions.append(copy, share);
  var links = el('p', 'tweet-links');
  var studio = el('a', '', 'Stüdyoda düzenle');
  studio.href = '/draft/' + encodeURIComponent(draftId);
  var card = el('a', '', 'Görsel kartı aç');
  card.href = '/api/events/' + encodeURIComponent(eventId) + '/card.svg';
  card.target = '_blank';
  card.rel = 'noopener noreferrer';
  links.append(studio, card);
  box.append(state, paper, actions, links);
  box.dataset.hasDraft = 'true';
}
window.pdQuickDraft = async function(eventId, angle, btn) {
  var box = document.getElementById('tweet-box-' + eventId);
  if (!box) return;
  var label = btn.textContent;
  var buttons = box.querySelectorAll('button');
  buttons.forEach(function(b){ b.disabled = true; });
  btn.textContent = 'Hazırlanıyor…';
  try {
    var r = await fetch('/api/events/' + eventId + '/drafts', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({angle: angle})
    });
    if (!r.ok) throw new Error(await window.pdReason(r, 'Biraz sonra tekrar dene.'));
    var data = await r.json();
    if (data.is_grounded === false || (data.check && data.check.is_blocking)) {
      // Kapıdan geçmeyen metne paylaşım düğmesi çizilmez; düzeltme stüdyoda.
      window.pdToast('Taslak kanıt denetiminden geçmedi, stüdyoda açılıyor.');
      setTimeout(function(){ location.href = '/draft/' + encodeURIComponent(data.draft_id); }, 1200);
      return;
    }
    detailCache.delete(String(eventId));
    // Beklerken liste yenilendiyse panel yeniden çizilmiştir; sonuç eldeki kutuya yazılır.
    box = document.getElementById('tweet-box-' + eventId);
    if (box) drawDraft(box, eventId, angle, data.draft_id, data.body || '');
    window.pdToast('Tweet hazır.');
  } catch (e) {
    buttons.forEach(function(b){ b.disabled = false; });
    btn.textContent = label;
    window.pdToast('Tweet hazırlanamadı. ' + e.message);
  }
};

// ── Yeni gelişmeler: sayılır ve haber verilir, liste kendiliğinden kaymaz ──
async function pdCheckNew() {
  if (!F.since) return;
  try {
    var r = await fetch('/api/feed/check-new?since=' + encodeURIComponent(F.since)
      + (F.category !== 'all' ? '&category=' + encodeURIComponent(F.category) : '')
      + (F.region !== 'all' ? '&region=' + encodeURIComponent(F.region) : ''));
    if (!r.ok) return;
    var data = await r.json();
    var banner = document.getElementById('feed-new-banner');
    if (data.new_count > 0) {
      document.getElementById('feed-new-banner-text').textContent = data.new_count + ' yeni gelişmeyi göster';
    }
    banner.style.display = data.new_count > 0 ? 'flex' : 'none';
  } catch (e) {}
}
async function pdRefresh(highlightNew) {
  var note = document.getElementById('pd-refreshed');
  var params = new URLSearchParams({limit: F.limit, f: F.filter, sort: F.sort,
    category: F.category, region: F.region, range: F.range});
  if (F.source) params.set('source', F.source);
  if (F.query) params.set('q', F.query);
  try {
    var r = await fetch('/feed/cards?' + params.toString());
    if (!r.ok) throw new Error(r.status);
    var before = new Set(Array.from(listBox.querySelectorAll('[data-event-id]'), function(row){ return row.dataset.eventId; }));
    listBox.innerHTML = await r.text();
    if (highlightNew) {
      listBox.querySelectorAll('[data-event-id]').forEach(function(row) {
        if (!before.has(row.dataset.eventId)) row.querySelector('.feed-card').classList.add('card-new-highlight');
      });
    }
    // Sunucunun saati: istemci saati ileri olan makinede yeni olay hiç görünmezdi.
    F.since = r.headers.get('X-PD-Now') || F.since;
    document.getElementById('feed-new-banner').style.display = 'none';
    note.textContent = new Date().toLocaleTimeString('tr-TR', {hour: '2-digit', minute: '2-digit'}) + ' itibarıyla güncel';
    var search = document.getElementById('feed-search');
    if (search.value) window.pdSearchFeed(search);
    detailCache.clear();
    restoreSelection();
    // Kullanıcı panelde bir şey yazmıyor; açık haberin bilgisi de tazelenir.
    if (shownId()) loadDetail(shownId(), true);
  } catch (e) {
    note.textContent = 'Yenilenemedi, bağlantı yok. Liste son hâliyle duruyor.';
  }
}
function restoreSelection() {
  var id = shownId();
  var list = rows();
  selectedIndex = list.findIndex(function(row){ return row.dataset.eventId === id; });
  markRow(selectedIndex < 0 ? null : list[selectedIndex]);
}

// ── Kısayollar ──
window.pdKey('next-event', function() {
  var list = rows();
  if (list.length) selectRow(list, Math.min(selectedIndex + 1, list.length - 1), true);
});
window.pdKey('prev-event', function() {
  var list = rows();
  if (list.length) selectRow(list, Math.max(selectedIndex - 1, 0), true);
});
window.pdKey('draft-x', async function() {
  var row = rows()[selectedIndex];
  if (!row) return;
  clearTimeout(loadTimer);
  await loadDetail(row.dataset.eventId);
  openSheet();
  detailTab = 'tweet';
  showTab('tweet', false);
  var area = detailBody.querySelector('.feed-tweet-textarea');
  if (area) { area.focus(); area.select(); return; }
  var btn = detailBody.querySelector('.feed-tweet-box button');
  if (btn) btn.click();
});
window.pdKey('copy-selected', async function() {
  var row = rows()[selectedIndex];
  if (!row) return;
  clearTimeout(loadTimer);
  await loadDetail(row.dataset.eventId);
  var area = detailBody.querySelector('.feed-tweet-textarea');
  if (area && area.value) window.pdCopy(area.value, 'X Tweeti');
  else window.pdCopy(row.querySelector('.h3 a').textContent, 'Başlık');
});
window.pdKey('open-event', function() {
  var row = rows()[selectedIndex];
  if (row) location.href = row.querySelector('.h3 a').href;
});
window.pdKey('focus-search', function() {
  var input = document.getElementById('feed-search');
  input.focus();
  input.select();
});
window.pdKey('toggle-shortcuts', window.pdToggleShortcuts);

window.pdAction('toggle-view', window.pdToggleView);
window.pdAction('toggle-filters', toggleFilters);
window.pdAction('toggle-shortcuts', window.pdToggleShortcuts);
window.pdAction('search-feed', window.pdSearchFeed);
window.pdAction('apply-filters', window.pdApplyFilters);
window.pdAction('load-new-items', function(){ pdRefresh(true); });
window.pdAction('save-sort-pref', function(key){ stored('pd-feed-sort', key); });
window.pdAction('quick-draft', window.pdQuickDraft);
window.pdAction('detail-tab', function(name){ detailTab = name; showTab(name, false); });
window.pdAction('close-detail', closeSheet);
window.pdAction('refresh', function(){ pdRefresh(false); });
window.pdAction('shortcuts-backdrop', function(box, ev){ if (ev.target === box) window.pdToggleShortcuts(); });

restoreSelection();

if (window.EventSource) {
  try {
    var es = new EventSource('/api/feed/stream');
    ['feed_update', 'claims_update'].forEach(function(name) {
      es.addEventListener(name, function(){ if (!document.hidden) pdCheckNew(); });
    });
  } catch (e) {}
}
setInterval(function(){ if (!document.hidden) pdCheckNew(); }, F.refreshMs);
"""
