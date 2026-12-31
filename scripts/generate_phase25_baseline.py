"""Phase 25: Baseline Veri Toplama ve Raporlama Scripti."""

from __future__ import annotations

from datetime import UTC, datetime

from politikdesk.db import connection, fetch_one
from politikdesk.release import get_release_info
from scripts._rapor import write_report
from scripts.production_cycle import get_cycle_counts


def generate_baseline() -> str:
    with connection() as conn, conn.cursor() as cur:
        # 1. Counts
        counts = {}
        for tbl in ["articles", "events", "claims", "evidence", "sources", "publication_cycles"]:
            cur.execute(f"SELECT count(*) AS cnt FROM {tbl};")
            counts[tbl] = fetch_one(cur)["cnt"]

        # 2. Cycles
        cur.execute(
            "SELECT id, cycle_key, name, status, started_at, ended_at, created_at "
            "FROM publication_cycles ORDER BY started_at;"
        )
        cycles = [dict(r) for r in cur.fetchall()]

        # 3. Döngü başına sayımlar
        per_cycle = {c["id"]: get_cycle_counts(c["id"], conn) for c in cycles}

        # 4. Freshness
        cur.execute(
            "SELECT min(first_seen_at) as min_seen, max(first_seen_at) as max_seen, "
            "min(published_at) as min_pub, max(published_at) as max_pub FROM articles;"
        )
        art_times = dict(fetch_one(cur))

        cur.execute(
            "SELECT min(created_at) as min_created, max(created_at) as max_created, "
            "min(first_reported_at) as min_rep, max(first_reported_at) as max_rep, "
            "min(last_update_at) as min_upd, max(last_update_at) as max_upd FROM events;"
        )
        evt_times = dict(fetch_one(cur))

        # 5. Clustering stats
        cur.execute("""
            SELECT count(*) as total_events,
                   round(avg(article_count), 2) as avg_articles_per_event,
                   max(article_count) as max_articles,
                   count(*) FILTER (WHERE article_count > 1) as multi_article_events,
                   count(*) FILTER (WHERE article_count = 1) as single_article_events,
                   count(*) FILTER (WHERE merged_into_id IS NOT NULL) as merged_events
            FROM events;
        """)
        clustering_stats = dict(fetch_one(cur))

        # 6. Duplication stats
        cur.execute("""
            SELECT count(*) as total_articles,
                   count(*) FILTER (WHERE near_duplicate_of_id IS NOT NULL) as near_duplicates,
                   round(
                       count(*) FILTER (WHERE near_duplicate_of_id IS NOT NULL) * 100.0 /
                       NULLIF(count(*), 0), 2
                   ) as duplicate_ratio_pct
            FROM articles;
        """)
        dedup_stats = dict(fetch_one(cur))

        # 7. Sources by Kind & Adapter
        cur.execute("SELECT kind, count(*) as cnt FROM sources GROUP BY kind ORDER BY cnt DESC;")
        kinds = [dict(r) for r in cur.fetchall()]

        cur.execute(
            "SELECT adapter, count(*) as cnt FROM sources GROUP BY adapter ORDER BY cnt DESC;"
        )
        adapters = [dict(r) for r in cur.fetchall()]

    multi_pct = round(
        clustering_stats["multi_article_events"] * 100.0 / max(clustering_stats["total_events"], 1), 2
    )
    single_pct = round(
        clustering_stats["single_article_events"] * 100.0 / max(clustering_stats["total_events"], 1), 2
    )

    counts_text = "\n".join(f"| {name} | {n} |" for name, n in counts.items())
    cycles_text = "\n".join(
        f"| `{c['cycle_key']}` | {c['status']} | {c['started_at']} | {n['articles']} | "
        f"{n['events']} | {n['claims']} | {n['evidence']} |"
        for c in cycles
        for n in [per_cycle[c["id"]]]
    )
    kinds_text = "\n".join(f"  - `{k['kind']}`: {k['cnt']}" for k in kinds)
    adapters_text = "\n".join(f"  - `{a['adapter']}`: {a['cnt']}" for a in adapters)

    near_dup = dedup_stats["near_duplicates"]
    total_art = dedup_stats["total_articles"]
    dup_pct = dedup_stats["duplicate_ratio_pct"]

    md = f"""# POLITIKDESK — PHASE 25 IMMUTABLE BASELINE AUDIT
**Tarih:** {datetime.now(UTC).isoformat()}  
**Git SHA:** `{get_release_info(include_db_schema=False).git_sha or "bilinmiyor"}`  
**Kapsam:** yalnız veritabanı sayımları. Test, kapı ve konteyner durumu burada ölçülmez.  

---

## 1. Veritabanı Varlık Sayımları
| Tablo | Kayıt |
|---|:---:|
{counts_text}

---

## 2. Yayın Döngüleri
| Döngü | Durum | Başlangıç | Makale | Olay | İddia | Kanıt |
|---|---|---|:---:|:---:|:---:|:---:|
{cycles_text}

---

## 3. Kümeleme (Event Clustering) ve Tekilleştirme (Dedup) İstatistikleri
- **Toplam Olay:** {clustering_stats['total_events']}
- **Ortalama Makale / Olay:** {clustering_stats['avg_articles_per_event']}
- **Maksimum Makale İçeren Olay:** {clustering_stats['max_articles']}
- **Çoklu Makaleli Olaylar:** {clustering_stats['multi_article_events']} (%{multi_pct})
- **Tek Makaleli Olaylar:** {clustering_stats['single_article_events']} (%{single_pct})
- **Birleştirilen (Merged) Olaylar:** {clustering_stats['merged_events']}
- **Near-Duplicate:** {near_dup} / {total_art} (%{dup_pct})

---

## 4. Zaman Damgaları ve Tazelik (Freshness)
- **Makale İlk Görülme Aralığı:** `{art_times['min_seen']}` -> `{art_times['max_seen']}`
- **Makale Yayın Tarihi Aralığı:** `{art_times['min_pub']}` -> `{art_times['max_pub']}`
- **Olay Oluşturulma Aralığı:** `{evt_times['min_created']}` -> `{evt_times['max_created']}`
- **Olay İlk Raporlanma Aralığı:** `{evt_times['min_rep']}` -> `{evt_times['max_rep']}`
- **Olay Son Güncellenme Aralığı:** `{evt_times['min_upd']}` -> `{evt_times['max_upd']}`

---

## 5. Kaynak Dağılımı (Sources Breakdown)
- **Türe Göre:**
{kinds_text}
- **Adaptöre Göre:**
{adapters_text}
"""
    return md


if __name__ == "__main__":
    print(f"[OK] Rapor: {write_report('taban', generate_baseline())}")
