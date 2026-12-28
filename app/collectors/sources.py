"""Pluggable local afisha sources.

Every source is a row of `afisha_sources` (city, kind, target, label) managed
from the control panel. Supported kinds:

- `telegram`  public channel preview `https://t.me/s/<channel>` (no key);
- `jsonld`    any web page that publishes schema.org `Event` markup (no key);
- `ics`       an iCalendar feed (no key);
- `rss`       an RSS or Atom feed (no key);
- `vk_wall`   a community wall through the official VK API (`VK_ACCESS_TOKEN`);
- `instagram` public posts of a business account through the official
              Instagram Graph API business discovery (`IG_GRAPH_ACCESS_TOKEN`
              and `IG_BUSINESS_ACCOUNT_ID`). No session cookies, no browser
              impersonation.

Web pages are fetched politely: robots.txt is honoured, redirects are followed
by hand, private network addresses are refused and responses are size-capped.
Only event facts and a link back to the source are stored.
"""
from __future__ import annotations

import asyncio
import codecs
import hashlib
import ipaddress
import json
import logging
import math
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from typing import Any, Callable, Optional
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from app.collectors.eventkit import (
    build_event,
    capitalize_first,
    city_tz,
    clean_line,
    safe_http_url,
)
from app.collectors.textparse import extract_event_from_text
from app.config import settings


logger = logging.getLogger("connectica.sources")

USER_AGENT = "ConnecticaAfishaBot/1.0"
ROBOTS_AGENT = "ConnecticaAfishaBot"
MAX_RESPONSE_BYTES = 3 * 1024 * 1024
MAX_REDIRECTS = 4
ROBOTS_TTL_SECONDS = 3600
ROBOTS_MAX_BYTES = 200_000
# Bounds for hostile or broken source content.
POST_TEXT_MAX_CHARS = 8000
POSTS_PER_SOURCE_MAX = 300
JSONLD_MAX_BLOCKS = 60
JSONLD_MAX_NODES = 5000
ICS_MAX_EVENTS = 2000
_ASCII_LOWER = {code: code + 32 for code in range(ord("A"), ord("Z") + 1)}
VK_API_URL = "https://api.vk.com/method/wall.get"
VK_API_VERSION = "5.199"
GRAPH_API_HOST = "https://graph.facebook.com"

SOURCE_KINDS: dict[str, dict[str, str]] = {
    "telegram": {
        "label": "Telegram-канал",
        "hint": "Имя публичного канала площадки или ссылка t.me/...",
        "requires": "",
    },
    "jsonld": {
        "label": "Страница с разметкой событий",
        "hint": "Адрес страницы афиши или расписания со schema.org Event",
        "requires": "",
    },
    "ics": {"label": "Календарь ICS", "hint": "Ссылка на календарь в формате iCalendar", "requires": ""},
    "rss": {"label": "RSS или Atom", "hint": "Ссылка на ленту анонсов", "requires": ""},
    "vk_wall": {
        "label": "Сообщество VK",
        "hint": "Короткое имя сообщества или ссылка vk.com/...",
        "requires": "VK_ACCESS_TOKEN",
    },
    "instagram": {
        "label": "Instagram (бизнес-аккаунт)",
        "hint": "Имя бизнес-аккаунта площадки",
        "requires": "IG_GRAPH_ACCESS_TOKEN и IG_BUSINESS_ACCOUNT_ID",
    },
}

_TELEGRAM_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
_VK_NAME_RE = re.compile(r"^[A-Za-z0-9_.]{2,64}$")
_INSTAGRAM_NAME_RE = re.compile(r"^[A-Za-z0-9_.]{1,30}$")
_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home", ".corp")


class SourceError(Exception):
    """The source answered, but not with usable data."""


class SourceSkipped(Exception):
    """The source cannot be queried in the current configuration."""


class UrlNotAllowed(SourceError):
    """The URL points to a place the harvester must not fetch."""


# ----------------------------------------------------------------------------
# Target validation
# ----------------------------------------------------------------------------

def _handle_from_link(target: str, hosts: tuple[str, ...]) -> str:
    """Accept `name`, `@name` or a profile link and return the bare handle."""
    value = target.strip()
    if "://" in value or value.startswith(hosts):
        parts = urlsplit(value if "://" in value else f"https://{value}")
        host = (parts.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if host not in hosts:
            raise ValueError(f"Ожидалась ссылка на {hosts[0]}")
        segments = [seg for seg in parts.path.split("/") if seg and seg != "s"]
        value = segments[0] if segments else ""
    return value.lstrip("@").strip()


def normalize_source_target(kind: str, target: str) -> str:
    """Validate and canonicalise a source target; raises ValueError with a readable reason."""
    if kind not in SOURCE_KINDS:
        raise ValueError(f"Неизвестный тип источника. Доступны: {', '.join(SOURCE_KINDS)}")
    target = (target or "").strip()
    if not target:
        raise ValueError("Укажите адрес или имя источника")
    if len(target) > 500:
        raise ValueError("Слишком длинный адрес источника")
    if kind == "telegram":
        name = _handle_from_link(target, ("t.me", "telegram.me"))
        if not _TELEGRAM_NAME_RE.match(name):
            raise ValueError("Имя Telegram-канала: латиница, цифры и подчёркивание, от 4 символов")
        return name
    if kind == "vk_wall":
        name = _handle_from_link(target, ("vk.com", "m.vk.com", "vk.ru"))
        if not _VK_NAME_RE.match(name):
            raise ValueError("Укажите короткое имя сообщества VK")
        return name
    if kind == "instagram":
        name = _handle_from_link(target, ("instagram.com",))
        if not _INSTAGRAM_NAME_RE.match(name):
            raise ValueError("Укажите имя аккаунта Instagram")
        return name.lower()
    parts = urlsplit(target)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Нужна ссылка, начинающаяся с https://")
    if parts.username or parts.password:
        raise ValueError("Ссылка не должна содержать логин и пароль")
    try:
        parts.port
    except ValueError:
        raise ValueError("В ссылке неверный номер порта") from None
    return target


def source_requirement_missing(kind: str) -> str:
    """Readable reason why a kind cannot run now, or an empty string."""
    if kind == "vk_wall" and not (settings.VK_ACCESS_TOKEN or "").strip():
        return "не задан VK_ACCESS_TOKEN"
    if kind == "instagram" and not (
        (settings.IG_GRAPH_ACCESS_TOKEN or "").strip() and (settings.IG_BUSINESS_ACCOUNT_ID or "").strip()
    ):
        return "не заданы IG_GRAPH_ACCESS_TOKEN и IG_BUSINESS_ACCOUNT_ID"
    return ""


# ----------------------------------------------------------------------------
# Safe and polite fetching
# ----------------------------------------------------------------------------

async def _resolve_host(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await asyncio.wait_for(loop.getaddrinfo(host, None), timeout=4.0)
    return sorted({info[4][0] for info in infos})


def _proxy_in_use() -> bool:
    if (settings.SCRAPER_PROXY_URL or "").strip():
        return True
    return any(os.environ.get(name) for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"))


def _is_public_ip(address: str) -> bool:
    """True only for globally routable addresses.

    Carrier-grade NAT space (100.64.0.0/10, where some clouds keep their
    metadata service) and site-local IPv6 are neither private nor global and
    are refused as well.
    """
    ip = ipaddress.ip_address(address)
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    if (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
        or ip.is_reserved or ip.is_unspecified or getattr(ip, "is_site_local", False)
    ):
        return False
    return ip.is_global


def _looks_like_public_name(host: str) -> bool:
    """A dotted name with an alphabetic top-level label: `venue.example`, not `intranet`."""
    labels = host.split(".")
    return len(labels) >= 2 and all(labels) and labels[-1].isalpha() and len(labels[-1]) >= 2


async def assert_public_url(url: str) -> None:
    """Refuse URLs that could reach the server's own network (SSRF guard)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UrlNotAllowed("разрешены только ссылки http и https")
    try:
        parts.port
    except ValueError:
        raise UrlNotAllowed("в ссылке неверный номер порта") from None
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UrlNotAllowed("в ссылке нет имени хоста")
    if host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise UrlNotAllowed("внутренние адреса запрещены")
    try:
        literal_public = _is_public_ip(host)
    except ValueError:
        literal_public = None
    if literal_public is not None:
        if not literal_public:
            raise UrlNotAllowed("внутренние адреса запрещены")
        return
    try:
        addresses = await _resolve_host(host)
    except (OSError, asyncio.TimeoutError):
        # Behind an outbound proxy the proxy resolves names, and this machine may
        # have no resolver at all. Only ordinary public-looking names pass then.
        if _proxy_in_use() and _looks_like_public_name(host):
            return
        raise UrlNotAllowed("не удалось определить адрес хоста") from None
    if not addresses or not all(_is_public_ip(address) for address in addresses):
        raise UrlNotAllowed("внутренние адреса запрещены")


class RobotsGate:
    """robots.txt cache: one small request per host per hour."""

    def __init__(self) -> None:
        self._cache: dict[str, tuple[float, Optional[RobotFileParser]]] = {}

    def clear(self) -> None:
        self._cache.clear()

    async def allowed(self, client: httpx.AsyncClient, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        cached = self._cache.get(origin)
        if cached and time.time() - cached[0] < ROBOTS_TTL_SECONDS:
            parser = cached[1]
        else:
            parser = await self._load(client, origin)
            self._cache[origin] = (time.time(), parser)
        if parser is None:
            return True
        return parser.can_fetch(ROBOTS_AGENT, url)

    async def _load(self, client: httpx.AsyncClient, origin: str) -> Optional[RobotFileParser]:
        robots_url = f"{origin}/robots.txt"
        try:
            await assert_public_url(robots_url)
            async with client.stream(
                "GET", robots_url, follow_redirects=False, headers={"User-Agent": USER_AGENT}
            ) as response:
                status = response.status_code
                # Only the head of an oversized file is read: the rest is never downloaded.
                body = await _read_capped(response, ROBOTS_MAX_BYTES, strict=False) if status == 200 else b""
                charset = response.charset_encoding or ""
        except (httpx.HTTPError, UrlNotAllowed):
            return None
        if status >= 500:
            raise SourceError("robots.txt недоступен, источник пропущен до следующего запуска")
        if status != 200:
            return None
        parser = RobotFileParser()
        parser.parse(decode_body(body, charset).splitlines())
        return parser


robots_gate = RobotsGate()


async def _read_capped(response: httpx.Response, limit: int, strict: bool = True) -> bytes:
    """Read a streamed body up to `limit` bytes; past it either fail or keep the head."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > limit:
            if strict:
                raise SourceError("ответ больше 3 МБ, источник пропущен")
            chunks.append(chunk[: max(0, limit - (size - len(chunk)))])
            break
        chunks.append(chunk)
    return b"".join(chunks)


_CHARSET_DECL_RE = re.compile(r"""(?:encoding|charset)\s*=\s*["']?\s*([A-Za-z0-9_\-]{2,40})""", re.I)


def _text_codec(name: str) -> str:
    """Canonical name of a text encoding, or an empty string for anything else."""
    try:
        info = codecs.lookup((name or "").strip())
    except (LookupError, TypeError, ValueError):
        return ""
    return info.name if getattr(info, "_is_text_encoding", True) else ""


def decode_body(raw: bytes, header_charset: str = "") -> str:
    """Decode a page: byte order mark, HTTP header, declaration inside the document, then UTF-8.

    Venue sites still publish windows-1251 pages and feeds, often without saying
    so in the HTTP header, so the XML prolog and `<meta charset>` are honoured.
    """
    for bom, codec in ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if raw.startswith(bom):
            return raw.decode(codec, errors="replace")
    declared = _text_codec(header_charset)
    if not declared:
        match = _CHARSET_DECL_RE.search(raw[:2048].decode("ascii", errors="ignore"))
        declared = _text_codec(match.group(1)) if match else ""
    if declared:
        try:
            return raw.decode(declared, errors="replace")
        except (LookupError, ValueError):
            logger.debug("Declared charset %r could not be used, falling back to UTF-8", declared)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1251", errors="replace")


async def fetch_page(client: httpx.AsyncClient, url: str, check_robots: bool = True) -> tuple[str, str]:
    """GET a public page and return `(text, final_url)`."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        await assert_public_url(current)
        if check_robots and not await robots_gate.allowed(client, current):
            raise SourceError("robots.txt сайта запрещает автоматический сбор этой страницы")
        async with client.stream(
            "GET",
            current,
            follow_redirects=False,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xml,text/calendar,*/*;q=0.5"},
        ) as response:
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("location", "")
                if not location:
                    raise SourceError(f"HTTP {response.status_code} без адреса перенаправления")
                current = urljoin(current, location)
                continue
            if response.status_code >= 400:
                raise SourceError(f"HTTP {response.status_code}")
            body = await _read_capped(response, MAX_RESPONSE_BYTES)
            return decode_body(body, response.charset_encoding or ""), current
    raise SourceError("слишком много перенаправлений")


def describe_error(exc: BaseException) -> str:
    """Short operator-facing description of a failure."""
    if isinstance(exc, httpx.HTTPStatusError):
        detail = ""
        try:
            payload = exc.response.json()
            if isinstance(payload, dict):
                nested = payload.get("error") if isinstance(payload.get("error"), dict) else {}
                detail = str(
                    payload.get("detail") or payload.get("message")
                    or nested.get("message") or nested.get("error_msg") or ""
                )
        except ValueError:
            detail = exc.response.text
        detail = " ".join(detail.split())[:240]
        prefix = f"HTTP {exc.response.status_code}"
        return f"{prefix}: {detail}" if detail else prefix
    if isinstance(exc, asyncio.TimeoutError):
        return "источник не ответил вовремя"
    if isinstance(exc, (SourceError, SourceSkipped)):
        return str(exc)[:240]
    return f"{type(exc).__name__}: {exc}"[:240]


# ----------------------------------------------------------------------------
# Telegram public channel preview
# ----------------------------------------------------------------------------

class _TelegramPreviewParser(HTMLParser):
    """Extracts posts from the `t.me/s/<channel>` page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.posts: list[dict[str, Any]] = []
        self._current: Optional[dict[str, Any]] = None
        self._div_depth = 0
        self._text_depth: Optional[int] = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attr = dict(attrs)
        classes = (attr.get("class") or "").split()
        if tag == "div":
            self._div_depth += 1
            if "tgme_widget_message" in classes and attr.get("data-post"):
                self._current = {"post": attr["data-post"], "text_parts": [], "datetime": ""}
                self.posts.append(self._current)
                self._text_depth = None
            elif (
                self._current is not None
                and self._text_depth is None
                and "tgme_widget_message_text" in classes
                and not self._current["text_parts"]
            ):
                self._text_depth = self._div_depth
        elif tag == "br" and self._text_depth is not None and self._current is not None:
            self._current["text_parts"].append("\n")
        elif tag == "time" and self._current is not None and attr.get("datetime"):
            self._current["datetime"] = attr["datetime"]

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag == "br" and self._text_depth is not None and self._current is not None:
            self._current["text_parts"].append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "div":
            if self._text_depth is not None and self._div_depth == self._text_depth:
                self._text_depth = None
            self._div_depth = max(0, self._div_depth - 1)

    def handle_data(self, data: str) -> None:
        if self._text_depth is not None and self._current is not None:
            self._current["text_parts"].append(data)


def parse_iso_datetime(value: str, default_tz: timezone) -> tuple[Optional[datetime], bool]:
    """Parse ISO 8601; returns `(datetime, has_time)`. Naive values use `default_tz`."""
    raw = (value or "").strip()
    if not raw:
        return None, False
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            return None, False
        return datetime(day.year, day.month, day.day, tzinfo=default_tz), False
    normalized = re.sub(r"[Zz]$", "+00:00", raw)
    normalized = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", normalized)
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None, False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=default_tz)
    return parsed, True


def parse_telegram_preview(html: str) -> list[dict[str, Any]]:
    """Posts of a channel preview page: `post_id`, `text`, `posted_at`, `url`."""
    parser = _TelegramPreviewParser()
    parser.feed(html)
    posts: list[dict[str, Any]] = []
    for item in parser.posts:
        text = "".join(item["text_parts"]).strip()
        if not text:
            continue
        posted_at, _ = parse_iso_datetime(item["datetime"], timezone.utc)
        channel, _, post_id = item["post"].partition("/")
        posts.append(
            {
                "post_id": post_id,
                "channel": channel,
                "text": text,
                "posted_at": posted_at,
                "url": f"https://t.me/{item['post']}",
            }
        )
    return posts


def _events_from_posts(
    posts: list[dict[str, Any]],
    *,
    city: str,
    source_kind: str,
    id_prefix: str,
    label: str,
    contact: str,
    now_ts: float,
    venue_hint: str = "",
) -> list[dict[str, Any]]:
    """Run the announcement parser over posts and build rooms.

    `venue_hint` is the venue the source belongs to (set by the operator or
    reported by the platform); posts without an address are attributed to it.
    """
    now_local = datetime.fromtimestamp(now_ts, tz=city_tz(city))
    events: list[dict[str, Any]] = []
    for post in posts[:POSTS_PER_SOURCE_MAX]:
        try:
            parsed = extract_event_from_text(
                str(post.get("text") or "")[:POST_TEXT_MAX_CHARS],
                city,
                posted_at=post.get("posted_at"),
                now=now_local,
                default_venue=venue_hint,
            )
            if parsed is None:
                continue
            event = build_event(
                city=city,
                source=source_kind,
                external_id=f"{id_prefix}{post['post_id']}",
                title=parsed.title,
                starts_at=parsed.starts_at,
                has_time=parsed.has_time,
                venue=parsed.venue,
                price_text=parsed.price_text,
                event_url=post.get("url", ""),
                organizer_name=label,
                organizer_contact=contact,
                category=parsed.category,
                status=parsed.status,
                slug_suffix=f"{id_prefix}{post['post_id']}"[-14:],
            )
        except Exception:  # noqa: BLE001 - one odd post must not cost the rest of the source
            logger.exception("Post %s of a %s source could not be parsed", post.get("post_id"), source_kind)
            continue
        if event:
            event["_confidence"] = parsed.confidence
            events.append(event)
    return events


async def fetch_telegram_channel(
    client: httpx.AsyncClient, city: str, source: dict[str, Any], now_ts: float
) -> list[dict[str, Any]]:
    channel = source["target"]
    url = f"https://t.me/s/{channel}"
    await assert_public_url(url)
    if not await robots_gate.allowed(client, url):
        raise SourceError("robots.txt запрещает сбор этой страницы")
    async with client.stream("GET", url, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as response:
        if response.status_code in (301, 302, 303, 307, 308):
            raise SourceError("канал не найден или у него выключен веб-просмотр")
        if response.status_code >= 400:
            raise SourceError(f"HTTP {response.status_code}")
        body = await _read_capped(response, MAX_RESPONSE_BYTES)
        html = decode_body(body, response.charset_encoding or "")
    posts = parse_telegram_preview(html)
    label = source.get("label") or f"@{channel}"
    return _events_from_posts(
        posts,
        city=city,
        source_kind="telegram",
        id_prefix="tg",
        label=label,
        contact=f"https://t.me/{channel}",
        now_ts=now_ts,
        venue_hint=source.get("label") or "",
    )


# ----------------------------------------------------------------------------
# schema.org Event markup (JSON-LD)
# ----------------------------------------------------------------------------

def _jsonld_blocks(html: str) -> list[str]:
    """Bodies of `<script type="application/ld+json">` blocks.

    A plain forward scan: each step moves past what it has read, so a page made
    of thousands of unfinished `<script` tags costs one pass, not a quadratic one.
    """
    lowered = html.translate(_ASCII_LOWER)
    blocks: list[str] = []
    position = 0
    while len(blocks) < JSONLD_MAX_BLOCKS:
        start = lowered.find("<script", position)
        if start < 0:
            break
        tag_end = lowered.find(">", start)
        if tag_end < 0:
            break
        position = tag_end + 1
        if "application/ld+json" not in lowered[start:tag_end]:
            continue
        close = lowered.find("</script", position)
        if close < 0:
            break
        blocks.append(html[position:close])
        position = close + len("</script")
    return blocks


_JSONLD_CHILD_KEYS = (
    "@graph", "itemListElement", "item", "mainEntity", "mainEntityOfPage", "subEvent", "event", "events",
    "hasPart",
)
_CURRENCY_LABELS = {"RUB": "руб.", "RUR": "руб.", "KZT": "тг", "USD": "USD", "EUR": "EUR"}


def _iter_jsonld_nodes(data: Any):
    """Objects of a JSON-LD document in reading order, bounded in depth and in number."""
    stack: list[tuple[Any, int]] = [(data, 0)]
    visited = 0
    while stack and visited < JSONLD_MAX_NODES:
        item, depth = stack.pop()
        visited += 1
        if depth > 8:
            continue
        if isinstance(item, list):
            stack.extend((child, depth + 1) for child in reversed(item[:500]))
        elif isinstance(item, dict):
            yield item
            for key in reversed(_JSONLD_CHILD_KEYS):
                if key in item:
                    stack.append((item[key], depth + 1))


def _jsonld_types(node: dict[str, Any]) -> list[str]:
    raw = node.get("@type")
    values = raw if isinstance(raw, list) else [raw]
    return [str(value).rsplit("/", 1)[-1].rsplit(":", 1)[-1] for value in values if value]


def _is_event_node(node: dict[str, Any]) -> bool:
    return any(t.lower().endswith("event") or t.lower() == "festival" for t in _jsonld_types(node))


def _text_of(value: Any) -> str:
    """Text of a JSON-LD value that may be wrapped in objects or lists (a few levels at most)."""
    for _ in range(6):
        if isinstance(value, dict):
            value = value.get("name") or value.get("@value") or ""
        elif isinstance(value, list):
            value = value[0] if value else ""
        else:
            return str(value or "")[:2000]
    return ""


def _join_address_parts(parts: list[str]) -> str:
    """Join venue name, street and city, skipping what an earlier part already says.

    Sites often repeat themselves: the street line already holds the city, or the
    name of the place is repeated at the start of its address.
    """
    kept: list[str] = []
    for part in parts:
        for piece in part.split(","):
            piece = " ".join(piece.split())
            if piece and not any(piece.lower() in earlier.lower() for earlier in kept):
                kept.append(piece)
    return ", ".join(kept)


def _jsonld_location(node: dict[str, Any]) -> tuple[str, bool]:
    """Return `(venue, is_online_only)`."""
    mode = _text_of(node.get("eventAttendanceMode")).lower()
    location = node.get("location")
    places = location if isinstance(location, list) else [location]
    venue = ""
    physical = False
    for place in places:
        if isinstance(place, str) and place.strip():
            venue, physical = place, True
            break
        if not isinstance(place, dict):
            continue
        if any(t.lower() == "virtuallocation" for t in _jsonld_types(place)):
            continue
        physical = True
        address = place.get("address")
        if isinstance(address, dict):
            address_text = _join_address_parts(
                [_text_of(place.get("name")), _text_of(address.get("streetAddress")), _text_of(address.get("addressLocality"))]
            )
        else:
            address_text = _join_address_parts([_text_of(place.get("name")), _text_of(address)])
        venue = address_text
        break
    online_only = ("online" in mode and "mixed" not in mode) or (location is not None and not physical)
    return venue, online_only


def _jsonld_price(node: dict[str, Any]) -> str:
    offers = node.get("offers")
    offer_list = offers if isinstance(offers, list) else [offers]
    prices: list[tuple[float, str]] = []
    for offer in offer_list:
        if not isinstance(offer, dict):
            continue
        raw = offer.get("lowPrice", offer.get("price"))
        try:
            amount = float(str(raw).replace(",", ".").replace(" ", ""))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(amount) or not 0 <= amount <= 100_000_000:
            continue
        prices.append((amount, str(offer.get("priceCurrency") or "").upper()))
    if not prices:
        return ""
    amount, currency = min(prices)
    if amount <= 0:
        return "Бесплатно"
    label = _CURRENCY_LABELS.get(currency, currency or "руб.")
    prefix = "от " if len(prices) > 1 or any("lowPrice" in o for o in offer_list if isinstance(o, dict)) else ""
    return f"{prefix}{int(round(amount)):,}".replace(",", " ") + f" {label}"


def _jsonld_image(node: dict[str, Any]) -> str:
    image = node.get("image")
    if isinstance(image, list):
        image = image[0] if image else ""
    if isinstance(image, dict):
        image = image.get("url") or image.get("contentUrl") or ""
    return str(image or "")


def extract_jsonld_events(html: str, page_url: str, city: str, source_label: str = "") -> list[dict[str, Any]]:
    """Rooms from every schema.org Event found in the page's JSON-LD blocks."""
    tz = city_tz(city)
    events: list[dict[str, Any]] = []
    seen: set[str] = set()
    for block in _jsonld_blocks(html):
        payload = block.strip()
        for prefix in ("<!--", "<![CDATA["):
            payload = payload.removeprefix(prefix)
        for suffix in ("-->", "]]>"):
            payload = payload.removesuffix(suffix)
        payload = payload.strip()
        try:
            data = json.loads(payload, strict=False)
        except (ValueError, RecursionError):
            try:
                data = json.loads(unescape(payload), strict=False)
            except (ValueError, RecursionError):
                continue
        for node in _iter_jsonld_nodes(data):
            if not _is_event_node(node):
                continue
            status = _text_of(node.get("eventStatus")).lower()
            called_off = "cancelled" in status or "postponed" in status
            starts_at, has_time = parse_iso_datetime(_text_of(node.get("startDate")), tz)
            if starts_at is None:
                continue
            ends_at, end_has_time = parse_iso_datetime(_text_of(node.get("endDate")), tz)
            venue, online_only = _jsonld_location(node)
            if online_only:
                continue
            name = unescape(_text_of(node.get("name")))
            url = urljoin(page_url, _text_of(node.get("url"))) if node.get("url") else page_url
            key = hashlib.sha1(f"{url}|{name}|{starts_at.isoformat()}".encode("utf-8")).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            organizer = node.get("organizer")
            organizer = organizer[0] if isinstance(organizer, list) and organizer else organizer
            organizer_name = _text_of(organizer) if organizer else ""
            organizer_url = organizer.get("url", "") if isinstance(organizer, dict) else ""
            event = build_event(
                city=city,
                source="jsonld",
                external_id=key[:12],
                title=name,
                starts_at=starts_at,
                ends_at=ends_at,
                has_time=has_time,
                venue=unescape(venue) or source_label,
                price_text=_jsonld_price(node),
                image_url=urljoin(page_url, _jsonld_image(node)) if _jsonld_image(node) else "",
                event_url=url,
                organizer_name=unescape(organizer_name) or source_label,
                organizer_contact=safe_http_url(organizer_url) or f"{urlsplit(page_url).scheme}://{urlsplit(page_url).netloc}",
                categories_hint=_jsonld_types(node),
                slug_suffix=f"ld{key[:6]}",
                end_has_time=end_has_time,
            )
            if event:
                if called_off:
                    event["_cancelled"] = True
                events.append(event)
    return events


async def fetch_jsonld_page(
    client: httpx.AsyncClient, city: str, source: dict[str, Any], now_ts: float
) -> list[dict[str, Any]]:
    html, final_url = await fetch_page(client, source["target"])
    events = extract_jsonld_events(html, final_url, city, source.get("label") or "")
    if not events and "application/ld+json" not in html:
        raise SourceError("на странице нет разметки schema.org (JSON-LD)")
    return events


# ----------------------------------------------------------------------------
# iCalendar
# ----------------------------------------------------------------------------

def _ics_unescape(value: str) -> str:
    return (
        value.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
    )


def _ics_datetime(value: str, params: dict[str, str], default_tz: timezone) -> tuple[Optional[datetime], bool]:
    raw = value.strip()
    try:
        if re.fullmatch(r"\d{8}", raw):
            return datetime.strptime(raw, "%Y%m%d").replace(tzinfo=default_tz), False
        if raw.endswith(("Z", "z")):
            return datetime.strptime(raw[:-1], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc), True
        parsed = datetime.strptime(raw, "%Y%m%dT%H%M%S")
    except ValueError:
        return None, False
    tzid = params.get("TZID", "")
    if tzid:
        try:
            return parsed.replace(tzinfo=ZoneInfo(tzid)), True
        except (ZoneInfoNotFoundError, ValueError, OSError):
            # Outlook writes display names such as "(UTC+03:00) Moscow"; odd names can
            # also resolve to a directory of the zone database.
            logger.debug("Unknown TZID %r in calendar, using the city offset", tzid[:80])
    return parsed.replace(tzinfo=default_tz), True


def _split_outside_quotes(text: str, separator: str, limit: int = 0) -> list[str]:
    """Split on a separator that is not inside double quotes (iCalendar parameter values)."""
    parts: list[str] = []
    quoted = False
    start = 0
    for index, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif char == separator and not quoted:
            parts.append(text[start:index])
            start = index + 1
            if limit and len(parts) >= limit:
                break
    parts.append(text[start:])
    return parts


def parse_ics(text: str, default_tz: timezone) -> list[dict[str, Any]]:
    """VEVENT blocks of an iCalendar document (recurrence rules are not expanded).

    Cancelled events are returned with `status == "CANCELLED"` so that the
    caller can close a room opened for them earlier.
    """
    unfolded = text.replace("\r\n", "\n").replace("\n ", "").replace("\n\t", "")
    events: list[dict[str, Any]] = []
    current: Optional[dict[str, Any]] = None
    for line in unfolded.split("\n"):
        line = line.strip()[:4000]
        if line == "BEGIN:VEVENT":
            current = {}
            continue
        if line == "END:VEVENT":
            if current is not None and current.get("summary") and current.get("starts_at"):
                events.append(current)
                if len(events) >= ICS_MAX_EVENTS:
                    break
            current = None
            continue
        if current is None or ":" not in line:
            continue
        pieces = _split_outside_quotes(line, ":", limit=1)
        if len(pieces) < 2:
            continue
        head, value = pieces
        name, *raw_params = _split_outside_quotes(head, ";")
        params = {
            key.strip().upper(): param_value.strip().strip('"')
            for key, _, param_value in (p.partition("=") for p in raw_params)
            if param_value
        }
        name = name.upper()
        if name == "SUMMARY":
            current["summary"] = _ics_unescape(value)
        elif name == "DTSTART":
            current["starts_at"], current["has_time"] = _ics_datetime(value, params, default_tz)
        elif name == "DTEND":
            current["ends_at"], _ = _ics_datetime(value, params, default_tz)
        elif name == "LOCATION":
            current["location"] = _ics_unescape(value)
        elif name == "URL":
            current["url"] = value.strip()
        elif name == "UID":
            current["uid"] = value.strip()
        elif name == "STATUS":
            current["status"] = value.strip().upper()
        elif name == "RRULE":
            current["recurring"] = True
    return events


async def fetch_ics_feed(
    client: httpx.AsyncClient, city: str, source: dict[str, Any], now_ts: float
) -> list[dict[str, Any]]:
    # A calendar subscription link is published for programs to subscribe to (that is how
    # calendar apps use it), so the crawler rules of robots.txt are not applied to it.
    # Google Calendar, the most common host of venue calendars, disallows /calendar for crawlers.
    text, final_url = await fetch_page(client, source["target"], check_robots=False)
    if "BEGIN:VCALENDAR" not in text:
        raise SourceError("по ссылке нет календаря в формате iCalendar")
    label = source.get("label") or ""
    events: list[dict[str, Any]] = []
    for item in parse_ics(text, city_tz(city)):
        uid = item.get("uid") or f"{item['summary']}|{item['starts_at'].isoformat()}"
        key = hashlib.sha1(uid.encode("utf-8")).hexdigest()
        event = build_event(
            city=city,
            source="ics",
            external_id=key[:12],
            title=item["summary"],
            starts_at=item["starts_at"],
            ends_at=item.get("ends_at"),
            has_time=bool(item.get("has_time")),
            venue=item.get("location") or label,
            event_url=item.get("url") or final_url,
            organizer_name=label,
            organizer_contact=f"{urlsplit(final_url).scheme}://{urlsplit(final_url).netloc}",
            slug_suffix=f"ic{key[:6]}",
        )
        if event:
            if item.get("status") == "CANCELLED":
                event["_cancelled"] = True
            events.append(event)
    return events


# ----------------------------------------------------------------------------
# RSS and Atom
# ----------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^<>]{1,2000}>")
_BLOCK_BREAK_RE = re.compile(r"<\s{0,8}(?:br|/p|/div|/li|/h\d)\s{0,8}/?>", re.I)
HTML_FRAGMENT_MAX_CHARS = 60_000


def html_to_text(fragment: str) -> str:
    """Plain text of an HTML fragment with paragraph breaks kept as newlines."""
    text = _BLOCK_BREAK_RE.sub("\n", (fragment or "")[:HTML_FRAGMENT_MAX_CHARS])
    text = unescape(_TAG_RE.sub(" ", text))
    return "\n".join(" ".join(line.split()) for line in text.split("\n") if line.strip())


_XML_PROLOG_RE = re.compile(r"^<\?xml[^>]{0,200}\?>")


def _feed_date(value: str) -> Optional[datetime]:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        parsed, _ = parse_iso_datetime(raw, timezone.utc)
    if parsed is not None and parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_feed(xml_text: str) -> list[dict[str, Any]]:
    """Items of an RSS 2.0 or Atom feed: `post_id`, `text`, `posted_at`, `url`."""
    head = xml_text[:4000].lower()
    if "<!doctype" in head or "<!entity" in xml_text.lower():
        raise SourceError("лента содержит DTD, такие документы не обрабатываются")
    # The text is already decoded: a leftover `encoding="windows-1251"` in the
    # prolog would make the XML parser decode it a second time.
    xml_text = _XML_PROLOG_RE.sub("", xml_text.lstrip("\ufeff \t\r\n"), count=1)
    try:
        root = ElementTree.fromstring(xml_text)
    except (ElementTree.ParseError, LookupError, ValueError, RecursionError) as exc:
        raise SourceError(f"лента не является корректным XML: {str(exc)[:160]}") from exc
    items: list[dict[str, Any]] = []
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        if len(items) >= POSTS_PER_SOURCE_MAX:
            break
        fields: dict[str, str] = {}
        link_is_alternate = False
        for child in element:
            name = child.tag.rsplit("}", 1)[-1].lower()
            if name == "link":
                value = (child.text or "").strip() or child.attrib.get("href", "")
                alternate = child.attrib.get("rel", "alternate") == "alternate"
                # An Atom entry lists several links; the page of the entry is the "alternate" one.
                if value and (name not in fields or (alternate and not link_is_alternate)):
                    fields[name] = value
                    link_is_alternate = alternate
                continue
            value = "".join(child.itertext()) if len(child) else (child.text or "")
            if value and name not in fields:
                fields[name] = value[:HTML_FRAGMENT_MAX_CHARS]
        title = html_to_text(fields.get("title", ""))
        body = html_to_text(fields.get("encoded") or fields.get("content") or fields.get("description")
                            or fields.get("summary") or "")
        link = fields.get("link", "").strip()
        identity = fields.get("guid") or fields.get("id") or link or title
        if not (title or body):
            continue
        items.append(
            {
                "post_id": hashlib.sha1(identity.encode("utf-8")).hexdigest()[:10],
                "text": f"{title}\n{body}".strip(),
                "posted_at": _feed_date(fields.get("pubdate") or fields.get("published")
                                        or fields.get("updated") or fields.get("date") or ""),
                "url": link,
            }
        )
    return items


async def fetch_rss_feed(
    client: httpx.AsyncClient, city: str, source: dict[str, Any], now_ts: float
) -> list[dict[str, Any]]:
    text, final_url = await fetch_page(client, source["target"])
    items = parse_feed(text)
    for item in items:
        item["url"] = urljoin(final_url, item["url"]) if item["url"] else final_url
    label = source.get("label") or urlsplit(final_url).netloc
    return _events_from_posts(
        items,
        city=city,
        source_kind="rss",
        id_prefix="rs",
        label=label,
        contact=f"{urlsplit(final_url).scheme}://{urlsplit(final_url).netloc}",
        now_ts=now_ts,
        venue_hint=source.get("label") or "",
    )


# ----------------------------------------------------------------------------
# Official platform APIs
# ----------------------------------------------------------------------------

async def fetch_vk_wall(
    client: httpx.AsyncClient, city: str, source: dict[str, Any], now_ts: float
) -> list[dict[str, Any]]:
    token = (settings.VK_ACCESS_TOKEN or "").strip()
    if not token:
        raise SourceSkipped("не задан VK_ACCESS_TOKEN")
    domain = source["target"]
    response = await client.get(
        VK_API_URL,
        params={"domain": domain, "count": 30, "filter": "owner", "v": VK_API_VERSION},
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("error"):
        error = payload["error"]
        raise SourceError(f"VK API {error.get('error_code')}: {error.get('error_msg')}")
    items = (payload.get("response") or {}).get("items") or []
    posts: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict) or item.get("marked_as_ads"):
            continue
        text = str(item.get("text") or "")
        if not text.strip():
            continue
        posted = item.get("date")
        posts.append(
            {
                "post_id": str(item.get("id")),
                "text": text,
                "posted_at": datetime.fromtimestamp(int(posted), tz=timezone.utc) if posted else None,
                "url": f"https://vk.com/wall{item.get('owner_id')}_{item.get('id')}",
            }
        )
    return _events_from_posts(
        posts,
        city=city,
        source_kind="vk_wall",
        id_prefix="vk",
        label=source.get("label") or domain,
        contact=f"https://vk.com/{domain}",
        now_ts=now_ts,
        venue_hint=source.get("label") or "",
    )


async def fetch_instagram_account(
    client: httpx.AsyncClient, city: str, source: dict[str, Any], now_ts: float
) -> list[dict[str, Any]]:
    token = (settings.IG_GRAPH_ACCESS_TOKEN or "").strip()
    account_id = (settings.IG_BUSINESS_ACCOUNT_ID or "").strip()
    if not token or not account_id:
        raise SourceSkipped("не заданы IG_GRAPH_ACCESS_TOKEN и IG_BUSINESS_ACCOUNT_ID")
    if not account_id.isdigit():
        raise SourceError("IG_BUSINESS_ACCOUNT_ID должен быть числовым идентификатором")
    username = source["target"]
    version = (settings.IG_GRAPH_API_VERSION or "").strip().strip("/")
    base = f"{GRAPH_API_HOST}/{version}" if version else GRAPH_API_HOST
    fields = (
        f"business_discovery.username({username})"
        "{username,name,media.limit(25){id,caption,timestamp,permalink,media_type}}"
    )
    response = await client.get(
        f"{base}/{account_id}",
        params={"fields": fields},
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    payload = response.json()
    discovery = payload.get("business_discovery") if isinstance(payload, dict) else None
    if not isinstance(discovery, dict):
        raise SourceError("аккаунт не найден или не является бизнес-аккаунтом")
    posts: list[dict[str, Any]] = []
    for item in ((discovery.get("media") or {}).get("data") or []):
        if not isinstance(item, dict) or not str(item.get("caption") or "").strip():
            continue
        posted_at, _ = parse_iso_datetime(str(item.get("timestamp") or ""), timezone.utc)
        posts.append(
            {
                "post_id": str(item.get("id")),
                "text": str(item["caption"]),
                "posted_at": posted_at,
                "url": str(item.get("permalink") or f"https://www.instagram.com/{username}/"),
            }
        )
    label = source.get("label") or capitalize_first(clean_line(discovery.get("name") or username))
    return _events_from_posts(
        posts,
        city=city,
        source_kind="instagram",
        id_prefix="ig",
        label=label,
        contact=f"https://www.instagram.com/{username}/",
        now_ts=now_ts,
        venue_hint=label,
    )


Fetcher = Callable[[httpx.AsyncClient, str, dict[str, Any], float], Any]

FETCHERS: dict[str, Fetcher] = {
    "telegram": fetch_telegram_channel,
    "jsonld": fetch_jsonld_page,
    "ics": fetch_ics_feed,
    "rss": fetch_rss_feed,
    "vk_wall": fetch_vk_wall,
    "instagram": fetch_instagram_account,
}


async def fetch_source(
    client: httpx.AsyncClient, city: str, source: dict[str, Any], now_ts: Optional[float] = None
) -> list[dict[str, Any]]:
    """Fetch one configured source and return its upcoming rooms."""
    kind = source["kind"]
    if kind not in FETCHERS:
        raise SourceError(f"неизвестный тип источника {kind}")
    missing = source_requirement_missing(kind)
    if missing:
        raise SourceSkipped(missing)
    return await FETCHERS[kind](client, city, source, now_ts if now_ts is not None else time.time())
