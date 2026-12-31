"""Phase 26: 101 Kaynak ve Adaptör Doğrulama, Envanter Açıklama ve Zincir Denetimi."""

from __future__ import annotations

from datetime import UTC, datetime

from politikdesk.db import connection
from politikdesk.ingestion.sources import load_all_configs
from scripts._rapor import verdict, write_report


def run_source_validation() -> str:
    configs = load_all_configs()
    yaml_slugs = {c.slug: c for c in configs}

    with connection() as conn, conn.cursor() as cur:
        # DB sources
        cur.execute("SELECT id, slug, name, kind, adapter, is_active, vertical FROM sources ORDER BY id;")
        db_sources = [dict(r) for r in cur.fetchall()]
        db_slugs = {r["slug"]: r for r in db_sources}

        # Article counts per source in DB
        cur.execute("""
            SELECT s.slug, s.adapter, s.kind, count(a.id) AS article_count,
                   max(a.first_seen_at) AS latest_seen
            FROM sources s
            LEFT JOIN articles a ON a.source_id = s.id
            GROUP BY s.slug, s.adapter, s.kind
            ORDER BY article_count DESC;
        """)
        source_article_counts = [dict(r) for r in cur.fetchall()]

        # Adapter distribution
        cur.execute("SELECT adapter, count(*) AS cnt FROM sources GROUP BY adapter ORDER BY cnt DESC;")
        adapter_counts = [dict(r) for r in cur.fetchall()]

        # Kind distribution
        cur.execute("SELECT kind, count(*) AS cnt FROM sources GROUP BY kind ORDER BY cnt DESC;")
        kind_counts = [dict(r) for r in cur.fetchall()]

        # Active vs Inactive
        cur.execute("SELECT is_active, count(*) AS cnt FROM sources GROUP BY is_active;")
        active_counts = {r["is_active"]: r["cnt"] for r in cur.fetchall()}

    # Discrepancy checks
    missing_in_db = set(yaml_slugs.keys()) - set(db_slugs.keys())
    missing_in_yaml = set(db_slugs.keys()) - set(yaml_slugs.keys())

    adapter_table_md = "\n".join(
        f"| `{a['adapter']}` | **{a['cnt']}** | {'Canlı RSS Taraması' if a['adapter'] == 'rss' else ('Twitter Bridge API' if a['adapter'] == 'twitter' else 'Özel Kurum API / Portal Adaptörü')} |"
        for a in adapter_counts
    )

    kind_table_md = "\n".join(
        f"| `{k['kind']}` | **{k['cnt']}** |"
        for k in kind_counts
    )

    top_producing_md = "\n".join(
        f"| `{s['slug']}` | `{s['adapter']}` | `{s['kind']}` | **{s['article_count']}** | `{s['latest_seen']}` |"
        for s in source_article_counts[:20]
    )

    md = f"""# POLITIKDESK — PHASE 26 SOURCE & INGESTION ARCHITECTURE VALIDATION
**Tarih:** {datetime.now(UTC).isoformat()}  
**Kapsam:** {len(configs)} kaynak. Yalnız yapılandırma ile veritabanı karşılaştırılır; ağ, ayrıştırma ve kayıt zinciri burada denenmez.  
**Mutabakat:** {verdict(not missing_in_db and not missing_in_yaml)}  

---

## 1. MUTABAKAT VE DAĞILIM MATRİSİ

### A. Adaptör Dağılımı
| Adaptör Adı | Kaynak Sayısı | İşleyiş Modeli |
|---|:---:|---|
{adapter_table_md}

### B. Tür (Kind) Dağılımı
| Kaynak Türü (Kind) | Toplam Adet |
|---|:---:|
{kind_table_md}

### C. YAML Config vs PostgreSQL DB Mutabakatı
- **YAML Config Kaynak Sayısı:** {len(configs)}
- **Veritabanı (`sources` tablosu) Kaynak Sayısı:** {len(db_sources)}
- **Aktif Kaynak Sayısı (`is_active = TRUE`):** {active_counts.get(True, 0)}
- **Pasif Kaynak Sayısı (`is_active = FALSE`):** {active_counts.get(False, 0)}
- **YAML'de olup DB'de olmayan (Missing in DB):** {len(missing_in_db)} {sorted(missing_in_db)}
- **DB'de olup YAML'de olmayan (Missing in YAML):** {len(missing_in_yaml)} {sorted(missing_in_yaml)}

---

## 2. EN ÇOK MAKALE ÜRETEN KAYNAKLAR (Örneklem)

| Kaynak Slug | Adaptör | Tür | Toplam Makale | Son Görülme |
|---|:---:|:---:|:---:|:---:|
{top_producing_md}
"""
    return md


if __name__ == "__main__":
    print(f"[OK] Rapor: {write_report('kaynak-mutabakati', run_source_validation())}")
