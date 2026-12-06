"""Write the latest Substack and Medium posts between the BLOG-POST-LIST markers in README.md.

Medium and Substack often answer GitHub Actions runners with 403, so each feed is
tried directly first and then through the rss2json service as a fallback.
"""

import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

FEEDS = [
    "https://mwaseemzakir.substack.com/feed",
    "https://medium.com/feed/@mwaseemzakir",
]
MAX_POSTS = 6
README = "README.md"
START = "<!-- BLOG-POST-LIST:START -->"
END = "<!-- BLOG-POST-LIST:END -->"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


def get(url):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/xml, application/json, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def parse_date(text):
    text = (text or "").strip()
    try:
        dt = parsedate_to_datetime(text)  # RSS: "Sat, 06 Dec 2026 10:00:00 GMT"
    except (TypeError, ValueError):
        try:
            dt = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")  # rss2json
        except ValueError:
            return datetime.min.replace(tzinfo=timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def fetch_direct(feed):
    root = ET.fromstring(get(feed))
    return [
        {
            "title": (item.findtext("title") or "").strip(),
            "url": (item.findtext("link") or "").strip(),
            "date": parse_date(item.findtext("pubDate")),
        }
        for item in root.iter("item")
    ]


def fetch_via_rss2json(feed):
    api = "https://api.rss2json.com/v1/api.json?rss_url=" + urllib.parse.quote(feed, safe="")
    data = json.loads(get(api))
    if data.get("status") != "ok":
        raise RuntimeError(data.get("message", "rss2json returned an error"))
    return [
        {
            "title": (item.get("title") or "").strip(),
            "url": (item.get("link") or "").strip(),
            "date": parse_date(item.get("pubDate")),
        }
        for item in data.get("items", [])
    ]


def fetch(feed):
    for name, fn in (("direct", fetch_direct), ("rss2json", fetch_via_rss2json)):
        try:
            posts = fn(feed)
            print(f"{feed}: {len(posts)} posts ({name})")
            return posts
        except Exception as exc:  # noqa: BLE001 - try the next source
            print(f"{feed}: {name} failed: {exc}")
    return None


def clean_url(url):
    # Drop Medium's tracking query (?source=rss-...) to keep links tidy.
    return url.split("?source=")[0]


def main():
    posts, failed = [], 0
    for feed in FEEDS:
        result = fetch(feed)
        if result is None:
            failed += 1
        else:
            posts.extend(p for p in result if p["title"] and p["url"])

    if not posts:
        print("No posts fetched from any feed; README left unchanged.")
        return 1 if failed == len(FEEDS) else 0

    posts.sort(key=lambda p: p["date"], reverse=True)
    lines = []
    for p in posts[:MAX_POSTS]:
        title = re.sub(r"([\[\]])", r"\\\1", p["title"])
        lines.append(f"- [{title}]({clean_url(p['url'])})")

    with open(README, encoding="utf-8") as f:
        readme = f.read()
    if START not in readme or END not in readme:
        print("BLOG-POST-LIST markers not found in README.md")
        return 1

    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
    # Blank lines keep GitHub from treating the first item as part of the
    # HTML comment line, which would show it as raw text.
    block = START + "\n\n" + "\n".join(lines) + "\n\n" + END
    updated = pattern.sub(lambda _: block, readme, count=1)

    if updated != readme:
        with open(README, "w", encoding="utf-8", newline="\n") as f:
            f.write(updated)
        print("README.md updated.")
    else:
        print("README.md already up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
