"""Akış adresi yoklaması; ağa çıkar, yalnız elle koşulur: python -m eval.test_t24"""

import httpx

from politikdesk.ingestion.http import USER_AGENT

client = httpx.Client(
    headers={"User-Agent": USER_AGENT},
    follow_redirects=True,
)


def main() -> None:
    for path in [
        "/rss.xml",
        "/feed",
        "/feeds",
        "/atom.xml",
        "/rss/gundem.xml",
        "/rss/haber/gundem",
        "/rss/manset",
        "/rss/politika",
    ]:
        try:
            url = f"https://t24.com.tr{path}"
            r = client.get(url, timeout=5.0)
            print(f"{path:<20}: {r.status_code} {len(r.text)} {r.headers.get('content-type', '')[:30]}")
        except Exception as e:
            print(f"{path:<20}: {e}")


if __name__ == "__main__":
    main()
