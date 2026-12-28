"""Event normalisation shared by every afisha source.

Turns raw fields of any source into one room dict: clean title without emoji,
a URL-safe slug, a start timestamp, a human-readable Russian date line and a
fingerprint used to merge the same event coming from different sources.
"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.common import CITIES, make_event_slug


WEEKDAYS_SHORT = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
MONTHS_GEN = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)

# Emoji, pictographs, arrows, dingbats, variation selectors and joiners.
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U0001FB00-\U0001FBFF\U000E0020-\U000E007F"
    "\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF\u2190-\u21FF\uFE00-\uFE0F\u200B-\u200D\u20E3\u2060]"
)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

SOURCE_CATEGORY_MAP = {
    "stand-up": "standup",
    "concert": "concert",
    "festival": "concert",
    "cinema": "cinema",
    "exhibition": "art",
    "theater": "art",
    "education": "art",
    "tour": "art",
    "photo": "art",
    "party": "party",
    "entertainment": "party",
    "holiday": "party",
    "quest": "boardgames",
    "games": "boardgames",
    "recreation": "sport",
    "sport": "sport",
    # schema.org event types
    "comedyevent": "standup",
    "musicevent": "concert",
    "screeningevent": "cinema",
    "sportsevent": "sport",
    "exhibitionevent": "art",
    "visualartsevent": "art",
    "theaterevent": "art",
    "literaryevent": "art",
    "educationevent": "art",
    "danceevent": "party",
    "socialevent": "party",
    "foodevent": "gastro",
}

KEYWORD_CATEGORIES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("standup", re.compile(r"стендап|stand-?up|открыт\w+ микрофон|комик|импров", re.I)),
    ("boardgames", re.compile(r"настольн(?!\w*\s+теннис)|настолк|квиз|мафи[яюи]|киберспорт|квест|\bигротек", re.I)),
    (
        "sport",
        re.compile(
            r"забег|пробежк|йог[аи]|теннис|велозаезд|тренировк|футбол|волейбол|скалодром|каток|падел|бег\w* клуб",
            re.I,
        ),
    ),
    ("gastro", re.compile(r"дегустац|ужин|гастро|бранч|винн|кулинарн|фуд", re.I)),
    ("cinema", re.compile(r"кинопоказ|кинотеатр|фильм|киноклуб|кинолекц", re.I)),
    ("party", re.compile(r"вечеринк|диджей|\bdj\b|рейв|танцевальн|дискотек", re.I)),
    ("concert", re.compile(r"концерт|оркестр|джаз|рок-|\blive\b|живая музыка|джем", re.I)),
    ("art", re.compile(r"выставк|экспозиц|галере|музе[йя]|лекци|спектакл|экскурси|вернисаж", re.I)),
)

TITLE_MAX_LEN = 110
VENUE_MAX_LEN = 160
# Bounds for text that arrives from the internet before any pattern is applied to it.
RAW_TITLE_MAX_CHARS = 600
CATEGORY_HINT_MAX_CHARS = 2000
# Events outside these years are source mistakes (and overflow time zone arithmetic).
MIN_EVENT_YEAR = 2020
MAX_EVENT_YEAR = 2100
VENUE_PLACEHOLDER = "Площадка уточняется"
PRICE_PLACEHOLDER = "Цена уточняется"
SAME_OCCASION_MAX_GAP_SECONDS = 90 * 60
_VENUE_STOP_WORDS = frozenset({
    "бар", "клуб", "кафе", "антикафе", "ресторан", "паб", "зал", "центр", "дом", "парк", "музей", "галерея",
    "театр", "пространство", "площадка", "улица", "проспект", "переулок", "бульвар", "набережная", "площадь",
    "шоссе", "стр", "корп", "этаж", "москва", "bar", "club", "cafe", "the",
})


def city_tz(city: str) -> timezone:
    """Fixed UTC offset of a supported city (none of them observes DST)."""
    return timezone(timedelta(hours=CITIES[city]["utc_offset"]))


def city_now(city: str, now_ts: Optional[float] = None) -> datetime:
    """Current local time of the city."""
    return datetime.fromtimestamp(now_ts if now_ts is not None else time.time(), tz=city_tz(city))


def format_event_datetime(dt: datetime) -> str:
    """`сб, 2 января, 19:00`"""
    return f"{WEEKDAYS_SHORT[dt.weekday()]}, {dt.day} {MONTHS_GEN[dt.month - 1]}, {dt:%H:%M}"


def format_event_date(dt: datetime) -> str:
    """`сб, 2 января` for events whose start time is unknown."""
    return f"{WEEKDAYS_SHORT[dt.weekday()]}, {dt.day} {MONTHS_GEN[dt.month - 1]}"


def strip_emoji(text: str) -> str:
    return EMOJI_RE.sub("", text or "")


def clean_line(text: Any, max_len: int = 0) -> str:
    """Single-line text without emoji, control characters or repeated spaces."""
    value = _CONTROL_RE.sub(" ", strip_emoji(str(text or "")))
    value = " ".join(value.replace("\u00a0", " ").split())
    if max_len and len(value) > max_len:
        value = value[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."
    return value


def capitalize_first(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def normalize_title(text: Any) -> str:
    """Readable title: no emoji, no shouting caps, bounded length."""
    title = clean_line(str(text or "")[:RAW_TITLE_MAX_CHARS]).strip(" \"'*_#-:;,.|\u2022")
    letters = [ch for ch in title if ch.isalpha()]
    if len(letters) >= 6 and sum(1 for ch in letters if ch.isupper()) / len(letters) > 0.7:
        title = title.lower()
        title = re.sub(r"([«\"\u201c])(\w)", lambda m: m.group(1) + m.group(2).upper(), title)
    title = capitalize_first(title)
    if len(title) > TITLE_MAX_LEN:
        title = title[:TITLE_MAX_LEN].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."
    return title


def detect_category(title: str, source_categories: list[str] | None = None) -> str:
    """Map a title and source categories to one of the Connectica categories."""
    title = (title or "")[:RAW_TITLE_MAX_CHARS]
    hints = [str(c)[:CATEGORY_HINT_MAX_CHARS] for c in (source_categories or [])[:20]]
    for category, pattern in KEYWORD_CATEGORIES[:4]:
        if pattern.search(title):
            return category
    for raw in hints:
        mapped = SOURCE_CATEGORY_MAP.get(raw.lower())
        if mapped:
            return mapped
    haystack = " ".join([title] + hints)[: RAW_TITLE_MAX_CHARS + CATEGORY_HINT_MAX_CHARS]
    for category, pattern in KEYWORD_CATEGORIES:
        if pattern.search(haystack):
            return category
    return "concert"


def fingerprint_for(city: str, title: str, starts_at: Optional[datetime], fallback: str = "") -> str:
    """Coarse key of an event regardless of its source: city + title + local day.

    Two rows with one fingerprint are candidates for being the same event;
    `same_occasion` then compares the venue and the start time.
    """
    normalized = re.sub(r"[\W_]+", "", (title or "").lower())
    day = starts_at.strftime("%Y-%m-%d") if starts_at else re.sub(r"\s+", "", fallback.lower())
    return hashlib.sha1(f"{city}|{normalized}|{day}".encode("utf-8")).hexdigest()[:20]


def venue_tokens(venue: Any) -> frozenset[str]:
    """Significant words of a venue line; empty when the venue is unknown."""
    text = str(venue or "").lower()
    if not text or text == VENUE_PLACEHOLDER.lower():
        return frozenset()
    words = re.findall(r"[^\W_]+", text[:VENUE_MAX_LEN])
    return frozenset(w for w in words if (len(w) >= 3 or w.isdigit()) and w not in _VENUE_STOP_WORDS)


def same_occasion(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """True when two rows with one fingerprint describe one event, not two events with one name.

    "Открытый микрофон" in two bars on one evening shares a title and a day:
    such rows differ by venue or by start time and must stay separate rooms.
    """
    if not left.get("fingerprint") or left.get("fingerprint") != right.get("fingerprint"):
        return False
    left_venue, right_venue = venue_tokens(left.get("venue")), venue_tokens(right.get("venue"))
    if left_venue and right_venue and not (left_venue & right_venue):
        return False
    left_ts, right_ts = left.get("starts_at_ts"), right.get("starts_at_ts")
    if left_ts is None or right_ts is None:
        return True
    left_dated = _is_date_only(left)
    right_dated = _is_date_only(right)
    if left_dated or right_dated:
        return True
    return abs(int(left_ts) - int(right_ts)) <= SAME_OCCASION_MAX_GAP_SECONDS


def _is_date_only(event: dict[str, Any]) -> bool:
    """Rows built from a date without a time start at local midnight and say so in their text."""
    return ":" not in str(event.get("starts_at_text") or "")


def safe_http_url(url: Any, https_only: bool = False) -> str:
    """Return the URL when it is a plain http(s) link, otherwise an empty string."""
    value = str(url or "").strip()
    if value.startswith("//"):
        value = "https:" + value
    if https_only:
        return value if value.startswith("https://") else ""
    return value if value.startswith(("https://", "http://")) else ""


def within_window(
    starts_ts: Optional[float], ends_ts: Optional[float], now_ts: float, window_days: int
) -> bool:
    """True for events that are not over and start within the harvest window."""
    horizon = now_ts + window_days * 86400
    if ends_ts is not None and ends_ts < now_ts:
        return False
    if starts_ts is None:
        return ends_ts is not None
    if ends_ts is None and starts_ts < now_ts - 3 * 3600:
        return False
    return starts_ts <= horizon


def _to_city_time(value: Optional[datetime], city: str) -> Optional[datetime]:
    """Local time of the city; ValueError for dates no real event can have."""
    if value is None:
        return None
    if not MIN_EVENT_YEAR <= value.year <= MAX_EVENT_YEAR:
        raise ValueError(f"event year {value.year} is out of range")
    return value.astimezone(city_tz(city))


def build_event(
    *,
    city: str,
    source: str,
    external_id: str,
    title: str,
    starts_at: Optional[datetime] = None,
    ends_at: Optional[datetime] = None,
    has_time: bool = True,
    starts_at_text: str = "",
    venue: str = "",
    price_text: str = "",
    image_url: str = "",
    event_url: str = "",
    organizer_name: str = "",
    organizer_contact: str = "",
    category: str = "",
    categories_hint: list[str] | None = None,
    status: str = "active",
    slug_suffix: str = "",
    end_has_time: bool = True,
) -> Optional[dict[str, Any]]:
    """Normalise raw source fields into a room dict; None when there is no usable title or date."""
    clean_title = normalize_title(title)
    if len([ch for ch in clean_title if ch.isalpha()]) < 3:
        return None
    try:
        local_start = _to_city_time(starts_at, city)
        local_end = _to_city_time(ends_at, city)
    except (OverflowError, ValueError, OSError):
        return None
    if local_end is not None and not end_has_time:
        # "Ends on 5 January" means the whole of that day, not its first minute.
        local_end = local_end.replace(hour=23, minute=59, second=0, microsecond=0)
    if local_start is not None and local_end is not None and local_end < local_start:
        local_end = None
    if not starts_at_text:
        if local_start:
            starts_at_text = format_event_datetime(local_start) if has_time else format_event_date(local_start)
        else:
            starts_at_text = "В ближайшие дни"
    starts_ts = int(local_start.timestamp()) if local_start else None
    ends_ts = int(local_end.timestamp()) if local_end else None
    if local_start and not has_time and ends_ts is None:
        # A date without a time stays valid until the end of that local day.
        ends_ts = int(local_start.replace(hour=23, minute=59, second=0, microsecond=0).timestamp())
    suffix = slug_suffix or str(external_id)
    return {
        "slug": make_event_slug(city, clean_title, suffix),
        "source": source,
        "external_id": str(external_id),
        "city": city,
        "category": category or detect_category(clean_title, categories_hint),
        "title": clean_title,
        "venue": clean_line(str(venue or "")[:RAW_TITLE_MAX_CHARS], VENUE_MAX_LEN) or VENUE_PLACEHOLDER,
        "starts_at_text": starts_at_text,
        "price_text": clean_line(str(price_text or "")[:200], 60) or PRICE_PLACEHOLDER,
        "image_url": safe_http_url(image_url, https_only=True),
        "event_url": safe_http_url(event_url),
        "organizer_name": clean_line(str(organizer_name or "")[:300], 120),
        "organizer_contact": clean_line(str(organizer_contact or "")[:300], 160),
        "solo_match_count": 0,
        "starts_at_ts": starts_ts,
        "ends_at_ts": ends_ts,
        "fingerprint": fingerprint_for(city, clean_title, local_start, starts_at_text),
        "status": status,
        "_sort_key": float(starts_ts if starts_ts is not None else time.time()),
    }
