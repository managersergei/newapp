"""
Partner ZIP pack builder — arms a 35% RevShare affiliate with a ready-to-post bundle:

  partner_<id>_pack.zip
  ├── README.txt                — how to post + attribution rules
  ├── deeplinks.txt             — ready deep-links with partner<id> baked in
  ├── creatives/
  │    ├── shorts/<scene>/video.mp4 + captions.txt
  │    ├── reddit/<scene>/poster.jpg + captions.txt
  │    ├── x/<scene>/poster.jpg + captions.txt
  │    └── showcase/<scene>/poster.jpg + captions.txt
  └── prelanders/               — per-scene × RU/EN prelander directories (optional, with --include-prelanders)

CLI:
  python -m traffic_infra.partner_kit.pack_builder --partner-id 42 --out data/traffic_pack_week1/partner_packs
"""
from __future__ import annotations

import argparse
import asyncio
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from app.config import BASE_DIR, DATA_DIR, settings
from traffic_infra.creative_engine import build_weekly_pack
from traffic_infra.prelander import build_prelander_set


SCENE_SLUGS = ("strict_boss", "late_neighbor", "midnight_ex")
LANGS = ("ru", "en")
DEFAULT_OUT_DIR = DATA_DIR / "traffic_pack_week1" / "partner_packs"


def _deep_url(scene_slug: str, source_tag: str, partner_id: int) -> str:
    bot = settings.bot_username
    safe_tag = "".join(c for c in source_tag if c.isalnum() or c in ("_", "-"))[:48] or "partner"
    return f"https://t.me/{bot}?start=scene_{scene_slug}_{safe_tag}_partner{partner_id}"


def _build_readme(partner_id: int) -> str:
    bot = settings.bot_username
    return (
        f"VelvetPulse Partner Pack #{partner_id}\n"
        f"=================================\n\n"
        f"Lifetime RevShare: {settings.partner_revshare_pct}% of every USD-equivalent purchase from traffic you bring.\n"
        f"Attribution: deep-links below carry 'partner{partner_id}' — do NOT edit them. Every /start click lands\n"
        f"in app/bot/deeplink.py -> source_tag + referrer_user_id and credits your account automatically.\n\n"
        f"Payouts: tap /partner inside the bot (t.me/{bot}?start=ref_{partner_id}) to withdraw via @CryptoBot USDT/TON.\n\n"
        f"Rules of the road:\n"
        f"  * NEVER post raw t.me links in TikTok/Reels/Reddit/X — use the prelanders in prelanders/ (host them on\n"
        f"    Cloudflare Pages / Vercel) so t.me stays off the shadowban radar.\n"
        f"  * Everything in creatives/ is App-Store-safe; the 18+ render only ever unlocks inside the user's Private\n"
        f"    Vault in the Mini App.\n"
        f"  * Keep cadence: 1 post per subreddit per 24h, 3-4 slots/day on X and TG.\n"
        f"  * No underage material. Characters are 21+. Any violation voids the partner account.\n"
    )


async def build_partner_pack(
    partner_id: int,
    out_dir: Path = DEFAULT_OUT_DIR,
    include_prelanders: bool = False,
    rebuild_creatives: bool = True,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    scratch = out_dir / f"_scratch_partner_{partner_id}"
    scratch.mkdir(parents=True, exist_ok=True)

    creatives_root = scratch / "creatives"
    creatives_root.mkdir(parents=True, exist_ok=True)
    if rebuild_creatives:
        await build_weekly_pack(out_root=creatives_root, languages=LANGS, include_video_notes=False)

    prelander_root = scratch / "prelanders"
    if include_prelanders:
        prelander_root.mkdir(parents=True, exist_ok=True)
        build_prelander_set(out_root=prelander_root, languages=LANGS)

    # Write deeplinks.txt — the single most important file in the pack.
    links_lines: List[str] = []
    for scene in SCENE_SLUGS:
        for src in ("tiktok", "reddit", "x", "shorts", "tg"):
            links_lines.append(f"[{scene}][{src}] {_deep_url(scene, src, partner_id)}")
    (scratch / "deeplinks.txt").write_text("\n".join(links_lines) + "\n", encoding="utf-8")
    (scratch / "README.txt").write_text(_build_readme(partner_id), encoding="utf-8")

    manifest = {
        "partner_id": partner_id,
        "bot_username": settings.bot_username,
        "revshare_pct": settings.partner_revshare_pct,
        "scenes": list(SCENE_SLUGS),
        "languages": list(LANGS),
        "includes_prelanders": include_prelanders,
    }
    (scratch / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    zip_path = out_dir / f"partner_{partner_id}_pack.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in scratch.rglob("*"):
            if path.is_file():
                arcname = path.relative_to(scratch)
                zf.write(path, arcname)

    # Cleanup scratch
    import shutil

    shutil.rmtree(scratch, ignore_errors=True)
    return zip_path


def _cli() -> None:
    p = argparse.ArgumentParser(description="VelvetPulse partner creative-pack ZIP builder")
    p.add_argument("--partner-id", type=int, required=True)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    p.add_argument("--include-prelanders", action="store_true")
    args = p.parse_args()
    zip_path = asyncio.run(
        build_partner_pack(
            partner_id=args.partner_id,
            out_dir=args.out,
            include_prelanders=args.include_prelanders,
        )
    )
    print(f"Partner pack ready → {zip_path} ({zip_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    _cli()
