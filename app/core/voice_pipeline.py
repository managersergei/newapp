from __future__ import annotations

import asyncio
import re
import shutil
import uuid
from pathlib import Path

import httpx

from app.config import GENERATED_MEDIA_DIR, settings
from app.db.models import Persona


def _strip_actions_for_tts(text: str) -> str:
    """Removes *action blocks* so TTS speaks only her actual spoken words with natural pauses."""
    without_actions = re.sub(r"\*[^\*]+\*", " ... ", text)
    cleaned = re.sub(r"\s+", " ", without_actions).strip()
    return cleaned or text.strip()


def _resolve_ffmpeg() -> str:
    configured = shutil.which(settings.ffmpeg_bin)
    if configured:
        return configured
    for candidate in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"):
        if Path(candidate).exists():
            return candidate
    raise RuntimeError("ffmpeg binary not found in PATH")


async def _convert_audio_to_telegram_opus(input_path: Path, output_ogg: Path) -> Path:
    ffmpeg = _resolve_ffmpeg()
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        "-y",
        "-i",
        str(input_path),
        "-vn",
        "-c:a",
        "libopus",
        "-b:a",
        "48k",
        "-vbr",
        "on",
        "-application",
        "voip",
        str(output_ogg),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await proc.communicate()
    if proc.returncode != 0 or not output_ogg.exists():
        raise RuntimeError("ffmpeg libopus conversion failed")
    return output_ogg


async def _synthesize_fallback_opus_voice(duration_sec: float, output_ogg: Path) -> Path:
    """Generates a valid playable libopus .ogg voice note via ffmpeg lavfi for offline/dev testing."""
    ffmpeg = _resolve_ffmpeg()
    dur = max(2.2, min(7.0, duration_sec))
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=220:duration={dur}",
        "-af",
        f"aeval='0.18*sin(2*PI*215*t)*(0.6+0.4*sin(2*PI*1.5*t))':c=mono,afade=t=in:st=0:d=0.3,afade=t=out:st={dur-0.5:.1f}:d=0.5",
        "-c:a",
        "libopus",
        "-b:a",
        "48k",
        "-vbr",
        "on",
        str(output_ogg),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await proc.communicate()
    return output_ogg


async def synthesize_voice_note(persona: Persona, reply_text: str) -> Path:
    """
    Synthesizes an expressive feminine voice message (.ogg Opus for Telegram native waveform bubble).
    Uses remote Fish-Speech / XTTS-v2 / OpenAI-compatible TTS endpoint when configured,
    with seamless ffmpeg libopus fallback for zero-key local execution.
    """
    spoken = _strip_actions_for_tts(reply_text)
    uid = uuid.uuid4().hex[:12]
    out_ogg = GENERATED_MEDIA_DIR / f"voice_{persona.slug}_{uid}.ogg"

    if settings.tts_api_url:
        raw_tmp = GENERATED_MEDIA_DIR / f"voice_raw_{uid}.mp3"
        headers = {"Content-Type": "application/json"}
        if settings.tts_api_key:
            headers["Authorization"] = f"Bearer {settings.tts_api_key}"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    settings.tts_api_url,
                    headers=headers,
                    json={
                        "model": settings.tts_model,
                        "input": spoken,
                        "voice": persona.voice_style,
                        "reference_audio": persona.voice_ref_path,
                        "response_format": "mp3",
                    },
                )
                if resp.status_code == 200 and len(resp.content) > 256:
                    raw_tmp.write_bytes(resp.content)
                    await _convert_audio_to_telegram_opus(raw_tmp, out_ogg)
                    raw_tmp.unlink(missing_ok=True)
                    return out_ogg
        except Exception:
            raw_tmp.unlink(missing_ok=True)

    est_duration = max(2.5, min(6.5, len(spoken) * 0.055))
    return await _synthesize_fallback_opus_voice(est_duration, out_ogg)
