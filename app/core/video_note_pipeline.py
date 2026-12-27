from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path
from typing import Optional

import httpx

from app.config import GENERATED_MEDIA_DIR, settings
from app.core.safety_guard import sanitize_and_lock_image_prompt
from app.db.models import Persona, Relationship

VIDEO_NOTE_DIR = GENERATED_MEDIA_DIR / "video_notes"
VIDEO_NOTE_DIR.mkdir(parents=True, exist_ok=True)

# Telegram sendVideoNote expects a square MP4, 360x360 (also accepts 240 and 384).
TG_VIDEO_NOTE_SIZE = 360
TG_VIDEO_NOTE_MAX_DURATION_S = 4.0


def _resolve_ffmpeg() -> str:
    configured = shutil.which(settings.ffmpeg_bin)
    if configured:
        return configured
    for candidate in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"):
        if Path(candidate).exists():
            return candidate
    raise RuntimeError("ffmpeg binary not found in PATH")


async def _render_local_ffmpeg_circle_note(
    source_image_path: Path,
    output_mp4: Path,
    duration_s: float = 3.5,
) -> Path:
    """Local ffmpeg fallback: Ken-Burns slow zoompan + soft breathing jitter + vignette + low breath hum.

    Produces a Telegram-ready 360x360 square MP4 H.264 + AAC, which Telegram renders as a circle.
    """
    ffmpeg = _resolve_ffmpeg()
    duration = max(1.6, min(TG_VIDEO_NOTE_MAX_DURATION_S, duration_s))

    # Image filter: crop to square, scale up for zoompan, slow zoom-in + micro sway, apply vignette.
    # zoompan 'z' ramps from 1.0 → 1.12 over the clip to mimic living breath.
    frame_count = int(round(duration * 30))
    vf = (
        f"crop='min(iw\\,ih)':'min(iw\\,ih)',scale=720:720,"
        f"zoompan=z='min(zoom+0.0025,1.12)':d={frame_count}:s={TG_VIDEO_NOTE_SIZE}x{TG_VIDEO_NOTE_SIZE}:fps=30,"
        f"vignette=PI/4,format=yuv420p"
    )
    # Audio filter: soft low breath hum via lavfi sine beating ~ warm female chest frequency.
    af = f"sine=frequency=180:duration={duration}"

    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        "-y",
        "-loop",
        "1",
        "-i",
        str(source_image_path),
        "-f",
        "lavfi",
        "-i",
        af,
        "-filter_complex",
        f"[0:v]{vf}[v];[1:a]volume=0.05,afade=t=in:st=0:d=0.4,afade=t=out:st={duration-0.4:.2f}:d=0.4[a]",
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-t",
        f"{duration:.2f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "30",
        "-c:a",
        "aac",
        "-b:a",
        "64k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(output_mp4),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await proc.communicate()
    if proc.returncode != 0 or not output_mp4.exists():
        raise RuntimeError("ffmpeg video note render failed")
    return output_mp4


async def _call_fal_image_to_video(source_image_path: Path, scene_caption: str, duration_s: float) -> Optional[bytes]:
    """Optional remote Image-to-Video connector (fal.ai Kling / Wan-2.1 / LivePortrait) when FAL_API_KEY is set.

    Returns raw MP4 bytes on success, None if the service isn't configured or the request didn't succeed.
    We keep safety on by sanitizing the caption with sanitize_and_lock_image_prompt.
    """
    if not settings.fal_api_key:
        return None
    try:
        safe_positive, _safe_negative = sanitize_and_lock_image_prompt(
            scene_caption or "candid intimate micro-expression, warm ambient light", persona_age=25
        )
    except ValueError:
        return None

    payload = {
        "image_path": str(source_image_path),
        "prompt": safe_positive,
        "duration_s": duration_s,
        "aspect_ratio": "1:1",
        "resolution": "360",
        "lip_sync": False,
    }
    headers = {"Authorization": f"Key {settings.fal_api_key}", "Content-Type": "application/json"}
    base = settings.fal_pulid_endpoint.rsplit("/", 1)[0] if settings.fal_pulid_endpoint else "https://fal.run/fal-ai"
    endpoint = f"{base}/kling-video/v1/standard/image-to-video"

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
            if resp.status_code != 200:
                return None
            data = resp.json()
            video_url = (data.get("video") or {}).get("url") or data.get("video_url")
            if not video_url:
                return None
            mp4_resp = await client.get(video_url, timeout=90.0)
            if mp4_resp.status_code != 200 or len(mp4_resp.content) < 2048:
                return None
            return mp4_resp.content
    except Exception:
        return None


async def synthesize_video_note(
    persona: Persona,
    relationship: Relationship,
    source_image_path: Path,
    scene_caption: str = "",
    duration_s: float = 3.5,
) -> Path:
    """
    Produce a Telegram-native round video note (sendVideoNote, 360x360 MP4 H.264 + AAC).

    Order of preference:
      1. Remote Image-to-Video (fal.ai Kling / Wan-2.1) if FAL_API_KEY is configured.
      2. Local ffmpeg Ken-Burns + breathing + vignette + soft hum fallback.
    """
    source = Path(source_image_path)
    if not source.exists():
        raise FileNotFoundError(f"source image for video note not found: {source}")
    uid = uuid.uuid4().hex[:12]
    out_mp4 = VIDEO_NOTE_DIR / f"note_{persona.slug}_{uid}.mp4"

    remote_bytes = await _call_fal_image_to_video(source, scene_caption, duration_s)
    if remote_bytes:
        out_mp4.write_bytes(remote_bytes)
        return out_mp4

    return await _render_local_ffmpeg_circle_note(source, out_mp4, duration_s=duration_s)
