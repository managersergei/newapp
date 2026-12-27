from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.catalog import GIFTS, PRODUCTS, get_product
from app.billing.cryptopay import create_cryptopay_invoice
from app.billing.ledger import settle_paid_transaction
from app.billing.sbp_gateway import create_sbp_payment_link
from app.billing.stars import decode_stars_payload, encode_stars_payload, send_paid_photo_with_vault_shield, send_stars_invoice_in_chat
from app.bot.deeplink import parse_start_arg
from app.bot.native_tg_client import NativeTelegramClient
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
from app.core.safety_guard import enforce_safety_or_ban
from app.core.streak import claim_daily, get_streak_status
from app.core.stt_pipeline import transcribe_telegram_voice
from app.core.video_note_pipeline import synthesize_video_note
from app.core.voice_pipeline import synthesize_voice_note
from app.db.models import Message as DbMessage, Persona, Relationship, Transaction, User, VaultMedia
from app.db.session import AsyncSessionLocal

logger = logging.getLogger(__name__)


def _kb_carousel(personas: Sequence[Persona], lang: str) -> Dict[str, Any]:
    is_ru = lang.startswith("ru")
    rows: List[List[Dict[str, Any]]] = []
    if settings.webapp_public_url.startswith("https://"):
        rows.append(
            [
                {
                    "text": "Открыть Галерею и 18+ Vault (Mini App)" if is_ru else "Open Gallery & 18+ Vault (Mini App)",
                    "web_app": {"url": settings.webapp_public_url},
                }
            ]
        )
    for p in personas:
        tagline = (p.tagline_i18n or {}).get("ru" if is_ru else "en", "")
        rows.append(
            [
                {
                    "text": f"{p.display_name(lang)}, {p.age} — {tagline}"[:58],
                    "callback_data": f"pick_persona:{p.slug}",
                }
            ]
        )
    rows.append(
        [
            {"text": "VIP & Энергия" if is_ru else "VIP & Energy", "callback_data": "open_store"},
            {"text": "Партнёрка 35%" if is_ru else "35% Affiliate", "callback_data": "open_partner"},
            {"text": "EN / RU", "callback_data": "toggle_lang"},
        ]
    )
    return {"inline_keyboard": rows}


def _kb_chat_actions(lang: str) -> Dict[str, Any]:
    is_ru = lang.startswith("ru")
    rows: List[List[Dict[str, Any]]] = [
        [
            {"text": "Попросить фото" if is_ru else "Ask for Selfie", "callback_data": "req_photo"},
            {"text": "Сделать подарок" if is_ru else "Send Gift", "callback_data": "open_gifts"},
        ]
    ]
    if settings.webapp_public_url.startswith("https://"):
        rows.append(
            [
                {
                    "text": "Шкала близости и 18+ Vault" if is_ru else "Intimacy & 18+ Vault",
                    "web_app": {"url": f"{settings.webapp_public_url}?tab=vault"},
                }
            ]
        )
    return {"inline_keyboard": rows}


def _kb_paywall(lang: str, discount_pct: int = 0) -> Dict[str, Any]:
    is_ru = lang.startswith("ru")
    st = PRODUCTS["starter_pack"]
    vw = PRODUCTS["vip_week"]
    vm = PRODUCTS["vip_month"]
    s_p = int(round(st.stars_price * (100 - discount_pct) / 100.0))
    vw_p = int(round(vw.stars_price * (100 - discount_pct) / 100.0))
    vm_p = int(round(vm.stars_price * (100 - discount_pct) / 100.0))
    rows: List[List[Dict[str, Any]]] = [
        [
            {
                "text": f"Starter 160 {'Энергии' if is_ru else 'Energy'} — {s_p} Stars",
                "callback_data": f"buy_stars:starter_pack:{discount_pct}",
            }
        ],
        [
            {
                "text": f"VIP 7 {'Дней' if is_ru else 'Days'} — {vw_p} Stars",
                "callback_data": f"buy_stars:vip_week:{discount_pct}",
            }
        ],
        [
            {
                "text": f"VIP 30 {'Дней' if is_ru else 'Days'} — {vm_p} Stars",
                "callback_data": f"buy_stars:vip_month:{discount_pct}",
            }
        ],
        [
            {
                "text": f"USDT / TON (+{settings.crypto_bonus_pct}% {'бонус' if is_ru else 'Bonus'})",
                "callback_data": "buy_crypto:vip_month",
            }
        ],
    ]
    if is_ru:
        rows.append([{"text": f"СБП / Карта РФ — {st.rub_price} RUB", "callback_data": "buy_sbp:starter_pack"}])
    return {"inline_keyboard": rows}


def _kb_gifts(lang: str) -> Dict[str, Any]:
    is_ru = lang.startswith("ru")
    return {
        "inline_keyboard": [
            [
                {
                    "text": f"{g.title_ru if is_ru else g.title_en} (+{g.intimacy_xp_grant} XP) — {g.stars_price} Stars",
                    "callback_data": f"buy_stars:{code}:0",
                }
            ]
            for code, g in GIFTS.items()
        ]
    }


class NativeTelegramDispatcher:
    """
    Complete Telegram Bot update engine working directly over NativeTelegramClient (httpx).
    Zero external aiogram runtime dependency required; handles both webhook updates and getUpdates polling.
    """

    def __init__(self, client: NativeTelegramClient) -> None:
        self.client = client
        self._running = False

    async def _ensure_user(self, db: AsyncSession, tg_user: Dict[str, Any]) -> User:
        tg_id = int(tg_user["id"])
        user = (await db.execute(select(User).where(User.tg_id == tg_id))).scalar_one_or_none()
        if user is None:
            raw_lang = str(tg_user.get("language_code") or "en").lower()
            lang = "ru" if raw_lang.startswith(("ru", "uk", "be", "kk")) else "en"
            user = User(
                tg_id=tg_id,
                username=tg_user.get("username"),
                first_name=tg_user.get("first_name"),
                lang_code=lang,
                energy_balance=settings.free_start_energy,
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)
        else:
            # touch_activity bumps last_active_at AND resets daily VIP photo/voice quotas on UTC date rollover.
            user.touch_activity(datetime.now(timezone.utc))
            await db.commit()
        return user

    async def _activate_persona(
        self,
        db: AsyncSession,
        chat_id: int,
        user: User,
        persona: Persona,
        scene_slug: str = "default",
    ) -> None:
        is_ru = user.lang_code.startswith("ru")
        rel = (
            await db.execute(
                select(Relationship).where(Relationship.user_id == user.id, Relationship.persona_id == persona.id)
            )
        ).scalar_one_or_none()
        scenes = persona.opening_scenes_json or {}
        chosen = scenes.get(scene_slug) or scenes.get("default") or {}
        state_obj = {
            "location": chosen.get("location", "cozy bedroom with warm ambient light"),
            "outfit": chosen.get("outfit", "silk loungewear"),
            "mood": "intriguing",
        }
        if rel is None:
            rel = Relationship(
                user_id=user.id,
                persona_id=persona.id,
                active_scene_slug=scene_slug,
                scene_state_json=state_obj,
            )
            db.add(rel)
            await db.flush()
        else:
            rel.active_scene_slug = scene_slug
            rel.scene_state_json = state_obj
            rel.proactive_pings_sent = 0

        user.active_persona_id = persona.id
        await db.commit()
        await state_store.clear_window(rel.id)

        hook = chosen.get("hook_ru" if is_ru else "hook_en") or (
            f"*смотрит прямо в глаза* привет. я {persona.display_name('ru')}."
            if is_ru
            else f"*meets your gaze* hey there. I'm {persona.display_name('en')}."
        )
        photo = await generate_character_photo(persona, rel, "candid welcome portrait", rating="sfw")
        await self.client.send_photo_file(
            chat_id=chat_id,
            photo_path=photo.tease_path,
            caption=f"{persona.display_name(user.lang_code)}, {persona.age}\n\n{hook}",
            reply_markup=_kb_chat_actions(user.lang_code),
        )
        db.add(DbMessage(relationship_id=rel.id, role="assistant", content=hook, media_type="photo"))
        await state_store.append_turn(rel.id, "assistant", hook)

        if not user.free_voice_used:
            await self.client.send_chat_action(chat_id, "record_voice")
            ogg = await synthesize_voice_note(persona, hook)
            await self.client.send_voice_file(chat_id=chat_id, ogg_path=ogg)
            user.free_voice_used = True

        # Deep-link scene starts (scene_* via /start arg) earn a free 360x360 video note from the heroine —
        # massive first-impression hook on cold prelander traffic. Default "/start" without a scene skips this.
        if scene_slug and scene_slug != "default":
            try:
                mp4_path = await synthesize_video_note(
                    persona=persona,
                    relationship=rel,
                    source_image_path=photo.tease_path,
                    scene_caption=hook,
                    duration_s=3.5,
                )
                await self.client.send_video_note_file(chat_id=chat_id, mp4_path=mp4_path)
            except Exception as exc:
                logger.warning("Video note render skipped: %s", exc)

        rel.last_message_at = datetime.now(timezone.utc)
        await db.commit()

    async def _handle_chat_turn(self, db: AsyncSession, chat_id: int, user: User, user_text: str) -> None:
        is_ru = user.lang_code.startswith("ru")
        async with state_store.user_lock(user.tg_id):
            persona = None
            if user.active_persona_id:
                persona = (await db.execute(select(Persona).where(Persona.id == user.active_persona_id))).scalar_one_or_none()
            if persona is None:
                persona = (
                    await db.execute(select(Persona).where(Persona.is_active.is_(True)).order_by(Persona.sort_order.asc()))
                ).scalars().first()
                if persona is None:
                    return
                user.active_persona_id = persona.id
                await db.commit()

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

            if not user.is_vip and user.energy_balance <= 0:
                cliff = (
                    f"*{persona.display_name('ru')} останавливается на самом интересном месте...*\n\n"
                    "Бесплатная энергия закончилась. Открой пакет Stars или VIP Безлимит, чтобы продолжить:"
                    if is_ru
                    else f"*{persona.display_name('en')} pauses right at the cliffhanger...*\n\n"
                    "Out of energy. Top up Stars or unlock VIP Unlimited so she doesn't hold back:"
                )
                await self.client.send_message(chat_id, cliff, reply_markup=_kb_paywall(user.lang_code))
                return

            if not user.is_vip:
                user.energy_balance = max(0, user.energy_balance - 1)

            rel.proactive_pings_sent = 0
            rel.turns_count = (rel.turns_count or 0) + 1
            now = datetime.now(timezone.utc)
            rel.last_user_msg_at = now
            rel.last_message_at = now

            db.add(DbMessage(relationship_id=rel.id, role="user", content=user_text))
            await state_store.append_turn(rel.id, "user", user_text)

            recent = await state_store.get_recent_turns(rel.id, limit=22)
            overused = detect_overused_phrases([t["content"] for t in recent if t.get("role") == "assistant"])
            facts = await recall_relevant_facts(db, rel.id, user_text, top_k=3)

            await self.client.send_chat_action(chat_id, "typing")
            gen = await generate_roleplay_reply(
                persona=persona,
                relationship=rel,
                recent_turns=recent,
                user_text=user_text,
                lang=user.lang_code,
                recalled_facts=facts,
                overused_phrases=overused,
            )

            bubbles = split_into_human_bubbles(gen.reply_text, max_bubbles=2)
            for i, b in enumerate(bubbles):
                if i > 0 and not self.client.is_dry_mode:
                    await self.client.send_chat_action(chat_id, "typing")
                    await asyncio.sleep(0.9)
                kb = _kb_chat_actions(user.lang_code) if i == len(bubbles) - 1 else None
                await self.client.send_message(chat_id, b, reply_markup=kb)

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
            await db.commit()
            await db.refresh(assistant_msg)

            # Plot-Choice Chips + Read-Her-Mind nudge in TG: one extra message with up to 3 chips.
            chip_rows: List[List[Dict[str, Any]]] = []
            if gen.suggested_choices:
                for idx, choice in enumerate(gen.suggested_choices[:3]):
                    label = choice[:48]
                    chip_rows.append([{"text": label, "callback_data": f"act_choice:{assistant_msg.id}:{idx}"}])
            if gen.inner_thought:
                thought_label = (
                    "🫦 Прочитать её мысли" if user.lang_code.startswith("ru") else "🫦 Read her mind"
                )
                chip_rows.append([{"text": thought_label, "callback_data": f"read_mind:{assistant_msg.id}"}])
            if chip_rows:
                await self.client.send_message(
                    chat_id,
                    "·" if not user.lang_code.startswith("ru") else "·",
                    reply_markup={"inline_keyboard": chip_rows},
                )

            if gen.trigger_voice:
                can_v = False
                if not user.free_voice_used:
                    user.free_voice_used = True
                    can_v = True
                elif user.is_vip and user.daily_vip_voices_used < 30:
                    user.daily_vip_voices_used += 1
                    can_v = True
                elif user.energy_balance >= settings.voice_energy_cost:
                    user.energy_balance -= settings.voice_energy_cost
                    can_v = True
                if can_v:
                    ogg = await synthesize_voice_note(persona, gen.reply_text)
                    await self.client.send_voice_file(chat_id, ogg)
                    await db.commit()

            if gen.trigger_photo:
                bundle = await generate_character_photo(persona, rel, gen.photo_scene_prompt, gen.photo_rating)
                unlocked = bool(user.is_vip and user.daily_vip_photos_used < 30)
                if unlocked:
                    user.daily_vip_photos_used += 1
                vm = VaultMedia(
                    user_id=user.id,
                    relationship_id=rel.id,
                    persona_id=persona.id,
                    rating=gen.photo_rating,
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

                if unlocked:
                    p_img = bundle.tease_path if (gen.photo_rating == "nsfw" and settings.safe_stars_mode) else bundle.full_path
                    await self.client.send_photo_file(chat_id, p_img, caption="VIP Unlocked (18+ Vault saved)")
                else:
                    await send_paid_photo_with_vault_shield(self.client, chat_id, vm, lang=user.lang_code)

            await update_relationship_memory_and_scene(db, rel, await state_store.get_recent_turns(rel.id, limit=10))

    async def process_update(self, update: Dict[str, Any]) -> None:
        # 1. Pre-Checkout Query (Telegram Stars XTR)
        if "pre_checkout_query" in update:
            pcq = update["pre_checkout_query"]
            try:
                p_code, _, _ = decode_stars_payload(pcq.get("invoice_payload", ""))
                ok = get_product(p_code) is not None
                await self.client.answer_pre_checkout_query(pcq["id"], ok=ok, error_message="" if ok else "Unknown item")
            except Exception:
                await self.client.answer_pre_checkout_query(pcq["id"], ok=False, error_message="Bad payload")
            return

        async with AsyncSessionLocal() as db:
            # 2. Native Paid Media Purchased event
            if "purchased_paid_media" in update:
                ppm = update["purchased_paid_media"]
                user = await self._ensure_user(db, ppm["from"])
                payload = ppm.get("paid_media_payload", "")
                if payload.startswith("vp:"):
                    p_code, _, vm_id = decode_stars_payload(payload)
                    await settle_paid_transaction(
                        db=db,
                        user=user,
                        provider="tg_stars",
                        external_tx_id=f"paid_media_{user.tg_id}_{payload}",
                        product_code=p_code,
                        amount=float(settings.photo_unlock_stars),
                        currency="XTR",
                        vault_media_id=vm_id,
                    )
                return

            # 3. Callback Queries
            if "callback_query" in update:
                cq = update["callback_query"]
                user = await self._ensure_user(db, cq["from"])
                if user.is_banned:
                    return
                await self.client.answer_callback_query(cq["id"])
                chat_id = int((cq.get("message") or {}).get("chat", {}).get("id") or user.tg_id)
                data = cq.get("data") or ""

                if data == "toggle_lang":
                    user.lang_code = "en" if user.lang_code.startswith("ru") else "ru"
                    await db.commit()
                    personas = (
                        await db.execute(
                            select(Persona).where(Persona.is_active.is_(True), Persona.is_custom.is_(False)).order_by(Persona.sort_order.asc())
                        )
                    ).scalars().all()
                    msg = "Язык переключён на Русский." if user.lang_code == "ru" else "Language switched to English."
                    await self.client.send_message(chat_id, msg, reply_markup=_kb_carousel(personas, user.lang_code))
                elif data.startswith("pick_persona:"):
                    slug = data.split(":", 1)[1]
                    p = (await db.execute(select(Persona).where(Persona.slug == slug))).scalar_one_or_none()
                    if p:
                        await self._activate_persona(db, chat_id, user, p)
                elif data == "req_photo":
                    txt = "скинь фото, в чём ты сейчас" if user.lang_code.startswith("ru") else "send me a selfie right now"
                    await self._handle_chat_turn(db, chat_id, user, txt)
                elif data == "open_store":
                    await self.client.send_message(
                        chat_id,
                        f"Energy: {user.energy_balance} | VIP: {'Yes' if user.is_vip else 'No'}",
                        reply_markup=_kb_paywall(user.lang_code),
                    )
                elif data == "open_gifts":
                    await self.client.send_message(
                        chat_id,
                        "Выбери подарок для мгновенного буста близости:" if user.lang_code.startswith("ru") else "Pick a gift to boost intimacy:",
                        reply_markup=_kb_gifts(user.lang_code),
                    )
                elif data == "open_partner":
                    await self._send_partner_info(db, chat_id, user)
                elif data.startswith("act_choice:"):
                    try:
                        _, msg_id_s, idx_s = data.split(":")
                        msg_id, idx = int(msg_id_s), int(idx_s)
                    except (ValueError, IndexError):
                        return
                    asst_msg = (
                        await db.execute(select(DbMessage).where(DbMessage.id == msg_id))
                    ).scalar_one_or_none()
                    if asst_msg is None or not asst_msg.suggested_choices_json:
                        return
                    rel_for_msg = (
                        await db.execute(select(Relationship).where(Relationship.id == asst_msg.relationship_id))
                    ).scalar_one_or_none()
                    if rel_for_msg is None or rel_for_msg.user_id != user.id:
                        return
                    if 0 <= idx < len(asst_msg.suggested_choices_json):
                        chosen_text = asst_msg.suggested_choices_json[idx]
                        await self._handle_chat_turn(db, chat_id, user, chosen_text)
                elif data.startswith("read_mind:"):
                    try:
                        msg_id = int(data.split(":", 1)[1])
                    except ValueError:
                        return
                    asst_msg = (
                        await db.execute(select(DbMessage).where(DbMessage.id == msg_id))
                    ).scalar_one_or_none()
                    if asst_msg is None or asst_msg.role != "assistant" or not asst_msg.inner_thought:
                        return
                    rel_for_msg = (
                        await db.execute(select(Relationship).where(Relationship.id == asst_msg.relationship_id))
                    ).scalar_one_or_none()
                    if rel_for_msg is None or rel_for_msg.user_id != user.id:
                        return
                    is_ru = user.lang_code.startswith("ru")
                    if not asst_msg.thought_revealed:
                        if user.is_vip or rel_for_msg.intimacy_level >= 3:
                            asst_msg.thought_revealed = True
                        else:
                            if (user.energy_balance or 0) < 1:
                                await self.client.send_message(
                                    chat_id,
                                    "Нужна 1 Energy чтобы заглянуть ей в голову." if is_ru else "Need 1 Energy to read her mind.",
                                )
                                return
                            user.energy_balance -= 1
                            asst_msg.thought_revealed = True
                        await db.commit()
                    header = "💭 её мысли сейчас:" if is_ru else "💭 she's thinking:"
                    await self.client.send_message(chat_id, f"{header}\n\n*{asst_msg.inner_thought}*")
                elif data.startswith("buy_stars:"):
                    _, code, disc = data.split(":")
                    await send_stars_invoice_in_chat(self.client, chat_id, code, user.id, user.lang_code, discount_pct=int(disc))
                elif data.startswith("buy_crypto:"):
                    _, code = data.split(":", 1)
                    inv = await create_cryptopay_invoice(code, user.id, asset="USDT")
                    kb = {"inline_keyboard": [[{"text": f"Pay {inv['amount']} USDT (+{inv['bonus_pct']}%)", "url": inv["pay_url"]}]]}
                    await self.client.send_message(chat_id, "@CryptoBot invoice ready:", reply_markup=kb)
                elif data.startswith("buy_sbp:"):
                    _, code = data.split(":", 1)
                    sbp = create_sbp_payment_link(code, user.id)
                    kb = {"inline_keyboard": [[{"text": f"СБП {sbp['amount_rub']} RUB", "url": sbp["pay_url"]}]]}
                    await self.client.send_message(chat_id, "Оплата через СБП:", reply_markup=kb)
                return

            # 4. Messages & Successful Payments
            if "message" in update:
                msg = update["message"]
                tg_from = msg.get("from")
                if not tg_from:
                    return
                if not await state_store.check_rate_limit(int(tg_from["id"]), max_per_minute=24):
                    return

                user = await self._ensure_user(db, tg_from)
                if user.is_banned:
                    return
                chat_id = int(msg["chat"]["id"])

                if "successful_payment" in msg:
                    sp = msg["successful_payment"]
                    p_code, _, vm_id = decode_stars_payload(sp["invoice_payload"])
                    out = await settle_paid_transaction(
                        db=db,
                        user=user,
                        provider="tg_stars",
                        external_tx_id=sp["telegram_payment_charge_id"],
                        product_code=p_code,
                        amount=float(sp["total_amount"]),
                        currency=sp["currency"],
                        vault_media_id=vm_id,
                    )
                    await self.client.send_message(
                        chat_id,
                        f"Activated: {out.product.title_ru if user.lang_code.startswith('ru') else out.product.title_en}. Energy: {user.energy_balance}",
                    )
                    # Gift parity: when a Gift is purchased, settle_paid_transaction mutates scene_state_json
                    # (outfit for lingerie, location for hotel, mood for wine). We also render a fresh
                    # contextual VaultMedia so the user immediately sees the gift effect — matching the aiogram flow.
                    if out.product.kind == "gift" and out.product.gift_scene_prompt and user.active_persona_id:
                        persona_obj = (
                            await db.execute(select(Persona).where(Persona.id == user.active_persona_id))
                        ).scalar_one_or_none()
                        if persona_obj is not None:
                            rel_obj = (
                                await db.execute(
                                    select(Relationship).where(
                                        Relationship.user_id == user.id,
                                        Relationship.persona_id == persona_obj.id,
                                    )
                                )
                            ).scalar_one_or_none()
                            if rel_obj is not None:
                                bundle = await generate_character_photo(
                                    persona_obj, rel_obj, out.product.gift_scene_prompt, rating="tease"
                                )
                                vm_gift = VaultMedia(
                                    user_id=user.id,
                                    relationship_id=rel_obj.id,
                                    persona_id=persona_obj.id,
                                    rating="tease",
                                    caption=f"Gift reaction — {out.product.code}",
                                    prompt_used=bundle.prompt_used,
                                    blurred_path=str(bundle.blurred_path),
                                    tease_path=str(bundle.tease_path),
                                    full_path=str(bundle.full_path),
                                    star_price=settings.photo_unlock_stars,
                                    is_unlocked=True,
                                    unlock_source="gift",
                                )
                                db.add(vm_gift)
                                await db.flush()
                                vm_gift.tg_paid_payload = encode_stars_payload("photo_unlock", user.id, vm_gift.id)
                                # Track the gift "obsession" counter in scene state for future escalation.
                                scene_mut = dict(rel_obj.scene_state_json or {})
                                scene_mut["gift_obsession"] = int(scene_mut.get("gift_obsession", 0)) + 1
                                rel_obj.scene_state_json = scene_mut
                                await db.commit()
                                reaction = (
                                    "*медленно открывает коробку и затихает на пару секунд*"
                                    if user.lang_code.startswith("ru")
                                    else "*slowly unwraps it and goes quiet for a beat*"
                                )
                                await self.client.send_photo_file(
                                    chat_id=chat_id,
                                    photo_path=str(bundle.tease_path),
                                    caption=reaction,
                                )
                    return

                # Incoming Voice from the USER — transcribe via Whisper-compatible STT and treat as a chat turn.
                if "voice" in msg or "audio" in msg:
                    voice_obj = msg.get("voice") or msg.get("audio") or {}
                    file_id = voice_obj.get("file_id")
                    if file_id:
                        transcript = await transcribe_telegram_voice(
                            file_id=file_id,
                            bot_token=settings.bot_token,
                            lang_hint=user.lang_code,
                        )
                        if transcript:
                            await self._handle_chat_turn(db, chat_id, user, transcript)
                        else:
                            fallback = (
                                "хм, не услышала твой голосовой — попробуй ещё раз или напиши текстом."
                                if user.lang_code.startswith("ru")
                                else "I couldn't quite catch that voice note — try again or type it out."
                            )
                            await self.client.send_message(chat_id, fallback)
                    return

                text = (msg.get("text") or msg.get("caption") or "").strip()
                if not text:
                    return

                if text.startswith("/start"):
                    parts = text.split(maxsplit=1)
                    arg = parts[1] if len(parts) > 1 else ""
                    scene_slug, ref_id, src = parse_start_arg(arg)
                    if src and not user.source_tag:
                        user.source_tag = src
                    if ref_id and ref_id != user.id and not user.referrer_user_id:
                        if (await db.execute(select(User.id).where(User.id == ref_id))).scalar_one_or_none():
                            user.referrer_user_id = ref_id
                    await db.commit()

                    personas = (
                        await db.execute(
                            select(Persona).where(Persona.is_active.is_(True), Persona.is_custom.is_(False)).order_by(Persona.sort_order.asc())
                        )
                    ).scalars().all()

                    if scene_slug and personas:
                        chosen_p = next((p for p in personas if scene_slug in (p.opening_scenes_json or {})), personas[0])
                        await self._activate_persona(db, chat_id, user, chosen_p, scene_slug=scene_slug)
                        return

                    intro = (
                        "Выбери спутницу на эту ночь (строго 21+). Каждая помнит твои привычки, записывает голосовые с дыханием и присылает личные фото по сюжету:"
                        if user.lang_code.startswith("ru")
                        else "Choose who you want to spend tonight with (strictly 21+). Persistent memory, breathy voice notes, and private contextual photos:"
                    )
                    await self.client.send_message(chat_id, intro, reply_markup=_kb_carousel(personas, user.lang_code))
                    return

                if text.startswith("/lang"):
                    user.lang_code = "en" if user.lang_code.startswith("ru") else "ru"
                    await db.commit()
                    await self.client.send_message(
                        chat_id,
                        "Язык переключён на Русский." if user.lang_code == "ru" else "Language switched to English.",
                    )
                    return

                if text.startswith("/girls"):
                    personas = (
                        await db.execute(
                            select(Persona)
                            .where(Persona.is_active.is_(True), (Persona.is_custom.is_(False)) | (Persona.owner_user_id == user.id))
                            .order_by(Persona.is_custom.desc(), Persona.sort_order.asc())
                        )
                    ).scalars().all()
                    await self.client.send_message(chat_id, "Select companion:", reply_markup=_kb_carousel(personas, user.lang_code))
                    return

                if text.startswith("/vip"):
                    await self.client.send_message(chat_id, "VIP & Energy:", reply_markup=_kb_paywall(user.lang_code))
                    return

                if text.startswith("/gifts"):
                    await self.client.send_message(chat_id, "Virtual Gifts:", reply_markup=_kb_gifts(user.lang_code))
                    return

                if text.startswith("/partner"):
                    await self._send_partner_info(db, chat_id, user)
                    return

                if text.startswith("/status"):
                    prog_txt = f"Energy: {user.energy_balance} | VIP: {'Active' if user.is_vip else 'No'}"
                    await self.client.send_message(chat_id, prog_txt, reply_markup=_kb_paywall(user.lang_code))
                    return

                if text.startswith("/daily"):
                    is_ru = user.lang_code.startswith("ru")
                    status = get_streak_status(user)
                    if status.can_claim_today:
                        result = claim_daily(user)
                        if result.claimed:
                            await db.commit()
                            bonus_line = (
                                "\n🎁 + бесплатный Tease в Vault" if result.reward_day7_tease and is_ru
                                else ("\n🎁 + free Tease in Vault" if result.reward_day7_tease else "")
                            )
                            msg_txt = (
                                f"🔥 День {result.streak_days} серии!\n+{result.reward_energy} Energy сейчас на счёт.{bonus_line}\n\n"
                                f"Лучшая серия: {result.streak_best} дн. Возвращайся завтра — не рви цепочку."
                                if is_ru
                                else
                                f"🔥 Day {result.streak_days} of your streak!\n+{result.reward_energy} Energy credited.{bonus_line}\n\n"
                                f"Best streak: {result.streak_best} days. Come back tomorrow — don't break it."
                            )
                            await self.client.send_message(chat_id, msg_txt)
                            return
                    msg_txt = (
                        f"⏳ Ты уже забрал награду сегодня.\nСерия: {status.streak_days} дн. (лучшая: {status.streak_best}).\n"
                        f"Завтра тебя ждут +{status.next_reward_energy} Energy."
                        if is_ru
                        else
                        f"⏳ You already claimed today.\nStreak: {status.streak_days} days (best: {status.streak_best}).\n"
                        f"Tomorrow unlocks +{status.next_reward_energy} Energy."
                    )
                    await self.client.send_message(chat_id, msg_txt)
                    return

                # Hard Safety Guardrail before any AI engine call
                verdict = await enforce_safety_or_ban(db, user.tg_id, text, surface="telegram_chat", user=user)
                if not verdict.allowed:
                    block_msg = (
                        "Запрос заблокирован фильтром безопасности: разрешены строго совершеннолетние персонажи (21+)."
                        if user.lang_code.startswith("ru")
                        else "Blocked by safety filter: strictly 21+ adult personas and scenarios only."
                    )
                    await self.client.send_message(chat_id, block_msg)
                    return

                await self._handle_chat_turn(db, chat_id, user, text)

    async def _send_partner_info(self, db: AsyncSession, chat_id: int, user: User) -> None:
        inv_cnt = (await db.execute(select(func.count(User.id)).where(User.referrer_user_id == user.id))).scalar_one()
        tx_cnt = (
            await db.execute(select(func.count(Transaction.id)).where(Transaction.partner_user_id == user.id, Transaction.status == "paid"))
        ).scalar_one()
        ref = f"https://t.me/{settings.bot_username}?start=ref_{user.id}"
        boss = f"https://t.me/{settings.bot_username}?start=scene_strict_boss_partner{user.id}"
        txt = (
            f"Affiliate {settings.partner_revshare_pct}% Lifetime RevShare\n"
            f"Invited: {inv_cnt} | Paid TX: {tx_cnt}\n"
            f"Available: ${user.partner_balance_usd:.2f} USDT\n\n"
            f"Direct: {ref}\nStory Hook (x2.8 CR): {boss}"
        )
        await self.client.send_message(chat_id, txt)

    async def start_polling(self) -> None:
        self._running = True
        offset = 0
        logger.info("NativeTelegramDispatcher long-polling started.")
        while self._running:
            try:
                updates = await self.client.get_updates(offset=offset, timeout=25)
                for upd in updates:
                    offset = max(offset, int(upd["update_id"]) + 1)
                    await self.process_update(upd)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Polling retry after error: %s", exc)
                await asyncio.sleep(3.0)
