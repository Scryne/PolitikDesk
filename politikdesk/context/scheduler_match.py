"""Beklenen gelişme ↔ gerçekleşen olay eşleştirmesi (F2-18, F2-19).

DoD (F2-19): Takvimde 14:30 TÜİK kaydı varsa, o saatte gelen TÜİK olayı
otomatik `linked_event_id` alıyor.

Spec §9.5 bunu "MVP'nin gizli kozu" olarak tanımlar: ürün yalnızca olanı
değil, **olacağı** da bilir. TÜİK veri takvimi ve TCMB PPK tarihleri
önceden yayımlanır; bunları beklemek, haberi rakiplerden önce
bağlamlandırmayı mümkün kılar.

## Eşleştirme kuralı

Bir `scheduled_events` kaydı ile bir olay eşleşir eğer:

  1. **Zaman**: olayın ilk bildirimi, beklenen zamanın ± penceresinde
  2. **Kaynak**: olayın makalelerinden biri takvimdeki kurumdan geliyor.
     Ulusal takvimden gelen kayıtta `source_id` yoktur; orada kurumun kendi
     kaynağı (`_INSTITUTION_SOURCES`) ya da kurumun adını anan başlık aranır
  3. **Dikey**: aynı dikey
  4. **Konu** (yalnız `source_id` yoksa): yayının adı ile olayın başlığı en
     az bir ayırt edici sözcük paylaşır. TÜİK aynı saatte birkaç bülten
     yayımlar; kurum ve saat tek başına hangisi olduğunu söylemez

Kaynak koşulu zorunludur: aynı saatte başka bir olay da gelebilir. Yalnız
zamana bakan bir eşleştirme, TÜİK enflasyon açıklamasına o saatte çıkan
alakasız bir haberi bağlardı.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from politikdesk.db import connection, fetch_one
from politikdesk.observability import get_logger
from politikdesk.turkce import MONTHS_LONG, fold_tr, like_pattern

log = get_logger(__name__)

# Kurumlar yayın saatini tutturur ama gecikme olur; haber akışı da
# birkaç dakika sonra gelir. 3 saat, aynı gün içinde başka bir yayınla
# karışmayacak kadar dar, gecikmeyi tolere edecek kadar geniştir.
MATCH_WINDOW = timedelta(hours=3)


# Takvimdeki kurum kısaltması → kendi kaynaklarımız.
_INSTITUTION_SOURCES: dict[str, tuple[str, ...]] = {
    "TÜİK": ("tuik",),
    "TUIK": ("tuik",),
    "TCMB": ("tcmb", "tcmb-evds"),
    "HMB": ("hazine",),
}

# Bülten adında geçen konu → haber başlıklarında kullanılan karşılığı.
_TOPIC_ALIASES: dict[str, tuple[str, ...]] = {
    "tüketici fiyat": ("enflasyon", "tüfe"),
    "üretici fiyat": ("üfe", "yi-üfe"),
    "işgücü": ("işsizlik", "istihdam"),
    "gayrisafi": ("gsyh", "büyüme"),
    "dış ticaret": ("ihracat", "ithalat"),
    "para politikası": ("faiz", "ppk"),
    "ödemeler dengesi": ("cari açık", "cari denge"),
}

# Her bültende geçen ve bu yüzden hiçbirini ayırt etmeyen sözcükler.
_GENERIC_WORDS = frozenset(
    [
        *("istatistikleri", "istatistik", "endeksi", "endeks", "verileri", "veri", "verisi"),
        *("yılı", "ayı", "aylık", "yıllık", "haftalık", "dönemi", "raporu", "rapor", "bülteni"),
        *("açıklandı", "açıkladı", "beklenen", "türkiye"),
    ]
) | {fold_tr(month) for month in MONTHS_LONG}


def _topic_terms(title: str) -> set[str]:
    """Bülten adının ayırt edici sözcük kökleri ve haber dilindeki karşılıkları."""
    folded = fold_tr(title)
    words = re.findall(r"[^\W\d_]{4,}", folded)
    # İlk 6 harf: "fiyatları" ile "fiyat", "satışları" ile "satışı" buluşsun.
    terms = {word[:6] for word in words if word not in _GENERIC_WORDS}
    for phrase, aliases in _TOPIC_ALIASES.items():
        if phrase in folded:
            terms.update(aliases)
    return terms


def _same_topic(release_title: str, headlines: str) -> bool:
    folded = fold_tr(headlines)
    return any(re.search(rf"\b{re.escape(term)}", folded) for term in _topic_terms(release_title))


@dataclass(frozen=True)
class ScheduledEvent:
    id: int
    title: str
    expected_at: Any
    source_slug: str | None
    vertical: str
    status: str
    linked_event_id: int | None


def list_scheduled(*, upcoming_only: bool = False, limit: int = 100) -> list[dict[str, Any]]:
    """Takvim kayıtları (F2-18 admin ekranının veri kaynağı)."""
    where = "WHERE se.expected_at > now()" if upcoming_only else ""
    # Şimdiye en yakın kayıtlar alınır: takvim yılda binlerce satır taşır ve
    # baştan LIMIT'lemek yalnız ocak ayını gösterirdi.
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT * FROM (
                SELECT se.id, se.title, se.expected_at, se.vertical, se.status,
                       se.linked_event_id, s.slug AS source_slug, se.institution,
                       se.reference_period, se.url,
                       e.title AS linked_event_title
                FROM scheduled_events se
                LEFT JOIN sources s ON s.id = se.source_id
                LEFT JOIN events e ON e.id = se.linked_event_id
                {where}
                ORDER BY abs(extract(epoch FROM se.expected_at - now()))
                LIMIT %s
            ) nearest
            ORDER BY expected_at
            """,  # noqa: S608 — `where` sabit iki değerden biri
            (limit,),
        )
        return [dict(r) for r in cur.fetchall()]


def add_scheduled(
    *,
    title: str,
    expected_at: Any,
    source_slug: str | None = None,
    vertical: str = "macro_economy",
) -> int:
    """Takvime elle giriş (F2-18)."""
    with connection() as conn, conn.cursor() as cur:
        source_id = None
        if source_slug:
            cur.execute("SELECT id FROM sources WHERE slug = %s", (source_slug,))
            row = cur.fetchone()
            if row is None:
                raise ValueError(f"Kaynak bulunamadı: {source_slug}")
            source_id = row["id"]

        cur.execute(
            """
            INSERT INTO scheduled_events (title, expected_at, source_id, vertical)
            VALUES (%s, %s, %s, %s) RETURNING id
            """,
            (title, expected_at, source_id, vertical),
        )
        scheduled_id = fetch_one(cur)["id"]
        conn.commit()

    log.info("scheduled_event_added", id=scheduled_id, title=title)
    return scheduled_id


def match_pending(window: timedelta = MATCH_WINDOW) -> dict[str, int]:
    """Beklenen gelişmeleri gerçekleşen olaylarla eşleştirir (F2-19).

    `pending`, `delayed` VE `published` kayıtlar denenir; eşleşen kayıt `occurred`
    olur ve `linked_event_id` alır.

    `published`'ın burada olması şart (Roadmap 1.2): Ulusal Veri Yayımlama
    Takvimi, kurumun zaten yayımladığı kayıtları `published` olarak
    getiriyor. Yalnızca `pending` taransaydı takvimden gelen bu kayıtlar
    eşleştiriciyi hiç görmezdi — canlı ölçümde 286 yayımlanmış kaydın
    hepsi `eslesen=0` ile duruyordu. Boru hattının en değerli sorusu
    ("kurum açıkladı, biz gördük mü?") o hâliyle hiç sorulamıyordu.
    """
    matched = 0
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT se.id, se.title, se.institution, se.expected_at, se.vertical,
                   se.source_id, se.status
            FROM scheduled_events se
            WHERE se.status IN ('pending', 'delayed', 'published')
              AND se.linked_event_id IS NULL
              AND se.expected_at < now()
            ORDER BY se.expected_at
            """
        )
        pending = [dict(r) for r in cur.fetchall()]

        for item in pending:
            institution = item["institution"]
            cur.execute(
                """
                SELECT e.id,
                       concat_ws(' ', e.title, (
                         SELECT string_agg(a.title, ' ') FROM articles a WHERE a.event_id = e.id
                       )) AS headlines,
                       abs(extract(epoch FROM e.first_reported_at - %s)) AS delta
                FROM events e
                WHERE e.merged_into_id IS NULL
                  AND e.vertical = %s
                  AND e.first_reported_at BETWEEN %s - %s AND %s + %s
                  -- `::bigint` gerekli: takvimden gelen kayıtlarda
                  -- `source_id` NULL'dır (Ulusal Veri Yayımlama
                  -- Takvimi'ndeki 31 kurumun çoğu `sources` tablosunda
                  -- yoktur ve olmamalıdır — onlardan haber toplamıyoruz).
                  -- Tipsiz bir NULL parametresinde PostgreSQL
                  -- `IndeterminateDatatype` fırlatır. Hata gizliydi
                  -- çünkü o güne dek tüm kayıtlar elle girilmişti ve
                  -- hepsinin kaynağı vardı.
                  AND EXISTS (
                    SELECT 1 FROM articles a JOIN sources s ON s.id = a.source_id
                    WHERE a.event_id = e.id AND (
                      a.source_id = %s::bigint
                      OR (%s::bigint IS NULL AND (
                            %s::text IS NULL
                            OR s.slug = ANY(%s)
                            OR pd_fold(a.title) LIKE %s))
                    )
                  )
                ORDER BY delta
                """,
                (
                    item["expected_at"],
                    item["vertical"],
                    item["expected_at"],
                    window,
                    item["expected_at"],
                    window,
                    item["source_id"],
                    item["source_id"],
                    institution,
                    list(_INSTITUTION_SOURCES.get(institution or "", ())),
                    like_pattern(institution or ""),
                ),
            )
            hit = next(
                (
                    row
                    for row in cur.fetchall()
                    if item["source_id"] is not None
                    or _same_topic(item["title"], row["headlines"])
                ),
                None,
            )
            if hit is None:
                from datetime import UTC, datetime

                expected = item["expected_at"]
                if expected.tzinfo is None:
                    expected = expected.replace(tzinfo=UTC)

                # ⛔ `published` iptal EDİLEMEZ; yalnız `pending` ve `delayed`.
                #
                # `cancelled` "beklenen şey hiç olmadı" demektir. Bir
                # `published` kaydı için bu YANLIŞTIR: kurum yayımladı,
                # BİZ görmedik. İkisi karıştırılırsa ürünün en değerli
                # sinyali (`missed_report` — kaynak kadrosundaki kör
                # nokta) 48 saat sonra sessizce silinir.
                if (
                    item["status"] in ("pending", "delayed")
                    and datetime.now(UTC) - expected > timedelta(hours=48)
                ):
                    cur.execute(
                        "UPDATE scheduled_events SET status = 'cancelled' WHERE id = %s",
                        (item["id"],),
                    )
                continue

            cur.execute(
                """
                UPDATE scheduled_events
                SET linked_event_id = %s, status = 'occurred'
                WHERE id = %s
                """,
                (hit["id"], item["id"]),
            )
            matched += 1
            log.info(
                "scheduled_event_matched",
                scheduled_id=item["id"],
                event_id=hit["id"],
                delta_seconds=int(hit["delta"]),
            )
        conn.commit()

    stats = {"pending": len(pending), "matched": matched}
    log.info("scheduler_match_complete", **stats)
    return stats
