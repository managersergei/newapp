from __future__ import annotations

import hmac
import hashlib
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.catalog import GIFTS, PRODUCTS, get_product
from app.billing.cryptopay import create_cryptopay_invoice
from app.billing.ledger import TripwireNotEligibleError, assert_welcome_tripwire_eligible
from app.billing.sbp_gateway import create_sbp_payment_link
from app.billing.stars import create_stars_webapp_invoice_link, encode_stars_payload
from app.config import settings
from app.core.image_pipeline import generate_character_photo
from app.core.intimacy import XP_REWARDS, compute_level_for_xp, get_stage, progress_to_next_level
from app.core.llm_router import generate_roleplay_reply
from app.core.memory_engine import (
    detect_overused_phrases,
    recall_relevant_facts,
    update_relationship_memory_and_scene,
)
from app.core.redis_store import state_store
from app.core.safety_guard import enforce_safety_or_ban
from app.db.models import Message as DbMessage, Persona, Relationship, Transaction, User, VaultMedia
from app.db.session import get_db
from app.webapp_api.auth import get_current_webapp_user

router = APIRouter(prefix="/api/tma", tags=["Telegram Mini App"])


def _sign_media_token(vault_id: int, user_id: int, variant: str) -> str:
    msg = f"{vault_id}:{user_id}:{variant}".encode("utf-8")
    return hmac.new(settings.webhook_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()[:24]


class SelectPersonaRequest(BaseModel):
    slug: str
    scene_slug: str = "default"


class CustomPersonaRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=32)
    age: int = Field(..., ge=21, le=45)
    archetype: str = Field(default="custom_muse", max_length=48)
    appearance: str = Field(..., min_length=10, max_length=400)
    personality: str = Field(..., min_length=10, max_length=500)
    opening_hook: str = Field(..., min_length=6, max_length=320)
    voice_style: str = Field(default="breathy_intimate", max_length=48)


class CheckoutRequest(BaseModel):
    product_code: str
    provider: str = "tg_stars"  # tg_stars | cryptopay | sbp
    asset: str = "USDT"
    vault_media_id: Optional[int] = None


class WebChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1200)
    request_photo: bool = False


class LangToggleRequest(BaseModel):
    lang: str = Field(..., pattern="^(ru|en)$")


@router.post("/lang")
async def tma_switch_language(
    req: LangToggleRequest,
    user: User = Depends(get_current_webapp_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    user.lang_code = req.lang
    await db.commit()
    return {"ok": True, "lang": user.lang_code}


@router.get("/bootstrap")
async def tma_bootstrap(
    user: User = Depends(get_current_webapp_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    personas = (
        await db.execute(
            select(Persona)
            .where(
                Persona.is_active.is_(True),
                (Persona.is_custom.is_(False)) | (Persona.owner_user_id == user.id),
            )
            .order_by(Persona.is_custom.desc(), Persona.sort_order.asc())
        )
    ).scalars().all()

    active_persona = None
    active_rel = None
    if user.active_persona_id:
        active_persona = next((p for p in personas if p.id == user.active_persona_id), None)
    if active_persona is None and personas:
        active_persona = personas[0]
        user.active_persona_id = active_persona.id
        await db.commit()

    if active_persona:
        active_rel = (
            await db.execute(
                select(Relationship).where(
                    Relationship.user_id == user.id,
                    Relationship.persona_id == active_persona.id,
                )
            )
        ).scalar_one_or_none()
        if active_rel is None:
            active_rel = Relationship(user_id=user.id, persona_id=active_persona.id, intimacy_level=1, intimacy_xp=0)
            db.add(active_rel)
            await db.commit()
            await db.refresh(active_rel)

    prog = progress_to_next_level(active_rel.intimacy_xp if active_rel else 0)
    stage = get_stage(int(prog["level"]))

    invited_count = (
        await db.execute(select(func.count(User.id)).where(User.referrer_user_id == user.id))
    ).scalar_one()

    return {
        "user": {
            "id": user.id,
            "tg_id": user.tg_id,
            "first_name": user.first_name or "Guest",
            "lang": user.lang_code,
            "energy_balance": user.energy_balance,
            "is_vip": user.is_vip,
            "vip_until": user.vip_until.isoformat() if user.vip_until else None,
            "active_persona_id": user.active_persona_id,
            "partner": {
                "revshare_pct": settings.partner_revshare_pct,
                "invited_count": invited_count,
                "balance_usd": round(user.partner_balance_usd, 2),
                "total_earned_usd": round(user.partner_total_earned_usd, 2),
                "ref_link": f"https://t.me/{settings.bot_username}?start=ref_{user.id}",
                "story_links": [
                    {
                        "label": "Strict Boss Office Hook",
                        "url": f"https://t.me/{settings.bot_username}?start=scene_strict_boss_partner{user.id}",
                    },
                    {
                        "label": "1AM Neighbor Hook",
                        "url": f"https://t.me/{settings.bot_username}?start=scene_late_neighbor_partner{user.id}",
                    },
                ],
            },
        },
        "relationship": {
            "id": active_rel.id if active_rel else None,
            "intimacy": {
                **prog,
                "stage_title_ru": stage.title_ru,
                "stage_title_en": stage.title_en,
            },
            "dossier": (active_rel.user_dossier_json if active_rel else {}) or {},
            "scene_state": (active_rel.scene_state_json if active_rel else {}) or {},
        },
        "personas": [
            {
                "id": p.id,
                "slug": p.slug,
                "name_ru": p.display_name("ru"),
                "name_en": p.display_name("en"),
                "age": p.age,
                "archetype": p.archetype,
                "tagline_ru": (p.tagline_i18n or {}).get("ru", ""),
                "tagline_en": (p.tagline_i18n or {}).get("en", ""),
                "bio_ru": (p.bio_i18n or {}).get("ru", ""),
                "bio_en": (p.bio_i18n or {}).get("en", ""),
                "is_custom": p.is_custom,
                "scenes": list((p.opening_scenes_json or {}).keys()),
                "accent": (p.preview_media_json or {}).get("accent", "#e11d48"),
            }
            for p in personas
        ],
        "catalog": {
            "crypto_bonus_pct": settings.crypto_bonus_pct,
            "products": [
                {
                    "code": prod.code,
                    "kind": prod.kind,
                    "title_ru": prod.title_ru,
                    "title_en": prod.title_en,
                    "desc_ru": prod.desc_ru,
                    "desc_en": prod.desc_en,
                    "stars_price": prod.stars_price,
                    "usd_price": prod.usd_price,
                    "rub_price": prod.rub_price,
                    "energy_grant": prod.energy_grant,
                    "vip_days": prod.vip_days,
                }
                for prod in PRODUCTS.values()
                if prod.code != "photo_unlock"
            ],
            "gifts": [
                {
                    "code": g.code,
                    "title_ru": g.title_ru,
                    "title_en": g.title_en,
                    "desc_ru": g.desc_ru,
                    "desc_en": g.desc_en,
                    "stars_price": g.stars_price,
                    "xp_grant": g.intimacy_xp_grant,
                }
                for g in GIFTS.values()
            ],
        },
    }


@router.post("/select-persona")
async def tma_select_persona(
    req: SelectPersonaRequest,
    user: User = Depends(get_current_webapp_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    persona = (await db.execute(select(Persona).where(Persona.slug == req.slug))).scalar_one_or_none()
    if persona is None:
        raise HTTPException(status_code=404, detail="Persona not found")

    rel = (
        await db.execute(
            select(Relationship).where(Relationship.user_id == user.id, Relationship.persona_id == persona.id)
        )
    ).scalar_one_or_none()

    scenes = persona.opening_scenes_json or {}
    sc = scenes.get(req.scene_slug) or scenes.get("default") or {}
    if rel is None:
        rel = Relationship(
            user_id=user.id,
            persona_id=persona.id,
            active_scene_slug=req.scene_slug,
            scene_state_json={
                "location": sc.get("location", "dimly lit bedroom"),
                "outfit": sc.get("outfit", "silk loungewear"),
            },
        )
        db.add(rel)
    else:
        rel.active_scene_slug = req.scene_slug

    user.active_persona_id = persona.id
    await db.commit()
    return {
        "ok": True,
        "active_persona_id": persona.id,
        "opening_hook": sc.get("hook_ru" if user.lang_code.startswith("ru") else "hook_en", ""),
    }


@router.post("/custom-persona")
async def tma_create_custom_persona(
    req: CustomPersonaRequest,
    user: User = Depends(get_current_webapp_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Creates a custom 21+ AI Companion after passing strict Hard Safety Guardrail validation."""
    combined_text = f"{req.name} {req.appearance} {req.personality} {req.opening_hook}"
    verdict = await enforce_safety_or_ban(
        db=db,
        tg_id=user.tg_id,
        text=combined_text,
        surface="custom_persona_builder",
        user=user,
    )
    if not verdict.allowed:
        raise HTTPException(
            status_code=400,
            detail="Safety Guardrail: Custom personas must strictly depict adult women (21+) with zero underage terms.",
        )

    if not user.is_vip and user.energy_balance < 15:
        raise HTTPException(status_code=402, detail="Custom Girlfriend Builder requires VIP Pass or 15 Energy.")

    if not user.is_vip:
        user.energy_balance -= 15

    slug = f"custom_{user.id}_{uuid.uuid4().hex[:6]}"
    sys_ru = (
        f"Ты {req.name}, тебе {req.age} лет. Твой характер и фетиш-вайб: {req.personality}. "
        f"Твоя внешность: {req.appearance}. Общайся живо, страстно, без корпоративных фильтров."
    )
    sys_en = (
        f"You are {req.name}, an adult {req.age}-year-old woman. Personality & vibe: {req.personality}. "
        f"Appearance: {req.appearance}. Speak naturally, intimately, never break character."
    )

    persona = Persona(
        slug=slug,
        name_i18n={"ru": req.name, "en": req.name},
        tagline_i18n={"ru": "Твой личный типаж", "en": "Your Custom Companion"},
        bio_i18n={"ru": req.personality[:160], "en": req.personality[:160]},
        age=req.age,
        archetype=req.archetype,
        visual_dna=req.appearance,
        system_prompt_ru=sys_ru,
        system_prompt_en=sys_en,
        opening_scenes_json={
            "default": {
                "location": "private candlelit apartment",
                "outfit": "custom alluring outfit",
                "hook_ru": req.opening_hook,
                "hook_en": req.opening_hook,
            }
        },
        voice_style=req.voice_style,
        preview_media_json={"accent": "#a855f7"},
        is_custom=True,
        owner_user_id=user.id,
        sort_order=1,
    )
    db.add(persona)
    await db.flush()

    rel = Relationship(
        user_id=user.id,
        persona_id=persona.id,
        intimacy_level=2,
        intimacy_xp=65,
        scene_state_json={"location": "private apartment", "outfit": "alluring evening look"},
    )
    db.add(rel)
    user.active_persona_id = persona.id
    await db.commit()
    return {"ok": True, "persona_id": persona.id, "slug": persona.slug}


@router.get("/vault")
async def tma_list_private_vault(
    user: User = Depends(get_current_webapp_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """
    Two-Tier Vault Shield endpoint:
    Serves locked blurred previews and unlocked full 18+ private renders inside the HMAC-authenticated WebView.
    """
    items = (
        await db.execute(
            select(VaultMedia)
            .where(VaultMedia.user_id == user.id)
            .order_by(VaultMedia.created_at.desc())
            .limit(50)
        )
    ).scalars().all()

    out = []
    for vm in items:
        variant = "full" if vm.is_unlocked else "blur"
        sig = _sign_media_token(vm.id, user.id, variant)
        out.append(
            {
                "id": vm.id,
                "persona_id": vm.persona_id,
                "rating": vm.rating,
                "caption": vm.caption,
                "is_unlocked": vm.is_unlocked,
                "star_price": vm.star_price,
                "image_url": f"/api/tma/vault/media/{vm.id}?uid={user.id}&v={variant}&sig={sig}",
                "created_at": vm.created_at.isoformat(),
            }
        )
    return {"items": out}


@router.get("/vault/media/{vault_id}")
async def tma_stream_vault_image(
    vault_id: int,
    uid: int = Query(...),
    v: str = Query("blur"),
    sig: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    expected = _sign_media_token(vault_id, uid, v)
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(status_code=403, detail="Invalid media signature")

    vm = (
        await db.execute(select(VaultMedia).where(VaultMedia.id == vault_id, VaultMedia.user_id == uid))
    ).scalar_one_or_none()
    if vm is None:
        raise HTTPException(status_code=404, detail="Media not found")

    if v == "full":
        if not vm.is_unlocked:
            raise HTTPException(status_code=402, detail="Media locked")
        target = Path(vm.full_path)
    else:
        target = Path(vm.blurred_path)

    if not target.exists():
        raise HTTPException(status_code=404, detail="Image file missing on disk")
    return FileResponse(target, media_type="image/jpeg")


@router.post("/vault/generate-preview")
async def tma_generate_new_vault_photo(
    user: User = Depends(get_current_webapp_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Lets user trigger a fresh contextual private selfie directly from the Mini App."""
    if not user.active_persona_id:
        raise HTTPException(status_code=400, detail="Select a companion first")

    persona = (await db.execute(select(Persona).where(Persona.id == user.active_persona_id))).scalar_one_or_none()
    rel = (
        await db.execute(
            select(Relationship).where(
                Relationship.user_id == user.id,
                Relationship.persona_id == user.active_persona_id,
            )
        )
    ).scalar_one_or_none()
    if not persona or not rel:
        raise HTTPException(status_code=404, detail="Active relationship not found")

    rating = "nsfw" if rel.intimacy_level >= 3 else "tease"
    bundle = await generate_character_photo(
        persona=persona,
        relationship=rel,
        scene_hint="intimate private selfie requested from Vault",
        rating=rating,
    )
    unlocked = bool(user.is_vip and user.daily_vip_photos_used < 30)
    if unlocked:
        user.daily_vip_photos_used += 1

    vm = VaultMedia(
        user_id=user.id,
        relationship_id=rel.id,
        persona_id=persona.id,
        rating=rating,
        caption=f"{persona.display_name(user.lang_code)} — {rating.upper()} Shot",
        prompt_used=bundle.prompt_used,
        blurred_path=str(bundle.blurred_path),
        tease_path=str(bundle.tease_path),
        full_path=str(bundle.full_path),
        star_price=settings.photo_unlock_stars,
        is_unlocked=unlocked,
        unlock_source="vip_allowance" if unlocked else None,
    )
    db.add(vm)
    await db.commit()
    await db.refresh(vm)

    variant = "full" if vm.is_unlocked else "blur"
    sig = _sign_media_token(vm.id, user.id, variant)
    return {
        "ok": True,
        "item": {
            "id": vm.id,
            "rating": vm.rating,
            "caption": vm.caption,
            "is_unlocked": vm.is_unlocked,
            "star_price": vm.star_price,
            "image_url": f"/api/tma/vault/media/{vm.id}?uid={user.id}&v={variant}&sig={sig}",
        },
    }


@router.post("/chat")
async def tma_direct_chat(
    req: WebChatRequest,
    user: User = Depends(get_current_webapp_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Allows seamless in-app chatting inside the Mini App alongside the Telegram bot chat."""
    verdict = await enforce_safety_or_ban(db, user.tg_id, req.message, surface="tma_chat", user=user)
    if not verdict.allowed:
        raise HTTPException(status_code=400, detail="Blocked by 21+ Hard Safety Guardrail.")

    if not user.is_vip and user.energy_balance <= 0:
        raise HTTPException(status_code=402, detail="Out of energy. Top up Stars or unlock VIP.")

    persona = (await db.execute(select(Persona).where(Persona.id == user.active_persona_id))).scalar_one_or_none()
    if persona is None:
        raise HTTPException(status_code=400, detail="No active persona selected")

    rel = (
        await db.execute(
            select(Relationship).where(Relationship.user_id == user.id, Relationship.persona_id == persona.id)
        )
    ).scalar_one_or_none()
    if rel is None:
        rel = Relationship(user_id=user.id, persona_id=persona.id, intimacy_level=1, intimacy_xp=0)
        db.add(rel)
        await db.commit()
        await db.refresh(rel)

    if not user.is_vip:
        user.energy_balance = max(0, user.energy_balance - 1)

    rel.turns_count = (rel.turns_count or 0) + 1
    db.add(DbMessage(relationship_id=rel.id, role="user", content=req.message))
    await state_store.append_turn(rel.id, "user", req.message)

    recent_turns = await state_store.get_recent_turns(rel.id, limit=20)
    overused = detect_overused_phrases([t["content"] for t in recent_turns if t.get("role") == "assistant"])
    facts = await recall_relevant_facts(db, rel.id, req.message, top_k=3)

    gen = await generate_roleplay_reply(
        persona=persona,
        relationship=rel,
        recent_turns=recent_turns,
        user_text=req.message,
        lang=user.lang_code,
        recalled_facts=facts,
        overused_phrases=overused,
    )

    assistant_msg = DbMessage(
        relationship_id=rel.id,
        role="assistant",
        content=gen.reply_text,
        tokens_used=gen.tokens_used,
        inner_thought=gen.inner_thought or None,
        mood=gen.mood,
        suggested_choices_json=list(gen.suggested_choices) if gen.suggested_choices else None,
        thought_revealed=bool(user.is_vip or rel.intimacy_level >= 3),
    )
    db.add(assistant_msg)
    await state_store.append_turn(rel.id, "assistant", gen.reply_text)
    rel.intimacy_xp = (rel.intimacy_xp or 0) + XP_REWARDS["chat_turn"]
    rel.intimacy_level = compute_level_for_xp(rel.intimacy_xp)
    # Precise last_user_msg_at + touch_activity so the proactive worker measures idle from the user's actual last touch,
    # and so daily VIP quotas reset at UTC rollover for mini-app users too.
    now_utc = datetime.now(timezone.utc)
    rel.last_user_msg_at = now_utc
    rel.last_message_at = now_utc
    rel.proactive_pings_sent = 0
    user.touch_activity(now_utc)
    await db.commit()
    await db.refresh(assistant_msg)

    await update_relationship_memory_and_scene(db, rel, await state_store.get_recent_turns(rel.id, limit=10))

    # Auto-render a contextual photo if the LLM flagged trigger_photo OR the client explicitly requested one.
    # This matches the native Telegram chat flow and closes the parity gap called out in the P0 audit.
    photo_card: Optional[Dict[str, Any]] = None
    should_render_photo = bool(getattr(gen, "trigger_photo", False) or req.request_photo)
    if should_render_photo:
        try:
            scene_prompt = getattr(gen, "photo_scene_prompt", "") or "intimate candid mirror selfie, soft natural light"
            rating = getattr(gen, "photo_rating", "tease") or "tease"
            bundle = await generate_character_photo(persona, rel, scene_prompt, rating=rating)
            unlocked = bool(user.is_vip and user.daily_vip_photos_used < 30)
            if unlocked:
                user.daily_vip_photos_used += 1
            vm = VaultMedia(
                user_id=user.id,
                relationship_id=rel.id,
                persona_id=persona.id,
                rating=rating,
                caption=f"{persona.display_name(user.lang_code)} — Private",
                prompt_used=bundle.prompt_used,
                blurred_path=str(bundle.blurred_path),
                tease_path=str(bundle.tease_path),
                full_path=str(bundle.full_path),
                star_price=settings.photo_unlock_stars,
                is_unlocked=unlocked,
                unlock_source="vip_allowance" if unlocked else None,
            )
            db.add(vm)
            await db.flush()
            vm.tg_paid_payload = encode_stars_payload("photo_unlock", user.id, vm.id)
            await db.commit()
            variant = "full" if unlocked else "blurred"
            sig = _sign_media_token(vm.id, user.id, variant)
            photo_card = {
                "id": vm.id,
                "rating": vm.rating,
                "caption": vm.caption,
                "is_unlocked": vm.is_unlocked,
                "star_price": vm.star_price,
                "image_url": f"/api/tma/vault/media/{vm.id}?uid={user.id}&v={variant}&sig={sig}",
            }
        except Exception as photo_exc:
            # Never fail the chat reply because photo render hiccuped — log and continue.
            logging.getLogger(__name__).warning("auto photo-gen in /chat failed: %s", photo_exc)

    return {
        "reply": gen.reply_text,
        "assistant_message_id": assistant_msg.id,
        "mood": gen.mood,
        "suggested_choices": gen.suggested_choices,
        "has_hidden_thought": bool(gen.inner_thought),
        "thought_revealed": assistant_msg.thought_revealed,
        "thought_cost_energy": 0 if assistant_msg.thought_revealed else 1,
        "inner_thought": gen.inner_thought if assistant_msg.thought_revealed else None,
        "energy_balance": user.energy_balance,
        "intimacy": progress_to_next_level(rel.intimacy_xp),
        "scene_state": rel.scene_state_json,
        "photo": photo_card,
    }


class RevealThoughtRequest(BaseModel):
    message_id: int


@router.post("/reveal-thought")
async def tma_reveal_thought(
    req: RevealThoughtRequest,
    user: User = Depends(get_current_webapp_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Reveal a previously-hidden inner_thought on an assistant Message. Deducts 1 Energy for non-VIP users at L<3."""
    msg = (
        await db.execute(select(DbMessage).where(DbMessage.id == req.message_id))
    ).scalar_one_or_none()
    if msg is None or msg.role != "assistant" or not msg.inner_thought:
        raise HTTPException(status_code=404, detail="No inner thought found for this message")

    # IDOR guard: the message must belong to a relationship owned by this user.
    rel = (
        await db.execute(select(Relationship).where(Relationship.id == msg.relationship_id))
    ).scalar_one_or_none()
    if rel is None or rel.user_id != user.id:
        raise HTTPException(status_code=403, detail="Message does not belong to this user")

    if not msg.thought_revealed:
        if user.is_vip or rel.intimacy_level >= 3:
            msg.thought_revealed = True
        else:
            if (user.energy_balance or 0) < 1:
                raise HTTPException(status_code=402, detail="Need 1 Energy to read her mind")
            user.energy_balance -= 1
            msg.thought_revealed = True
        await db.commit()

    return {
        "ok": True,
        "message_id": msg.id,
        "inner_thought": msg.inner_thought,
        "mood": msg.mood,
        "energy_balance": user.energy_balance,
    }


@router.post("/checkout")
async def tma_create_checkout(
    req: CheckoutRequest,
    user: User = Depends(get_current_webapp_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    product = get_product(req.product_code)
    if product is None:
        raise HTTPException(status_code=404, detail="Unknown product")

    # Server-side welcome tripwire eligibility gate — stop the invoice from being minted at all.
    try:
        assert_welcome_tripwire_eligible(user, product.code)
    except TripwireNotEligibleError as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    # Strict IDOR guard on VaultMedia: only the owning user may create a checkout against their own media.
    if req.vault_media_id is not None:
        owned = (
            await db.execute(
                select(VaultMedia.id).where(
                    VaultMedia.id == req.vault_media_id,
                    VaultMedia.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if owned is None:
            raise HTTPException(status_code=403, detail="vault_media_id does not belong to this user")

    if req.provider == "tg_stars":
        invoice_url = await create_stars_webapp_invoice_link(
            bot=None,
            product_code=product.code,
            user_id=user.id,
            lang=user.lang_code,
            vault_media_id=req.vault_media_id,
        )
        return {"provider": "tg_stars", "invoice_url": invoice_url, "stars": product.stars_price}

    if req.provider == "cryptopay":
        inv = await create_cryptopay_invoice(
            product_code=product.code,
            user_id=user.id,
            asset=req.asset,
            vault_media_id=req.vault_media_id,
        )
        return {"provider": "cryptopay", **inv}

    if req.provider == "sbp":
        sbp = create_sbp_payment_link(
            product_code=product.code,
            user_id=user.id,
            vault_media_id=req.vault_media_id,
        )
        return {"provider": "sbp", **sbp}

    raise HTTPException(status_code=400, detail="Unsupported payment provider")
