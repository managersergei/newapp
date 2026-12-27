"""
Creative conveyor — produces the actual files a growth team posts.

Three outputs per scene × language:
  - 9:16 MP4 vertical video (reuses existing promo_factory.generate_promo_pack mechanics)
  - 360x360 circular video note (reuses app/core/video_note_pipeline.synthesize_video_note)
  - SFW poster + 3 caption variants + call-to-action URL + source_tag (RU+EN)

Everything lands under data/traffic_pack_week1/creatives/ by default, grouped by channel buckets:
  showcase/ (TG Showcase channel-safe)
  reddit/   (longer-copy, heavy on hook)
  x/        (short bold copy with bio link)
  shorts/   (TikTok / YouTube Shorts / Reels — vertical 9:16 MP4)

CLI:
  python -m traffic_infra.creative_engine.generator --out data/traffic_pack_week1/creatives --week 1
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from app.config import BASE_DIR, DATA_DIR, settings
from app.core.video_note_pipeline import synthesize_video_note
from app.db.models import Persona, Relationship
from scripts.promo_factory import generate_promo_pack

DEFAULT_OUT_DIR = DATA_DIR / "traffic_pack_week1" / "creatives"


@dataclass(frozen=True)
class CreativeScene:
    slug: str
    name: str
    hook_short_ru: str
    hook_short_en: str
    hook_long_ru: str
    hook_long_en: str
    cta_ru: str
    cta_en: str


SCENES: Tuple[CreativeScene, ...] = (
    CreativeScene(
        slug="strict_boss",
        name="Victoria",
        hook_short_ru="строгая начальница заперла дверь кабинета.",
        hook_short_en="she just locked the office door.",
        hook_long_ru="Ей 27, и сегодня она впервые позволила себе остаться с подчинённым наедине.",
        hook_long_en="She's 27 and tonight she let herself stay alone with him for the first time.",
        cta_ru="Ответить ей в Telegram →",
        cta_en="Reply inside Telegram →",
    ),
    CreativeScene(
        slug="late_neighbor",
        name="Alina",
        hook_short_ru="соседка в 2 часа ночи звонит в дверь.",
        hook_short_en="2 a.m. — the neighbor rings your door.",
        hook_long_ru="«У меня опять заело замок. Пусти на пару минут, обещаю.»",
        hook_long_en="\"My lock jammed again. Just let me in for a couple minutes, promise.\"",
        cta_ru="Открыть дверь в Telegram →",
        cta_en="Open the door in Telegram →",
    ),
    CreativeScene(
        slug="midnight_ex",
        name="Milena",
        hook_short_ru="ночной звонок от бывшей.",
        hook_short_en="a midnight call from his ex.",
        hook_long_ru="Знаешь, что страшнее всего в 3 ночи? Её «прости, я соскучилась».",
        hook_long_en="You know what hits hardest at 3 a.m.? Her \"sorry, I missed you\".",
        cta_ru="Ответить ей сейчас →",
        cta_en="Message her back →",
    ),
)

CHANNEL_BUCKETS = ("showcase", "reddit", "x", "shorts")


def _poster_src(slug: str, lang: str) -> Path:
    index_map = {
        ("strict_boss", "ru"): "poster_ru_4_scene_strict_boss_tg.jpg",
        ("strict_boss", "en"): "poster_en_1_scene_strict_boss_shorts.jpg",
        ("late_neighbor", "ru"): "poster_ru_5_scene_late_neighbor_ru.jpg",
        ("late_neighbor", "en"): "poster_en_2_scene_late_neighbor_reels.jpg",
        ("midnight_ex", "ru"): "poster_ru_6_scene_midnight_ex_ru.jpg",
        ("midnight_ex", "en"): "poster_en_3_scene_midnight_ex_reddit.jpg",
    }
    return DATA_DIR / "promo" / index_map[(slug, lang)]


def _video_src(slug: str, lang: str) -> Path:
    index_map = {
        ("strict_boss", "ru"): "promo_ru_4_scene_strict_boss_tg.mp4",
        ("strict_boss", "en"): "promo_en_1_scene_strict_boss_shorts.mp4",
        ("late_neighbor", "ru"): "promo_ru_5_scene_late_neighbor_ru.mp4",
        ("late_neighbor", "en"): "promo_en_2_scene_late_neighbor_reels.mp4",
        ("midnight_ex", "ru"): "promo_ru_6_scene_midnight_ex_ru.mp4",
        ("midnight_ex", "en"): "promo_en_3_scene_midnight_ex_reddit.mp4",
    }
    return DATA_DIR / "promo" / index_map[(slug, lang)]


def _deeplink(slug: str, source_tag: str, bot_username: Optional[str] = None) -> str:
    bot = bot_username or settings.bot_username
    safe_tag = "".join(c for c in source_tag if c.isalnum() or c in ("_", "-"))[:48] or "organic"
    return f"https://t.me/{bot}?start=scene_{slug}_{safe_tag}"


def _captions_for_channel(scene: CreativeScene, lang: str, channel: str, deep_url: str) -> List[str]:
    is_ru = lang == "ru"
    short = scene.hook_short_ru if is_ru else scene.hook_short_en
    long = scene.hook_long_ru if is_ru else scene.hook_long_en
    cta = scene.cta_ru if is_ru else scene.cta_en

    if channel == "showcase":
        if is_ru:
            return [
                f"{scene.name}: {short}\n\nприватный чат 1-на-1 — {cta}\n{deep_url}",
                f"{long}\n\n21+ · {cta}\n{deep_url}",
            ]
        return [
            f"{scene.name}: {short}\n\nDM her in private — {cta}\n{deep_url}",
            f"{long}\n\n21+ · {cta}\n{deep_url}",
        ]
    if channel == "reddit":
        if is_ru:
            return [
                f"[21+] {scene.name} — {short}\n\n{long}\n\nЯ сейчас с ней в Telegram, честно не могу оторваться. {deep_url}",
            ]
        return [
            f"[NSFW-adjacent] {scene.name} — {short}\n\n{long}\n\nI'm chatting with her inside Telegram right now, can't put the phone down. {deep_url}",
        ]
    if channel == "x":
        if is_ru:
            return [
                f"{scene.name}: {short} 🔞\n{deep_url}",
                f"{short}\nпривет из {scene.name.lower()}.\n{deep_url}",
            ]
        return [
            f"{scene.name}: {short} 🔞\n{deep_url}",
            f"POV: {short}\n{deep_url}",
        ]
    # shorts
    if is_ru:
        return [
            f"{short}\n\n{cta}\n(ссылка в описании → {deep_url})",
        ]
    return [
        f"{short}\n\n{cta}\n(link in bio → {deep_url})",
    ]


async def generate_creative_set(
    out_root: Path,
    scene: CreativeScene,
    lang: str,
    include_video_note: bool = True,
    source_tag_override: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Produce one scene's creatives for every channel bucket in RU or EN."""
    produced: Dict[str, List[str]] = {ch: [] for ch in CHANNEL_BUCKETS}

    poster_src = _poster_src(scene.slug, lang)
    video_src = _video_src(scene.slug, lang)

    for channel in CHANNEL_BUCKETS:
        ch_dir = out_root / channel / f"{scene.slug}_{lang}"
        ch_dir.mkdir(parents=True, exist_ok=True)

        if poster_src.exists():
            dst_p = ch_dir / "poster.jpg"
            shutil.copyfile(poster_src, dst_p)
            produced[channel].append(str(dst_p))

        if channel in ("shorts", "reddit", "x") and video_src.exists():
            dst_v = ch_dir / "video_9x16.mp4"
            shutil.copyfile(video_src, dst_v)
            produced[channel].append(str(dst_v))

        source_tag = source_tag_override or {
            "showcase": "showcase",
            "reddit": "reddit",
            "x": "x",
            "shorts": "shorts",
        }[channel]
        deep_url = _deeplink(scene.slug, source_tag)

        captions = _captions_for_channel(scene, lang, channel, deep_url)
        cap_path = ch_dir / "captions.txt"
        cap_path.write_text("\n\n---\n\n".join(captions), encoding="utf-8")
        produced[channel].append(str(cap_path))

        meta = {
            "scene_slug": scene.slug,
            "persona_name": scene.name,
            "lang": lang,
            "channel": channel,
            "deep_url": deep_url,
            "source_tag": source_tag,
            "variants": len(captions),
        }
        meta_path = ch_dir / "meta.json"
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        produced[channel].append(str(meta_path))

    # Optional 360x360 round video note (used in showcase channel and partner packs).
    if include_video_note and poster_src.exists():
        note_dir = out_root / "video_notes"
        note_dir.mkdir(parents=True, exist_ok=True)
        # Build a minimal synthetic Persona+Relationship so the pipeline doesn't need the DB.
        dummy_persona = Persona(
            slug=scene.slug,
            name_i18n={"ru": scene.name, "en": scene.name},
            tagline_i18n={},
            bio_i18n={},
            age=25,
            archetype="strict_boss",
            visual_dna="",
            system_prompt_ru="",
            system_prompt_en="",
            opening_scenes_json={},
            voice_style="warm_playful",
            preview_media_json={},
        )
        dummy_rel = Relationship(user_id=0, persona_id=0, intimacy_level=1, intimacy_xp=0)
        dummy_rel.scene_state_json = {}
        try:
            mp4 = await synthesize_video_note(
                persona=dummy_persona,
                relationship=dummy_rel,
                source_image_path=poster_src,
                scene_caption=scene.hook_short_en,
                duration_s=3.5,
            )
            dst_note = note_dir / f"note_{scene.slug}_{lang}.mp4"
            shutil.move(str(mp4), dst_note)
            produced.setdefault("video_notes", []).append(str(dst_note))
        except Exception as exc:  # pragma: no cover
            produced.setdefault("video_notes", []).append(f"ERROR: {exc}")

    return produced


async def build_weekly_pack(
    out_root: Path = DEFAULT_OUT_DIR,
    languages: Iterable[str] = ("ru", "en"),
    include_video_notes: bool = True,
) -> Dict[str, Dict[str, List[str]]]:
    """Build the full RU+EN creative matrix for every scene, grouped by channel."""
    out_root.mkdir(parents=True, exist_ok=True)

    # Make sure the base promo MP4 pack exists before we fan out — idempotent.
    await generate_promo_pack(count=1, lang="all")

    results: Dict[str, Dict[str, List[str]]] = {}
    for scene in SCENES:
        for lang in languages:
            key = f"{scene.slug}_{lang}"
            results[key] = await generate_creative_set(
                out_root, scene, lang, include_video_note=include_video_notes
            )
    return results


def _cli() -> None:
    parser = argparse.ArgumentParser(description="VelvetPulse weekly creative-engine generator")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--lang", type=str, default="all", choices=("all", "ru", "en"))
    parser.add_argument("--no-video-notes", action="store_true")
    parser.add_argument("--week", type=int, default=1, help="Metadata only (file names stay stable)")
    args = parser.parse_args()
    langs = ("ru", "en") if args.lang == "all" else (args.lang,)

    report = asyncio.run(
        build_weekly_pack(out_root=args.out, languages=langs, include_video_notes=not args.no_video_notes)
    )
    total = sum(len(v) for scene in report.values() for v in scene.values())
    print(f"Weekly pack #{args.week} built → {args.out}")
    print(f"  Scenes: {len(report)} · Total files: {total}")
    for scene_key, by_channel in report.items():
        for channel, files in by_channel.items():
            print(f"  · {scene_key} / {channel}: {len(files)} file(s)")


if __name__ == "__main__":
    _cli()
