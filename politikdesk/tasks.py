"""Celery görevleri ve zamanlayıcı (F1-05, F1-12, F1-13, F1-15).

F1-05 DoD: 5 dakikalık toplama döngüsü; kaynak başına son çekim zamanı
`sources` tablosunda.
F1-12 DoD: `raw_purge_at` geçmiş kayıtlarda `lead_paragraph` NULL oluyor;
`audit_log`'a yazılıyor.
"""

from __future__ import annotations

from typing import Any, Literal

from celery.schedules import crontab

from politikdesk.config import get_settings
from politikdesk.observability import get_logger
from politikdesk.worker import app

log = get_logger(__name__)

INGESTION_INTERVAL_SECONDS = 300  # 5 dakika (Spec §11.3 adım 1)

# Sosyal (köprü tabanlı) toplama kendi ritmindedir. 46 kaynak × ölçülen
# 21–25 sn önbellek ıskası, en kötü durumda dakikalarca sürer; 5 dakikalık
# çekirdek turun içine sığmaz ve sığdırılmaya çalışıldığında devre kesici
# tüm sosyal kaynakları düşürüyordu (18 Ağustos 2026 denetimi).
#
# 30 dakika, X akışlarının haber değeriyle uyumlu: bir aktör beyanı
# yarım saatlik gecikmeyle de teyit havuzuna girebilir. Zaten R7 gereği
# sosyal kanıt tek başına 🟢 üretemez, dolayısıyla tazelik burada
# çekirdek kaynaklardaki kadar kritik değildir.
SOCIAL_INGESTION_INTERVAL_SECONDS = 1800  # 30 dakika
SOCIAL_SOFT_TIME_LIMIT = 1500  # 25 dk — bir sonraki tur başlamadan biter
SOCIAL_TIME_LIMIT = 1740  # 29 dk — sert kesme

# Brifing saatleri yapılandırılabilir; beat zamanlaması modül yüklenirken
# kurulduğu için değerler burada bir kez okunur.
_settings = get_settings()
BRIEFING_MORNING_HOUR = _settings.briefing_morning_hour
BRIEFING_EVENING_HOUR = _settings.briefing_evening_hour
EMBED_BATCH_SIZE = 50
ENTITY_BATCH_SIZE = 100
CLUSTER_BATCH_SIZE = 50
CLAIM_BATCH_EVENTS = 5
EVIDENCE_BATCH_SIZE = 200


@app.task(name="politikdesk.ingest_all", bind=True, max_retries=2)
def ingest_all(self) -> dict[str, int]:  # noqa: ANN001
    """Çekirdek kaynaklardan 5 dakikalık toplama turu.

    Sosyal (köprü tabanlı) kaynaklar BURADA DEĞİL, `ingest_social`
    görevindedir — gerekçesi `ingestion/pipeline.py::run_all` başlığında:
    yavaş bir köprü resmî kaynakların tazeliğini rehin alamaz.
    """
    from politikdesk.ingestion.pipeline import Pipeline

    try:
        stats = Pipeline().run_all(select="core")
    except Exception as exc:  # noqa: BLE001
        log.error("ingest_all_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=60) from exc

    return {
        "fetched": stats.fetched,
        "stored": stats.stored,
        "exact_duplicates": stats.exact_duplicates,
        "near_duplicates": stats.near_duplicates,
        "filtered_out": stats.filtered_out,
        "errors": stats.errors,
    }


@app.task(
    name="politikdesk.ingest_social",
    bind=True,
    max_retries=1,
    soft_time_limit=SOCIAL_SOFT_TIME_LIMIT,
    time_limit=SOCIAL_TIME_LIMIT,
)
def ingest_social(self) -> dict[str, int]:  # noqa: ANN001
    """Köprü tabanlı sosyal kaynaklardan seyrek toplama turu.

    Neden ayrı bir görev (18 Ağustos 2026 denetimi): RSSHub köprüsünün
    önbellek ıskası ölçülen 21–25 saniyedir ve 46 sosyal kaynak vardır.
    Bu tur en kötü durumda dakikalar sürebilir — o yüzden 5 dakikalık
    çekirdek turdan ayrıldı ve kendi zaman sınırlarını taşır.

    `max_retries=1`: köprü yavaşsa yeniden denemek onu hızlandırmaz,
    yalnızca yükü artırır. Kaçan bir tur 30 dakika sonra zaten gelir.
    """
    from politikdesk.ingestion.pipeline import Pipeline

    try:
        stats = Pipeline().run_all(select="social")
    except Exception as exc:  # noqa: BLE001
        log.error("ingest_social_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=300) from exc

    return {
        "fetched": stats.fetched,
        "stored": stats.stored,
        "exact_duplicates": stats.exact_duplicates,
        "near_duplicates": stats.near_duplicates,
        "filtered_out": stats.filtered_out,
        "errors": stats.errors,
    }


@app.task(name="politikdesk.embed_pending", bind=True, max_retries=3)
def embed_pending(self, limit: int = EMBED_BATCH_SIZE) -> int:  # noqa: ANN001
    """Bekleyen makaleleri embed eder (F1-13).

    DoD: hata durumunda kuyruğa geri alınıyor — `self.retry` bunu sağlar.
    Kuyrukta bekleyen varsa bir sonraki partiyi anında tetikler.
    """
    from politikdesk.nlp import repository as nlp_repo
    from politikdesk.nlp.embedder import build_backend, embedding_text

    rows = nlp_repo.pending_embedding(limit)
    if not rows:
        return 0

    try:
        backend = build_backend()
        texts = [embedding_text(r["title"], r["excerpt"]) for r in rows]
        vectors = backend.embed(texts)
    except Exception as exc:  # noqa: BLE001
        log.warning("embedding_failed", count=len(rows), error=type(exc).__name__)
        raise self.retry(exc=exc, countdown=120) from exc

    saved = nlp_repo.save_embeddings(
        {row["id"]: vector for row, vector in zip(rows, vectors, strict=True)}
    )
    log.info("embedding_batch_done", count=saved, backend=backend.name)

    if saved >= limit and getattr(self.request, "id", None):
        self.apply_async(args=[limit], countdown=1)

    return saved


@app.task(name="politikdesk.extract_entities_pending", bind=True, max_retries=2)
def extract_entities_pending(self, limit: int = ENTITY_BATCH_SIZE) -> int:  # noqa: ANN001
    """Bekleyen makalelerden varlık çıkarır (F1-15, F1-16)."""
    from politikdesk.nlp import entities as ner
    from politikdesk.nlp import repository as nlp_repo

    rows = nlp_repo.pending_entities(limit)
    if not rows:
        return 0

    processed: list[int] = []
    for row in rows:
        try:
            found = ner.extract(row["title"], row["excerpt"])
            entity_ids = [
                nlp_repo.upsert_entity(
                    e,
                    aliases=ner.INSTITUTIONS.get(e.canonical_name, ())
                    if e.entity_type == "institution"
                    else (),
                )
                for e in found
            ]
            nlp_repo.link_article_entities(row["id"], entity_ids)
            processed.append(row["id"])
        except Exception:  # noqa: BLE001 — bir makale diğerlerini düşürmez
            log.warning("entity_extraction_failed", article_id=row["id"], exc_info=True)

    nlp_repo.mark_entities_extracted(processed)
    log.info("entity_batch_done", count=len(processed))

    if len(rows) >= limit and getattr(self.request, "id", None):
        self.apply_async(args=[limit], countdown=1)

    return len(processed)


@app.task(name="politikdesk.cluster_pending", bind=True, max_retries=2)
def cluster_pending(self, limit: int = CLUSTER_BATCH_SIZE) -> dict[str, int]:  # noqa: ANN001
    """Bekleyen makaleleri olaylara atar (F2-01).

    Embedding ve varlık çıkarımından SONRA çalışır (Spec §11.3 adım 5);
    ikisi de tamamlanmamış makaleler `pending_clustering` tarafından zaten
    dışlanır — varlık kısıtı olmadan kümeleme yanlış birleştirme üretir.
    """
    from politikdesk.clustering.pipeline import run

    try:
        res = run(limit).as_dict()
        if res.get("processed", 0) > 0:
            try:
                from politikdesk.events_stream import publish_feed_event

                publish_feed_event("feed_update", {"processed": res.get("processed", 0)})
            except Exception:
                pass

        if res.get("processed", 0) >= limit and getattr(self.request, "id", None):
            self.apply_async(args=[limit], countdown=1)
        return res
    except Exception as exc:  # noqa: BLE001
        log.error("cluster_pending_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=120) from exc


@app.task(
    name="politikdesk.extract_claims_pending",
    bind=True,
    max_retries=2,
    soft_time_limit=1800,
    time_limit=2100,
)
def extract_claims_pending(self, limit: int = CLAIM_BATCH_EVENTS) -> dict[str, int]:  # noqa: ANN001
    """Olaylardan iddia çıkarır (F2-06…F2-10).

    LLM kullanır ve bütçe tavanına tabidir. `BudgetExceeded` durumunda
    RETRY EDİLMEZ — tavan zaten aşılmışken tekrar denemek maliyeti
    artırmaktan başka bir işe yaramaz.
    """
    from politikdesk.llm.errors import BudgetExceeded
    from politikdesk.nlp.claims_pipeline import run

    try:
        res = run(limit).as_dict()
        if res.get("claims_saved", 0) > 0:
            try:
                from politikdesk.events_stream import publish_feed_event

                publish_feed_event("claims_update", {"claims_saved": res.get("claims_saved", 0)})
            except Exception:
                pass

        if (
            res.get("events_processed", 0) >= limit
            and not res.get("budget_exceeded")
            and getattr(self.request, "id", None)
        ):
            self.apply_async(args=[limit], countdown=2)
        return res
    except BudgetExceeded as exc:
        log.error("claim_extraction_budget_exceeded", detail=str(exc)[:200])
        return {"errors": 1, "budget_exceeded": 1}
    except Exception as exc:  # noqa: BLE001
        log.error("extract_claims_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=300) from exc


def _announce_prominent(event_ids: list[int]) -> int:
    """Önem eşiğini geçen olayları açık ekranlara duyurur (Spec v3.5 §14).

    Bir olay günde bir kez duyurulur: skoru eşiğin iki yanında gidip gelen olay aynı
    bildirimi tekrar tekrar çıkarmasın. Duyuru düşerse puanlama turu düşmez.
    """
    from politikdesk.feature_flags import is_live_notifications_enabled

    if not event_ids or not is_live_notifications_enabled():
        return 0
    sent = 0
    try:
        from politikdesk.db import connection
        from politikdesk.sre_metrics import get_redis_client
        from politikdesk.web.live_events import hub

        with connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, title, category, salience_score FROM events WHERE id = ANY(%s) "
                "ORDER BY salience_score DESC LIMIT 5",
                (event_ids,),
            )
            rows = [dict(r) for r in cur.fetchall()]
        redis_client = get_redis_client()
        for row in rows:
            if redis_client is not None and not redis_client.set(
                f"pd:live:announced:{row['id']}", "1", nx=True, ex=86_400
            ):
                continue
            hub.broadcast_critical_event(
                title=row["title"],
                category=row["category"],
                salience_score=float(row["salience_score"]),
                event_id=row["id"],
            )
            sent += 1
    except Exception as exc:  # noqa: BLE001
        log.warning("live_announce_failed", error=type(exc).__name__, detail=str(exc)[:200])
    return sent


@app.task(name="politikdesk.score_evidence", bind=True, max_retries=2)
def score_evidence(self, limit: int = EVIDENCE_BATCH_SIZE) -> dict[str, int]:  # noqa: ANN001
    """Kanıt durumu ve salience (F2-12, F2-13, F2-15). LLM ÇAĞRISI YOK."""
    from politikdesk.evidence.pipeline import run

    try:
        stats = run(limit)
        res = stats.as_dict()
        _announce_prominent(stats.newly_prominent)
        if res.get("claims_scored", 0) >= limit and getattr(self.request, "id", None):
            self.apply_async(args=[limit], countdown=1)

        # Yeni kanıtlar puanlandıysa bekleyen teyitli olaylar için otomatik taslak üretimini tetikle
        if res.get("claims_scored", 0) > 0 and getattr(self.request, "id", None):
            auto_generate_drafts.apply_async(countdown=2)

        return res
    except Exception as exc:  # noqa: BLE001
        log.error("score_evidence_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=120) from exc


@app.task(name="politikdesk.link_historical_context", bind=True, max_retries=1)
def link_historical_context(self, limit: int = 50) -> dict[str, int]:  # noqa: ANN001
    """Tarihsel bağlam bağları (F2-17)."""
    from politikdesk.context.related import run

    try:
        res = run(limit)
        if res.get("events_processed", 0) >= limit and getattr(self.request, "id", None):
            self.apply_async(args=[limit], countdown=1)
        return res
    except Exception as exc:  # noqa: BLE001
        log.error("link_historical_context_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=120) from exc


@app.task(
    name="politikdesk.link_political_relations",
    bind=True,
    max_retries=2,
    soft_time_limit=300,
    time_limit=600,
)
def link_political_relations(self, limit: int = 50) -> dict[str, int]:  # noqa: ANN001
    """Siyasi olaylar için deterministik ilişki çıkarma ve hesap verebilirlik eşleme görevi (S3)."""
    from politikdesk.political_memory.orchestrator import process_pending_political_relations

    try:
        res = process_pending_political_relations(limit)
        if res.get("events_processed", 0) >= limit and getattr(self.request, "id", None):
            self.apply_async(args=[limit], countdown=1)
        return res
    except Exception as exc:  # noqa: BLE001
        log.error("political_relations_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=180) from exc


@app.task(name="politikdesk.sync_official_calendar", bind=True, max_retries=1)
def sync_official_calendar(self) -> dict[str, int]:  # noqa: ANN001
    """Ulusal Veri Yayımlama Takvimini çeker (F2-18 · Roadmap 1.2).

    Günde iki kez yeter ve fazlası zarar: takvim yıllık yayımlanır, gün
    içinde değişen tek şey bir kaydın "bekleyen"den "yayımlandı"ya
    geçmesidir. 06:10 sabah brifinginden önce günün beklentisini tazeler;
    21:10 gün içinde yayımlananları işaretler.
    """
    from politikdesk.context.official_calendar import sync

    try:
        return sync()
    except Exception as exc:  # noqa: BLE001
        log.error("sync_official_calendar_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=1800) from exc


@app.task(name="politikdesk.sync_stance_shifts", bind=True, max_retries=1,
          soft_time_limit=600, time_limit=900)
def sync_stance_shifts(self) -> dict[str, int]:  # noqa: ANN001
    """Söylem değişikliklerini tespit edip kalıcılaştırır (Faz 4.1).

    Tespit ARKA PLANDA yapılır, istek anında değil. Ölçüm (19 Ağu 2026):
    istek anında hesap 645,6 ms sürüyordu; kalıcı kayıttan okuma 3,0 ms.

    20 dakikada bir: siyasi ilişki motoru 15 dakikada bir koşuyor ve
    kaymalar onun ürettiği zincirlere dayanıyor — biraz sonra koşmak,
    taze zincirlerin üzerinde çalışmayı garantiler.
    """
    from politikdesk.political_memory.shift_store import sync

    try:
        return sync().as_dict()
    except Exception as exc:  # noqa: BLE001
        log.error("sync_stance_shifts_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=600) from exc


@app.task(name="politikdesk.match_scheduled_events", bind=True, max_retries=1)
def match_scheduled_events(self) -> dict[str, int]:  # noqa: ANN001
    """Beklenen gelişme -> gerçekleşen olay eşleştirmesi (F2-19)."""
    from politikdesk.context.scheduler_match import match_pending

    try:
        return match_pending()
    except Exception as exc:  # noqa: BLE001
        log.error("match_scheduled_events_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=120) from exc


@app.task(name="politikdesk.detect_indicator_anomalies", bind=True, max_retries=1)
def detect_indicator_anomalies(self) -> dict[str, object]:  # noqa: ANN001
    """Gösterge serilerini tazeler ve anomali tespiti koşar (Faz 3.1).

    Günde iki kez yeter: izlenen serilerin en sık olanı GÜNLÜKTÜR
    (kur), gerisi haftalık/aylık. Daha sık koşmak aynı gözlemi tekrar
    tekrar değerlendirmekten başka bir şey yapmaz — tespit zaten
    idempotenttir, ama boşuna iş de yapılmamalı.

    Sabah turu brifingten ÖNCE (07:20), akşam turu gün kapanışından
    sonra (20:20).
    """
    from politikdesk.analysis.pipeline import detect_all, sync_series

    try:
        senkron = sync_series()
        tespit = detect_all()
    except Exception as exc:  # noqa: BLE001
        log.error(
            "indicator_anomaly_task_failed",
            error=type(exc).__name__,
            detail=str(exc)[:300],
        )
        raise self.retry(exc=exc, countdown=1800) from exc

    return {"sync": senkron.as_dict(), "detect": tespit.as_dict()}


@app.task(name="politikdesk.mark_delayed_releases", bind=True, max_retries=1)
def mark_delayed_releases(self) -> dict[str, int]:  # noqa: ANN001
    """Beklenen saati geçmiş resmî yayınları `delayed` yapar (Faz 3.2).

    Saatlik koşar ve `scheduler-match-hourly` ile aynı ritimdedir:
    eşleştirici önce arar (dakika 20), gecikme işareti sonra düşer
    (dakika 40). Ters sırada koşsalardı eşleşecek bir yayın kısa süreli
    "gecikmiş" görünürdü.
    """
    from politikdesk.analysis.expected_events import mark_delayed

    try:
        return mark_delayed()
    except Exception as exc:  # noqa: BLE001
        log.error("mark_delayed_failed", error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=600) from exc


@app.task(name="politikdesk.purge_expired_bodies")
def purge_expired_bodies() -> int:
    """30 günü geçmiş `lead_paragraph` alanlarını siler (F1-12)."""
    from politikdesk.ingestion.repository import purge_expired_bodies as purge

    return purge()


@app.task(name="politikdesk.generate_briefing", bind=True, max_retries=1)
def generate_briefing(self, slot: Literal["morning", "evening"] = "morning") -> dict[str, object]:  # noqa: ANN001
    """Sabah/akşam brifingi üretir ve gönderir (F3-16, F3-17).

    Üretim ve gönderim ayrı ele alınır: SMTP yokken de brifing üretilir
    ve `/briefing/{tarih}` sayfasında görünür. Gönderim hatası turu
    başarısız saymaz — brifing zaten kayıtlıdır.
    """
    from politikdesk.briefing.generator import generate
    from politikdesk.briefing.mailer import send_briefing

    try:
        result = generate(slot)
    except Exception as exc:  # noqa: BLE001
        log.error("briefing_failed", slot=slot, error=type(exc).__name__, detail=str(exc)[:300])
        raise self.retry(exc=exc, countdown=300) from exc

    outcome = send_briefing(int(result["briefing_id"]))
    if outcome.error and getattr(self.request, "id", None):
        # Üretim tekrarlanmaz; yalnız gönderim kendi görevinde yeniden denenir.
        send_briefing_email.apply_async(args=[int(result["briefing_id"])], countdown=300)
    return {
        "briefing_id": result["briefing_id"],
        "slot": slot,
        "events": len(result["events"]),
        "unverified": len(result["unverified"]),
        **outcome.as_dict(),
    }


@app.task(name="politikdesk.send_briefing_email", bind=True, max_retries=5)
def send_briefing_email(self, briefing_id: int) -> dict[str, object]:  # noqa: ANN001
    """Gönderilememiş brifingi yeniden dener: 5, 10, 20, 40, 80 dakika arayla.

    `send_briefing` zaten gönderilmişi ve o anda gönderilmekte olanı atlar;
    yeniden teslim edilen görev ikinci e-posta üretmez.
    """
    from politikdesk.briefing.mailer import send_briefing

    outcome = send_briefing(briefing_id)
    if outcome.error and getattr(self.request, "id", None):
        raise self.retry(
            exc=RuntimeError(f"Brifing gönderilemedi: {outcome.error}"),
            countdown=300 * 2**self.request.retries,
        )
    return {"briefing_id": briefing_id, **outcome.as_dict()}


@app.task(name="politikdesk.rollup_metrics")
def rollup_metrics(window_days: int = 7) -> dict[str, object]:
    """Sekiz ürün metriğinin günlük toplaması (F3-19).

    Gün bitmeden koşar (23:50): o günün aktif dakikaları tamamlanmış
    olur, oran metrikleri zaten kayan pencerededir.
    """
    from politikdesk import metrics

    result = metrics.daily_rollup(window_days=window_days)
    return {"day": result["day"], "written": result["written"]}


@app.task(name="politikdesk.check_source_health")
def check_source_health() -> list[str]:
    """6 saattir veri vermeyen kaynakları uyarır (F1-19)."""
    from politikdesk.ingestion.repository import health_report

    unhealthy = [r["slug"] for r in health_report() if r["status"] == "red"]
    if unhealthy:
        log.error(
            "sources_unhealthy",
            sources=unhealthy,
            hint="6 saattir veri yok veya hiç başarılı çekim olmadı",
        )
    return unhealthy


@app.task(name="politikdesk.check_pipeline_health")
def check_pipeline_health() -> list[dict[str, object]]:
    """Bir aşamada birikme var mı? (F4-05, B-78)

    `check_source_health` boru hattının GİRİŞİNE bakar; bu görev
    içerisine bakar. 13 Ağustos'ta toplama çalışırken kümeleme durmuştu
    ve 13 saat boyunca hiçbir gösterge bunu söylemedi.
    """
    from politikdesk import pipeline_health

    return pipeline_health.check_and_log()


@app.task(name="politikdesk.check_llm_budget")
def check_llm_budget() -> dict[str, object]:
    """Bütçe eşiğini kontrol eder, gerekirse uyarı gönderir (F4-07).

    Bütçe zaten her çağrı öncesi denetleniyor; bu görev *çağrı olmasa
    bile* eşiğin görülmesini sağlar — ay sonuna doğru tavana yaklaşıp
    üretimin duracağını önceden bilmek gerekir.
    """
    from politikdesk.llm.budget import BudgetGuard

    return BudgetGuard().alert_if_needed()


@app.task(
    name="politikdesk.auto_generate_drafts",
    bind=True,
    max_retries=2,
    soft_time_limit=300,
    time_limit=600,
)
def auto_generate_drafts(
    self,
    limit: int | None = None,
    angle: str | None = None,
) -> dict[str, Any]:
    """Teyitli yeni olaylar için arka planda otomatik tweet üretir ve Telegram'a iletir."""
    from politikdesk.editorial.auto_draft import process_pending_auto_drafts

    try:
        return process_pending_auto_drafts(limit=limit, angle=angle)
    except Exception as exc:  # noqa: BLE001
        log.error(
            "auto_generate_drafts_task_failed",
            error=type(exc).__name__,
            detail=str(exc)[:300],
        )
        raise self.retry(exc=exc, countdown=120) from exc


app.conf.beat_schedule = {
    # Spec §11.3: her 5 dakikada bir toplama (çekirdek kaynaklar)
    "ingest-every-5-minutes": {
        "task": "politikdesk.ingest_all",
        "schedule": INGESTION_INTERVAL_SECONDS,
    },
    # Sosyal kaynaklar ayrı ve seyrek turda: yavaş köprü, resmî
    # kaynakların tazeliğini geciktirmesin (bkz. SOCIAL_INGESTION_*).
    "ingest-social-every-30-minutes": {
        "task": "politikdesk.ingest_social",
        "schedule": SOCIAL_INGESTION_INTERVAL_SECONDS,
    },
    # Toplamadan hemen sonra embed: "60 sn içinde embed" DoD'u için sık koşar
    "embed-every-minute": {
        "task": "politikdesk.embed_pending",
        "schedule": 60.0,
    },
    "entities-every-2-minutes": {
        "task": "politikdesk.extract_entities_pending",
        "schedule": 120.0,
    },
    # Kümeleme, varlık çıkarımından sonra gelir (Spec §11.3 adım 5).
    # Varlık turu 2 dakikada bir koşuyor; kümeleme 3 dakikada bir koşarak
    # her makalenin varlıklarının hazır olmasına şans tanır.
    "cluster-every-3-minutes": {
        "task": "politikdesk.cluster_pending",
        "schedule": 180.0,
    },
    # İddia çıkarımı kümelemeden sonra gelir; LLM maliyeti nedeniyle
    # seyrek koşar (Spec §11.5 bütçe disiplini).
    "claims-every-10-minutes": {
        "task": "politikdesk.extract_claims_pending",
        "schedule": 600.0,
    },
    # Kanıt motoru ucuzdur (LLM yok) — sık koşar ki durumlar tazelensin.
    "evidence-every-5-minutes": {
        "task": "politikdesk.score_evidence",
        "schedule": 300.0,
    },
    # Teyitli olaylar için otomatik tweet üretimi ve Telegram bildirimi
    "auto-generate-drafts-every-2-minutes": {
        "task": "politikdesk.auto_generate_drafts",
        "schedule": 120.0,
    },
    "context-every-30-minutes": {
        "task": "politikdesk.link_historical_context",
        "schedule": 1800.0,
    },
    "political-relations-every-15-minutes": {
        "task": "politikdesk.link_political_relations",
        "schedule": 900.0,
    },
    # Söylem değişiklikleri: ilişki motorundan (15 dk) hemen sonra.
    "stance-shifts-every-20-minutes": {
        "task": "politikdesk.sync_stance_shifts",
        "schedule": 1200.0,
    },
    # Resmî takvimin kendisi: yıllık yayımlanır, günde iki tur yeter.
    # Sabah turu brifingten ÖNCE koşar ki "bugün ne bekleniyor" taze olsun.
    "official-calendar-twice-daily": {
        "task": "politikdesk.sync_official_calendar",
        "schedule": crontab(hour="6,21", minute=10),
    },
    # Gösterge anomali tespiti (Faz 3.1). Günde iki kez: en sık seri
    # günlüktür, daha sık koşmak boşuna iş.
    "indicator-anomaly-twice-daily": {
        "task": "politikdesk.detect_indicator_anomalies",
        "schedule": crontab(hour="7,20", minute=20),
    },
    # Gecikme işareti eşleştirmeden SONRA düşer (dakika 20 -> 40).
    "mark-delayed-hourly": {
        "task": "politikdesk.mark_delayed_releases",
        "schedule": crontab(minute=40),
    },
    # Takvim eşleştirmesi: veri yayım saatleri bellidir, saatlik yeter.
    "scheduler-match-hourly": {
        "task": "politikdesk.match_scheduled_events",
        "schedule": crontab(minute=20),
    },
    # Saklama politikası: günlük purge (Spec §9.3)
    "purge-daily": {
        "task": "politikdesk.purge_expired_bodies",
        "schedule": crontab(hour=3, minute=15),
    },
    "health-check-hourly": {
        "task": "politikdesk.check_source_health",
        "schedule": crontab(minute=5),
    },
    # Aşama sağlığı (B-78). Kaynak kontrolünden 30 dakika kaydırıldı ki
    # iki alarm aynı loga aynı anda düşüp birbirini gizlemesin.
    "pipeline-health-hourly": {
        "task": "politikdesk.check_pipeline_health",
        "schedule": crontab(minute=35),
    },
    # Bütçe eşiği (F4-07). Günde iki kez: sabah brifinginden önce ve
    # gün ortasında — tavana çarpmadan önce haber alınsın.
    "llm-budget-check": {
        "task": "politikdesk.check_llm_budget",
        "schedule": crontab(hour="7,15", minute=45),
    },
    # --- Faz 3 ---
    # Brifing saatleri Spec §14.1 kalem 12'den: sabah 08:00, akşam 20:00.
    # `crontab` konteynerin saat diliminde çalışır; compose'da TZ
    # Europe/Istanbul verilir ki 08:00 gerçekten sabah olsun.
    "briefing-morning": {
        "task": "politikdesk.generate_briefing",
        "schedule": crontab(hour=BRIEFING_MORNING_HOUR, minute=0),
        "kwargs": {"slot": "morning"},
    },
    "briefing-evening": {
        "task": "politikdesk.generate_briefing",
        "schedule": crontab(hour=BRIEFING_EVENING_HOUR, minute=0),
        "kwargs": {"slot": "evening"},
    },
    # Metrik toplama gün BİTMEDEN koşar: o günün aktif dakikaları
    # tamamlanmış olsun (F3-19).
    "metrics-rollup-nightly": {
        "task": "politikdesk.rollup_metrics",
        "schedule": crontab(hour=23, minute=50),
    },
}


# ── Periyodik görevler bayatlayınca ÖLSÜN (20 Ağustos 2026 denetimi) ──
#
# Beat, worker'ın ayakta olup olmadığına bakmadan kuyruğa yazar. Worker bir
# saat kapalı kalırsa `ingest_all` kuyrukta 12 kez birikir; worker döndüğünde
# bu 12 turun tamamını sırayla koşar. Hepsi AYNI işi yapar (kaynakların o
# anki hâlini çeker), yani on biri boşunadır — üstelik taze turu dakikalarca
# geciktirir ve toparlanmayı yavaşlatır.
#
# `expires`, görev bir sonraki turdan önce ele alınmadıysa onu düşürür:
# kaçırılan tur telafi edilmez, çünkü telafi edilecek bir şey yoktur.
#
# Yalnızca sabit aralıklı (saniye cinsinden) görevlere uygulanır. `crontab`
# tabanlı olanlar (brifing, gecelik metrik, purge) BİLEREK dışarıdadır:
# onlar günün belirli bir anına aittir ve gecikmeli de olsa koşmaları
# gerekir — akşam brifingi 20:05'te üretilebilir, hiç üretilmemesi kötüdür.
for _name, _entry in app.conf.beat_schedule.items():
    _schedule = _entry.get("schedule")
    if isinstance(_schedule, int | float):
        _entry.setdefault("options", {}).setdefault("expires", float(_schedule) * 0.9)
