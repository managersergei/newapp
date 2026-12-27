from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message, PreCheckoutQuery
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.catalog import get_product
from app.billing.cryptopay import create_cryptopay_invoice
from app.billing.ledger import settle_paid_transaction
from app.billing.sbp_gateway import create_sbp_payment_link
from app.billing.stars import decode_stars_payload, send_stars_invoice_in_chat
from app.bot.keyboards import build_gifts_kb, build_paywall_kb
from app.config import settings
from app.core.image_pipeline import generate_character_photo
from app.db.models import Persona, Relationship, Transaction, User, VaultMedia

router = Router(name="billing_and_partner")


@router.callback_query(F.data == "open_store")
async def cb_open_store(call: CallbackQuery, db_user: User) -> None:
    if call.message is None:
        return
    await call.answer()
    is_ru = db_user.lang_code.startswith("ru")
    txt = (
        f"Твой баланс: {db_user.energy_balance} Энергии | VIP: {'Активен' if db_user.is_vip else 'Нет'}\n\n"
        f"Выбери пакет в Telegram Stars (1 клик) или оплату в USDT/TON с бонусом +{settings.crypto_bonus_pct}% энергии:"
        if is_ru
        else f"Balance: {db_user.energy_balance} Energy | VIP: {'Active' if db_user.is_vip else 'Inactive'}\n\n"
        f"Pick a 1-tap Telegram Stars package or pay via USDT/TON for +{settings.crypto_bonus_pct}% bonus energy:"
    )
    await call.message.answer(txt, reply_markup=build_paywall_kb(db_user.lang_code))


@router.message(Command("vip"))
async def cmd_vip(message: Message, db_user: User) -> None:
    is_ru = db_user.lang_code.startswith("ru")
    txt = (
        "VIP Pass открывает полный безлимит на диалоги 18+, глубокую долговременную память, "
        "30 приватных фото и 30 голосовых в день + конструктор собственной идеальной девушки:"
        if is_ru
        else "VIP Pass unlocks unlimited 18+ roleplay, persistent semantic memory, "
        "30 private selfies & 30 voice notes daily, plus the Custom Girlfriend Builder:"
    )
    await message.answer(txt, reply_markup=build_paywall_kb(db_user.lang_code))


@router.callback_query(F.data == "open_gifts")
@router.message(Command("gifts"))
async def open_gifts_drawer(event: Message | CallbackQuery, db_user: User) -> None:
    is_ru = db_user.lang_code.startswith("ru")
    txt = (
        "Порадуй её подарком — это мгновенно повышает шкалу близости и запускает эксклюзивную сцену с новым приватным фото:"
        if is_ru
        else "Send her a virtual gift to instantly boost Intimacy XP and trigger an exclusive scene + private photo:"
    )
    if isinstance(event, CallbackQuery):
        await event.answer()
        if event.message:
            await event.message.answer(txt, reply_markup=build_gifts_kb(db_user.lang_code))
    else:
        await event.answer(txt, reply_markup=build_gifts_kb(db_user.lang_code))


@router.callback_query(F.data.startswith("buy_stars:"))
async def cb_buy_stars(call: CallbackQuery, db_user: User) -> None:
    if call.message is None:
        return
    _, product_code, disc_raw = (call.data or "").split(":")
    discount_pct = int(disc_raw) if disc_raw.isdigit() else 0
    await call.answer()
    await send_stars_invoice_in_chat(
        bot=call.bot,
        chat_id=call.message.chat.id,
        product_code=product_code,
        user_id=db_user.id,
        lang=db_user.lang_code,
        discount_pct=discount_pct,
    )


@router.callback_query(F.data.startswith("buy_crypto:"))
async def cb_buy_crypto(call: CallbackQuery, db_user: User) -> None:
    if call.message is None:
        return
    _, product_code = (call.data or "").split(":", 1)
    await call.answer()
    inv = await create_cryptopay_invoice(product_code=product_code, user_id=db_user.id, asset="USDT")
    is_ru = db_user.lang_code.startswith("ru")
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=(
                        f"Оплатить {inv['amount']} {inv['asset']} (+{inv['bonus_pct']}% бонус)"
                        if is_ru
                        else f"Pay {inv['amount']} {inv['asset']} (+{inv['bonus_pct']}% Bonus)"
                    ),
                    url=inv["pay_url"],
                )
            ]
        ]
    )
    msg = (
        f"Счёт в @CryptoBot создан! Бонус +{inv['bonus_pct']}% энергии начислится автоматически сразу после оплаты:"
        if is_ru
        else f"@CryptoBot invoice ready! Your +{inv['bonus_pct']}% energy bonus activates automatically upon payment:"
    )
    await call.message.answer(msg, reply_markup=kb)


@router.callback_query(F.data.startswith("buy_sbp:"))
async def cb_buy_sbp(call: CallbackQuery, db_user: User) -> None:
    if call.message is None:
        return
    _, product_code = (call.data or "").split(":", 1)
    await call.answer()
    link_data = create_sbp_payment_link(product_code=product_code, user_id=db_user.id)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"Оплатить по СБП ({link_data['amount_rub']} RUB)",
                    url=link_data["pay_url"],
                )
            ]
        ]
    )
    await call.message.answer("Быстрая оплата через СБП / Карту РФ (зачисление за 5 секунд):", reply_markup=kb)


@router.pre_checkout_query()
async def handle_pre_checkout(query: PreCheckoutQuery) -> None:
    try:
        product_code, _, _ = decode_stars_payload(query.invoice_payload)
        if get_product(product_code) is None:
            await query.answer(ok=False, error_message="Product unavailable")
            return
        await query.answer(ok=True)
    except Exception:
        await query.answer(ok=False, error_message="Invalid payment payload")


@router.message(F.successful_payment)
async def handle_successful_stars_payment(message: Message, db: AsyncSession, db_user: User) -> None:
    sp = message.successful_payment
    if sp is None:
        return

    product_code, _, vault_media_id = decode_stars_payload(sp.invoice_payload)
    outcome = await settle_paid_transaction(
        db=db,
        user=db_user,
        provider="tg_stars",
        external_tx_id=sp.telegram_payment_charge_id,
        product_code=product_code,
        amount=float(sp.total_amount),
        currency=sp.currency,
        vault_media_id=vault_media_id,
    )

    is_ru = db_user.lang_code.startswith("ru")
    prod = outcome.product

    if prod.kind == "gift" and db_user.active_persona_id:
        persona = (await db.execute(select(Persona).where(Persona.id == db_user.active_persona_id))).scalar_one_or_none()
        rel = (
            await db.execute(
                select(Relationship).where(
                    Relationship.user_id == db_user.id,
                    Relationship.persona_id == db_user.active_persona_id,
                )
            )
        ).scalar_one_or_none()
        if persona and rel:
            bundle = await generate_character_photo(
                persona=persona,
                relationship=rel,
                scene_hint=prod.gift_scene_prompt,
                rating="nsfw" if rel.intimacy_level >= 3 else "tease",
            )
            vm = VaultMedia(
                user_id=db_user.id,
                relationship_id=rel.id,
                persona_id=persona.id,
                rating=bundle.rating,
                caption=prod.title_ru if is_ru else prod.title_en,
                prompt_used=bundle.prompt_used,
                blurred_path=str(bundle.blurred_path),
                tease_path=str(bundle.tease_path),
                full_path=str(bundle.full_path),
                star_price=0,
                is_unlocked=True,
                unlock_source="gift_reward",
            )
            db.add(vm)
            await db.commit()
            img_to_send = bundle.tease_path if (bundle.rating == "nsfw" and settings.safe_stars_mode) else bundle.full_path
            thank_you = (
                f"*глаза загораются, когда она видит твой подарок ({prod.title_ru})* "
                f"ты серьёзно?.. иди ко мне. я примерила это специально для тебя (+{prod.intimacy_xp_grant} XP близости, Уровень {outcome.new_intimacy_level}/5)."
                if is_ru
                else f"*her eyes light up at your {prod.title_en}* "
                f"you didn't... come here. I put this on just for you (+{prod.intimacy_xp_grant} Intimacy XP, Level {outcome.new_intimacy_level}/5)."
            )
            await message.answer_photo(photo=FSInputFile(img_to_send), caption=thank_you)
            return

    confirm = (
        f"Оплата прошла! Начислено: {prod.title_ru}. Баланс энергии: {db_user.energy_balance}."
        if is_ru
        else f"Payment confirmed! Activated: {prod.title_en}. Energy balance: {db_user.energy_balance}."
    )
    await message.answer(confirm)


@router.purchased_paid_media()
async def handle_paid_media_unlocked(event, db: AsyncSession, db_user: User) -> None:
    """Fires automatically when user taps 'Unlock for N Stars' on a native sendPaidMedia bubble."""
    payload = getattr(event, "paid_media_payload", "") or ""
    if not payload.startswith("vp:"):
        return
    product_code, _, vault_media_id = decode_stars_payload(payload)
    ext_id = f"paid_media_{db_user.tg_id}_{payload}"
    await settle_paid_transaction(
        db=db,
        user=db_user,
        provider="tg_stars",
        external_tx_id=ext_id,
        product_code=product_code,
        amount=float(settings.photo_unlock_stars),
        currency="XTR",
        vault_media_id=vault_media_id,
    )


@router.message(Command("partner"))
@router.callback_query(F.data == "open_partner")
async def handle_partner_cabinet(event: Message | CallbackQuery, db: AsyncSession, db_user: User) -> None:
    is_ru = db_user.lang_code.startswith("ru")

    invited_count = (
        await db.execute(select(func.count(User.id)).where(User.referrer_user_id == db_user.id))
    ).scalar_one()
    paid_tx_count = (
        await db.execute(
            select(func.count(Transaction.id)).where(
                Transaction.partner_user_id == db_user.id,
                Transaction.status == "paid",
            )
        )
    ).scalar_one()

    ref_link = f"https://t.me/{settings.bot_username}?start=ref_{db_user.id}"
    boss_deeplink = f"https://t.me/{settings.bot_username}?start=scene_strict_boss_partner{db_user.id}"
    neighbor_deeplink = f"https://t.me/{settings.bot_username}?start=scene_late_neighbor_partner{db_user.id}"

    text = (
        f"Партнёрский кабинет ({settings.partner_revshare_pct}% Lifetime RevShare)\n\n"
        f"Приглашено юзеров: {invited_count}\n"
        f"Оплаченных транзакций: {paid_tx_count}\n"
        f"Доступно к выводу (USDT/TON): ${db_user.partner_balance_usd:.2f}\n"
        f"Всего заработано: ${db_user.partner_total_earned_usd:.2f}\n\n"
        f"Твоя прямая ссылка:\n{ref_link}\n\n"
        f"Сюжетные ссылки с высокой конверсией (x2.8 CR):\n"
        f"1) Строгий босс: {boss_deeplink}\n"
        f"2) Соседка ночью: {neighbor_deeplink}"
        if is_ru
        else f"Partner Cabinet ({settings.partner_revshare_pct}% Lifetime RevShare)\n\n"
        f"Referred users: {invited_count}\n"
        f"Paid conversions: {paid_tx_count}\n"
        f"Available payout (USDT/TON): ${db_user.partner_balance_usd:.2f}\n"
        f"Total earned: ${db_user.partner_total_earned_usd:.2f}\n\n"
        f"Direct referral link:\n{ref_link}\n\n"
        f"High-converting Story Deep-Links:\n"
        f"1) Strict Boss: {boss_deeplink}\n"
        f"2) Late-Night Neighbor: {neighbor_deeplink}"
    )

    if isinstance(event, CallbackQuery):
        await event.answer()
        if event.message:
            await event.message.answer(text)
    else:
        await event.answer(text)
