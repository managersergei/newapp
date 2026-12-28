"""Regression tests for the defects found by the independent code review.

Each test reproduces one reported failure: hostile source content, wrong
merging of events, stale data after a repeat sighting, counter inflation and
the smaller parser mistakes.
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timedelta

import httpx
import pytest

from app import db as db_module
from app.collectors import sources
from app.collectors.afisha_harvester import (
    DEMO_SOURCE,
    add_manual_event_with_outcome,
    harvest_city_events_with_report,
    merge_duplicates,
    parse_events_csv,
    preview_source,
    store_events,
)
from app.collectors.eventkit import build_event, detect_category, same_occasion
from app.collectors.textparse import extract_event_from_text
from app.config import settings
from app.db import (
    add_afisha_source,
    get_event_by_slug,
    is_event_public,
    list_events,
    list_events_filtered,
    list_public_events,
    set_event_status,
    upsert_event,
    upsert_organizer_partner,
)
from app.funnels import creative_studio
from app.main import counted_joins, join_limiter
from tests.conftest import as_new_visitor, run
from tests.test_sources import MSK, _harvest, future, mock_client, parse


def _storable(event: dict) -> dict:
    return {key: value for key, value in event.items() if not key.startswith("_")}


def _room(title: str, starts_at: datetime, source: str = "telegram", status: str = "active", **extra) -> dict:
    extra.setdefault("external_id", f"{source}-{title}-{starts_at:%H%M}-{extra.get('venue', '')}")
    # Connectors give every item a short id of its own (a post number, a hash of the UID).
    extra.setdefault("slug_suffix", hashlib.sha1(extra["external_id"].encode("utf-8")).hexdigest()[:8])
    return build_event(city="msk", source=source, title=title, starts_at=starts_at, status=status, **extra)


def _ics(*events: str) -> str:
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + "".join(events) + "END:VCALENDAR\r\n"


def _vevent(uid: str, summary: str, start_line: str, extra: str = "") -> str:
    return f"BEGIN:VEVENT\r\nUID:{uid}\r\nSUMMARY:{summary}\r\n{start_line}\r\n{extra}END:VEVENT\r\n"


def _jsonld(*nodes: dict, charset: str = "") -> str:
    meta = f'<meta charset="{charset}">' if charset else ""
    blocks = "".join(
        f'<script type="application/ld+json">{json.dumps(node, ensure_ascii=False)}</script>' for node in nodes
    )
    return f"<html><head>{meta}{blocks}</head><body></body></html>"


# ----------------------------------------------------------------------------
# Hostile content cannot stall or crash a harvest
# ----------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Большой концерт " + "-" * 400 + " вход свободный завтра в 19:00",
        "Концерт!слово" * 300 + " завтра в 19:00",
        "до " * 7000 + "концерт завтра в 19:00",
        "открыт" * 8000 + " микрофон завтра в 19:00",
        "ближайш" * 6000 + " концерт завтра в 19:00",
    ],
)
def test_hostile_text_cannot_stall_the_parser(text):
    started = time.perf_counter()
    parse(text)
    assert time.perf_counter() - started < 2.0


def test_hostile_markup_is_scanned_in_linear_time():
    started = time.perf_counter()
    assert sources.extract_jsonld_events("<script " * 200_000, "https://venue.example/", "msk") == []
    assert sources.extract_jsonld_events("<script type='application/ld+json'>" * 50_000, "https://v.example/", "msk") == []
    assert isinstance(sources.html_to_text("<" * 300_000), str)
    detect_category("открыт" * 50_000, ["бег" * 50_000])
    deep = "[" * 100_000 + "]" * 100_000
    assert sources.extract_jsonld_events(f'<script type="application/ld+json">{deep}</script>', "https://v.example/", "msk") == []
    assert time.perf_counter() - started < 3.0


def test_parser_small_fixes():
    assert parse("Концерт в баре 3 января в 7 часов вечера").starts_at.hour == 19
    assert parse("Лекция в музее 3 января в 3 часа дня").starts_at.hour == 15
    assert parse("Забег в парке 3 января в 7 часов утра").starts_at.hour == 7
    posted = datetime(2027, 12, 20, 12, 0, tzinfo=MSK)
    leap = extract_event_from_text("Концерт 29 февраля в 19:00, бар «Нота»", "msk", posted_at=posted, now=posted)
    assert leap.starts_at == datetime(2028, 2, 29, 19, 0, tzinfo=MSK)
    # Letters that only look Cyrillic slip through case-insensitive patterns: no crash, no event.
    for text in ("Концерт 5 \u1c81екабря в 19:00", "Концерт в \u1c83реду в 19:00, билеты в баре"):
        result = parse(text)
        assert result is None or result.title


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("В Москве пройдет фестиваль света 3 января в 19:00, парк Горького", "В Москве пройдет фестиваль света"),
        ("На Покровке откроется выставка 5 января в 18:00", "На Покровке откроется выставка"),
        ("В субботу в 19:00 концерт группы «Заря» в клубе «Шум»", "Концерт группы «Заря» в клубе «Шум»"),
        ("5 января в 19:00 \u2014 концерт в баре «Нота»", "Концерт в баре «Нота»"),
        ("С 5 по 7 января фестиваль льда в парке, вход свободный", "Фестиваль льда в парке, вход свободный"),
        ("Завтра в 8 вечера квиз в пабе «Лис»", "Квиз в пабе «Лис»"),
    ],
)
def test_title_keeps_its_first_word_unless_it_introduces_a_date(text, title):
    # Found on a live news feed: "В Якутии ..." was published as "Якутии ...".
    assert parse(text).title == title


def test_calendar_subscription_links_are_not_subject_to_crawler_rules():
    when = future(2)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /calendar\n")
        if request.url.path.endswith(".ics"):
            return httpx.Response(200, text=_ics(_vevent("a", "Вечер настольных игр", f"DTSTART:{when:%Y%m%dT%H%M%S}")))
        return httpx.Response(200, text="<html></html>")

    async def scenario():
        async with mock_client(handler) as client:
            feed = await sources.fetch_source(
                client, "msk", {"kind": "ics", "target": "https://cal.example/calendar/ical/x/basic.ics", "label": ""}
            )
            with pytest.raises(sources.SourceError):
                await sources.fetch_source(
                    client, "msk", {"kind": "jsonld", "target": "https://cal.example/calendar/page", "label": ""}
                )
            return feed

    assert [ev["title"] for ev in run(scenario())] == ["Вечер настольных игр"]


def test_one_broken_source_never_aborts_the_harvest(fresh_db, monkeypatch):
    when = future(3)
    calendar = _ics(
        _vevent("ok-1", "Утренняя пробежка", f"DTSTART:{when:%Y%m%dT%H%M%S}"),
        _vevent("far", "Конец времён", "DTSTART:99991231T235959Z"),
        _vevent("dir", "Странная зона", f"DTSTART;TZID=Europe:{when:%Y%m%dT%H%M%S}"),
        _vevent("long", "Длинная зона", f"DTSTART;TZID={'Z' * 300}:{when:%Y%m%dT%H%M%S}"),
        _vevent("outlook", "Вечер из Outlook", f'DTSTART;TZID="(UTC+03:00) Moscow, St. Petersburg":{when:%Y%m%dT}193000'),
    )
    page = _jsonld(
        {"@type": "Event", "name": "Древний концерт", "startDate": "0001-01-01", "location": "Клуб"},
        {"@type": "Event", "name": "Далёкий концерт", "startDate": "9999-12-31T23:59:59-12:00", "location": "Клуб"},
        {"@type": "Event", "name": "Дорогой концерт", "startDate": when.isoformat(), "location": "Клуб «Шум»",
         "offers": {"@type": "Offer", "price": "1e999", "priceCurrency": "RUB"}},
    )
    feed = '<?xml version="1.0" encoding="x-none"?><rss><channel><item><title>Квиз завтра в 19:00</title></item></channel></rss>'

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return {
            "club.example": httpx.Response(200, text=calendar),
            "bad.example": httpx.Response(200, text=page),
            "feed.example": httpx.Response(200, text=feed),
            "null.example": httpx.Response(200, text="<html></html>"),
        }[request.url.host]

    async def boom(*args, **kwargs):
        raise RuntimeError("unexpected")

    monkeypatch.setitem(sources.FETCHERS, "telegram", boom)
    run(add_afisha_source("msk", "ics", "https://club.example/cal.ics", "Беговой клуб"))
    run(add_afisha_source("msk", "jsonld", "https://bad.example/afisha", ""))
    run(add_afisha_source("msk", "rss", "https://feed.example/rss.xml", "Бар"))
    run(add_afisha_source("msk", "telegram", "crashy_channel", ""))

    result = _harvest(handler)
    by_kind = {item["source"]: item for item in result["source_report"] if item.get("source_id")}
    assert by_kind["telegram"]["status"] == "failed" and "RuntimeError" in by_kind["telegram"]["detail"]
    assert by_kind["ics"]["status"] == "ok" and by_kind["jsonld"]["status"] == "ok"
    titles = {ev["title"] for ev in run(list_public_events("msk"))}
    assert {"Утренняя пробежка", "Вечер из Outlook", "Дорогой концерт", "Странная зона", "Длинная зона"} <= titles
    assert not {"Конец времён", "Древний концерт", "Далёкий концерт"} & titles
    outlook = next(ev for ev in run(list_public_events("msk")) if ev["title"] == "Вечер из Outlook")
    assert outlook["starts_at_text"].endswith("19:30")  # the display-name zone falls back to the city offset
    pricey = next(ev for ev in run(list_public_events("msk")) if ev["title"] == "Дорогой концерт")
    assert pricey["price_text"] == "Цена уточняется"


def test_catalogue_answers_of_any_shape_are_tolerated(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "TIMEPAD_API_TOKEN", "token")
    for body in ("null", "[]", '{"values": [1]}', '{"values": null}'):
        def handler(request: httpx.Request, body=body) -> httpx.Response:
            return httpx.Response(200, text=body, headers={"content-type": "application/json"})

        result = _harvest(handler)
        timepad = next(item for item in result["source_report"] if item["source"] == "timepad")
        assert timepad["status"] in ("ok", "failed") and result["used_fallback"] is True


# ----------------------------------------------------------------------------
# Fetching guards
# ----------------------------------------------------------------------------

@pytest.mark.parametrize(
    "url",
    [
        "http://100.100.100.200/latest/meta-data/",
        "http://100.64.0.1/",
        "http://[fec0::1]/",
        "http://localhost./x",
        "http://app.internal./x",
        "http://venue.example:abc/feed",
    ],
)
def test_more_internal_addresses_are_refused(url):
    with pytest.raises(sources.UrlNotAllowed):
        run(sources.assert_public_url(url))


def test_resolved_and_unresolvable_names(monkeypatch):
    async def cgnat(host: str) -> list[str]:
        return ["100.64.1.1"]

    monkeypatch.setattr(sources, "_resolve_host", cgnat)
    with pytest.raises(sources.UrlNotAllowed):
        run(sources.assert_public_url("https://venue.example/afisha"))

    async def no_resolver(host: str) -> list[str]:
        raise OSError("no resolver here")

    monkeypatch.setattr(sources, "_resolve_host", no_resolver)
    monkeypatch.setattr(sources, "_proxy_in_use", lambda: True)
    run(sources.assert_public_url("https://venue.example/afisha"))  # the proxy resolves ordinary names
    with pytest.raises(sources.UrlNotAllowed):
        run(sources.assert_public_url("http://intranet/afisha"))
    monkeypatch.setattr(sources, "_proxy_in_use", lambda: False)
    with pytest.raises(sources.UrlNotAllowed):
        run(sources.assert_public_url("https://venue.example/afisha"))
    with pytest.raises(ValueError):
        sources.normalize_source_target("rss", "http://venue.example:abc/feed")


def test_robots_txt_is_read_only_up_to_the_cap():
    produced = {"bytes": 0}

    class Endless(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(4000):  # 40 MB if anyone read it all
                produced["bytes"] += 10_000
                yield b"#" * 9_999 + b"\n"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, stream=Endless())
        return httpx.Response(200, text="<html>ok</html>")

    async def scenario():
        async with mock_client(handler) as client:
            return await sources.fetch_page(client, "https://big.example/page")

    text, _ = run(scenario())
    assert "ok" in text
    assert produced["bytes"] <= sources.ROBOTS_MAX_BYTES + 50_000


def test_windows_1251_sources_are_decoded():
    when = future(2)
    feed = (
        '<?xml version="1.0" encoding="windows-1251"?><rss version="2.0"><channel><item>'
        f"<title>Концерт группы «Заря» {when.day:02d}.{when.month:02d} в 20:00, клуб «Шум»</title>"
        "<link>https://old.example/news/1</link></item></channel></rss>"
    )
    page = _jsonld(
        {"@type": "MusicEvent", "name": "Вечер романсов", "startDate": when.isoformat(), "location": "Дом культуры"},
        charset="windows-1251",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/rss.xml":
            return httpx.Response(200, content=feed.encode("cp1251"), headers={"content-type": "application/rss+xml"})
        if request.url.path == "/declared.xml":
            return httpx.Response(
                200, content=feed.encode("cp1251"), headers={"content-type": "text/xml; charset=windows-1251"}
            )
        return httpx.Response(200, content=page.encode("cp1251"), headers={"content-type": "text/html"})

    async def scenario():
        async with mock_client(handler) as client:
            plain = await sources.fetch_source(client, "msk", {"kind": "rss", "target": "https://old.example/rss.xml", "label": ""})
            declared = await sources.fetch_source(client, "msk", {"kind": "rss", "target": "https://old.example/declared.xml", "label": ""})
            html = await sources.fetch_source(client, "msk", {"kind": "jsonld", "target": "https://old.example/afisha", "label": ""})
            return plain, declared, html

    plain, declared, html = run(scenario())
    assert [ev["title"] for ev in plain] == ["Концерт группы «Заря»"] == [ev["title"] for ev in declared]
    assert [ev["title"] for ev in html] == ["Вечер романсов"] and html[0]["venue"] == "Дом культуры"
    assert sources.decode_body("привет".encode("utf-16")) == "привет"
    assert sources.decode_body("привет".encode("cp1251"), "zlib") == "привет"  # not a text encoding: ignored


def test_venue_from_markup_does_not_repeat_itself():
    # Shape seen on a live listing: the street line already holds the city, and the city is repeated.
    node = {"@type": "Event", "name": "Вечер знакомств", "startDate": future(2).isoformat(),
            "location": {"@type": "Place", "name": "Bar bOx",
                         "address": {"@type": "PostalAddress", "streetAddress": "Oranienburger Str. 65, 10117 Berlin, Germany",
                                     "addressLocality": "Berlin", "addressRegion": "BE"}}}
    assert sources.extract_jsonld_events(_jsonld(node), "https://v.example/", "msk")[0]["venue"] == (
        "Bar bOx, Oranienburger Str. 65, 10117 Berlin, Germany"
    )
    plain = {**node, "location": {"@type": "Place", "name": "Клуб «Шум»", "address": "Клуб «Шум», Лесная, 5, Москва"}}
    assert sources.extract_jsonld_events(_jsonld(plain), "https://v.example/", "msk")[0]["venue"] == "Клуб «Шум», Лесная, 5, Москва"
    nameless = {**node, "location": {"@type": "Place", "address": {"streetAddress": "Арбат, 1", "addressLocality": "Москва"}}}
    assert sources.extract_jsonld_events(_jsonld(nameless), "https://v.example/", "msk")[0]["venue"] == "Арбат, 1, Москва"


def test_atom_entry_uses_its_own_page_link():
    feed = (
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Лекция завтра в 19:00</title>'
        '<link rel="self" href="https://v.example/feed.atom"/>'
        '<link rel="alternate" href="https://v.example/lectures/7"/><id>7</id></entry></feed>'
    )
    assert sources.parse_feed(feed)[0]["url"] == "https://v.example/lectures/7"


# ----------------------------------------------------------------------------
# One occasion, one room; two occasions, two rooms
# ----------------------------------------------------------------------------

def test_same_title_in_two_venues_stays_two_rooms(fresh_db):
    day = future(2, hour=19)
    owl = _room("Открытый микрофон", day, venue="Бар «Сова», Покровка, 17")
    garage = _room("Открытый микрофон", day.replace(hour=21, minute=30), venue="Клуб «Гараж», Лесная, 5")
    same_from_ics = _room("Открытый микрофон", day, source="ics", venue="Сова, ул. Покровка, 17")
    assert owl["fingerprint"] == garage["fingerprint"] and not same_occasion(owl, garage)
    assert same_occasion(owl, same_from_ics)
    merged = merge_duplicates([owl, garage, same_from_ics])
    assert sorted(ev["venue"] for ev in merged) == ["Клуб «Гараж», Лесная, 5", "Сова, ул. Покровка, 17"]
    stored, stats = run(store_events([owl, garage]))
    assert stats["new"] == 2 and len(run(list_public_events("msk"))) == 2
    # Later the calendar of the first bar reports the same evening: no third room.
    _, stats = run(store_events([same_from_ics]))
    assert stats["duplicates"] == 1 and len(run(list_public_events("msk"))) == 2
    # Titles without Cyrillic or Latin letters must not collapse into one key.
    first, second = _room("音楽の夜", day, venue="A"), _room("映画の夜", day, venue="A")
    assert first["fingerprint"] != second["fingerprint"]


def test_operator_entry_and_twins_from_sources(fresh_db):
    day = future(3)
    fields = {"title": "Вечер джаза", "date": f"{day:%Y-%m-%d}", "time": "20:00", "venue": "Бар «Нота», Арбат, 1"}

    # 1. The harvested copy was hidden: the operator's entry opens its own public room.
    hidden = run(upsert_event(_storable(_room("Вечер джаза", day, venue="Бар «Нота»"))))
    run(set_event_status(hidden["slug"], "hidden"))
    row, outcome = run(add_manual_event_with_outcome("msk", fields))
    assert outcome == "created" and row["source"] == "manual" and is_event_public(row)
    assert [ev["slug"] for ev in run(list_public_events("msk"))] == [row["slug"]]
    assert run(get_event_by_slug(hidden["slug"]))["status"] == "hidden"

    # 2. The same entry again: the room exists already, nothing is duplicated.
    again, outcome = run(add_manual_event_with_outcome("msk", fields))
    assert outcome == "updated" and again["slug"] == row["slug"]

    # 3. An active room collected from a source: the operator is told it exists.
    quiz_day = future(4)
    harvested = run(upsert_event(_storable(_room("Большой квиз", quiz_day, source="ics", venue="Паб «Лис»"))))
    found, outcome = run(
        add_manual_event_with_outcome(
            "msk", {"title": "Большой квиз", "date": f"{quiz_day:%Y-%m-%d}", "time": "20:00", "venue": "Паб «Лис»"}
        )
    )
    assert outcome == "exists" and found["slug"] == harvested["slug"]
    assert len([ev for ev in run(list_public_events("msk")) if ev["title"] == "Большой квиз"]) == 1


def test_confident_copy_publishes_a_twin_waiting_for_review(fresh_db):
    day = future(5)
    waiting = run(upsert_event(_storable(_room("Ночь музеев", day, status="review", venue="Музей «Гараж»"))))
    structured = _room("Ночь музеев", day, source="jsonld", venue="Музей «Гараж», Крымский Вал, 9", price_text="700 руб.")
    stored, stats = run(store_events([structured]))
    assert stats["promoted"] == 1 and stats["duplicates"] == 1 and stats["new"] == 0
    row = run(get_event_by_slug(waiting["slug"]))
    assert row["status"] == "active" and row["price_text"] == "700 руб." and "Крымский" in row["venue"]
    assert stored[0]["slug"] == waiting["slug"] and len(run(list_events("msk", 50))) == 1
    # A twin the operator hid is left alone.
    run(set_event_status(waiting["slug"], "hidden"))
    _, stats = run(store_events([structured]))
    assert stats["promoted"] == 0 and run(get_event_by_slug(waiting["slug"]))["status"] == "hidden"


def test_cancelled_event_closes_its_room(fresh_db):
    when = future(3)
    state = {"cancelled": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        extra = "STATUS:CANCELLED\r\n" if state["cancelled"] else ""
        return httpx.Response(200, text=_ics(_vevent("meet-1", "Встреча книжного клуба", f"DTSTART:{when:%Y%m%dT%H%M%S}", extra)))

    run(add_afisha_source("msk", "ics", "https://club.example/cal.ics", "Книжный клуб"))
    first = _harvest(handler)
    assert [ev["title"] for ev in run(list_public_events("msk"))] == ["Встреча книжного клуба"]
    slug = first["events"][0]["slug"]
    state["cancelled"] = True
    second = _harvest(handler)
    assert second["stats"]["cancelled"] == 1 and second["used_fallback"] is True
    assert run(get_event_by_slug(slug))["status"] == "hidden"
    entry = next(item for item in second["source_report"] if item.get("source_id"))
    assert entry["count"] == 0 and "отменено" in entry["detail"]


# ----------------------------------------------------------------------------
# Repeat sightings and the operator list
# ----------------------------------------------------------------------------

def test_repeat_sighting_refreshes_what_changed_and_keeps_what_is_unknown(fresh_db):
    old_day = future(5, hour=0)
    event = _room("Фестиваль уличной еды", old_day, source="ics", has_time=False, venue="Парк", price_text="500 руб.",
                  image_url="https://cdn.example/a.jpg", event_url="https://v.example/old", external_id="fest")
    stored = run(upsert_event(_storable(event)))
    assert stored["ends_at_ts"] == int(old_day.replace(hour=23, minute=59).timestamp())

    # The event moved a week later and got a time; this version knows no venue, price or image.
    new_day = future(12, hour=19)
    moved = _room("Фестиваль уличной еды", new_day, source="ics", event_url="https://v.example/new",
                  category="gastro", external_id="fest")
    assert moved["slug"] == stored["slug"]
    row = run(upsert_event(_storable(moved)))
    assert row["starts_at_ts"] == int(new_day.timestamp()) and row["ends_at_ts"] is None
    assert row["fingerprint"] == moved["fingerprint"] != stored["fingerprint"]
    assert is_event_public(row, now_ts=int(future(6).timestamp()))  # was "over" a week early before the fix
    assert (row["venue"], row["price_text"], row["image_url"]) == ("Парк", "500 руб.", "https://cdn.example/a.jpg")
    assert row["event_url"] == "https://v.example/new" and row["category"] == "gastro"

    # A caller that passes only a few fields leaves the rest alone.
    partial = run(upsert_event({"slug": row["slug"], "title": "Фестиваль уличной еды", "poster_path": "/tmp/p.png"}))
    for key in ("venue", "starts_at_text", "price_text", "category", "event_url", "starts_at_ts"):
        assert partial[key] == row[key]
    assert partial["poster_path"] == "/tmp/p.png"
    # The counter starts from zero when a caller does not pass it.
    assert run(upsert_event({"slug": "msk-no-counter", "title": "Без счётчика"}))["solo_match_count"] == 0


def test_date_only_end_covers_the_whole_last_day(fresh_db):
    start = future(2, hour=0)
    last_day = start + timedelta(days=2)
    page = _jsonld(
        {"@type": "Festival", "name": "Фестиваль света", "startDate": f"{start:%Y-%m-%d}",
         "endDate": f"{last_day:%Y-%m-%d}", "location": "Парк"},
        {"@type": "Event", "name": "Однодневная ярмарка", "startDate": f"{start:%Y-%m-%d}",
         "endDate": f"{start:%Y-%m-%d}", "location": "Площадь"},
        {"@type": "Event", "name": "Концерт с датой конца", "startDate": start.replace(hour=19).isoformat(),
         "endDate": f"{start:%Y-%m-%d}", "location": "Клуб"},
    )
    events = {ev["title"]: ev for ev in sources.extract_jsonld_events(page, "https://v.example/", "msk")}
    assert events["Фестиваль света"]["ends_at_ts"] == int(last_day.replace(hour=23, minute=59).timestamp())
    assert events["Однодневная ярмарка"]["ends_at_ts"] == int(start.replace(hour=23, minute=59).timestamp())
    concert = events["Концерт с датой конца"]
    assert concert["ends_at_ts"] > concert["starts_at_ts"]
    noon_of_last_day = int(last_day.replace(hour=12).timestamp())
    assert is_event_public({**events["Фестиваль света"], "status": "active"}, now_ts=noon_of_last_day)


def test_operator_list_shows_upcoming_rooms_first(fresh_db):
    for index in range(130):
        run(upsert_event(_storable(_room(f"Прошедший вечер {index}", future(-2 - index), external_id=f"p{index}"))))
    upcoming = [
        run(upsert_event(_storable(_room(f"Будущий вечер {index}", future(1 + index), external_id=f"u{index}"))))
        for index in range(5)
    ]
    listed = run(list_events_filtered("msk", limit=100))
    assert [ev["slug"] for ev in listed[:5]] == [ev["slug"] for ev in upcoming]
    past = listed[5:]
    assert past and all(not is_event_public(ev) for ev in past)
    assert [ev["starts_at_ts"] for ev in past] == sorted((ev["starts_at_ts"] for ev in past), reverse=True)
    page_two = run(list_events_filtered("msk", limit=100, offset=100))
    assert len(page_two) == 35 and not {ev["slug"] for ev in page_two} & {ev["slug"] for ev in listed}


def test_demo_rooms_respect_the_operator_and_stay_apart_from_real_ones(fresh_db):
    first = run(harvest_city_events_with_report("msk", allow_network=False))
    demo = first["events"][0]
    assert demo["source"] == DEMO_SOURCE
    run(set_event_status(demo["slug"], "hidden"))
    run(harvest_city_events_with_report("msk", allow_network=False))
    assert run(get_event_by_slug(demo["slug"]))["status"] == "hidden"  # was re-published before the fix
    assert len(run(list_public_events("msk"))) == 7

    # An operator's event with the name and day of a demo format is a real room of its own.
    other = first["events"][1]
    day = datetime.fromtimestamp(other["starts_at_ts"], tz=MSK)
    row, outcome = run(add_manual_event_with_outcome("msk", {"title": other["title"], "date": f"{day:%Y-%m-%d}", "time": f"{day:%H:%M}"}))
    assert outcome == "created" and row["source"] == "manual" and row["slug"] != other["slug"]
    assert row["solo_match_count"] == 0
    assert run(get_event_by_slug(other["slug"]))["status"] == "standby"
    hidden_filter = run(list_events_filtered("msk", status="hidden"))
    assert {ev["status"] for ev in hidden_filter} == {"hidden", "standby"}


def test_partner_id_is_stable_across_updates(fresh_db):
    org = {"city": "msk", "organizer_name": "Клуб «Шум»", "partner_link": "https://x.example/e/1", "b2b_pitch": "текст"}
    first = run(upsert_organizer_partner(org))
    assert first > 0 and run(upsert_organizer_partner({**org, "b2b_pitch": "новый текст"})) == first


def test_csv_that_cannot_be_read_is_reported_not_raised(fresh_db):
    events, errors = parse_events_csv("msk", 'title;date\n"Концерт;2027-01-05\n' + "x" * 140_000)
    assert events == [] and len(errors) == 1 and "не удалось прочитать" in errors[0]["error"]


def test_preview_asks_only_the_previewed_source(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "TIMEPAD_API_TOKEN", "token")
    when = future(2)
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=_ics(_vevent("a", "Вечер настольных игр", f"DTSTART:{when:%Y%m%dT%H%M%S}")))

    async def scenario():
        async with mock_client(handler) as client:
            return await preview_source("msk", "ics", "https://club.example/cal.ics", "Клуб", client=client)

    result = run(scenario())
    assert set(hosts) == {"club.example"}
    assert result["report"]["count"] == 1 and [ev["title"] for ev in result["events"]] == ["Вечер настольных игр"]
    assert run(list_events("msk", 10)) == []
    with pytest.raises(ValueError):
        run(preview_source("msk", "carrier-pigeon", "x"))


# ----------------------------------------------------------------------------
# Public pages and the counter
# ----------------------------------------------------------------------------

def _public_room(title: str = "Живой концерт в клубе", days: int = 2) -> dict:
    return run(upsert_event(_storable(_room(title, future(days), source="manual", venue="Клуб"))))


def test_long_traffic_label_does_not_break_the_room_page(client):
    room = _public_room("Вечер настольных игр в антикафе на Покровке для новичков")
    assert len(room["slug"]) >= 38
    for utm in ("instagram-stories-promo", "x" * 24, "tg-channel"):
        response = client.get(f"/e/{room['slug']}", params={"utm": utm})
        assert response.status_code == 200 and "t.me/ConnecticaBot" in response.text


def test_counter_cannot_be_inflated_from_one_address(client, monkeypatch):
    room = _public_room()
    monkeypatch.setattr(settings, "JOIN_COUNTED_PER_ADDRESS", 3)
    counted_joins.reset()
    answers = []
    for _ in range(8):
        as_new_visitor(client)
        answers.append(client.post(f"/e/{room['slug']}/join", json={"gender": "f", "goal": "pair"}))
    assert all(answer.status_code == 200 and answer.json()["redirect_url"] for answer in answers)
    assert [answer.json()["counted"] for answer in answers] == [True] * 3 + [False] * 5
    assert run(get_event_by_slug(room["slug"]))["solo_match_count"] == 3

    # Without a cookie the visitor is the address, whatever browser name it sends.
    other = _public_room("Вечер джаза в баре", days=3)
    monkeypatch.setattr(settings, "JOIN_COUNTED_PER_ADDRESS", 0)
    flags = []
    for agent in ("Browser/1", "Browser/2", "Browser/3"):
        client.cookies.clear()
        flags.append(
            client.post(f"/e/{other['slug']}/join", json={"gender": "m", "goal": "group"}, headers={"User-Agent": agent}).json()["counted"]
        )
    assert flags == [True, False, False]


def test_forwarded_address_is_the_one_our_proxy_appended(client, monkeypatch):
    room = _public_room()
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    monkeypatch.setattr(settings, "JOIN_RATE_LIMIT_PER_MINUTE", 3)
    join_limiter.reset()
    codes = []
    for index in range(8):
        as_new_visitor(client)
        headers = {"X-Forwarded-For": f"198.51.100.{index}, 203.0.113.9"}  # the first value is the client's own claim
        codes.append(client.post(f"/e/{room['slug']}/join", json={"gender": "f", "goal": "pair"}, headers=headers).status_code)
    assert codes == [200] * 3 + [429] * 5


def test_public_inputs_are_bounded(client, monkeypatch):
    room = _public_room()
    url = f"/e/{room['slug']}/join"
    json_headers = {"Content-Type": "application/json"}
    assert client.post(url, content="[" * 100_000 + "]" * 100_000, headers=json_headers).status_code in (413, 422)
    assert client.post(url, content="[" * 3000 + "]" * 3000, headers=json_headers).status_code == 422
    assert client.post(url, content=json.dumps({"gender": "f", "goal": "pair", "pad": "x" * 9000}), headers=json_headers).status_code == 413
    assert client.post(url, data={"gender": "f", "goal": "pair"}, follow_redirects=False).status_code == 303

    monkeypatch.setattr(db_module, "MAX_UTM_LABELS_PER_DAY", 5)
    for index in range(12):
        assert client.get(f"/e/{room['slug']}", params={"utm": f"label-{index}"}).status_code == 200
    labels = {item["utm_source"] for item in client.get("/api/funnel").json()["by_source"]}
    assert "other" in labels and len(labels) <= 7


def test_room_preview_follows_the_room(client):
    room = _public_room("Первое название вечера")
    first = client.get(f"/e/{room['slug']}/og.png")
    assert first.status_code == 200
    run(upsert_event({**room, "title": "Совсем другое название"}))
    second = client.get(f"/e/{room['slug']}/og.png")
    assert second.status_code == 200 and second.content != first.content
    folder = creative_studio.storage_dir() / "og"
    files = sorted(path.name for path in folder.iterdir() if path.name.startswith(room["slug"]) or path.name.startswith("."))
    assert len(files) == 1 and files[0].endswith(".png") and ".tmp" not in files[0]


def test_stories_with_nothing_to_draw_answer_calmly(client, monkeypatch):
    async def nothing(*args, **kwargs):
        return []

    monkeypatch.setattr(creative_studio, "list_public_events", nothing)
    monkeypatch.setattr(creative_studio, "harvest_city_events", nothing)
    answer = client.post("/api/creatives/generate", json={"city": "msk", "variants": 2})
    assert answer.status_code == 200 and answer.json()["count"] == 0


def test_api_reference_is_served_only_on_an_open_local_setup(tmp_path):
    import os
    import subprocess
    import sys

    script = (
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "with TestClient(app) as client:\n"
        "    print(client.get('/docs').status_code, client.get('/openapi.json').status_code,\n"
        "          client.get('/api/stats').status_code, client.get('/healthz').status_code)\n"
    )

    def answer(**env: str) -> str:
        full_env = {**os.environ, "DATABASE_PATH": str(tmp_path / "docs.db"), "STORAGE_DIR": str(tmp_path / "c"), **env}
        done = subprocess.run([sys.executable, "-c", script], env=full_env, capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stderr[-400:]
        return done.stdout.strip().splitlines()[-1]

    assert answer(ENV="development", ADMIN_API_KEY="") == "200 200 200 200"
    assert answer(ENV="development", ADMIN_API_KEY="a-private-key-of-the-owner") == "404 404 401 200"
    assert answer(ENV="production", ADMIN_API_KEY="") == "404 404 503 200"
