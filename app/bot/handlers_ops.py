"""User-facing ops commands: /promo, /feedback.

Kept in its own router so the main chat/billing routers stay focused.
"""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import promo as _promo
from app.core import feedback as _feedback
from app.core import flags as _flags
from app.db.models import User

router = Router(name="user_ops")


class FeedbackState(StatesGroup):
    awaiting_text = State()


@router.message(Command("promo"))
async def cmd_promo(
    message: Message,
    command: CommandObject,
    db: AsyncSession,
    db_user: User,
) -> None:
    is_ru = db_user.lang_code.startswith("ru")

    if not _flags.is_enabled("PROMO_COMMAND", user_id=db_user.tg_id):
        await message.answer(
            "Промокоды временно отключены." if is_ru else "Promo redemption is temporarily off."
        )
        return

    raw_code = (command.args or "").strip()
    if not raw_code:
        await message.answer(
            "Отправь так: /promo VELVET2026"
            if is_ru
            else "Usage: /promo VELVET2026"
        )
        return

    try:
        result = await _promo.redeem(db, db_user, raw_code)
    except _promo.PromoError as exc:
        await message.answer(str(exc))
        return

    if result.kind == "energy":
        txt = (
            f"Готово. +{result.energy_added} Энергии зачислено. Баланс: {db_user.energy_balance}"
            if is_ru
            else f"Done. +{result.energy_added} energy credited. Balance: {db_user.energy_balance}"
        )
    elif result.kind == "vip_days":
        txt = (
            f"VIP продлён на {result.vip_days_added} дн. До: {db_user.vip_until}"
            if is_ru
            else f"VIP extended by {result.vip_days_added} days. Until: {db_user.vip_until}"
        )
    else:
        txt = (
            f"Промокод активирован: следующий инвойс со скидкой {result.pending_discount_pct}%."
            if is_ru
            else f"Promo applied: next invoice will carry a {result.pending_discount_pct}% discount."
        )
    await message.answer(txt)


@router.message(Command("feedback"))
async def cmd_feedback(message: Message, db_user: User, state: FSMContext) -> None:
    is_ru = db_user.lang_code.startswith("ru")
    if not _flags.is_enabled("FEEDBACK_COMMAND", user_id=db_user.tg_id):
        return

    prompt = (
        "Расскажи, что улучшить? Одним сообщением, свободным текстом."
        if is_ru
        else "What would you improve? Reply with a single free-text message."
    )
    await state.set_state(FeedbackState.awaiting_text)
    await message.answer(prompt)


@router.message(FeedbackState.awaiting_text, F.text)
async def receive_feedback(message: Message, db_user: User, state: FSMContext) -> None:
    is_ru = db_user.lang_code.startswith("ru")
    text = (message.text or "").strip()
    if not text:
        await state.clear()
        return
    await _feedback.submit(
        tg_id=db_user.tg_id,
        user_id=db_user.id,
        lang=db_user.lang_code,
        text=text,
        source="bot",
    )
    await state.clear()
    await message.answer(
        "Спасибо, записала. Прочитаю лично." if is_ru else "Got it, saved. I'll read it myself."
    )


__all__ = ["router"]
