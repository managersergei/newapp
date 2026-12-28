"""Funnel integrity, analytics, moderation, source management API and operator tools."""
from __future__ import annotations

import io
import re
import sqlite3
import time
from datetime import timedelta

import httpx
import pytest
from PIL import Image

from app.collectors import afisha_harvester as harvester
from app.collectors.eventkit import EMOJI_RE, MONTHS_GEN, build_event, city_now
from app.config import settings
from app.db import (
    VISITOR_RETENTION_SECONDS,
    get_event_by_slug,
    get_funnel_breakdown,
    init_db,
    is_event_public,
    list_public_events,
    purge_expired_visitors,
    record_unique_join,
    upsert_event,
)
from app.funnels.content_kit import build_channel_digest, build_event_post, build_partner_post
from app.funnels.creative_studio import OG_SIZE, render_room_og_image
from app.main import RateLimiter
from tests.conftest import as_new_visitor, run


BOT_LINK = "https://t.me/ConnecticaBot?start="


def _seed(client, city: str = "msk") -> list[dict]:
    response = client.post("/api/events/harvest", json={"city": city, "allow_network": False})
    assert response.status_code == 200, response.text
    return response.json()["events"]


def _future(days: int, hour: int = 20):
    return city_now("msk").replace(hour=hour, minute=0, second=0, microsecond=0) + timedelta(days=days)


def _store(title: str, starts_at, status: str = "active", **extra) -> dict:
    event = build_event(
        city="msk", source="manual", external_id=f"t-{title}", title=title, starts_at=starts_at, status=status, **extra
    )
    return run(upsert_event({k: v for k, v in event.items() if not k.startswith("_")}))


# ----------------------------------------------------------------------------
# Honest counter and funnel analytics
# ----------------------------------------------------------------------------

def test_repeat_joins_of_one_visitor_are_not_counted(client):
    slug = _seed(client)[0]["slug"]
    page = client.get(f"/e/{slug}", params={"utm": "story"})
    cookie = page.headers["set-cookie"]
    assert cookie.startswith("cx_vid=") and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "set-cookie" not in client.get(f"/e/{slug}").headers  # the visitor keeps one id

    first = client.post(f"/e/{slug}/join", json={"gender": "f", "goal": "pair", "utm": "story"}).json()
    again = client.post(f"/e/{slug}/join", json={"gender": "m", "goal": "group", "utm": "story"}).json()
    form = client.post(f"/e/{slug}/join", data={"gender": "f", "goal": "pair"}, follow_redirects=False)
    assert first["counted"] is True and first["solo_match_count"] == 1
    assert again["counted"] is False and again["solo_match_count"] == 1
    assert again["click_id"] == first["click_id"]
    assert again["redirect_url"] == f"{BOT_LINK}ev_{slug}_m_group"  # the visitor still gets to the bot
    assert form.status_code == 303
    assert run(get_event_by_slug(slug))["solo_match_count"] == 1
    assert client.get("/api/stats").json()["joins"] == 1

    as_new_visitor(client)
    other = client.post(f"/e/{slug}/join", json={"gender": "x", "goal": "pair"}).json()
    assert other["counted"] is True and other["solo_match_count"] == 2


def test_one_visitor_can_join_several_rooms(client):
    rooms = _seed(client)
    for event in rooms[:3]:
        data = client.post(f"/e/{event['slug']}/join", json={"gender": "f", "goal": "pair"}).json()
        assert data["counted"] is True and data["solo_match_count"] == 1


def test_record_unique_join_is_atomic(fresh_db):
    run(upsert_event({"slug": "msk-room", "title": "Комната", "solo_match_count": 0}))
    first = run(record_unique_join("msk-room", "visitor-a", "story", "f", "pair", "https://t.me/x"))
    repeat = run(record_unique_join("msk-room", "visitor-a", "org-qr", "m", "group", "https://t.me/y"))
    other = run(record_unique_join("msk-room", "visitor-b", "story", "m", "pair", "https://t.me/z"))
    assert first[1] is True and repeat == (first[0], False) and other[1] is True
    assert run(get_event_by_slug("msk-room"))["solo_match_count"] == 2
    breakdown = run(get_funnel_breakdown())
    assert breakdown["totals"]["clicks"] == 2
    assert breakdown["by_gender"] == [
        {"gender_choice": "f", "clicks": 1}, {"gender_choice": "m", "clicks": 1},
    ]


def test_expired_visitor_records_are_removed_without_a_harvest_schedule(fresh_db):
    """Retention must work in the default configuration, where the background harvest is switched off."""
    import sqlite3

    from fastapi.testclient import TestClient

    from app.main import app

    assert settings.HARVEST_INTERVAL_MINUTES == 0
    old = int(time.time()) - VISITOR_RETENTION_SECONDS - 3600
    with sqlite3.connect(fresh_db) as raw:
        raw.execute(
            "INSERT INTO room_visitors (event_slug, visitor_hash, click_id, created_at) VALUES ('old-room', 'h1', 1, ?)",
            (old,),
        )
        raw.execute(
            "INSERT INTO room_visitors (event_slug, visitor_hash, click_id, created_at) VALUES ('new-room', 'h2', 2, ?)",
            (int(time.time()),),
        )
    with TestClient(app) as started:
        assert started.get("/healthz").status_code == 200
        deadline = time.time() + 5
        while time.time() < deadline:
            with sqlite3.connect(fresh_db) as raw:
                left = [row[0] for row in raw.execute("SELECT event_slug FROM room_visitors ORDER BY event_slug")]
            if left == ["new-room"]:
                break
            time.sleep(0.05)
    assert left == ["new-room"]


def test_visitor_hashes_expire(fresh_db):
    run(upsert_event({"slug": "msk-room", "title": "Комната", "solo_match_count": 0}))
    run(record_unique_join("msk-room", "visitor-a", "story", "f", "pair", "https://t.me/x"))
    assert run(purge_expired_visitors()) == 0
    assert run(purge_expired_visitors(now_ts=int(time.time()) + 91 * 86400)) == 1
    with sqlite3.connect(settings.DATABASE_PATH) as db:
        assert db.execute("SELECT COUNT(*) FROM room_visitors").fetchone()[0] == 0
        columns = {row[1] for row in db.execute("PRAGMA table_info(room_visitors)")}
    assert columns == {"event_slug", "visitor_hash", "click_id", "created_at"}  # no IP, no user agent


def test_views_and_conversion_rate_by_source(client):
    rooms = _seed(client)
    slug, other = rooms[0]["slug"], rooms[1]["slug"]
    for _ in range(4):
        assert client.get(f"/e/{slug}", params={"utm": "story"}).status_code == 200
    client.get(f"/e/{slug}", params={"utm": "org-qr"})
    client.get(f"/e/{other}")
    client.get(f"/e/{slug}", params={"utm": "story"}, headers={"User-Agent": "TelegramBot (like TwitterBot)"})
    client.get(f"/e/{slug}", params={"utm": "story"}, headers={"User-Agent": "facebookexternalhit/1.1"})
    client.post(f"/e/{slug}/join", json={"gender": "f", "goal": "pair", "utm": "story"})

    funnel = client.get("/api/funnel").json()
    assert funnel["totals"] == {"views": 6, "clicks": 1, "registered": 0, "matched": 0, "attended": 0, "cr": 0.1667}
    by_source = {item["utm_source"]: item for item in funnel["by_source"]}
    assert by_source["story"] == {"utm_source": "story", "views": 4, "clicks": 1, "registered": 0, "cr": 0.25}
    assert by_source["org-qr"]["views"] == 1 and by_source["org-qr"]["cr"] == 0.0
    assert by_source["direct"]["views"] == 1
    assert funnel["by_event"][0] == {
        "event_slug": slug, "title": rooms[0]["title"], "views": 5, "clicks": 1, "cr": 0.2,
    }
    stats = client.get("/api/stats").json()
    assert (stats["views"], stats["joins"], stats["cr"]) == (6, 1, 0.1667)


def test_join_rate_limit(client, monkeypatch):
    slug = _seed(client)[0]["slug"]
    monkeypatch.setattr(settings, "JOIN_RATE_LIMIT_PER_MINUTE", 3)
    codes = [
        client.post(f"/e/{slug}/join", json={"gender": "f", "goal": "pair"}).status_code for _ in range(5)
    ]
    assert codes == [200, 200, 200, 429, 429]
    assert client.get(f"/e/{slug}").status_code == 200  # pages stay available
    assert run(get_event_by_slug(slug))["solo_match_count"] == 1


def test_rate_limiter_window():
    limiter = RateLimiter()
    assert [limiter.allow("ip", 2, now=t) for t in (0.0, 1.0, 2.0)] == [True, True, False]
    assert limiter.allow("ip", 2, now=61.5) is True  # the first hit left the window
    assert limiter.allow("other", 2, now=2.0) is True
    assert all(limiter.allow("ip", 0, now=3.0) for _ in range(50))  # 0 switches the limit off


def test_forwarded_ip_is_used_only_when_trusted(client, monkeypatch):
    slug = _seed(client)[0]["slug"]
    monkeypatch.setattr(settings, "JOIN_RATE_LIMIT_PER_MINUTE", 1)
    headers = {"X-Forwarded-For": "203.0.113.7"}
    assert client.post(f"/e/{slug}/join", json={"gender": "f", "goal": "pair"}, headers=headers).status_code == 200
    # Untrusted header: a spoofed address does not reset the limit.
    spoofed = {"X-Forwarded-For": "198.51.100.9"}
    assert client.post(f"/e/{slug}/join", json={"gender": "f", "goal": "pair"}, headers=spoofed).status_code == 429
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    assert client.post(f"/e/{slug}/join", json={"gender": "f", "goal": "pair"}, headers=spoofed).status_code == 200


# ----------------------------------------------------------------------------
# Room lifecycle
# ----------------------------------------------------------------------------

def test_past_room_is_closed(client):
    past = _store("Вчерашний концерт", _future(-1))
    live = _store("Завтрашний концерт", _future(1))
    assert is_event_public(live) and not is_event_public(past)
    response = client.get(f"/e/{past['slug']}")
    assert response.status_code == 410
    assert "уже прошло" in response.text and 'id="join"' not in response.text
    assert 'href="/c/msk"' in response.text and 'content="noindex"' in response.text
    assert client.post(f"/e/{past['slug']}/join", json={"gender": "f", "goal": "pair"}).status_code == 410
    city_html = client.get("/c/msk").text
    assert "Завтрашний концерт" in city_html and "Вчерашний концерт" not in city_html
    assert client.get("/api/funnel").json()["totals"]["views"] == 0  # closed pages are not counted


def test_room_stays_open_during_the_event(fresh_db):
    now = int(time.time())
    started = {"slug": "a", "title": "A", "status": "active", "starts_at_ts": now - 3600, "ends_at_ts": None}
    long_over = {**started, "starts_at_ts": now - 5 * 3600}
    exhibition = {**started, "starts_at_ts": now - 9 * 86400, "ends_at_ts": now + 86400}
    undated_new = {**started, "starts_at_ts": None, "created_at": now - 86400}
    undated_old = {**started, "starts_at_ts": None, "created_at": now - 20 * 86400}
    assert [is_event_public(ev, now) for ev in (started, long_over, exhibition, undated_new, undated_old)] == [
        True, False, True, True, False,
    ]
    assert not is_event_public({**started, "status": "hidden"}, now)


def test_review_and_hidden_rooms_are_not_public(client):
    review = _store("Сомнительный анонс", _future(2), status="review")
    assert client.get(f"/e/{review['slug']}").status_code == 404
    assert client.post(f"/e/{review['slug']}/join", json={"gender": "f", "goal": "pair"}).status_code == 404
    assert client.get(f"/e/{review['slug']}/og.png").status_code == 404
    assert "Сомнительный анонс" not in client.get("/c/msk").text

    listed = client.get("/api/events", params={"status": "review"}).json()
    assert [ev["slug"] for ev in listed["events"]] == [review["slug"]]
    assert listed["events"][0]["is_public"] is False
    assert client.get("/api/stats").json()["rooms_review"] == 1

    approved = client.patch(f"/api/events/{review['slug']}", json={"status": "active"})
    assert approved.status_code == 200 and approved.json()["event"]["is_public"] is True
    assert client.get(f"/e/{review['slug']}").status_code == 200
    assert client.patch(f"/api/events/{review['slug']}", json={"status": "hidden"}).status_code == 200
    assert client.get(f"/e/{review['slug']}").status_code == 404
    assert client.patch(f"/api/events/{review['slug']}", json={"status": "deleted"}).status_code == 422
    assert client.patch("/api/events/no-such-room", json={"status": "hidden"}).status_code == 404
    assert client.get("/api/events", params={"status": "nope"}).status_code == 400


def test_room_page_has_preview_share_privacy_and_source(client, monkeypatch):
    monkeypatch.setattr(settings, "PRIVACY_URL", "https://connectica.example/privacy")
    event = _store(
        "Джазовый вечер", _future(2), venue="Бар «Нота»", event_url="https://t.me/nota_bar/15", price_text="800 руб."
    )
    run(upsert_event({**event, "source": "telegram", "slug": event["slug"]}))
    response = client.get(f"/e/{event['slug']}", params={"utm": "tg-channel"})
    html = response.text
    assert f'<meta property="og:image" content="http://127.0.0.1:8099/e/{event["slug"]}/og.png">' in html
    assert '<meta property="og:title" content="Джазовый вечер | Connectica">' in html
    assert f'<link rel="canonical" href="http://127.0.0.1:8099/e/{event["slug"]}">' in html
    assert f'data-url="http://127.0.0.1:8099/e/{event["slug"]}?utm=share"' in html
    assert 'href="https://connectica.example/privacy"' in html
    assert 'href="https://t.me/nota_bar/15" rel="noopener nofollow"' in html
    assert 'name="utm" value="tg-channel"' in html
    assert 'content="noindex"' not in html
    assert "window.CONNECTICA_ROOM" not in html
    csp = response.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "form-action 'self' https://t.me" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert not EMOJI_RE.search(html)


def test_demo_rooms_are_not_indexed(client):
    slug = _seed(client)[0]["slug"]
    assert 'content="noindex"' in client.get(f"/e/{slug}").text
    assert 'content="noindex"' in client.get("/c/msk").text
    assert "примерные форматы" in client.get("/c/msk").text
    robots = client.get("/robots.txt")
    assert robots.headers["content-type"].startswith("text/plain") and "Disallow: /api/" in robots.text


def test_room_preview_image(client, tmp_path):
    event = _store("Очень длинное название события для проверки переноса строк в превью", _future(3), venue="Клуб")
    response = client.get(f"/e/{event['slug']}/og.png")
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    assert "max-age=600" in response.headers["cache-control"]
    image = Image.open(io.BytesIO(response.content))
    assert image.size == OG_SIZE == (1200, 630) and not image.getexif()
    assert client.get("/e/missing/og.png").status_code == 404
    path = render_room_og_image({"title": "Т", "category": "nope"}, tmp_path / "og" / "x.png")
    assert Image.open(path).size == (1200, 630)


# ----------------------------------------------------------------------------
# Sources API
# ----------------------------------------------------------------------------

def test_sources_api_crud(client):
    created = client.post(
        "/api/sources",
        json={"city": "spb", "kind": "telegram", "target": "https://t.me/s/Sova_Bar", "label": "  Бар «Сова»  "},
    )
    assert created.status_code == 200, created.text
    source = created.json()["source"]
    assert source["target"] == "Sova_Bar" and source["label"] == "Бар «Сова»"
    assert source["enabled"] is True and source["kind_label"] == "Telegram-канал"
    assert source["city_name"] == "Санкт-Петербург" and source["missing_requirement"] == ""

    same = client.post("/api/sources", json={"city": "spb", "kind": "telegram", "target": "@Sova_Bar"})
    assert same.json()["source"]["id"] == source["id"]
    insta = client.post("/api/sources", json={"city": "spb", "kind": "instagram", "target": "sova.bar"}).json()["source"]
    assert "IG_GRAPH_ACCESS_TOKEN" in insta["missing_requirement"]

    assert client.get("/api/sources", params={"city": "spb"}).json()["count"] == 2
    assert client.get("/api/sources", params={"city": "msk"}).json()["count"] == 0
    assert client.get("/api/stats").json()["sources_enabled"] == 2

    off = client.patch(f"/api/sources/{source['id']}", json={"enabled": False})
    assert off.status_code == 200 and off.json()["source"]["enabled"] is False
    assert client.get("/api/stats").json()["sources_enabled"] == 1
    assert client.delete(f"/api/sources/{source['id']}").json() == {"ok": True}
    assert client.delete(f"/api/sources/{source['id']}").status_code == 404
    assert client.patch("/api/sources/9999", json={"enabled": True}).status_code == 404

    for bad in (
        {"city": "spb", "kind": "telegram", "target": "x"},
        {"city": "spb", "kind": "jsonld", "target": "ftp://venue.example"},
        {"city": "spb", "kind": "myspace", "target": "club"},
        {"city": "spb", "kind": "rss"},
    ):
        assert client.post("/api/sources", json=bad).status_code == 422, bad
    assert client.post("/api/sources", json={"city": "nyc", "kind": "telegram", "target": "club_name"}).status_code == 400


def _feed_client_factory(when):
    month = MONTHS_GEN[when.month - 1]
    rss = (
        '<?xml version="1.0"?><rss version="2.0"><channel>'
        f"<item><title>Концерт группы «Ветер»</title><link>https://club.example/veter</link>"
        f"<description>{when.day} {month} в 20:00, билеты от 900 руб.</description></item>"
        "</channel></rss>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "club.example":
            return httpx.Response(200, text=rss)
        return httpx.Response(500)

    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=5.0)


def test_sources_preview_and_live_harvest_through_api(client, monkeypatch):
    when = _future(3)
    monkeypatch.setattr(harvester, "_build_client", _feed_client_factory(when))
    body = {"city": "msk", "kind": "rss", "target": "https://club.example/feed.xml", "label": "Клуб «Ветер»"}

    preview = client.post("/api/sources/preview", json=body).json()
    assert preview["report"]["status"] == "ok" and preview["count"] == 1
    assert preview["report"]["source_label"] == "RSS или Atom"
    assert preview["events"][0]["title"] == "Концерт группы «Ветер»"
    assert preview["events"][0]["category_label"] and preview["events"][0]["status"] == "active"
    assert client.get("/api/events").json()["count"] == 0  # a preview stores nothing

    broken = client.post("/api/sources/preview", json={**body, "target": "https://down.example/feed.xml"}).json()
    assert broken["report"]["status"] == "failed" and "HTTP 500" in broken["report"]["detail"]
    assert client.post("/api/sources/preview", json={**body, "target": "http://127.0.0.1/feed"}).json()[
        "report"
    ]["status"] == "failed"
    assert client.post("/api/sources/preview", json={**body, "target": "nope"}).status_code == 422

    client.post("/api/sources", json=body)
    harvest = client.post("/api/events/harvest", json={"city": "msk"}).json()
    assert harvest["live"] is True and harvest["sources"] == ["rss"] and harvest["count"] == 1
    assert harvest["stats"] == {"new": 1, "updated": 0, "duplicates": 0, "review": 0, "promoted": 0, "cancelled": 0}
    entry = harvest["source_report"][-1]
    assert (entry["source"], entry["status"], entry["count"], entry["label"]) == ("rss", "ok", 1, "Клуб «Ветер»")
    event = harvest["events"][0]
    assert event["source_label"] == "RSS или Atom" and event["is_public"] is True and event["is_demo"] is False

    runs = client.get("/api/harvest/runs", params={"city": "msk"}).json()
    assert runs["count"] == 1 and runs["runs"][0]["used_fallback"] is False
    assert runs["runs"][0]["report"][-1]["source_label"] == "RSS или Atom"
    listed = client.get("/api/sources", params={"city": "msk"}).json()["sources"][0]
    assert listed["last_status"] == "ok" and listed["last_count"] == 1
    stats = client.get("/api/stats").json()
    assert (stats["rooms_public"], stats["rooms_real"], stats["rooms_demo"]) == (1, 1, 0)
    assert "Концерт группы «Ветер»" in client.get("/c/msk").text


# ----------------------------------------------------------------------------
# Manual events, import, organizers, content
# ----------------------------------------------------------------------------

def test_manual_event_and_import_api(client):
    day = _future(4)
    created = client.post(
        "/api/events/manual",
        json={"city": "kzn", "title": "Вечер настольных игр", "date": day.strftime("%Y-%m-%d"), "time": "19:00",
              "venue": "Антикафе «Дом»", "price_text": "300 руб."},
    )
    assert created.status_code == 200, created.text
    event = created.json()["event"]
    assert event["source"] == "manual" and event["source_label"] == "Добавлено вручную"
    assert event["category"] == "boardgames" and event["is_public"] is True
    assert client.get(f"/e/{event['slug']}").status_code == 200

    for bad in (
        {"city": "kzn", "title": "Концерт", "date": "2020-01-01"},
        {"city": "kzn", "title": "Концерт", "date": day.strftime("%Y-%m-%d"), "time": "99:99"},
        {"city": "kzn", "title": "К", "date": day.strftime("%Y-%m-%d")},
        {"city": "kzn", "title": "Концерт", "date": day.strftime("%Y-%m-%d"), "event_url": "javascript:x"},
    ):
        assert client.post("/api/events/manual", json=bad).status_code == 422, bad

    table = f"title,date,time,venue\nКиноклуб,{day:%Y-%m-%d},20:00,Кинотеатр\nБез даты,,,\n"
    imported = client.post("/api/events/import", json={"city": "kzn", "csv": table}).json()
    assert imported["count"] == 1 and imported["stats"]["new"] == 1
    assert imported["errors"] == [{"row": 3, "error": "Дата должна быть в формате ГГГГ-ММ-ДД или ДД.ММ.ГГГГ"}]
    assert client.get("/api/events", params={"city": "kzn"}).json()["count"] == 2
    assert client.post("/api/events/import", json={"city": "kzn", "csv": ""}).status_code == 422


def test_organizer_pipeline_survives_regeneration(client):
    _seed(client)
    kits = client.post("/api/organizers/generate", json={"city": "msk", "limit": 2}).json()["kits"]
    partner_id = kits[0]["id"]
    updated = client.patch(f"/api/organizers/{partner_id}", json={"status": "agreed", "notes": "Повесят у бара"})
    assert updated.status_code == 200
    organizer = updated.json()["organizer"]
    assert organizer["status"] == "agreed" and organizer["notes"] == "Повесят у бара" and organizer["updated_at"]
    assert client.get("/api/stats").json()["b2b_live"] == 1

    client.post("/api/organizers/generate", json={"city": "msk", "limit": 2})
    listed = {org["id"]: org for org in client.get("/api/organizers", params={"city": "msk"}).json()["organizers"]}
    assert listed[partner_id]["status"] == "agreed" and listed[partner_id]["notes"] == "Повесят у бара"

    assert client.patch(f"/api/organizers/{partner_id}", json={"status": "bribed"}).status_code == 422
    assert client.patch("/api/organizers/9999", json={"status": "new"}).status_code == 404
    only_notes = client.patch(f"/api/organizers/{partner_id}", json={"notes": ""}).json()["organizer"]
    assert only_notes["status"] == "agreed" and only_notes["notes"] == ""


def test_b2b_kits_and_stories_use_public_rooms_only(client):
    _store("Скрытый концерт", _future(2), status="hidden", organizer_name="Клуб «Тайна»")
    _store("Прошедший концерт", _future(-2), organizer_name="Клуб «Вчера»")
    live = _store("Живой концерт", _future(2), organizer_name="Клуб «Сегодня»")
    kits = client.post("/api/organizers/generate", json={"city": "msk", "limit": 10}).json()["kits"]
    assert [kit["organizer_name"] for kit in kits] == ["Клуб «Сегодня»"]
    stories = client.post("/api/creatives/generate", json={"city": "msk", "variants": 1}).json()["stories"]
    assert stories[0]["event_slugs"] == [live["slug"]]


def test_content_kit_texts(client):
    rooms = _seed(client, "spb")
    # Demo rooms are sample formats: they never get into a text meant for publication.
    demo_only = client.get("/api/content/digest", params={"city": "spb"}).json()
    assert demo_only["events_count"] == 0 and demo_only["event_posts"] == [] and demo_only["partner_posts"] == []
    assert "Реальных событий" in demo_only["text"] and rooms[0]["title"] not in demo_only["text"]
    assert "Реальных событий" in build_channel_digest("ekb", [])["text"]
    assert client.get("/api/content/digest", params={"city": "nyc"}).status_code == 400

    first = _store("Живой концерт", _future(2), venue="Клуб «Шум»")
    second = _store("Вечер настольных игр", _future(3), venue="Антикафе")
    digest = client.get("/api/content/digest", params={"city": "msk"}).json()
    assert digest["events_count"] == 2 and digest["utm"] == "tg-channel"
    text = digest["text"]
    assert text.startswith("Москва: куда сходить и с кем")
    assert text.count("?utm=tg-channel") == 3  # two rooms and the city page
    assert "http://127.0.0.1:8099/c/msk?utm=tg-channel" in text and "@ConnecticaBot" in text
    assert len(digest["event_posts"]) == 2
    assert [item["slug"] for item in digest["partner_posts"]] == [first["slug"], second["slug"]]
    assert not EMOJI_RE.search(text + "".join(post["text"] for post in digest["event_posts"]))

    event = {**first, "solo_match_count": 3, "price_text": "Цена уточняется"}
    post = build_event_post(event)
    assert "Вход:" not in post and f"/e/{event['slug']}?utm=tg-channel" in post
    assert "уже в комнате: 3" in build_channel_digest("msk", [event])["text"]
    partner = build_partner_post(event)
    assert f"/e/{event['slug']}?utm=org-post" in partner and event["title"] in partner


# ----------------------------------------------------------------------------
# Attribution callback
# ----------------------------------------------------------------------------

def test_bot_reports_conversions(client, monkeypatch):
    slug = _seed(client)[0]["slug"]
    click_id = client.post(f"/e/{slug}/join", json={"gender": "f", "goal": "pair", "utm": "story"}).json()["click_id"]
    body = {"click_id": click_id, "stage": "registered"}
    assert client.post("/api/conversions", json=body).status_code == 503  # not configured

    monkeypatch.setattr(settings, "BOT_CALLBACK_SECRET", "bot-secret-1")
    assert client.post("/api/conversions", json=body).status_code == 401
    assert client.post("/api/conversions", json=body, headers={"X-Bot-Secret": "wrong"}).status_code == 401
    good = {"X-Bot-Secret": "bot-secret-1"}
    assert client.post("/api/conversions", json=body, headers=good).json() == {"ok": True, "recorded": True}
    assert client.post("/api/conversions", json=body, headers=good).json() == {"ok": True, "recorded": False}
    assert client.post("/api/conversions", json={"click_id": 9999, "stage": "registered"}, headers=good).status_code == 404
    assert client.post("/api/conversions", json={"click_id": click_id, "stage": "paid"}, headers=good).status_code == 422
    assert client.post("/api/conversions", json={"click_id": 0}, headers=good).status_code == 422
    client.post("/api/conversions", json={"click_id": click_id, "stage": "matched"}, headers=good)

    funnel = client.get("/api/funnel").json()
    assert funnel["totals"]["registered"] == 1
    assert funnel["totals"]["matched"] == 1 and funnel["totals"]["attended"] == 0
    assert funnel["by_source"][0]["utm_source"] == "story" and funnel["by_source"][0]["registered"] == 1
    assert client.get("/api/stats").json()["registered"] == 1


def test_click_id_in_start_parameter_is_optional(client, monkeypatch):
    rooms = _seed(client)
    plain = client.post(f"/e/{rooms[0]['slug']}/join", json={"gender": "f", "goal": "pair"}).json()
    assert plain["start_param"] == f"ev_{rooms[0]['slug']}_f_pair"

    monkeypatch.setattr(settings, "START_PARAM_CLICK_ID", True)
    slug = rooms[1]["slug"]
    data = client.post(f"/e/{slug}/join", json={"gender": "m", "goal": "group"}).json()
    assert data["start_param"] == f"ev_{slug}_m_group_c{data['click_id']}"
    assert len(data["start_param"]) <= 64 and re.fullmatch(r"[A-Za-z0-9_-]+", data["start_param"])
    assert data["redirect_url"] == f"{BOT_LINK}{data['start_param']}"
    recent = client.get("/api/funnel").json()["recent"][0]
    assert recent["redirected_to"] == data["redirect_url"]
    form = client.post(f"/e/{slug}/join", data={"gender": "m", "goal": "group"}, follow_redirects=False)
    assert form.headers["location"].endswith(f"_c{data['click_id']}")  # a repeat keeps the first click id


# ----------------------------------------------------------------------------
# Admin key, production lock, storage upgrade
# ----------------------------------------------------------------------------

def test_new_endpoints_require_the_admin_key(client, monkeypatch):
    slug = _seed(client)[0]["slug"]
    monkeypatch.setattr(settings, "ADMIN_API_KEY", "private-key-123")
    meta = client.get("/api/meta").json()
    assert meta["admin_auth_required"] is True and meta["admin_key_configured"] is True
    protected = (
        ("get", "/api/sources", None),
        ("post", "/api/sources", {"city": "msk", "kind": "telegram", "target": "club_name"}),
        ("post", "/api/sources/preview", {"city": "msk", "kind": "telegram", "target": "club_name"}),
        ("patch", "/api/sources/1", {"enabled": False}),
        ("delete", "/api/sources/1", None),
        ("get", "/api/harvest/runs", None),
        ("post", "/api/events/manual", {"title": "Концерт", "date": "2030-01-01"}),
        ("post", "/api/events/import", {"csv": "title,date"}),
        ("patch", f"/api/events/{slug}", {"status": "hidden"}),
        ("patch", "/api/organizers/1", {"status": "new"}),
        ("get", "/api/content/digest", None),
    )
    for method, path, body in protected:
        kwargs = {"json": body} if body is not None else {}
        assert client.request(method, path, **kwargs).status_code == 401, path
    assert client.get(f"/e/{slug}").status_code == 200
    assert client.get(f"/e/{slug}/og.png").status_code == 200
    assert client.get("/api/sources", headers={"X-Admin-Key": "private-key-123"}).status_code == 200
    assert run(get_event_by_slug(slug))["status"] == "active"


def test_production_without_a_private_key_locks_the_panel(client, monkeypatch):
    slug = _seed(client)[0]["slug"]
    monkeypatch.setattr(settings, "ENV", "production")
    meta = client.get("/api/meta").json()
    assert meta["admin_auth_required"] is True and meta["admin_key_configured"] is False
    for path in ("/api/stats", "/api/events", "/api/sources", "/api/funnel"):
        response = client.get(path)
        assert response.status_code == 503 and "ADMIN_API_KEY" in response.json()["detail"]
    assert client.post("/api/events/harvest", headers={"X-Admin-Key": "connectica_admin_secret_change_me"}).status_code == 503
    assert client.get(f"/e/{slug}").status_code == 200  # the public funnel keeps working
    assert client.post(f"/e/{slug}/join", json={"gender": "f", "goal": "pair"}).status_code == 200
    monkeypatch.setattr(settings, "ADMIN_API_KEY", "private-key-123")
    assert client.get("/api/stats", headers={"X-Admin-Key": "private-key-123"}).status_code == 200


def test_first_release_database_is_upgraded_in_place(tmp_path, monkeypatch):
    db_path = tmp_path / "old.db"
    with sqlite3.connect(db_path) as db:
        db.executescript(
            """
            CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL UNIQUE, source TEXT NOT NULL DEFAULT 'curated',
                external_id TEXT NOT NULL DEFAULT '', city TEXT NOT NULL DEFAULT 'msk', category TEXT NOT NULL DEFAULT 'concert',
                title TEXT NOT NULL, venue TEXT NOT NULL DEFAULT '', starts_at_text TEXT NOT NULL DEFAULT '',
                price_text TEXT NOT NULL DEFAULT '', image_url TEXT NOT NULL DEFAULT '', event_url TEXT NOT NULL DEFAULT '',
                organizer_name TEXT NOT NULL DEFAULT '', organizer_contact TEXT NOT NULL DEFAULT '',
                solo_match_count INTEGER NOT NULL DEFAULT 14, poster_path TEXT, qr_partner_path TEXT,
                created_at INTEGER NOT NULL
            );
            """
        )
        db.execute(
            "INSERT INTO events (slug, title, solo_match_count, created_at) VALUES ('msk-old-room', 'Старая комната', 5, ?)",
            (int(time.time()),),
        )
    monkeypatch.setattr(settings, "DATABASE_PATH", str(db_path))
    run(init_db())
    run(init_db())  # idempotent
    row = run(get_event_by_slug("msk-old-room"))
    assert row["status"] == "active" and row["solo_match_count"] == 5
    assert row["starts_at_ts"] is None and row["fingerprint"] is None
    assert [ev["slug"] for ev in run(list_public_events("msk"))] == ["msk-old-room"]
    with sqlite3.connect(db_path) as db:
        tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"afisha_sources", "harvest_runs", "page_view_counts", "room_visitors", "conversions"} <= tables


def test_harvests_of_one_city_do_not_overlap(client):
    import asyncio

    from app.main import run_harvest

    async def scenario():
        return await asyncio.gather(*(run_harvest("ekb", allow_network=False) for _ in range(3)))

    results = run(scenario())
    assert all(result["used_fallback"] for result in results)
    assert len(run(list_public_events("ekb"))) == 8


@pytest.mark.parametrize("path", ["/api/sources/abc", "/api/organizers/abc"])
def test_non_numeric_ids_are_rejected(client, path):
    assert client.patch(path, json={"enabled": True, "status": "new"}).status_code == 422


def test_api_answers_do_not_reveal_server_file_paths(client):
    """Posters and stories are exposed as public URLs; absolute paths of the server stay private."""
    _seed(client)
    storage = str(settings.STORAGE_DIR)
    answers = [
        client.post("/api/organizers/generate", json={"city": "msk", "limit": 2}),
        client.get("/api/organizers?city=msk"),
        client.post("/api/creatives/generate", json={"city": "msk", "variants": 1}),
        client.get("/api/creatives?city=msk"),
        client.get("/api/events?city=msk"),
    ]
    for answer in answers:
        assert answer.status_code == 200
        text = answer.text
        assert storage not in text and "_path\"" not in text.replace("room_path", "") and "\"path\"" not in text
    kits = answers[0].json()["kits"]
    assert kits and all(kit["poster_url"].startswith("/creatives_static/") for kit in kits)
    assert all(story["url"].startswith("/creatives_static/") for story in answers[2].json()["stories"])
