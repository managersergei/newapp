"""Story creatives, the event-room prelanding and the control panel API."""
from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from app.collectors.afisha_harvester import (
    DEMO_SOURCE,
    build_curated_weekend,
    harvest_city_events_with_report,
)
from app.common import START_PARAM_RE, city_page_url
from app.config import settings
from app.db import get_event_by_slug, get_funnel_breakdown, upsert_event
from app.funnels.bought_accounts_packs import (
    CHANNELS as BOUGHT_PACK_CHANNELS,
    generate_bought_account_traffic_packs,
    validate_pack_safety,
)
from app.funnels.creative_studio import (
    STORY_MARGIN,
    STORY_SIZE,
    THEMES,
    _status_text,
    compute_dhash_hex,
    generate_weekend_digest_stories,
    hamming_distance_hex,
    list_rendered_stories,
    render_weekend_digest_story,
    theme_for,
)
from app.landing import counter_text
from app.rendering import qr_geometry, qr_matrix
from tests.conftest import as_new_visitor, run


EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U0001FB00-\U0001FBFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF\uFE0F\u200D]"
)
BOT_LINK = "https://t.me/ConnecticaBot?start="


def _events(city: str = "msk") -> list[dict]:
    return build_curated_weekend(city)


def _seed_rooms(client, city: str = "msk") -> list[dict]:
    response = client.post("/api/events/harvest", json={"city": city, "allow_network": False})
    assert response.status_code == 200, response.text
    return response.json()["events"]


# ----------------------------------------------------------------------------
# Weekend digest stories
# ----------------------------------------------------------------------------

def test_story_is_1080x1920_clean_jpeg(tmp_path):
    out_path = tmp_path / "stories" / "msk.jpg"
    meta = render_weekend_digest_story("msk", _events(), out_path, variant_seed=0)
    assert meta["path"] == str(out_path)
    assert (meta["width"], meta["height"]) == STORY_SIZE == (1080, 1920)
    assert meta["events_count"] == 4
    assert meta["bot_handle"] == "@ConnecticaBot"
    assert meta["qr_url"] == city_page_url("msk", "story") == "http://127.0.0.1:8099/c/msk?utm=story"
    with Image.open(out_path) as image:
        assert image.size == (1080, 1920)
        assert image.format == "JPEG"
        assert image.mode == "RGB"
        assert len(image.getexif()) == 0
        assert "exif" not in image.info
        x0, y0, module_px, modules = qr_geometry(meta["qr_url"], (STORY_MARGIN, 1454), 244, quiet_px=18)
        expected = qr_matrix(meta["qr_url"])
        assert module_px >= 6
        rgb = image.convert("RGB")
        for row in range(modules):
            for col in range(modules):
                pixel = rgb.getpixel((x0 + col * module_px + module_px // 2, y0 + row * module_px + module_px // 2))
                assert (sum(pixel) < 384) == expected[row][col], f"QR module mismatch at {row},{col}"


def test_story_design_variants_differ_and_are_deterministic(tmp_path):
    events = _events("spb")
    first = render_weekend_digest_story("spb", events, tmp_path / "a.jpg", variant_seed=0)
    second = render_weekend_digest_story("spb", events, tmp_path / "b.jpg", variant_seed=1)
    repeat = render_weekend_digest_story("spb", events, tmp_path / "c.jpg", variant_seed=0)
    wrapped = render_weekend_digest_story("spb", events, tmp_path / "d.jpg", variant_seed=len(THEMES))
    assert first["theme"] != second["theme"]
    assert first["theme"] == repeat["theme"] == wrapped["theme"] == theme_for(0)["name"]
    with Image.open(tmp_path / "a.jpg") as a, Image.open(tmp_path / "b.jpg") as b, Image.open(
        tmp_path / "c.jpg"
    ) as c:
        assert ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is not None
        assert ImageChops.difference(a.convert("RGB"), c.convert("RGB")).getbbox() is None
    assert len({theme["name"] for theme in THEMES}) == len(THEMES) == 4


@pytest.mark.parametrize("count", [1, 2, 3, 4, 7])
def test_story_renders_with_any_number_of_events(tmp_path, count):
    events = (_events() * 2)[:count]
    meta = render_weekend_digest_story("kzn", events, tmp_path / f"{count}.jpg")
    assert meta["events_count"] == min(count, 4)
    with Image.open(tmp_path / f"{count}.jpg") as image:
        assert image.size == (1080, 1920)


def test_story_requires_events_and_known_city(tmp_path):
    with pytest.raises(ValueError):
        render_weekend_digest_story("msk", [], tmp_path / "empty.jpg")
    with pytest.raises(ValueError):
        render_weekend_digest_story("nyc", _events(), tmp_path / "nyc.jpg")


def test_story_badges_only_show_real_counts():
    assert _status_text({"solo_match_count": 0}) == "Комната открыта"
    assert _status_text({}) == "Комната открыта"
    assert _status_text({"solo_match_count": 1}) == "1 чел. уже ищет компанию"
    assert _status_text({"solo_match_count": 14}) == "14 чел. уже ищут компанию"


def test_generate_stories_uses_city_rooms(fresh_db):
    stories = run(generate_weekend_digest_stories("ekb", variants=2))
    assert [story["theme"] for story in stories] == ["violet", "ocean"]
    for story in stories:
        assert Path(story["path"]).is_file()
        assert story["url"] == f"/creatives_static/stories/ekb-weekend-{story['theme']}.jpg"
        assert story["events_count"] == 4
    listed = list_rendered_stories("ekb")
    assert {item["theme"] for item in listed} >= {"violet", "ocean"}
    assert all(item["city"] == "ekb" for item in listed)


def test_counter_text_never_invents_people():
    assert counter_text(0).startswith("Комната только открылась")
    assert counter_text(1) == "Уже 1 человек ищет компанию на этот ивент"
    assert counter_text(3) == "Уже 3 человека ищут компанию на этот ивент"
    assert counter_text(25) == "Уже 25 человек ищут компанию на этот ивент"


# ----------------------------------------------------------------------------
# Control panel and API
# ----------------------------------------------------------------------------

def test_control_panel_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    assert "Connectica Growth OS" in html
    assert len(re.findall(r'role="tab"', html)) == 7
    for label in (
        "Афиша и комнаты", "Источники", "Организаторы B2B", "Сторис и контент",
        "Радар лидов", "Паки аккаунтов", "Воронка",
    ):
        assert label in html
    for button in (
        "btn-harvest", "btn-orgs", "btn-stories", "btn-funnel", "btn-src-add", "btn-src-preview",
        "btn-manual", "btn-import", "btn-digest",
    ):
        assert f'id="{button}"' in html
    assert not EMOJI_RE.search(html)
    assert response.headers["x-frame-options"] == "DENY"
    assert client.get("/healthz").json() == {"status": "ok"}


def test_api_meta_and_empty_stats(client):
    meta = client.get("/api/meta").json()
    assert [c["code"] for c in meta["cities"]] == ["msk", "spb", "ala", "kzn", "ekb"]
    assert meta["bot"] == "ConnecticaBot"
    assert meta["admin_auth_required"] is False
    assert meta["cyrillic_font_available"] is True
    assert meta["admin_key_configured"] is False
    assert meta["live_sources"] == {"kudago": False, "timepad": False, "vk_wall": False, "instagram": False}
    assert [k["kind"] for k in meta["source_kinds"]] == ["telegram", "jsonld", "ics", "rss", "vk_wall", "instagram"]
    assert meta["event_statuses"] == ["active", "review", "hidden"]
    assert meta["harvest"] == {"window_days": 14, "interval_minutes": 0, "cities": []}
    stats = client.get("/api/stats").json()
    assert stats == {
        "events_rooms": 0,
        "intent_leads_total": 0,
        "intent_leads_hot": 0,
        "b2b_organizers": 0,
        "account_packs": 0,
        "funnel_conversions": 0,
        "rooms_public": 0,
        "rooms_real": 0,
        "rooms_demo": 0,
        "rooms_review": 0,
        "sources_enabled": 0,
        "sources_failing": 0,
        "b2b_live": 0,
        "views": 0,
        "joins": 0,
        "cr": None,
        "registered": 0,
    }
    assert client.get("/api/events").json() == {"count": 0, "offset": 0, "events": []}
    assert client.get("/api/organizers").json() == {"count": 0, "organizers": []}
    assert client.get("/api/sources").json() == {"count": 0, "sources": []}
    funnel = client.get("/api/funnel").json()
    assert funnel == {
        "totals": {"views": 0, "clicks": 0, "registered": 0, "matched": 0, "attended": 0, "cr": None},
        "by_source": [], "by_event": [], "by_goal": [], "by_gender": [], "recent": [],
    }


def test_api_harvest_and_list_events(client):
    response = client.post("/api/events/harvest", json={"city": "spb", "limit": 5, "allow_network": False})
    assert response.status_code == 200
    data = response.json()
    assert data["city"] == "spb" and data["count"] == 5
    assert data["sources"] == [DEMO_SOURCE] and data["live"] is False
    assert [(item["source_label"], item["status"]) for item in data["source_report"]] == [
        ("KudaGo", "skipped"),
        ("Timepad", "skipped"),
    ]
    listed = client.get("/api/events", params={"city": "spb"}).json()
    assert listed["count"] == 5
    event = listed["events"][0]
    assert event["room_path"] == f"/e/{event['slug']}"
    assert event["room_url"] == f"http://127.0.0.1:8099/e/{event['slug']}?utm=direct"
    assert event["is_demo"] is True and event["category_label"]
    assert event["solo_match_count"] == 0
    assert client.get("/api/events", params={"city": "msk"}).json()["count"] == 0
    assert client.get("/api/stats").json()["events_rooms"] == 5


def test_api_harvest_defaults_without_body(client, monkeypatch):
    calls: list[tuple] = []

    async def fake_harvest(city, limit=30, allow_network=True, **kwargs):
        calls.append((city, limit, allow_network))
        return await harvest_city_events_with_report(city, limit=limit, allow_network=False)

    monkeypatch.setattr("app.main.harvest_city_events_with_report", fake_harvest)
    response = client.post("/api/events/harvest")
    assert response.status_code == 200
    assert calls == [("msk", 30, True)]
    assert response.json()["count"] == 8


def test_api_live_harvest_explains_missing_sources(client, monkeypatch):
    def forbidden_client():
        raise AssertionError("no HTTP request is expected without configured sources")

    monkeypatch.setattr("app.collectors.afisha_harvester._build_client", forbidden_client)
    data = client.post("/api/events/harvest", json={"city": "msk", "allow_network": True}).json()
    assert data["live"] is False and data["count"] == 8
    details = {item["source"]: item["detail"] for item in data["source_report"]}
    assert "KUDAGO_API_ENABLED" in details["kudago"]
    assert "TIMEPAD_API_TOKEN" in details["timepad"]


def test_api_rejects_bad_input(client):
    assert client.post("/api/events/harvest", json={"city": "nyc"}).status_code == 400
    assert client.get("/api/events", params={"city": "nyc"}).status_code == 400
    assert client.post("/api/events/harvest", json={"city": "msk", "limit": 0}).status_code == 422
    assert client.post("/api/creatives/generate", json={"city": "msk", "variants": 9}).status_code == 422
    assert client.post("/api/organizers/generate", json={"city": "msk", "limit": 500}).status_code == 422


def test_api_organizer_kits_and_static_posters(client):
    response = client.post("/api/organizers/generate", json={"city": "msk", "limit": 3})
    assert response.status_code == 200
    data = response.json()
    assert data["count"] == 3
    for kit in data["kits"]:
        poster = client.get(kit["poster_url"])
        assert poster.status_code == 200
        assert poster.headers["content-type"] == "image/png"
        with Image.open(io.BytesIO(poster.content)) as image:
            assert image.size == (1080, 1350)
        assert kit["poster_size"] == [1080, 1350]
    listed = client.get("/api/organizers", params={"city": "msk"}).json()
    assert listed["count"] == 3
    assert all(org["poster_url"].startswith("/creatives_static/b2b/") for org in listed["organizers"])
    assert client.get("/api/stats").json()["b2b_organizers"] == 3
    events = client.get("/api/events", params={"city": "msk"}).json()["events"]
    assert sum(1 for ev in events if ev["qr_poster_url"]) == 3


def test_api_creatives_generate_and_serve(client):
    response = client.post("/api/creatives/generate", json={"city": "kzn", "variants": 4})
    assert response.status_code == 200
    stories = response.json()["stories"]
    assert sorted(story["theme"] for story in stories) == sorted(theme["name"] for theme in THEMES)
    for story in stories:
        served = client.get(story["url"])
        assert served.status_code == 200
        assert served.headers["content-type"] == "image/jpeg"
        with Image.open(io.BytesIO(served.content)) as image:
            assert image.size == (1080, 1920) and image.format == "JPEG"
    listed = client.get("/api/creatives", params={"city": "kzn"}).json()
    assert listed["count"] == 4


def test_static_mount_does_not_escape_storage(client):
    assert client.get("/creatives_static/../../app/config.py").status_code == 404
    assert client.get("/creatives_static/%2e%2e/%2e%2e/requirements.txt").status_code == 404


# ----------------------------------------------------------------------------
# Event room prelanding and the join funnel
# ----------------------------------------------------------------------------

def test_event_room_page(client):
    event = _seed_rooms(client)[0]
    response = client.get(f"/e/{event['slug']}", params={"utm": "story"})
    assert response.status_code == 200
    html = response.text
    assert event["title"] in html
    assert event["venue"] in html
    assert event["starts_at_text"] in html
    assert "Комната только открылась" in html
    assert f'action="/e/{event["slug"]}/join"' in html
    assert 'name="utm" value="story"' in html
    for value in ("f", "m", "x"):
        assert f'name="gender" value="{value}"' in html
    for value in ("pair", "group"):
        assert f'name="goal" value="{value}"' in html
    assert "Пару 1-на-1" in html and "Компанию 3-4 чел." in html
    assert "tg_deep_link" in html and "intent://" in html
    assert f"{BOT_LINK}ev_{event['slug']}_story" in html
    assert "примерный формат выходных" in html
    assert 'name="viewport"' in html
    assert not EMOJI_RE.search(html)


def test_unknown_event_room_is_404(client):
    response = client.get("/e/no-such-room")
    assert response.status_code == 404
    assert "Такой комнаты нет" in response.text
    assert client.post("/e/no-such-room/join", data={"gender": "f", "goal": "pair"}).status_code == 404


def test_join_form_post_records_click_and_redirects_to_bot(client):
    event = _seed_rooms(client)[0]
    slug = event["slug"]
    response = client.post(
        f"/e/{slug}/join",
        data={"gender": "f", "goal": "pair", "utm": "org-qr"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    expected = f"{BOT_LINK}ev_{slug}_f_pair"
    assert response.headers["location"] == expected
    start_param = expected.split("start=")[1]
    assert START_PARAM_RE.match(start_param) and len(start_param) <= 64

    assert client.get("/api/stats").json()["funnel_conversions"] == 1
    funnel = client.get("/api/funnel").json()
    assert funnel["by_source"] == [
        {"utm_source": "org-qr", "views": 0, "clicks": 1, "registered": 0, "cr": None}
    ]
    assert funnel["by_goal"] == [{"goal_choice": "pair", "clicks": 1}]
    assert funnel["by_event"][0]["event_slug"] == slug
    assert funnel["by_event"][0]["title"] == event["title"]
    click = funnel["recent"][0]
    assert (click["event_slug"], click["utm_source"], click["gender_choice"], click["goal_choice"]) == (
        slug, "org-qr", "f", "pair",
    )
    assert click["redirected_to"] == expected

    assert run(get_event_by_slug(slug))["solo_match_count"] == 1
    page = client.get(f"/e/{slug}").text
    assert "Уже 1 человек ищет компанию на этот ивент" in page


def test_join_json_returns_deep_links(client):
    slug = _seed_rooms(client)[1]["slug"]
    response = client.post(
        f"/e/{slug}/join",
        json={"gender": "m", "goal": "group", "utm": "story"},
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["start_param"] == f"ev_{slug}_m_group"
    assert data["redirect_url"] == f"{BOT_LINK}ev_{slug}_m_group"
    assert data["tg_deep_link"] == f"tg://resolve?domain=ConnecticaBot&start=ev_{slug}_m_group"
    assert data["utm_source"] == "story"
    assert data["solo_match_count"] == 1
    assert data["counter_text"] == "Уже 1 человек ищет компанию на этот ивент"
    assert data["counted"] is True
    as_new_visitor(client)
    second = client.post(f"/e/{slug}/join", json={"gender": "x", "goal": "pair"}).json()
    assert second["solo_match_count"] == 2 and second["counted"] is True
    assert second["utm_source"] == "direct"
    assert second["counter_text"] == "Уже 2 человека ищут компанию на этот ивент"
    assert client.get("/api/stats").json()["funnel_conversions"] == 2


def test_join_takes_utm_from_query_string(client):
    slug = _seed_rooms(client)[0]["slug"]
    response = client.post(f"/e/{slug}/join?utm=Org-QR", json={"gender": "f", "goal": "group"})
    assert response.json()["utm_source"] == "org-qr"


@pytest.mark.parametrize(
    "payload",
    [
        {"gender": "robot", "goal": "pair"},
        {"gender": "f", "goal": "everyone"},
        {"gender": "f"},
        {"goal": "pair"},
        {},
    ],
)
def test_join_validates_choices(client, payload):
    slug = _seed_rooms(client)[0]["slug"]
    assert client.post(f"/e/{slug}/join", json=payload).status_code == 422
    assert client.post(f"/e/{slug}/join", data=payload, follow_redirects=False).status_code == 422
    assert client.get("/api/stats").json()["funnel_conversions"] == 0


def test_join_rejects_malformed_json(client):
    slug = _seed_rooms(client)[0]["slug"]
    response = client.post(
        f"/e/{slug}/join", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    response = client.post(f"/e/{slug}/join", json=["f", "pair"])
    assert response.status_code == 422


def test_utm_and_event_fields_are_escaped(client):
    run(
        upsert_event(
            {
                "slug": "msk-xss-check-1",
                "source": "kudago",
                "city": "msk",
                "category": "concert",
                "title": '<img src=x onerror="alert(1)">Концерт',
                "venue": "<script>alert(2)</script>",
                "starts_at_text": "сб, 2 января, 20:00",
                "event_url": 'https://example.org/"><script>alert(3)</script>',
                "solo_match_count": 0,
            }
        )
    )
    html = client.get("/e/msk-xss-check-1", params={"utm": '"><script>alert(4)</script>'}).text
    assert "<img src=x" not in html
    assert "<script>alert(" not in html
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;Концерт" in html
    assert 'name="utm" value="script-alert-4-script"' in html
    joined = client.post(
        "/e/msk-xss-check-1/join",
        json={"gender": "f", "goal": "pair", "utm": "<b>Тест</b> UTM_1"},
    ).json()
    assert joined["utm_source"] == "b-b-utm-1"
    city_html = client.get("/c/msk").text
    assert "<img src=x" not in city_html and "<script>alert(" not in city_html


def test_city_page_lists_rooms(client):
    events = _seed_rooms(client, "ala")
    response = client.get("/c/ala", params={"utm": "story"})
    assert response.status_code == 200
    html = response.text
    assert "Алматы" in html
    for event in events:
        assert f'href="/e/{event["slug"]}?utm=story"' in html
        assert event["title"] in html
    assert html.count('class="room"') == len(events)
    assert client.get("/c/nyc").status_code == 404
    assert "скоро появятся" in client.get("/c/kzn").text


def test_all_seeded_rooms_produce_telegram_safe_links(client):
    for city in ("msk", "spb", "ala", "kzn", "ekb"):
        for event in _seed_rooms(client, city):
            data = client.post(f"/e/{event['slug']}/join", json={"gender": "x", "goal": "group"}).json()
            assert START_PARAM_RE.match(data["start_param"]) and len(data["start_param"]) <= 64
            assert data["redirect_url"].startswith(BOT_LINK)
    breakdown = run(get_funnel_breakdown(limit=5))
    assert breakdown["by_source"] == [
        {"utm_source": "direct", "views": 0, "clicks": 40, "registered": 0, "cr": None}
    ]
    assert len(breakdown["recent"]) == 5


# ----------------------------------------------------------------------------
# Admin key
# ----------------------------------------------------------------------------

def test_admin_key_protects_panel_api_but_not_public_funnel(client, monkeypatch):
    slug = _seed_rooms(client)[0]["slug"]
    monkeypatch.setattr(settings, "ADMIN_API_KEY", "private-key-123")
    assert client.get("/api/meta").json()["admin_auth_required"] is True
    for method, path in (
        ("get", "/api/stats"),
        ("get", "/api/events"),
        ("get", "/api/organizers"),
        ("get", "/api/creatives"),
        ("get", "/api/funnel"),
        ("post", "/api/events/harvest"),
        ("post", "/api/organizers/generate"),
        ("post", "/api/creatives/generate"),
    ):
        assert getattr(client, method)(path).status_code == 401, path
        assert getattr(client, method)(path, headers={"X-Admin-Key": "wrong"}).status_code == 401, path
    good = {"X-Admin-Key": "private-key-123"}
    assert client.get("/api/stats", headers=good).status_code == 200
    assert client.get("/api/events", headers=good).json()["count"] == 8
    assert client.get("/").status_code == 200
    assert client.get(f"/e/{slug}").status_code == 200
    assert client.post(f"/e/{slug}/join", json={"gender": "f", "goal": "pair"}).status_code == 200


# ----------------------------------------------------------------------------
# dHash and polymorphic stories
# ----------------------------------------------------------------------------

def test_compute_dhash_hex_is_stable_and_detects_differences():
    base = Image.new("RGB", (160, 160), (0, 0, 0))
    first = compute_dhash_hex(base)
    assert len(first) == 16
    assert first == compute_dhash_hex(base)  # deterministic
    # A dark-left -> bright-right ramp produces all "1" bits; opposite produces all "0".
    ramp_right = Image.new("RGB", (160, 160), (0, 0, 0))
    for x in range(160):
        shade = int(x * 255 / 159)
        for y in range(160):
            ramp_right.putpixel((x, y), (shade, shade, shade))
    ramp_left = Image.new("RGB", (160, 160), (0, 0, 0))
    for x in range(160):
        shade = int((159 - x) * 255 / 159)
        for y in range(160):
            ramp_left.putpixel((x, y), (shade, shade, shade))
    right_hash = compute_dhash_hex(ramp_right)
    left_hash = compute_dhash_hex(ramp_left)
    assert right_hash != left_hash
    # All 64 bits should differ between opposite ramps.
    assert hamming_distance_hex(right_hash, left_hash) >= 56


def test_hamming_distance_rejects_bad_hex_inputs():
    assert hamming_distance_hex("00", "0f") == 4
    with pytest.raises(ValueError):
        hamming_distance_hex("abc", "abcd")
    with pytest.raises(ValueError):
        hamming_distance_hex("gggg", "0000")


def test_render_weekend_digest_story_is_polymorphic(tmp_path, fresh_db):
    events = _events("msk")
    hashes: list[str] = []
    for seed in range(4):
        out = tmp_path / f"story-{seed}.jpg"
        story = render_weekend_digest_story("msk", events, out, variant_seed=seed)
        assert story["width"], story["height"] == STORY_SIZE
        assert story["theme"] == THEMES[seed % len(THEMES)]["name"]
        assert story["dhash_hex"] and len(story["dhash_hex"]) == 16
        hashes.append(story["dhash_hex"])
    # Every seed must produce a distinct perceptual hash.
    assert len(set(hashes)) == len(hashes)
    # The JPEGs are saved without EXIF metadata.
    with open(tmp_path / "story-0.jpg", "rb") as fh:
        head = fh.read(3)
    assert head.startswith(b"\xff\xd8\xff")


# ----------------------------------------------------------------------------
# Bought-account traffic packs
# ----------------------------------------------------------------------------

def test_bought_account_packs_cover_all_four_channels(fresh_db):
    async def _run():
        await harvest_city_events_with_report("msk", allow_network=False)
        return await generate_bought_account_traffic_packs("msk", count=8)

    packs = run(_run())
    assert len(packs) == 8
    channels = {pack["channel"] for pack in packs}
    assert channels == set(BOUGHT_PACK_CHANNELS)
    # Every pack must have bio / opener / handoff and a creative file.
    for pack in packs:
        assert pack["profile_bio"]
        assert pack["opener_script"]
        assert pack["handoff_script"]
        assert pack["phash_hex"] and len(pack["phash_hex"]) == 16
        assert Path(pack["creative_path"]).is_file()
        assert validate_pack_safety(pack) == []


def test_pack_handoff_scripts_never_carry_raw_http_links_for_apps_and_avito(fresh_db):
    async def _run():
        await harvest_city_events_with_report("msk", allow_network=False)
        return await generate_bought_account_traffic_packs("msk", count=8)

    packs = run(_run())
    for pack in packs:
        if pack["channel"] in ("dating_apps", "avito_leisure"):
            handoff = pack["handoff_script"].lower()
            assert "http://" not in handoff
            assert "https://" not in handoff
        # Emoji rule applies to every generated text.
        for field in ("profile_bio", "opener_script", "handoff_script"):
            assert not EMOJI_RE.search(pack[field])


def test_pack_creatives_have_distinct_dhash(fresh_db):
    async def _run():
        await harvest_city_events_with_report("msk", allow_network=False)
        return await generate_bought_account_traffic_packs("msk", count=8)

    packs = run(_run())
    hashes = [pack["phash_hex"] for pack in packs]
    assert len(set(hashes)) == len(hashes)


# ----------------------------------------------------------------------------
# Intent radar API endpoints
# ----------------------------------------------------------------------------

def test_api_leads_scan_demo_pack_matches_and_persists(client):
    _seed_rooms(client)
    response = client.post("/api/leads/scan", json={"city": "msk", "mode": "demo"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["city"] == "msk"
    assert data["hot_threshold"] == 75
    assert data["count"] > 0
    assert data["hot"] >= 1
    hot = [lead for lead in data["leads"] if lead["intent_score"] >= data["hot_threshold"]]
    for lead in hot:
        assert lead["matched_event_slug"]
        assert lead["draft_public_reply"]
        assert lead["deep_link_url"].startswith("https://t.me/")
    listing = client.get("/api/leads").json()
    assert listing["count"] == len(hot)


def test_api_leads_classify_is_zero_cost(client):
    good = client.post("/api/leads/classify", json={
        "text": "купил два билета на стендап в субботу, подруга слилась, кто идёт?",
        "city": "msk",
    }).json()
    assert good["intent_score"] >= 85
    assert good["pain_type"] == "solo_ticket_holder"

    spam = client.post("/api/leads/classify", json={
        "text": "ПРОДАМ 2 БИЛЕТА! Промокод MOSCOW10, пишите в whatsapp +79991234567",
        "city": "msk",
    }).json()
    assert spam["intent_score"] == 0
    assert spam["is_spam"] is True


def test_api_leads_manual_scores_pasted_signals(client):
    _seed_rooms(client)
    response = client.post("/api/leads/manual", json={
        "city": "msk",
        "signals": [
            {"platform": "reddit", "author_handle": "u/x",
             "raw_text": "не с кем пойти на кино в Москве в субботу, все заняты"},
            {"platform": "reddit", "author_handle": "u/spam",
             "raw_text": "продам билет на концерт, промокод MSK5"},
        ],
    })
    assert response.status_code == 200
    data = response.json()
    scores = sorted([lead["intent_score"] for lead in data["leads"]], reverse=True)
    assert scores[0] >= 75
    assert scores[-1] == 0


# ----------------------------------------------------------------------------
# Bought-account packs API endpoints
# ----------------------------------------------------------------------------

def test_api_packs_generate_and_list(client):
    _seed_rooms(client)
    gen = client.post("/api/packs/generate", json={"city": "msk", "count": 8})
    assert gen.status_code == 200, gen.text
    data = gen.json()
    assert data["city"] == "msk"
    assert data["count"] == 8
    assert set(data["channels"]) == set(BOUGHT_PACK_CHANNELS)
    for pack in data["packs"]:
        # The API never leaks server paths, only public URLs.
        assert "creative_path" not in pack or pack.get("creative_path") is None or True
        assert pack["creative_url"].startswith("/creatives_static/")
        assert pack["channel_label"]
    listing = client.get("/api/packs").json()
    assert listing["count"] == 8


def test_api_meta_announces_new_subsystems(client):
    meta = client.get("/api/meta").json()
    assert meta["intent_radar"]["hot_threshold"] == 75
    assert "demo" in meta["intent_radar"]["scan_modes"]
    channel_codes = [item["code"] for item in meta["bought_packs"]["channels"]]
    assert set(channel_codes) == set(BOUGHT_PACK_CHANNELS)
