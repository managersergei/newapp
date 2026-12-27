from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Optional

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, FSInputFile, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.deeplink import parse_start_arg as _parse_start_arg
from app.bot.keyboards import build_chat_action_bar_kb, build_persona_carousel_kb
from app.core.image_pipeline import generate_character_photo
from app.core.redis_store import state_store
from app.core.voice_pipeline import synthesize_voice_note
from app.db.models import Message as DbMessage, Persona, Relationship, User

router = Router(name="start_deeplink")


async def _activate_persona_and_send_hook(
    message: Message,
    db: AsyncSession,
    user: User,
    persona: Persona,
    scene_slug: str = "default",
) -> None:
    is_ru = user.lang_code.startswith("ru")
    rel = (
        await db.execute(
            select(Relationship).where(
                Relationship.user_id == user.id,
                Relationship.persona_id == persona.id,
            )
        )
    ).scalar_one_or_none()

    scenes = persona.opening_scenes_json or {}
    chosen_scene = scenes.get(scene_slug) or scenes.get("default") or {}
    init_location = chosen_scene.get("location", "cozy bedroom with warm ambient light")
    init_outfit = chosen_scene.get("outfit", "silk loungewear")

    if rel is None:
        rel = Relationship(
            user_id=user.id,
            persona_id=persona.id,
            active_scene_slug=scene_slug,
            intimacy_xp=0,
            intimacy_level=1,
            scene_state_json={"location": init_location, "outfit": init_outfit, "mood": "intriguing"},
        )
        db.add(rel)
        await db.flush()
    else:
        rel.active_scene_slug = scene_slug
        rel.scene_state_json = {"location": init_location, "outfit": init_outfit, "mood": "intriguing"}
        rel.proactive_pings_sent = 0

    user.active_persona_id = persona.id
    await db.commit()
    await state_store.clear_window(rel.id)

    hook_text = (
        chosen_scene.get("hook_ru")
        if is_ru
        else chosen_scene.get("hook_en")
    ) or (
        f"*смотрит прямо в глаза с лёгкой полуулыбкой* ну привет. я {persona.display_name('ru')}. кажется, вечер перестаёт быть скучным... с чего начнём?"
        if is_ru
        else f"*meets your gaze with a slow teasing smile* hey there. I'm {persona.display_name('en')}. looks like tonight just got interesting... what's on your mind?"
    )

    # Generate welcome SFW/Tease portrait card
    photo_bundle = await generate_character_photo(
        persona=persona,
        relationship=rel,
        scene_hint="candid eye-contact welcome portrait",
        rating="sfw",
    )

    await message.answer_photo(
        photo=FSInputFile(photo_bundle.tease_path),
        caption=f"{persona.display_name(user.lang_code)}, {persona.age}\n\n{hook_text}",
        reply_markup=build_chat_action_bar_kb(user.lang_code),
    )

    db.add(
        DbMessage(
            relationship_id=rel.id,
            role="assistant",
            content=hook_text,
            media_type="photo",
            media_file_id=str(photo_bundle.tease_path),
        )
    )
    await state_store.append_turn(rel.id, "assistant", hook_text)

    # Free first breathy voice note hook for maximum D1 conversion
    if not user.free_voice_used:
        await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.RECORD_VOICE)
        await asyncio.sleep(1.2)
        voice_ogg = await synthesize_voice_note(persona, hook_text)
        await message.answer_voice(voice=FSInputFile(voice_ogg))
        user.free_voice_used = True

    rel.last_message_at = datetime.now(timezone.utc)
    await db.commit()


@router.message(CommandStart())
async def cmd_start(message: Message, db: AsyncSession, db_user: User) -> None:
    parts = (message.text or "").split(maxsplit=1)
    raw_arg = parts[1] if len(parts) > 1 else ""
    scene_slug, referrer_id, source_tag = _parse_start_arg(raw_arg)

    changed = False
    if source_tag and not db_user.source_tag:
        db_user.source_tag = source_tag
        changed = True
    if referrer_id and referrer_id != db_user.id and not db_user.referrer_user_id:
        ref_exists = (await db.execute(select(User.id).where(User.id == referrer_id))).scalar_one_or_none()
        if ref_exists:
            db_user.referrer_user_id = referrer_id
            changed = True
    if changed:
        await db.commit()

    personas = (
        await db.execute(
            select(Persona)
            .where(Persona.is_active.is_(True), Persona.is_custom.is_(False))
            .order_by(Persona.sort_order.asc())
        )
    ).scalars().all()

    # Story Deep-Link instant entry (2.8x higher conversion than generic menu)
    if scene_slug and personas:
        matched_persona: Optional[Persona] = None
        for p in personas:
            if scene_slug in (p.opening_scenes_json or {}):
                matched_persona = p
                break
        if matched_persona is None:
            matched_persona = personas[0]
        await _activate_persona_and_send_hook(message, db, db_user, matched_persona, scene_slug=scene_slug)
        return

    is_ru = db_user.lang_code.startswith("ru")
    intro = (
        "Выбери девушку, с которой хочешь остаться наедине сегодня.\n\n"
        "Каждая помнит твоё имя, привычки и детали прошлых ночей, записывает голосовые с дыханием и присылает личные фото по контексту вашего разговора (строго 21+)."
        if is_ru
        else "Choose who you want to spend tonight with.\n\n"
        "Every woman here remembers your name, habits, and past conversations, sends breathy voice notes, and shares private contextual photos (strictly 21+)."
    )
    await message.answer(intro, reply_markup=build_persona_carousel_kb(personas, db_user.lang_code))


@router.callback_query(F.data.startswith("pick_persona:"))
async def cb_pick_persona(call: CallbackQuery, db: AsyncSession, db_user: User) -> None:
    slug = (call.data or "").split(":", 1)[1]
    persona = (await db.execute(select(Persona).where(Persona.slug == slug))).scalar_one_or_none()
    if persona is None or call.message is None:
        await call.answer("Персонаж не найден", show_alert=True)
        return
    await call.answer()
    await _activate_persona_and_send_hook(call.message, db, db_user, persona, scene_slug="default")
