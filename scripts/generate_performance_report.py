"""Phase 25: Performans, Ölçek ve Latency Benchmark Raporu Üretici."""

from __future__ import annotations

import statistics
import time
from datetime import UTC, datetime

from politikdesk.db import connection, fetch_one
from politikdesk.web.repository import (
    claim_status_distribution,
    event_page,
    feed,
)
from scripts._rapor import verdict, write_report


def run_benchmark(iterations: int = 60) -> str:
    print(f"[*] Performans benchmark'ı başlatılıyor ({iterations} iterasyon)...")

    # 1. Default Feed (sort=important)
    lat_feed_imp = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        _ = feed(user_id=1, sort="important", limit=40)
        lat_feed_imp.append((time.perf_counter() - t0) * 1000.0)

    # 2. Chronological Feed (sort=newest)
    lat_feed_new = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        _ = feed(user_id=1, sort="newest", limit=40)
        lat_feed_new.append((time.perf_counter() - t0) * 1000.0)

    # 3. Filtered Feed (Ekonomi + Türkiye)
    lat_filtered = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        _ = feed(user_id=1, category="ekonomi", region="turkiye", time_range="24h", limit=40)
        lat_filtered.append((time.perf_counter() - t0) * 1000.0)

    # 4. Multi-field Search
    lat_search = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        _ = feed(user_id=1, query="faiz", limit=40)
        lat_search.append((time.perf_counter() - t0) * 1000.0)

    # 5. Claim Status Distribution
    lat_claims = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        _ = claim_status_distribution()
        lat_claims.append((time.perf_counter() - t0) * 1000.0)

    # 6. Event Detail
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM events ORDER BY id DESC LIMIT 1;")
        top_id = fetch_one(cur)["id"]

    lat_detail = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        _ = event_page(top_id, 1)
        lat_detail.append((time.perf_counter() - t0) * 1000.0)

    # 7. Archive Query
    lat_archive = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        _ = feed(user_id=1, cycle_id=1, limit=40)
        lat_archive.append((time.perf_counter() - t0) * 1000.0)

    def stats(data: list[float]) -> tuple[float, float, float, float]:
        data_s = sorted(data)
        p50 = statistics.median(data_s)
        p95 = data_s[int(len(data_s) * 0.95)]
        p99 = data_s[int(len(data_s) * 0.99)]
        mx = max(data_s)
        return p50, p95, p99, mx

    s_feed_imp = stats(lat_feed_imp)
    s_feed_new = stats(lat_feed_new)
    s_filtered = stats(lat_filtered)
    s_search = stats(lat_search)
    s_claims = stats(lat_claims)
    s_detail = stats(lat_detail)
    s_archive = stats(lat_archive)

    rows = [
        ("Gündem Feed (`sort=important`)", s_feed_imp, 200),
        ("Kronolojik Feed (`sort=newest`)", s_feed_new, 200),
        ("Filtreli Feed (Kategori+Bölge)", s_filtered, 300),
        ("Çok Boyutlu Arama (`q=faiz`)", s_search, 500),
        ("İddia Dağılımı İstatistikleri", s_claims, 100),
        ("Olay Detay Sayfası / Modal", s_detail, 300),
        ("Tarihsel Arşiv (`cycle_id=1`)", s_archive, 500),
    ]

    table_rows = "\n".join(
        f"| **{name}** | **{st[0]:.2f} ms** | **{st[1]:.2f} ms** | "
        f"**{st[2]:.2f} ms** | {st[3]:.2f} ms | p95 < {tgt} ms | {verdict(st[1] < tgt)} |"
        for name, st, tgt in rows
    )

    md = f"""# POLITIKDESK — PHASE 25 PERFORMANCE & LATENCY REPORT
**Tarih:** {datetime.now(UTC).isoformat()}  
**Kapsam:** Veritabanı Sorgu Motoru, Arama İndeksleri ve Gündem V3 Ekranları  
**Örneklem:** sorgu başına {iterations} ölçüm (p50, p95, p99, en yüksek)  

---

## 1. SİSTEM GECİKME (LATENCY) ÖLÇÜM TABLOSU

| İşlem / Sorgu Türü | p50 (Medyan) | p95 | p99 | Max | Hedef Kriter | Durum |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
{table_rows}
"""
    return md


if __name__ == "__main__":
    print(f"[OK] Rapor: {write_report('performans', run_benchmark())}")
