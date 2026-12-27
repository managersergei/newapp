from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command
from aiogram.types import CallbackQuery, FSInputFile, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.stars import encode_stars_payload, send_paid_photo_with_vault_shield
from app.bot.keyboards import build_chat_action_bar_kb, build_paywall_kb, build_persona_carousel_kb
from app.config import settings
from app.core.image_pipeline import generate_character_photo
from app.core.intimacy import XP_REWARDS, compute_level_for_xp, progress_to_next_level
from app.core.llm_router import generate_roleplay_reply
from app.core.memory_engine import (
    detect_overused_phrases,
    recall_relevant_facts,
    split_into_human_bubbles,
    update_relationship_memory_and_scene,
)
from app.core.redis_store import state_store
from app.core.voice_pipeline import synthesize_voice_note
from app.db.models import Message as DbMessage, Persona, Relationship, User, VaultMedia

router = Router(name="chat_engine")


@router.message(Command("girls"))
async def cmd_girls(message: Message, db: AsyncSession, db_user: User) -> None:
    personas = (
        await db.execute(
            select(Persona)
            .where(
                Persona.is_active.is_(True),
                (Persona.is_custom.is_(False)) | (Persona.owner_user_id == db_user.id),
            )
            .order_by(Persona.is_custom.desc(), Persona.sort_order.asc())
        )
    ).scalars().all()
    txt = "Выбери героиню:" if db_user.lang_code.startswith("ru") else "Choose your companion:"
    await message.answer(txt, reply_markup=build_persona_carousel_kb(personas, db_user.lang_code))


@router.message(Command("status"))
async def cmd_status(message: Message, db: AsyncSession, db_user: User) -> None:
    is_ru = db_user.lang_code.startswith("ru")
    vip_label = "VIP Active" if db_user.is_vip else "Free / Energy"
    rel_line = ""
    if db_user.active_persona_id:
        rel = (
            await db.execute(
                select(Relationship).where(
                    Relationship.user_id == db_user.id,
                    Relationship.persona_id == db_user.active_persona_id,
                )
            )
        ).scalar_one_or_none()
        persona = (
            await db.execute(select(Persona).where(Persona.id == db_user.active_persona_id))
        ).scalar_one_or_none()
        if rel and persona:
            prog = progress_to_next_level(rel.intimacy_xp)
            rel_line = (
                f"\nСейчас рядом: {persona.display_name(db_user.lang_code)} | "
                f"Близость: Level {prog['level']}/5 ({prog['xp']}/{prog['next_xp']} XP)"
                if is_ru
                else f"\nActive: {persona.display_name(db_user.lang_code)} | "
                f"Intimacy: Level {prog['level']}/5 ({prog['xp']}/{prog['next_xp']} XP)"
            )

    text = (
        f"Статус: {vip_label}\nЭнергия: {db_user.energy_balance}{rel_line}"
        if is_ru
        else f"Plan: {vip_label}\nEnergy: {db_user.energy_balance}{rel_line}"
    )
    await message.answer(text, reply_markup=build_paywall_kb(db_user.lang_code))


async def _deliver_contextual_photo(
    message: Message,
    db: AsyncSession,
    user: User,
    persona: Persona,
    rel: Relationship,
    scene_prompt: str,
    rating: str,
) -> None:
    bundle = await generate_character_photo(
        persona=persona,
        relationship=rel,
        scene_hint=scene_prompt,
        rating=rating,
    )

    # VIP users get instant unlocked delivery within daily allowance (30/day)
    unlocked_immediately = False
    unlock_source = None
    if user.is_vip and user.daily_vip_photos_used < 30:
        user.daily_vip_photos_used += 1
        unlocked_immediately = True
        unlock_source = "vip_allowance"

    vault_item = VaultMedia(
        user_id=user.id,
        relationship_id=rel.id,
        persona_id=persona.id,
        rating=rating,
        caption=f"{persona.display_name(user.lang_code)} — {rel.scene_state_json.get('location', 'private')}",
        prompt_used=bundle.prompt_used,
        blurred_path=str(bundle.blurred_path),
        tease_path=str(bundle.tease_path),
        full_path=str(bundle.full_path),
        star_price=settings.photo_unlock_stars,
        is_unlocked=unlocked_immediately,
        unlock_source=unlock_source,
    )
    db.add(vault_item)
    await db.flush()
    vault_item.tg_paid_payload = encode_stars_payload("photo_unlock", user.id, vault_item.id)
    await db.commit()

    if unlocked_immediately:
        chat_img = bundle.tease_path if (rating == "nsfw" and settings.safe_stars_mode) else bundle.full_path
        await message.answer_photo(
            photo=FSInputFile(chat_img),
            caption=(
                "Открыто по твоему VIP-доступу (полный оригинал сохранён в 18+ Private Vault)."
                if user.lang_code.startswith("ru")
                else "Unlocked with your VIP Pass (full original saved in 18+ Private Vault)."
            ),
            reply_markup=build_chat_action_bar_kb(user.lang_code),
        )
    else:
        await send_paid_photo_with_vault_shield(
            bot=message.bot,
            chat_id=message.chat.id,
            vault_item=vault_item,
            lang=user.lang_code,
        )


@router.callback_query(F.data == "req_photo")
async def cb_request_photo(call: CallbackQuery, db: AsyncSession, db_user: User) -> None:
    if call.message is None:
        return
    await call.answer()
    prompt_msg = "скинь фото, в чём ты сейчас" if db_user.lang_code.startswith("ru") else "send me a selfie right now"
    await _process_user_turn(call.message, db, db_user, prompt_msg)


async def _process_user_turn(
    message: Message,
    db: AsyncSession,
    db_user: User,
    user_text: str,
) -> None:
    is_ru = db_user.lang_code.startswith("ru")

    async with state_store.user_lock(db_user.tg_id):
        # Ensure an active persona exists
        persona = None
        if db_user.active_persona_id:
            persona = (
                await db.execute(select(Persona).where(Persona.id == db_user.active_persona_id))
            ).scalar_one_or_none()
        if persona is None:
            persona = (
                await db.execute(select(Persona).where(Persona.is_active.is_(True)).order_by(Persona.sort_order.asc()))
            ).scalars().first()
            if persona is None:
                await message.answer("База персонажей пуста. Запусти scripts/seed_personas.py.")
                return
            db_user.active_persona_id = persona.id
            await db.commit()

        rel = (
            await db.execute(
                select(Relationship).where(
                    Relationship.user_id == db_user.id,
                    Relationship.persona_id == persona.id,
                )
            )
        ).scalar_one_or_none()
        if rel is None:
            rel = Relationship(user_id=db_user.id, persona_id=persona.id, intimacy_level=1, intimacy_xp=0)
            db.add(rel)
            await db.commit()
            await db.refresh(rel)

        # Dopamine-Peak Cliffhanger Paywall check
        if not db_user.is_vip and db_user.energy_balance <= 0:
            cliffhanger = (
                f"*{persona.display_name('ru')} печатает, затем останавливается на самом интересном месте...*\n\n"
                "У тебя закончилась бесплатная энергия. Пополни запас или включи VIP Безлимит, чтобы она продолжила сцену и открыла приватный доступ:"
                if is_ru
                else f"*{persona.display_name('en')} starts typing, stopping right at the cliffhanger...*\n\n"
                "You're out of energy. Top up or unlock VIP Unlimited so she doesn't hold back:"
            )
            await message.answer(cliffhanger, reply_markup=build_paywall_kb(db_user.lang_code))
            return

        if not db_user.is_vip:
            db_user.energy_balance = max(0, db_user.energy_balance - 1)

        rel.proactive_pings_sent = 0
        rel.turns_count = (rel.turns_count or 0) + 1
        now = datetime.now(timezone.utc)
        rel.last_user_msg_at = now
        rel.last_message_at = now

        # Persist user message
        db.add(DbMessage(relationship_id=rel.id, role="user", content=user_text))
        await state_store.append_turn(rel.id, "user", user_text)

        recent_turns = await state_store.get_recent_turns(rel.id, limit=22)
        assistant_recent = [t["content"] for t in recent_turns if t.get("role") == "assistant"]
        overused = detect_overused_phrases(assistant_recent)
        recalled_facts = await recall_relevant_facts(db, rel.id, user_text, top_k=3)

        await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
        gen = await generate_roleplay_reply(
            persona=persona,
            relationship=rel,
            recent_turns=recent_turns,
            user_text=user_text,
            lang=db_user.lang_code,
            recalled_facts=recalled_facts,
            overused_phrases=overused,
        )

        bubbles = split_into_human_bubbles(gen.reply_text, max_bubbles=2)
        for idx, bubble in enumerate(bubbles):
            if idx > 0:
                await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
                await asyncio.sleep(min(2.2, max(0.8, len(bubble) * 0.018)))
            kb = build_chat_action_bar_kb(db_user.lang_code) if idx == len(bubbles) - 1 else None
            await message.answer(bubble, reply_markup=kb)

        db.add(
            DbMessage(
                relationship_id=rel.id,
                role="assistant",
                content=gen.reply_text,
                media_type="paid_photo" if gen.trigger_photo else ("voice" if gen.trigger_voice else "none"),
                tokens_used=gen.tokens_used,
            )
        )
        await state_store.append_turn(rel.id, "assistant", gen.reply_text)

        # Award Intimacy XP
        old_lvl = rel.intimacy_level
        rel.intimacy_xp = (rel.intimacy_xp or 0) + XP_REWARDS["chat_turn"]
        rel.intimacy_level = compute_level_for_xp(rel.intimacy_xp)
        leveled_up = rel.intimacy_level > old_lvl
        await db.commit()

        if leveled_up:
            lvl_notice = (
                f"Уровень вашей близости вырос до {rel.intimacy_level}/5! {persona.display_name('ru')} теперь доверяет тебе гораздо больше."
                if is_ru
                else f"Intimacy increased to Level {rel.intimacy_level}/5! {persona.display_name('en')} is letting her guard down."
            )
            await message.answer(lvl_notice)

        # Multimodal Voice Delivery
        if gen.trigger_voice:
            can_send_voice = False
            if not db_user.free_voice_used:
                db_user.free_voice_used = True
                can_send_voice = True
            elif db_user.is_vip and db_user.daily_vip_voices_used < 30:
                db_user.daily_vip_voices_used += 1
                can_send_voice = True
            elif db_user.energy_balance >= settings.voice_energy_cost:
                db_user.energy_balance -= settings.voice_energy_cost
                can_send_voice = True

            if can_send_voice:
                await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.RECORD_VOICE)
                await asyncio.sleep(1.5)
                ogg_path = await synthesize_voice_note(persona, gen.reply_text)
                await message.answer_voice(voice=FSInputFile(ogg_path))
                await db.commit()

        # Multimodal Contextual Selfie Delivery (Telegram Stars Paid Media + Vault Shield)
        if gen.trigger_photo:
            await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.UPLOAD_PHOTO)
            await _deliver_contextual_photo(
                message=message,
                db=db,
                user=db_user,
                persona=persona,
                rel=rel,
                scene_prompt=gen.photo_scene_prompt,
                rating=gen.photo_rating,
            )

        # Refresh Dossier + Scene State Continuity
        updated_turns = await state_store.get_recent_turns(rel.id, limit=12)
        await update_relationship_memory_and_scene(db, rel, updated_turns)


@router.message(F.text & ~F.text.startswith("/"))
async def handle_free_text_chat(message: Message, db: AsyncSession, db_user: User) -> None:
    if not message.text:
        return
    await _process_user_turn(message, db, db_user, message.text)
