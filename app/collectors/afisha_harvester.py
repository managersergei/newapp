"""City afisha harvester: real upcoming events become Connectica matching rooms.

Where rooms come from, in order:
1. Catalogue APIs: KudaGo (v1.4 schema, opt-in because the free public API was
   discontinued) and Timepad (API v1, needs `TIMEPAD_API_TOKEN`).
2. Local sources configured per city in the control panel: Telegram channels
   of venues, pages with schema.org Event markup, ICS calendars, RSS feeds,
   VK communities and Instagram business accounts through official APIs
   (see `app/collectors/sources.py`).
3. Events added by hand or imported from CSV.
4. An offline format selection for the nearest weekend, used only while the
   city has no real upcoming room. It is stored with `source="curated_demo"`,
   labelled as a demo everywhere and hidden as soon as real rooms appear.

The same event found in several sources becomes one room (fingerprint of
city, title and day). Rooms always start with `solo_match_count = 0`: the
counter shown to visitors only ever reflects real joins recorded by the funnel.
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from app.collectors import sources as source_kit
from app.collectors.eventkit import (
    MONTHS_GEN as _MONTHS_GEN,
    build_event,
    capitalize_first,
    city_now,
    city_tz,
    clean_line,
    detect_category,
    fingerprint_for,
    PRICE_PLACEHOLDER,
    VENUE_PLACEHOLDER,
    format_event_datetime,
    safe_http_url,
    same_occasion,
    within_window,
)
from app.common import CATEGORIES, CITIES, make_event_slug, normalize_city
from app.config import settings
from app.db import (
    STANDBY_STATUS,
    count_public_real_events,
    get_event_by_slug,
    init_db,
    list_afisha_sources,
    list_events_by_fingerprint,
    record_afisha_source_run,
    save_harvest_run,
    set_demo_events_status,
    set_event_status,
    upsert_event,
)


logger = logging.getLogger("connectica.afisha")

KUDAGO_EVENTS_URL = "https://kudago.com/public-api/v1.4/events/"
KUDAGO_FIELDS = "id,title,place,dates,price,images,categories,site_url"
TIMEPAD_EVENTS_URL = "https://api.timepad.ru/v1/events.json"
HTTP_TIMEOUT_SECONDS = 8.0
SOURCE_TIMEOUT_SECONDS = 20.0
SOURCE_CONCURRENCY = 4
HARVEST_WINDOW_DAYS = max(1, int(settings.HARVEST_WINDOW_DAYS))
HARVEST_LIMIT_MAX = 100
DEMO_SOURCE = "curated_demo"
MANUAL_SOURCE = "manual"

_SKIPPED_KUDAGO_CATEGORIES = {"kids", "business-events", "shopping"}
# Structured sources win over free-text ones when the same event is found twice.
_SOURCE_PRIORITY = {
    "manual": 0, "timepad": 1, "kudago": 2, "jsonld": 3, "ics": 4,
    "telegram": 5, "vk_wall": 6, "instagram": 7, "rss": 8,
}

# (category, title, day slot, time, base price in RUB; 0 means free)
_CURATED_FORMATS: tuple[tuple[str, str, str, str, int], ...] = (
    ("standup", "Стендап: открытый микрофон", "fri", "20:00", 800),
    ("boardgames", "Вечер настольных игр для новичков", "fri", "19:30", 400),
    ("concert", "Живой концерт локальных групп", "sat", "20:00", 1200),
    ("cinema", "Кинопоказ с обсуждением после сеанса", "sat", "19:00", 500),
    ("gastro", "Гастроужин за общим столом", "sat", "19:30", 3500),
    ("party", "Вечеринка с диджей-сетом", "sat", "23:00", 1000),
    ("sport", "Утренняя пробежка бегового клуба", "sun", "10:00", 0),
    ("art", "Выставка и экскурсия с куратором", "sun", "15:00", 600),
)

# Venue types by city (formats, not specific bookings).
_CURATED_VENUES: dict[str, dict[str, str]] = {
    "msk": {
        "standup": "Стендап-клуб в центре, район Китай-города",
        "boardgames": "Антикафе с настольными играми, район Чистых прудов",
        "concert": "Клуб с живой сценой, район Курской",
        "cinema": "Кинотеатр авторского кино в центре",
        "gastro": "Гастробар с общим столом, Патриаршие пруды",
        "party": "Бар с танцполом, район Красного Октября",
        "sport": "Набережная у парка Горького",
        "art": "Галерея современного искусства в центре",
    },
    "spb": {
        "standup": "Стендап-клуб в центре, район Невского проспекта",
        "boardgames": "Антикафе с настольными играми у Литейного",
        "concert": "Клуб с живой сценой на Лиговском",
        "cinema": "Кинотеатр авторского кино на Петроградской стороне",
        "gastro": "Гастробар с общим столом на улице Рубинштейна",
        "party": "Бар с танцполом на Думской",
        "sport": "Набережная у Елагина острова",
        "art": "Арт-пространство в районе Новой Голландии",
    },
    "ala": {
        "standup": "Стендап-клуб в центре, район Арбата",
        "boardgames": "Антикафе с настольными играми у проспекта Абая",
        "concert": "Клуб с живой сценой в центре",
        "cinema": "Кинотеатр с показами авторского кино",
        "gastro": "Гастробар с общим столом на Достык",
        "party": "Бар с танцполом в Золотом квадрате",
        "sport": "Терренкур вдоль реки Есентай",
        "art": "Галерея современного искусства в центре",
    },
    "kzn": {
        "standup": "Стендап-клуб в центре, район улицы Баумана",
        "boardgames": "Антикафе с настольными играми у Кремлевской",
        "concert": "Клуб с живой сценой в центре",
        "cinema": "Кинотеатр авторского кино в центре",
        "gastro": "Гастробар с общим столом в Старо-Татарской слободе",
        "party": "Бар с танцполом на Профсоюзной",
        "sport": "Набережная озера Кабан",
        "art": "Галерея современного искусства в центре",
    },
    "ekb": {
        "standup": "Стендап-клуб в центре, район Плотинки",
        "boardgames": "Антикафе с настольными играми у улицы Вайнера",
        "concert": "Клуб с живой сценой в центре",
        "cinema": "Кинотеатр авторского кино в центре",
        "gastro": "Гастробар с общим столом на улице 8 Марта",
        "party": "Бар с танцполом в районе Высоцкого",
        "sport": "Набережная Исети",
        "art": "Галерея современного искусства в центре",
    },
}


def nearest_weekend(now: datetime) -> dict[str, datetime]:
    """Friday, Saturday and Sunday of the nearest weekend (today counts)."""
    weekday = now.weekday()
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if weekday <= 4:
        friday = start_of_day + timedelta(days=4 - weekday)
    else:
        friday = start_of_day - timedelta(days=weekday - 4)
    return {
        "fri": friday,
        "sat": friday + timedelta(days=1),
        "sun": friday + timedelta(days=2),
    }


def _capitalize(text: str) -> str:
    return capitalize_first(clean_line(text))


def _format_price(base_rub: int, city: str) -> str:
    if base_rub <= 0:
        return "Бесплатно"
    cfg = CITIES[city]
    amount = int(round(base_rub * cfg["price_factor"] / 100.0)) * 100
    return f"от {amount:,}".replace(",", " ") + f" {cfg['currency']}"


def _pick_kudago_date(
    dates: list[dict[str, Any]], city: str, now_ts: float
) -> tuple[str, float, Optional[int], Optional[int]]:
    """Nearest session: `(start text, sort key, starts_at_ts, ends_at_ts)`."""
    upcoming: list[tuple[float, float]] = []
    for item in dates or []:
        try:
            start = float(item.get("start") or 0)
            end = float(item.get("end") or start)
        except (TypeError, ValueError):
            continue
        if end >= now_ts:
            upcoming.append((start, end))
    undated = ("В ближайшие дни", now_ts + 86400 * HARVEST_WINDOW_DAYS, None, None)
    if not upcoming:
        return undated
    upcoming.sort()
    start, end = upcoming[0]
    try:
        if start > now_ts:
            return format_event_datetime(city_now(city, start)), start, int(start), int(end) if end > start else None
        if end - now_ts > 86400 * 365 * 3:
            return "Постоянно, в часы работы площадки", now_ts, None, None
        end_dt = city_now(city, end)
        return f"Идёт сейчас, до {end_dt.day} {_MONTHS_GEN[end_dt.month - 1]}", now_ts, int(start), int(end)
    except (OverflowError, OSError, ValueError):
        return undated


def parse_kudago_event(item: dict[str, Any], city: str, now_ts: float) -> Optional[dict[str, Any]]:
    """Convert one KudaGo event object into an event-room dict, or None to skip it."""
    title = _capitalize(item.get("title", ""))
    ext_id = item.get("id")
    if not title or ext_id is None:
        return None
    categories = [str(c) for c in (item.get("categories") or [])]
    if _SKIPPED_KUDAGO_CATEGORIES.intersection(categories):
        return None
    place = item.get("place") if isinstance(item.get("place"), dict) else {}
    if place.get("is_closed"):
        return None
    place_title = _capitalize(place.get("title", ""))
    address = clean_line(place.get("address"))
    venue = ", ".join(part for part in (place_title, address) if part) or "Площадка уточняется"
    starts_at_text, sort_key, starts_ts, ends_ts = _pick_kudago_date(item.get("dates") or [], city, now_ts)
    images = item.get("images") or []
    image_url = ""
    if images and isinstance(images[0], dict):
        image_url = str(images[0].get("image") or "")
    price = clean_line(item.get("price"))
    start_dt = city_now(city, starts_ts) if starts_ts is not None else None
    return {
        "slug": make_event_slug(city, title, str(ext_id)),
        "source": "kudago",
        "external_id": str(ext_id),
        "city": city,
        "category": detect_category(title, categories),
        "title": title,
        "venue": venue,
        "starts_at_text": starts_at_text,
        "price_text": _capitalize(price) if price else "Цена уточняется",
        "image_url": safe_http_url(image_url, https_only=True),
        "event_url": safe_http_url(item.get("site_url")),
        "organizer_name": place_title,
        "organizer_contact": clean_line(place.get("phone") or place.get("site_url") or ""),
        "solo_match_count": 0,
        "starts_at_ts": starts_ts,
        "ends_at_ts": ends_ts,
        "fingerprint": fingerprint_for(city, title, start_dt, f"kudago{ext_id}"),
        "status": "active",
        "_sort_key": sort_key,
    }


async def fetch_kudago_events(
    client: httpx.AsyncClient, city: str, limit: int, now_ts: Optional[float] = None
) -> list[dict[str, Any]]:
    location = CITIES[city].get("kudago")
    if not location:
        return []
    now_ts = now_ts if now_ts is not None else time.time()
    params = {
        "location": location,
        "actual_since": int(now_ts),
        "actual_until": int(now_ts + 86400 * HARVEST_WINDOW_DAYS),
        "fields": KUDAGO_FIELDS,
        "expand": "place",
        "text_format": "plain",
        "page_size": max(10, min(limit * 3, 100)),
    }
    response = await client.get(KUDAGO_EVENTS_URL, params=params)
    response.raise_for_status()
    payload = response.json()
    events: list[dict[str, Any]] = []
    for item in payload.get("results") or []:
        parsed = parse_kudago_event(item, city, now_ts)
        if parsed:
            events.append(parsed)
    events.sort(key=lambda ev: ev["_sort_key"])
    return events


def parse_timepad_event(item: dict[str, Any], city: str) -> Optional[dict[str, Any]]:
    title = _capitalize(item.get("name", ""))
    ext_id = item.get("id")
    if not title or ext_id is None:
        return None
    location = item.get("location") if isinstance(item.get("location"), dict) else {}
    organization = item.get("organization") if isinstance(item.get("organization"), dict) else {}
    poster = item.get("poster_image") if isinstance(item.get("poster_image"), dict) else {}
    categories = [
        str(c.get("name", "")) for c in (item.get("categories") or []) if isinstance(c, dict)
    ]
    start_dt, _ = source_kit.parse_iso_datetime(str(item.get("starts_at") or ""), city_tz(city))
    end_dt, _ = source_kit.parse_iso_datetime(str(item.get("ends_at") or ""), city_tz(city))
    if item.get("starts_at") and start_dt is None:
        logger.debug("Unparseable Timepad start date: %r", item.get("starts_at"))
    starts_at_text = format_event_datetime(city_now(city, start_dt.timestamp())) if start_dt else "В ближайшие дни"
    sort_key = start_dt.timestamp() if start_dt else time.time() + 86400 * HARVEST_WINDOW_DAYS
    image_url = str(poster.get("default_url") or poster.get("uploadcare_url") or "")
    venue = clean_line(location.get("address")) or "Площадка уточняется"
    return {
        "slug": make_event_slug(city, title, f"tp{ext_id}"),
        "source": "timepad",
        "external_id": str(ext_id),
        "city": city,
        "category": detect_category(title, categories),
        "title": title,
        "venue": venue,
        "starts_at_text": starts_at_text,
        "price_text": "По билетам на Timepad",
        "image_url": safe_http_url(image_url, https_only=True),
        "event_url": safe_http_url(item.get("url")),
        "organizer_name": _capitalize(organization.get("name", "")),
        "organizer_contact": clean_line(organization.get("url") or ""),
        "solo_match_count": 0,
        "starts_at_ts": int(start_dt.timestamp()) if start_dt else None,
        "ends_at_ts": int(end_dt.timestamp()) if end_dt else None,
        "fingerprint": fingerprint_for(city, title, city_now(city, start_dt.timestamp()) if start_dt else None,
                                       f"timepad{ext_id}"),
        "status": "active",
        "_sort_key": sort_key,
    }


async def fetch_timepad_events(
    client: httpx.AsyncClient, city: str, limit: int, now_ts: Optional[float] = None
) -> list[dict[str, Any]]:
    token = (settings.TIMEPAD_API_TOKEN or "").strip()
    if not token:
        return []
    now_dt = city_now(city, now_ts)
    params = {
        "limit": max(1, min(limit, 100)),
        "skip": 0,
        "cities": CITIES[city]["timepad"],
        "starts_at_min": now_dt.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "starts_at_max": (now_dt + timedelta(days=HARVEST_WINDOW_DAYS)).strftime("%Y-%m-%dT%H:%M:%S%z"),
        "sort": "+starts_at",
        "fields": "location,organization,categories,poster_image",
    }
    response = await client.get(
        TIMEPAD_EVENTS_URL,
        params=params,
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    payload = response.json()
    events: list[dict[str, Any]] = []
    for item in payload.get("values") or []:
        parsed = parse_timepad_event(item, city)
        if parsed:
            events.append(parsed)
    return events


def build_curated_weekend(city: str, limit: int = 12, now_ts: Optional[float] = None) -> list[dict[str, Any]]:
    """Offline format selection for the nearest weekend, clearly marked as demo data."""
    city = normalize_city(city)
    weekend = nearest_weekend(city_now(city, now_ts))
    venues = _CURATED_VENUES[city]
    events: list[dict[str, Any]] = []
    for category, title, day_slot, clock, base_price in _CURATED_FORMATS:
        day = weekend[day_slot]
        hour, minute = (int(part) for part in clock.split(":"))
        start_dt = day.replace(hour=hour, minute=minute)
        events.append(
            {
                "slug": make_event_slug(city, title, f"d{start_dt:%y%m%d}"),
                "source": DEMO_SOURCE,
                "external_id": f"{category}-{start_dt:%Y%m%d}",
                "city": city,
                "category": category,
                "title": title,
                "venue": venues[category],
                "starts_at_text": format_event_datetime(start_dt),
                "price_text": _format_price(base_price, city),
                "image_url": "",
                "event_url": "",
                "organizer_name": "",
                "organizer_contact": "",
                "solo_match_count": 0,
                "starts_at_ts": int(start_dt.timestamp()),
                "ends_at_ts": None,
                "fingerprint": fingerprint_for(city, f"demo {title}", start_dt),
                "status": "active",
                "_sort_key": start_dt.timestamp(),
            }
        )
    events.sort(key=lambda ev: ev["_sort_key"])
    return events[: max(1, limit)]


def _build_client() -> httpx.AsyncClient:
    proxy = (settings.SCRAPER_PROXY_URL or "").strip() or None
    return httpx.AsyncClient(
        timeout=HTTP_TIMEOUT_SECONDS,
        proxy=proxy,
        follow_redirects=True,
        headers={"User-Agent": source_kit.USER_AGENT, "Accept": "application/json"},
    )


_LIVE_SOURCES = (("kudago", fetch_kudago_events), ("timepad", fetch_timepad_events))
SOURCE_LABELS = {
    "kudago": "KudaGo",
    "timepad": "Timepad",
    "manual": "Добавлено вручную",
    DEMO_SOURCE: "Демо-подборка",
    **{kind: meta["label"] for kind, meta in source_kit.SOURCE_KINDS.items()},
}


def source_skip_reason(name: str, city: str) -> str:
    """Why a catalogue API is not queried for this city; empty string when it is active."""
    if name == "kudago":
        if not settings.KUDAGO_API_ENABLED:
            return "источник отключён: KudaGo закрыл публичный API (включается через KUDAGO_API_ENABLED)"
        if not CITIES[city].get("kudago"):
            return f"город {CITIES[city]['name']} не поддерживается KudaGo"
    if name == "timepad" and not (settings.TIMEPAD_API_TOKEN or "").strip():
        return "не задан TIMEPAD_API_TOKEN"
    return ""


def live_sources_status() -> dict[str, bool]:
    """Which catalogue APIs and platform keys are configured, regardless of city."""
    return {
        "kudago": bool(settings.KUDAGO_API_ENABLED),
        "timepad": bool((settings.TIMEPAD_API_TOKEN or "").strip()),
        "vk_wall": not source_kit.source_requirement_missing("vk_wall"),
        "instagram": not source_kit.source_requirement_missing("instagram"),
    }


def _describe_error(exc: BaseException) -> str:
    return source_kit.describe_error(exc)


def _report_entry(source: str, status: str, count: int = 0, detail: str = "", **extra: Any) -> dict[str, Any]:
    return {"source": source, "status": status, "count": count, "detail": detail, **extra}


def _configured_entry(row: dict[str, Any], status: str, count: int = 0, detail: str = "") -> dict[str, Any]:
    return _report_entry(
        row["kind"], status, count, detail,
        source_id=row["id"], target=row["target"], label=row.get("label") or "",
    )


async def _run_configured_source(
    http: httpx.AsyncClient,
    city: str,
    row: dict[str, Any],
    now_ts: float,
    gate: asyncio.Semaphore,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch one configured source; every failure becomes a report entry."""
    async with gate:
        try:
            found = await asyncio.wait_for(
                source_kit.fetch_source(http, city, row, now_ts), timeout=SOURCE_TIMEOUT_SECONDS
            )
        except source_kit.SourceSkipped as exc:
            return [], _configured_entry(row, "skipped", 0, str(exc))
        except (source_kit.SourceError, httpx.HTTPError, asyncio.TimeoutError) as exc:
            detail = _describe_error(exc)
            logger.warning("Afisha source %s %s failed for %s: %s", row["kind"], row["target"], city, detail)
            return [], _configured_entry(row, "failed", 0, detail)
        except Exception as exc:  # noqa: BLE001 - whatever a source sends, the other sources still run
            logger.exception("Afisha source %s %s crashed for %s", row["kind"], row["target"], city)
            return [], _configured_entry(row, "failed", 0, f"источник прислал данные, которые не удалось разобрать ({type(exc).__name__})")
    in_window = [
        ev for ev in found
        if within_window(ev.get("starts_at_ts"), ev.get("ends_at_ts"), now_ts, HARVEST_WINDOW_DAYS)
    ]
    upcoming = [ev for ev in in_window if not ev.get("_cancelled")]
    called_off = [ev for ev in in_window if ev.get("_cancelled")]
    detail = ""
    if called_off:
        detail = f"отменено или перенесено: {len(called_off)}"
    elif found and not upcoming:
        detail = f"найдено {len(found)}, но все вне окна в {HARVEST_WINDOW_DAYS} дн."
    elif not found:
        detail = "анонсов с датой не найдено"
    return upcoming + called_off, _configured_entry(row, "ok", len(upcoming), detail)


def merge_duplicates(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One room per event: the same slug, or the same title and day at the same place and time.

    The better source wins. Two events that merely share a name and a day (an
    open mic in two bars) stay separate rooms.
    """
    ordered = sorted(
        events,
        key=lambda ev: (
            1 if ev.get("status") == "review" else 0,
            _SOURCE_PRIORITY.get(ev.get("source", ""), 9),
            ev["_sort_key"],
        ),
    )
    by_slug: dict[str, dict[str, Any]] = {}
    by_fingerprint: dict[str, list[dict[str, Any]]] = {}
    unique: list[dict[str, Any]] = []
    for event in ordered:
        kept = by_slug.get(event["slug"])
        if kept is None:
            kept = next(
                (other for other in by_fingerprint.get(event.get("fingerprint") or "", []) if same_occasion(other, event)),
                None,
            )
        if kept is None:
            unique.append(event)
            by_slug[event["slug"]] = event
            if event.get("fingerprint"):
                by_fingerprint.setdefault(event["fingerprint"], []).append(event)
            continue
        # Borrow details the kept copy is missing.
        if not kept.get("image_url") and event.get("image_url"):
            kept["image_url"] = event["image_url"]
        if kept.get("price_text") in ("", PRICE_PLACEHOLDER) and event.get("price_text") not in ("", PRICE_PLACEHOLDER):
            kept["price_text"] = event["price_text"]
        if kept.get("venue") in ("", VENUE_PLACEHOLDER) and event.get("venue") not in ("", VENUE_PLACEHOLDER):
            kept["venue"] = event["venue"]
    unique.sort(key=lambda ev: ev["_sort_key"])
    return unique


async def collect_live_events(
    city: str,
    limit: int,
    client: Optional[httpx.AsyncClient] = None,
    *,
    configured_sources: Optional[list[dict[str, Any]]] = None,
    now_ts: Optional[float] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Query catalogue APIs and the configured local sources of a city.

    Returns `(events, report)`. Every source failure is logged, recorded in the
    report and tolerated. No HTTP client is created when no source is active.
    """
    now_ts = now_ts if now_ts is not None else time.time()
    configured = [
        row for row in (configured_sources or [])
        if row.get("enabled", 1) and row.get("kind") in source_kit.SOURCE_KINDS
    ]
    http = client
    owns_client = False
    collected: list[dict[str, Any]] = []
    report: list[dict[str, Any]] = []
    try:
        for name, fetcher in _LIVE_SOURCES:
            reason = source_skip_reason(name, city)
            if reason:
                report.append(_report_entry(name, "skipped", 0, reason))
                continue
            if http is None:
                http = _build_client()
                owns_client = True
            try:
                found = await fetcher(http, city, limit)
            except (httpx.HTTPError, asyncio.TimeoutError) as exc:
                detail = _describe_error(exc)
                logger.warning("Afisha source %s failed for %s: %s", name, city, detail)
                report.append(_report_entry(name, "failed", 0, detail))
            except Exception as exc:  # noqa: BLE001 - an unexpected answer must not stop the local sources
                logger.exception("Afisha source %s crashed for %s", name, city)
                report.append(_report_entry(name, "failed", 0, f"неожиданный ответ источника ({type(exc).__name__})"))
            else:
                collected.extend(found)
                report.append(_report_entry(name, "ok", len(found), ""))
        runnable: list[dict[str, Any]] = []
        for row in configured:
            missing = source_kit.source_requirement_missing(row["kind"])
            if missing:
                report.append(_configured_entry(row, "skipped", 0, missing))
            else:
                runnable.append(row)
        if runnable:
            if http is None:
                http = _build_client()
                owns_client = True
            gate = asyncio.Semaphore(SOURCE_CONCURRENCY)
            results = await asyncio.gather(
                *(_run_configured_source(http, city, row, now_ts, gate) for row in runnable)
            )
            for found, entry in results:
                collected.extend(found)
                report.append(entry)
    finally:
        if owns_client and http is not None:
            await http.aclose()
    regular = [ev for ev in collected if not ev.get("_cancelled")]
    called_off = list({ev["slug"]: ev for ev in collected if ev.get("_cancelled")}.values())
    # Cancelled events ride along (outside the limit) so that rooms opened for them get closed.
    return merge_duplicates(regular)[:limit] + called_off, report


def _storable(event: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in event.items() if not key.startswith("_")}


def empty_store_stats() -> dict[str, int]:
    return {"new": 0, "updated": 0, "duplicates": 0, "review": 0, "promoted": 0, "cancelled": 0}


_STATUS_ORDER = {"active": 0, "review": 1, "hidden": 2}


async def _find_twin(event: dict[str, Any]) -> Optional[dict[str, Any]]:
    """A stored room for the same occasion under another slug; a published one is preferred."""
    rows = await list_events_by_fingerprint(event.get("fingerprint") or "")
    candidates = [
        row for row in rows
        if row["slug"] != event["slug"] and row["source"] != DEMO_SOURCE
        and row["status"] in _STATUS_ORDER and same_occasion(row, event)
    ]
    candidates.sort(key=lambda row: (_STATUS_ORDER[row["status"]], row["id"]))
    return candidates[0] if candidates else None


async def store_events(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Upsert rooms without duplicating an occasion that is already stored under another slug.

    What happens to such a twin depends on who is speaking:
    - an operator's entry is the reference version: a published twin is kept as the room, a twin
      waiting for review is set aside and the entry opens its own room, a hidden twin stays hidden;
    - a harvested copy improves a published twin when its source is better, and publishes a twin
      that was waiting for review when the copy itself is confident; a hidden twin is left alone.
    Events a source reports as cancelled close the room that was opened for them.
    """
    stored: list[dict[str, Any]] = []
    stats = empty_store_stats()
    for event in events:
        existing = await get_event_by_slug(event["slug"])
        if event.get("_cancelled"):
            if existing is not None and existing["source"] == event["source"] and existing["status"] in ("active", "review"):
                await set_event_status(existing["slug"], "hidden")
                stats["cancelled"] += 1
                logger.info("Room %s closed: the source reports the event as cancelled", existing["slug"])
            continue
        if existing is None:
            twin = await _find_twin(event)
            if twin is not None and event["source"] == MANUAL_SOURCE and twin["status"] != "active":
                if twin["status"] == "review":
                    await set_event_status(twin["slug"], "hidden")
                twin = None
            if twin is not None:
                better = _SOURCE_PRIORITY.get(event["source"], 9) < _SOURCE_PRIORITY.get(twin["source"], 9)
                promote = twin["status"] == "review" and event.get("status") == "active"
                if event["source"] != MANUAL_SOURCE and twin["status"] != "hidden" and (better or promote):
                    await upsert_event({**_storable(event), "slug": twin["slug"]})
                    if promote:
                        await set_event_status(twin["slug"], "active")
                        stats["promoted"] += 1
                    twin = await get_event_by_slug(twin["slug"]) or twin
                stats["duplicates"] += 1
                stored.append(twin)
                continue
        row = await upsert_event(_storable(event))
        stats["updated" if existing else "new"] += 1
        if row.get("status") == "review":
            stats["review"] += 1
        stored.append(row)
    return stored, stats


async def harvest_city_events_with_report(
    city: str = "msk",
    limit: int = 12,
    allow_network: bool = True,
    *,
    client: Optional[httpx.AsyncClient] = None,
) -> dict[str, Any]:
    """Harvest a city, store the rooms and report what every source did."""
    city = normalize_city(city)
    limit = max(1, min(int(limit), HARVEST_LIMIT_MAX))
    started_at = int(time.time())
    configured = await list_afisha_sources(city, enabled_only=True)
    events: list[dict[str, Any]] = []
    if allow_network:
        events, report = await collect_live_events(city, limit, client=client, configured_sources=configured)
    else:
        offline = "сеть отключена для этого запуска"
        report = [_report_entry(name, "skipped", 0, offline) for name, _ in _LIVE_SOURCES]
        report += [_configured_entry(row, "skipped", 0, offline) for row in configured]
    stored, stats = await store_events(events)
    for item in report:
        if item.get("source_id") is not None and item["detail"] != "сеть отключена для этого запуска":
            await record_afisha_source_run(item["source_id"], item["status"], item["count"], item["detail"])
    # Demo rooms exist only while the city has no real upcoming room.
    used_fallback = await count_public_real_events(city) == 0
    if used_fallback:
        await set_demo_events_status(city, "active")
        demo_rows = [await upsert_event(_storable(ev)) for ev in build_curated_weekend(city, limit=limit)]
        stored = stored + demo_rows
    else:
        await set_demo_events_status(city, STANDBY_STATUS)
    await save_harvest_run(city, started_at, int(time.time()), len(stored), used_fallback, report)
    return {
        "city": city,
        "events": stored,
        "source_report": report,
        "used_fallback": used_fallback,
        "stats": stats,
    }


async def harvest_city_events(
    city: str = "msk",
    limit: int = 12,
    allow_network: bool = True,
    *,
    client: Optional[httpx.AsyncClient] = None,
) -> list[dict[str, Any]]:
    """Harvest upcoming events of a city and store them as matching rooms.

    Returns the stored rows. While the city has no real upcoming room the
    offline weekend selection is stored too, so the call never returns an
    empty list.
    """
    result = await harvest_city_events_with_report(city, limit, allow_network, client=client)
    return result["events"]


async def preview_source(
    city: str, kind: str, target: str, label: str = "", *, client: Optional[httpx.AsyncClient] = None
) -> dict[str, Any]:
    """Dry run of one source: what it would produce, nothing is stored."""
    city = normalize_city(city)
    if kind not in source_kit.SOURCE_KINDS:
        raise ValueError(f"Неизвестный тип источника. Доступны: {', '.join(source_kit.SOURCE_KINDS)}")
    row = {"id": 0, "kind": kind, "target": source_kit.normalize_source_target(kind, target), "label": label}
    missing = source_kit.source_requirement_missing(kind)
    if missing:
        return {"city": city, "report": _configured_entry(row, "skipped", 0, missing), "events": []}
    # Only this source is asked: catalogue APIs and the other sources of the city stay out of a preview.
    http = client or _build_client()
    try:
        found, entry = await _run_configured_source(http, city, row, time.time(), asyncio.Semaphore(1))
    finally:
        if client is None:
            await http.aclose()
    events = merge_duplicates([ev for ev in found if not ev.get("_cancelled")])[:HARVEST_LIMIT_MAX]
    return {"city": city, "report": entry, "events": [_storable(ev) for ev in events]}


# ----------------------------------------------------------------------------
# Manual entry and CSV import
# ----------------------------------------------------------------------------

_CSV_COLUMNS = {
    "title": ("title", "название", "событие", "name"),
    "date": ("date", "дата"),
    "time": ("time", "время"),
    "venue": ("venue", "место", "площадка", "адрес"),
    "price_text": ("price", "price_text", "цена"),
    "event_url": ("url", "event_url", "ссылка"),
    "category": ("category", "категория"),
    "organizer_name": ("organizer", "organizer_name", "организатор"),
    "organizer_contact": ("contact", "organizer_contact", "контакт"),
}
_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y")
CSV_IMPORT_MAX_ROWS = 500


def _parse_manual_date(value: str, clock: str, city: str) -> tuple[datetime, bool]:
    raw = (value or "").strip()
    day: Optional[datetime] = None
    for fmt in _DATE_FORMATS:
        try:
            day = datetime.strptime(raw, fmt)
            break
        except ValueError:
            continue
    if day is None:
        raise ValueError("Дата должна быть в формате ГГГГ-ММ-ДД или ДД.ММ.ГГГГ")
    clock = (clock or "").strip().replace(".", ":")
    has_time = bool(clock)
    hour = minute = 0
    if has_time:
        match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", clock)
        if not match:
            raise ValueError("Время должно быть в формате ЧЧ:ММ")
        hour, minute = int(match.group(1)), int(match.group(2))
    return day.replace(hour=hour, minute=minute, tzinfo=city_tz(city)), has_time


def build_manual_event(city: str, fields: dict[str, Any], now_ts: Optional[float] = None) -> dict[str, Any]:
    """Validate hand-entered fields and build a room; raises ValueError with a readable reason."""
    city = normalize_city(city)
    title = clean_line(fields.get("title"))
    if len(title) < 3:
        raise ValueError("Укажите название события")
    starts_at, has_time = _parse_manual_date(str(fields.get("date") or ""), str(fields.get("time") or ""), city)
    now = city_now(city, now_ts)
    if starts_at.date() < now.date():
        raise ValueError("Дата события уже прошла")
    category = str(fields.get("category") or "").strip().lower()
    if category and category not in CATEGORIES:
        raise ValueError(f"Категория должна быть одной из: {', '.join(CATEGORIES)}")
    event_url = str(fields.get("event_url") or "").strip()
    if event_url and not safe_http_url(event_url):
        raise ValueError("Ссылка на событие должна начинаться с https://")
    event = build_event(
        city=city,
        source=MANUAL_SOURCE,
        external_id=f"{starts_at:%Y%m%d}-{fingerprint_for(city, title, starts_at)[:8]}",
        title=title,
        starts_at=starts_at,
        has_time=has_time,
        venue=str(fields.get("venue") or ""),
        price_text=str(fields.get("price_text") or ""),
        event_url=event_url,
        organizer_name=str(fields.get("organizer_name") or ""),
        organizer_contact=str(fields.get("organizer_contact") or ""),
        category=category,
        slug_suffix=f"{starts_at:%y%m%d}",
    )
    if event is None:
        raise ValueError("Укажите название события")
    return event


async def _publish_real_events(city: str, events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    stored, stats = await store_events(merge_duplicates(events))
    if await count_public_real_events(city) > 0:
        await set_demo_events_status(city, STANDBY_STATUS)
    return stored, stats


async def add_manual_event(city: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Store one hand-entered room and hide the demo rooms of the city."""
    row, _ = await add_manual_event_with_outcome(city, fields)
    return row


async def add_manual_event_with_outcome(city: str, fields: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Like `add_manual_event`, and says what happened: "created", "updated" or "exists".

    "exists" means the event is already published as a room collected from a
    source: that room is returned instead of opening a second one.
    """
    city = normalize_city(city)
    stored, stats = await _publish_real_events(city, [build_manual_event(city, fields)])
    outcome = "created" if stats["new"] else ("updated" if stats["updated"] else "exists")
    return stored[0], outcome


def parse_events_csv(city: str, text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse a CSV table of events. Returns `(events, errors)`; errors carry the row number."""
    city = normalize_city(city)
    sample = text.lstrip("\ufeff")
    delimiter = ";" if sample.split("\n", 1)[0].count(";") > sample.split("\n", 1)[0].count(",") else ","
    reader = csv.reader(io.StringIO(sample), delimiter=delimiter)
    # (line number in the file, cells): errors are reported by the line the operator sees.
    numbered: list[tuple[int, list[str]]] = []
    try:
        for row in reader:
            if any(cell.strip() for cell in row):
                numbered.append((reader.line_num, row))
    except csv.Error as exc:
        return [], [{"row": reader.line_num, "error": f"Таблицу не удалось прочитать: {exc}"}]
    rows = [row for _, row in numbered]
    if not rows:
        return [], [{"row": 0, "error": "Таблица пуста"}]
    header = [cell.strip().lower() for cell in rows[0]]
    mapping: dict[str, int] = {}
    for field_name, aliases in _CSV_COLUMNS.items():
        for index, cell in enumerate(header):
            if cell in aliases:
                mapping[field_name] = index
                break
    if "title" not in mapping or "date" not in mapping:
        return [], [{"row": 1, "error": "Нужны столбцы title и date (название и дата)"}]
    events: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for number, row in numbered[1:CSV_IMPORT_MAX_ROWS + 1]:
        fields = {name: row[index].strip() if index < len(row) else "" for name, index in mapping.items()}
        try:
            events.append(build_manual_event(city, fields))
        except ValueError as exc:
            errors.append({"row": number, "error": str(exc)})
    if len(rows) - 1 > CSV_IMPORT_MAX_ROWS:
        errors.append({"row": CSV_IMPORT_MAX_ROWS + 2, "error": f"Импортируются первые {CSV_IMPORT_MAX_ROWS} строк"})
    return events, errors


async def import_events_csv(city: str, text: str) -> dict[str, Any]:
    city = normalize_city(city)
    events, errors = parse_events_csv(city, text)
    stored, stats = await _publish_real_events(city, events) if events else ([], empty_store_stats())
    return {"city": city, "events": stored, "errors": errors, "stats": stats}


def harvest_cities() -> list[str]:
    """Cities of the background schedule: `HARVEST_CITIES`, or just the default city."""
    raw = [part.strip().lower() for part in (settings.HARVEST_CITIES or "").split(",") if part.strip()]
    cities = [city for city in raw if city in CITIES]
    return cities or [normalize_city(settings.CONNECTICA_DEFAULT_CITY)]


async def _cli(argv: list[str]) -> int:
    city = argv[1] if len(argv) > 1 and not argv[1].startswith("--") else settings.CONNECTICA_DEFAULT_CITY
    await init_db()
    result = await harvest_city_events_with_report(city, allow_network="--offline" not in argv)
    for item in result["source_report"]:
        detail = f" ({item['detail']})" if item["detail"] else ""
        target = f" {item['target']}" if item.get("target") else ""
        print(f"[{SOURCE_LABELS.get(item['source'], item['source'])}{target}] {item['status']}: {item['count']}{detail}")
    for row in result["events"]:
        print(f"{row['slug']:<42} {row['source']:<13} {row['status']:<7} {row['category']:<11} {row['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_cli(sys.argv)))
