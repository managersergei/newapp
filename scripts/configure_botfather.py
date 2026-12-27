from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.bot.native_tg_client import NativeTelegramClient
from app.config import settings

COMMANDS_EN: List[Dict[str, str]] = [
    {"command": "start", "description": "Choose your companion & start a story"},
    {"command": "girls", "description": "Browse 21+ companions & custom muses"},
    {"command": "vip", "description": "VIP Unlimited & Energy packages"},
    {"command": "gifts", "description": "Send a virtual gift to boost intimacy"},
    {"command": "partner", "description": "35% Lifetime Affiliate Program"},
    {"command": "lang", "description": "Switch language (EN / RU)"},
    {"command": "status", "description": "Check Energy, VIP & Intimacy level"},
]

COMMANDS_RU: List[Dict[str, str]] = [
    {"command": "start", "description": "Выбрать девушку и начать историю"},
    {"command": "girls", "description": "Каталог героинь (21+) и кастомные образы"},
    {"command": "vip", "description": "VIP Безлимит и пакеты энергии"},
    {"command": "gifts", "description": "Подарить подарок и повысить близость"},
    {"command": "partner", "description": "Партнёрка 35% пожизненно (USDT/TON)"},
    {"command": "lang", "description": "Сменить язык (RU / EN)"},
    {"command": "status", "description": "Мой баланс энергии и уровень близости"},
]


async def configure_bot_profile(client: NativeTelegramClient | None = None) -> List[Dict[str, Any]]:
    """
    One-command @BotFather profile automation via Telegram Bot API:
    - Configures bilingual EN & RU command menus.
    - Sets App-Store-safe high-converting EN & RU bot descriptions (protecting Stars monetization).
    - Attaches persistent WebApp Menu Button when WEBAPP_PUBLIC_URL is HTTPS.
    """
    own_client = client is None
    tg = client or NativeTelegramClient()
    results: List[Dict[str, Any]] = []
    try:
        results.append(await tg.call("setMyCommands", {"commands": COMMANDS_EN}))
        results.append(await tg.call("setMyCommands", {"commands": COMMANDS_RU, "language_code": "ru"}))

        results.append(
            await tg.call(
                "setMyShortDescription",
                {
                    "short_description": "VelvetPulse (21+) — Realistic AI companions with memory, voice notes & private selfies.",
                },
            )
        )
        results.append(
            await tg.call(
                "setMyShortDescription",
                {
                    "short_description": "VelvetPulse (21+) — Живые виртуальные девушки с памятью, голосовыми и личными фото.",
                    "language_code": "ru",
                },
            )
        )

        results.append(
            await tg.call(
                "setMyDescription",
                {
                    "description": (
                        "Welcome to VelvetPulse (21+).\n\n"
                        "Choose a charismatic companion who remembers every detail about you, "
                        "sends expressive voice notes, and shares private contextual photos as your chemistry deepens.\n\n"
                        "Tap Start to step into tonight's story."
                    ),
                },
            )
        )
        results.append(
            await tg.call(
                "setMyDescription",
                {
                    "description": (
                        "Добро пожаловать в VelvetPulse (21+).\n\n"
                        "Выбери девушку, которая помнит твоё имя и детали прошлых ночей, "
                        "записывает живые голосовые с дыханием и присылает личные фото по контексту вашего разговора.\n\n"
                        "Нажми Старт, чтобы начать свою историю."
                    ),
                    "language_code": "ru",
                },
            )
        )

        if settings.webapp_public_url.startswith("https://"):
            results.append(
                await tg.call(
                    "setChatMenuButton",
                    {
                        "menu_button": {
                            "type": "web_app",
                            "text": "Gallery & Vault",
                            "web_app": {"url": settings.webapp_public_url},
                        }
                    },
                )
            )
    finally:
        if own_client:
            await tg.close()
    return results


async def _cli() -> None:
    res = await configure_bot_profile()
    mode = "LIVE Telegram API" if settings.has_real_bot_token else "DRY-RUN (set BOT_TOKEN in .env for live push)"
    print(f"[configure_botfather] Applied {len(res)} bilingual EN/RU profile operations ({mode}).")


if __name__ == "__main__":
    asyncio.run(_cli())
