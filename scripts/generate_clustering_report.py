"""Phase 25: Event Clustering & News Deduplication Kalite Raporu Üretici."""

from __future__ import annotations

from datetime import UTC, datetime

from politikdesk.db import connection, fetch_one
from scripts._rapor import write_report


def generate_clustering_report() -> str:
    with connection() as conn, conn.cursor() as cur:
        # 1. Genel Kümeleme Özeti
        cur.execute("""
            SELECT 
                count(*) AS total_events,
                count(*) FILTER (WHERE article_count = 1) AS single_article_events,
                count(*) FILTER (WHERE article_count > 1) AS multi_article_events,
                count(*) FILTER (WHERE article_count >= 5) AS large_clusters,
                max(article_count) AS max_cluster_size,
                round(avg(article_count), 2) AS avg_cluster_size,
                count(*) FILTER (WHERE review_flag IS NOT NULL) AS review_flagged_events,
                count(*) FILTER (WHERE independent_count > 1) AS multi_source_events
            FROM events;
        """)
        summary = dict(fetch_one(cur))

        # 2. Çoklu Kaynaklı Olay Örneklemi (Top 10 Büyük Olay)
        cur.execute("""
            SELECT id, title, article_count, independent_count, salience_score,
                   category, region, review_flag, first_reported_at, last_update_at
            FROM events
            WHERE article_count > 1
            ORDER BY article_count DESC, salience_score DESC
            LIMIT 10;
        """)
        top_clusters = [dict(r) for r in cur.fetchall()]

        # 3. Near-Duplicate İstatistikleri
        cur.execute("""
            SELECT 
                count(*) AS total_articles,
                count(*) FILTER (WHERE near_duplicate_of_id IS NOT NULL) AS dedup_articles,
                count(DISTINCT near_duplicate_of_id) AS distinct_canonical_parents,
                round(
                    count(*) FILTER (WHERE near_duplicate_of_id IS NOT NULL) * 100.0 /
                    NULLIF(count(*), 0), 2
                ) AS dedup_pct
            FROM articles;
        """)
        dedup_stats = dict(fetch_one(cur))

    top_rows_md = "\n".join(
        f"| #{c['id']} | {c['title'][:60]}... | {c['article_count']} | {c['independent_count']} | "
        f"{c['salience_score']} | `{c['category']}` | `{c['region']}` | "
        f"{'⚠️ ' + c['review_flag'] if c['review_flag'] else '-'} |"
        for c in top_clusters
    )

    single_pct = summary["single_article_events"] * 100.0 / max(summary["total_events"], 1)
    multi_pct = summary["multi_article_events"] * 100.0 / max(summary["total_events"], 1)

    total_events = summary["total_events"]
    total_articles = dedup_stats["total_articles"]
    dedup_articles = dedup_stats["dedup_articles"]
    dedup_pct = dedup_stats["dedup_pct"]
    single_events = summary["single_article_events"]
    multi_events = summary["multi_article_events"]
    max_size = summary["max_cluster_size"]
    flagged = summary["review_flagged_events"]
    multi_sources = summary["multi_source_events"]

    md = f"""# POLITIKDESK — PHASE 25 EVENT CLUSTERING & NEWS DEDUPLICATION QUALITY REPORT
**Tarih:** {datetime.now(UTC).isoformat()}  
**Kapsam:** Veritabanı Olayları ({total_events}) ve Makaleler ({total_articles})  
**Kapsam dışı:** Bu rapor yalnız sayım yapar. Doğru birleştirme, yanlış birleştirme ve yanlış bölme oranları elle etiketlenmiş küme üzerinde ölçülür: `python -m eval.run`.  

---

## 1. SAYIMLAR

| Metrik Adı | Ölçülen Değer |
|---|:---:|
| **Toplam Olay (Events)** | **{total_events}** |
| **Tek Makaleli Olaylar** | **{single_events}** (%{single_pct:.1f}) |
| **Çoklu Makaleli Kümeler** | **{multi_events}** (%{multi_pct:.1f}) |
| **Bağımsız Kaynak Çeşitliliği** | **{multi_sources}** |
| **Maksimum Küme Büyüklüğü** | **{max_size} makale** |
| **Near-Duplicate Tekilleştirme** | **{dedup_articles}** (%{dedup_pct}) |
| **Denetim bayraklı olaylar** | **{flagged} olay** |

---

## 2. ÇOKLU KAYNAKLI BÜYÜK OLAY KÜMELERİ (Örneklem)

| Olay ID | Başlık | Makale | Kaynak Grubu | Salience | Kategori | Bölge | İnceleme Durumu |
|:---:|---|:---:|:---:|:---:|:---:|:---:|:---:|
{top_rows_md}
"""
    return md


if __name__ == "__main__":
    print(f"[OK] Rapor: {write_report('kumeleme', generate_clustering_report())}")
