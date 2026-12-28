"""B2B partner kits for event organizers.

For every event room the engine prepares:
- a 1080x1350 poster with a QR code of the room (Stories of the organizer or a
  printed table tent), rendered with Pillow + qrcode, no EXIF and no emoji;
- an honest partnership pitch sent openly on behalf of the Connectica team.

`est_solo_guests` is a planning estimate based on a stated assumption, and the
pitch presents it as a hypothesis to be measured, never as a proven result.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from app.collectors.afisha_harvester import DEMO_SOURCE, harvest_city_events
from app.common import (
    CATEGORY_LABELS,
    city_name,
    normalize_city,
    room_url,
    storage_dir,
    storage_url,
)
from app.db import list_public_events, upsert_event, upsert_organizer_partner
from app.rendering import (
    draw_badge,
    draw_lines,
    draw_tracked_text,
    fit_text,
    gradient_canvas,
    line_height,
    load_font,
    paste_qr_panel,
    qr_geometry,
    save_clean,
    tracked_width,
    wrap_text,
)


POSTER_SIZE = (1080, 1350)
POSTER_MARGIN = 72
POSTER_QR_PANEL_XY = (POSTER_MARGIN, 742)
POSTER_QR_PANEL_SIZE = 440
POSTER_UTM = "org-qr"

HEADLINE_QUESTION = "ИДЕШЬ БЕЗ КОМПАНИИ?"
HEADLINE_ANSWER = "НАЙДИ ПАРУ НА ЭТОТ ИВЕНТ ЗА 2 МИНУТЫ"
FOOTER_SIGNATURE = "CONNECTICA \u2022 МЭТЧИНГ ПО МЕРОПРИЯТИЯМ"

# Typical hall size by format and the share of guests who would come alone.
# Both numbers are planning assumptions, shown to the organizer as such.
TYPICAL_CAPACITY = {
    "standup": 120,
    "concert": 400,
    "cinema": 150,
    "sport": 60,
    "art": 200,
    "boardgames": 40,
    "gastro": 50,
    "party": 300,
}
SOLO_SHARE_ASSUMPTION = 0.10

VENUE_TYPES = {
    "standup": "standup_club",
    "concert": "concert_venue",
    "cinema": "cinema",
    "sport": "sport_club",
    "art": "gallery",
    "boardgames": "boardgame_cafe",
    "gastro": "restaurant",
    "party": "bar_club",
}
VENUE_TYPE_LABELS = {
    "standup_club": "Стендап-клубы",
    "concert_venue": "Концертные площадки",
    "cinema": "Кинотеатры и киноклубы",
    "sport_club": "Беговые и спортивные клубы",
    "gallery": "Галереи и музеи",
    "boardgame_cafe": "Антикафе, квизы и клубы настольных игр",
    "restaurant": "Рестораны и гастропроекты",
    "bar_club": "Бары и клубы",
}

_BG_TOP = (18, 14, 40)
_BG_BOTTOM = (8, 8, 18)
_ACCENT = (255, 92, 122)
_ACCENT_SOFT = (124, 108, 255)
_TEXT = (255, 255, 255)
_TEXT_MUTED = (184, 186, 210)


def poster_qr_geometry(partner_url: str) -> tuple[int, int, int, int]:
    """`(x0, y0, module_px, modules)` of the QR code on the poster."""
    return qr_geometry(partner_url, POSTER_QR_PANEL_XY, POSTER_QR_PANEL_SIZE)


def estimate_solo_guests(event: dict[str, Any]) -> int:
    """Planning estimate of guests who would come alone if they had company."""
    capacity = TYPICAL_CAPACITY.get(str(event.get("category") or ""), 120)
    return max(4, int(round(capacity * SOLO_SHARE_ASSUMPTION)))


def render_organizer_qr_poster(event: dict[str, Any], partner_url: str, out_path: Path) -> str:
    """Render the 1080x1350 partner poster and return the saved file path."""
    width, height = POSTER_SIZE
    margin = POSTER_MARGIN
    content_width = width - margin * 2
    image = gradient_canvas(
        width,
        height,
        _BG_TOP,
        _BG_BOTTOM,
        glows=(
            (width * 0.92, height * 0.08, 620, _ACCENT_SOFT, 0.55),
            (width * 0.05, height * 0.62, 560, _ACCENT, 0.30),
        ),
    )
    draw = ImageDraw.Draw(image)

    brand_font = load_font(34, bold=True)
    draw_tracked_text(draw, (margin, 70), "CONNECTICA", brand_font, _TEXT, tracking=8)
    category_label = CATEGORY_LABELS.get(str(event.get("category") or ""), "Ивент").upper()
    badge_font = load_font(26, bold=True)
    badge_width = int(draw.textlength(category_label, font=badge_font)) + 44
    draw_badge(
        draw,
        (width - margin - badge_width, 62),
        category_label,
        badge_font,
        fill=(34, 30, 64),
        text_fill=_TEXT,
        outline=_ACCENT_SOFT,
    )

    y = 170
    title_font, title_lines = fit_text(
        draw, str(event.get("title") or "Ивент"), content_width, max_lines=2, start_size=60, min_size=40
    )
    y = draw_lines(draw, (margin, y), title_lines, title_font, _TEXT, spacing=10)
    meta_font = load_font(30, bold=False)
    meta_parts = [str(event.get("starts_at_text") or "").strip(), str(event.get("venue") or "").strip()]
    meta_text = "  |  ".join(part for part in meta_parts if part)
    if meta_text:
        meta_lines = wrap_text(draw, meta_text, meta_font, content_width, max_lines=2)
        y = draw_lines(draw, (margin, y + 10), meta_lines, meta_font, _TEXT_MUTED, spacing=8)

    draw.rounded_rectangle((margin, y + 22, margin + 120, y + 30), radius=4, fill=_ACCENT)

    y = max(y + 60, 420)
    question_font, question_lines = fit_text(
        draw, HEADLINE_QUESTION, content_width, max_lines=1, start_size=84, min_size=56
    )
    y = draw_lines(draw, (margin, y), question_lines, question_font, _ACCENT, spacing=8)
    answer_font, answer_lines = fit_text(
        draw, HEADLINE_ANSWER, content_width, max_lines=2, start_size=58, min_size=40
    )
    draw_lines(draw, (margin, y + 6), answer_lines, answer_font, _TEXT, spacing=10)

    paste_qr_panel(image, partner_url, POSTER_QR_PANEL_XY, POSTER_QR_PANEL_SIZE)

    steps_x = POSTER_QR_PANEL_XY[0] + POSTER_QR_PANEL_SIZE + 52
    steps_width = width - margin - steps_x
    step_num_font = load_font(34, bold=True)
    step_font = load_font(30, bold=False)
    steps = (
        "Наведи камеру на QR-код",
        "Выбери: пара или компания",
        "Познакомься до начала ивента",
    )
    step_y = POSTER_QR_PANEL_XY[1] + 18
    for index, step in enumerate(steps, start=1):
        circle = (steps_x, step_y, steps_x + 56, step_y + 56)
        draw.ellipse(circle, fill=_ACCENT)
        draw.text((steps_x + 28, step_y + 28), str(index), font=step_num_font, fill=_TEXT, anchor="mm")
        lines = wrap_text(draw, step, step_font, steps_width - 76, max_lines=2)
        bottom = draw_lines(draw, (steps_x + 76, step_y + 6), lines, step_font, _TEXT, spacing=6)
        step_y = max(bottom, step_y + 56) + 30

    free_font = load_font(26, bold=True)
    draw_badge(
        draw,
        (steps_x, POSTER_QR_PANEL_XY[1] + POSTER_QR_PANEL_SIZE - line_height(free_font) - 22),
        "БЕСПЛАТНО",
        free_font,
        fill=(34, 30, 64),
        text_fill=_TEXT,
        outline=_ACCENT,
    )

    footer_y = height - 118
    draw.line((margin, footer_y, width - margin, footer_y), fill=(70, 66, 110), width=2)
    footer_font = load_font(30, bold=True)
    footer_width = tracked_width(draw, FOOTER_SIGNATURE, footer_font, tracking=3)
    draw_tracked_text(
        draw, ((width - footer_width) // 2, footer_y + 32), FOOTER_SIGNATURE, footer_font, _TEXT, tracking=3
    )
    return save_clean(image, Path(out_path))


def build_b2b_pitch(event: dict[str, Any], partner_url: str, est_solo_guests: int, organizer_name: str) -> str:
    """Open partnership offer from the Connectica team to the organizer."""
    city = city_name(event.get("city") or "msk")
    greeting = f"Здравствуйте, команда «{organizer_name}»!" if organizer_name else "Здравствуйте!"
    capacity = TYPICAL_CAPACITY.get(str(event.get("category") or ""), 120)
    share_pct = int(round(SOLO_SHARE_ASSUMPTION * 100))
    lines = [
        greeting,
        "",
        "Пишем из Connectica: это сервис знакомств через реальные городские мероприятия. "
        "Люди выбирают конкретный ивент и находят пару или компанию, чтобы пойти вместе.",
        "",
        f"Мы открыли комнату для вашего события «{event.get('title', 'ваш ивент')}» "
        f"({event.get('starts_at_text', 'в ближайшие дни')}, {city}).",
        "",
        "Что предлагаем, бесплатно и без обязательств:",
        "1. Готовый постер 1080x1350 с QR-кодом комнаты: для ваших Stories и для печати на стойку или столик.",
        "2. Гость, которому не с кем пойти, сканирует код, за пару минут находит компанию и приходит, "
        "а не остаётся дома.",
        "3. После ивента присылаем статистику по вашему QR-коду: сколько человек открыли комнату и нажали "
        "«иду».",
        "",
        f"Наша рабочая гипотеза: для зала примерно на {capacity} мест около {share_pct}% гостей "
        f"готовы прийти, если найдут компанию. Это порядка {est_solo_guests} человек. "
        "Это оценка, а не обещание: точные цифры покажет первый совместный ивент.",
        "",
        f"Комната события: {partner_url}",
        "",
        "Если формат интересен, ответьте на это сообщение: пришлём постер в нужном размере и согласуем текст.",
        "Команда Connectica",
    ]
    return "\n".join(lines)


def _organizer_identity(event: dict[str, Any]) -> tuple[str, str, bool]:
    """Return `(organizer_name, contact_handle, is_template)` for an event."""
    name = str(event.get("organizer_name") or "").strip()
    contact = str(event.get("organizer_contact") or "").strip()
    if name:
        return name, contact, False
    venue_type = VENUE_TYPES.get(str(event.get("category") or ""), "event_space")
    label = VENUE_TYPE_LABELS.get(venue_type, "Организаторы мероприятий")
    is_demo = event.get("source") == DEMO_SOURCE
    suffix = " (шаблон питча)" if is_demo else ""
    return f"{label}: {city_name(event.get('city') or 'msk')}{suffix}", contact, True


async def generate_b2b_organizer_kits(city: str = "msk", limit: int = 6) -> list[dict[str, Any]]:
    """Render posters and pitches for the city's event rooms and store the partners."""
    city = normalize_city(city)
    limit = max(1, min(int(limit), 30))
    events = await list_public_events(city=city, limit=100)
    if not events:
        await harvest_city_events(city, allow_network=False)
        events = await list_public_events(city=city, limit=100)
    # Stable order (oldest room first) so repeated runs refresh the same kits.
    events = sorted(events, key=lambda ev: ev.get("id") or 0)
    out_dir = storage_dir() / "b2b"
    kits: list[dict[str, Any]] = []
    seen_organizers: set[str] = set()
    for event in events:
        if len(kits) >= limit:
            break
        organizer_name, contact, is_template = _organizer_identity(event)
        if organizer_name in seen_organizers:
            continue
        seen_organizers.add(organizer_name)
        partner_url = room_url(event["slug"], POSTER_UTM)
        # Pillow rendering is CPU-bound: keep the event loop free.
        poster_path = await asyncio.to_thread(
            render_organizer_qr_poster, event, partner_url, out_dir / f"{event['slug']}.png"
        )
        est_solo_guests = estimate_solo_guests(event)
        pitch = build_b2b_pitch(event, partner_url, est_solo_guests, "" if is_template else organizer_name)
        venue_type = VENUE_TYPES.get(str(event.get("category") or ""), "event_space")
        partner = {
            "city": city,
            "organizer_name": organizer_name,
            "venue_type": venue_type,
            "contact_handle": contact,
            "event_slug": event["slug"],
            "qr_poster_path": poster_path,
            "partner_link": partner_url,
            "b2b_pitch": pitch,
            "est_solo_guests": est_solo_guests,
            "status": "new",
        }
        partner_id = await upsert_organizer_partner(partner)
        # Pass the full row back: upsert_event overwrites text columns it is given.
        await upsert_event({**event, "qr_partner_path": poster_path})
        kits.append(
            {
                **partner,
                "id": partner_id,
                "event_title": event["title"],
                "is_template": is_template,
                "poster_url": storage_url(poster_path),
                "poster_size": list(Image.open(poster_path).size),
            }
        )
    return kits
