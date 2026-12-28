"""Pillow rendering toolkit shared by the B2B posters and the story creatives.

Pure geometry and typography: gradients, rounded panels, wrapped Cyrillic text
and QR codes. No emoji glyphs are ever drawn.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import qrcode
from PIL import Image, ImageDraw, ImageFont
from qrcode.constants import ERROR_CORRECT_M


Color = tuple[int, int, int]

logger = logging.getLogger("connectica.rendering")

_BOLD_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
)
_REGULAR_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/Library/Fonts/Arial.ttf",
    "C:/Windows/Fonts/arial.ttf",
)


@lru_cache(maxsize=2)
def _font_path(bold: bool) -> str | None:
    candidates = _BOLD_FONT_CANDIDATES if bold else _REGULAR_FONT_CANDIDATES
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return None


@lru_cache(maxsize=128)
def load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a system font with Cyrillic coverage, falling back to Pillow's default."""
    path = _font_path(bold)
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError as exc:
            logger.warning("Font %s could not be loaded: %s", path, exc)
    return ImageFont.load_default(size=size)


def has_cyrillic_font() -> bool:
    return _font_path(True) is not None and _font_path(False) is not None


def gradient_canvas(
    width: int,
    height: int,
    top: Color,
    bottom: Color,
    glows: Iterable[tuple[float, float, float, Color, float]] = (),
) -> Image.Image:
    """Vertical gradient with soft radial glows `(cx, cy, radius, color, strength)`."""
    ramp = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    top_arr = np.array(top, dtype=np.float32)
    bottom_arr = np.array(bottom, dtype=np.float32)
    canvas = np.repeat(top_arr + (bottom_arr - top_arr) * ramp, width, axis=1)
    yy, xx = np.ogrid[:height, :width]
    for cx, cy, radius, color, strength in glows:
        dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / float(radius)
        mask = (np.clip(1.0 - dist, 0.0, 1.0) ** 2) * float(strength)
        canvas += (np.array(color, dtype=np.float32) - canvas) * mask[..., None]
    return Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), "RGB")


def text_width(draw: ImageDraw.ImageDraw, text: str, font) -> int:
    return int(round(draw.textlength(text, font=font)))


def line_height(font) -> int:
    ascent, descent = font.getmetrics() if hasattr(font, "getmetrics") else (font.size, 0)
    return int(ascent + descent)


def _ellipsize(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> str:
    if text_width(draw, text, font) <= max_width:
        return text
    ellipsis = "..."
    trimmed = text
    while trimmed and text_width(draw, trimmed.rstrip() + ellipsis, font) > max_width:
        trimmed = trimmed[:-1]
    return trimmed.rstrip() + ellipsis


def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font,
    max_width: int,
    max_lines: int = 3,
) -> list[str]:
    """Greedy word wrap; the last allowed line is ellipsized when text overflows."""
    words = " ".join(str(text).split()).split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or text_width(draw, candidate, font) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        kept = lines[: max_lines - 1]
        tail = " ".join(lines[max_lines - 1:])
        lines = kept + [tail]
    return [_ellipsize(draw, line, font, max_width) for line in lines]


def fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_lines: int,
    start_size: int,
    min_size: int,
    bold: bool = True,
    step: int = 4,
):
    """Shrink the font until the text fits `max_lines` without ellipsis."""
    size = start_size
    clean = " ".join(str(text).split())
    while True:
        font = load_font(size, bold=bold)
        lines = wrap_text(draw, clean, font, max_width, max_lines=max_lines)
        fits = " ".join(lines) == clean
        if fits or size <= min_size:
            return font, lines
        size = max(min_size, size - step)


def draw_lines(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    lines: Sequence[str],
    font,
    fill: Color,
    spacing: int = 8,
    anchor: str = "la",
) -> int:
    """Draw lines top-down and return the y coordinate right below the block."""
    x, y = xy
    step = line_height(font) + spacing
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill, anchor=anchor)
        y += step
    return y


def draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font,
    fill: Color,
    tracking: int = 6,
) -> int:
    """Draw text with extra letter spacing; return the x coordinate after it."""
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += text_width(draw, ch, font) + tracking
    return x - tracking


def tracked_width(draw: ImageDraw.ImageDraw, text: str, font, tracking: int = 6) -> int:
    if not text:
        return 0
    return sum(text_width(draw, ch, font) for ch in text) + tracking * (len(text) - 1)


def draw_badge(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font,
    fill: Color,
    text_fill: Color,
    pad_x: int = 22,
    pad_y: int = 10,
    outline: Color | None = None,
) -> tuple[int, int]:
    """Rounded pill with a label; returns `(right_x, bottom_y)`."""
    x, y = xy
    width = text_width(draw, text, font) + pad_x * 2
    height = line_height(font) + pad_y * 2
    draw.rounded_rectangle(
        (x, y, x + width, y + height),
        radius=height // 2,
        fill=fill,
        outline=outline,
        width=2 if outline else 0,
    )
    draw.text((x + pad_x, y + pad_y), text, font=font, fill=text_fill)
    return x + width, y + height


def qr_matrix(data: str) -> list[list[bool]]:
    """QR module matrix without the quiet zone (True = dark module)."""
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=1, border=0)
    qr.add_data(data)
    qr.make(fit=True)
    return [list(row) for row in qr.get_matrix()]


def qr_geometry(data: str, panel_xy: tuple[int, int], panel_size: int, quiet_px: int = 28):
    """Placement of QR modules inside a square panel.

    Returns `(x0, y0, module_px, modules)` where `(x0, y0)` is the top-left
    corner of the first module. The module size is an integer so the code stays
    crisp, and the pattern is centred inside the panel.
    """
    modules = len(qr_matrix(data))
    module_px = max(1, (panel_size - 2 * quiet_px) // modules)
    side = module_px * modules
    x0 = panel_xy[0] + (panel_size - side) // 2
    y0 = panel_xy[1] + (panel_size - side) // 2
    return x0, y0, module_px, modules


def paste_qr_panel(
    image: Image.Image,
    data: str,
    panel_xy: tuple[int, int],
    panel_size: int,
    dark: Color = (14, 14, 22),
    light: Color = (255, 255, 255),
    radius: int = 36,
    quiet_px: int = 28,
) -> tuple[int, int, int, int]:
    """Draw a white rounded panel with a high-contrast QR code inside it."""
    draw = ImageDraw.Draw(image)
    px, py = panel_xy
    draw.rounded_rectangle((px, py, px + panel_size, py + panel_size), radius=radius, fill=light)
    matrix = np.array(qr_matrix(data), dtype=bool)
    x0, y0, module_px, modules = qr_geometry(data, panel_xy, panel_size, quiet_px=quiet_px)
    pixels = np.where(matrix[..., None], np.array(dark, dtype=np.uint8), np.array(light, dtype=np.uint8))
    qr_img = Image.fromarray(pixels.astype(np.uint8), "RGB").resize(
        (module_px * modules, module_px * modules), Image.NEAREST
    )
    image.paste(qr_img, (x0, y0))
    return x0, y0, module_px, modules


def save_clean(image: Image.Image, out_path: Path) -> str:
    """Save RGB image as PNG or JPEG without EXIF or any other metadata."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clean = Image.new("RGB", image.size)
    clean.paste(image.convert("RGB"))
    suffix = out_path.suffix.lower()
    if suffix in (".jpg", ".jpeg"):
        clean.save(out_path, format="JPEG", quality=92, optimize=True, subsampling=0)
    else:
        clean.save(out_path, format="PNG", optimize=True)
    return str(out_path)
