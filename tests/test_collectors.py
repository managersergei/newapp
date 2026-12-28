"""Afisha harvester and B2B organizer kits."""
from __future__ import annotations

import ast
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from PIL import Image

from app.collectors import afisha_harvester as harvester
from app.collectors.afisha_harvester import (
    DEMO_SOURCE,
    build_curated_weekend,
    detect_category,
    format_event_datetime,
    harvest_city_events,
    harvest_city_events_with_report,
    nearest_weekend,
    parse_kudago_event,
)
from app.collectors.intent_radar import (
    INTENT_HOT_THRESHOLD,
    INTENT_LEAD_MIN_SCORE,
    classify_batch,
    demo_signals_for,
    detect_city,
    is_commercial_spam,
    process_raw_social_signals,
    scan_sources,
    score_companion_intent,
)
from app.collectors.organizer_b2b import (
    FOOTER_SIGNATURE,
    POSTER_SIZE,
    build_b2b_pitch,
    estimate_solo_guests,
    generate_b2b_organizer_kits,
    poster_qr_geometry,
    render_organizer_qr_poster,
)
from app.common import (
    CATEGORIES,
    CITIES,
    SLUG_MAX_LEN,
    SLUG_RE,
    START_PARAM_RE,
    build_start_param,
    make_event_slug,
    normalize_city,
    people_count_text,
    slugify,
)
from app.config import settings
from app.db import get_event_by_slug, list_events, list_intent_leads, list_organizer_partners
from app.rendering import has_cyrillic_font, qr_matrix
from tests.conftest import run


PROJECT_ROOT = Path(__file__).resolve().parent.parent
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U0001FB00-\U0001FBFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF\uFE0F\u200D]"
)


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _kudago_payload(now: float) -> dict:
    return {
        "count": 6,
        "next": None,
        "previous": None,
        "results": [
            {
                "id": 201,
                "title": "стендап-концерт резидентов клуба",
                "place": {
                    "id": 1,
                    "title": "стендап-клуб «Сцена»",
                    "address": "ул. Примерная, 5",
                    "phone": "+7 495 000-00-00",
                    "site_url": "https://example.org/scene",
                    "is_closed": False,
                },
                "dates": [
                    {"start": int(now - 86400 * 30), "end": int(now - 86400 * 29)},
                    {"start": int(now + 86400 * 2), "end": int(now + 86400 * 2 + 7200)},
                ],
                "price": "от 900 рублей",
                "images": [{"image": "https://kudago.com/media/images/event/a.jpg"}],
                "categories": ["stand-up"],
                "site_url": "https://kudago.com/msk/event/standup-201/",
            },
            {
                "id": 202,
                "title": "выставка «Свет и цвет»",
                "place": {"id": 2, "title": "галерея «Куб»", "address": "Тверская, 1", "is_closed": False},
                "dates": [{"start": int(now - 86400 * 10), "end": int(now + 86400 * 20)}],
                "price": "",
                "images": [],
                "categories": ["exhibition"],
                "site_url": "https://kudago.com/msk/event/expo-202/",
            },
            {
                "id": 203,
                "title": "детский спектакль «Теремок»",
                "place": None,
                "dates": [{"start": int(now + 86400), "end": int(now + 90000)}],
                "price": "500 рублей",
                "images": [],
                "categories": ["kids", "theater"],
                "site_url": "https://kudago.com/msk/event/kids-203/",
            },
            {
                "id": 204,
                "title": "турнир по настольным играм",
                "place": None,
                "dates": [{"start": int(now + 86400 * 3), "end": int(now + 86400 * 3 + 3600)}],
                "price": "бесплатно",
                "images": [{"image": "http://insecure.example/a.jpg"}],
                "categories": ["entertainment"],
                "site_url": "https://kudago.com/msk/event/games-204/",
            },
            {
                "id": 205,
                "title": "концерт в закрытом клубе",
                "place": {"id": 5, "title": "клуб", "address": "", "is_closed": True},
                "dates": [{"start": int(now + 86400), "end": int(now + 90000)}],
                "price": "",
                "images": [],
                "categories": ["concert"],
                "site_url": "https://kudago.com/msk/event/closed-205/",
            },
            {
                "id": 206,
                "title": "постоянная экспозиция музея",
                "place": {"id": 6, "title": "городской музей", "address": "пл. Музейная, 2"},
                "dates": [{"start": -62135433000, "end": 253370754000}],
                "price": "300 рублей",
                "images": [],
                "categories": ["exhibition"],
                "site_url": "https://kudago.com/msk/event/museum-206/",
            },
        ],
    }


# ----------------------------------------------------------------------------
# Helpers: slugs, plurals, dates, categories
# ----------------------------------------------------------------------------

def test_slugify_is_url_safe_and_bounded():
    slug = slugify("Стендап: Открытый микрофон & Друзья!!! (18+)")
    assert slug == "stendap-otkrytyy-mikrofon-druzya-18"
    assert SLUG_RE.match(slug)
    long_slug = slugify("Очень длинное название городского фестиваля уличной еды и музыки " * 3)
    assert len(long_slug) <= SLUG_MAX_LEN and SLUG_RE.match(long_slug)
    assert slugify("!!!") == "event"


def test_make_event_slug_fits_telegram_start_param():
    slug = make_event_slug("msk", "Большой рождественский концерт симфонического оркестра", "9876543")
    assert slug.startswith("msk-") and slug.endswith("-9876543")
    assert len(slug) <= SLUG_MAX_LEN and SLUG_RE.match(slug)
    start = build_start_param(slug, "f", "group")
    assert START_PARAM_RE.match(start) and len(start) <= 64
    assert start == f"ev_{slug}_f_group"


def test_russian_plural_forms():
    assert people_count_text(1) == "1 человек"
    assert people_count_text(3) == "3 человека"
    assert people_count_text(5) == "5 человек"
    assert people_count_text(11) == "11 человек"
    assert people_count_text(22) == "22 человека"


def test_normalize_city_rejects_unknown_codes():
    assert normalize_city(" MSK ") == "msk"
    with pytest.raises(ValueError):
        normalize_city("nyc")
    assert set(CITIES) == {"msk", "spb", "ala", "kzn", "ekb"}


def test_nearest_weekend_from_weekday_and_from_saturday():
    tz = timezone(timedelta(hours=3))
    wednesday = datetime(2026, 12, 30, 12, 0, tzinfo=tz)
    weekend = nearest_weekend(wednesday)
    assert (weekend["fri"].day, weekend["sat"].day, weekend["sun"].day) == (1, 2, 3)
    assert weekend["fri"].month == 1 and weekend["fri"].weekday() == 4
    saturday = datetime(2027, 1, 2, 9, 0, tzinfo=tz)
    weekend = nearest_weekend(saturday)
    assert weekend["sat"].date() == saturday.date()
    assert weekend["sun"].weekday() == 6


def test_format_event_datetime_is_russian():
    tz = timezone(timedelta(hours=3))
    assert format_event_datetime(datetime(2027, 1, 2, 19, 0, tzinfo=tz)) == "сб, 2 января, 19:00"


def test_detect_category_uses_title_and_source_categories():
    assert detect_category("Большой стендап", ["concert"]) == "standup"
    assert detect_category("Вечер настольных игр", ["entertainment"]) == "boardgames"
    assert detect_category("Забег по набережной", []) == "sport"
    assert detect_category("Винная дегустация", ["party"]) == "gastro"
    assert detect_category("Симфония", ["concert"]) == "concert"
    assert detect_category("Новая экспозиция", ["exhibition"]) == "art"
    assert detect_category("Ночь", ["party"]) == "party"
    assert detect_category("Премьера фильма", ["cinema"]) == "cinema"


# ----------------------------------------------------------------------------
# Offline weekend selection
# ----------------------------------------------------------------------------

@pytest.mark.parametrize("city", ["msk", "spb", "ala", "kzn", "ekb"])
def test_offline_harvest_seeds_rooms_for_every_city(fresh_db, city):
    rows = run(harvest_city_events(city, limit=12, allow_network=False))
    assert len(rows) == len(CATEGORIES)
    assert {row["category"] for row in rows} == set(CATEGORIES)
    stored = run(list_events(city=city))
    assert {row["slug"] for row in stored} == {row["slug"] for row in rows}
    for row in rows:
        assert row["city"] == city
        assert row["source"] == DEMO_SOURCE
        assert SLUG_RE.match(row["slug"]) and len(row["slug"]) <= SLUG_MAX_LEN
        assert row["slug"].startswith(f"{city}-")
        assert row["title"] and row["venue"] and row["starts_at_text"] and row["price_text"]
        assert row["solo_match_count"] == 0, "rooms must start without invented social proof"
        assert START_PARAM_RE.match(build_start_param(row["slug"], "m", "group"))
    currency = CITIES[city]["currency"]
    assert any(currency in row["price_text"] for row in rows)
    assert any(row["price_text"] == "Бесплатно" for row in rows)


def test_offline_weekend_is_in_the_future_and_on_weekend_days():
    now = time.time()
    events = build_curated_weekend("msk", now_ts=now)
    days = {ev["starts_at_text"].split(",")[0] for ev in events}
    assert days == {"пт", "сб", "вс"}
    assert [ev["_sort_key"] for ev in events] == sorted(ev["_sort_key"] for ev in events)
    assert build_curated_weekend("msk", limit=3, now_ts=now)[0]["slug"] == events[0]["slug"]


def test_harvest_is_idempotent_and_keeps_real_counter(fresh_db):
    from app.db import record_funnel_click

    first = run(harvest_city_events("spb", allow_network=False))
    run(record_funnel_click(first[0]["slug"], "direct", "f", "pair", "https://t.me/ConnecticaBot"))
    second = run(harvest_city_events("spb", allow_network=False))
    assert [row["slug"] for row in second] == [row["slug"] for row in first]
    assert len(run(list_events(city="spb"))) == len(first)
    assert run(get_event_by_slug(first[0]["slug"]))["solo_match_count"] == 1


def test_harvest_rejects_unknown_city(fresh_db):
    with pytest.raises(ValueError):
        run(harvest_city_events("nyc", allow_network=False))


# ----------------------------------------------------------------------------
# Live sources through a mocked HTTP transport
# ----------------------------------------------------------------------------

def test_kudago_events_become_rooms(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "KUDAGO_API_ENABLED", True)
    now = time.time()
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        return httpx.Response(200, json=_kudago_payload(now))

    async def scenario():
        async with _mock_client(handler) as client:
            return await harvest_city_events("msk", limit=10, allow_network=True, client=client)

    rows = run(scenario())
    assert len(seen_requests) == 1, "Timepad must not be called without a token"
    request = seen_requests[0]
    assert request.url.host == "kudago.com"
    assert request.url.path == "/public-api/v1.4/events/"
    params = dict(request.url.params)
    assert params["location"] == "msk"
    assert params["expand"] == "place"
    assert params["text_format"] == "plain"
    assert params["fields"] == "id,title,place,dates,price,images,categories,site_url"
    assert abs(int(params["actual_since"]) - now) < 30
    assert int(params["actual_until"]) > int(params["actual_since"])

    by_id = {row["external_id"]: row for row in rows}
    assert set(by_id) == {"201", "202", "204", "206"}, "kids events and closed venues are skipped"
    assert all(row["source"] == "kudago" and row["solo_match_count"] == 0 for row in rows)

    standup = by_id["201"]
    assert standup["title"] == "Стендап-концерт резидентов клуба"
    assert standup["category"] == "standup"
    assert standup["venue"] == "Стендап-клуб «Сцена», ул. Примерная, 5"
    assert standup["organizer_name"] == "Стендап-клуб «Сцена»"
    assert standup["organizer_contact"] == "+7 495 000-00-00"
    assert standup["price_text"] == "От 900 рублей"
    assert standup["image_url"].startswith("https://kudago.com/")
    assert standup["event_url"] == "https://kudago.com/msk/event/standup-201/"
    assert re.match(r"^(пн|вт|ср|чт|пт|сб|вс), \d{1,2} \w+, \d{2}:\d{2}$", standup["starts_at_text"])
    assert standup["slug"].endswith("-201") and SLUG_RE.match(standup["slug"])

    assert by_id["202"]["category"] == "art"
    assert by_id["202"]["starts_at_text"].startswith("Идёт сейчас, до ")
    assert by_id["202"]["price_text"] == "Цена уточняется"
    assert by_id["204"]["category"] == "boardgames"
    assert by_id["204"]["venue"] == "Площадка уточняется"
    assert by_id["204"]["image_url"] == "", "only https images are kept"
    assert by_id["206"]["starts_at_text"] == "Постоянно, в часы работы площадки"
    assert len(run(list_events(city="msk"))) == 4


def test_parse_kudago_event_skips_broken_items():
    now = time.time()
    assert parse_kudago_event({"title": "", "id": 1}, "msk", now) is None
    assert parse_kudago_event({"title": "Без идентификатора"}, "msk", now) is None
    parsed = parse_kudago_event({"id": 7, "title": "концерт", "dates": [{"start": "x"}]}, "msk", now)
    assert parsed["starts_at_text"] == "В ближайшие дни"


@pytest.mark.parametrize(
    "failure",
    ["connect_error", "timeout", "http_500", "not_json", "empty_results"],
)
def test_live_source_failure_falls_back_to_offline_weekend(fresh_db, monkeypatch, failure):
    monkeypatch.setattr(settings, "KUDAGO_API_ENABLED", True)

    def handler(request: httpx.Request) -> httpx.Response:
        if failure == "connect_error":
            raise httpx.ConnectError("network is down", request=request)
        if failure == "timeout":
            raise httpx.ReadTimeout("too slow", request=request)
        if failure == "http_500":
            return httpx.Response(500, text="server error")
        if failure == "not_json":
            return httpx.Response(200, text="<html>maintenance</html>")
        return httpx.Response(200, json={"count": 0, "results": []})

    async def scenario():
        async with _mock_client(handler) as client:
            return await harvest_city_events("kzn", allow_network=True, client=client)

    rows = run(scenario())
    assert len(rows) == len(CATEGORIES)
    assert all(row["source"] == DEMO_SOURCE and row["city"] == "kzn" for row in rows)


def test_kudago_is_off_by_default_and_reported(fresh_db):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json={"results": []})

    async def scenario():
        async with _mock_client(handler) as client:
            return await harvest_city_events_with_report("msk", allow_network=True, client=client)

    result = run(scenario())
    assert calls == [], "no request may be sent to a source that is not configured"
    assert result["used_fallback"] is True and result["city"] == "msk"
    assert all(row["source"] == DEMO_SOURCE for row in result["events"])
    report = {item["source"]: item for item in result["source_report"]}
    assert report["kudago"]["status"] == "skipped" and "KUDAGO_API_ENABLED" in report["kudago"]["detail"]
    assert report["timepad"]["status"] == "skipped" and "TIMEPAD_API_TOKEN" in report["timepad"]["detail"]
    assert harvester.live_sources_status() == {
        "kudago": False, "timepad": False, "vk_wall": False, "instagram": False,
    }


def test_no_http_client_is_built_without_configured_sources(fresh_db, monkeypatch):
    def forbidden_client():
        raise AssertionError("HTTP client must not be created when no live source is configured")

    monkeypatch.setattr(harvester, "_build_client", forbidden_client)
    rows = run(harvest_city_events("spb", allow_network=True))
    assert len(rows) == len(CATEGORIES)


def test_discontinued_kudago_api_is_reported_and_tolerated(fresh_db, monkeypatch):
    """KudaGo answers HTTP 403 since it closed the free public API."""
    monkeypatch.setattr(settings, "KUDAGO_API_ENABLED", True)
    message = "KUDAGO прекратил поддержку публичного API. Для подключения к платному API напишите на info@kudago.com."

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"detail": message, "detail_en": "discontinued"})

    async def scenario():
        async with _mock_client(handler) as client:
            return await harvest_city_events_with_report("msk", allow_network=True, client=client)

    result = run(scenario())
    assert result["used_fallback"] is True
    assert len(result["events"]) == len(CATEGORIES)
    kudago = result["source_report"][0]
    assert kudago["source"] == "kudago" and kudago["status"] == "failed" and kudago["count"] == 0
    assert kudago["detail"].startswith("HTTP 403: KUDAGO прекратил поддержку публичного API")


def test_offline_run_reports_network_disabled(fresh_db):
    result = run(harvest_city_events_with_report("ekb", allow_network=False))
    assert [item["status"] for item in result["source_report"]] == ["skipped", "skipped"]
    assert all("сеть отключена" in item["detail"] for item in result["source_report"])


def test_almaty_never_calls_kudago(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "KUDAGO_API_ENABLED", True)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json={"results": []})

    async def scenario():
        async with _mock_client(handler) as client:
            return await harvest_city_events("ala", allow_network=True, client=client)

    rows = run(scenario())
    assert calls == []
    assert all(row["source"] == DEMO_SOURCE for row in rows)
    assert any("тг" in row["price_text"] for row in rows)


def test_timepad_connector_is_used_when_token_is_set(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "TIMEPAD_API_TOKEN", "tp-test-token")
    start = datetime.now(timezone(timedelta(hours=5))) + timedelta(days=2)
    auth_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.timepad.ru":
            auth_headers.append(request.headers.get("authorization", ""))
            assert request.url.path == "/v1/events.json"
            assert dict(request.url.params)["cities"] == "Алматы"
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "values": [
                        {
                            "id": 555,
                            "name": "Киноклуб: показ и обсуждение",
                            "starts_at": start.strftime("%Y-%m-%dT%H:%M:%S%z"),
                            "url": "https://example.timepad.ru/event/555/",
                            "poster_image": {"default_url": "//ucare.timepad.ru/poster.jpg"},
                            "location": {"city": "Алматы", "address": "пр. Абая, 10"},
                            "categories": [{"id": 1, "name": "Кино"}],
                            "organization": {"name": "Киноклуб «Экран»", "url": "https://ekran.example"},
                        }
                    ],
                },
            )
        raise AssertionError(f"unexpected host {request.url.host}")

    async def scenario():
        async with _mock_client(handler) as client:
            return await harvest_city_events_with_report("ala", allow_network=True, client=client)

    result = run(scenario())
    rows = result["events"]
    assert auth_headers == ["Bearer tp-test-token"]
    assert result["used_fallback"] is False
    assert result["source_report"][1] == {"source": "timepad", "status": "ok", "count": 1, "detail": ""}
    assert len(rows) == 1
    row = rows[0]
    assert row["source"] == "timepad" and row["external_id"] == "555"
    assert row["category"] == "cinema"
    assert row["venue"] == "пр. Абая, 10"
    assert row["organizer_name"] == "Киноклуб «Экран»"
    assert row["image_url"] == "https://ucare.timepad.ru/poster.jpg"
    assert row["slug"].endswith("-tp555")
    assert re.match(r"^(пн|вт|ср|чт|пт|сб|вс), \d{1,2} \w+, \d{2}:\d{2}$", row["starts_at_text"])


def test_default_http_client_has_timeout_and_no_proxy_by_default():
    async def scenario():
        client = harvester._build_client()
        try:
            return client.timeout.connect, client.headers["user-agent"]
        finally:
            await client.aclose()

    timeout, user_agent = run(scenario())
    assert timeout == harvester.HTTP_TIMEOUT_SECONDS
    assert "Connectica" in user_agent


# ----------------------------------------------------------------------------
# B2B organizer kits
# ----------------------------------------------------------------------------

def _sample_event() -> dict:
    return {
        "slug": "msk-stendap-otkrytyy-mikrofon-0101",
        "city": "msk",
        "category": "standup",
        "title": "Стендап: открытый микрофон",
        "venue": "Стендап-клуб в центре, район Китай-города",
        "starts_at_text": "пт, 1 января, 20:00",
        "source": DEMO_SOURCE,
    }


def _assert_qr_matches(image: Image.Image, data: str, geometry) -> None:
    x0, y0, module_px, modules = geometry
    expected = qr_matrix(data)
    assert modules == len(expected)
    rgb = image.convert("RGB")
    for row in range(modules):
        for col in range(modules):
            pixel = rgb.getpixel((x0 + col * module_px + module_px // 2, y0 + row * module_px + module_px // 2))
            assert (sum(pixel) < 384) == expected[row][col], f"QR module mismatch at {row},{col}"


@pytest.mark.parametrize("suffix,fmt", [(".png", "PNG"), (".jpg", "JPEG")])
def test_qr_poster_is_1080x1350_clean_and_scannable(tmp_path, suffix, fmt):
    assert has_cyrillic_font(), "a system font with Cyrillic glyphs is required for posters"
    partner_url = "http://127.0.0.1:8099/e/msk-stendap-otkrytyy-mikrofon-0101?utm=org-qr"
    out_path = tmp_path / "nested" / f"poster{suffix}"
    saved = render_organizer_qr_poster(_sample_event(), partner_url, out_path)
    assert saved == str(out_path) and out_path.is_file()
    with Image.open(out_path) as image:
        assert image.size == POSTER_SIZE == (1080, 1350)
        assert image.format == fmt
        assert image.mode == "RGB"
        assert len(image.getexif()) == 0
        assert "exif" not in image.info
        geometry = poster_qr_geometry(partner_url)
        assert geometry[2] >= 8, "QR modules must be large enough to scan from a table tent"
        _assert_qr_matches(image, partner_url, geometry)
        colors = image.convert("RGB").getcolors(maxcolors=1 << 24)
        assert len(colors) > 500, "poster should contain a rendered gradient, text and QR"


def test_qr_poster_handles_very_long_titles(tmp_path):
    event = _sample_event()
    event["title"] = "Большой новогодний фестиваль стендапа, импровизации и музыкальных номеров " * 2
    event["venue"] = "Очень длинное название площадки на другом конце города, вход со двора, третий этаж"
    out_path = tmp_path / "long.png"
    render_organizer_qr_poster(event, "http://127.0.0.1:8099/e/x?utm=org-qr", out_path)
    with Image.open(out_path) as image:
        assert image.size == (1080, 1350)


def test_b2b_kits_render_posters_and_store_partners(fresh_db):
    kits = run(generate_b2b_organizer_kits("msk", limit=4))
    assert len(kits) == 4
    partners = run(list_organizer_partners(city="msk"))
    assert len(partners) == 4
    assert len({kit["organizer_name"] for kit in kits}) == 4
    for kit in kits:
        poster = Path(kit["qr_poster_path"])
        assert poster.is_file() and poster.suffix == ".png"
        with Image.open(poster) as image:
            assert image.size == (1080, 1350)
            _assert_qr_matches(image, kit["partner_link"], poster_qr_geometry(kit["partner_link"]))
        assert kit["poster_url"] == f"/creatives_static/b2b/{kit['event_slug']}.png"
        assert kit["partner_link"] == f"http://127.0.0.1:8099/e/{kit['event_slug']}?utm=org-qr"
        assert kit["partner_link"] in kit["b2b_pitch"]
        assert kit["event_title"] in kit["b2b_pitch"]
        assert "Connectica" in kit["b2b_pitch"]
        assert "гипотеза" in kit["b2b_pitch"], "the estimate must be presented as a hypothesis"
        assert kit["est_solo_guests"] > 0
        assert not EMOJI_RE.search(kit["b2b_pitch"])
        event = run(get_event_by_slug(kit["event_slug"]))
        assert event["qr_partner_path"] == kit["qr_poster_path"]
        assert event["venue"] and event["starts_at_text"], "event fields must survive the poster update"
    stored = {p["organizer_name"]: p for p in partners}
    for kit in kits:
        assert stored[kit["organizer_name"]]["est_solo_guests"] == kit["est_solo_guests"]
        assert stored[kit["organizer_name"]]["status"] == "new"


def test_b2b_kits_are_idempotent_per_organizer(fresh_db):
    run(generate_b2b_organizer_kits("ekb", limit=3))
    run(generate_b2b_organizer_kits("ekb", limit=3))
    assert len(run(list_organizer_partners(city="ekb"))) == 3


def test_b2b_kits_use_real_organizer_identity(fresh_db):
    from app.db import upsert_event

    run(
        upsert_event(
            {
                "slug": "msk-dzhaz-vecher-777",
                "source": "kudago",
                "external_id": "777",
                "city": "msk",
                "category": "concert",
                "title": "Джаз-вечер",
                "venue": "Клуб «Нота», Арбат, 1",
                "starts_at_text": "сб, 2 января, 20:00",
                "organizer_name": "Клуб «Нота»",
                "organizer_contact": "https://nota.example",
                "solo_match_count": 0,
            }
        )
    )
    kits = run(generate_b2b_organizer_kits("msk", limit=5))
    assert len(kits) == 1
    kit = kits[0]
    assert kit["organizer_name"] == "Клуб «Нота»"
    assert kit["contact_handle"] == "https://nota.example"
    assert kit["venue_type"] == "concert_venue"
    assert kit["is_template"] is False
    assert kit["b2b_pitch"].startswith("Здравствуйте, команда «Клуб «Нота»»!")


def test_solo_guest_estimate_is_a_stated_assumption():
    assert estimate_solo_guests({"category": "concert"}) == 40
    assert estimate_solo_guests({"category": "boardgames"}) == 4
    pitch = build_b2b_pitch(_sample_event(), "http://127.0.0.1:8099/e/x?utm=org-qr", 12, "")
    assert "12 человек" in pitch and "оценка, а не обещание" in pitch
    assert FOOTER_SIGNATURE == "CONNECTICA \u2022 МЭТЧИНГ ПО МЕРОПРИЯТИЯМ"


# ----------------------------------------------------------------------------
# Intent radar: Stage 1 spam filter, Stage 2 scoring, matching and scanning.
# ----------------------------------------------------------------------------

_SOLO_TICKET = (
    "купила два билета на стендап в субботу, подруга слилась. "
    "есть лишний билет, кто идёт из Москвы?"
)
_SPAM_RESELLER = (
    "ПРОДАМ 2 БИЛЕТА на концерт в субботу! Официальная касса, промокод MOSCOW10, "
    "скидка. Пиши в WhatsApp +79991234567"
)
_NEUTRAL_POST = "сегодня хорошая погода, пью кофе дома"
_NEW_IN_CITY = "недавно переехал в Москву по работе, где знакомиться кроме тиндера?"
_COMPANY_SEEKER = "не с кем пойти в субботу на кино в Питере, все друзья заняты"


def test_stage1_spam_filter_catches_ticket_resellers_and_promoters():
    assert is_commercial_spam(_SPAM_RESELLER) is True
    assert is_commercial_spam("розыгрыш 10 билетов на стендап, подпишись на канал") is True
    assert is_commercial_spam("бронируй столик у нас на концерт, заказ столов 24/7") is True
    assert is_commercial_spam(_SOLO_TICKET) is False
    assert is_commercial_spam(_COMPANY_SEEKER) is False
    assert is_commercial_spam(_NEUTRAL_POST) is False


def test_stage2_scores_pains_in_the_configured_bands():
    solo = score_companion_intent(_SOLO_TICKET, city="msk")
    assert solo["pain_type"] == "solo_ticket_holder"
    assert 85 <= solo["intent_score"] <= 100
    assert solo["matched_category"] == "standup"
    assert solo["is_spam"] is False

    seeker = score_companion_intent(_COMPANY_SEEKER, city="spb")
    assert seeker["pain_type"] == "weekend_company_seeker"
    assert 75 <= seeker["intent_score"] <= 100
    assert seeker["matched_category"] == "cinema"

    newcomer = score_companion_intent(_NEW_IN_CITY, city="msk")
    assert newcomer["pain_type"] == "new_in_city"
    assert 70 <= newcomer["intent_score"] <= 100

    partner = score_companion_intent(
        "ищу напарника на теннис в субботу в Екатеринбурге", city="ekb"
    )
    assert partner["pain_type"] == "activity_partner"
    assert 65 <= partner["intent_score"] <= 100


def test_spam_text_scores_zero_and_marks_is_spam():
    for text in (
        _SPAM_RESELLER,
        "промокод MOSCOW10 на любую вечеринку. официальная касса",
        "розыгрыш билетов, подпишись и лайкни",
    ):
        scoring = score_companion_intent(text, city="msk")
        assert scoring["intent_score"] == 0
        assert scoring["is_spam"] is True
        assert scoring["pain_type"] == "spam"


def test_neutral_text_scores_zero_without_spam_flag():
    scoring = score_companion_intent(_NEUTRAL_POST, city="msk")
    assert scoring["intent_score"] == 0
    assert scoring["pain_type"] == "none"
    assert scoring["is_spam"] is False


def test_detect_city_handles_known_codes_and_names():
    assert detect_city("иду сегодня по Москве") == "msk"
    assert detect_city("тусовка в Питере в субботу") == "spb"
    assert detect_city("неделю в Алматы, скучно") == "ala"
    assert detect_city("после работы в Казани") == "kzn"
    assert detect_city("еду в Екатеринбург") == "ekb"
    assert detect_city("совсем нейтральный текст") is None


def test_classify_batch_runs_without_db(fresh_db):
    out = classify_batch([_SOLO_TICKET, _SPAM_RESELLER, _NEUTRAL_POST], city="msk")
    assert out[0]["intent_score"] >= 85
    assert out[1]["intent_score"] == 0
    assert out[2]["intent_score"] == 0


def test_process_raw_social_signals_matches_room_and_stores_hot_leads(fresh_db):
    async def _pipeline():
        # Pre-seed city with offline demo rooms.
        await harvest_city_events("msk", allow_network=False)
        signals = demo_signals_for("msk")
        return await process_raw_social_signals(signals, city="msk")

    decorated = run(_pipeline())
    assert decorated, "demo pack must produce signals"
    hot = [row for row in decorated if row["intent_score"] >= INTENT_HOT_THRESHOLD]
    cold = [row for row in decorated if row["intent_score"] < INTENT_LEAD_MIN_SCORE]
    # Decorated list is sorted by score desc; demo pack mixes hot and spam.
    assert hot, "there must be hot leads"
    assert any(row["is_spam"] for row in cold), "ticket resellers must be filtered"
    # Hot leads carry drafts and a deep link but never raw http in the public reply.
    for row in hot:
        assert row["matched_event_slug"]
        assert row["draft_public_reply"]
        assert "http" not in row["draft_public_reply"].lower()
        assert row["deep_link_url"].startswith("https://t.me/")
    stored = run(list_intent_leads(min_score=INTENT_LEAD_MIN_SCORE))
    assert stored, "hot leads must be persisted"
    for lead in stored:
        assert lead["intent_score"] >= INTENT_LEAD_MIN_SCORE
        assert lead["matched_event_slug"]


def test_scan_sources_demo_mode_is_zero_cost(fresh_db):
    async def _scan():
        await harvest_city_events("msk", allow_network=False)
        return await scan_sources(city="msk", mode="demo")

    decorated = run(_scan())
    assert decorated
    assert len({row["platform"] for row in decorated}) >= 2
    assert any(row["is_spam"] for row in decorated)
    assert any(row["intent_score"] >= INTENT_HOT_THRESHOLD for row in decorated)


# ----------------------------------------------------------------------------
# Repository hygiene required by the spec
# ----------------------------------------------------------------------------

def _source_files() -> list[Path]:
    files = sorted((PROJECT_ROOT / "app").rglob("*.py")) + sorted((PROJECT_ROOT / "tests").rglob("*.py"))
    files.append(PROJECT_ROOT / "app" / "static" / "index.html")
    return files


def test_sources_contain_no_emoji():
    offenders = [
        str(path.relative_to(PROJECT_ROOT))
        for path in _source_files()
        if path.name != "test_collectors.py" and EMOJI_RE.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_sources_contain_no_stubs():
    marker = "TO" + "DO"
    for path in sorted((PROJECT_ROOT / "app").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert marker not in text, f"{path.name} contains an unfinished marker"
        tree = ast.parse(text)
        stubs = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Pass)]
        assert stubs == [], f"{path.name} has pass statements at lines {stubs}"
