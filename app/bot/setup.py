from __future__ import annotations

from aiogram import Bot, Dispatcher

from app.bot.handlers_billing import router as billing_router
from app.bot.handlers_chat import router as chat_router
from app.bot.handlers_start import router as start_router
from app.bot.middlewares import UserAndSafetyMiddleware
from app.config import settings


def create_bot_and_dispatcher() -> tuple[Bot, Dispatcher]:
    bot = Bot(token=settings.bot_token)
    dp = Dispatcher()

    mw = UserAndSafetyMiddleware()
    dp.message.middleware(mw)
    dp.callback_query.middleware(mw)
    dp.purchased_paid_media.middleware(mw)

    dp.include_router(start_router)
    dp.include_router(billing_router)
    dp.include_router(chat_router)
    return bot, dp
