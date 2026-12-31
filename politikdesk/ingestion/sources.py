"""Kaynak yapılandırmasını yükler ve veritabanıyla senkronize eder.

`config/sources.yml` tek gerçek kaynaktır (single source of truth).
Veritabanındaki `sources` tablosu bu dosyadan doldurulur; admin
ekranından yapılan `tos_status` değişiklikleri korunur (F1-17).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from politikdesk.observability import get_logger

log = get_logger(__name__)

CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "sources.yml"


@dataclass(frozen=True)
class SourceConfig:
    slug: str
    name: str
    tier: int
    kind: str
    access_method: str
    tos_status: str
    adapter: str
    independence_group: str | None = None
    base_url: str | None = None
    feed_url: str | None = None
    extra_feeds: list[str] = field(default_factory=list)
    keyword_filter: list[str] = field(default_factory=list)
    topics: list[str] = field(default_factory=list)
    produces_scheduled_events: bool = False
    is_wire_reference: bool = False
    verified: bool = False
    probe: dict[str, Any] = field(default_factory=dict)
    notes: str = ""
    vertical: str = "macro_economy"

    @property
    def is_ingestable(self) -> bool:
        """Bu kaynaktan şu an veri çekilebilir mi?"""
        feed_or_probe = bool(self.feed_url or self.probe)
        has_custom_adapter = self.adapter in {
            "tuik",
            "generic_html",
            "tbmm",
            "sayistay",
            "tuik_sdmx",
            "resmi_gazete",
            "twitter",
        }
        allowed_tos = self.tos_status in {"allowed", "restricted"}
        return allowed_tos and (feed_or_probe or has_custom_adapter)


VALID_VERTICALS = {"macro_economy", "legislation", "social"}
MAX_GLOBAL_SOURCES = 120
MAX_VERTICAL_SOURCES = 30




def load_config(path: Path = CONFIG_PATH) -> tuple[list[SourceConfig], dict[str, Any]]:
    """`config/sources*.yml` dosyasını okur ve doğrular."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Geçersiz yapılandırma biçimi: {path.name}")

    max_sources = int(data.get("max_sources", MAX_VERTICAL_SOURCES))
    default_vertical = data.get("vertical", "macro_economy")
    raw_sources = data.get("sources", [])

    if len(raw_sources) > max_sources:
        raise ValueError(
            f"{len(raw_sources)} kaynak tanımlı ama sert sınır {max_sources} "
            "(Spec §9.2 / D6). Kaynak eklemek Faz 4 kalite hedeflerine bağlıdır."
        )

    seen_slugs: set[str] = set()
    configs: list[SourceConfig] = []
    for s in raw_sources:
        slug = s.get("slug")
        if not slug:
            raise ValueError(f"Eksik kaynak slug'ı: {s}")
        if slug in seen_slugs:
            raise ValueError(f"Tekrarlanan kaynak slug'ı ({path.name}): {slug}")
        seen_slugs.add(slug)

        vert = s.get("vertical") or default_vertical
        if vert not in VALID_VERTICALS:
            log.warning("unrecognized_vertical", slug=slug, vertical=vert)

        configs.append(
            SourceConfig(
                slug=slug,
                name=s["name"],
                tier=int(s["tier"]),
                kind=s["kind"],
                access_method=s["access_method"],
                tos_status=s["tos_status"],
                adapter=s.get("adapter") or _infer_adapter(s),
                independence_group=s.get("independence_group"),
                base_url=s.get("base_url"),
                feed_url=s.get("feed_url"),
                extra_feeds=list(s.get("extra_feeds") or []),
                keyword_filter=list(s.get("keyword_filter") or []),
                topics=list(s.get("topics") or []),
                produces_scheduled_events=bool(s.get("produces_scheduled_events")),
                is_wire_reference=bool(s.get("is_wire_reference")),
                verified=bool(s.get("verified")),
                probe=dict(s.get("probe") or {}),
                notes=s.get("notes", "") or "",
                vertical=vert,
            )
        )
    return configs, data


def _infer_adapter(raw: dict[str, Any]) -> str:
    if raw.get("access_method") == "rss":
        return "rss"
    if raw.get("slug") == "tuik":
        return "tuik"
    if raw.get("slug") == "resmi-gazete":
        return "resmi_gazete"
    if "tbmm" in raw.get("slug", ""):
        return "tbmm"
    if "sayistay" in raw.get("slug", ""):
        return "sayistay"
    if "cb-" in raw.get("slug", "") or "cumhurbaskanligi" in raw.get("slug", ""):
        return "cumhurbaskanligi"
    if raw.get("access_method") == "social" or raw.get("slug", "").startswith("x-"):
        return "twitter"
    return "generic_html"


def load_all_configs(config_dir: Path | None = None) -> list[SourceConfig]:
    """Tüm dikey yapılandırma dosyalarını (sources*.yml) yükler ve global sınırları denetler."""
    cdir = config_dir or (Path(__file__).resolve().parent.parent.parent / "config")
    all_configs: list[SourceConfig] = []
    global_seen: set[str] = set()

    for yml_file in sorted(cdir.glob("sources*.yml")):
        cfgs, _ = load_config(yml_file)
        for cfg in cfgs:
            if cfg.slug in global_seen:
                raise ValueError(
                    f"Dikey dosyaları arasında çakışan slug: {cfg.slug} ({yml_file.name})"
                )
            global_seen.add(cfg.slug)
            all_configs.append(cfg)

    if len(all_configs) > MAX_GLOBAL_SOURCES:
        raise ValueError(
            f"Toplam {len(all_configs)} kaynak tanımlı; "
            f"global azami sınır {MAX_GLOBAL_SOURCES}'dur."
        )

    return all_configs


# Gevşekten kısıtlıya (migration 0001, `sources.tos_status`).
_TOS_ORDER = ("allowed", "restricted", "pending_review", "forbidden")


def _closed_by_sync(cur: Any, slug: str) -> bool:
    """Kaynağı en son kapatan eşitleme miydi, yoksa yönetim ekranı mı?"""
    cur.execute(
        """
        SELECT action FROM audit_log
        WHERE (action = 'source_updated' AND target = %s AND payload ? 'is_active')
           OR (action = 'sources_synced' AND payload->'deactivated_slugs' ? %s)
        ORDER BY id DESC LIMIT 1
        """,
        (f"sources/{slug}", slug),
    )
    row = cur.fetchone()
    return row is not None and row["action"] == "sources_synced"


def sync_to_database(configs: list[SourceConfig] | None = None) -> dict[str, int]:
    """Yapılandırmayı `sources` tablosuna yazar.

    Yönetim ekranındaki (F1-17) kararlar bir dosya senkronizasyonuyla geri
    alınmaz. İki istisna vardır, ikisi de yönetim kararına dokunmaz:

      * Dosyadaki `tos_status` veritabanındakinden DAHA KISITLIYSA uygulanır. Şartlar
        sıkılaştığında alıntı saklamaya devam etmek kabul edilemez; gevşeme ise
        yalnız yönetim ekranından yapılır ve burada günlüğe düşer.
      * Dosyadan çıktığı için BU İŞLEVİN pasife aldığı kaynak dosyaya geri dönünce
        yeniden açılır (son kapatma kaydına bakılır).
    """
    from politikdesk.db import connection

    configs = configs if configs is not None else load_all_configs()
    inserted = updated = 0
    reactivated: list[str] = []
    tightened: list[str] = []

    with connection() as conn, conn.cursor() as cur:
        for cfg in configs:
            cur.execute("SELECT tos_status, is_active FROM sources WHERE slug = %s", (cfg.slug,))
            existing = cur.fetchone()

            if existing is None:
                cur.execute(
                    """
                    INSERT INTO sources (
                        name, slug, tier, kind, independence_group, access_method,
                        tos_status, base_url, feed_url, adapter, extra_feeds,
                        keyword_filter, topics, is_wire_reference, vertical
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        cfg.name,
                        cfg.slug,
                        cfg.tier,
                        cfg.kind,
                        cfg.independence_group,
                        cfg.access_method,
                        cfg.tos_status,
                        cfg.base_url,
                        cfg.feed_url,
                        cfg.adapter,
                        cfg.extra_feeds,
                        cfg.keyword_filter,
                        cfg.topics,
                        cfg.is_wire_reference,
                        cfg.vertical,
                    ),
                )
                inserted += 1
            else:
                current = str(existing["tos_status"])
                if _TOS_ORDER.index(cfg.tos_status) > _TOS_ORDER.index(current):
                    cur.execute(
                        "UPDATE sources SET tos_status = %s WHERE slug = %s",
                        (cfg.tos_status, cfg.slug),
                    )
                    tightened.append(cfg.slug)
                elif cfg.tos_status != current:
                    log.info(
                        "source_tos_differs", source=cfg.slug, db=current, config=cfg.tos_status
                    )
                if not existing["is_active"] and _closed_by_sync(cur, cfg.slug):
                    cur.execute("UPDATE sources SET is_active = TRUE WHERE slug = %s", (cfg.slug,))
                    reactivated.append(cfg.slug)
                cur.execute(
                    """
                    UPDATE sources SET
                        name = %s, tier = %s, kind = %s, independence_group = %s,
                        access_method = %s, base_url = %s, feed_url = %s,
                        adapter = %s, extra_feeds = %s, keyword_filter = %s,
                        topics = %s, is_wire_reference = %s, vertical = %s
                    WHERE slug = %s
                    """,
                    (
                        cfg.name,
                        cfg.tier,
                        cfg.kind,
                        cfg.independence_group,
                        cfg.access_method,
                        cfg.base_url,
                        cfg.feed_url,
                        cfg.adapter,
                        cfg.extra_feeds,
                        cfg.keyword_filter,
                        cfg.topics,
                        cfg.is_wire_reference,
                        cfg.vertical,
                        cfg.slug,
                    ),
                )
                updated += 1

        # YAML dosyalarında yer almayan fakat DB'de aktif kalan artık kaynakları
        # pasife alarak boru hattını kirletmesini önle.
        valid_slugs = [c.slug for c in configs]
        deactivated: list[str] = []
        if valid_slugs:
            cur.execute(
                """
                UPDATE sources SET is_active = FALSE
                WHERE is_active = TRUE AND slug != ALL(%s)
                RETURNING slug
                """,
                (valid_slugs,),
            )
            deactivated = [r["slug"] for r in cur.fetchall()]

        # F4-16: kaynak listesinin değişmesi denetlenmesi gereken bir
        # olaydır — hangi kaynaktan neyi topladığımız ürünün en temel
        # sözleşmesi (Spec §9.2, 8 kaynak sert sınırı). Aynı işlemde
        # yazılır: sync geri sarılırsa iz de geri sarılmalı.
        from politikdesk import audit

        audit.write(
            "sources_synced",
            "config/sources.yml",
            payload={
                "inserted": inserted,
                "updated": updated,
                "deactivated": len(deactivated),
                "deactivated_slugs": deactivated,
                "reactivated_slugs": reactivated,
                "tos_tightened_slugs": tightened,
                "slugs": valid_slugs,
            },
            cursor=cur,
        )
        conn.commit()

    result = {
        "inserted": inserted,
        "updated": updated,
        "deactivated": len(deactivated),
        "reactivated": len(reactivated),
        "tos_tightened": len(tightened),
    }
    log.info("sources_synced", **result)
    return result
