import datetime
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

CREATORS_FILE = Path("creators.json")
OUTPUT_FILE = Path("feeds.json")

MEDIA_NS = "{http://search.yahoo.com/mrss/}"


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", html.unescape(raw))
    return re.sub(r"\s+", " ", text).strip()


def to_iso_and_ts(pub_date: str):
    if not pub_date:
        return "", 0
    try:
        dt = parsedate_to_datetime(pub_date)
        return dt.isoformat(), int(dt.timestamp() * 1000)
    except Exception:
        return pub_date, 0


def fetch_rss(creator: dict):
    rss_url = creator.get("rssUrl") or f"https://note.com/{creator['id']}/rss"
    req = urllib.request.Request(
        rss_url,
        headers={"User-Agent": "NoteRssGitHubActions/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        xml_bytes = res.read()

    root = ET.fromstring(xml_bytes)
    channel = root.find("channel")
    if channel is None:
        return creator.get("name", creator["id"]), []

    title_el = channel.find("title")
    feed_title = (
        title_el.text.replace("｜note", "").strip()
        if title_el is not None and title_el.text
        else creator.get("name", creator["id"])
    )

    items = []
    for item in channel.findall("item"):
        title = (item.findtext("title") or "無題の記事").strip()
        link = (item.findtext("link") or "#").strip()
        guid = (item.findtext("guid") or link).strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        desc = item.findtext("description") or ""

        # noteのRSSは <media:thumbnail>URL</media:thumbnail> 形式
        thumb = ""
        thumb_el = item.find(f"{MEDIA_NS}thumbnail")
        if thumb_el is not None:
            if thumb_el.text and thumb_el.text.strip().startswith("http"):
                thumb = thumb_el.text.strip()
            elif thumb_el.attrib.get("url", "").startswith("http"):
                thumb = thumb_el.attrib["url"]

        iso_date, ts = to_iso_and_ts(pub_date)
        items.append(
            {
                "id": guid,
                "creatorId": creator["id"],
                "creatorName": feed_title,
                "title": title,
                "link": link,
                "pubDate": iso_date or pub_date,
                "timestamp": ts,
                "excerpt": strip_html(desc)[:140],
                "thumbnail": thumb,
            }
        )

    return feed_title, items


def main():
    creators = json.loads(CREATORS_FILE.read_text(encoding="utf-8"))
    all_articles = []
    updated_creators = []
    errors = []

    for c in creators:
        try:
            feed_title, items = fetch_rss(c)
            updated_creators.append(
                {
                    "id": c["id"],
                    "name": feed_title or c.get("name", c["id"]),
                    "rssUrl": c.get("rssUrl") or f"https://note.com/{c['id']}/rss",
                }
            )
            all_articles.extend(items)
        except Exception as exc:
            errors.append(f"{c['id']}: {exc}")
            updated_creators.append(c)

    all_articles.sort(key=lambda x: x.get("timestamp", 0), reverse=True)

    payload = {
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "creators": updated_creators,
        "articles": all_articles,
        "errors": errors,
    }
    OUTPUT_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Fetched {len(all_articles)} articles from {len(updated_creators)} creators.")


if __name__ == "__main__":
    main()
