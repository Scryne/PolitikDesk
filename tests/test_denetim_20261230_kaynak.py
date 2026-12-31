"""Denetim 2026-12-30: kaynak tarihleri, menü bağlantıları, robots ve kaynak eşitleme."""

from __future__ import annotations

import inspect
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from politikdesk.context.official_calendar import OfficialCalendarFetcher
from politikdesk.ingestion import http as http_module
from politikdesk.ingestion.adapters.links import item_url
from politikdesk.ingestion.adapters.resmi_gazete import ResmiGazeteAdapter
from politikdesk.ingestion.adapters.rss import RssAdapter, parse_feed_date
from politikdesk.ingestion.adapters.sayistay import CumhurbaskanligiAdapter, SayistayAdapter
from politikdesk.ingestion.adapters.tbmm import TbmmAdapter
from politikdesk.ingestion.adapters.twitter import TwitterAdapter
from politikdesk.ingestion.sources import load_all_configs, sync_to_database
from politikdesk.turkce import ISTANBUL, long_date

TBMM = "https://www.tbmm.gov.tr"


class _Http:
    """Adrese göre gövde döner; istek kaydı tutar."""

    def __init__(self, pages: dict[str, str], default: str = "") -> None:
        self.pages, self.default, self.calls = pages, default, []

    def get(self, url: str, **_kw: object) -> SimpleNamespace:
        self.calls.append(url)
        body = next((b for part, b in self.pages.items() if part in url), self.default)
        return SimpleNamespace(text=body, status_code=200)

    def close(self) -> None:
        """Kapatılacak bağlantı yok."""


# ---------------------------------------------------------- 32: tarih biçimi
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("17 Ara 2026 14:00:00", datetime(2026, 12, 17, 11, 0, tzinfo=UTC)),
        ("22 Tem 2024 17:13:31", datetime(2024, 7, 22, 14, 13, 31, tzinfo=UTC)),
        ("3 Ağu 2026 10:00", datetime(2026, 8, 3, 7, 0, tzinfo=UTC)),
        ("2026-12-31 05:32:50", datetime(2026, 12, 31, 5, 32, 50, tzinfo=UTC)),
        ("31 Şub 2026 10:00:00", None),
    ],
)
def test_turkish_feed_dates(raw: str, expected: datetime | None) -> None:
    assert parse_feed_date(raw) == expected


# --------------------------------------- 33: büyük harfli Türkçe başlık
def test_keyword_filter_matches_uppercase_turkish() -> None:
    feed = (
        "<rss><channel><item><title>FAİZ KARARI AÇIKLANDI</title>"
        "<link>https://x.test/1</link></item></channel></rss>"
    )
    assert len(RssAdapter("s", "u", keyword_filter=["faiz kararı"]).parse(feed)) == 1


# --------------------------------------------- 77: menü bağlantısı ≠ kayıt
@pytest.mark.parametrize(
    ("href", "title"),
    [
        ("/yasama/kanun-teklifleri", "Kanun Teklifleri"),
        ("/kanun-ve-karar-bilgi-sistemi", "KANUN VE KARAR BİLGİ SİSTEMİ"),
        ("/Yasama/Gecmis-Kanun-Teklifleri", "GEÇMİŞ DÖNEM KANUN TASARI VE TEKLİFLERİ İÇİN TIKLAYINIZ"),
        ("/Tutanaklar/GizliOturumTutanaklari", "Gizli Oturum Tutanakları"),
        ("#", "TUTANAKLAR"),
        ("https://baska.test/yasama/teklif/1", "Başka sitedeki kanun teklifi haberi"),
        ("javascript:void(0)", "Kanun teklifi sorgu formunu aç"),
    ],
)
def test_navigation_links_are_not_records(href: str, title: str) -> None:
    html = f'<a href="{href}">{title}</a>'
    adapter = TbmmAdapter(http=_Http({}, html))  # type: ignore[arg-type]
    items = adapter.fetch()
    assert [i.url for i in items] == []


def test_item_url_keeps_real_records() -> None:
    page = f"{TBMM}/yasama/kanun-teklifleri"
    title = "Vergi Usul Kanununda Değişiklik Teklifi"
    assert item_url("/yasama/teklif/123", title, page) == f"{TBMM}/yasama/teklif/123"
    assert item_url(page, title, page) is None


def test_tbmm_reads_the_dated_transcript_table() -> None:
    today = datetime.now(ISTANBUL).date()
    recent, old = today - timedelta(days=5), today - timedelta(days=60)
    row = (
        '<tr><td><a data-fancybox="iframe" href="/Tutanaklar/Tutanak?Id=f91a5eea-36e3">'
        "{n} . Birleşim</a></td><td>{day} Çarşamba</td><td><b>Ham</b></td></tr>"
    )
    http = _Http(
        {
            "TutanakMetinleri?": "<table>"
            + row.format(n=41, day=long_date(recent))
            + row.format(n=9, day=long_date(old)).replace("f91a", "aaaa")
            + "</table>",
            "/Tutanaklar/TutanakMetinleri": (
                '<a href="/Tutanaklar/DoneminTutanakMetinleri?Donem=27&amp;YasamaYili=6">e</a>'
                '<a href="/Tutanaklar/DoneminTutanakMetinleri?Donem=28&amp;YasamaYili=5">y</a>'
            ),
        }
    )
    items = TbmmAdapter(http=http).fetch()  # type: ignore[arg-type]
    assert http.calls[-1].endswith("Donem=28&YasamaYili=5")
    assert [i.title for i in items] == [
        "TBMM Genel Kurulu 41. Birleşim Tutanağı (28. Dönem 5. Yasama Yılı)"
    ]
    assert items[0].published_at is not None
    assert items[0].published_at.astimezone(ISTANBUL).date() == recent


# --------------------------------------------------- 34: kimlik ve robots
def test_no_source_pretends_to_be_a_browser() -> None:
    assert not hasattr(http_module, "BROWSER_USER_AGENT")
    owners = [
        TbmmAdapter(), SayistayAdapter(), CumhurbaskanligiAdapter(), ResmiGazeteAdapter(),
        OfficialCalendarFetcher(),
    ]  # fmt: skip
    for owner in owners:
        client = owner.http
        assert client is not None
        assert client.respect_robots, type(owner).__name__
        assert "Mozilla" not in inspect.getsource(type(owner))
        client.close()


# ----------------------------------------------------------------- 31: X
def _oembed(html: str) -> TwitterAdapter:
    adapter = TwitterAdapter("x-kisi", handle="kisi", http=_Http({}))  # type: ignore[arg-type]
    body = SimpleNamespace(status_code=200, text="", json=lambda: {"html": html, "author_name": "k"})
    adapter.oembed_http = SimpleNamespace(get=lambda *_a, **_k: body)  # type: ignore[assignment]
    return adapter


def test_oembed_without_a_post_creates_nothing() -> None:
    adapter = _oembed('<a class="twitter-timeline" href="https://x.com/kisi">Posts by kisi</a>')
    assert adapter.fetch() == []
    assert any("gönderi yok" in f for f in adapter.drain_failures())


def test_oembed_date_comes_from_the_post_itself() -> None:
    block = (
        '<blockquote class="twitter-tweet"><p>Metin</p>&mdash; K (@kisi) '
        '<a href="https://twitter.com/kisi/status/{id}">{date}</a></blockquote>'
    )
    # 1212092628029698048: X'in kimlik belgesindeki 2019-12-31 tarihli örnek gönderi.
    exact = _oembed(block.format(id="1212092628029698048", date="December 31, 2019")).fetch()
    assert exact[0].published_at is not None
    assert exact[0].published_at.date().isoformat() == "2019-12-31"
    spoken = _oembed(block.format(id="123", date="July 30, 2026")).fetch()
    assert spoken[0].published_at == datetime(2026, 7, 30, tzinfo=UTC)
    assert _oembed(block.format(id="123", date="geçen gün")).fetch() == []


# ------------------------------------------------------ 36: kaynak eşitleme
@pytest.mark.db
def test_sync_tightens_terms_and_reopens_only_its_own_closures(db_conn) -> None:  # noqa: ANN001
    configs = load_all_configs()
    target = next(c for c in configs if c.tos_status == "allowed")

    def _row() -> tuple[str, bool]:
        with db_conn.cursor() as cur:
            cur.execute(
                "SELECT tos_status, is_active FROM sources WHERE slug = %s", (target.slug,)
            )
            row = cur.fetchone()
        db_conn.commit()
        return row["tos_status"], row["is_active"]

    with db_conn.cursor() as cur:
        cur.execute("SELECT slug, tos_status, is_active FROM sources")
        before = [dict(r) for r in cur.fetchall()]
        cur.execute("SELECT coalesce(max(id), 0) AS n FROM audit_log")
        last_audit = cur.fetchone()["n"]
    db_conn.commit()
    try:
        sync_to_database(configs)
        with db_conn.cursor() as cur:
            cur.execute(
                "UPDATE sources SET is_active = TRUE, tos_status = 'allowed' WHERE slug = %s",
                (target.slug,),
            )
        db_conn.commit()

        others = [c for c in configs if c.slug != target.slug]
        sync_to_database(others)
        assert _row() == ("allowed", False)
        sync_to_database(configs)
        assert _row() == ("allowed", True), "eşitlemenin kapattığı kaynak geri açılmalı"

        sync_to_database([*others, replace(target, tos_status="restricted")])
        assert _row()[0] == "restricted"
        sync_to_database(configs)
        assert _row()[0] == "restricted", "gevşetme yalnız yönetim ekranından"

        with db_conn.cursor() as cur:
            cur.execute("UPDATE sources SET is_active = FALSE WHERE slug = %s", (target.slug,))
            cur.execute(
                "INSERT INTO audit_log (actor, action, target, payload) VALUES "
                "('user:admin', 'source_updated', %s, '{\"is_active\": false}')",
                (f"sources/{target.slug}",),
            )
        db_conn.commit()
        sync_to_database(configs)
        assert _row()[1] is False, "yönetim kararı geri alınmaz"
    finally:
        known = [r["slug"] for r in before]
        with db_conn.cursor() as cur:
            cur.execute("DELETE FROM audit_log WHERE id > %s", (last_audit,))
            cur.execute("DELETE FROM sources WHERE slug != ALL(%s)", (known,))
            for r in before:
                cur.execute(
                    "UPDATE sources SET tos_status = %s, is_active = %s WHERE slug = %s",
                    (r["tos_status"], r["is_active"], r["slug"]),
                )
        db_conn.commit()
