"""Phase 26: Database Forensic Audit Raporu Üretici."""

from __future__ import annotations

from datetime import UTC, datetime

from politikdesk.db import connection, fetch_one
from scripts._rapor import verdict, write_report


def run_forensic_audit() -> str:
    with connection() as conn, conn.cursor() as cur:
        # 1. Row counts
        tables = [
            "articles", "events", "claims", "evidence", "sources",
            "publication_cycles", "event_relations", "event_entities",
            "entities", "event_feedback", "audit_log", "indicator_observations"
        ]
        counts = {}
        for tbl in tables:
            cur.execute(f"SELECT count(*) AS cnt FROM {tbl};")
            counts[tbl] = fetch_one(cur)["cnt"]

        # 2. Timestamp analysis
        cur.execute("""
            SELECT 
                min(first_seen_at) AS min_seen, max(first_seen_at) AS max_seen,
                min(published_at) AS min_pub, max(published_at) AS max_pub,
                count(*) FILTER (WHERE published_at IS NULL) AS null_pub,
                count(*) FILTER (WHERE first_seen_at IS NULL) AS null_seen
            FROM articles;
        """)
        art_times = dict(fetch_one(cur))

        cur.execute("""
            SELECT 
                min(created_at) AS min_created, max(created_at) AS max_created,
                min(first_reported_at) AS min_reported, max(first_reported_at) AS max_reported,
                min(last_update_at) AS min_updated, max(last_update_at) AS max_updated,
                count(*) FILTER (WHERE first_reported_at IS NULL) AS null_reported,
                count(*) FILTER (WHERE last_update_at IS NULL) AS null_updated
            FROM events;
        """)
        evt_times = dict(fetch_one(cur))

        # 3. Foreign Key & Orphan Records
        cur.execute("""
            SELECT count(*) AS cnt FROM articles a LEFT JOIN events e ON e.id = a.event_id 
            WHERE a.event_id IS NOT NULL AND e.id IS NULL;
        """)
        orphan_articles = fetch_one(cur)["cnt"]

        cur.execute("""
            SELECT count(*) AS cnt FROM claims c LEFT JOIN events e ON e.id = c.event_id 
            WHERE c.event_id IS NOT NULL AND e.id IS NULL;
        """)
        orphan_claims = fetch_one(cur)["cnt"]

        cur.execute("""
            SELECT count(*) AS cnt FROM evidence ev LEFT JOIN claims c ON c.id = ev.claim_id 
            WHERE ev.claim_id IS NOT NULL AND c.id IS NULL;
        """)
        orphan_evidence = fetch_one(cur)["cnt"]

        # 4. Duplicate Hashes / URLs
        cur.execute("""
            SELECT count(*) - count(DISTINCT canonical_url) AS dup_urls,
                   count(*) - count(DISTINCT content_hash) AS dup_content_hashes
            FROM articles;
        """)
        dup_stats = dict(fetch_one(cur))

        # 5. Invariant Checks
        cur.execute("""
            SELECT count(*) AS cnt FROM events e
            LEFT JOIN articles a ON a.event_id = e.id
            GROUP BY e.id, e.article_count
            HAVING e.article_count <> count(a.id);
        """)
        mismatched_counts = len(cur.fetchall())

        cur.execute("""
            SELECT count(*) AS cnt FROM events 
            WHERE first_reported_at > last_update_at + interval '1 second';
        """)
        inverted_event_times = fetch_one(cur)["cnt"]

        cur.execute("""
            SELECT
              (SELECT count(*) FROM publication_cycles
                WHERE status = 'archived' AND (ended_at IS NULL OR ended_at < started_at))
                AS bad_archives,
              (SELECT count(*) FROM publication_cycles WHERE status = 'active') AS active_cycles,
              (SELECT count(*) FROM articles WHERE published_at < '2000-01-01') AS ancient,
              (SELECT count(*) FROM articles WHERE published_at > now() + interval '24 hours')
                AS future_articles,
              (SELECT count(*) FROM events
                WHERE first_reported_at > now() + interval '24 hours') AS future_events,
              (SELECT count(*) FROM articles a JOIN events e ON e.id = a.event_id
                WHERE a.cycle_id IS DISTINCT FROM e.cycle_id) AS cross_cycle
        """)
        extra = dict(fetch_one(cur))

    checks = [
        ("`event.article_count == count(articles)`", mismatched_counts == 0, mismatched_counts),
        ("`article.event_id` var olan olayı gösterir", orphan_articles == 0, orphan_articles),
        ("`claim.event_id` var olan olayı gösterir", orphan_claims == 0, orphan_claims),
        ("`evidence.claim_id` var olan iddiayı gösterir", orphan_evidence == 0, orphan_evidence),
        ("Arşiv döngüsünün bitişi başlangıcından sonra", extra["bad_archives"] == 0,
         extra["bad_archives"]),
        ("Tam bir aktif döngü var", extra["active_cycles"] == 1, extra["active_cycles"]),
        ("`first_reported_at <= last_update_at`", inverted_event_times == 0, inverted_event_times),
        ("2000 öncesi `published_at` yok", extra["ancient"] == 0, extra["ancient"]),
        ("24 saatten ileri tarihli kayıt yok",
         extra["future_articles"] + extra["future_events"] == 0,
         extra["future_articles"] + extra["future_events"]),
        ("Makale ile olayı aynı döngüde", extra["cross_cycle"] == 0, extra["cross_cycle"]),
    ]
    passed = sum(1 for _, ok, _ in checks if ok)
    counts_md = "\n".join(f"| {name} | {n} |" for name, n in counts.items())
    checks_md = "\n".join(
        f"| {i} | {rule} | {found} | {verdict(ok)} |"
        for i, (rule, ok, found) in enumerate(checks, 1)
    )

    md = f"""# POLITIKDESK — VERİTABANI BÜTÜNLÜK RAPORU
**Tarih:** {datetime.now(UTC).isoformat()}  
**Sonuç:** {passed}/{len(checks)} kural sağlanıyor  

---

## 1. Kayıt sayıları

| Tablo | Satır |
|---|:---:|
{counts_md}

---

## 2. Zaman damgaları

- **Makale ilk görülme:** `{art_times['min_seen']}` -> `{art_times['max_seen']}` (boş: {art_times['null_seen']})
- **Makale yayın tarihi:** `{art_times['min_pub']}` -> `{art_times['max_pub']}` (boş: {art_times['null_pub']})
- **Olay ilk raporlanma:** `{evt_times['min_reported']}` -> `{evt_times['max_reported']}` (boş: {evt_times['null_reported']})
- **Olay son güncelleme:** `{evt_times['min_updated']}` -> `{evt_times['max_updated']}` (boş: {evt_times['null_updated']})
- **Yinelenen adres:** {dup_stats.get('dup_urls', 0)}, **yinelenen içerik özeti:** {dup_stats.get('dup_content_hashes', 0)}

---

## 3. Kurallar

| # | Kural | Bulunan | Sonuç |
|:---:|---|:---:|:---:|
{checks_md}
"""
    return md


if __name__ == "__main__":
    print(f"[OK] Rapor: {write_report('veritabani', run_forensic_audit())}")
