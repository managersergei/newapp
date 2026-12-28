from __future__ import annotations

import asyncio
import json as _json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.catalog import GIFTS, PRODUCTS, get_product
from app.billing.cryptopay import create_cryptopay_invoice
from app.billing.ledger import settle_paid_transaction
from app.billing.sbp_gateway import create_sbp_payment_link
from app.billing.stars import (
    decode_stars_payload,
    encode_stars_payload,
    send_paid_photo_with_vault_shield,
    send_stars_invoice_in_chat,
)
from app.bot.deeplink import parse_start_arg
from app.bot.keyboards import (
    mood_prefix,
    native_chat_action_bar,
    native_diary,
    native_gifts,
    native_help,
    native_partner,
    native_paywall,
    native_persona_carousel,
    native_plot_chips,
    native_streak,
    native_vault,
    typing_dwell_seconds,
)
from app.bot.native_tg_client import NativeTelegramClient
from app.config import settings
from app.core.copy import t as copy_t
from app.core.image_pipeline import generate_character_photo
from app.core.intimacy import XP_REWARDS, compute_level_for_xp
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
from app.db.models import (
    MemoryFact,
    Message as DbMessage,
    Persona,
    Relationship,
    Transaction,
    User,
    VaultMedia,
)
from app.db.session import AsyncSessionLocal

logger = logging.getLogger(__name__)


WELCOME_PHOTO_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "branding" / "welcome.jpg"


class NativeTelegramDispatcher:
    """
    Complete Telegram Bot update engine working directly over NativeTelegramClient (httpx).
    Zero external aiogram runtime dependency required; handles both webhook updates and getUpdates polling.
    """

    def __init__(self, client: NativeTelegramClient) -> None:
        self.client = client
        self._running = False

    # -------------------------- helpers --------------------------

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
            user.touch_activity(datetime.now(timezone.utc))
            await db.commit()
        return user

    async def _active_personas(self, db: AsyncSession) -> List[Persona]:
        q = (
            select(Persona)
            .where(Persona.is_active.is_(True), Persona.is_custom.is_(False))
            .order_by(Persona.sort_order.asc())
        )
        return list((await db.execute(q)).scalars().all())

    async def _last_active_persona_slug(self, db: AsyncSession, user: User) -> Optional[str]:
        if not user.active_persona_id:
            return None
        p = (
            await db.execute(select(Persona).where(Persona.id == user.active_persona_id))
        ).scalar_one_or_none()
        return p.slug if p else None

    def _format_vip_until(self, user: User) -> str:
        if not user.vip_until:
            return "—"
        dt = user.vip_until
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.strftime("%d.%m")

    @staticmethod
    def _opening_choices(lang: str) -> List[str]:
        if lang.startswith("ru"):
            return ["наливай и расскажи о себе", "подойди ближе", "сними это с меня"]
        return ["pour us a drink", "come closer", "show me what you've got"]

    # -------------------------- /start cold + returning --------------------------

    async def _send_welcome(self, db: AsyncSession, chat_id: int, user: User) -> None:
        lang = user.lang_code
        personas = await self._active_personas(db)
        last_slug = await self._last_active_persona_slug(db, user)

        if last_slug:
            vip_line = (
                copy_t("welcome.returning_vip_active", lang, vip_until=self._format_vip_until(user))
                if user.is_vip
                else copy_t("welcome.returning_vip_inactive", lang)
            )
            streak_line = (
                copy_t("welcome.returning_streak", lang, days=user.streak_days) if user.streak_days else ""
            )
            header = copy_t(
                "welcome.returning_header",
                lang,
                vip_line=vip_line,
                energy=user.energy_balance,
                streak_line=streak_line,
            )
            last_name = ""
            if user.active_persona_id:
                pers = (
                    await db.execute(select(Persona).where(Persona.id == user.active_persona_id))
                ).scalar_one_or_none()
                if pers:
                    last_name = pers.display_name(lang)
            hint = copy_t("welcome.returning_hint", lang, name=last_name)
            await self.client.send_message(
                chat_id,
                f"{header}\n{hint}",
                reply_markup=native_persona_carousel(personas, lang, last_active_slug=last_slug),
            )
            return

        if WELCOME_PHOTO_PATH.exists():
            try:
                await self.client.send_photo_file(
                    chat_id=chat_id,
                    photo_path=WELCOME_PHOTO_PATH,
                    caption=copy_t("welcome.cold_photo_caption", lang),
                )
            except Exception as exc:
                logger.warning("Welcome photo send skipped: %s", exc)

        await self.client.send_message(
            chat_id,
            copy_t("welcome.cold_greet", lang, energy=user.energy_balance),
            reply_markup=native_persona_carousel(personas, lang),
        )

    # -------------------------- persona selection + hook --------------------------

    async def _activate_persona(
        self,
        db: AsyncSession,
        chat_id: int,
        user: User,
        persona: Persona,
        scene_slug: str = "default",
    ) -> None:
        lang = user.lang_code
        is_ru = lang.startswith("ru")
        rel = (
            await db.execute(
                select(Relationship).where(
                    Relationship.user_id == user.id, Relationship.persona_id == persona.id
                )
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

        pname = persona.display_name(lang)
        try:
            await self.client.send_chat_action(chat_id, "typing")
        except Exception:
            pass
        if not self.client.is_dry_mode:
            await asyncio.sleep(2.0)

        hook = chosen.get("hook_ru" if is_ru else "hook_en") or (
            f"*смотрит прямо в глаза* привет. я {pname}."
            if is_ru
            else f"*meets your gaze* hey there. I'm {pname}."
        )
        photo = await generate_character_photo(persona, rel, "candid welcome portrait", rating="sfw")
        await self.client.send_photo_file(
            chat_id=chat_id,
            photo_path=photo.tease_path,
            caption=f"{pname}, {persona.age}\n\n{hook}",
            reply_markup=native_chat_action_bar(lang),
        )
        asst_msg = DbMessage(
            relationship_id=rel.id,
            role="assistant",
            content=hook,
            media_type="photo",
            media_file_id=str(photo.tease_path),
            suggested_choices_json=self._opening_choices(lang),
            mood="intriguing",
        )
        db.add(asst_msg)
        await db.flush()
        await state_store.append_turn(rel.id, "assistant", hook)

        # Plot-choice chips (3 horizontal + ✍️ Своё)
        await self.client.send_message(
            chat_id,
            "·",
            reply_markup=native_plot_chips(
                asst_msg.id,
                asst_msg.suggested_choices_json or [],
                include_mind=False,
                lang=lang,
            ),
        )

        if not user.free_voice_used:
            try:
                await self.client.send_chat_action(chat_id, "record_voice")
            except Exception:
                pass
            try:
                ogg = await synthesize_voice_note(persona, hook)
                await self.client.send_voice_file(chat_id=chat_id, ogg_path=ogg)
                user.free_voice_used = True
            except Exception as exc:
                logger.warning("Welcome voice note skipped: %s", exc)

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

    # -------------------------- chat turn --------------------------

    async def _handle_chat_turn(self, db: AsyncSession, chat_id: int, user: User, user_text: str) -> None:
        lang = user.lang_code
        is_ru = lang.startswith("ru")
        async with state_store.user_lock(user.tg_id):
            persona = None
            if user.active_persona_id:
                persona = (
                    await db.execute(select(Persona).where(Persona.id == user.active_persona_id))
                ).scalar_one_or_none()
            if persona is None:
                persona = (
                    await db.execute(
                        select(Persona).where(Persona.is_active.is_(True)).order_by(Persona.sort_order.asc())
                    )
                ).scalars().first()
                if persona is None:
                    return
                user.active_persona_id = persona.id
                await db.commit()

            rel = (
                await db.execute(
                    select(Relationship).where(
                        Relationship.user_id == user.id, Relationship.persona_id == persona.id
                    )
                )
            ).scalar_one_or_none()
            if rel is None:
                rel = Relationship(user_id=user.id, persona_id=persona.id, intimacy_level=1, intimacy_xp=0)
                db.add(rel)
                await db.commit()
                await db.refresh(rel)

            # Energy exhausted — in-character + 3 pricing + Mini App link
            if not user.is_vip and user.energy_balance <= 0:
                cliff = copy_t(
                    "paywall.out_of_energy_in_character", lang, name=persona.display_name(lang)
                )
                pick = copy_t(
                    "paywall.pick_pack_header",
                    lang,
                    energy=user.energy_balance,
                    vip=copy_t("labels.vip_active" if user.is_vip else "labels.vip_inactive", lang),
                )
                await self.client.send_message(
                    chat_id,
                    f"{cliff}\n\n{pick}",
                    reply_markup=native_paywall(lang),
                )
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
            overused = detect_overused_phrases([tr["content"] for tr in recent if tr.get("role") == "assistant"])
            facts = await recall_relevant_facts(db, rel.id, user_text, top_k=3)

            try:
                await self.client.send_chat_action(chat_id, "typing")
            except Exception:
                pass

            try:
                gen = await generate_roleplay_reply(
                    persona=persona,
                    relationship=rel,
                    recent_turns=recent,
                    user_text=user_text,
                    lang=lang,
                    recalled_facts=facts,
                    overused_phrases=overused,
                )
            except Exception as exc:
                logger.warning("LLM router failed: %s", exc)
                await self.client.send_message(chat_id, copy_t("chat_errors.generic", lang))
                return

            if not gen.reply_text or not gen.reply_text.strip():
                await self.client.send_message(chat_id, copy_t("chat_errors.llm_empty", lang))
                return

            bubbles = split_into_human_bubbles(gen.reply_text, max_bubbles=2)
            if bubbles:
                prefix = mood_prefix(gen.mood)
                if prefix:
                    bubbles[0] = f"{prefix}{bubbles[0]}"

            for i, b in enumerate(bubbles):
                if i > 0 and not self.client.is_dry_mode:
                    try:
                        await self.client.send_chat_action(chat_id, "typing")
                    except Exception:
                        pass
                    await asyncio.sleep(typing_dwell_seconds(b))
                kb = native_chat_action_bar(lang) if i == len(bubbles) - 1 else None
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

            choices = list(gen.suggested_choices or [])
            if not choices:
                choices = self._opening_choices(lang)
            await self.client.send_message(
                chat_id,
                "·",
                reply_markup=native_plot_chips(
                    assistant_msg.id,
                    choices,
                    include_mind=bool(gen.inner_thought),
                    lang=lang,
                ),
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
                    try:
                        ogg = await synthesize_voice_note(persona, gen.reply_text)
                        await self.client.send_voice_file(chat_id, ogg)
                        await db.commit()
                    except Exception as exc:
                        logger.warning("Voice send skipped: %s", exc)

            if gen.trigger_photo:
                try:
                    bundle = await generate_character_photo(persona, rel, gen.photo_scene_prompt, gen.photo_rating)
                    unlocked = bool(user.is_vip and user.daily_vip_photos_used < 30)
                    if unlocked:
                        user.daily_vip_photos_used += 1
                    vm = VaultMedia(
                        user_id=user.id,
                        relationship_id=rel.id,
                        persona_id=persona.id,
                        rating=gen.photo_rating,
                        caption=f"{persona.display_name(lang)} — Private",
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
                        p_img = (
                            bundle.tease_path
                            if (gen.photo_rating == "nsfw" and settings.safe_stars_mode)
                            else bundle.full_path
                        )
                        await self.client.send_photo_file(
                            chat_id, p_img, caption="VIP unlocked · saved in your 18+ Vault"
                        )
                    else:
                        await send_paid_photo_with_vault_shield(self.client, chat_id, vm, lang=lang)
                except Exception as exc:
                    logger.warning("Photo delivery skipped: %s", exc)

            await update_relationship_memory_and_scene(db, rel, await state_store.get_recent_turns(rel.id, limit=10))

    # -------------------------- commands --------------------------

    async def _cmd_vault(self, db: AsyncSession, chat_id: int, user: User) -> None:
        lang = user.lang_code
        q = (
            select(VaultMedia)
            .where(VaultMedia.user_id == user.id)
            .order_by(VaultMedia.created_at.desc())
            .limit(10)
        )
        items = list((await db.execute(q)).scalars().all())
        if not items:
            await self.client.send_message(chat_id, copy_t("vault.empty", lang))
            return

        locked = [vm for vm in items if not vm.is_unlocked]
        total = len(items)

        media: List[Dict[str, Any]] = []
        files: Dict[str, bytes] = {}
        for idx, vm in enumerate(items, start=1):
            file_path = vm.full_path if vm.is_unlocked else vm.blurred_path
            attach_key = f"vault_item_{idx}"
            caption = (
                copy_t("vault.unlocked_caption", lang, idx=idx, total=total)
                if vm.is_unlocked
                else copy_t(
                    "vault.locked_caption",
                    lang,
                    idx=idx,
                    total=total,
                    rating=vm.rating,
                    price=vm.star_price,
                )
            )
            try:
                files[attach_key] = Path(file_path).read_bytes()
            except Exception:
                continue
            media.append({"type": "photo", "media": f"attach://{attach_key}", "caption": caption})

        if media:
            await self._send_media_group(chat_id, media, files)

        bundle_price = sum(vm.star_price for vm in locked)
        await self.client.send_message(
            chat_id,
            f"{copy_t('vault.header', lang, count=total)}\n{copy_t('vault.bundle_hint', lang)}",
            reply_markup=native_vault(lang, bundle_price),
        )

    async def _send_media_group(
        self, chat_id: int, media: List[Dict[str, Any]], files: Dict[str, bytes]
    ) -> None:
        if self.client.is_dry_mode:
            self.client.outbox_log.append(
                {"method": "sendMediaGroup", "chat_id": chat_id, "media": media, "file_count": len(files)}
            )
            return
        data = {"chat_id": str(chat_id), "media": _json.dumps(media)}
        files_payload = {k: (f"{k}.jpg", v, "image/jpeg") for k, v in files.items()}
        resp = await self.client._client.post(  # noqa: SLF001
            f"{self.client.base_url}/sendMediaGroup", data=data, files=files_payload
        )
        resp.raise_for_status()

    async def _cmd_vip(self, chat_id: int, user: User) -> None:
        lang = user.lang_code
        body = (
            f"{copy_t('vip_card.header', lang)}\n\n"
            f"{copy_t('vip_card.bullets', lang)}\n"
            f"{copy_t('vip_card.footer', lang)}"
        )
        await self.client.send_message(chat_id, body, reply_markup=native_paywall(lang))

    async def _cmd_help(self, chat_id: int, user: User) -> None:
        await self.client.send_message(
            chat_id, copy_t("help_card", user.lang_code), reply_markup=native_help(user.lang_code)
        )

    async def _cmd_streak(
        self, db: AsyncSession, chat_id: int, user: User, do_claim: bool = False
    ) -> None:
        lang = user.lang_code
        status = get_streak_status(user)
        if do_claim and status.can_claim_today:
            res = claim_daily(user)
            if res.claimed:
                await db.commit()
                tease = copy_t("streak_card.tease_hint_free_photo", lang) if res.reward_day7_tease else ""
                body = (
                    f"🎉 +{res.reward_energy} энергии зачислено{tease}.\n"
                    f"🔥 Серия: {res.streak_days} дн. · лучшая: {res.streak_best}."
                    if lang.startswith("ru")
                    else f"🎉 +{res.reward_energy} energy credited{tease}.\n"
                    f"🔥 Streak: {res.streak_days} days · best: {res.streak_best}."
                )
                await self.client.send_message(chat_id, body, reply_markup=native_streak(lang, False))
                return

        if status.can_claim_today:
            tease = copy_t("streak_card.tease_hint_free_photo", lang) if status.next_reward_is_day7_tease else ""
            body = copy_t(
                "streak_card.can_claim",
                lang,
                days=status.streak_days,
                best=status.streak_best,
                reward=status.next_reward_energy,
                tease_hint=tease,
            )
        else:
            body = copy_t(
                "streak_card.already_claimed",
                lang,
                days=status.streak_days,
                best=status.streak_best,
                next_reward=status.next_reward_energy,
            )
        await self.client.send_message(chat_id, body, reply_markup=native_streak(lang, status.can_claim_today))

    async def _cmd_diary(self, db: AsyncSession, chat_id: int, user: User) -> None:
        lang = user.lang_code
        rel_ids = [
            r
            for r in (
                await db.execute(select(Relationship.id).where(Relationship.user_id == user.id))
            )
            .scalars()
            .all()
        ]
        if not rel_ids:
            await self.client.send_message(chat_id, copy_t("diary.empty", lang), reply_markup=native_diary(lang))
            return
        facts = list(
            (
                await db.execute(
                    select(MemoryFact)
                    .where(MemoryFact.relationship_id.in_(rel_ids))
                    .order_by(MemoryFact.importance.desc(), MemoryFact.created_at.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )
        if not facts:
            await self.client.send_message(chat_id, copy_t("diary.empty", lang), reply_markup=native_diary(lang))
            return
        header = copy_t("diary.header", lang, count=len(facts))
        body = header + "\n" + "\n".join(
            copy_t("diary.entry", lang, fact=f.fact_text[:180]) for f in facts
        )
        await self.client.send_message(chat_id, body, reply_markup=native_diary(lang))

    async def _send_partner_info(self, db: AsyncSession, chat_id: int, user: User) -> None:
        lang = user.lang_code
        week_cutoff = datetime.now(timezone.utc) - timedelta(days=7)
        inv_cnt = (
            await db.execute(select(func.count(User.id)).where(User.referrer_user_id == user.id))
        ).scalar_one()
        tx_cnt = (
            await db.execute(
                select(func.count(Transaction.id)).where(
                    Transaction.partner_user_id == user.id, Transaction.status == "paid"
                )
            )
        ).scalar_one()
        last_week_earn = (
            await db.execute(
                select(func.coalesce(func.sum(Transaction.partner_commission_usd), 0.0)).where(
                    Transaction.partner_user_id == user.id,
                    Transaction.status == "paid",
                    Transaction.created_at >= week_cutoff,
                )
            )
        ).scalar_one() or 0.0

        ref = f"https://t.me/{settings.bot_username}?start=ref_{user.id}"
        boss = f"https://t.me/{settings.bot_username}?start=scene_strict_boss_partner{user.id}"
        neighbor = f"https://t.me/{settings.bot_username}?start=scene_late_neighbor_partner{user.id}"

        header = copy_t("partner_card.header", lang, pct=settings.partner_revshare_pct)
        stats = copy_t(
            "partner_card.stats",
            lang,
            invited=inv_cnt,
            paid=tx_cnt,
            last_week=float(last_week_earn),
            total=float(user.partner_total_earned_usd),
            balance=float(user.partner_balance_usd),
        )
        body = (
            f"{header}\n\n{stats}\n"
            f"{copy_t('partner_card.ref_label', lang)}\n{ref}\n\n"
            f"{copy_t('partner_card.story_label', lang)}\n"
            f"• {boss}\n• {neighbor}\n\n"
            f"{copy_t('partner_card.payout_min', lang)}"
        )
        await self.client.send_message(chat_id, body, reply_markup=native_partner(lang))

    async def _cmd_buy_catalog(self, chat_id: int, user: User) -> None:
        lang = user.lang_code
        header = copy_t(
            "paywall.pick_pack_header",
            lang,
            energy=user.energy_balance,
            vip=copy_t("labels.vip_active" if user.is_vip else "labels.vip_inactive", lang),
        )
        await self.client.send_message(chat_id, header, reply_markup=native_paywall(lang))

    # -------------------------- callback dispatch --------------------------

    async def _handle_callback(self, db: AsyncSession, chat_id: int, user: User, data: str) -> None:
        lang = user.lang_code

        if data == "toggle_lang":
            user.lang_code = "en" if user.lang_code.startswith("ru") else "ru"
            await db.commit()
            msg = "Язык переключён на Русский." if user.lang_code == "ru" else "Language switched to English."
            personas = await self._active_personas(db)
            last_slug = await self._last_active_persona_slug(db, user)
            await self.client.send_message(
                chat_id,
                msg,
                reply_markup=native_persona_carousel(personas, user.lang_code, last_active_slug=last_slug),
            )
            return

        if data.startswith("pick_persona:"):
            slug = data.split(":", 1)[1]
            p = (await db.execute(select(Persona).where(Persona.slug == slug))).scalar_one_or_none()
            if p:
                await self._activate_persona(db, chat_id, user, p)
            return

        if data == "req_photo":
            txt = "скинь фото, в чём ты сейчас" if lang.startswith("ru") else "send me a selfie right now"
            await self._handle_chat_turn(db, chat_id, user, txt)
            return

        if data == "open_store":
            await self._cmd_buy_catalog(chat_id, user)
            return

        if data == "open_gifts":
            prompt = (
                "Выбери подарок — поднимет её настроение и сцену мгновенно:"
                if lang.startswith("ru")
                else "Pick a gift to boost her mood and the scene instantly:"
            )
            await self.client.send_message(chat_id, prompt, reply_markup=native_gifts(lang))
            return

        if data == "open_partner":
            await self._send_partner_info(db, chat_id, user)
            return

        if data == "open_diary":
            await self._cmd_diary(db, chat_id, user)
            return

        if data == "open_streak":
            await self._cmd_streak(db, chat_id, user, do_claim=False)
            return

        if data == "streak_claim":
            await self._cmd_streak(db, chat_id, user, do_claim=True)
            return

        if data == "open_help":
            await self._cmd_help(chat_id, user)
            return

        if data == "partner_payout":
            if user.partner_balance_usd >= 10.0:
                msg = (
                    f"✅ Заявка на вывод ${user.partner_balance_usd:.2f} принята. USDT уйдёт в течение 24 часов."
                    if lang.startswith("ru")
                    else f"✅ Payout request for ${user.partner_balance_usd:.2f} received. USDT in 24h."
                )
            else:
                msg = (
                    f"Минимальная сумма для вывода — $10. У тебя сейчас ${user.partner_balance_usd:.2f}."
                    if lang.startswith("ru")
                    else f"Minimum payout is $10. You have ${user.partner_balance_usd:.2f}."
                )
            await self.client.send_message(chat_id, msg)
            return

        if data == "vault_unlock_all":
            msg = (
                "Открытие пакетом доступно через Mini App — финальная цена и превью сцены там."
                if lang.startswith("ru")
                else "Bundle unlock is handled in the Mini App — final price and scene preview live there."
            )
            await self.client.send_message(chat_id, msg)
            return

        if data.startswith("act_choice:"):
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
            return

        if data.startswith("act_choice_custom:"):
            prompt = "напиши свой вариант — я жду" if lang.startswith("ru") else "type your own line — I'm waiting"
            await self.client.send_message(chat_id, prompt)
            return

        if data.startswith("read_mind:"):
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
            is_ru = lang.startswith("ru")
            if not asst_msg.thought_revealed:
                if user.is_vip or rel_for_msg.intimacy_level >= 3:
                    asst_msg.thought_revealed = True
                else:
                    if (user.energy_balance or 0) < 5:
                        await self.client.send_message(
                            chat_id,
                            "Нужно 5 энергии чтобы заглянуть ей в голову." if is_ru else "Need 5 energy to read her mind.",
                        )
                        return
                    user.energy_balance -= 5
                    asst_msg.thought_revealed = True
                await db.commit()
            header = "💭 её мысли сейчас:" if is_ru else "💭 she's thinking:"
            await self.client.send_message(chat_id, f"{header}\n\n*{asst_msg.inner_thought}*")
            return

        if data.startswith("buy_stars:"):
            parts = data.split(":")
            code = parts[1] if len(parts) >= 2 else ""
            disc = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0
            await send_stars_invoice_in_chat(self.client, chat_id, code, user.id, user.lang_code, discount_pct=disc)
            return

        if data.startswith("buy_crypto:"):
            _, code = data.split(":", 1)
            inv = await create_cryptopay_invoice(code, user.id, asset="USDT")
            kb = {"inline_keyboard": [[{"text": f"Pay {inv['amount']} USDT (+{inv['bonus_pct']}%)", "url": inv["pay_url"]}]]}
            await self.client.send_message(chat_id, "@CryptoBot invoice ready:", reply_markup=kb)
            return

        if data.startswith("buy_sbp:"):
            _, code = data.split(":", 1)
            sbp = create_sbp_payment_link(code, user.id)
            kb = {"inline_keyboard": [[{"text": f"СБП {sbp['amount_rub']} RUB", "url": sbp["pay_url"]}]]}
            await self.client.send_message(chat_id, "Оплата через СБП:", reply_markup=kb)
            return

        if data in ("winback_40_vip", "winback_40_energy"):
            await self.client.send_message(
                chat_id,
                "🔥 Флэш -40% активен. Выбирай пакет — скидка уже применяется в кассе:"
                if lang.startswith("ru")
                else "🔥 Flash -40% active. Pick a pack — the discount applies at checkout:",
                reply_markup=native_paywall(lang, discount_pct=40),
            )
            return

    # -------------------------- main entry --------------------------

    async def process_update(self, update: Dict[str, Any]) -> None:
        # Pre-Checkout Query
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
            # Native Paid Media Purchased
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

            # Callback Queries
            if "callback_query" in update:
                cq = update["callback_query"]
                user = await self._ensure_user(db, cq["from"])
                if user.is_banned:
                    return
                await self.client.answer_callback_query(cq["id"])
                chat_id = int((cq.get("message") or {}).get("chat", {}).get("id") or user.tg_id)
                data = cq.get("data") or ""
                try:
                    await self._handle_callback(db, chat_id, user, data)
                except Exception as exc:
                    logger.exception("Callback handler failed on data=%s: %s", data, exc)
                    await self.client.send_message(chat_id, copy_t("chat_errors.generic", user.lang_code))
                return

            # Messages & Successful Payments
            if "message" in update:
                msg = update["message"]
                tg_from = msg.get("from")
                if not tg_from:
                    return

                rate_ok = await state_store.check_rate_limit(int(tg_from["id"]), max_per_minute=24)
                user = await self._ensure_user(db, tg_from)
                chat_id = int(msg["chat"]["id"])

                if not rate_ok:
                    await self.client.send_message(chat_id, copy_t("chat_errors.rate_limited", user.lang_code))
                    return

                if user.is_banned:
                    return

                if "successful_payment" in msg:
                    await self._on_successful_payment(db, chat_id, user, msg["successful_payment"])
                    return

                if "voice" in msg or "audio" in msg:
                    voice_obj = msg.get("voice") or msg.get("audio") or {}
                    file_id = voice_obj.get("file_id")
                    if file_id:
                        try:
                            transcript = await transcribe_telegram_voice(
                                file_id=file_id, bot_token=settings.bot_token, lang_hint=user.lang_code
                            )
                        except Exception as exc:
                            logger.warning("STT failed: %s", exc)
                            transcript = ""
                        if transcript:
                            await self._handle_chat_turn(db, chat_id, user, transcript)
                        else:
                            await self.client.send_message(chat_id, copy_t("chat_errors.voice_fail", user.lang_code))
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

                    if scene_slug:
                        personas = await self._active_personas(db)
                        if personas:
                            chosen_p = next(
                                (p for p in personas if scene_slug in (p.opening_scenes_json or {})), personas[0]
                            )
                            await self._activate_persona(db, chat_id, user, chosen_p, scene_slug=scene_slug)
                            return

                    await self._send_welcome(db, chat_id, user)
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
                    personas = await self._active_personas(db)
                    last_slug = await self._last_active_persona_slug(db, user)
                    await self.client.send_message(
                        chat_id,
                        copy_t("welcome.pick_prompt", user.lang_code),
                        reply_markup=native_persona_carousel(personas, user.lang_code, last_active_slug=last_slug),
                    )
                    return

                if text.startswith("/vip"):
                    await self._cmd_vip(chat_id, user)
                    return

                if text.startswith("/buy") or text.startswith("/store"):
                    await self._cmd_buy_catalog(chat_id, user)
                    return

                if text.startswith("/gifts"):
                    prompt = (
                        "Выбери подарок — поднимет её настроение и сцену мгновенно:"
                        if user.lang_code.startswith("ru")
                        else "Pick a gift to boost her mood and the scene instantly:"
                    )
                    await self.client.send_message(chat_id, prompt, reply_markup=native_gifts(user.lang_code))
                    return

                if text.startswith("/partner"):
                    await self._send_partner_info(db, chat_id, user)
                    return

                if text.startswith("/status"):
                    body = (
                        f"⚡ {copy_t('labels.energy', user.lang_code)}: {user.energy_balance}\n"
                        f"👑 {copy_t('labels.vip_active' if user.is_vip else 'labels.vip_inactive', user.lang_code)}"
                    )
                    await self.client.send_message(chat_id, body, reply_markup=native_paywall(user.lang_code))
                    return

                if text.startswith("/daily") or text.startswith("/streak"):
                    await self._cmd_streak(db, chat_id, user, do_claim=text.startswith("/daily"))
                    return

                if text.startswith("/vault"):
                    await self._cmd_vault(db, chat_id, user)
                    return

                if (
                    text.startswith("/dnevnik")
                    or text.startswith("/diary")
                    or text.startswith("/journal")
                ):
                    await self._cmd_diary(db, chat_id, user)
                    return

                if text.startswith("/help"):
                    await self._cmd_help(chat_id, user)
                    return

                # Safety guardrail before AI call
                verdict = await enforce_safety_or_ban(db, user.tg_id, text, surface="telegram_chat", user=user)
                if not verdict.allowed:
                    await self.client.send_message(chat_id, copy_t("chat_errors.safety_block", user.lang_code))
                    return

                try:
                    await self._handle_chat_turn(db, chat_id, user, text)
                except Exception as exc:
                    logger.exception("chat turn failed: %s", exc)
                    await self.client.send_message(chat_id, copy_t("chat_errors.generic", user.lang_code))

    async def _on_successful_payment(
        self, db: AsyncSession, chat_id: int, user: User, sp: Dict[str, Any]
    ) -> None:
        lang = user.lang_code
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

        prod = out.product
        title_local = prod.title_ru if lang.startswith("ru") else prod.title_en

        # Royal Obsession Pass → full unlock sequence
        if prod.code == "royal_obsession":
            await self.client.send_message(chat_id, copy_t("payment_success.royal_obsession", lang))
            if user.active_persona_id:
                persona = (
                    await db.execute(select(Persona).where(Persona.id == user.active_persona_id))
                ).scalar_one_or_none()
                rel = (
                    await db.execute(
                        select(Relationship).where(
                            Relationship.user_id == user.id, Relationship.persona_id == user.active_persona_id
                        )
                    )
                ).scalar_one_or_none()
                if persona and rel:
                    try:
                        bundle = await generate_character_photo(
                            persona,
                            rel,
                            "velvet choker close-up, intense devoted gaze, crimson amber light",
                            rating="tease",
                        )
                        await self.client.send_photo_file(
                            chat_id=chat_id,
                            photo_path=bundle.tease_path,
                            caption=persona.display_name(lang) + " — Royal Obsession Open",
                        )
                    except Exception as exc:
                        logger.warning("Royal portrait render skipped: %s", exc)
            return

        if prod.kind == "vip":
            await self.client.send_message(
                chat_id,
                copy_t(
                    "payment_success.vip_pack",
                    lang,
                    vip_until=self._format_vip_until(user),
                    energy_bonus=prod.energy_grant,
                ),
            )
            return

        await self.client.send_message(
            chat_id,
            copy_t("payment_success.energy_pack", lang, title=title_local, energy=user.energy_balance),
        )

        # Gift parity — fresh contextual photo
        if prod.kind == "gift" and prod.gift_scene_prompt and user.active_persona_id:
            persona_obj = (
                await db.execute(select(Persona).where(Persona.id == user.active_persona_id))
            ).scalar_one_or_none()
            if persona_obj is not None:
                rel_obj = (
                    await db.execute(
                        select(Relationship).where(
                            Relationship.user_id == user.id, Relationship.persona_id == persona_obj.id
                        )
                    )
                ).scalar_one_or_none()
                if rel_obj is not None:
                    try:
                        bundle = await generate_character_photo(
                            persona_obj, rel_obj, prod.gift_scene_prompt, rating="tease"
                        )
                        vm_gift = VaultMedia(
                            user_id=user.id,
                            relationship_id=rel_obj.id,
                            persona_id=persona_obj.id,
                            rating="tease",
                            caption=f"Gift reaction — {prod.code}",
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
                        scene_mut = dict(rel_obj.scene_state_json or {})
                        scene_mut["gift_obsession"] = int(scene_mut.get("gift_obsession", 0)) + 1
                        rel_obj.scene_state_json = scene_mut
                        await db.commit()
                        reaction = (
                            "*медленно открывает коробку и затихает на пару секунд*"
                            if lang.startswith("ru")
                            else "*slowly unwraps it and goes quiet for a beat*"
                        )
                        await self.client.send_photo_file(
                            chat_id=chat_id, photo_path=str(bundle.tease_path), caption=reaction
                        )
                    except Exception as exc:
                        logger.warning("Gift photo render skipped: %s", exc)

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
