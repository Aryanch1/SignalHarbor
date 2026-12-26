"""Source collection: RSS and Atom feeds, Hacker News style JSON, and
local files for offline runs. Standard library only."""

from __future__ import annotations

import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from .core import Item

USER_AGENT = "SignalHarbor/1.0 (personal news radar)"


def fetch_text(url: str, timeout: int = 20, opener=None) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    open_fn = opener or urllib.request.urlopen
    with open_fn(request, timeout=timeout) as response:
        raw = response.read()
    return raw.decode("utf-8", errors="replace")


def _text(element, *names) -> str:
    for name in names:
        for child in element:
            if child.tag.rsplit("}", 1)[-1] == name and child.text:
                return child.text.strip()
    return ""


def _link(element) -> str:
    for child in element:
        if child.tag.rsplit("}", 1)[-1] == "link":
            href = child.attrib.get("href")
            if href and child.attrib.get("rel", "alternate") == "alternate":
                return href.strip()
            if child.text and child.text.strip():
                return child.text.strip()
    return _text(element, "guid", "id")


def _strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def parse_feed(xml_text: str, source: str = "", category: str = "general"):
    """Parse RSS 2.0 or Atom into Items. Bad entries are skipped, never fatal."""
    root = ET.fromstring(xml_text)
    entries = [el for el in root.iter()
               if el.tag.rsplit("}", 1)[-1] in ("item", "entry")]
    feed_title = ""
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] == "title" and el.text:
            feed_title = el.text.strip()
            break
    items = []
    for entry in entries:
        title = _strip_html(_text(entry, "title"))
        url = _link(entry)
        if not title or not url:
            continue
        items.append(Item(
            title=title, url=url, source=source or feed_title,
            category=category,
            summary=_strip_html(_text(entry, "description", "summary", "content")),
            published=_text(entry, "pubDate", "published", "updated", "date")))
    return items


def parse_hn(data, source: str = "Hacker News", category: str = "tech"):
    """Accept Algolia style hits or a plain list of story dicts."""
    hits = data.get("hits", []) if isinstance(data, dict) else data
    items = []
    for hit in hits or []:
        title = (hit.get("title") or hit.get("story_title") or "").strip()
        url = hit.get("url") or hit.get("story_url") or ""
        if not title:
            continue
        if not url and hit.get("objectID"):
            url = f"https://news.ycombinator.com/item?id={hit['objectID']}"
        items.append(Item(
            title=title, url=url, source=source, category=category,
            summary=_strip_html(hit.get("story_text") or ""),
            published=hit.get("created_at") or "",
            points=int(hit.get("points") or 0),
            comments=int(hit.get("num_comments") or 0)))
    return items


def collect(config: dict, fetcher=None, base_dir="."):
    """Collect every configured source. One broken source never sinks the run;
    failures come back in the report list with the source name and reason."""
    fetch = fetcher or fetch_text
    items, report = [], []
    for source in config.get("sources", []):
        name = source.get("name", source.get("url", "source"))
        category = source.get("category", "general")
        kind = source.get("type", "rss")
        try:
            if kind == "file":
                text = (Path(base_dir) / source["path"]).read_text(encoding="utf-8")
                found = parse_feed(text, name, category)
            elif kind == "hn":
                query = source.get("query", "")
                url = ("https://hn.algolia.com/api/v1/search_by_date"
                       f"?tags=story&hitsPerPage={int(source.get('limit', 30))}")
                if query:
                    from urllib.parse import quote_plus
                    url += f"&query={quote_plus(query)}"
                found = parse_hn(json.loads(fetch(url)), name, category)
            elif kind == "json":
                found = parse_hn(json.loads(fetch(source["url"])), name, category)
            else:
                found = parse_feed(fetch(source["url"]), name, category)
            items.extend(found)
            report.append({"source": name, "items": len(found), "ok": True})
        except Exception as error:  # keep the briefing alive
            report.append({"source": name, "items": 0, "ok": False,
                           "error": f"{type(error).__name__}: {error}"})
    return items, report
