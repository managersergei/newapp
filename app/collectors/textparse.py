"""Free-text announcement parser for Russian-language posts.

Venues announce events as plain posts (Telegram, VK, Instagram captions, RSS
items). This module extracts the date, time, title, venue and price from such
a text and scores how confident it is that the post is an upcoming event.

The parser is deliberately conservative: a post without a recognisable future
date is never turned into a room, and medium-confidence results are sent to a
review queue instead of being published.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from app.collectors.eventkit import (
    city_now,
    city_tz,
    clean_line,
    detect_category,
    normalize_title,
    strip_emoji,
)


PUBLISH_CONFIDENCE = 70
REVIEW_CONFIDENCE = 50
MAX_YEAR_ROLLOVER_DAYS = 120
# Posts come from the internet: everything past these bounds is ignored so that
# no input, however long or odd, can keep the parser busy.
MAX_TEXT_CHARS = 4000
MAX_LINE_CHARS = 400
MAX_LINES = 80

_MONTH_WORDS = (
    ("января", 1), ("январь", 1), ("янв", 1),
    ("февраля", 2), ("февраль", 2), ("фев", 2),
    ("марта", 3), ("март", 3), ("мар", 3),
    ("апреля", 4), ("апрель", 4), ("апр", 4),
    ("мая", 5), ("май", 5),
    ("июня", 6), ("июнь", 6), ("июн", 6),
    ("июля", 7), ("июль", 7), ("июл", 7),
    ("августа", 8), ("август", 8), ("авг", 8),
    ("сентября", 9), ("сентябрь", 9), ("сент", 9), ("сен", 9),
    ("октября", 10), ("октябрь", 10), ("окт", 10),
    ("ноября", 11), ("ноябрь", 11), ("ноя", 11),
    ("декабря", 12), ("декабрь", 12), ("дек", 12),
)
_MONTH_LOOKUP = dict(_MONTH_WORDS)
_MONTH_ALT = "|".join(word for word, _ in _MONTH_WORDS)

_RANGE_DATE_RE = re.compile(
    rf"(?<!\w)с\s+(\d{{1,2}})\s+по\s+\d{{1,2}}\s+({_MONTH_ALT})\.?(?!\w)(?:\s+(\d{{4}}))?", re.I
)
_TEXT_DATE_RE = re.compile(
    rf"(?<![\d.:])(\d{{1,2}})(?:\s*(?:-|\u2013|\u2014|и|,)\s*\d{{1,2}})?\s+({_MONTH_ALT})\.?(?!\w)(?:\s+(\d{{4}}))?",
    re.I,
)
_NUMERIC_DATE_RE = re.compile(r"(?<![\d.:])(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?(?![\d:])")
_TIME_CONTEXT_RE = re.compile(r"(?:\bв|\bк|\bс|\bдо|начало|старт|сбор|двери|начинаем)\s*$", re.I)
_COLON_TIME_RE = re.compile(r"(?<![\d:.])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
_DOT_TIME_RE = re.compile(r"(?<![\d:.])([01]?\d|2[0-3])\.([0-5]\d)(?![\d:.])")
_HOUR_WORD_RE = re.compile(r"\bв\s+(\d{1,2})\s*(?:час(?:ов|а)?|ч\b)(?:\s+(вечера|дня|утра))?", re.I)
_EVENING_RE = re.compile(r"\bв\s+(\d{1,2})\s+(вечера|дня|утра)", re.I)
_START_TIME_HINT_RE = re.compile(r"(?:начало|старт|начинаем)\D{0,14}$", re.I)

_RELATIVE_DAYS = (("послезавтра", 2), ("завтра", 1), ("сегодня", 0))
_WEEKDAY_RE = re.compile(
    r"(?<!\w)(?:в|во|на)\s+(?:эт(?:у|от|о)\s+|ближайш\w+\s+)?"
    r"(понедельник|вторник|сред[уа]|четверг|пятниц[уа]|суббот[уа]|воскресенье)(?!\w)",
    re.I,
)
_WEEKDAY_INDEX = {
    "понедельник": 0, "вторник": 1, "сред": 2, "четверг": 3,
    "пятниц": 4, "суббот": 5, "воскресенье": 6,
}

_VENUE_MARKER_RE = re.compile(
    "^\\s*(?:[\U0001F4CD\U0001F4CC\U0001F3E0\U0001F5FA]\uFE0F?\\s*[:\\-\u2013\u2014]?\\s*"
    r"|(?:где|место|адрес|локация|площадка)\s*[:\-\u2013\u2014]\s*)(.{3,})$",
    re.I,
)
_ADDRESS_RE = re.compile(
    r"(?:ул\.|улица|пр\.|пр-т|проспект|пер\.|переулок|наб\.|набережная|бульвар|б-р|площадь|пл\.|шоссе)\s*"
    r"[^,\n]{2,40}(?:,\s*(?:д\.\s*)?\d+\w?)?",
    re.I,
)
_FREE_RE = re.compile(r"вход\s+свободн|бесплатн|free entry", re.I)
_PRICE_RE = re.compile(
    r"(от\s*)?(\d[\d\s\u00a0]{1,7}\d|\d{2,6})\s*(\u20bd|руб\w*\.?|р\.|р\b|тг\b|тенге|\u20b8)", re.I
)
_EVENT_WORD_RE = re.compile(
    r"концерт|стендап|stand-?up|вечеринк|лекци|выставк|показ|турнир|\bигр[аыу]\b|квиз|мастер-класс|"
    r"фестивал|спектакл|экскурси|забег|пробежк|тренировк|дегустац|ужин|встреч[аиу]|митап|открыти|джем|"
    r"микрофон|\bшоу\b|маркет|ярмарк|настолк|настольн|мафи[яюи]|караоке|бранч|премьер|чтени|киноклуб|"
    r"кинопоказ|дискусси|презентаци|перформанс|опен-эйр|open air|(?<!\w)вечер(?!\w)|диджей|\bdj\b",
    re.I,
)
_NEWS_WORD_RE = re.compile(
    r"заявил|сообщил|предупредил|прокомментировал|по данным|трейлер|законопроект|(?<!\w)суд(?!\w)|задержа|"
    r"взлома|рассказал[аи]? о том|власти|министерств",
    re.I,
)
_TICKET_WORD_RE = re.compile(r"билет|регистрац|вход\b|запись|брон[ьи]|столик", re.I)
_PAST_WORD_RE = re.compile(
    r"как это было|фотоотч[её]т|итоги\b|спасибо всем,? кто|прош[её]л\b|прошла\b|прошло\b|состоял[аои]сь|"
    r"состоялся|вакансия|ищем в команду|отмен[её]н|переносится",
    re.I,
)
_GREETING_RE = re.compile(
    r"^(?:друзья|привет|всем привет|доброе утро|добрый день|добрый вечер|внимание|анонс|напоминаем|"
    r"напоминание|ура|важно|новости)[\s!,.:]*$",
    re.I,
)
_HASHTAG_RE = re.compile(r"(?<!\w)[#@][\w\d_]+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\s+[\u2014\u2013-]\s+")


@dataclass
class TextEvent:
    """What the parser understood from one announcement."""

    title: str
    starts_at: datetime
    has_time: bool
    venue: str
    price_text: str
    category: str
    confidence: int
    reasons: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "active" if self.confidence >= PUBLISH_CONFIDENCE else "review"


def _month_number(word: str) -> Optional[int]:
    """None for look-alike spellings that the case-insensitive pattern lets through."""
    return _MONTH_LOOKUP.get(word.lower().rstrip("."))


def _safe_date(year: int, month: int, day: int, reference: datetime) -> Optional[datetime]:
    try:
        return reference.replace(year=year, month=month, day=day, hour=0, minute=0, second=0, microsecond=0)
    except ValueError:
        return None


def _resolve_year(day: int, month: Optional[int], year: Optional[int], reference: datetime) -> Optional[datetime]:
    """Pick the year so that the date is the nearest one not before the post."""
    if month is None:
        return None
    if year is not None:
        if year < 100:
            year += 2000
        return _safe_date(year, month, day, reference)
    candidate = _safe_date(reference.year, month, day, reference)
    if candidate is None:
        # 29 February announced in a year that has none: it can only mean the next one.
        rolled = _safe_date(reference.year + 1, month, day, reference)
        if rolled is not None and rolled - reference <= timedelta(days=MAX_YEAR_ROLLOVER_DAYS):
            return rolled
        return None
    if candidate.date() < (reference - timedelta(days=2)).date():
        rolled = _safe_date(reference.year + 1, month, day, reference)
        # "5 января" in a December post is next year; "20 декабря" in a post of
        # 28 December is a recap of something that already happened.
        if rolled is None or rolled - reference > timedelta(days=MAX_YEAR_ROLLOVER_DAYS):
            return candidate
        candidate = rolled
    return candidate


def _find_date(text: str, reference: datetime) -> tuple[Optional[datetime], int, int, str]:
    """Return `(date, score, position_after_match, kind)`."""
    match = _RANGE_DATE_RE.search(text)
    if match:
        date = _resolve_year(int(match.group(1)), _month_number(match.group(2)),
                             int(match.group(3)) if match.group(3) else None, reference)
        if date:
            return date, 40, match.end(), "date"
    match = _TEXT_DATE_RE.search(text)
    if match:
        date = _resolve_year(int(match.group(1)), _month_number(match.group(2)),
                             int(match.group(3)) if match.group(3) else None, reference)
        if date:
            return date, 40, match.end(), "date"
    for match in _NUMERIC_DATE_RE.finditer(text):
        day, month = int(match.group(1)), int(match.group(2))
        year = int(match.group(3)) if match.group(3) else None
        if not 1 <= month <= 12 or not 1 <= day <= 31:
            continue
        if year is None and _TIME_CONTEXT_RE.search(text[max(0, match.start() - 12):match.start()]):
            continue
        date = _resolve_year(day, month, year, reference)
        if date:
            return date, 40, match.end(), "date"
    lowered = text.lower()
    for word, shift in _RELATIVE_DAYS:
        found = re.search(rf"(?<!\w){word}(?!\w)", lowered)
        if found:
            base = reference.replace(hour=0, minute=0, second=0, microsecond=0)
            return base + timedelta(days=shift), 35, found.end(), "relative"
    match = _WEEKDAY_RE.search(text)
    if match:
        word = match.group(1).lower()
        index = next((value for key, value in _WEEKDAY_INDEX.items() if word.startswith(key)), None)
        if index is not None:
            base = reference.replace(hour=0, minute=0, second=0, microsecond=0)
            return base + timedelta(days=(index - base.weekday()) % 7), 25, match.end(), "weekday"
    return None, 0, 0, ""


def _find_time(text: str, after: int) -> Optional[tuple[int, int]]:
    """Find the start time, preferring one introduced by a start hint or following the date."""
    candidates: list[tuple[int, int, int, bool]] = []
    for match in _COLON_TIME_RE.finditer(text):
        hinted = bool(_START_TIME_HINT_RE.search(text[max(0, match.start() - 24):match.start()]))
        candidates.append((match.start(), int(match.group(1)), int(match.group(2)), hinted))
    for match in _DOT_TIME_RE.finditer(text):
        hour, minute = int(match.group(1)), int(match.group(2))
        before = text[max(0, match.start() - 12):match.start()]
        in_time_context = bool(_TIME_CONTEXT_RE.search(before))
        looks_like_date = 1 <= minute <= 12 and 1 <= hour <= 31
        if in_time_context or not looks_like_date:
            hinted = bool(_START_TIME_HINT_RE.search(text[max(0, match.start() - 24):match.start()]))
            candidates.append((match.start(), hour, minute, hinted))
    for match in _EVENING_RE.finditer(text):
        hour = int(match.group(1))
        if match.group(2).lower() in ("вечера", "дня") and hour < 12:
            hour += 12
        if 0 <= hour <= 23:
            candidates.append((match.start(), hour, 0, False))
    for match in _HOUR_WORD_RE.finditer(text):
        hour = int(match.group(1))
        if (match.group(2) or "").lower() in ("вечера", "дня") and hour < 12:
            hour += 12
        if 0 <= hour <= 23:
            candidates.append((match.start(), hour, 0, False))
    if not candidates:
        return None
    hinted = [c for c in candidates if c[3]]
    if hinted:
        return hinted[0][1], hinted[0][2]
    following = sorted(c for c in candidates if c[0] >= after)
    chosen = following[0] if following else sorted(candidates)[0]
    return chosen[1], chosen[2]


def _strip_date_tokens(line: str) -> str:
    line = _RANGE_DATE_RE.sub(" ", line)
    line = _TEXT_DATE_RE.sub(" ", line)
    line = _NUMERIC_DATE_RE.sub(" ", line)
    line = _COLON_TIME_RE.sub(" ", line)
    line = _WEEKDAY_RE.sub(" ", line)
    line = re.sub(
        r"(?<!\w)(?:сегодня|завтра|послезавтра|начало|старт|сбор|двери|в|во|на|с|до|к|и|года?|г\.)(?!\w)",
        " ",
        line,
        flags=re.I,
    )
    return line


_DATE_TOKEN_RES = (_RANGE_DATE_RE, _TEXT_DATE_RE, _NUMERIC_DATE_RE, _COLON_TIME_RE, _DOT_TIME_RE, _WEEKDAY_RE)
_LEADING_PUNCT_RE = re.compile(r"^[\s,.:;!|\u2022\u2014\u2013\-]+")
_LEADING_DAY_WORD_RE = re.compile(r"^(?:сегодня|завтра|послезавтра|уже)(?!\w)", re.I)
_LEADING_PREPOSITION_RE = re.compile(r"^(?:в|во|на|с|к)(?!\w)\s*", re.I)
_LEADING_HOUR_PHRASE_RE = re.compile(
    r"^\d{1,2}\s*(?:час(?:ов|а)?|ч\.?)?\s*(?:вечера|утра|дня|ночи)(?!\w)|^\d{1,2}\s*(?:час(?:ов|а)?)(?!\w)", re.I
)
_TRAILING_PUNCT = " \t\n,;:!\u2014\u2013-"
_TRAILING_FILLER_WORDS = frozenset({
    "в", "во", "на", "с", "к", "до", "и", "начало", "старт", "сбор", "двери", "вход",
    "состоится", "пройдет", "пройдёт", "будет", "сегодня", "завтра", "послезавтра",
})


def _strip_trailing_filler(text: str) -> str:
    """Drop dangling prepositions and "starts"/"doors" words left after a date was cut off.

    Written as a plain loop: a pattern with a repeated group anchored at the end
    of the line backtracks exponentially on a long run of dashes.
    """
    while True:
        text = text.rstrip(_TRAILING_PUNCT)
        start = len(text)
        while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_"):
            start -= 1
        word = text[start:].lower()
        if not word or not (word in _TRAILING_FILLER_WORDS or word.startswith("откры")):
            return text
        text = text[:start]


def _letters(text: str) -> int:
    return len([ch for ch in text if ch.isalpha()])


def _first_token_span(text: str) -> Optional[tuple[int, int]]:
    spans = [m.span() for pattern in _DATE_TOKEN_RES for m in [pattern.search(text)] if m]
    return min(spans) if spans else None


def _trim_date_fragments(sentence: str) -> str:
    """Drop a leading date ("5 января - ...") and anything from the first date onwards."""
    text = sentence
    for _ in range(8):
        text = _LEADING_PUNCT_RE.sub("", text)
        span = _first_token_span(text)
        if span and span[0] <= 1:
            text = text[span[1]:]
            continue
        day_word = _LEADING_DAY_WORD_RE.match(text) or _LEADING_HOUR_PHRASE_RE.match(text)
        if day_word:
            text = text[day_word.end():]
            continue
        # A preposition goes only together with the date or time it introduces ("в 19:00",
        # "с 5 января"); "В Москве пройдёт фестиваль" keeps its first word.
        preposition = _LEADING_PREPOSITION_RE.match(text)
        if not preposition:
            break
        rest = text[preposition.end():]
        rest_span = _first_token_span(rest)
        if not (rest[:1].isdigit() or (rest_span and rest_span[0] == 0)):
            break
        text = rest
    span = _first_token_span(text)
    if span and _letters(text[:span[0]]) >= 6:
        text = text[:span[0]]
    text = _strip_trailing_filler(text)
    return text if _letters(text) >= 4 else sentence


def _pick_title(lines: list[str]) -> str:
    for line in lines:
        candidate = _HASHTAG_RE.sub(" ", line)
        candidate = clean_line(candidate).strip(" *_-\u2022\u2014\u2013|:;!.,")
        if not candidate or _GREETING_RE.match(candidate):
            continue
        if _VENUE_MARKER_RE.match(line):
            continue
        if _letters(_strip_date_tokens(candidate)) < 4:
            continue
        for sentence in _SENTENCE_SPLIT_RE.split(candidate):
            if _letters(_strip_date_tokens(sentence)) >= 4:
                candidate = sentence
                break
        return normalize_title(_trim_date_fragments(candidate).rstrip(" :;!.,"))
    return ""


def _pick_venue(raw_lines: list[str], default_venue: str) -> tuple[str, bool]:
    for line in raw_lines:
        match = _VENUE_MARKER_RE.match(line)
        if match:
            return clean_line(match.group(1), 160), True
    for line in raw_lines:
        match = _ADDRESS_RE.search(line)
        if match:
            venue = clean_line(line, 160)
            if default_venue and default_venue.lower() not in venue.lower():
                venue = f"{default_venue}, {clean_line(match.group(0), 100)}"
            return venue, True
    return default_venue, False


def _pick_price(text: str) -> str:
    if _FREE_RE.search(text):
        return "Вход свободный"
    match = _PRICE_RE.search(text)
    if not match:
        return ""
    amount = re.sub(r"[\s\u00a0]+", "", match.group(2))
    unit = match.group(3).lower()
    currency = "тг" if unit.startswith(("тг", "тен", "\u20b8")) else "руб."
    formatted = f"{int(amount):,}".replace(",", " ")
    return f"{'от ' if match.group(1) else ''}{formatted} {currency}"


def extract_event_from_text(
    text: str,
    city: str,
    posted_at: Optional[datetime] = None,
    now: Optional[datetime] = None,
    default_venue: str = "",
) -> Optional[TextEvent]:
    """Parse one announcement; None when it is not an upcoming event."""
    if not text or not text.strip():
        return None
    text = text[:MAX_TEXT_CHARS]
    tz = city_tz(city)
    now_local = (now or city_now(city)).astimezone(tz)
    reference = (posted_at or now_local).astimezone(tz)
    raw_lines = [line.strip()[:MAX_LINE_CHARS] for line in text.replace("\r", "\n").split("\n") if line.strip()]
    raw_lines = raw_lines[:MAX_LINES]
    lines = [clean_line(line) for line in raw_lines]
    lines = [line for line in lines if line]
    flat = " \n ".join(lines)
    if not flat:
        return None

    date, date_score, after, kind = _find_date(flat, reference)
    if date is None:
        return None
    reasons = [kind]
    confidence = date_score
    clock = _find_time(flat, after)
    has_time = clock is not None
    if clock:
        date = date.replace(hour=clock[0], minute=clock[1])
        confidence += 20
        reasons.append("time")
    if date.date() < now_local.date():
        return None
    if has_time and date < now_local - timedelta(hours=3):
        return None

    title = _pick_title(lines)
    if not title:
        return None
    venue, venue_found = _pick_venue(raw_lines, default_venue)
    has_event_word = bool(_EVENT_WORD_RE.search(flat))
    has_ticket_word = bool(_TICKET_WORD_RE.search(flat))
    # A date alone is not an announcement: news and service posts mention dates too.
    if not (has_event_word or (has_time and (has_ticket_word or venue_found))):
        return None
    if venue_found:
        confidence += 15
        reasons.append("venue")
    elif default_venue:
        confidence += 10
        reasons.append("venue_known")
    if has_event_word:
        confidence += 15
        reasons.append("event_word")
    if has_ticket_word:
        confidence += 10
        reasons.append("ticket_word")
    if _PAST_WORD_RE.search(flat):
        confidence -= 40
        reasons.append("past_or_cancelled")
    if _NEWS_WORD_RE.search(flat):
        confidence -= 30
        reasons.append("news_wording")
    if kind == "weekday" or (not has_time and not venue_found and not default_venue):
        # Only a weekday, or neither a time nor a place: an operator confirms before it is published.
        confidence = min(confidence, PUBLISH_CONFIDENCE - 5)
    confidence = max(0, min(100, confidence))
    if confidence < REVIEW_CONFIDENCE:
        return None
    return TextEvent(
        title=title,
        starts_at=date,
        has_time=has_time,
        venue=venue,
        price_text=_pick_price(strip_emoji(flat)),
        category=detect_category(title, [flat]),
        confidence=confidence,
        reasons=reasons,
    )
