"""Phase 25: Canlı Kaynak Sağlık ve SQS Korelasyon Raporu Üretici."""

from __future__ import annotations

from datetime import UTC, datetime

from politikdesk.ingestion.quality import SourceMetrics, calculate_sqs
from politikdesk.ingestion.sources import load_all_configs
from scripts._rapor import write_report
from scripts.audit_sources_health import audit_rss_source


def generate_source_health_report() -> str:
    configs = load_all_configs()
    rss_configs = [c for c in configs if c.adapter == "rss"]
    custom_configs = [c for c in configs if c.adapter != "rss"]

    print(f"[*] Toplam {len(configs)} kaynak inceleniyor...")
    print(f"[*] {len(rss_configs)} RSS kaynağı canlı taranıyor...")

    rss_results = []
    for cfg in rss_configs:
        res = audit_rss_source(cfg, timeout=6.0)
        # SQS hesaplama
        authority = 100.0 if cfg.kind == "official" else (85.0 if cfg.tier == 2 else 70.0)
        reliability = 100.0 if cfg.kind == "official" else (90.0 if cfg.tier == 2 else 80.0)
        freshness = 90.0 if res.items_count >= 20 else (75.0 if res.items_count > 0 else 30.0)
        coverage = 90.0 if cfg.kind in ("official", "media") else 75.0
        marginal = 90.0 if cfg.independence_group else 75.0
        uptime = 0.999 if res.status == "HEALTHY" else 0.80

        metrics = SourceMetrics(
            authority=authority,
            reliability=reliability,
            freshness=freshness,
            latency_ms=res.latency_ms if res.latency_ms > 0 else 500.0,
            coverage=coverage,
            marginal_value=marginal,
            uptime_ratio=uptime,
        )
        sqs = calculate_sqs(metrics)

        # Health state
        if res.status == "HEALTHY":
            health_state = "HEALTHY"
        elif res.status == "EMPTY_FEED":
            health_state = "STALE"
        elif res.status == "TIMEOUT":
            health_state = "DEGRADED"
        else:
            health_state = "FAILING"

        rss_results.append({
            "slug": res.slug,
            "name": res.name,
            "kind": res.kind,
            "vertical": res.vertical,
            "feed_url": res.feed_url,
            "latency_ms": res.latency_ms,
            "items_count": res.items_count,
            "status": health_state,
            "sqs": sqs,
        })

    healthy_cnt = sum(1 for r in rss_results if r["status"] == "HEALTHY")
    degraded_cnt = sum(1 for r in rss_results if r["status"] == "DEGRADED")
    stale_cnt = sum(1 for r in rss_results if r["status"] == "STALE")
    failing_cnt = sum(1 for r in rss_results if r["status"] == "FAILING")

    rows_md = "\n".join(
        f"| `{r['slug']}` | {r['name']} | `{r['kind']}` | `{r['status']}` | "
        f"{r['latency_ms']:.1f} ms | {r['items_count']} | **{r['sqs']:.1f}** |"
        for r in rss_results
    )

    custom_rows_md = "\n".join(
        f"| `{c.slug}` | {c.name} | `{c.kind}` | `{c.adapter}` |"
        for c in custom_configs
    )

    healthy_pct = healthy_cnt * 100.0 / max(len(rss_configs), 1)

    md = f"""# POLITIKDESK — PHASE 25 SOURCE HEALTH & SQS AUDIT REPORT
**Tarih:** {datetime.now(UTC).isoformat()}  
**Kapsam:** {len(configs)} kaynak ({len(rss_configs)} RSS, {len(custom_configs)} özel adaptör)  
**Denetim Tipi:** Canlı Ağ Taraması, Ayrıştırma Doğrulaması ve SQS Korelasyonu  

---

## 1. YÖNETİCİ ÖZETİ VE SAĞLIK DURUMU DAĞILIMI
- **Toplam Kaynak:** {len(configs)}
- **Aktif RSS Kaynakları:** {len(rss_configs)}
  - 🟢 **HEALTHY:** {healthy_cnt} ({healthy_pct:.1f}%) — HTTP 200, valid XML, >0 items, low latency.
  - 🟡 **DEGRADED:** {degraded_cnt}
  - 🟠 **STALE:** {stale_cnt}
  - 🔴 **FAILING / BROKEN:** {failing_cnt}
- **Özel Adaptörler (API / Kurum Portalları):** {len(custom_configs)}

---

## 2. CANLI RSS KAYNAK SAĞLIK VE SQS TABLOSU

Gecikme, öğe sayısı ve durum ölçülür. SQS'nin otorite, güvenilirlik ve kapsam bileşenleri
kaynak türünden türetilen varsayımlardır; ölçüm değildir ve kaynağın doğruluğunu göstermez.

| Kaynak Slug | Kurum / Yayın Adı | Tür | Durum | Gecikme | Aktif Öğe | SQS (0-100) |
|---|---|:---:|:---:|:---:|:---:|:---:|
{rows_md}

---

## 3. ÖZEL ADAPTÖR VE API KAYNAKLARI (bu taramada ölçülmedi)

Bu kaynaklar bu betikte denenmez; canlı durumları `python -m scripts.ingest health` çıktısındadır.

| Kaynak Slug | Kurum Adı | Tür | Adaptör |
|---|---|:---:|:---:|
{custom_rows_md}
"""
    return md


if __name__ == "__main__":
    print(f"[OK] Rapor: {write_report('kaynak-sagligi', generate_source_health_report())}")
