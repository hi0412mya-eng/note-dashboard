import datetime
import html
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

CREATORS_FILE = Path("creators.json")
OUTPUT_FILE = Path("feeds.json")

DAYS_TO_KEEP = 31
MAX_API_PAGES = 25
MEDIA_NS = "{http://search.yahoo.com/mrss/}"


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", html.unescape(raw))
    return re.sub(r"\s+", " ", text).strip()


def to_iso_and_ts(date_str: str):
    if not date_str:
        return "", 0
    try:
        dt = datetime.datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        return dt.isoformat(), int(dt.timestamp() * 1000)
    except Exception:
        pass
    try:
        dt = parsedate_to_datetime(date_str)
        return dt.isoformat(), int(dt.timestamp() * 1000)
    except Exception:
        return date_str, 0


def normalize_link(url: str) -> str:
    return (url or "").split("?")[0].rstrip("/")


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
        pub_date = (item.findtext("pubDate") or "").strip()
        desc = item.findtext("description") or ""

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
                "id": normalize_link(link) or (item.findtext("guid") or link).strip(),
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


def fetch_api_history(creator: dict, creator_name: str, cutoff_ms: int):
    creator_id = creator["id"]
    if "/" in creator_id:
        return []

    items = []
    for page in range(1, MAX_API_PAGES + 1):
        api_url = f"https://note.com/api/v2/creators/{creator_id}/contents?kind=note&page={page}"
        req = urllib.request.Request(
            api_url,
            headers={"User-Agent": "NoteRssGitHubActions/1.0"},
        )
        with urllib.request.urlopen(req, timeout=20) as res:
            payload = json.loads(res.read().decode("utf-8"))

        data = payload.get("data") or {}
        contents = data.get("contents") or []
        if not contents:
            break

        has_recent = False
        for c in contents:
            publish_at = c.get("publishAt") or ""
            iso_date, ts = to_iso_and_ts(publish_at)
            if ts and ts < cutoff_ms:
                continue
            has_recent = True

            key = c.get("key") or ""
            link = c.get("noteUrl") or (f"https://note.com/{creator_id}/n/{key}" if key else "#")
            thumb = c.get("eyecatch") or c.get("thumbnailExternalUrl") or ""
            excerpt = strip_html(c.get("body") or c.get("description") or "")[:140]

            items.append(
                {
                    "id": normalize_link(link) or key,
                    "creatorId": creator_id,
                    "creatorName": creator_name,
                    "title": (c.get("name") or "無題の記事").strip(),
                    "link": link,
                    "pubDate": iso_date or publish_at,
                    "timestamp": ts,
                    "excerpt": excerpt,
                    "thumbnail": thumb,
                }
            )

        if (not has_recent and page > 1) or data.get("isLastPage"):
            break
        time.sleep(0.3)

    return items


def load_existing_articles(cutoff_ms: int, valid_creator_ids: set):
    if not OUTPUT_FILE.exists():
        return []
    try:
        old = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
        kept = []
        for art in old.get("articles") or []:
            if art.get("creatorId") not in valid_creator_ids:
                continue
            if (art.get("timestamp") or 0) >= cutoff_ms:
                key = normalize_link(art.get("link")) or art.get("id")
                art["id"] = key
                kept.append(art)
        return kept
    except Exception:
        return []


def main():
    creators = json.loads(CREATORS_FILE.read_text(encoding="utf-8"))
    now_ms = int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)
    cutoff_ms = now_ms - DAYS_TO_KEEP * 24 * 60 * 60 * 1000
    valid_creator_ids = {c["id"] for c in creators}

    merged = {}
    for art in load_existing_articles(cutoff_ms, valid_creator_ids):
        merged[art["id"]] = art

    updated_creators = []
    errors = []

    for c in creators:
        feed_title = c.get("name", c["id"])
        try:
            feed_title, rss_items = fetch_rss(c)
            for art in rss_items:
                if not art["timestamp"] or art["timestamp"] >= cutoff_ms:
                    merged[art["id"]] = art
        except Exception as exc:
            errors.append(f"{c['id']} (RSS): {exc}")

        try:
            api_items = fetch_api_history(c, feed_title, cutoff_ms)
            for art in api_items:
                if art["id"] in merged and not art.get("excerpt"):
                    art["excerpt"] = merged[art["id"]].get("excerpt", "")
                merged[art["id"]] = art
        except Exception as exc:
            errors.append(f"{c['id']} (API): {exc}")

        updated_creators.append(
            {
                "id": c["id"],
                "name": feed_title,
                "rssUrl": c.get("rssUrl") or f"https://note.com/{c['id']}/rss",
            }
        )

    all_articles = sorted(
        merged.values(), key=lambda x: x.get("timestamp", 0), reverse=True
    )

    payload = {
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "creators": updated_creators,
        "articles": all_articles,
        "errors": errors,
    }
    OUTPUT_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Saved {len(all_articles)} articles (last {DAYS_TO_KEEP} days) from {len(updated_creators)} creators.")


if __name__ == "__main__":
    main()
