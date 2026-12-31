"""Akış adresi yoklaması; ağa çıkar, yalnız elle koşulur: python -m eval.test_extra_feeds"""

import httpx

from politikdesk.ingestion.http import USER_AGENT

client = httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True)
candidates = [
    ("anka_rss", "https://ankahaber.net/rss"),
    ("anka_feed", "https://ankahaber.net/feed"),
    ("birgun_rss", "https://www.birgun.net/xml/rss.xml"),
    ("birgun_feed", "https://www.birgun.net/feed"),
    ("cumhuriyet_rss", "https://www.cumhuriyet.com.tr/rss"),
    ("cumhuriyet_siyaset", "https://www.cumhuriyet.com.tr/rss/siyaset.xml"),
    ("evrensel_rss", "https://www.evrensel.net/rss/haber.xml"),
]


def main() -> None:
    for name, url in candidates:
        try:
            r = client.get(url, timeout=5.0)
            is_xml = "<rss" in r.text[:300] or "<feed" in r.text[:300] or "<?xml" in r.text[:300]
            print(f"{name:<20}: {r.status_code} len={len(r.text)} is_xml={is_xml}")
        except Exception as e:
            print(f"{name:<20}: ERROR {e}")


if __name__ == "__main__":
    main()
