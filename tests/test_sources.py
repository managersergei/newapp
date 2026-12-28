"""Local afisha sources: announcement parser, connectors, safety guards and the orchestrator."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.collectors import afisha_harvester as harvester
from app.collectors import sources
from app.collectors.afisha_harvester import (
    DEMO_SOURCE,
    add_manual_event,
    build_manual_event,
    harvest_city_events_with_report,
    import_events_csv,
    merge_duplicates,
    parse_events_csv,
    preview_source,
)
from app.collectors.eventkit import (
    EMOJI_RE,
    MONTHS_GEN,
    build_event,
    city_now,
    city_tz,
    fingerprint_for,
    normalize_title,
    within_window,
)
from app.collectors.textparse import PUBLISH_CONFIDENCE, extract_event_from_text
from app.common import SLUG_RE
from app.config import settings
from app.db import (
    add_afisha_source,
    get_event_by_slug,
    list_afisha_sources,
    list_events,
    list_harvest_runs,
    list_public_events,
    set_event_status,
)
from tests.conftest import run


MSK = timezone(timedelta(hours=3))
POSTED = datetime(2026, 12, 28, 12, 0, tzinfo=MSK)  # a Monday


def parse(text: str, **kwargs):
    kwargs.setdefault("posted_at", POSTED)
    kwargs.setdefault("now", POSTED)
    return extract_event_from_text(text, "msk", **kwargs)


def future(days: int, hour: int = 20, minute: int = 0) -> datetime:
    base = city_now("msk").replace(hour=hour, minute=minute, second=0, microsecond=0)
    return base + timedelta(days=days)


def ru_date(dt: datetime) -> str:
    return f"{dt.day} {MONTHS_GEN[dt.month - 1]}"


def mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=5.0)


def no_robots(request: httpx.Request):
    """Shared branch of the mock handlers: sites without a robots.txt."""
    if request.url.path == "/robots.txt":
        return httpx.Response(404)
    return None


# ----------------------------------------------------------------------------
# Announcement parser
# ----------------------------------------------------------------------------

def test_parser_reads_a_typical_venue_post():
    text = (
        "\U0001F3A4 СТЕНДАП В БАРЕ «СОВА»\n\n3 января в 20:00\n\U0001F4CD ул. Покровка, 17\n"
        "Вход 500 руб, бронь столиков в директ\n#стендап #москва"
    )
    event = parse(text)
    assert event.title == "Стендап в баре «Сова»"
    assert event.starts_at == datetime(2027, 1, 3, 20, 0, tzinfo=MSK) and event.has_time
    assert event.venue == "ул. Покровка, 17"
    assert event.price_text == "500 руб."
    assert event.category == "standup"
    assert event.confidence >= PUBLISH_CONFIDENCE and event.status == "active"
    assert not EMOJI_RE.search(event.title + event.venue)


@pytest.mark.parametrize(
    ("text", "expected_title", "expected_start", "has_time"),
    [
        ("Друзья!\nКиноклуб: смотрим «Сталкер» и обсуждаем\n02.01 в 19.30, антикафе на Чистых\nВход свободный",
         "Киноклуб: смотрим «Сталкер» и обсуждаем", datetime(2027, 1, 2, 19, 30, tzinfo=MSK), True),
        ("Завтра играем в мафию! Сбор в 19:00, начало в 19:30. Запись в комментариях",
         "Играем в мафию", datetime(2026, 12, 29, 19, 30, tzinfo=MSK), True),
        ("5 января \u2014 лекция об импрессионистах. Регистрация по ссылке, начало 18:30",
         "Лекция об импрессионистах", datetime(2027, 1, 5, 18, 30, tzinfo=MSK), True),
        ("Турнир по настольному теннису 10.01.2027, начало в 11.00, пр. Мира, 5",
         "Турнир по настольному теннису", datetime(2027, 1, 10, 11, 0, tzinfo=MSK), True),
        ("31.12 | Новогодняя ночь в клубе\nНачало в 23:00, билеты от 3000 р.",
         "Новогодняя ночь в клубе", datetime(2026, 12, 31, 23, 0, tzinfo=MSK), True),
        ("Дегустация вин 6 января в 8 вечера, осталось 4 места",
         "Дегустация вин", datetime(2027, 1, 6, 20, 0, tzinfo=MSK), True),
        ("АНОНС\n\nДжазовый джем-сейшн\nКогда: 2 января, 21:00\nГде: бар «Нота», Арбат, 1\nВход свободный",
         "Джазовый джем-сейшн", datetime(2027, 1, 2, 21, 0, tzinfo=MSK), True),
    ],
)
def test_parser_extracts_title_date_and_time(text, expected_title, expected_start, has_time):
    event = parse(text)
    assert event is not None
    assert event.title == expected_title
    assert event.starts_at == expected_start
    assert event.has_time is has_time
    assert event.status == "active"


def test_parser_reads_prices_venue_and_category():
    assert parse("Концерт 4 января, 20:00. Билеты от 5 000 тг").price_text == "от 5 000 тг"
    assert parse("Выставка 30 декабря. Билеты от 1 200 \u20bd").price_text == "от 1 200 руб."
    assert parse("Киноклуб 02.01 в 19:30. Вход свободный").price_text == "Вход свободный"
    jam = parse("Джем\nКогда: 2 января, 21:00\nГде: бар «Нота», Арбат, 1")
    assert jam.venue == "бар «Нота», Арбат, 1"
    tennis = parse("Турнир по настольному теннису 10.01.2027, начало в 11.00, пр. Мира, 5", default_venue="Клуб")
    assert tennis.category == "sport" and tennis.venue == "Клуб, пр. Мира, 5"
    assert parse("Концерт 4 января, 20:00", default_venue="Бар «Сова»").venue == "Бар «Сова»"


@pytest.mark.parametrize(
    "text",
    [
        "Новое меню уже в баре! Приходите пробовать",
        "Как это было: фотоотчёт с концерта 20 декабря",
        "25 декабря прошёл наш большой концерт, спасибо всем!",
        "В субботу будет хорошая погода, гуляйте",
        "Ищем в команду бармена, собеседования 3 января",
        "",
        "   \n  ",
    ],
)
def test_parser_ignores_posts_that_are_not_upcoming_events(text):
    assert parse(text) is None


def test_parser_sends_vague_announcements_to_review():
    event = parse("В субботу устраиваем вечеринку с диджеем, двери 22:00, начало 23:00")
    assert event.status == "review" and event.confidence < PUBLISH_CONFIDENCE
    assert event.title == "Устраиваем вечеринку с диджеем"
    assert event.starts_at == datetime(2027, 1, 2, 23, 0, tzinfo=MSK)
    # No time and no place: published only when the source is a known venue.
    text = "Выставка «Свет» открыта с 30 декабря по 10 января. Билеты от 1 200 \u20bd"
    unknown, known = parse(text), parse(text, default_venue="Галерея «Свет»")
    assert unknown.title == known.title == "Выставка «Свет»"
    assert unknown.starts_at == datetime(2026, 12, 30, 0, 0, tzinfo=MSK) and not unknown.has_time
    assert unknown.status == "review" and known.status == "active" and known.venue == "Галерея «Свет»"


def test_parser_handles_real_world_shapes():
    # First sentence up to a dash is the title; several dates give the first one; the pin may carry a colon.
    text = (
        "\u201cБиг стендап\u201d - когда не осталось сил на салатики и хочется простого человеческого хи-хи\n\n"
        "\U0001F332Состав на 30 и 31 декабря:\nЛев\nМиша\n\n\u2744\uFE0F Билеты\n"
        "\U0001F4CD: Рождественский бульвар, 10/7, стр. 1\n18+"
    )
    event = parse(text)
    assert event.title == "\u201cБиг стендап\u201d"
    assert event.starts_at == datetime(2026, 12, 30, 0, 0, tzinfo=MSK) and not event.has_time
    assert event.venue == "Рождественский бульвар, 10/7, стр. 1"
    assert event.category == "standup" and event.status == "active"


@pytest.mark.parametrize(
    "text",
    [
        "Чиновница предупредила, что с 1 января вступают в силу новые правила записи к врачу",
        "Вышел трейлер ленты «Мон», премьера 21 января",
        "Хакеры взломали юридическую фирму, данные опубликуют 29 декабря",
        "3 января мы не работаем, билеты можно вернуть в кассе",
        "Книжный клуб. Глава 92: смотрите по ссылке",
    ],
)
def test_parser_does_not_mistake_news_for_events(text):
    event = parse(text)
    assert event is None or event.status == "review"
    assert event is None or "news_wording" in event.reasons or event.confidence < PUBLISH_CONFIDENCE


def test_parser_never_returns_past_events():
    later = datetime(2027, 1, 20, 12, 0, tzinfo=MSK)
    assert parse("Стендап 3 января в 20:00, вход 500 руб", now=later) is None
    assert parse("Сегодня концерт в 10:00, билеты на входе", posted_at=POSTED, now=POSTED.replace(hour=18)) is None
    # A date mentioned long after it happened is not pushed a year ahead...
    assert parse("Концерт 2 августа, билеты в продаже") is None
    # ...while an announcement a couple of months ahead rolls over the new year.
    assert parse("Концерт 2 марта, билеты в продаже").starts_at == datetime(2027, 3, 2, 0, 0, tzinfo=MSK)


def test_parser_handles_hostile_input():
    assert parse("31.02 концерт в 20:00") is None  # impossible date
    assert parse("99.99 в 25:61 концерт") is None
    huge = parse("Концерт 3 января в 20:00. " + "очень " * 5000)
    assert huge is not None and len(huge.title) <= 113


def test_title_normalisation():
    assert normalize_title("  \U0001F525 БОЛЬШОЙ КОНЦЕРТ «ЛЕТО»!! ") == "Большой концерт «Лето»!!"
    assert normalize_title("Вечер | джаз") == "Вечер | джаз"
    assert len(normalize_title("слово " * 60)) <= 113
    assert normalize_title("DJ Set") == "DJ Set"


def test_build_event_is_clean_and_bounded():
    start = datetime(2027, 1, 3, 20, 0, tzinfo=MSK)
    event = build_event(
        city="msk", source="telegram", external_id="tg55", title="\U0001F3B8 Рок-концерт <b>Группы</b>",
        starts_at=start, venue="Клуб\x00 «Шум»", price_text="500 руб.", image_url="http://insecure/img.jpg",
        event_url="javascript:alert(1)", organizer_name="Клуб",
    )
    assert SLUG_RE.match(event["slug"]) and len(event["slug"]) <= 40
    assert event["starts_at_text"] == "вс, 3 января, 20:00"
    assert event["starts_at_ts"] == int(start.timestamp()) and event["ends_at_ts"] is None
    assert event["image_url"] == "" and event["event_url"] == ""
    assert "\x00" not in event["venue"] and not EMOJI_RE.search(event["title"])
    assert event["solo_match_count"] == 0 and event["status"] == "active"
    assert build_event(city="msk", source="x", external_id="1", title="\U0001F525\U0001F525") is None
    all_day = build_event(city="msk", source="ics", external_id="2", title="Фестиваль еды", starts_at=start, has_time=False)
    assert all_day["starts_at_text"] == "вс, 3 января"
    assert all_day["ends_at_ts"] == int(start.replace(hour=23, minute=59).timestamp())


def test_fingerprint_ignores_case_punctuation_and_time_of_day():
    day = datetime(2027, 1, 3, 20, 0, tzinfo=MSK)
    base = fingerprint_for("msk", "Стендап в баре «Сова»", day)
    assert base == fingerprint_for("msk", "СТЕНДАП в баре Сова!", day.replace(hour=21))
    assert base != fingerprint_for("spb", "Стендап в баре «Сова»", day)
    assert base != fingerprint_for("msk", "Стендап в баре «Сова»", day + timedelta(days=1))


def test_within_window():
    now = 1_000_000.0
    assert within_window(now + 3600, None, now, 14)
    assert not within_window(now + 15 * 86400, None, now, 14)
    assert not within_window(now - 4 * 3600, None, now, 14)
    assert within_window(now - 5 * 86400, now + 86400, now, 14)  # running exhibition
    assert not within_window(now - 5 * 86400, now - 60, now, 14)
    assert not within_window(None, None, now, 14)


# ----------------------------------------------------------------------------
# Source targets
# ----------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("kind", "target", "expected"),
    [
        ("telegram", "https://t.me/s/standup_club", "standup_club"),
        ("telegram", "@Standup_Club", "Standup_Club"),
        ("telegram", "t.me/standup_club/123", "standup_club"),
        ("vk_wall", "https://vk.com/barsova", "barsova"),
        ("instagram", "https://www.instagram.com/Bar.Sova/", "bar.sova"),
        ("jsonld", "https://venue.example/afisha", "https://venue.example/afisha"),
        ("ics", "http://venue.example/cal.ics", "http://venue.example/cal.ics"),
    ],
)
def test_source_targets_are_normalised(kind, target, expected):
    assert sources.normalize_source_target(kind, target) == expected


@pytest.mark.parametrize(
    ("kind", "target"),
    [
        ("telegram", "ab"),
        ("telegram", "https://example.com/channel"),
        ("telegram", "name with spaces"),
        ("vk_wall", "https://example.com/club"),
        ("instagram", "bad name!"),
        ("jsonld", "ftp://venue.example/afisha"),
        ("jsonld", "venue.example/afisha"),
        ("rss", "https://user:secret@venue.example/feed"),
        ("rss", ""),
        ("facebook", "https://facebook.com/x"),
        ("jsonld", "https://venue.example/" + "a" * 600),
    ],
)
def test_bad_source_targets_are_rejected(kind, target):
    with pytest.raises(ValueError):
        sources.normalize_source_target(kind, target)


# ----------------------------------------------------------------------------
# Safe fetching
# ----------------------------------------------------------------------------

@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://localhost:8099/api/stats",
        "http://10.0.0.5/",
        "http://192.168.1.1/router",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://printer.local/",
        "ftp://venue.example/file",
        "file:///etc/passwd",
        "http:///nohost",
    ],
)
def test_internal_addresses_are_refused(url):
    with pytest.raises(sources.UrlNotAllowed):
        run(sources.assert_public_url(url))


def test_host_resolving_to_a_private_address_is_refused(monkeypatch):
    async def private(host):
        return ["10.1.2.3"]

    monkeypatch.setattr(sources, "_resolve_host", private)
    with pytest.raises(sources.UrlNotAllowed):
        run(sources.assert_public_url("https://sneaky.example/afisha"))
    run(sources.assert_public_url("https://8.8.8.8/"))  # a public literal needs no lookup


def test_unresolvable_host_is_refused_without_a_proxy(monkeypatch):
    async def broken(host):
        raise OSError("no such host")

    monkeypatch.setattr(sources, "_resolve_host", broken)
    monkeypatch.setattr(sources, "_proxy_in_use", lambda: False)
    with pytest.raises(sources.UrlNotAllowed):
        run(sources.assert_public_url("https://missing.example/"))


def test_redirect_to_an_internal_address_is_not_followed():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})

    async def scenario():
        async with mock_client(handler) as client:
            return await sources.fetch_page(client, "https://venue.example/afisha")

    with pytest.raises(sources.UrlNotAllowed):
        run(scenario())
    assert not any("169.254" in url for url in requested)


def test_robots_txt_is_respected_and_cached():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        return httpx.Response(200, text="<html>ok</html>")

    async def scenario():
        async with mock_client(handler) as client:
            text, final = await sources.fetch_page(client, "https://venue.example/afisha")
            await sources.fetch_page(client, "https://venue.example/afisha2")
            with pytest.raises(sources.SourceError, match="robots.txt"):
                await sources.fetch_page(client, "https://venue.example/private/list")
            return text, final

    text, final = run(scenario())
    assert text == "<html>ok</html>" and final == "https://venue.example/afisha"
    assert calls.count("/robots.txt") == 1
    assert "/private/list" not in calls


def test_unavailable_robots_txt_stops_the_fetch():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503) if request.url.path == "/robots.txt" else httpx.Response(200, text="ok")

    async def scenario():
        async with mock_client(handler) as client:
            await sources.fetch_page(client, "https://venue.example/afisha")

    with pytest.raises(sources.SourceError, match="robots.txt"):
        run(scenario())


def test_oversized_and_failing_pages_are_rejected():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/big":
            return httpx.Response(200, content=b"x" * (sources.MAX_RESPONSE_BYTES + 10))
        if request.url.path == "/loop":
            return httpx.Response(302, headers={"location": "/loop"})
        return httpx.Response(500)

    async def fetch(path: str):
        async with mock_client(handler) as client:
            await sources.fetch_page(client, f"https://venue.example{path}")

    with pytest.raises(sources.SourceError, match="3 МБ"):
        run(fetch("/big"))
    with pytest.raises(sources.SourceError, match="перенаправлений"):
        run(fetch("/loop"))
    with pytest.raises(sources.SourceError, match="HTTP 500"):
        run(fetch("/broken"))


def test_requests_identify_the_harvester_honestly():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200, text="ok")

    async def scenario():
        async with mock_client(handler) as client:
            await sources.fetch_page(client, "https://venue.example/afisha")

    run(scenario())
    assert all(req.headers["user-agent"] == "ConnecticaAfishaBot/1.0" for req in seen)
    assert all("cookie" not in req.headers for req in seen)


# ----------------------------------------------------------------------------
# Telegram channel preview
# ----------------------------------------------------------------------------

def tg_page(channel: str, posts: list[tuple[int, str, str]]) -> str:
    blocks = []
    for post_id, html, iso in posts:
        blocks.append(
            f'<div class="tgme_widget_message_wrap js-widget_message_wrap">'
            f'<div class="tgme_widget_message text_not_supported_wrap js-widget_message" data-post="{channel}/{post_id}">'
            f'<div class="tgme_widget_message_bubble">'
            f'<a class="tgme_widget_message_video_player"><time class="message_video_duration">0:14</time></a>'
            f'<div class="tgme_widget_message_text js-message_text" dir="auto">{html}</div>'
            f'<div class="tgme_widget_message_footer"><div class="tgme_widget_message_info">'
            f'<a class="tgme_widget_message_date" href="https://t.me/{channel}/{post_id}">'
            f'<time datetime="{iso}" class="time">12:00</time></a></div></div>'
            f"</div></div></div>"
        )
    return "<html><body><section class='tgme_channel_history'>" + "".join(blocks) + "</section></body></html>"


def test_telegram_preview_parser_reads_posts():
    html = tg_page(
        "sova_bar",
        [
            (101, "<b>Стендап</b> в пятницу<br/>Начало в 20:00 &amp; вход свободный<div class=\"x\">вложенный блок</div>",
             "2026-12-28T09:00:00+00:00"),
            (102, "", "2026-12-28T10:00:00+00:00"),
        ],
    )
    posts = sources.parse_telegram_preview(html)
    assert len(posts) == 1
    post = posts[0]
    assert post["post_id"] == "101" and post["channel"] == "sova_bar"
    assert post["url"] == "https://t.me/sova_bar/101"
    assert post["text"].startswith("Стендап в пятницу\nНачало в 20:00 & вход свободный")
    assert post["posted_at"] == datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
    assert sources.parse_telegram_preview("<html><body>nothing here</body></html>") == []
    assert sources.parse_telegram_preview("<div class='tgme_widget_message' data-post='a/1'><div") == []


def test_telegram_channel_becomes_rooms():
    when = future(3)
    posted = (city_now("msk") - timedelta(hours=5)).astimezone(timezone.utc).isoformat()
    html = tg_page(
        "sova_bar",
        [
            (201, f"\U0001F3A4 СТЕНДАП: ОТКРЫТЫЙ МИКРОФОН<br/><br/>{ru_date(when)} в 20:00<br/>"
                  f"\U0001F4CD ул. Покровка, 17<br/>Вход 500 руб, бронь столиков", posted),
            (202, "Новое меню уже в баре! Приходите пробовать", posted),
            (203, "Как это было: фотоотчёт с прошлой вечеринки", posted),
        ],
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        assert request.url.host == "t.me" and request.url.path == "/s/sova_bar"
        return httpx.Response(200, text=html)

    async def scenario():
        async with mock_client(handler) as client:
            return await sources.fetch_source(
                client, "msk", {"kind": "telegram", "target": "sova_bar", "label": "Бар «Сова»"}
            )

    events = run(scenario())
    assert len(events) == 1
    event = events[0]
    assert event["title"] == "Стендап: открытый микрофон" and event["category"] == "standup"
    assert event["source"] == "telegram" and event["external_id"] == "tg201"
    assert event["event_url"] == "https://t.me/sova_bar/201"
    assert event["organizer_name"] == "Бар «Сова»" and event["organizer_contact"] == "https://t.me/sova_bar"
    assert event["venue"] == "ул. Покровка, 17" and event["price_text"] == "500 руб."
    assert event["starts_at_ts"] == int(when.timestamp())
    assert event["status"] == "active" and event["solo_match_count"] == 0
    assert SLUG_RE.match(event["slug"])


def test_telegram_channel_without_preview_is_an_error():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "https://t.me/closed_channel"})

    async def scenario():
        async with mock_client(handler) as client:
            await sources.fetch_source(client, "msk", {"kind": "telegram", "target": "closed_channel", "label": ""})

    with pytest.raises(sources.SourceError, match="веб-просмотр"):
        run(scenario())


# ----------------------------------------------------------------------------
# schema.org Event markup
# ----------------------------------------------------------------------------

def jsonld_page(when: datetime) -> str:
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebSite", "name": "Клуб «Шум»"},
            {
                "@type": "MusicEvent",
                "name": "Вечер инди-музыки",
                "startDate": when.isoformat(),
                "endDate": (when + timedelta(hours=3)).isoformat(),
                "url": "/events/indie",
                "image": ["https://venue.example/img/indie.jpg"],
                "location": {
                    "@type": "Place",
                    "name": "Клуб «Шум»",
                    "address": {"@type": "PostalAddress", "streetAddress": "ул. Лесная, 5", "addressLocality": "Москва"},
                },
                "offers": [
                    {"@type": "Offer", "price": "2500", "priceCurrency": "RUB"},
                    {"@type": "Offer", "price": "1500", "priceCurrency": "RUB"},
                ],
                "organizer": {"@type": "Organization", "name": "Клуб «Шум»", "url": "https://venue.example"},
            },
            {
                "@type": "Event",
                "name": "Отменённый квиз",
                "startDate": when.isoformat(),
                "eventStatus": "https://schema.org/EventCancelled",
                "location": {"@type": "Place", "name": "Клуб"},
            },
            {
                "@type": "Event",
                "name": "Онлайн-лекция",
                "startDate": when.isoformat(),
                "eventAttendanceMode": "https://schema.org/OnlineEventAttendanceMode",
                "location": {"@type": "VirtualLocation", "url": "https://stream.example"},
            },
        ],
    }
    single = {
        "@context": "https://schema.org",
        "@type": "ComedyEvent",
        "name": "Импров-шоу",
        "startDate": when.strftime("%Y-%m-%d"),
        "location": "Клуб «Шум», малый зал",
        "offers": {"@type": "Offer", "price": 0, "priceCurrency": "RUB"},
    }
    return (
        "<html><head>"
        f'<script type="application/ld+json">{json.dumps(graph, ensure_ascii=False)}</script>'
        '<script type="application/ld+json">{ this is not json }</script>'
        f"<script type='application/ld+json'>{json.dumps(single, ensure_ascii=False)}</script>"
        "</head><body></body></html>"
    )


def test_jsonld_events_are_extracted():
    when = future(4)
    found = sources.extract_jsonld_events(jsonld_page(when), "https://venue.example/afisha", "msk", "Клуб «Шум»")
    # A cancelled event is reported with a marker so that a room opened for it earlier can be closed.
    assert [ev["title"] for ev in found if ev.get("_cancelled")] == ["Отменённый квиз"]
    events = [ev for ev in found if not ev.get("_cancelled")]
    assert [ev["title"] for ev in events] == ["Вечер инди-музыки", "Импров-шоу"]
    indie, improv = events
    assert indie["category"] == "concert" and indie["source"] == "jsonld"
    assert indie["event_url"] == "https://venue.example/events/indie"
    assert indie["image_url"] == "https://venue.example/img/indie.jpg"
    assert indie["venue"] == "Клуб «Шум», ул. Лесная, 5, Москва"
    assert indie["price_text"] == "от 1 500 руб."
    assert indie["starts_at_ts"] == int(when.timestamp())
    assert indie["ends_at_ts"] == int((when + timedelta(hours=3)).timestamp())
    assert indie["organizer_contact"] == "https://venue.example"
    assert improv["category"] == "standup" and improv["price_text"] == "Бесплатно"
    assert improv["venue"] == "Клуб «Шум», малый зал"
    assert improv["event_url"] == "https://venue.example/afisha"
    assert ":" not in improv["starts_at_text"]  # date only


def test_jsonld_page_without_markup_is_reported():
    def handler(request: httpx.Request) -> httpx.Response:
        return no_robots(request) or httpx.Response(200, text="<html><body>Афиша</body></html>")

    async def scenario():
        async with mock_client(handler) as client:
            await sources.fetch_source(client, "msk", {"kind": "jsonld", "target": "https://venue.example/afisha", "label": ""})

    with pytest.raises(sources.SourceError, match="schema.org"):
        run(scenario())


def test_jsonld_survives_hostile_documents():
    deep: dict = {"@type": "Event", "name": "Глубоко", "startDate": "2027-01-03T20:00:00+03:00"}
    for _ in range(40):
        deep = {"@graph": [deep]}
    html = f'<script type="application/ld+json">{json.dumps(deep)}</script>'
    assert sources.extract_jsonld_events(html, "https://venue.example/", "msk") == []
    odd = '<script type="application/ld+json">[1, "x", null, {"@type": ["Event"], "name": 5, "startDate": 7}]</script>'
    assert sources.extract_jsonld_events(odd, "https://venue.example/", "msk") == []


# ----------------------------------------------------------------------------
# iCalendar
# ----------------------------------------------------------------------------

def ics_text(when: datetime) -> str:
    local = when.strftime("%Y%m%dT%H%M%S")
    day = (when + timedelta(days=1)).strftime("%Y%m%d")
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "BEGIN:VEVENT",
            "UID:run-1@club.example",
            f"DTSTART;TZID=Europe/Moscow:{local}",
            f"DTEND;TZID=Europe/Moscow:{(when + timedelta(hours=2)).strftime('%Y%m%dT%H%M%S')}",
            "SUMMARY:Утренняя пробежка\\, 5 км",
            "LOCATION:Парк Горького\\, главный",
            "  вход",
            "URL:https://club.example/run",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "UID:fest-2@club.example",
            f"DTSTART;VALUE=DATE:{day}",
            "SUMMARY:Фестиваль настольных игр",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "UID:cancelled-3@club.example",
            f"DTSTART:{local}",
            "SUMMARY:Отменённая встреча",
            "STATUS:CANCELLED",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "SUMMARY:Без даты",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )


def test_ics_feed_becomes_rooms():
    when = future(2, hour=9)

    def handler(request: httpx.Request) -> httpx.Response:
        return no_robots(request) or httpx.Response(200, text=ics_text(when))

    async def scenario():
        async with mock_client(handler) as client:
            return await sources.fetch_source(
                client, "msk", {"kind": "ics", "target": "https://club.example/cal.ics", "label": "Беговой клуб"}
            )

    found = run(scenario())
    assert [ev["title"] for ev in found if ev.get("_cancelled")] == ["Отменённая встреча"]
    events = [ev for ev in found if not ev.get("_cancelled")]
    assert [ev["title"] for ev in events] == ["Утренняя пробежка, 5 км", "Фестиваль настольных игр"]
    run_event, fest = events
    assert run_event["starts_at_ts"] == int(when.timestamp()) and run_event["category"] == "sport"
    assert run_event["venue"] == "Парк Горького, главный вход"
    assert run_event["event_url"] == "https://club.example/run"
    assert fest["category"] == "boardgames" and fest["venue"] == "Беговой клуб"
    assert fest["ends_at_ts"] - fest["starts_at_ts"] == 23 * 3600 + 59 * 60
    assert fest["event_url"] == "https://club.example/cal.ics"


def test_ics_rejects_non_calendar_content():
    def handler(request: httpx.Request) -> httpx.Response:
        return no_robots(request) or httpx.Response(200, text="<html>login required</html>")

    async def scenario():
        async with mock_client(handler) as client:
            await sources.fetch_source(client, "msk", {"kind": "ics", "target": "https://club.example/cal.ics", "label": ""})

    with pytest.raises(sources.SourceError, match="iCalendar"):
        run(scenario())
    assert sources.parse_ics("BEGIN:VEVENT\nDTSTART:garbage\nSUMMARY:x\nEND:VEVENT", city_tz("msk")) == []


# ----------------------------------------------------------------------------
# RSS and Atom
# ----------------------------------------------------------------------------

def test_rss_and_atom_items_become_rooms():
    when = future(5, hour=19)
    posted = (city_now("msk") - timedelta(days=1)).astimezone(timezone.utc)
    rss = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Галерея</title>
<item><title>Лекция о современном искусстве</title><link>/news/lecture</link>
<guid>lecture-1</guid><pubDate>{posted.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate>
<description>&lt;p&gt;Ждём вас {ru_date(when)} в 19:00.&lt;/p&gt;&lt;p&gt;Регистрация обязательна, вход свободный&lt;/p&gt;</description></item>
<item><title>Мы обновили сайт</title><link>/news/site</link><description>Теперь удобнее</description></item>
</channel></rss>"""
    atom = f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Клуб</title>
<entry><title>Концерт группы «Ветер»</title><link rel="alternate" href="https://club.example/veter"/>
<id>urn:veter</id><updated>{posted.isoformat()}</updated>
<summary>{ru_date(when)}, начало в 20:30. Билеты от 900 руб.</summary></entry></feed>"""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=rss if request.url.path == "/rss.xml" else atom)

    async def scenario():
        async with mock_client(handler) as client:
            first = await sources.fetch_source(
                client, "msk", {"kind": "rss", "target": "https://gallery.example/rss.xml", "label": "Галерея «Свет»"}
            )
            second = await sources.fetch_source(
                client, "msk", {"kind": "rss", "target": "https://club.example/atom.xml", "label": ""}
            )
            return first, second

    first, second = run(scenario())
    assert len(first) == 1 and len(second) == 1
    lecture, concert = first[0], second[0]
    assert lecture["title"] == "Лекция о современном искусстве" and lecture["category"] == "art"
    assert lecture["event_url"] == "https://gallery.example/news/lecture"
    assert lecture["starts_at_ts"] == int(when.timestamp())
    assert lecture["venue"] == "Галерея «Свет»" and lecture["price_text"] == "Вход свободный"
    assert concert["title"] == "Концерт группы «Ветер»" and concert["price_text"] == "от 900 руб."
    assert concert["starts_at_ts"] == int(when.replace(hour=20, minute=30).timestamp())
    assert concert["event_url"] == "https://club.example/veter"
    assert concert["organizer_name"] == "club.example"


def test_feed_with_dtd_or_broken_xml_is_rejected():
    bomb = '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><rss><channel><item><title>&lol;</title></item></channel></rss>'
    with pytest.raises(sources.SourceError, match="DTD"):
        sources.parse_feed(bomb)
    with pytest.raises(sources.SourceError, match="XML"):
        sources.parse_feed("<rss><channel><item>")
    assert sources.parse_feed("<rss><channel></channel></rss>") == []
    assert sources.html_to_text("<p>Первая</p><p>Вторая &amp; третья<br>строка</p>") == "Первая\nВторая & третья\nстрока"


# ----------------------------------------------------------------------------
# Official platform APIs
# ----------------------------------------------------------------------------

def test_vk_wall_uses_the_official_api_with_a_token(monkeypatch):
    monkeypatch.setattr(settings, "VK_ACCESS_TOKEN", "vk-token-1")
    when = future(3, hour=21)
    posted = int((city_now("msk") - timedelta(hours=2)).timestamp())
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "response": {
                    "items": [
                        {"id": 77, "owner_id": -123, "date": posted,
                         "text": f"Вечеринка с диджеем\n{ru_date(when)}, начало в 21:00\nВход 700 руб, столики по брони"},
                        {"id": 78, "owner_id": -123, "date": posted, "marked_as_ads": 1,
                         "text": f"Реклама: концерт {ru_date(when)} в 20:00, билеты"},
                        {"id": 79, "owner_id": -123, "date": posted, "text": ""},
                    ]
                }
            },
        )

    async def scenario():
        async with mock_client(handler) as client:
            return await sources.fetch_source(client, "spb", {"kind": "vk_wall", "target": "barsova", "label": "Бар «Сова»"})

    events = run(scenario())
    assert len(seen) == 1
    request = seen[0]
    assert request.url.host == "api.vk.com" and request.url.path == "/method/wall.get"
    assert request.url.params["domain"] == "barsova" and request.url.params["filter"] == "owner"
    assert request.headers["authorization"] == "Bearer vk-token-1"
    assert "vk-token-1" not in str(request.url)
    assert len(events) == 1
    event = events[0]
    assert event["title"] == "Вечеринка с диджеем" and event["category"] == "party"
    assert event["event_url"] == "https://vk.com/wall-123_77"
    assert event["organizer_contact"] == "https://vk.com/barsova" and event["city"] == "spb"


def test_vk_api_error_is_reported(monkeypatch):
    monkeypatch.setattr(settings, "VK_ACCESS_TOKEN", "vk-token-1")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": {"error_code": 5, "error_msg": "User authorization failed"}})

    async def scenario():
        async with mock_client(handler) as client:
            await sources.fetch_source(client, "msk", {"kind": "vk_wall", "target": "barsova", "label": ""})

    with pytest.raises(sources.SourceError, match="User authorization failed"):
        run(scenario())


def test_instagram_uses_graph_api_business_discovery_only(monkeypatch):
    monkeypatch.setattr(settings, "IG_GRAPH_ACCESS_TOKEN", "ig-token-1")
    monkeypatch.setattr(settings, "IG_BUSINESS_ACCOUNT_ID", "17841400000000000")
    monkeypatch.setattr(settings, "IG_GRAPH_API_VERSION", "v21.0")
    when = future(6, hour=19)
    posted = (city_now("msk") - timedelta(hours=8)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "business_discovery": {
                    "username": "sova.bar",
                    "name": "Бар «Сова»",
                    "media": {
                        "data": [
                            {"id": "900", "timestamp": posted, "permalink": "https://www.instagram.com/p/AbC/",
                             "caption": f"\u2728 Гастроужин за общим столом \u2728\n{ru_date(when)} в 19:00\n"
                                        f"Бронь по ссылке в профиле, 3500 руб"},
                            {"id": "901", "timestamp": posted, "permalink": "https://www.instagram.com/p/AbD/"},
                            {"id": "902", "timestamp": posted, "caption": "Просто красивое фото бара"},
                        ]
                    },
                },
                "id": "17841400000000000",
            },
        )

    async def scenario():
        async with mock_client(handler) as client:
            return await sources.fetch_source(client, "msk", {"kind": "instagram", "target": "sova.bar", "label": ""})

    events = run(scenario())
    assert len(seen) == 1
    request = seen[0]
    assert request.url.host == "graph.facebook.com"
    assert request.url.path == "/v21.0/17841400000000000"
    assert request.url.params["fields"].startswith("business_discovery.username(sova.bar){")
    assert request.headers["authorization"] == "Bearer ig-token-1"
    assert "cookie" not in request.headers and "ig-token-1" not in str(request.url)
    assert request.headers["user-agent"].startswith("python-httpx") or "Connectica" in request.headers["user-agent"]
    assert len(events) == 1
    event = events[0]
    assert event["title"] == "Гастроужин за общим столом" and event["category"] == "gastro"
    assert event["event_url"] == "https://www.instagram.com/p/AbC/"
    assert event["organizer_name"] == "Бар «Сова»"
    assert event["organizer_contact"] == "https://www.instagram.com/sova.bar/"
    assert event["price_text"] == "3 500 руб."
    assert not EMOJI_RE.search(event["title"])


def test_platform_sources_are_skipped_without_keys():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(500)

    async def scenario(kind: str):
        async with mock_client(handler) as client:
            await sources.fetch_source(client, "msk", {"kind": kind, "target": "sova.bar", "label": ""})

    with pytest.raises(sources.SourceSkipped, match="VK_ACCESS_TOKEN"):
        run(scenario("vk_wall"))
    with pytest.raises(sources.SourceSkipped, match="IG_GRAPH_ACCESS_TOKEN"):
        run(scenario("instagram"))
    assert calls == []
    assert sources.source_requirement_missing("telegram") == ""


def test_no_session_cookie_scraping_is_implemented():
    """Instagram is read through the Graph API only; the legacy cookie setting is never used."""
    for path in (harvester.__file__, sources.__file__):
        text = open(path, encoding="utf-8").read()
        assert "IG_SESSION_COOKIE" not in text
        assert "curl_cffi" not in text and "impersonate" not in text


# ----------------------------------------------------------------------------
# Orchestrator
# ----------------------------------------------------------------------------

def _two_source_handler(when: datetime, extra: datetime, broken: bool = False):
    posted = (city_now("msk") - timedelta(hours=3)).astimezone(timezone.utc).isoformat()
    telegram = tg_page(
        "shum_club",
        [
            (11, f"Вечер инди-музыки<br/>{ru_date(when)} в {when:%H:%M}<br/>Билеты 1500 руб на входе", posted),
            (12, f"Квиз для своих<br/>{ru_date(extra)} в 19:30<br/>Регистрация команд открыта", posted),
            (13, "В субботу устраиваем вечеринку с диджеем, начало 23:00", posted),
        ],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "t.me":
            return httpx.Response(200, text=telegram)
        if broken:
            return httpx.Response(500)
        return httpx.Response(200, text=jsonld_page(when))

    return handler


def _harvest(handler, city: str = "msk", limit: int = 30):
    async def scenario():
        async with mock_client(handler) as client:
            return await harvest_city_events_with_report(city, limit=limit, client=client)

    return run(scenario())


def test_configured_sources_feed_rooms_and_merge_duplicates(fresh_db):
    when, extra = future(4), future(6)
    run(add_afisha_source("msk", "telegram", "shum_club", "Клуб «Шум»"))
    run(add_afisha_source("msk", "jsonld", "https://venue.example/afisha", "Клуб «Шум»"))
    run(add_afisha_source("spb", "telegram", "other_city", ""))
    result = _harvest(_two_source_handler(when, extra))

    assert result["used_fallback"] is False
    titles = sorted(ev["title"] for ev in result["events"])
    # "Вечер инди-музыки" came from both sources and became one room.
    assert titles == ["Вечер инди-музыки", "Импров-шоу", "Квиз для своих", "Устраиваем вечеринку с диджеем"]
    by_title = {ev["title"]: ev for ev in result["events"]}
    assert by_title["Вечер инди-музыки"]["source"] == "jsonld"  # structured markup wins
    assert by_title["Вечер инди-музыки"]["image_url"] == "https://venue.example/img/indie.jpg"
    assert by_title["Устраиваем вечеринку с диджеем"]["status"] == "review"
    assert result["stats"] == {"new": 4, "updated": 0, "duplicates": 0, "review": 1, "promoted": 0, "cancelled": 0}
    assert all(ev["source"] != DEMO_SOURCE for ev in run(list_events("msk", 50)))

    report = result["source_report"]
    assert [item["source"] for item in report] == ["kudago", "timepad", "jsonld", "telegram"]
    assert [item["status"] for item in report] == ["skipped", "skipped", "ok", "ok"]
    assert report[2]["count"] == 2 and report[3]["count"] == 3
    assert report[3]["target"] == "shum_club" and report[3]["label"] == "Клуб «Шум»"

    public = [ev["title"] for ev in run(list_public_events("msk"))]
    assert "Устраиваем вечеринку с диджеем" not in public and len(public) == 3
    # Soonest first; a date-only event counts from the start of its day.
    assert public == ["Импров-шоу", "Вечер инди-музыки", "Квиз для своих"]

    stored = {row["kind"]: row for row in run(list_afisha_sources("msk"))}
    assert stored["telegram"]["last_status"] == "ok" and stored["telegram"]["last_count"] == 3
    assert stored["jsonld"]["last_status"] == "ok" and stored["jsonld"]["last_run_at"]
    assert run(list_afisha_sources("spb"))[0]["last_status"] is None

    runs = run(list_harvest_runs("msk"))
    assert len(runs) == 1 and runs[0]["total_events"] == 4 and runs[0]["used_fallback"] is False
    assert [item["source"] for item in runs[0]["report"]] == ["kudago", "timepad", "jsonld", "telegram"]


def test_repeat_harvest_updates_rooms_without_duplicating(fresh_db):
    when, extra = future(4), future(6)
    run(add_afisha_source("msk", "telegram", "shum_club", "Клуб «Шум»"))
    first = _harvest(_two_source_handler(when, extra))
    # The same event appears later in a second source: no second room is opened.
    run(add_afisha_source("msk", "jsonld", "https://venue.example/afisha", "Клуб «Шум»"))
    second = _harvest(_two_source_handler(when, extra))
    assert first["stats"]["new"] == 3
    # The markup copy of "Вечер инди-музыки" is recognised as the room opened from Telegram.
    assert second["stats"] == {"new": 1, "updated": 2, "duplicates": 1, "review": 1, "promoted": 0, "cancelled": 0}
    slugs = [ev["slug"] for ev in run(list_events("msk", 50))]
    assert len(slugs) == len(set(slugs)) == 4
    assert sum(1 for ev in run(list_events("msk", 50)) if ev["title"] == "Вечер инди-музыки") == 1


def test_demo_rooms_give_way_to_real_ones_and_come_back(fresh_db):
    offline = run(harvest_city_events_with_report("msk", allow_network=False))
    assert offline["used_fallback"] is True and len(run(list_public_events("msk"))) == 8
    run(add_afisha_source("msk", "jsonld", "https://venue.example/afisha", "Клуб «Шум»"))
    result = _harvest(_two_source_handler(future(4), future(6)))
    assert result["used_fallback"] is False
    public = run(list_public_events("msk"))
    assert {ev["source"] for ev in public} == {"jsonld"} and len(public) == 2
    demo = [ev for ev in run(list_events("msk", 50)) if ev["source"] == DEMO_SOURCE]
    assert len(demo) == 8 and all(ev["status"] == "standby" for ev in demo)
    # The operator hides every real room: the demo selection returns on the next run.
    for event in public:
        run(set_event_status(event["slug"], "hidden"))
    again = run(harvest_city_events_with_report("msk", allow_network=False))
    assert again["used_fallback"] is True
    assert {ev["source"] for ev in run(list_public_events("msk"))} == {DEMO_SOURCE}


def test_a_failing_source_does_not_stop_the_others(fresh_db):
    run(add_afisha_source("msk", "telegram", "shum_club", ""))
    run(add_afisha_source("msk", "jsonld", "https://venue.example/afisha", ""))
    result = _harvest(_two_source_handler(future(4), future(6), broken=True))
    statuses = {item["source"]: item for item in result["source_report"]}
    assert statuses["jsonld"]["status"] == "failed" and "HTTP 500" in statuses["jsonld"]["detail"]
    assert statuses["telegram"]["status"] == "ok"
    assert result["used_fallback"] is False and len(result["events"]) == 3
    stored = {row["kind"]: row for row in run(list_afisha_sources("msk"))}
    assert stored["jsonld"]["last_status"] == "failed" and "HTTP 500" in stored["jsonld"]["last_detail"]


def test_events_outside_the_window_are_not_stored(fresh_db):
    far = future(40)
    run(add_afisha_source("msk", "jsonld", "https://venue.example/afisha", ""))
    result = _harvest(_two_source_handler(far, far))
    entry = next(item for item in result["source_report"] if item["source"] == "jsonld")
    assert entry["status"] == "ok" and entry["count"] == 0 and "вне окна" in entry["detail"]
    assert result["used_fallback"] is True


def test_disabled_and_keyless_sources_are_not_fetched(fresh_db):
    row = run(add_afisha_source("msk", "telegram", "shum_club", ""))
    run(add_afisha_source("msk", "instagram", "sova.bar", ""))
    from app.db import set_afisha_source_enabled

    run(set_afisha_source_enabled(row["id"], False))
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(500)

    result = _harvest(handler)
    assert calls == []
    assert [(item["source"], item["status"]) for item in result["source_report"]] == [
        ("kudago", "skipped"), ("timepad", "skipped"), ("instagram", "skipped"),
    ]
    assert "IG_GRAPH_ACCESS_TOKEN" in result["source_report"][2]["detail"]
    assert result["used_fallback"] is True


def test_offline_run_does_not_overwrite_source_run_records(fresh_db):
    run(add_afisha_source("msk", "telegram", "shum_club", ""))
    result = run(harvest_city_events_with_report("msk", allow_network=False))
    assert result["source_report"][-1]["status"] == "skipped"
    assert run(list_afisha_sources("msk"))[0]["last_status"] is None


def test_preview_stores_nothing(fresh_db):
    async def scenario():
        async with mock_client(_two_source_handler(future(4), future(6))) as client:
            return await preview_source("msk", "telegram", "https://t.me/s/shum_club", "Клуб", client=client)

    result = run(scenario())
    assert result["report"]["status"] == "ok" and result["report"]["count"] == 3
    assert [ev["status"] for ev in result["events"]].count("review") == 1
    assert all("_sort_key" not in ev for ev in result["events"])
    assert run(list_events("msk", 50)) == [] and run(list_afisha_sources("msk")) == []
    assert run(list_harvest_runs("msk")) == []
    with pytest.raises(ValueError):
        run(preview_source("msk", "telegram", "bad name"))


def test_merge_prefers_confident_structured_copies():
    day = future(3)
    text_copy = build_event(city="msk", source="telegram", external_id="tg1", title="Вечер джаза", starts_at=day,
                            price_text="800 руб.", status="review")
    api_copy = build_event(city="msk", source="timepad", external_id="55", title="ВЕЧЕР ДЖАЗА", starts_at=day)
    other = build_event(city="msk", source="rss", external_id="rs9", title="Другое событие", starts_at=day)
    merged = merge_duplicates([text_copy, other, api_copy])
    assert [ev["source"] for ev in merged] in (["timepad", "rss"], ["rss", "timepad"])
    kept = next(ev for ev in merged if ev["source"] == "timepad")
    assert kept["price_text"] == "800 руб."  # borrowed from the duplicate


# ----------------------------------------------------------------------------
# Manual entry and CSV import
# ----------------------------------------------------------------------------

def test_manual_event_is_validated():
    day = future(5)
    event = build_manual_event(
        "msk",
        {"title": "Открытие выставки", "date": day.strftime("%Y-%m-%d"), "time": "19:30", "venue": "Галерея",
         "price_text": "Вход свободный", "event_url": "https://gallery.example/open", "category": "art"},
    )
    assert event["source"] == "manual" and event["category"] == "art"
    assert event["starts_at_ts"] == int(day.replace(hour=19, minute=30).timestamp())
    assert event["event_url"] == "https://gallery.example/open"
    dotted = build_manual_event("msk", {"title": "Квиз в баре", "date": day.strftime("%d.%m.%Y"), "time": ""})
    assert ":" not in dotted["starts_at_text"] and dotted["category"] == "boardgames"
    for bad in (
        {"title": "", "date": day.strftime("%Y-%m-%d")},
        {"title": "Концерт", "date": "скоро"},
        {"title": "Концерт", "date": "2020-01-01"},
        {"title": "Концерт", "date": day.strftime("%Y-%m-%d"), "time": "25:00"},
        {"title": "Концерт", "date": day.strftime("%Y-%m-%d"), "category": "opera"},
        {"title": "Концерт", "date": day.strftime("%Y-%m-%d"), "event_url": "javascript:alert(1)"},
    ):
        with pytest.raises(ValueError):
            build_manual_event("msk", bad)


def test_manual_event_opens_a_room_and_hides_demo(fresh_db):
    run(harvest_city_events_with_report("ekb", allow_network=False))
    day = future(2)
    row = run(add_manual_event("ekb", {"title": "Забег по набережной", "date": day.strftime("%Y-%m-%d"), "time": "10:00"}))
    assert row["source"] == "manual" and row["status"] == "active" and row["category"] == "sport"
    assert [ev["slug"] for ev in run(list_public_events("ekb"))] == [row["slug"]]
    # Entering the same event again does not open a second room.
    again = run(add_manual_event("ekb", {"title": "забег по набережной!", "date": day.strftime("%d.%m.%Y"), "time": "11:00"}))
    assert again["slug"] == row["slug"]
    assert len([ev for ev in run(list_events("ekb", 50)) if ev["source"] == "manual"]) == 1


def test_csv_import_reports_bad_rows(fresh_db):
    day = future(3)
    table = (
        "\ufeffНазвание;Дата;Время;Место;Цена;Ссылка\n"
        f"Джазовый вечер;{day:%d.%m.%Y};20:00;Бар «Нота»;800 руб.;https://nota.example/jazz\n"
        f"Без даты;;19:00;Клуб;;\n"
        f"Мафия для новичков;{day:%Y-%m-%d};;Антикафе;300 руб.;\n"
        "\n"
        f"Старое событие;01.01.2020;10:00;Парк;;\n"
    )
    events, errors = parse_events_csv("kzn", table)
    assert [ev["title"] for ev in events] == ["Джазовый вечер", "Мафия для новичков"]
    assert [err["row"] for err in errors] == [3, 6]  # numbers of the lines as the operator sees them
    result = run(import_events_csv("kzn", table))
    assert len(result["events"]) == 2 and result["stats"]["new"] == 2
    assert {ev["title"] for ev in run(list_public_events("kzn"))} == {"Джазовый вечер", "Мафия для новичков"}
    assert parse_events_csv("kzn", "") == ([], [{"row": 0, "error": "Таблица пуста"}])
    assert parse_events_csv("kzn", "a,b\n1,2")[1][0]["row"] == 1
    comma = parse_events_csv("kzn", f"title,date\n\"Концерт, большой\",{day:%Y-%m-%d}\n")
    assert comma[0][0]["title"] == "Концерт, большой" and comma[1] == []


def test_review_room_stays_private_until_approved(fresh_db):
    run(add_afisha_source("msk", "telegram", "shum_club", ""))
    result = _harvest(_two_source_handler(future(4), future(6)))
    review = next(ev for ev in result["events"] if ev["status"] == "review")
    assert review["slug"] not in [ev["slug"] for ev in run(list_public_events("msk"))]
    run(set_event_status(review["slug"], "active"))
    assert review["slug"] in [ev["slug"] for ev in run(list_public_events("msk"))]
    # A later harvest keeps the operator's decision.
    _harvest(_two_source_handler(future(4), future(6)))
    assert run(get_event_by_slug(review["slug"]))["status"] == "active"
    with pytest.raises(ValueError):
        run(set_event_status(review["slug"], "published"))


def test_harvest_cities_setting(monkeypatch):
    monkeypatch.setattr(settings, "HARVEST_CITIES", " spb, EKB ,nyc,")
    assert harvester.harvest_cities() == ["spb", "ekb"]
    monkeypatch.setattr(settings, "HARVEST_CITIES", "")
    assert harvester.harvest_cities() == ["msk"]
    assert re.fullmatch(r"\d+", str(harvester.HARVEST_WINDOW_DAYS))
