"""Weekend digest stories for the official Connectica channels.

Renders a vertical 1080x1920 creative "Куда не надо идти одному в эти выходные"
with 3-4 real event rooms of the city, a QR code of the city page and the bot
handle. `variant_seed` selects one of a few design themes, which is meant for
A/B testing of the brand creative on Connectica's own accounts.

Badges only show real numbers: an event with no joins yet is labelled as an
open room instead of getting an invented counter.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import secrets
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from app.collectors.afisha_harvester import harvest_city_events
from app.common import (
    CATEGORY_LABELS,
    bot_username,
    city_name,
    city_page_url,
    normalize_city,
    storage_dir,
    storage_url,
)
from app.db import list_public_events
from app.rendering import (
    draw_badge,
    draw_lines,
    draw_tracked_text,
    fit_text,
    gradient_canvas,
    line_height,
    load_font,
    paste_qr_panel,
    save_clean,
    wrap_text,
)


STORY_SIZE = (1080, 1920)
STORY_MARGIN = 72
STORY_UTM = "story"
OG_SIZE = (1200, 630)
MIN_EVENTS = 1
MAX_EVENTS = 4

HEADLINE_TOP = "КУДА НЕ НАДО ИДТИ"
HEADLINE_ACCENT = "ОДНОМУ"
HEADLINE_BOTTOM = "В ЭТИ ВЫХОДНЫЕ"

THEMES: tuple[dict[str, Any], ...] = (
    {
        "name": "violet",
        "bg_top": (22, 14, 48),
        "bg_bottom": (8, 8, 20),
        "accent": (255, 92, 122),
        "glow": (124, 108, 255),
        "card": (30, 26, 60),
        "card_outline": (70, 62, 128),
    },
    {
        "name": "ocean",
        "bg_top": (8, 28, 52),
        "bg_bottom": (6, 10, 22),
        "accent": (64, 214, 190),
        "glow": (52, 132, 255),
        "card": (16, 38, 66),
        "card_outline": (44, 86, 132),
    },
    {
        "name": "sunset",
        "bg_top": (58, 20, 34),
        "bg_bottom": (14, 8, 16),
        "accent": (255, 176, 64),
        "glow": (255, 98, 86),
        "card": (64, 30, 44),
        "card_outline": (124, 62, 78),
    },
    {
        "name": "forest",
        "bg_top": (12, 40, 34),
        "bg_bottom": (6, 12, 12),
        "accent": (196, 240, 96),
        "glow": (48, 176, 132),
        "card": (20, 52, 46),
        "card_outline": (52, 104, 90),
    },
)

_TEXT = (255, 255, 255)
_TEXT_MUTED = (190, 194, 214)
_DARK = (14, 14, 22)

DHASH_SIZE = 8


def compute_dhash_hex(img: Image.Image) -> str:
    """Perceptual difference hash (`dHash`) of an image as a 16-char hex string.

    Resizes the image to `(DHASH_SIZE + 1) x DHASH_SIZE` greyscale and compares
    neighbour pixels: 64 bits packed into 16 hex chars. Perceptually close
    pictures share a small Hamming distance.
    """
    if not isinstance(img, Image.Image):
        raise TypeError("compute_dhash_hex expects a PIL.Image.Image")
    grey = img.convert("L").resize((DHASH_SIZE + 1, DHASH_SIZE), Image.BILINEAR)
    arr = np.asarray(grey, dtype=np.int16)
    bits = (arr[:, 1:] > arr[:, :-1]).astype(np.uint8).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def hamming_distance_hex(h1: str, h2: str) -> int:
    """Hamming distance between two 16-char hex hashes; raises on bad input."""
    if not isinstance(h1, str) or not isinstance(h2, str):
        raise TypeError("hamming_distance_hex expects two hex strings")
    if len(h1) != len(h2):
        raise ValueError("Hex hashes must have the same length")
    try:
        return bin(int(h1, 16) ^ int(h2, 16)).count("1")
    except ValueError as exc:
        raise ValueError("Hex hashes must contain only hex digits") from exc


def theme_for(variant_seed: int) -> dict[str, Any]:
    return THEMES[int(variant_seed) % len(THEMES)]


def _status_text(event: dict[str, Any]) -> str:
    count = int(event.get("solo_match_count") or 0)
    if count > 0:
        short = "чел. уже ищут компанию" if count != 1 else "чел. уже ищет компанию"
        return f"{count} {short}"
    return "Комната открыта"


def render_weekend_digest_story(
    city: str,
    events: list[dict[str, Any]],
    out_path: Path,
    variant_seed: int = 0,
) -> dict[str, Any]:
    """Render the 1080x1920 weekend digest and return its metadata.

    `variant_seed` picks one of the colour themes and perturbs the glow
    positions, accent sizes and card corner radii, so different seeds produce
    pictures with distinct perceptual hashes while the layout stays legible.
    """
    city = normalize_city(city)
    picked = [ev for ev in events if ev.get("title")][:MAX_EVENTS]
    if len(picked) < MIN_EVENTS:
        raise ValueError("At least one event is required to render a weekend digest story")
    theme = theme_for(variant_seed)
    width, height = STORY_SIZE
    margin = STORY_MARGIN
    content_width = width - margin * 2
    accent = theme["accent"]

    # Seed-driven perturbations so each variant has a distinct perceptual hash.
    seed = int(variant_seed)
    glow1_x = width * (0.60 + ((seed * 7) % 35) / 100.0)
    glow1_y = height * (0.04 + ((seed * 11) % 18) / 100.0)
    glow2_x = width * (0.02 + ((seed * 13) % 36) / 100.0)
    glow2_y = height * (0.38 + ((seed * 17) % 24) / 100.0)
    glow_r = 560 + (seed * 37) % 240
    glow_mid_r = 500 + (seed * 23) % 220
    glow_mid_strength = 0.18 + ((seed * 19) % 24) / 100.0
    card_radius = 24 + (seed * 3) % 16
    accent_bar_w = 80 + (seed * 5) % 120
    card_shift = (seed * 9) % 34
    accent_stripe_h = 4 + (seed % 5)

    image = gradient_canvas(
        width,
        height,
        theme["bg_top"],
        theme["bg_bottom"],
        glows=(
            (glow1_x, glow1_y, glow_r, theme["glow"], 0.55),
            (glow2_x, glow2_y, glow_mid_r, accent, glow_mid_strength),
            (width * (0.82 + (seed % 7) / 100.0), height * 0.92, 640, theme["glow"], 0.30),
        ),
    )
    draw = ImageDraw.Draw(image)

    brand_font = load_font(34, bold=True)
    draw_tracked_text(draw, (margin, 226), "CONNECTICA", brand_font, _TEXT, tracking=8)
    city_label = city_name(city).upper()
    city_font = load_font(28, bold=True)
    city_badge_width = int(draw.textlength(city_label, font=city_font)) + 48
    draw_badge(
        draw,
        (width - margin - city_badge_width, 216),
        city_label,
        city_font,
        fill=theme["card"],
        text_fill=_TEXT,
        pad_x=24,
        outline=theme["card_outline"],
    )

    y = 306
    head_font, head_lines = fit_text(draw, HEADLINE_TOP, content_width, 1, start_size=86, min_size=60)
    y = draw_lines(draw, (margin, y), head_lines, head_font, _TEXT, spacing=4)
    accent_font = load_font(138, bold=True)
    draw.text((margin - 6, y - 10), HEADLINE_ACCENT, font=accent_font, fill=accent)
    y += line_height(accent_font) - 14
    y = draw_lines(draw, (margin, y), [HEADLINE_BOTTOM], head_font, _TEXT, spacing=4)
    sub_font = load_font(34, bold=False)
    y = draw_lines(
        draw,
        (margin, y + 8),
        wrap_text(draw, f"{city_name(city)}: выбери ивент и найди, с кем пойти", sub_font, content_width, 2),
        sub_font,
        _TEXT_MUTED,
        spacing=6,
    )

    cards_top = y + 28 + card_shift
    cards_bottom = 1424
    gap = 18 + (seed % 10)
    card_height = min(196, (cards_bottom - cards_top - gap * (len(picked) - 1)) // len(picked))
    meta_font = load_font(26, bold=False)
    tag_font = load_font(22, bold=True)
    num_font = load_font(44, bold=True)
    for index, event in enumerate(picked):
        top = cards_top + index * (card_height + gap)
        draw.rounded_rectangle(
            (margin, top, width - margin, top + card_height),
            radius=card_radius,
            fill=theme["card"],
            outline=theme["card_outline"],
            width=2,
        )
        draw.rounded_rectangle(
            (margin, top + 28, margin + 8, top + card_height - 28),
            radius=4, fill=accent,
        )
        draw.rounded_rectangle(
            (margin + 18, top + card_height - 16, margin + 18 + accent_bar_w,
             top + card_height - 16 + accent_stripe_h),
            radius=3, fill=accent,
        )
        draw.text((margin + 62, top + card_height // 2), str(index + 1), font=num_font, fill=accent, anchor="mm")
        text_x = margin + 116
        text_width_max = width - margin - text_x - 28
        category = CATEGORY_LABELS.get(str(event.get("category") or ""), "Ивент").upper()
        badge_y = top + 14
        right, badge_bottom = draw_badge(
            draw, (text_x, badge_y), category, tag_font, fill=accent, text_fill=_DARK, pad_x=16, pad_y=6
        )
        draw_badge(
            draw,
            (right + 12, badge_y),
            _status_text(event),
            tag_font,
            fill=theme["bg_bottom"],
            text_fill=_TEXT,
            pad_x=16,
            pad_y=6,
            outline=theme["card_outline"],
        )
        title_font, title_lines = fit_text(
            draw, str(event["title"]), text_width_max, max_lines=1, start_size=38, min_size=30, step=2
        )
        title_y = badge_bottom + 8
        draw_lines(draw, (text_x, title_y), title_lines, title_font, _TEXT, spacing=4)
        meta_parts = [str(event.get("starts_at_text") or "").strip(), str(event.get("venue") or "").strip()]
        meta_text = "  |  ".join(part for part in meta_parts if part)
        meta_lines = wrap_text(draw, meta_text, meta_font, text_width_max, max_lines=1)
        draw_lines(draw, (text_x, title_y + line_height(title_font) + 2), meta_lines, meta_font, _TEXT_MUTED)

    qr_size = 244
    qr_top = 1454
    qr_url = city_page_url(city, STORY_UTM)
    paste_qr_panel(image, qr_url, (margin, qr_top), qr_size, radius=28, quiet_px=18)
    cta_x = margin + qr_size + 40
    cta_width = width - margin - cta_x
    cta_font, cta_lines = fit_text(
        draw, "Комнаты всех ивентов выходных", cta_width, max_lines=2, start_size=44, min_size=32
    )
    cta_bottom = draw_lines(draw, (cta_x, qr_top + 8), cta_lines, cta_font, _TEXT, spacing=6)
    handle = f"@{bot_username()}"
    handle_font, handle_lines = fit_text(draw, handle, cta_width, 1, start_size=54, min_size=30)
    handle_bottom = draw_lines(draw, (cta_x, cta_bottom + 10), handle_lines, handle_font, accent)
    note_font = load_font(26, bold=False)
    draw_lines(
        draw,
        (cta_x, handle_bottom + 8),
        wrap_text(draw, "Наведи камеру на QR или найди бота в Telegram", note_font, cta_width, 2),
        note_font,
        _TEXT_MUTED,
        spacing=4,
    )

    dhash_hex = compute_dhash_hex(image)
    saved = save_clean(image, Path(out_path))
    return {
        "path": saved,
        "url": storage_url(saved),
        "width": width,
        "height": height,
        "city": city,
        "theme": theme["name"],
        "variant_seed": int(variant_seed),
        "events_count": len(picked),
        "event_slugs": [ev.get("slug", "") for ev in picked],
        "qr_url": qr_url,
        "bot_handle": handle,
        "dhash_hex": dhash_hex,
    }


async def generate_weekend_digest_stories(city: str = "msk", variants: int = 1) -> list[dict[str, Any]]:
    """Render up to `len(THEMES)` design variants of the weekend digest for a city."""
    city = normalize_city(city)
    variants = max(1, min(int(variants), len(THEMES)))
    events = await list_public_events(city=city, limit=40)
    if not events:
        await harvest_city_events(city, allow_network=False)
        events = await list_public_events(city=city, limit=40)
    if not events:
        # Late on Sunday the demo weekend is over and nothing else is open: there is nothing to draw.
        return []
    # Rooms with real joins first, then the soonest ones.
    events = sorted(
        events,
        key=lambda ev: (-int(ev.get("solo_match_count") or 0), ev.get("starts_at_ts") or 2**62, ev.get("id") or 0),
    )
    out_dir = storage_dir() / "stories"
    stories: list[dict[str, Any]] = []
    for seed in range(variants):
        theme = theme_for(seed)
        out_path = out_dir / f"{city}-weekend-{theme['name']}.jpg"
        # Pillow rendering is CPU-bound: keep the event loop free.
        stories.append(
            await asyncio.to_thread(render_weekend_digest_story, city, events, out_path, variant_seed=seed)
        )
    return stories


def render_room_og_image(event: dict[str, Any], out_path: Path) -> str:
    """1200x630 link preview of one room for messengers and social networks."""
    theme = THEMES[0]
    width, height = OG_SIZE
    margin = 64
    image = gradient_canvas(
        width,
        height,
        theme["bg_top"],
        theme["bg_bottom"],
        glows=(
            (width * 0.92, height * 0.05, 520, theme["glow"], 0.55),
            (width * 0.05, height * 0.95, 460, theme["accent"], 0.20),
        ),
    )
    draw = ImageDraw.Draw(image)
    draw_tracked_text(draw, (margin, 54), "CONNECTICA", load_font(30, bold=True), _TEXT, tracking=8)
    category = CATEGORY_LABELS.get(str(event.get("category") or ""), "Ивент").upper()
    tag_font = load_font(24, bold=True)
    tag_width = int(draw.textlength(category, font=tag_font)) + 44
    draw_badge(
        draw, (width - margin - tag_width, 46), category, tag_font,
        fill=theme["accent"], text_fill=_DARK, pad_x=22, pad_y=8,
    )
    title_font, title_lines = fit_text(
        draw, str(event.get("title") or "Ивент"), width - margin * 2, max_lines=3, start_size=72, min_size=44
    )
    y = draw_lines(draw, (margin, 150), title_lines, title_font, _TEXT, spacing=8)
    meta_font = load_font(32, bold=False)
    meta = "  |  ".join(
        part for part in (str(event.get("starts_at_text") or ""), str(event.get("venue") or "")) if part
    )
    y = draw_lines(
        draw, (margin, y + 18), wrap_text(draw, meta, meta_font, width - margin * 2, 2), meta_font, _TEXT_MUTED,
        spacing=6,
    )
    cta_font = load_font(38, bold=True)
    draw.rounded_rectangle((margin, height - 150, width - margin, height - 54), radius=28, fill=theme["card"],
                           outline=theme["card_outline"], width=2)
    draw.text((margin + 32, height - 102), "Найди, с кем пойти на этот ивент", font=cta_font,
              fill=theme["accent"], anchor="lm")
    return save_clean(image, Path(out_path))


async def ensure_room_og_image(event: dict[str, Any]) -> Path:
    """Render the preview once per version of the room and reuse the file afterwards.

    The file name carries a hash of what is drawn, so an edited title or a moved
    date gets a new picture. The picture is written under a temporary name and
    renamed: a parallel request never sees a half-written file.
    """
    drawn = "|".join(str(event.get(key) or "") for key in ("title", "starts_at_text", "venue", "category"))
    version = hashlib.sha1(drawn.encode("utf-8")).hexdigest()[:10]
    folder = storage_dir() / "og"
    out_path = folder / f"{event['slug']}-{version}.png"
    if not out_path.is_file():
        temp_path = folder / f".{event['slug']}-{version}-{secrets.token_hex(4)}.tmp.png"
        try:
            await asyncio.to_thread(render_room_og_image, event, temp_path)
            os.replace(temp_path, out_path)
        finally:
            temp_path.unlink(missing_ok=True)
        for stale in folder.glob(f"{event['slug']}-*.png"):
            if stale != out_path:
                stale.unlink(missing_ok=True)
    return out_path


def list_rendered_stories(city: str | None = None) -> list[dict[str, Any]]:
    """Stories already rendered to disk, newest first."""
    out_dir = storage_dir() / "stories"
    if not out_dir.is_dir():
        return []
    prefix = f"{normalize_city(city)}-" if city else ""
    files = [p for p in out_dir.glob("*.jpg") if p.name.startswith(prefix)]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    result: list[dict[str, Any]] = []
    for path in files:
        parts = path.stem.split("-")
        result.append(
            {
                "path": str(path),
                "url": storage_url(path),
                "city": parts[0],
                "theme": parts[-1],
                "updated_at": int(path.stat().st_mtime),
            }
        )
    return result
