"""Generate 4 avatar variants for @BotFather upload.

Pillow-based, zero external assets. Produces 512×512 PNGs covering four aesthetic
anchors — one per archetype we already run creatives for + a neutral brand mark.

Output: data/branding/avatars/
  - avatar_1_velvet_mark.png       (brand V on crimson→purple gradient)
  - avatar_2_strict_office.png     (archetype: strict_boss)
  - avatar_3_neon_night.png        (archetype: late_neighbor)
  - avatar_4_midnight_blush.png    (archetype: midnight_ex)

CLI:
  python scripts/generate_bot_avatars.py
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.config import DATA_DIR

OUT_DIR = DATA_DIR / "branding" / "avatars"
SIZE = 512


def _gradient(size: int, start_rgb: tuple[int, int, int], end_rgb: tuple[int, int, int], angle: float) -> Image.Image:
    img = Image.new("RGB", (size, size), start_rgb)
    draw = ImageDraw.Draw(img)
    rad = math.radians(angle)
    dx, dy = math.cos(rad), math.sin(rad)
    max_dot = (abs(dx) + abs(dy)) * size
    for y in range(size):
        for x in range(size):
            t = ((x * dx + y * dy) / max_dot) if max_dot else 0
            t = max(0.0, min(1.0, t))
            r = int(start_rgb[0] + (end_rgb[0] - start_rgb[0]) * t)
            g = int(start_rgb[1] + (end_rgb[1] - start_rgb[1]) * t)
            b = int(start_rgb[2] + (end_rgb[2] - start_rgb[2]) * t)
            draw.point((x, y), fill=(r, g, b))
    return img


def _add_noise(img: Image.Image, strength: int = 10) -> Image.Image:
    px = img.load()
    rnd = random.Random(42)
    for y in range(img.height):
        for x in range(img.width):
            r, g, b = px[x, y][:3]
            n = rnd.randint(-strength, strength)
            px[x, y] = (
                max(0, min(255, r + n)),
                max(0, min(255, g + n)),
                max(0, min(255, b + n)),
            )
    return img


def _soft_glow(img: Image.Image, cx: int, cy: int, radius: int, color: tuple[int, int, int], alpha: int) -> Image.Image:
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(*color, alpha))
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius // 2))
    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


def _try_font(size: int) -> ImageFont.ImageFont:
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
    ):
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def _draw_centered_text(img: Image.Image, text: str, font: ImageFont.ImageFont, fill: tuple[int, int, int], y_offset: int = 0) -> None:
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), text, font=font)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(
        ((SIZE - w) / 2 - bbox[0], (SIZE - h) / 2 - bbox[1] + y_offset),
        text, font=font, fill=fill
    )


def avatar_1_velvet_mark() -> Image.Image:
    """Brand V on crimson→violet gradient. The default — most versatile."""
    img = _gradient(SIZE, (182, 23, 68), (88, 28, 135), angle=45)
    img = _soft_glow(img, cx=SIZE // 2, cy=SIZE // 3, radius=160, color=(255, 100, 140), alpha=90)
    img = _add_noise(img, strength=6)
    # Monogram "V"
    font = _try_font(280)
    _draw_centered_text(img, "V", font=font, fill=(255, 240, 230), y_offset=-10)
    # 21+ badge
    small = _try_font(28)
    draw = ImageDraw.Draw(img)
    draw.rectangle((SIZE - 100, SIZE - 60, SIZE - 20, SIZE - 20), fill=(255, 240, 230))
    _draw_small_text(draw, "21+", (SIZE - 90, SIZE - 55), small, (182, 23, 68))
    return img


def _draw_small_text(draw, text, pos, font, fill):
    draw.text(pos, text, font=font, fill=fill)


def avatar_2_strict_office() -> Image.Image:
    """Dark office mood — deep navy, warm window light."""
    img = _gradient(SIZE, (12, 16, 36), (36, 18, 48), angle=90)
    # warm window shape
    img = _soft_glow(img, cx=int(SIZE * 0.72), cy=int(SIZE * 0.35), radius=180, color=(255, 180, 90), alpha=150)
    img = _soft_glow(img, cx=int(SIZE * 0.28), cy=int(SIZE * 0.68), radius=140, color=(226, 78, 106), alpha=90)
    img = _add_noise(img, strength=7)
    # silhouette-abstract: gold crescent evoking a closed office door edge
    draw = ImageDraw.Draw(img)
    draw.pieslice(
        (SIZE * 0.1, SIZE * 0.2, SIZE * 0.9, SIZE * 0.9),
        start=200, end=340, fill=(28, 14, 32)
    )
    font = _try_font(220)
    _draw_centered_text(img, "VP", font=font, fill=(252, 211, 77), y_offset=5)
    return img


def avatar_3_neon_night() -> Image.Image:
    """Neon city glow — cyan + magenta, late-night vibe."""
    img = _gradient(SIZE, (10, 10, 30), (20, 10, 60), angle=135)
    img = _soft_glow(img, cx=int(SIZE * 0.3), cy=int(SIZE * 0.3), radius=180, color=(96, 165, 250), alpha=130)
    img = _soft_glow(img, cx=int(SIZE * 0.72), cy=int(SIZE * 0.72), radius=200, color=(236, 72, 153), alpha=150)
    img = _add_noise(img, strength=7)
    font = _try_font(230)
    _draw_centered_text(img, "V", font=font, fill=(248, 250, 252), y_offset=-10)
    # thin neon ring
    draw = ImageDraw.Draw(img)
    draw.ellipse(
        (SIZE * 0.05, SIZE * 0.05, SIZE * 0.95, SIZE * 0.95),
        outline=(236, 72, 153), width=6
    )
    return img


def avatar_4_midnight_blush() -> Image.Image:
    """Soft midnight — deep burgundy + blush, emotional / intimate."""
    img = _gradient(SIZE, (40, 8, 28), (190, 60, 90), angle=160)
    img = _soft_glow(img, cx=SIZE // 2, cy=int(SIZE * 0.45), radius=200, color=(255, 200, 170), alpha=120)
    img = _add_noise(img, strength=6)
    # soft heart shape
    draw = ImageDraw.Draw(img)
    heart_color = (255, 240, 230)
    cx, cy = SIZE // 2, int(SIZE * 0.52)
    r = 85
    draw.ellipse((cx - r * 1.2, cy - r, cx - r * 0.2, cy + r * 0.5), fill=heart_color)
    draw.ellipse((cx + r * 0.2, cy - r, cx + r * 1.2, cy + r * 0.5), fill=heart_color)
    draw.polygon(
        [
            (cx - r * 1.2, cy + r * 0.1),
            (cx + r * 1.2, cy + r * 0.1),
            (cx, cy + r * 1.8),
        ],
        fill=heart_color,
    )
    # wordmark
    font = _try_font(44)
    draw.text((SIZE // 2 - 95, SIZE - 85), "VELVETPULSE", font=font, fill=(255, 240, 230))
    return img


def main() -> list[Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    variants = [
        ("avatar_1_velvet_mark.png", avatar_1_velvet_mark),
        ("avatar_2_strict_office.png", avatar_2_strict_office),
        ("avatar_3_neon_night.png", avatar_3_neon_night),
        ("avatar_4_midnight_blush.png", avatar_4_midnight_blush),
    ]
    paths = []
    for name, fn in variants:
        img = fn()
        path = OUT_DIR / name
        img.save(path, format="PNG", optimize=True)
        print(f"  ✓ {path}  ({path.stat().st_size // 1024} KB)")
        paths.append(path)
    return paths


if __name__ == "__main__":
    main()
