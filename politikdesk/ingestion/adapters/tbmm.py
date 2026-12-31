"""TBMM Yasama, Genel Kurul Tutanağı ve Komisyon Adaptörü (S1 · Spec v3.4 §5, §8.3 R8).

Türkiye Büyük Millet Meclisi'nin birincil yasama ve denetim kayıtlarını toplar:
1. Kanun Teklifleri (yasama süreci, teklif sahibi, komisyon aşaması)
2. Genel Kurul Tutanakları (konuşma ve beyan metinleri, oylamalar)
3. Komisyon Gündemleri ve Takvimi (Plan ve Bütçe vb.)

Bu adaptör, Siyaset Dikeyinde R8 "beyan kaydı" kuralının ve vaat (promise)
iddialarının en temel birincil veri kaynağıdır (Tier 1).
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from html import unescape

from politikdesk.ingestion.adapters.base import FailureRecorder, registry
from politikdesk.ingestion.adapters.links import item_url
from politikdesk.ingestion.http import HttpClient
from politikdesk.ingestion.models import RawItem
from politikdesk.observability import get_logger
from politikdesk.turkce import ISTANBUL, MONTHS_LONG, fold_tr, long_date

log = get_logger(__name__)

# Tutanak birleşimden günler sonra yayımlanır; pencere bu gecikmeyi karşılar.
_SESSION_DAYS = 14
_SESSION_LINK = re.compile(r"Donem=(\d+)&YasamaYili=(\d+)")
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.IGNORECASE | re.DOTALL)
_TRANSCRIPT_LINK = re.compile(r'href="(/Tutanaklar/Tutanak\?Id=[0-9a-fA-F-]+)"')
_TAGS = re.compile(r"<[^>]+>")
_ANCHOR = re.compile(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)


def clean_text(raw: str) -> str:
    text = unescape(_TAGS.sub("", raw))
    return re.sub(r"\s+", " ", text).strip()


class TbmmAdapter(FailureRecorder):
    """TBMM Kanun Teklifleri, Tutanaklar ve Komisyon Gündemi toplayıcısı."""

    slug = "tbmm"

    def __init__(
        self,
        slug: str = "tbmm",
        *,
        base_url: str = "https://www.tbmm.gov.tr",
        http: HttpClient | None = None,
        keyword_filter: list[str] | None = None,
        days_back: int = 3,
        feed_url: str | None = None,
    ) -> None:
        super().__init__()
        self.slug = slug
        self.base_url = base_url.rstrip("/")
        self.feed_url = feed_url
        self.http = http or HttpClient(
            timeout=30.0,
            max_retries=4,
        )
        self.keyword_filter = [fold_tr(k) for k in (keyword_filter or [])]
        self.days_back = days_back

    def fetch(self) -> list[RawItem]:
        items: list[RawItem] = []
        seen: set[str] = set()

        # 1. Kanun Teklifleri sayfası / akışı
        proposal_urls = [
            f"{self.base_url}/yasama/kanun-teklifleri",
            f"{self.base_url}/kanunteklifleri",
        ]
        if self.feed_url:
            proposal_urls.insert(0, self.feed_url)

        for url in proposal_urls[:2]:
            try:
                resp = self.http.get(url, source_slug=self.slug)
                parsed = self._parse_proposals(resp.text, url)
                for item in parsed:
                    if item.url not in seen:
                        seen.add(item.url)
                        items.append(item)
                if parsed:
                    break
            except Exception as exc:  # noqa: BLE001
                self.record_failure(url, exc)
                log.warning(
                    "tbmm_proposals_failed",
                    url=url,
                    error=type(exc).__name__,
                    detail=str(exc)[:200],
                )

        # 2. Tutanaklar: dönem listesi en yeni yasama yılının tarihli tablosuna götürür.
        tutanak_url = f"{self.base_url}/Tutanaklar/TutanakMetinleri"
        try:
            index = self.http.get(tutanak_url, source_slug=self.slug).text
            parsed_tutanak = self._parse_tutanak(index, tutanak_url)
            if latest := self._latest_session_url(index):
                listing = self.http.get(latest, source_slug=self.slug).text
                parsed_tutanak += self._parse_session_table(listing, latest)
            for item in parsed_tutanak:
                if item.url not in seen:
                    seen.add(item.url)
                    items.append(item)
        except Exception as exc:  # noqa: BLE001
            self.record_failure(tutanak_url, exc)
            log.warning("tbmm_tutanak_failed", url=tutanak_url, error=type(exc).__name__)

        return items

    def _latest_session_url(self, html: str) -> str | None:
        """En yeni dönem ve yasama yılının birleşim listesi."""
        found = [(int(d), int(y)) for d, y in _SESSION_LINK.findall(unescape(html))]
        if not found:
            return None
        term, year = max(found)
        return (
            f"{self.base_url}/Tutanaklar/DoneminTutanakMetinleri?Donem={term}&YasamaYili={year}"
        )

    def _parse_session_table(self, html: str, page_url: str) -> list[RawItem]:
        """Son birleşimlerin tutanakları; tarih sayfadaki birleşim tarihidir."""
        out: list[RawItem] = []
        session = _SESSION_LINK.search(page_url)
        oldest = datetime.now(ISTANBUL).date() - timedelta(days=max(self.days_back, _SESSION_DAYS))
        for row in _ROW.findall(html):
            link = _TRANSCRIPT_LINK.search(row)
            text = clean_text(row)
            sitting = re.search(r"(\d+)\s*\.\s*Birleşim", text)
            when = re.search(r"(\d{1,2}) (\w+) (\d{4})", text)
            if not (link and sitting and when and when[2] in MONTHS_LONG):
                continue
            day = date(int(when[3]), MONTHS_LONG.index(when[2]) + 1, int(when[1]))
            if day < oldest:
                continue
            term = f" ({session[1]}. Dönem {session[2]}. Yasama Yılı)" if session else ""
            title = f"TBMM Genel Kurulu {sitting[1]}. Birleşim Tutanağı{term}"
            if not self._passes_filter(title):
                continue
            url = f"{self.base_url}{link[1]}"
            out.append(
                RawItem(
                    source_slug=self.slug,
                    url=url,
                    title=title,
                    published_at=datetime.combine(day, time(), ISTANBUL),
                    summary=f"TBMM Genel Kurulunun {long_date(day)} tarihli birleşiminin tutanağı.",
                    guid=url,
                    extra={"category": "genel_kurul_tutanak", "vertical": "legislation"},
                )
            )
        return out

    def _parse_proposals(self, html: str, base_page_url: str) -> list[RawItem]:
        out: list[RawItem] = []

        for match in _ANCHOR.finditer(html):
            href, label = match.group(1), match.group(2)
            title = clean_text(label)
            if not title or len(title) < 15:
                continue

            # Kanun teklifi / torba kanun / yasa başlıkları
            law_keywords = ("kanun", "teklif", "değişiklik", "kanunu", "taslak")
            if any(k in fold_tr(title) for k in law_keywords):
                if not self._passes_filter(title):
                    continue
                url = item_url(href, title, base_page_url, numbered=True)
                if url is None:
                    continue
                out.append(
                    RawItem(
                        source_slug=self.slug,
                        url=url,
                        title=title[:500],
                        published_at=None,  # sayfa tarih vermiyor; uydurulmaz
                        summary=f"TBMM Yasama Süreci: {title}",
                        guid=url,
                        extra={"category": "kanun_teklifi", "vertical": "legislation"},
                    )
                )
        return out

    def _parse_tutanak(self, html: str, base_page_url: str) -> list[RawItem]:
        out: list[RawItem] = []

        for match in _ANCHOR.finditer(html):
            href, label = match.group(1), match.group(2)
            title = clean_text(label)
            if "tutanak" in fold_tr(title) or "birleşim" in fold_tr(title):
                if not self._passes_filter(title):
                    continue
                url = item_url(href, title, base_page_url, numbered=True)
                if url is None:
                    continue
                out.append(
                    RawItem(
                        source_slug=self.slug,
                        url=url,
                        title=f"TBMM Genel Kurul Tutanağı: {title}",
                        published_at=None,  # sayfa tarih vermiyor; uydurulmaz
                        summary=f"TBMM Genel Kurulu Birleşim Tutanağı: {title}",
                        guid=url,
                        extra={"category": "genel_kurul_tutanak", "vertical": "legislation"},
                    )
                )
        return out

    def _passes_filter(self, title: str) -> bool:
        if not self.keyword_filter:
            return True
        folded = fold_tr(title)
        return any(k in folded for k in self.keyword_filter)


registry.register("tbmm", TbmmAdapter)
