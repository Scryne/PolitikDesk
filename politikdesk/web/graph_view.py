"""Etkileşimli Siyasi İlişki ve İstihbarat Grafiği (Roadmap Faz 4.2 / Görselleştirme).

Aktörler, olaylar, vaatler, göstergeler ve çelişkiler arasındaki deterministik
ilişkileri (`event_relations`, `stance_shifts`, `entities`) görselleştirir.

⛔ MİMARİ KURAL: Graf verisi deterministiktir. LLM çağırmaz.
"""

from __future__ import annotations

import urllib.parse
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

from politikdesk.db import connection
from politikdesk.observability import get_logger
from politikdesk.political_memory import shift_store
from politikdesk.web.ui import (
    ACTIVITY_JS,
    action_attrs,
    button,
    card,
    cell,
    esc,
    kpi,
    page,
    page_head,
    table,
)
from politikdesk.web.ui import format as fmt
from politikdesk.web.ui.components import relation_label

log = get_logger(__name__)

router = APIRouter(tags=["web"])

SHIFT_LABELS = {
    "reversal": "Zıt beyan",
    "broken_promise": "Tutulmayan vaat",
    "numeric_divergence": "Sayısal sapma",
    "policy_pivot": "Politika değişimi",
}


def _maybe_float(value: Any) -> float | None:
    """Ölçülmemiş güven uydurulmaz; boş kalır."""
    return None if value is None else float(value)


def get_graph_data(
    *,
    limit_nodes: int = 45,
    relation_type: str | None = None,
) -> dict[str, Any]:
    """Deterministik olay ve siyasi ilişki grafı verilerini derler."""
    nodes_dict: dict[str, dict[str, Any]] = {}
    links: list[dict[str, Any]] = []

    # Token ADI gider, değeri değil: tuval rengi çizerken çözer ve açık temada da
    # doğru renk çıkar (koyu temanın hex'i gömülüydü).
    color_actor = "var(--color-chart-1)"
    color_earlier = "var(--color-chart-2)"
    color_later = "var(--color-chart-3)"
    color_event = "var(--color-accent)"
    color_contra = "var(--color-contra)"
    color_strong = "var(--color-strong)"
    color_muted = "var(--color-fg-muted)"

    # ⛔ ADR-010 yayın kapısı burada da geçerlidir: graf tabloyu doğrudan okuyordu ve
    # yayından çekilen isnatların açık kalmış eski kayıtlarını gösterebiliyordu.
    want_shifts = shift_store.PUBLISH_GATE_OPEN and (
        relation_type is None or relation_type in SHIFT_LABELS
    )
    want_relations = relation_type not in SHIFT_LABELS

    shifts: list[dict[str, Any]] = []
    relations: list[dict[str, Any]] = []
    with connection() as conn, conn.cursor() as cur:
        if want_shifts:
            cur.execute(
                """
                SELECT s.id, s.actor_name, s.shift_type, s.topic_or_metric,
                       s.earlier_event_id, s.earlier_event_title,
                       s.later_event_id, s.later_event_title,
                       s.time_span_days, s.confidence, s.status
                  FROM stance_shifts s
                 WHERE s.status = 'open' AND (%s::text IS NULL OR s.shift_type = %s)
                 ORDER BY s.id DESC
                 LIMIT %s
                """,
                (relation_type, relation_type, limit_nodes),
            )
            shifts = [dict(r) for r in cur.fetchall()]

        if want_relations:
            cur.execute(
                """
                SELECT er.from_event_id, er.to_event_id, er.relation, er.status,
                       er.similarity, e1.title AS from_title, e2.title AS to_title
                  FROM event_relations er
                  JOIN events e1 ON e1.id = er.from_event_id
                  JOIN events e2 ON e2.id = er.to_event_id
                 WHERE %s::text IS NULL OR er.relation = %s
                 ORDER BY er.from_event_id DESC
                 LIMIT %s
                """,
                (relation_type, relation_type, limit_nodes),
            )
            relations = [dict(r) for r in cur.fetchall()]

    for s in shifts:
        actor_name = s["actor_name"]
        actor_node_id = f"actor:{actor_name}"
        if actor_node_id not in nodes_dict:
            nodes_dict[actor_node_id] = {
                "id": actor_node_id,
                "label": actor_name,
                "type": "actor",
                "group": "Siyasi Aktör",
                "color": color_actor,
                "size": 16,
                "href": f"/memory/{urllib.parse.quote(actor_name)}",
            }

        e1_id = f"event:{s['earlier_event_id']}"
        e2_id = f"event:{s['later_event_id']}"

        if e1_id not in nodes_dict:
            nodes_dict[e1_id] = {
                "id": e1_id,
                "event_id": s["earlier_event_id"],
                "label": s["earlier_event_title"][:40] + ("…" if len(s["earlier_event_title"]) > 40 else ""),
                "full_title": s["earlier_event_title"],
                "type": "event",
                "group": "Geçmiş Beyan/Olay",
                "color": color_earlier,
                "size": 12,
                "href": f"/event/{s['earlier_event_id']}",
            }

        if e2_id not in nodes_dict:
            nodes_dict[e2_id] = {
                "id": e2_id,
                "event_id": s["later_event_id"],
                "label": s["later_event_title"][:40] + ("…" if len(s["later_event_title"]) > 40 else ""),
                "full_title": s["later_event_title"],
                "type": "event",
                "group": "Güncel İcraat/Beyan",
                "color": color_later,
                "size": 12,
                "href": f"/event/{s['later_event_id']}",
            }

        # Aktör -> Olay bağları
        links.append({
            "source": actor_node_id,
            "target": e1_id,
            "relation": "stated",
            "label": "Geçmiş Beyan",
            "color": color_muted,
            "dashed": True,
        })
        links.append({
            "source": actor_node_id,
            "target": e2_id,
            "relation": "stated",
            "label": "Son Beyan",
            "color": color_muted,
            "dashed": True,
        })

        # Olay1 <-> Olay2 Zıtlık Bağı
        shift_label = SHIFT_LABELS.get(s["shift_type"], s["shift_type"])
        links.append({
            "source": e1_id,
            "target": e2_id,
            "relation": s["shift_type"],
            "label": f"{shift_label} ({s['time_span_days']} gün)",
            "color": color_contra,
            "dashed": False,
            "confidence": _maybe_float(s["confidence"]),
        })

    for r in relations:
        e_from = f"event:{r['from_event_id']}"
        e_to = f"event:{r['to_event_id']}"

        if e_from not in nodes_dict:
            nodes_dict[e_from] = {
                "id": e_from,
                "event_id": r["from_event_id"],
                "label": r["from_title"][:38] + ("…" if len(r["from_title"]) > 38 else ""),
                "full_title": r["from_title"],
                "type": "event",
                "group": "Gelişme",
                "color": color_event,
                "size": 11,
                "href": f"/event/{r['from_event_id']}",
            }

        if e_to not in nodes_dict:
            nodes_dict[e_to] = {
                "id": e_to,
                "event_id": r["to_event_id"],
                "label": r["to_title"][:38] + ("…" if len(r["to_title"]) > 38 else ""),
                "full_title": r["to_title"],
                "type": "event",
                "group": "Gelişme",
                "color": color_event,
                "size": 11,
                "href": f"/event/{r['to_event_id']}",
            }

        # "Aynı akış / güncelleme" olgudur; vaat ve çelişki ilişkisi doğrulanmadıysa olasıdır.
        uncertain = r["relation"] in ("contradicts", "fails", "fulfils")
        rel_color = color_event
        if r["relation"] in ("contradicts", "fails"):
            rel_color = color_contra
        elif r["relation"] in ("fulfils", "supports"):
            rel_color = color_strong

        links.append({
            "source": e_from,
            "target": e_to,
            "relation": r["relation"],
            "label": relation_label(r["relation"])
            + ("" if r.get("status") == "verified" or not uncertain else " (olası)"),
            "color": rel_color,
            "dashed": False,
            "confidence": _maybe_float(r["similarity"]),
            "status": r.get("status"),
        })

    nodes_list = list(nodes_dict.values())
    return {
        "nodes": nodes_list,
        "links": links,
        "stats": {
            "node_count": len(nodes_list),
            "link_count": len(links),
            "shift_count": len(shifts),
        },
    }


@router.get("/api/graph/data")
def graph_data_endpoint(
    limit: int = Query(45, ge=10, le=150),
    relation: str | None = None,
) -> dict[str, Any]:
    """Etkileşimli ağ grafiği için düğüm ve kenar JSON verisi."""
    return get_graph_data(limit_nodes=limit, relation_type=relation)


_GRAPH_JS = """
(function(){
  var canvas = document.getElementById('pd-graph-canvas');
  var ctx = canvas ? canvas.getContext('2d') : null;
  var width = 960;
  var height = 580;
  var scale = 1.0;
  var panX = 0;
  var panY = 0;
  var isDragging = false;
  var startX, startY;
  var selectedNode = null;
  var simNodes = [];
  var simLinks = [];

  function initSimulation(data) {
    var nodeMap = {};
    simNodes = data.nodes.map(function(n, i){
      var angle = (i / data.nodes.length) * 2 * Math.PI;
      var radius = 180 + (i % 3) * 60;
      var node = {
        id: n.id,
        label: n.label,
        full_title: n.full_title || n.label,
        type: n.type,
        group: n.group,
        color: n.color,
        size: n.size || 12,
        href: n.href,
        x: width / 2 + Math.cos(angle) * radius,
        y: height / 2 + Math.sin(angle) * radius,
        vx: 0,
        vy: 0
      };
      nodeMap[n.id] = node;
      return node;
    });

    simLinks = data.links.map(function(l){
      return {
        source: nodeMap[l.source] || l.source,
        target: nodeMap[l.target] || l.target,
        relation: l.relation,
        label: l.label,
        color: l.color || 'var(--color-border-strong)',
        dashed: !!l.dashed
      };
    }).filter(function(l){
      return l.source && l.target && typeof l.source === 'object' && typeof l.target === 'object';
    });

    for (var iter = 0; iter < 50; iter++) {
      stepPhysics();
    }
    render();
  }

  function stepPhysics() {
    var k = 0.05;
    // Etiketli düğümler 120 px yayla üst üste biniyordu; yay ve itme açıldı.
    var repulse = 6000;
    for (var i = 0; i < simNodes.length; i++) {
      for (var j = i + 1; j < simNodes.length; j++) {
        var dx = simNodes[j].x - simNodes[i].x;
        var dy = simNodes[j].y - simNodes[i].y;
        var dist = Math.sqrt(dx*dx + dy*dy) || 1;
        if (dist < 300) {
          var f = repulse / (dist * dist);
          var fx = (dx / dist) * f;
          var fy = (dy / dist) * f;
          simNodes[i].x -= fx;
          simNodes[i].y -= fy;
          simNodes[j].x += fx;
          simNodes[j].y += fy;
        }
      }
    }
    for (var l = 0; l < simLinks.length; l++) {
      var s = simLinks[l].source;
      var t = simLinks[l].target;
      var ldx = t.x - s.x;
      var ldy = t.y - s.y;
      var ldist = Math.sqrt(ldx*ldx + ldy*ldy) || 1;
      var spring = (ldist - 170) * k;
      var sfx = (ldx / ldist) * spring;
      var sfy = (ldy / ldist) * spring;
      s.x += sfx;
      s.y += sfy;
      t.x -= sfx;
      t.y -= sfy;
    }
    for (var m = 0; m < simNodes.length; m++) {
      simNodes[m].x += (width/2 - simNodes[m].x) * 0.015;
      simNodes[m].y += (height/2 - simNodes[m].y) * 0.015;
    }
  }

  // Canvas `var(--x)` anlamaz: geçersiz renk sessizce yok sayılır ve bir önceki
  // renk kalır. Düğüm adları bu yüzden düğümün mavisiyle çiziliyor, koyu temada
  // zemine gömülüyordu (2026-11-13 denetimi). Değişken çizim anında çözülür.
  function cssColor(value) {
    if (!value || value.indexOf('var(') !== 0) return value;
    var name = value.slice(4, -1).trim();
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || 'gray';
  }

  // Ad; sağ, sol, alt, üst sırasıyla başka bir ada ya da düğüme çarpmayan yere yazılır.
  function labelSpot(n, w, placed) {
    var gap = n.size + 5;
    var spots = [[n.x + gap, n.y + 4], [n.x - gap - w, n.y + 4],
      [n.x - w / 2, n.y + gap + 11], [n.x - w / 2, n.y - gap - 2]];
    var left = -panX / scale, right = (width - panX) / scale;
    var free = spots.find(function(s) {
      if (s[0] < left || s[0] + w > right) return false;
      return !placed.some(function(b) {
        return s[0] < b[2] && s[0] + w > b[0] && s[1] - 11 < b[3] && s[1] + 4 > b[1];
      });
    }) || spots[0];
    placed.push([free[0], free[1] - 11, free[0] + w, free[1] + 4]);
    return free;
  }

  // Tuval, yazı tipi inmeden çizilirse sistem yazısında kalır.
  document.fonts.ready.then(function() { render(); });

  function render() {
    if (!ctx || !simNodes.length) return;
    var family = getComputedStyle(document.body).fontFamily;
    var fg = cssColor('var(--color-fg)');
    var fgMuted = cssColor('var(--color-fg-muted)');
    var halo = cssColor('var(--color-surface-sunken)');
    ctx.clearRect(0, 0, width, height);
    ctx.save();
    ctx.translate(panX, panY);
    ctx.scale(scale, scale);

    var edgeLabels = [];
    // 1. Kenarlar (Links)
    for (var i = 0; i < simLinks.length; i++) {
      var link = simLinks[i];
      ctx.beginPath();
      ctx.strokeStyle = cssColor(link.color);
      ctx.lineWidth = (link.relation === 'reversal' || link.relation === 'contradicts') ? 2 : 1.2;
      if (link.dashed) {
        ctx.setLineDash([4, 4]);
      } else {
        ctx.setLineDash([]);
      }
      ctx.moveTo(link.source.x, link.source.y);
      ctx.lineTo(link.target.x, link.target.y);
      ctx.stroke();

      if (link.label && scale > 0.75) {
        var mx = (link.source.x + link.target.x) / 2;
        var my = (link.source.y + link.target.y) / 2;
        edgeLabels.push([link.label, mx, my]);
      }
    }

    // 2. Düğümler (Nodes)
    var placed = simNodes.map(function(n) {
      return [n.x - n.size, n.y - n.size, n.x + n.size, n.y + n.size];
    });
    for (var j = 0; j < simNodes.length; j++) {
      var n = simNodes[j];
      var isSel = selectedNode && selectedNode.id === n.id;
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.size + (isSel ? 4 : 0), 0, 2 * Math.PI);
      ctx.fillStyle = cssColor(n.color);
      ctx.fill();
      ctx.lineWidth = isSel ? 3 : 1.5;
      ctx.strokeStyle = isSel ? fg : halo;
      ctx.stroke();

      ctx.font = (n.type === 'actor' ? '600 13px ' : '12px ') + family;
      var spot = labelSpot(n, ctx.measureText(n.label).width, placed);
      ctx.lineWidth = 3;
      ctx.strokeStyle = halo;
      ctx.strokeText(n.label, spot[0], spot[1]);
      ctx.fillStyle = fg;
      ctx.fillText(n.label, spot[0], spot[1]);
    }

    // 3. Bağ adları en son: düğüm adının üstüne binecek olan yazılmaz, seçince yanda okunur.
    ctx.font = '11px ' + family;
    edgeLabels.forEach(function(e) {
      var w = ctx.measureText(e[0]).width;
      var spot = [[6, 4], [-w - 6, 4], [6, -12], [-w - 6, 18]].map(function(d) {
        return [e[1] + d[0], e[2] + d[1]];
      }).find(function(s) {
        return !placed.some(function(b) {
          return s[0] < b[2] && s[0] + w > b[0] && s[1] - 10 < b[3] && s[1] + 3 > b[1];
        });
      });
      if (!spot) return;
      placed.push([spot[0], spot[1] - 10, spot[0] + w, spot[1] + 3]);
      ctx.lineWidth = 3;
      ctx.strokeStyle = halo;
      ctx.strokeText(e[0], spot[0], spot[1]);
      ctx.fillStyle = fgMuted;
      ctx.fillText(e[0], spot[0], spot[1]);
    });
    ctx.restore();
  }

  // Tuval ekran pikselinde ölçülür: CSS ile ölçeklenen sabit 960×580 tuvalde
  // tıklama başka düğüme düşüyor, yüksek çözünürlükte yazı bulanıyordu.
  function resize() {
    if (!canvas || !canvas.clientWidth) return;
    var dpr = window.devicePixelRatio || 1;
    var next = canvas.clientWidth;
    var nextH = Math.round(Math.max(340, Math.min(580, next * 0.62)));
    panX += (next - width) / 2;
    panY += (nextH - height) / 2;
    width = next;
    height = nextH;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    canvas.style.height = height + 'px';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    render();
  }

  function zoomBy(factor, cx, cy) {
    var next = Math.max(0.4, Math.min(3.0, scale * factor));
    // İmlecin altındaki nokta yerinde kalır.
    panX = cx - (cx - panX) * (next / scale);
    panY = cy - (cy - panY) * (next / scale);
    scale = next;
    render();
  }

  function nodeAt(e) {
    var rect = canvas.getBoundingClientRect();
    var cx = (e.clientX - rect.left - panX) / scale;
    var cy = (e.clientY - rect.top - panY) / scale;
    for (var i = simNodes.length - 1; i >= 0; i--) {
      var n = simNodes[i];
      var dx = cx - n.x, dy = cy - n.y;
      if (Math.sqrt(dx * dx + dy * dy) <= n.size + 6) return n;
    }
    return null;
  }

  if (canvas) {
    var moved = false;
    canvas.addEventListener('pointerdown', function(e){
      isDragging = true;
      moved = false;
      startX = e.clientX - panX;
      startY = e.clientY - panY;
      canvas.setPointerCapture(e.pointerId);
    });
    canvas.addEventListener('pointermove', function(e){
      if (!isDragging) { canvas.style.cursor = nodeAt(e) ? 'pointer' : 'grab'; return; }
      var nx = e.clientX - startX, ny = e.clientY - startY;
      if (Math.abs(nx - panX) + Math.abs(ny - panY) > 3) moved = true;
      if (!moved) return;
      panX = nx;
      panY = ny;
      render();
    });
    canvas.addEventListener('pointerup', function(e){
      isDragging = false;
      if (moved) return;
      selectedNode = nodeAt(e);
      updateInspector(selectedNode);
      render();
    });
    canvas.addEventListener('pointercancel', function(){ isDragging = false; });
    // Düz tekerlek sayfayı kaydırır; yakınlaştırma Ctrl ile (harita alışkanlığı).
    canvas.addEventListener('wheel', function(e){
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      var rect = canvas.getBoundingClientRect();
      zoomBy(e.deltaY < 0 ? 1.1 : 0.9, e.clientX - rect.left, e.clientY - rect.top);
    }, {passive: false});
    window.addEventListener('resize', resize);
    new MutationObserver(render).observe(document.documentElement,
      {attributes: true, attributeFilter: ['data-theme']});
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', render);
  }

  function updateInspector(node) {
    var drawer = document.getElementById('node-inspector');
    if (!drawer) return;
    function el(tag, cls, text) {
      var out = document.createElement(tag);
      if (cls) out.className = cls;
      if (text) out.textContent = text;
      return out;
    }
    if (!node) {
      drawer.replaceChildren(el('p', 'subtle', 'Ayrıntısını görmek için bir düğüm seçin.'));
      return;
    }
    // Başlık dış kaynaklı haber metnidir; işaretleme olarak yazılmaz.
    var parts = [el('span', 'badge neutral', node.group || ''), el('h3', 'inspector-title', node.full_title)];
    var links = simLinks.filter(function(l){ return l.source === node || l.target === node; });
    if (links.length) {
      var list = el('ul', 'inspector-links');
      links.slice(0, 8).forEach(function(l){
        var other = l.source === node ? l.target : l.source;
        list.appendChild(el('li', '', (l.label ? l.label + ': ' : '') + other.label));
      });
      parts.push(list);
    }
    if (node.href) {
      var a = el('a', 'btn sm primary', node.type === 'actor' ? 'Profili aç' : 'Olayı aç');
      a.href = node.href;
      parts.push(a);
    }
    drawer.replaceChildren.apply(drawer, parts);
  }

  window.pdAction('reset-graph', function() {
    scale = 1.0;
    panX = 0;
    panY = 0;
    selectedNode = null;
    updateInspector(null);
    render();
  });
  window.pdAction('zoom-graph', function(factor) { zoomBy(factor, width / 2, height / 2); });

  function showMessage(text) {
    var empty = document.getElementById('pd-graph-empty');
    empty.hidden = !text;
    empty.querySelector('[data-empty-msg]').textContent = text || '';
    canvas.style.display = text ? 'none' : 'block';
  }

  function load(rel) {
    fetch('/api/graph/data' + (rel ? '?relation=' + encodeURIComponent(rel) : ''))
      .then(function(r){ if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function(data){ showGraph(data, rel); })
      .catch(function(){
        showMessage('İlişki ağı okunamadı. Bağlantını kontrol edip sayfayı yenile.');
      });
  }

  window.pdAction('filter-graph', function(selectEl) { load(selectEl.value); });

  // Boş ağda gri, sessiz bir tuval kullanıcıya hiçbir şey söylemiyordu: neden boş olduğu
  // ve ne zaman dolacağı yazılır. Filtreli görünümde boşluk başka bir anlam taşır.
  function showGraph(data, rel) {
    if (!data.nodes.length) {
      showMessage(rel
        ? 'Bu ilişki türünde henüz bağlantı yok. Süzgeci "Tüm ilişkiler" yapın.'
        : 'Henüz ilişki kurulmadı. Siyasi hafıza adımı olayları bağladığında ağ burada görünür.');
      return;
    }
    showMessage('');
    scale = 1.0; panX = 0; panY = 0; selectedNode = null;
    updateInspector(null);
    resize();
    panX = 0; panY = 0;
    initSimulation(data);
  }

  load('');
})();
"""


@router.get("/graph", response_class=HTMLResponse)
@router.get("/graf", response_class=HTMLResponse)
def graph_page() -> HTMLResponse:
    """Etkileşimli Siyasi İlişki ve İstihbarat Grafiği sayfası."""
    data = get_graph_data(limit_nodes=45)
    stats = data["stats"]
    gate_open = shift_store.PUBLISH_GATE_OPEN
    labels = {n["id"]: n for n in data["nodes"]}

    def _option(key: str, label: str, *, disabled: bool = False) -> str:
        return f'<option value="{esc(key)}"{" disabled" if disabled else ""}>{esc(label)}</option>'

    options = _option("", "Tüm ilişkiler") + "".join(
        _option(key, relation_label(key))
        for key in ("same_thread", "updates", "precedes", "fulfils", "fails", "contradicts")
    )
    # Kapı kapalıyken seçenek durur ama seçilemez: özellik var, yayında değil.
    options += "".join(
        _option(key, label if gate_open else f"{label} (yayından çekildi)", disabled=not gate_open)
        for key, label in SHIFT_LABELS.items()
    )

    # Tuval klavye ve ekran okuyucuya kapalıdır; aynı bağlar tablo olarak da verilir.
    link_rows = [
        "<tr>"
        + cell(
            f'<a class="plain" href="{esc(labels[k["source"]]["href"])}">'
            f'{esc(labels[k["source"]].get("full_title") or labels[k["source"]]["label"])}</a>',
            label="Başlangıç",
        )
        + cell(esc(k["label"]), label="İlişki")
        + cell(
            f'<a class="plain" href="{esc(labels[k["target"]]["href"])}">'
            f'{esc(labels[k["target"]].get("full_title") or labels[k["target"]]["label"])}</a>',
            label="Hedef",
        )
        + "</tr>"
        for k in data["links"]
    ]
    links_card = (
        card(
            table((("Başlangıç", ""), ("İlişki", ""), ("Hedef", "")), link_rows),
            title=f"Bağlantı listesi · {len(link_rows)}",
        )
        if link_rows
        else ""
    )

    def _legend(color: str, text: str, *, line: bool = False) -> str:
        cls = "legend-line" if line else "legend-dot"
        return f'<li><span class="{cls}" style="background:var(--color-{color})"></span>{esc(text)}</li>'

    legend = "".join(
        (
            _legend("accent", "Olay"),
            *(
                (
                    _legend("chart-1", "Siyasi aktör"),
                    _legend("chart-2", "Önceki beyanın olayı"),
                    _legend("chart-3", "Sonraki beyanın olayı"),
                )
                if gate_open
                else ()
            ),
            _legend("accent", "Aynı akış, güncelleme, öncesi", line=True),
            _legend("strong", "Vaadi karşılıyor", line=True),
            _legend("contra", "Çelişki ya da karşılamıyor", line=True),
        )
    )

    body = f"""
{
        page_head(
            "İlişki grafı",
            lede="Olaylar birbirine nasıl bağlanıyor? Bağlar kuralla kurulur; doğrulanmamış "
            "vaat ve çelişki bağı “olası” diye yazılır.",
            actions=button("Merkeze al", icon_name="refresh", action="reset-graph"),
        )
    }

<div class="kpis" style="margin-bottom:var(--space-6)">
  {kpi("Düğüm", fmt.number(stats["node_count"]), unit="öğe", icon_name="grid")}
  {kpi("Bağlantı", fmt.number(stats["link_count"]), unit="bağ", icon_name="link", delta_note="en yeni 45 ilişki")}
  {
        kpi(
            "Söylem değişikliği",
            fmt.number(stats["shift_count"]) if gate_open else fmt.EMPTY,
            icon_name="warning",
            delta_note="" if gate_open else "yayın kapısı kapalı (ADR-010)",
        )
    }
</div>

<div class="split">
  <div class="stack">
    <div class="graph-frame">
      <div class="graph-tools">
        <select class="feed-select" aria-label="İlişki türü"{action_attrs("filter-graph", event="change")}>
          {options}
        </select>
        <div class="row tight">
          {button("", icon_name="minus", title="Uzaklaştır", small=True, action="zoom-graph", action_args=(0.8,))}
          {button("", icon_name="plus", title="Yakınlaştır", small=True, action="zoom-graph", action_args=(1.25,))}
        </div>
      </div>
      <canvas id="pd-graph-canvas" role="img"
              aria-label="Olay ilişkileri ağı. Aynı bağlar aşağıdaki listede."></canvas>
      <div id="pd-graph-empty" class="graph-empty" hidden>
        <p><b>Gösterilecek bağ yok</b></p>
        <p class="subtle" data-empty-msg role="status"></p>
      </div>
    </div>
    <p class="subtle" style="margin:0;font-size:var(--text-xs)">
      Sürükleyerek gezin, Ctrl ve tekerlekle ya da düğmelerle yakınlaştır, düğüme basarak ayrıntısını gör.
    </p>
  </div>

  <div class="stack">
    {
        card(
            '<div id="node-inspector" aria-live="polite">'
            '<p class="subtle" style="margin:0">Ayrıntısını görmek için bir düğüm seçin.</p></div>',
            title="Düğüm ayrıntısı",
        )
    }
    {card(f'<ul class="legend">{legend}</ul>', title="Gösterim")}
  </div>
</div>
{f'<div style="margin-top:var(--space-6)">{links_card}</div>' if links_card else ""}
"""

    return HTMLResponse(
        page(
            "İlişki grafı",
            body,
            active="/graph",
            crumbs=(("Hafıza", None), ("İlişki grafı", None)),
            extra_js=ACTIVITY_JS + _GRAPH_JS,
        )
    )
