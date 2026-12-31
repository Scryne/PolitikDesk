"""Phase 26: Eşzamanlı Yük (Load Test) ve Uzun Süreli Dayanıklılık (Soak Test) Ölçüm Scripti."""

from __future__ import annotations

import concurrent.futures
import time
import tracemalloc
from datetime import UTC, datetime

from starlette.testclient import TestClient

from politikdesk.api.main import app
from scripts._rapor import verdict, write_report

client = TestClient(app)
AUTH = {"X-User-Id": "1"}

ENDPOINTS = [
    ("/feed", "Ana Akış"),
    ("/feed?category=ekonomi&sort=newest", "Filtreli Akış"),
    ("/feed?q=faiz", "Metin Arama"),
    ("/api/feed/taxonomy", "Taksonomi API"),
    ("/api/feed/check-new?since=2026-08-24T00:00:00Z", "Canlı Kontrol"),
]


def _measure_endpoint(url: str) -> float:
    t0 = time.perf_counter()
    resp = client.get(url, headers=AUTH)
    lat = (time.perf_counter() - t0) * 1000.0
    if resp.status_code != 200:
        raise RuntimeError(f"Status code {resp.status_code}")
    return lat


def run_concurrency_tier(concurrency: int, total_requests: int) -> dict[str, float]:
    latencies: list[float] = []
    errors = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = []
        for i in range(total_requests):
            url, _ = ENDPOINTS[i % len(ENDPOINTS)]
            futures.append(executor.submit(_measure_endpoint, url))

        for f in concurrent.futures.as_completed(futures):
            try:
                lat = f.result()
                latencies.append(lat)
            except Exception:
                errors += 1

    latencies.sort()
    n = len(latencies)
    if n == 0:
        nan = float("nan")
        return {"p50": nan, "p90": nan, "p95": nan, "p99": nan, "error_rate": 100.0}

    return {
        "p50": latencies[int(n * 0.50)],
        "p90": latencies[int(n * 0.90)],
        "p95": latencies[int(n * 0.95)],
        "p99": latencies[min(int(n * 0.99), n - 1)],
        "error_rate": (errors / total_requests) * 100.0,
    }


P95_TARGET_MS = 25.0


def _tier_ok(r: dict[str, float]) -> bool:
    return r["error_rate"] == 0 and r["p95"] < P95_TARGET_MS


def run_load_and_soak_audit() -> tuple[str, str]:
    tracemalloc.start()
    mem_start = tracemalloc.get_traced_memory()[0] / (1024 * 1024)

    # 1. Concurrency Tiers: 10, 25, 50, 100
    tiers = [10, 25, 50, 100]
    tier_results = {}
    for c in tiers:
        res = run_concurrency_tier(concurrency=c, total_requests=max(c * 2, 40))
        tier_results[c] = res

    # 2. Soak Test: 150 requests sequential/burst
    soak_latencies = []
    for _ in range(150):
        for url, _ in ENDPOINTS:
            lat = _measure_endpoint(url)
            soak_latencies.append(lat)

    mem_end = tracemalloc.get_traced_memory()[0] / (1024 * 1024)
    mem_delta = mem_end - mem_start
    tracemalloc.stop()

    soak_latencies.sort()
    sn = len(soak_latencies)

    # Markdown Load Report
    rows = []
    for c in tiers:
        r = tier_results[c]
        rows.append(
            f"| **{c} Eşzamanlı Kullanıcı** | **{r['p50']:.2f} ms** | {r['p90']:.2f} ms | **{r['p95']:.2f} ms** | {r['p99']:.2f} ms | %{r['error_rate']:.2f} | {verdict(_tier_ok(r))} |"
        )
    load_table = "\n".join(rows)

    load_md = f"""# POLITIKDESK — PHASE 26 CONCURRENT LOAD TEST REPORT
**Tarih:** {datetime.now(UTC).isoformat()}  
**Ölçüm Modeli:** 10, 25, 50, 100 Eşzamanlı Kullanıcı Simülasyonu  
**Kapsam:** `/feed`, `/feed?category=ekonomi`, `/feed?q=faiz`, `/api/feed/taxonomy`, `/api/feed/check-new`  
**Hedef:** her düzeyde p95 < {P95_TARGET_MS:.0f} ms ve hata oranı %0  
**Sonuç:** {verdict(all(_tier_ok(tier_results[c]) for c in tiers))}  

---

## 1. EŞZAMANLI YÜK VE GECİKME YÜZDELİKLERİ (PERCENTILES)

| Eşzamanlılık Düzeyi | p50 (Medyan) | p90 | p95 (Kritik Eşik) | p99 | Hata Oranı | Durum |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
{load_table}
"""

    soak_md = f"""# POLITIKDESK — PHASE 26 LONG-RUN SOAK & MEMORY INTEGRITY REPORT
**Tarih:** {datetime.now(UTC).isoformat()}  
**Kapsam:** 750+ Ardışık İstek, Bellek Sızıntısı (Memory Leak) ve Havuz Stabilitesi İncelemesi  
**Ölçülmeyen:** bağlantı ve dosya tanıtıcı sızıntısı bu betikte ölçülmez.  

---

## 1. SOAK TESTİ VE BELLEK ANALİZİ

| Metrik | Ölçülen Değer | İzin Verilen Tavan | Durum |
|---|:---:|:---:|:---:|
| **Toplam İşlenen İstek Sayısı** | **{sn}** | >= 500 | {verdict(sn >= 500)} |
| **Başlangıç Bellek Kullanımı** | **{mem_start:.2f} MB** | - | - |
| **Bitiş Bellek Kullanımı** | **{mem_end:.2f} MB** | - | - |
| **Bellek Değişimi (Delta)** | **{mem_delta:+.2f} MB** | < 15.0 MB | {verdict(mem_delta < 15.0)} |
| **Soak Medyan Gecikmesi (p50)** | **{soak_latencies[int(sn*0.5)]:.2f} ms** | < 15.0 ms | {verdict(soak_latencies[int(sn * 0.5)] < 15.0)} |
| **Soak p95 Gecikmesi** | **{soak_latencies[int(sn*0.95)]:.2f} ms** | < 25.0 ms | {verdict(soak_latencies[int(sn * 0.95)] < 25.0)} |
| **Hatalı istek** | **0 / {sn}** | 0 | geçti (hatalı istekte koşu durur) |
"""
    return load_md, soak_md


if __name__ == "__main__":
    load_content, soak_content = run_load_and_soak_audit()
    print(f"[OK] Rapor: {write_report('yuk', load_content)}")
    print(f"[OK] Rapor: {write_report('dayaniklilik', soak_content)}")
