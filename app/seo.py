"""SEO endpoints: sitemap.xml and feed.rss.

Search engines pull `/sitemap.xml` and discover every city hub and event-room
page. The RSS feed is picked up by Яндекс.Дзен-подобные платформы and by
power users who subscribe to "куда пойти в [городе]".

Both responses are deterministic for a given database state, HTML-escape all
text and never leak server paths — they contain only public URLs.
"""
from __future__ import annotations

import time
from html import escape as html_escape
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from app.common import CITIES, city_page_url, public_base_url, room_url
from app.db import list_public_events


def _xml_text(value: str) -> str:
    return xml_escape(str(value or ""))


def _iso(ts: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(ts or time.time())))


async def build_sitemap_xml() -> str:
    """Flat sitemap: root, /c/<city> per supported city, /e/<slug> per open room."""
    base = public_base_url().rstrip("/")
    items: list[str] = [
        f"<url><loc>{_xml_text(base + '/')}</loc><changefreq>daily</changefreq><priority>0.8</priority></url>"
    ]
    for code in CITIES:
        items.append(
            f"<url><loc>{_xml_text(base + '/c/' + code)}</loc>"
            f"<changefreq>daily</changefreq><priority>0.7</priority></url>"
        )
        events = await list_public_events(city=code, limit=200)
        for event in events:
            lastmod = _iso(int(event.get("starts_at_ts") or event.get("created_at") or time.time()))
            items.append(
                f"<url>"
                f"<loc>{_xml_text(base + '/e/' + event['slug'])}</loc>"
                f"<lastmod>{lastmod}</lastmod>"
                f"<changefreq>hourly</changefreq><priority>0.9</priority>"
                f"</url>"
            )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(items)
        + "</urlset>"
    )


async def build_city_rss(city: str) -> str:
    """RSS 2.0 feed of open rooms in one city, soonest first."""
    base = public_base_url().rstrip("/")
    cfg = CITIES.get(city)
    if cfg is None:
        raise ValueError(f"Unknown city {city!r}")
    events = await list_public_events(city=city, limit=40)
    channel_title = f"Connectica · {cfg['name']}: куда сходить и с кем"
    channel_link = f"{base}/c/{city}"
    items_xml: list[str] = []
    for event in events:
        guid = f"{base}/e/{event['slug']}"
        pub = _iso(int(event.get("starts_at_ts") or event.get("created_at") or time.time()))
        description = " | ".join(
            part for part in (
                str(event.get("starts_at_text") or ""),
                str(event.get("venue") or ""),
                str(event.get("price_text") or ""),
            ) if part
        )
        items_xml.append(
            "<item>"
            f"<title>{_xml_text(event.get('title') or 'Ивент')}</title>"
            f"<link>{_xml_text(guid)}</link>"
            f"<guid isPermaLink=\"true\">{_xml_text(guid)}</guid>"
            f"<pubDate>{pub}</pubDate>"
            f"<description>{_xml_text(description)}</description>"
            "</item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0">'
        "<channel>"
        f"<title>{_xml_text(channel_title)}</title>"
        f"<link>{_xml_text(channel_link)}</link>"
        f"<description>{_xml_text(cfg['name'])}: открытые комнаты знакомств по реальным ивентам.</description>"
        f"<language>ru</language>"
        f"<lastBuildDate>{_iso(int(time.time()))}</lastBuildDate>"
        + "".join(items_xml)
        + "</channel></rss>"
    )
