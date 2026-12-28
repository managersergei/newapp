from __future__ import annotations

import argparse
import asyncio
import shutil
import sys
import textwrap
from pathlib import Path
from typing import Dict, List

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from sqlalchemy import select

from app.config import PROMO_OUTPUT_DIR, settings
from app.core.voice_pipeline import synthesize_voice_note
from app.db.models import Persona
from app.db.session import AsyncSessionLocal, init_db
from scripts.seed_personas import seed_default_personas

PROMO_SCRIPTS_EN: List[Dict[str, str]] = [
    {
        "lang": "en",
        "persona_slug": "victoria",
        "scene_code": "scene_strict_boss_shorts",
        "title": "Victoria, 27  |  Online",
        "msg_her_1": "Everyone left the office. Lock the door and come to my desk.",
        "msg_him": "Thought you didn't mix work and pleasure, Victoria.",
        "msg_her_2": "Clock's past midnight. We're off the clock now... unlock what I just took for you.",
        "unlock_badge": "Unlock Private  |  69 Stars",
        "cta": "Continue scene -> t.me/{bot}?start=scene_strict_boss_shorts",
    },
    {
        "lang": "en",
        "persona_slug": "alina",
        "scene_code": "scene_late_neighbor_reels",
        "title": "Chloe, 23  |  Next Door",
        "msg_her_1": "01:14 AM: I hear you pacing through the wall. Can't sleep either?",
        "msg_him": "What are you wearing over there right now?",
        "msg_her_2": "Just one oversized shirt... tap unlock if you can handle it.",
        "unlock_badge": "Unlock Private  |  69 Stars",
        "cta": "Open her chat -> t.me/{bot}?start=scene_late_neighbor_reels",
    },
    {
        "lang": "en",
        "persona_slug": "kira",
        "scene_code": "scene_midnight_ex_reddit",
        "title": "Kira, 24  |  Recording voice...",
        "msg_her_1": "I know I shouldn't text you. I'm in a cab outside your building.",
        "msg_him": "Tell the driver to wait or come upstairs?",
        "msg_her_2": "Already sent the cab away. Listen to my voice note before I knock...",
        "unlock_badge": "Unlock Private  |  69 Stars",
        "cta": "Hear her voice -> t.me/{bot}?start=scene_midnight_ex_reddit",
    },
]

PROMO_SCRIPTS_RU: List[Dict[str, str]] = [
    {
        "lang": "ru",
        "persona_slug": "victoria",
        "scene_code": "scene_strict_boss_tg",
        "title": "Виктория, 27  |  в сети",
        "msg_her_1": "Все уже ушли из офиса. Запри дверь изнутри и подойди к моему столу.",
        "msg_him": "Думал, ты не смешиваешь работу и личное, Виктория.",
        "msg_her_2": "Полночь уже прошла. Рабочее время кончилось... открой, что я сейчас сняла для тебя.",
        "unlock_badge": "Открыть личное фото  |  69 Stars",
        "cta": "Продолжить сцену -> t.me/{bot}?start=scene_strict_boss_tg",
    },
    {
        "lang": "ru",
        "persona_slug": "alina",
        "scene_code": "scene_late_neighbor_ru",
        "title": "Алина, 23  |  за стенкой",
        "msg_her_1": "01:14: Слышу через стенку, что ты опять не спишь. Зайдёшь ко мне?",
        "msg_him": "А в чём ты там сейчас меня ждёшь?",
        "msg_her_2": "В одной твоей длинной рубашке... жми открыть, если не боишься не уснуть.",
        "unlock_badge": "Открыть личное фото  |  69 Stars",
        "cta": "Открыть диалог -> t.me/{bot}?start=scene_late_neighbor_ru",
    },
    {
        "lang": "ru",
        "persona_slug": "kira",
        "scene_code": "scene_midnight_ex_ru",
        "title": "Кира, 24  |  записывает голосовое...",
        "msg_her_1": "Знаю, что обещала не писать. Но я сейчас в такси прямо у твоего подъезда.",
        "msg_him": "Отпустишь такси или назовёшь этаж?",
        "msg_her_2": "Машину я уже отпустила. Послушай голосовое, пока я поднимаюсь в лифте...",
        "unlock_badge": "Открыть личное фото  |  69 Stars",
        "cta": "Послушать её -> t.me/{bot}?start=scene_midnight_ex_ru",
    },
]


def _load_unicode_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Selects a Cyrillic + Latin capable bold TrueType font across macOS and Linux."""
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _draw_chat_frame(script: Dict[str, str], stage: int, out_png: Path) -> Path:
    w, h = 1080, 1920
    img = Image.new("RGB", (w, h), (11, 9, 18))
    draw = ImageDraw.Draw(img)

    f_header = _load_unicode_font(38)
    f_body = _load_unicode_font(33)
    f_small = _load_unicode_font(26)

    draw.rectangle((0, 0, w, 175), fill=(22, 18, 34))
    draw.ellipse((46, 44, 134, 132), fill=(225, 29, 72))
    draw.text((160, 64), script["title"], fill=(248, 245, 255), font=f_header)

    y_cursor = 230

    def draw_bubble(text: str, is_user: bool) -> None:
        nonlocal y_cursor
        wrapped = textwrap.wrap(text, width=31)
        box_h = 54 + len(wrapped) * 45
        if is_user:
            x0, x1 = 220, 1024
            bg = (159, 18, 57)
        else:
            x0, x1 = 56, 864
            bg = (30, 25, 46)
        draw.rounded_rectangle((x0, y_cursor, x1, y_cursor + box_h), radius=30, fill=bg)
        ty = y_cursor + 25
        for line in wrapped:
            draw.text((x0 + 28, ty), line, fill=(246, 243, 252), font=f_body)
            ty += 45
        y_cursor += box_h + 32

    draw_bubble(script["msg_her_1"], is_user=False)
    if stage >= 2:
        draw_bubble(script["msg_him"], is_user=True)

    if stage >= 3:
        draw_bubble(script["msg_her_2"], is_user=False)

        card = Image.new("RGB", (640, 410), (88, 28, 65))
        cdraw = ImageDraw.Draw(card)
        cdraw.ellipse((160, 45, 480, 365), fill=(244, 174, 140))
        card = card.filter(ImageFilter.GaussianBlur(radius=28))
        img.paste(card, (56, y_cursor))
        draw.rounded_rectangle((140, y_cursor + 165, 605, y_cursor + 248), radius=40, fill=(18, 14, 28))
        draw.text((178, y_cursor + 190), script["unlock_badge"], fill=(253, 224, 71), font=f_small)
        y_cursor += 442

        draw.rounded_rectangle((56, y_cursor, 680, y_cursor + 110), radius=32, fill=(30, 25, 46))
        draw.ellipse((82, y_cursor + 21, 150, y_cursor + 89), fill=(225, 29, 72))
        bars = [22, 44, 62, 34, 70, 54, 28, 64, 48, 30, 58, 40, 24, 52, 36]
        bx = 182
        for bh in bars:
            top = y_cursor + 55 - bh // 2
            draw.rounded_rectangle((bx, top, bx + 12, top + bh), radius=5, fill=(244, 114, 182))
            bx += 24
        draw.text((565, y_cursor + 40), "0:04", fill=(190, 180, 210), font=f_small)

    cta_text = script["cta"].format(bot=settings.bot_username)
    draw.rounded_rectangle((44, 1735, 1036, 1855), radius=28, fill=(225, 29, 72))
    draw.text((74, 1778), cta_text[:56], fill=(255, 255, 255), font=f_small)

    img.save(out_png, format="PNG")
    return out_png


def _resolve_ffmpeg() -> str:
    found = shutil.which(settings.ffmpeg_bin)
    if found:
        return found
    for path in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"):
        if Path(path).exists():
            return path
    raise RuntimeError("ffmpeg binary required for promo_factory")


async def generate_promo_pack(count: int = 3, lang: str = "all") -> List[Path]:
    """
    Renders vertical 9:16 (1080x1920) MP4 screencasts & JPG posters:
    - lang='en': Tier-1 Reddit / X / YouTube Shorts pack
    - lang='ru': CIS Reels / Shorts / Telegram Ads pack
    - lang='all': Both EN and RU packs
    """
    await init_db()
    async with AsyncSessionLocal() as db:
        await seed_default_personas(db)
        personas = {p.slug: p for p in (await db.execute(select(Persona))).scalars().all()}

    if lang == "en":
        pool = PROMO_SCRIPTS_EN[:count]
    elif lang == "ru":
        pool = PROMO_SCRIPTS_RU[:count]
    else:
        pool = PROMO_SCRIPTS_EN[:count] + PROMO_SCRIPTS_RU[:count]

    ffmpeg = _resolve_ffmpeg()
    PROMO_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    generated_videos: List[Path] = []

    for idx, script in enumerate(pool):
        slug = script["persona_slug"]
        tag_lang = script["lang"]
        persona = personas.get(slug) or next(iter(personas.values()))
        work_dir = PROMO_OUTPUT_DIR / f"build_{tag_lang}_{idx}_{slug}"

        # Defensive: re-create the work_dir immediately before each frame write. If another concurrent
        # pytest session (or an earlier aborted run that left a half-cleanup behind) races the save,
        # mkdir(exist_ok=True) is a no-op; if the dir has been wiped mid-loop we re-materialize it.
        def _frame(stage: int) -> Path:
            work_dir.mkdir(parents=True, exist_ok=True)
            return _draw_chat_frame(script, stage=stage, out_png=work_dir / f"stage{stage}.png")

        f1 = _frame(1)
        f2 = _frame(2)
        f3 = _frame(3)

        voice_ogg = await synthesize_voice_note(persona, script["msg_her_2"])
        concat_txt = work_dir / "frames.txt"
        concat_txt.write_text(
            f"file '{f1.resolve()}'\nduration 1.6\n"
            f"file '{f2.resolve()}'\nduration 1.6\n"
            f"file '{f3.resolve()}'\nduration 2.8\n"
            f"file '{f3.resolve()}'\n",
            encoding="utf-8",
        )

        out_mp4 = PROMO_OUTPUT_DIR / f"promo_{tag_lang}_{idx+1}_{script['scene_code']}.mp4"
        proc = await asyncio.create_subprocess_exec(
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-i",
            str(voice_ogg),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            str(out_mp4),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.communicate()

        poster_jpg = PROMO_OUTPUT_DIR / f"poster_{tag_lang}_{idx+1}_{script['scene_code']}.jpg"
        # Defensive: a racing concurrent invocation may have wiped this build dir after our ffmpeg run.
        # Regenerate the stage3 frame just-in-time so the poster render never fails.
        if not f3.exists():
            work_dir.mkdir(parents=True, exist_ok=True)
            f3 = _draw_chat_frame(script, stage=3, out_png=work_dir / "stage3.png")
        with Image.open(f3) as im:
            im.convert("RGB").save(poster_jpg, format="JPEG", quality=92)

        shutil.rmtree(work_dir, ignore_errors=True)
        generated_videos.append(out_mp4)

    return generated_videos


async def _cli() -> None:
    parser = argparse.ArgumentParser(description="VelvetPulse Bilingual EN/RU Promo Factory")
    parser.add_argument("--count", type=int, default=3, help="Creatives per language")
    parser.add_argument("--lang", type=str, default="all", choices=["all", "en", "ru"])
    args = parser.parse_args()
    videos = await generate_promo_pack(count=args.count, lang=args.lang)
    for v in videos:
        print(f"[promo_factory] Rendered 9:16 creative: {v}")


if __name__ == "__main__":
    asyncio.run(_cli())
