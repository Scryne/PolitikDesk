"""Admin ve iç araçlar (F1-17, F1-18, F1-19).

Tek kullanıcılı kişisel araç olduğu için ayrı bir kimlik doğrulama
katmanı yoktur; API yalnızca yerel ağa açılır (docker-compose port
eşlemesi). Faz 4'te çok kullanıcıya geçilirse bu değişir (F4-01).

Arayüz: sunucu tarafında üretilen HTML + JSON uçları. Ekran **kullanıcı
tarafındaki sayfalarla aynı kabuğu** kullanır (`web/ui/shell.py`); admin
ekranları da kullanıcının gördüğü ekranlardır ve ayrı bir stil adası
olmaları "her sayfa farklı görünüyor" sonucunu üretiyordu.

### Bu sayfanın tek işi (BRIEF `birincil_is`)

> "Boru hattı akıyor mu, nerede tıkandı?"

Bu yüzden **aşama tablosu kaynak tablosundan önce** gelir. Kaynak tablosu
boru hattının GİRİŞİNE bakar (kaynaklar veri veriyor mu?); aşama tablosu
içerisine (gelen veri sonuna kadar gidiyor mu?). 13 Ağustos 2026'da
kaynaklar yemyeşilken kümeleme 13 saat durmuştu ve hiçbir gösterge bunu
söylemedi (B-77/B-78) — sıralama o arızanın dersidir.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from politikdesk.ingestion import repository
from politikdesk.observability import get_logger

log = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


# ---------------------------------------------------------------- kaynaklar
class SourceUpdate(BaseModel):
    tos_status: str | None = Field(
        default=None, pattern="^(allowed|restricted|forbidden|pending_review)$"
    )
    is_active: bool | None = None


@router.get("/sources")
def list_sources() -> list[dict[str, Any]]:
    """Kaynak listesi (F1-17)."""
    return [
        {
            "slug": s.slug,
            "name": s.name,
            "tier": s.tier,
            "kind": s.kind,
            "tos_status": s.tos_status,
            "is_active": s.is_active,
            "access_method": s.access_method,
            "adapter": s.adapter,
            "feed_url": s.feed_url,
            "independence_group": s.independence_group,
            "topics": s.topics,
        }
        for s in repository.list_sources(only_active=False)
    ]


@router.patch("/sources/{slug}")
def update_source(slug: str, payload: SourceUpdate) -> dict[str, Any]:
    """`tos_status` ve aktiflik düzenleme (F1-17 DoD).

    Her değişiklik `audit_log`'a yazılır — ToS kararı denetlenebilir olmalı.
    """
    from politikdesk.db import connection

    source = repository.get_source(slug)
    if source is None:
        raise HTTPException(status_code=404, detail=f"Kaynak yok: {slug}")

    updates: list[str] = []
    params: list[Any] = []
    if payload.tos_status is not None:
        updates.append("tos_status = %s")
        params.append(payload.tos_status)
    if payload.is_active is not None:
        updates.append("is_active = %s")
        params.append(payload.is_active)

    if not updates:
        raise HTTPException(status_code=400, detail="Güncellenecek alan yok")

    params.append(slug)
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"UPDATE sources SET {', '.join(updates)} WHERE slug = %s",  # noqa: S608
            params,
        )
        cur.execute(
            """
            INSERT INTO audit_log (actor, action, target, payload)
            VALUES ('user:admin', 'source_updated', %s, %s::jsonb)
            """,
            (f"sources/{slug}", payload.model_dump_json(exclude_none=True)),
        )
        conn.commit()

    log.info("source_updated", source=slug, **payload.model_dump(exclude_none=True))
    return {"slug": slug, **payload.model_dump(exclude_none=True)}


@router.post("/sources/sync")
def sync_sources() -> dict[str, int]:
    """`config/sources.yml` -> veritabanı senkronizasyonu."""
    from politikdesk.ingestion.sources import sync_to_database

    return sync_to_database()


# ---------------------------------------------------------------- makaleler
@router.get("/articles")
def list_articles(
    source: str | None = None,
    topic: str | None = None,
    vertical: str | None = None,
    duplicates: str | None = Query(default=None, pattern="^(near|original)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Makale listesi + filtreler (F1-18)."""
    from politikdesk.db import connection, fetch_one

    conditions: list[str] = []
    params: list[Any] = []

    if source:
        conditions.append("s.slug = %s")
        params.append(source)
    if topic:
        conditions.append("%s = ANY(a.topics)")
        params.append(topic)
    if vertical:
        conditions.append("a.vertical = %s")
        params.append(vertical)
    if duplicates == "near":
        conditions.append("a.near_duplicate_of_id IS NOT NULL")
    elif duplicates == "original":
        conditions.append("a.near_duplicate_of_id IS NULL")

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT a.id, a.title, a.canonical_url, a.excerpt, a.published_at,
                   a.first_seen_at, a.topics, a.near_duplicate_of_id,
                   a.simhash_distance, a.independence_key,
                   a.embedding IS NOT NULL AS has_embedding,
                   a.lead_paragraph IS NOT NULL AS has_lead,
                   s.slug AS source_slug, s.tier
            FROM articles a JOIN sources s ON s.id = a.source_id
            {where}
            ORDER BY a.first_seen_at DESC
            LIMIT %s OFFSET %s
            """,  # noqa: S608
            [*params, limit, offset],
        )
        rows = list(cur.fetchall())

        cur.execute(
            f"SELECT count(*) AS total FROM articles a "  # noqa: S608
            f"JOIN sources s ON s.id = a.source_id {where}",
            params,
        )
        total = fetch_one(cur)["total"]

    return {"total": total, "limit": limit, "offset": offset, "items": rows}


@router.get("/articles/{article_id}")
def article_detail(article_id: int) -> dict[str, Any]:
    """Bir makalenin ham verisi (F1-18 DoD)."""
    from politikdesk.db import connection
    from politikdesk.nlp.repository import article_entities

    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT a.*, s.slug AS source_slug, s.name AS source_name, s.tier
            FROM articles a JOIN sources s ON s.id = a.source_id
            WHERE a.id = %s
            """,
            (article_id,),
        )
        row = cur.fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail=f"Makale yok: {article_id}")

    # Embedding vektörünü JSON'a koymak faydasız ve büyük; yalnızca varlığı bildirilir.
    row = dict(row)
    row["has_embedding"] = row.pop("embedding", None) is not None
    row["entities"] = article_entities(article_id)
    return row


# ------------------------------------------------------------------ sağlık
@router.get("/health")
def source_health() -> list[dict[str, Any]]:
    """Kaynak başına akış durumu (F1-19)."""
    return repository.health_report()


@router.get("/source-quality")
def source_quality_endpoint(
    window_days: int = Query(default=7, ge=1, le=90),
) -> list[dict[str, Any]]:
    """Kaynak operasyonel kalite profili (Roadmap Faz 2.1).

    ⛔ Bu skor kaynağın HABERCİLİĞİ hakkında hiçbir şey söylemez;
    yalnızca akışın teknik sağlığını ve verdiği verinin türünü ölçer.
    Ayrımın gerekçesi `ingestion/source_quality.py` başlığında ve
    Spec §8.5'tedir.
    """
    from politikdesk.ingestion.source_quality import report

    return [q.as_dict() for q in report(window_days=window_days)]


@router.get("/source-quality/attention")
def source_quality_attention(
    window_days: int = Query(default=7, ge=1, le=90),
    threshold: float = Query(default=60.0, ge=0, le=100),
) -> list[dict[str, Any]]:
    """Bakım isteyen kaynaklar ve SEBEPLERİ.

    Yapısal özellikler (tier, bağımsızlık grubu) sinyale girmez —
    yalnızca düzeltilebilir bileşenler: tazelik, çekim başarısı, verim.
    """
    from politikdesk.ingestion.source_quality import needs_attention

    return [
        {
            **q.as_dict(),
            "reasons": [
                {"key": c.key, "label": c.label, "value": c.value, "detail": c.detail}
                for c in sebepler
            ],
        }
        for q, sebepler in needs_attention(window_days=window_days, threshold=threshold)
    ]


@router.get("/pipeline-health")
def pipeline_health_endpoint() -> list[dict[str, Any]]:
    """Aşama başına birikme durumu (F4-05, B-78).

    `/admin/health` boru hattının GİRİŞİNE bakar (kaynaklar veri veriyor
    mu?). Bu uç içerisine bakar: gelen veri sonuna kadar gidiyor mu?
    """
    from politikdesk import pipeline_health

    return [r.as_dict() for r in pipeline_health.stage_report()]


@router.post("/drain")
def pipeline_drain_endpoint() -> dict[str, Any]:
    """Boru hattındaki tüm bekleyen aşamaları anında boşaltır (F4-05)."""
    from scripts.drain_pipeline import drain_all

    errors: list[str] = []
    stats = drain_all(errors=errors)
    # Aşama hatası yutulmaz: "ok" dönen ama yarısı çalışmamış bir tur yanıltır.
    return {"status": "partial" if errors else "ok", "stats": stats, "errors": errors}


@router.get("/stats")
def stats() -> dict[str, Any]:
    """Boru hattı özeti."""
    from politikdesk.db import connection, fetch_one
    from politikdesk.nlp.repository import embedding_coverage

    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT
              (SELECT count(*) FROM articles) AS articles,
              (SELECT count(*) FROM articles
                WHERE first_seen_at > now() - interval '24 hours') AS articles_24h,
              (SELECT count(*) FROM articles
                WHERE near_duplicate_of_id IS NOT NULL) AS near_duplicates,
              (SELECT count(*) FROM entities) AS entities,
              (SELECT count(*) FROM sources WHERE is_active) AS active_sources
            """
        )
        base = dict(fetch_one(cur))

    return {**base, "coverage": embedding_coverage()}


# -------------------------------------------------------------- HTML panel
# Sağlık durumu -> kanıt skalası token'ı. Ayrı bir renk skalası kurmak
# yerine mevcut olan kullanılır: bir arayüzde iki "iyi/kötü" renk dili
# olması, ikisini de zayıflatır.
TOS_LABELS = {
    "allowed": "izinli",
    "restricted": "kısıtlı",
    "pending_review": "inceleme bekliyor",
}

_HEALTH_TONE = {
    "green": ("strong", "akıyor"),
    "amber": ("partial", "yavaş"),
    "red": ("contra", "durdu"),
    "blocked": ("single", "engelli"),
    "inactive": ("neutral", "kapalı"),
}


def _tone(status: str) -> tuple[str, str]:
    return _HEALTH_TONE.get(status, ("neutral", status))


def _source_quality_card() -> str:
    """BAKIM İSTEYEN KAYNAKLAR (Roadmap Faz 2.1).

    Kartın tek sorusu: *hangi akış bakım istiyor ve neden?*

    ⛔ Burada "hangi kaynağa inanayım" sorusu YANITLANMAZ ve
    yanıtlanmayacak. Skor içeriğe bakmaz; Spec §8.5 kaynağa siyasi konum
    etiketi verilmesini yasaklar ve "kalite" adlı bir sayının editoryal
    güvenilirliğe kayması o yasağın en kolay ihlal biçimidir.

    Tam liste `/admin/source-quality` ucundadır; kart yalnızca
    **düzeltilebilir** bulguları gösterir.
    """
    from politikdesk.ingestion.source_quality import needs_attention
    from politikdesk.web.ui import card, cell, esc, table

    try:
        bulgular = needs_attention()
    except Exception as exc:  # noqa: BLE001
        log.warning("admin_source_quality_failed", error=str(exc))
        return ""

    if not bulgular:
        return card(
            '<p class="subtle" style="margin:0;font-size:var(--text-sm)">'
            "Hiçbir kaynakta düzeltilebilir bir işletim bulgusu yok.</p>",
            title="Kaynak bakım listesi",
        )

    satirlar = []
    for q, sebepler in bulgular[:15]:
        en_zayif = min(sebepler, key=lambda c: float(c.value or 0))
        tone = "bad" if float(en_zayif.value or 0) < 25 else "warn"
        satirlar.append(
            "<tr>"
            + cell(
                f'<b>{esc(q.name)}</b><div class="cell-sub mono">{esc(q.slug)}</div>',
                label="Kaynak",
            )
            + cell(f'<span class="tier">T{q.tier}</span>', label="Katman")
            + cell(
                f'<span class="badge {tone}">{esc(en_zayif.label)}</span>',
                label="En zayıf bileşen",
            )
            + cell(f"{float(en_zayif.value or 0):g}", label="Değer", cls="num")
            + cell(f'<span class="subtle">{esc(en_zayif.detail)}</span>', label="Ölçüm")
            + cell(
                esc(str(q.score)) if q.score is not None else "—",
                label="Skor",
                cls="num",
            )
            + "</tr>"
        )

    return card(
        table(
            (
                ("Kaynak", ""),
                ("Katman", ""),
                ("En zayıf bileşen", ""),
                ("Değer", "num"),
                ("Ölçüm", ""),
                ("Skor", "num"),
            ),
            satirlar,
        )
        + '<p class="subtle" style="margin:var(--space-4) 0 0;font-size:var(--text-xs)">'
        "Bu skor <b>işletim</b> ölçüsüdür: akış çalışıyor mu, veri taze mi, "
        "yapılandırılmış mı. Kaynağın haberciliği hakkında hiçbir şey söylemez "
        "ve söylemeyecek (Spec §8.5). Yapısal özellikler (katman, bağımsızlık "
        "grubu) bakım sinyaline girmez — bir kaynağın Tier 4 olması arıza değildir.</p>",
        title=f"Kaynak bakım listesi · {len(bulgular)}",
        actions='<span class="subtle" style="font-size:var(--text-xs)">'
        "düzeltilebilir bulgular · 7 gün</span>",
    )


@router.get("/", response_class=HTMLResponse)
def dashboard() -> str:
    """Tek sayfalık denetim panosu (F1-17/18/19 görsel karşılığı)."""
    from politikdesk import pipeline_health as ph
    from politikdesk.web.ui import (
        action_attrs,
        button,
        card,
        cell,
        esc,
        kpi,
        notice,
        page,
        page_head,
        table,
    )
    from politikdesk.web.ui import (
        format as fmt,
    )
    from politikdesk.web.ui.components import with_code

    health = repository.health_report()
    counts = stats()
    stages = ph.stage_report()

    coverage = counts["coverage"]
    embedded_pct = coverage["embedded"] / coverage["total"] * 100 if coverage["total"] else 0

    broken = [s for s in stages if s.status == "red"]
    slow = [s for s in stages if s.status == "amber"]

    # Sayfanın tek sorusunun cevabı en üstte, tek cümlede.
    if broken:
        verdict = notice(
            f"<p><b>Boru hattı kopuk:</b> "
            f"{esc(', '.join(s.label for s in broken))}.</p>"
            f"<p>Aşağıdaki tabloda her aşamanın ipucu var. İlk kırmızıdan "
            f"sonrası zaten onun sonucudur — en üstteki kırmızıdan başla.</p>",
            tone="bad",
        )
    elif slow:
        verdict = notice(
            f"<p><b>Boru hattı akıyor ama birikme var:</b> "
            f"{esc(', '.join(s.label for s in slow))}.</p>",
            tone="warn",
        )
    else:
        verdict = notice("<p><b>Boru hattı akıyor.</b> Birikmiş aşama yok.</p>", tone="ok")

    # Aşama sağlığı (B-78). Boru hattı SIRASIYLA gösterilir ki nerede
    # koptuğu okunsun.
    stage_rows = []
    for s in stages:
        token, label = _tone(s.status)
        stage_rows.append(
            "<tr>"
            + cell(f"<b>{esc(s.label)}</b>", label="Aşama")
            + cell(f'<span class="badge {token}">{esc(label)}</span>', label="Durum")
            + cell(
                esc(fmt.number(s.backlog)) if s.kind == "backlog" else fmt.EMPTY,
                label="Bekleyen",
                cls="num",
            )
            + cell(
                esc(fmt.number(s.oldest_hours, 1)) if s.oldest_hours is not None else fmt.EMPTY,
                label="En eski (sa)",
                cls="num",
            )
            + cell(esc(fmt.number(s.threshold_hours)), label="Eşik (sa)", cls="num")
            + cell(
                f'<span class="subtle">{with_code(s.hint)}</span>' if s.status != "green" else "",
                label="İpucu",
            )
            + "</tr>"
        )

    source_rows = []
    for h in health:
        token, label = _tone(h["status"])
        error = (h["last_error"] or "")[:90]
        source_rows.append(
            "<tr>"
            + cell(
                f'<b>{esc(h["name"])}</b><div class="cell-sub mono">{esc(h["slug"])}</div>',
                label="Kaynak",
            )
            + cell(f'<span class="tier">T{h["tier"]}</span>', label="Katman")
            + cell(f'<span class="badge {token}">{esc(label)}</span>', label="Durum")
            + cell(esc(fmt.number(h["articles_24h"])), label="24 saat", cls="num")
            + cell(esc(fmt.number(h["articles_total"])), label="Toplam", cls="num")
            + cell(
                esc(fmt.number(h["hours_since_success"], 1))
                if h["hours_since_success"] is not None
                else fmt.EMPTY,
                label="Son başarı (sa)",
                cls="num",
            )
            + cell(esc(TOS_LABELS.get(h["tos_status"], h["tos_status"])), label="Kullanım izni")
            + cell(
                f'<span class="subtle">{esc(error)}</span>' if error else "",
                label="Son hata",
            )
            + "</tr>"
        )

    from politikdesk.sre_metrics import get_beat_schedule_summary

    beat_summary = get_beat_schedule_summary()
    beat_rows = []
    for b in beat_summary:
        q_badge = f'<span class="badge">{esc(b["queue"])}</span>'
        beat_task_html = (
            f'<b>{esc(b["name"])}</b>'
            f'<div class="cell-sub mono">{esc(b["task"])}</div>'
        )
        expires_val = (
            esc(fmt.number(b["expires"], 1))
            if b["expires"]
            else "-"
        )
        beat_rows.append(
            "<tr>"
            + cell(beat_task_html, label="Görev")
            + cell(esc(b["schedule_desc"]), label="Çizelge")
            + cell(q_badge, label="Kuyruk")
            + cell(expires_val, label="Geçerlilik (sn)", cls="num")
            + "</tr>"
        )

    from politikdesk.dlq import get_dlq_summary, list_dead_letter_tasks

    dlq_summary = get_dlq_summary()
    dlq_tasks = list_dead_letter_tasks(limit=10, status="pending")

    if not dlq_tasks:
        dlq_badge = '<span class="badge ok">temiz</span>'
        dlq_content = (
            '<p class="subtle" style="margin:0;font-size:var(--text-xs)">'
            "Bütün denemeleri tükenip düşen görev yok.</p>"
        )
    else:
        dlq_badge = f'<span class="badge bad">{dlq_summary["pending"]} bekleyen</span>'
        dlq_rows = []
        for t in dlq_tasks:
            tid = t["id"]
            exc_summary = (
                f"<b>{esc(t['exception_type'])}</b>: {esc(t['exception_message'][:100])}"
            )
            retry_btn = (
                f'<button class="btn sm" type="button"{action_attrs("dlq-retry", tid)} '
                f'title="Görevi tekrar kuyruğa al">Yeniden dene</button>'
            )
            discard_btn = (
                f'<button class="btn sm ghost" type="button"{action_attrs("dlq-discard", tid)} '
                f'title="Görevi yeniden denemeden kapat">Arşivle</button>'
            )
            actions_html = f'<div style="display:flex;gap:4px">{retry_btn}{discard_btn}</div>'
            dlq_rows.append(
                "<tr>"
                + cell(f"<code>{esc(t['task_name'])}</code>", label="Görev")
                + cell(exc_summary, label="Hata")
                + cell(esc(fmt.date_time(t["created_at"])), label="Tarih")
                + cell(actions_html, label="İşlem")
                + "</tr>"
            )
        retry_all_html = (
            f'<button class="btn sm" type="button"{action_attrs("dlq-retry-all")}>'
            "Tümünü yeniden dene</button>"
            if len(dlq_tasks) > 1
            else ""
        )
        dlq_content = table(
            (
                ("Görev Adı", ""),
                ("Hata Detayı", ""),
                ("Zaman", ""),
                ("İşlem", ""),
            ),
            dlq_rows,
        ) + (f'<div style="margin-top:8px">{retry_all_html}</div>' if retry_all_html else "")

    dlq_card_html = card(
        dlq_content,
        title=f"Düşen görevler · {dlq_summary['pending']}",
        actions=dlq_badge,
    )

    body = f"""
{
        page_head(
            "Boru hattı",
            lede="Kaynak tablosu boru hattının GİRİŞİNE bakar, aşama tablosu "
            "İÇERİSİNE. İkisi ayrı sorular sorar ve ayrı arızaları yakalar.",
            actions=(
                button(
                    "Boru hattını boşalt",
                    action="drain",
                    variant="primary",
                    icon_name="pipeline",
                )
                + " "
                + button("Metrikler", href="/admin/metrics", icon_name="metrics")
            ),
        )
    }
<div class="stack">
  {verdict}

  <div class="kpis">
    {kpi("Toplam makale", fmt.number(counts["articles"]), icon_name="briefing")}
    {kpi("Son 24 saat", fmt.number(counts["articles_24h"]), unit="makale", icon_name="clock")}
    {kpi("Yakın tekrar", fmt.number(counts["near_duplicates"]), unit="makale", icon_name="copy")}
    {kpi("Embed edilmiş", fmt.percent(embedded_pct), icon_name="pipeline")}
  </div>

  {
        card(
            table(
                (
                    ("Aşama", ""),
                    ("Durum", ""),
                    ("Bekleyen", "num"),
                    ("En eski (sa)", "num"),
                    ("Eşik (sa)", "num"),
                    ("İpucu", ""),
                ),
                stage_rows,
            ),
            title="Boru hattı aşamaları",
            actions='<span class="subtle" style="font-size:var(--text-xs)">'
            "sırayla — ilk kırmızıdan başla</span>",
        )
    }

  {dlq_card_html}

  {
        card(
            table(
                (
                    ("Kaynak", ""),
                    ("Katman", ""),
                    ("Durum", ""),
                    ("24 saat", "num"),
                    ("Toplam", "num"),
                    ("Son başarı (sa)", "num"),
                    ("Kullanım izni", ""),
                    ("Son hata", ""),
                ),
                source_rows,
            ),
            title=f"Kaynaklar · {len(health)}",
            actions='<span class="subtle" style="font-size:var(--text-xs)">'
            "katman siyasi konum değildir</span>",
        )
    }

  {
        card(
            table(
                (
                    ("Görev", ""),
                    ("Çizelge", ""),
                    ("Kuyruk", ""),
                    ("Geçerlilik (sn)", "num"),
                ),
                beat_rows,
            ),
            title=f"Zamanlanmış görevler · {len(beat_summary)}",
            actions='<span class="subtle" style="font-size:var(--text-xs)">'
            "otomatik zamanlanmış işler</span>",
        )
    }

  {
        card(
            '<p class="subtle mono" style="margin:0;font-size:var(--text-xs)">'
            "/admin/sources · /admin/articles · /admin/health · "
            "/admin/pipeline-health · /admin/source-quality · "
            "/admin/source-quality/attention · /admin/sre · "
            "/admin/dlq · /admin/beat-schedule · /admin/stats</p>",
            title="JSON uçları",
        )
    }
</div>
"""
    # Faz 7: eskiden `onclick` özniteliğine gömülü tek satırlık bir ifadeydi.
    drain_js = """
function pdDone(text){
  window.pdToast(text);
  setTimeout(function(){ location.reload(); }, 900);
}
window.pdAction('drain', async function(el){
  var ok = await window.pdAsk({
    title: 'Bekleyen aşamalar şimdi işlensin mi?',
    text: 'Bütün aşamalar sırayla çalışır ve birkaç dakika sürebilir. İddia çıkarımı ' +
          'model çağrısı yapar ve günlük LLM bütçesinden düşer.',
    ok: 'Boru hattını boşalt'
  });
  if (ok === null) return;
  var label = el.querySelector('span');
  var before = label.textContent;
  label.textContent = 'İşleniyor…';
  var r = await window.pdPost(el, '/admin/drain', 'Boru hattı boşaltılamadı.');
  if (!r) { label.textContent = before; return; }
  var data = await r.json();
  if (data.errors && data.errors.length) {
    el.disabled = false;
    label.textContent = before;
    window.pdToast('Şu aşamalar yarıda kaldı: ' + data.errors.join(', ') + '. Kayıtlara bak.');
    return;
  }
  pdDone('Bekleyen aşamalar işlendi.');
});
window.pdAction('dlq-retry', async function(id, el){
  if (await window.pdPost(el, '/admin/dlq/' + id + '/retry', 'Görev yeniden kuyruğa alınamadı.'))
    pdDone('Görev yeniden kuyruğa alındı.');
});
window.pdAction('dlq-discard', async function(id, el){
  if (await window.pdPost(el, '/admin/dlq/' + id + '/discard', 'Görev arşivlenemedi.'))
    pdDone('Görev arşivlendi.');
});
window.pdAction('dlq-retry-all', async function(el){
  var r = await window.pdPost(el, '/admin/dlq/retry-all', 'Görevler kuyruğa alınamadı.');
  if (r) pdDone((await r.json()).requeued_count + ' görev yeniden kuyruğa alındı.');
});
"""
    return page(
        "Boru hattı",
        body,
        active="/admin/",
        crumbs=(("Denetim", None), ("Boru hattı", None)),
        extra_js=drain_js,
    )


# ---------------------------------------------------------------- SRE & Observability
@router.get("/sre")
def sre_telemetry_endpoint() -> dict[str, Any]:
    """Site Reliability Engineering (SRE) anlık telemetri ve sistem uyarıları."""
    from politikdesk.sre_metrics import (
        evaluate_alert_rules,
        get_beat_schedule_summary,
        get_sre_snapshot,
    )

    snapshot = get_sre_snapshot()
    alerts = evaluate_alert_rules(snapshot)
    beat_schedule = get_beat_schedule_summary()
    return {
        "snapshot": snapshot.to_dict(),
        "alerts": [a.to_dict() for a in alerts],
        "beat_schedule": beat_schedule,
    }


@router.get("/beat-schedule")
def beat_schedule_endpoint() -> list[dict[str, Any]]:
    """Celery Beat zamanlanmış görev çizelgesi listesi."""
    from politikdesk.sre_metrics import get_beat_schedule_summary

    return get_beat_schedule_summary()


@router.get("/circuits")
def circuits_endpoint() -> list[dict[str, Any]]:
    """Dış kaynak devre kesicilerinin (Circuit Breaker) anlık durumları."""
    from politikdesk.ingestion.circuit import get_all_circuit_metrics

    return get_all_circuit_metrics()


# ---------------------------------------------------------------- DLQ (Dead-Letter Queue)
@router.get("/dlq")
def dlq_list_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    status: str = Query(default="pending"),
) -> dict[str, Any]:
    """Dead-Letter Queue görev listesi ve durum özeti."""
    from politikdesk.dlq import get_dlq_summary, list_dead_letter_tasks

    return {
        "summary": get_dlq_summary(),
        "tasks": list_dead_letter_tasks(limit=limit, status=status),
    }


@router.post("/dlq/{task_id}/retry")
def dlq_retry_endpoint(task_id: int) -> dict[str, Any]:
    """Başarısız görevi Celery kuyruğuna yeniden iletir."""
    from politikdesk.dlq import QueueUnavailable, requeue_dead_letter_task

    try:
        ok = requeue_dead_letter_task(task_id)
    except QueueUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Görev kuyruğuna (Redis) ulaşılamıyor. Görev beklemede kaldı.",
        ) from exc
    if not ok:
        raise HTTPException(status_code=404, detail="Görev bulunamadı veya beklemede değil.")
    return {"status": "retried", "id": task_id}


@router.post("/dlq/{task_id}/discard")
def dlq_discard_endpoint(task_id: int) -> dict[str, Any]:
    """Görevi arşivlendi olarak işaretler."""
    from politikdesk.dlq import discard_dead_letter_task

    ok = discard_dead_letter_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Görev bulunamadı veya beklemede değil.")
    return {"status": "discarded", "id": task_id}


@router.post("/dlq/retry-all")
def dlq_retry_all_endpoint(limit: int = Query(default=50, ge=1, le=100)) -> dict[str, Any]:
    """Tüm bekleyen DLQ görevlerini topluca yeniden kuyruğa atar."""
    from politikdesk.dlq import QueueUnavailable, retry_all_pending

    try:
        requeued = retry_all_pending(limit=limit)
    except QueueUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Görev kuyruğuna (Redis) ulaşılamıyor. {exc.requeued} görev gönderildi, "
            "kalanlar beklemede.",
        ) from exc
    return {"status": "success", "requeued_count": requeued}
