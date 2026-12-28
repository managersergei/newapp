"""Texts for Connectica's own channels and for partner venues.

Everything here is meant to be published openly under the Connectica name (the
brand's Telegram channel, VK community, Instagram) or by a partner venue in its
own channel. Each link carries its own `utm` so the funnel report shows which
placement brings joins.
"""
from __future__ import annotations

from typing import Any

from app.common import CATEGORY_LABELS, bot_username, city_name, city_page_url, normalize_city, room_url
from app.db import DEMO_EVENT_SOURCE


CHANNEL_UTM = "tg-channel"
PARTNER_POST_UTM = "org-post"
DIGEST_MAX_EVENTS = 8


def _room_line(event: dict[str, Any]) -> str:
    count = int(event.get("solo_match_count") or 0)
    return f"уже в комнате: {count}" if count > 0 else "комната открыта"


def build_event_post(event: dict[str, Any], utm: str = CHANNEL_UTM) -> str:
    """Announcement of one room for the brand's own channel."""
    category = CATEGORY_LABELS.get(str(event.get("category") or ""), "Ивент")
    lines = [
        f"{category}: {event['title']}",
        "",
        f"Когда: {event.get('starts_at_text') or 'уточняется'}",
        f"Где: {event.get('venue') or 'уточняется'}",
    ]
    price = str(event.get("price_text") or "")
    if price and price != "Цена уточняется":
        lines.append(f"Вход: {price}")
    lines += [
        "",
        "Не с кем пойти? В комнате ивента можно найти пару или компанию из 3-4 человек и прийти вместе.",
        f"Комната: {room_url(event['slug'], utm)}",
    ]
    return "\n".join(lines)


def build_channel_digest(city: str, events: list[dict[str, Any]], utm: str = CHANNEL_UTM) -> dict[str, Any]:
    """Weekly digest post "куда сходить" with a room link under every event."""
    city = normalize_city(city)
    # Demo rooms are sample formats, not real events: they never go into a text meant for publication.
    picked = [ev for ev in events if ev.get("title") and ev.get("source") != DEMO_EVENT_SOURCE][:DIGEST_MAX_EVENTS]
    lines = [f"{city_name(city)}: куда сходить и с кем", ""]
    if not picked:
        lines.append("Реальных событий на ближайшие дни пока нет: добавьте источники афиши и соберите её.")
        lines.append("")
    for index, event in enumerate(picked, start=1):
        lines.append(f"{index}. {event['title']}")
        lines.append(f"   {event.get('starts_at_text') or ''}, {event.get('venue') or ''}".rstrip(", "))
        lines.append(f"   Найти компанию ({_room_line(event)}): {room_url(event['slug'], utm)}")
        lines.append("")
    lines.append(f"Все комнаты города: {city_page_url(city, utm)}")
    lines.append(f"Бот: @{bot_username()}")
    return {
        "city": city,
        "utm": utm,
        "events_count": len(picked),
        "text": "\n".join(lines),
        "event_posts": [
            {"slug": ev["slug"], "title": ev["title"], "text": build_event_post(ev, utm)} for ev in picked
        ],
    }


def build_partner_post(event: dict[str, Any], utm: str = PARTNER_POST_UTM) -> str:
    """Text a partner venue can publish in its own channel next to the event announcement."""
    return "\n".join(
        [
            f"Идёте на «{event['title']}» без компании?",
            "",
            "Мы подключили комнату знакомств Connectica: за пару минут можно найти пару или небольшую "
            "компанию именно на этот вечер и прийти вместе.",
            f"Комната ивента: {room_url(event['slug'], utm)}",
        ]
    )
