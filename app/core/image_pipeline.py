from __future__ import annotations

import asyncio
import base64
import json
import os
import random
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from PIL import Image, ImageDraw, ImageFilter

from app.config import BASE_DIR, GENERATED_MEDIA_DIR, settings
from app.core.safety_guard import sanitize_and_lock_image_prompt
from app.db.models import Persona, Relationship

COMFY_WORKFLOW_PATH = BASE_DIR / "deploy" / "comfyui_sdxl_faceid_workflow.json"


@dataclass
class GeneratedPhotoBundle:
    full_path: Path
    tease_path: Path
    blurred_path: Path
    prompt_used: str
    rating: str
    provider_used: str


def build_consistent_scene_prompt(
    persona: Persona,
    relationship: Relationship,
    scene_hint: str,
    rating: str,
) -> tuple[str, str]:
    scene = relationship.scene_state_json or {}
    loc = scene.get("location", "warm dimly lit bedroom")
    outfit = scene.get("outfit", "silk loungewear")

    if rating == "nsfw":
        rating_styling = (
            "intimate sensual boudoir photography, alluring pose, bare skin glow, soft rim lighting, "
            "shot on 35mm f/1.4, natural skin texture, photorealistic, raw candid smartphone aesthetic"
        )
    elif rating == "tease":
        rating_styling = (
            "flirty candid smartphone mirror selfie, glamorous alluring tease, form-fitting outfit, "
            "soft warm shadows, natural film grain, photorealistic"
        )
    else:
        rating_styling = "candid lifestyle portrait, natural ambient lighting, authentic smartphone photo"

    composed = f"{persona.visual_dna}, {scene_hint}, location: {loc}, outfit: {outfit}, {rating_styling}"
    return sanitize_and_lock_image_prompt(composed, persona_age=persona.age)


def _create_sparkling_blur_preview(source_path: Path, out_path: Path) -> Path:
    with Image.open(source_path) as img:
        rgb = img.convert("RGB")
        blurred = rgb.filter(ImageFilter.GaussianBlur(radius=26))
        draw = ImageDraw.Draw(blurred)
        w, h = blurred.size
        sparkles = [
            (int(w * 0.28), int(h * 0.34), 18),
            (int(w * 0.68), int(h * 0.42), 22),
            (int(w * 0.48), int(h * 0.56), 28),
            (int(w * 0.37), int(h * 0.67), 15),
        ]
        for cx, cy, rad in sparkles:
            draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(255, 232, 195))
        blurred = blurred.filter(ImageFilter.GaussianBlur(radius=6))
        blurred.save(out_path, format="JPEG", quality=86)
    return out_path


def _render_local_editorial_card(
    persona: Persona,
    prompt_used: str,
    rating: str,
    out_path: Path,
) -> Path:
    w, h = 768, 1024
    img = Image.new("RGB", (w, h), (18, 14, 28))
    draw = ImageDraw.Draw(img)

    palettes = {
        "strict_boss": ((28, 18, 42), (168, 52, 98), (242, 185, 142)),
        "bold_neighbor": ((22, 18, 38), (214, 68, 114), (255, 206, 168)),
        "neon_gamer": ((14, 18, 46), (124, 58, 237), (56, 189, 248)),
        "fitness_muse": ((26, 20, 32), (234, 88, 12), (253, 224, 71)),
    }
    c_top, c_mid, c_glow = palettes.get(
        persona.archetype, ((24, 16, 36), (190, 58, 110), (245, 192, 154))
    )

    for y in range(h):
        t = y / h
        if t < 0.55:
            k = t / 0.55
            r = int(c_top[0] * (1 - k) + c_mid[0] * k)
            g = int(c_top[1] * (1 - k) + c_mid[1] * k)
            b = int(c_top[2] * (1 - k) + c_mid[2] * k)
        else:
            k = (t - 0.55) / 0.45
            r = int(c_mid[0] * (1 - k) + c_top[0] * k)
            g = int(c_mid[1] * (1 - k) + c_top[1] * k)
            b = int(c_mid[2] * (1 - k) + c_top[2] * k)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    draw.ellipse((150, 150, 618, 618), fill=c_glow)
    img = img.filter(ImageFilter.GaussianBlur(radius=32))
    draw = ImageDraw.Draw(img)

    draw.ellipse((274, 235, 494, 475), fill=(32, 22, 44))
    draw.polygon([(170, 980), (235, 535), (384, 495), (533, 535), (598, 980)], fill=(26, 18, 38))

    tier_badge = "PRIVATE 18+ VAULT EDITION" if rating == "nsfw" else "EXCLUSIVE SELFIE PREVIEW"
    draw.rounded_rectangle((48, 840, 720, 965), radius=22, fill=(14, 11, 22))
    draw.text((78, 864), f"{persona.display_name('en').upper()} ({persona.age})  |  {tier_badge}", fill=c_glow)
    draw.text((78, 904), prompt_used[:76] + "...", fill=(210, 200, 225))

    img.save(out_path, format="JPEG", quality=92)
    return out_path


def build_runpod_comfy_payload(
    positive_prompt: str,
    negative_prompt: str,
    face_ref_url: str,
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    """Hydrates deploy/comfyui_sdxl_faceid_workflow.json with locked 21+ safety tokens and FaceID ref."""
    raw = COMFY_WORKFLOW_PATH.read_text(encoding="utf-8")
    workflow = json.loads(raw)
    workflow.pop("_meta", None)
    workflow["2"]["inputs"]["url"] = face_ref_url
    workflow["5"]["inputs"]["text"] = positive_prompt
    workflow["6"]["inputs"]["text"] = negative_prompt
    workflow["8"]["inputs"]["seed"] = seed if seed is not None else random.randint(1, 2_000_000_000)
    return {"input": {"workflow": workflow}}


async def _try_runpod_comfy_faceid(
    pos_prompt: str,
    neg_prompt: str,
    persona: Persona,
    out_path: Path,
) -> bool:
    if not (settings.runpod_api_key and settings.runpod_comfy_endpoint_id and persona.face_ref_url):
        return False
    url = f"https://api.runpod.ai/v2/{settings.runpod_comfy_endpoint_id}/runsync"
    payload = build_runpod_comfy_payload(pos_prompt, neg_prompt, persona.face_ref_url)
    try:
        async with httpx.AsyncClient(timeout=55.0) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {settings.runpod_api_key}"},
                json=payload,
            )
            if resp.status_code != 200:
                return False
            output = resp.json().get("output") or {}
            b64_img = output.get("message") or (output.get("images") or [None])[0]
            if isinstance(b64_img, dict):
                b64_img = b64_img.get("data")
            if isinstance(b64_img, str):
                if b64_img.startswith("http"):
                    out_path.write_bytes((await client.get(b64_img)).content)
                    return True
                raw_b64 = b64_img.split(",", 1)[-1]
                out_path.write_bytes(base64.b64decode(raw_b64))
                return True
    except Exception:
        return False
    return False


async def _try_novita_nsfw_sdxl(
    pos_prompt: str,
    neg_prompt: str,
    persona: Persona,
    out_path: Path,
) -> bool:
    """Zero-DevOps Day-1 Uncensored SDXL (Lustify/Juggernaut) via Novita AI v3 async API."""
    if not settings.novita_api_key:
        return False
    headers = {
        "Authorization": f"Bearer {settings.novita_api_key}",
        "Content-Type": "application/json",
    }
    req_body: Dict[str, Any] = {
        "extra": {"response_image_type": "jpeg"},
        "request": {
            "model_name": settings.novita_nsfw_model,
            "prompt": pos_prompt,
            "negative_prompt": neg_prompt,
            "width": 832,
            "height": 1152,
            "image_num": 1,
            "steps": 25,
            "guidance_scale": 5.5,
            "sampler_name": "DPM++ 2M Karras",
            "seed": -1,
        },
    }
    if persona.lora_id:
        req_body["request"]["loras"] = [{"model_name": persona.lora_id, "strength": 0.75}]

    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            start = await client.post(f"{settings.novita_base_url}/async/txt2img", headers=headers, json=req_body)
            if start.status_code != 200:
                return False
            task_id = start.json().get("task_id")
            if not task_id:
                return False
            for _ in range(18):
                await asyncio.sleep(1.6)
                poll = await client.get(
                    f"{settings.novita_base_url}/async/task-result",
                    headers=headers,
                    params={"task_id": task_id},
                )
                if poll.status_code != 200:
                    continue
                pdata = poll.json()
                status = (pdata.get("task") or {}).get("status")
                if status == "TASK_STATUS_SUCCEED":
                    imgs = pdata.get("images") or []
                    if imgs and imgs[0].get("image_url"):
                        img_bytes = (await client.get(imgs[0]["image_url"])).content
                        out_path.write_bytes(img_bytes)
                        return True
                    break
                if status in ("TASK_STATUS_FAILED", "TASK_STATUS_CANCELED"):
                    break
    except Exception:
        return False
    return False


async def _try_fal_flux_pulid(
    pos_prompt: str,
    neg_prompt: str,
    persona: Persona,
    out_path: Path,
) -> bool:
    if not (settings.fal_api_key and persona.face_ref_url):
        return False
    try:
        async with httpx.AsyncClient(timeout=40.0) as client:
            resp = await client.post(
                settings.fal_pulid_endpoint,
                headers={
                    "Authorization": f"Key {settings.fal_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "prompt": pos_prompt,
                    "negative_prompt": neg_prompt,
                    "reference_image_url": persona.face_ref_url,
                    "image_size": "portrait_4_3",
                    "id_weight": 0.92,
                    "num_inference_steps": 24,
                },
            )
            if resp.status_code == 200:
                images = resp.json().get("images") or []
                if images and images[0].get("url"):
                    out_path.write_bytes((await client.get(images[0]["url"])).content)
                    return True
    except Exception:
        return False
    return False


async def generate_character_photo(
    persona: Persona,
    relationship: Relationship,
    scene_hint: str,
    rating: str = "tease",
) -> GeneratedPhotoBundle:
    """
    Production Multi-Tier Character Image Router:
    - NSFW (18+ Vault): RunPod ComfyUI FaceID -> Novita AI Uncensored SDXL -> Custom URL -> PuLID Tease fallback.
    - SFW / Tease (Stars Chat Surface): fal.ai PuLID-Flux Identity Lock -> Novita AI -> Local Editorial Card.
    """
    uid = uuid.uuid4().hex[:12]
    full_path = GENERATED_MEDIA_DIR / f"{persona.slug}_{uid}_full.jpg"
    tease_path = GENERATED_MEDIA_DIR / f"{persona.slug}_{uid}_tease.jpg"
    blurred_path = GENERATED_MEDIA_DIR / f"{persona.slug}_{uid}_blur.jpg"

    pos_prompt, neg_prompt = build_consistent_scene_prompt(persona, relationship, scene_hint, rating)
    provider_used = "local_editorial_synth"

    if rating == "nsfw":
        if await _try_runpod_comfy_faceid(pos_prompt, neg_prompt, persona, full_path):
            provider_used = "runpod_comfy_sdxl_faceid"
        elif await _try_novita_nsfw_sdxl(pos_prompt, neg_prompt, persona, full_path):
            provider_used = "novita_sdxl_lustify_nsfw"
        elif settings.uncensored_img_api_url:
            try:
                headers = (
                    {"Authorization": f"Bearer {settings.uncensored_img_api_key}"}
                    if settings.uncensored_img_api_key
                    else {}
                )
                async with httpx.AsyncClient(timeout=45.0) as client:
                    r = await client.post(
                        settings.uncensored_img_api_url,
                        headers=headers,
                        json={
                            "prompt": pos_prompt,
                            "negative_prompt": neg_prompt,
                            "face_image_url": persona.face_ref_url,
                            "width": 832,
                            "height": 1152,
                        },
                    )
                    if r.status_code == 200:
                        u = r.json().get("image_url")
                        if u:
                            full_path.write_bytes((await client.get(u)).content)
                            provider_used = "custom_uncensored_endpoint"
            except Exception:
                pass

    if not full_path.exists():
        safe_pos, safe_neg = build_consistent_scene_prompt(
            persona, relationship, scene_hint, "tease" if rating == "nsfw" else rating
        )
        if await _try_fal_flux_pulid(safe_pos, safe_neg, persona, full_path):
            provider_used = "fal_flux_pulid"
        elif await _try_novita_nsfw_sdxl(safe_pos, safe_neg, persona, full_path):
            provider_used = "novita_sdxl_tease"

    # cheapllm-router image providers (agnes-img / pollinations-img / cloudflare-img / nvidia-img / alibaba-img)
    # — free and already allowed in this env; picks whichever has quota. SFW/tease only, never NSFW.
    if not full_path.exists() and os.environ.get("CHEAPLLM_IMAGE_ENABLED", "").lower() in ("1", "true", "yes"):
        try:
            from app.core.cheapllm_adapter import call_cheapllm_image
            cheap_pos, _ = build_consistent_scene_prompt(persona, relationship, scene_hint, "tease")
            if await call_cheapllm_image(cheap_pos, full_path):
                provider_used = "cheapllm_free_image"
        except Exception:
            pass

    if not full_path.exists():
        _render_local_editorial_card(persona, pos_prompt, rating, full_path)

    # Generate App-Store-safe Tease companion image when SAFE_STARS_MODE=True and photo is 18+ NSFW
    if rating == "nsfw" and settings.safe_stars_mode:
        tease_pos, tease_neg = build_consistent_scene_prompt(persona, relationship, scene_hint, "tease")
        if not await _try_fal_flux_pulid(tease_pos, tease_neg, persona, tease_path):
            _render_local_editorial_card(persona, tease_pos, "tease", tease_path)
    else:
        tease_path.write_bytes(full_path.read_bytes())

    _create_sparkling_blur_preview(tease_path, blurred_path)

    return GeneratedPhotoBundle(
        full_path=full_path,
        tease_path=tease_path,
        blurred_path=blurred_path,
        prompt_used=pos_prompt,
        rating=rating,
        provider_used=provider_used,
    )
