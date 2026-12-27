from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from sqlalchemy import select

from app.config import settings
from app.core.redis_store import state_store
from app.core.safety_guard import enforce_safety_or_ban
from app.db.models import User
from app.db.session import AsyncSessionLocal


class UserAndSafetyMiddleware(BaseMiddleware):
    """
    1. Auto-provisions User record in DB.
    2. Enforces ban check & per-user sliding-window rate limiting.
    3. Runs Hard Safety Guardrail (<1ms) on every text input BEFORE any LLM or GPU call.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        tg_user = None
        incoming_text = ""

        if isinstance(event, Message) and event.from_user:
            tg_user = event.from_user
            incoming_text = event.text or event.caption or ""
        elif isinstance(event, CallbackQuery) and event.from_user:
            tg_user = event.from_user

        if tg_user is None:
            return await handler(event, data)

        # Throttling check
        allowed_rate = await state_store.check_rate_limit(tg_user.id, max_per_minute=24)
        if not allowed_rate:
            if isinstance(event, Message):
                await event.answer("Подожди пару секунд, не так быстро.")
            return None

        async with AsyncSessionLocal() as db:
            stmt = select(User).where(User.tg_id == tg_user.id)
            user = (await db.execute(stmt)).scalar_one_or_none()
            if user is None:
                raw_lang = (tg_user.language_code or "ru").lower()
                lang = "ru" if raw_lang.startswith("ru") else "en"
                user = User(
                    tg_id=tg_user.id,
                    username=tg_user.username,
                    first_name=tg_user.first_name,
                    lang_code=lang,
                    energy_balance=settings.free_start_energy,
                )
                db.add(user)
                await db.commit()
                await db.refresh(user)
            else:
                # touch_activity atomically bumps last_active_at AND resets daily VIP quotas on UTC date rollover.
                user.touch_activity(datetime.now(timezone.utc))
                await db.commit()

            if user.is_banned:
                return None

            # Hard Safety Guardrail check on user message text
            if incoming_text and not incoming_text.startswith("/"):
                verdict = await enforce_safety_or_ban(
                    db=db,
                    tg_id=tg_user.id,
                    text=incoming_text,
                    surface="telegram_chat",
                    user=user,
                )
                if not verdict.allowed:
                    if isinstance(event, Message):
                        is_ru = user.lang_code.startswith("ru")
                        msg = (
                            "Запрос заблокирован фильтром безопасности: в сервисе строго разрешены только взрослые персонажи и сценарии (21+)."
                            if is_ru
                            else "Request blocked by safety filter: strictly 21+ adult personas and scenarios only."
                        )
                        await event.answer(msg)
                    return None

            data["db"] = db
            data["db_user"] = user
            return await handler(event, data)
