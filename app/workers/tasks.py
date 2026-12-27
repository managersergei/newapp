from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, List

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.bot.native_tg_client import NativeTelegramClient
from app.config import settings
from app.core.voice_pipeline import synthesize_voice_note
from app.db.models import Persona, Relationship, User
from app.db.session import AsyncSessionLocal, init_db

logger = logging.getLogger(__name__)


def is_within_user_awake_window(utc_now: datetime, tz_offset_hours: int) -> bool:
    """Never spam users at 4 AM: enforces 10:00..23:30 local window."""
    user_local = utc_now + timedelta(hours=tz_offset_hours)
    decimal_hour = user_local.hour + (user_local.minute / 60.0)
    return 10.0 <= decimal_hour <= 23.5


def compose_contextual_proactive_message(
    persona: Persona,
    relationship: Relationship,
    user: User,
    stage_index: int,
) -> str:
    is_ru = user.lang_code.startswith("ru")
    dossier = relationship.user_dossier_json or {}
    name = dossier.get("name")
    addr = f", {name}" if name else ""
    open_loops: List[str] = dossier.get("open_loops") or []

    if stage_index == 0:
        if open_loops:
            topic = open_loops[-1][:75]
            return (
                f"эй{addr}... я тут вспомнила, как ты говорил про «{topic}». ну как всё прошло? я вообще-то ждала, что напишешь."
                if is_ru
                else f"hey{addr}... I kept thinking about what you mentioned earlier ('{topic}'). how did it go? don't leave me hanging."
            )
        return (
            f"ты куда так внезапно пропал{addr}? мы вообще-то остановились на самом интересном месте..."
            if is_ru
            else f"where did you disappear to{addr}? you left right when things were getting good..."
        )

    if stage_index == 1:
        return (
            f"скучаю по твоему вниманию{addr}. записала тебе короткое голосовое... послушай, когда будешь один."
            if is_ru
            else f"missed you today{addr}. recorded a quick voice note for you... listen when you're alone."
        )

    return (
        f"ладно, я не умею долго дуться{addr}. возвращайся ко мне сегодня — я открыла для тебя закрытую скидку -40% на энергию и VIP на ближайшие 2 часа."
        if is_ru
        else f"okay, I can't stay mad at you{addr}. come back tonight — unlocked a secret -40% flash offer on Energy & VIP for the next 2 hours."
    )


async def run_proactive_reengagement_sweep(
    tg_client: NativeTelegramClient | Any | None = None,
    dry_run: bool = False,
) -> int:
    now = datetime.now(timezone.utc)
    sent_count = 0

    async with AsyncSessionLocal() as db:
        stmt = (
            select(Relationship)
            .options(selectinload(Relationship.user), selectinload(Relationship.persona))
            .where(Relationship.proactive_pings_sent < 3)
        )
        relationships = (await db.execute(stmt)).scalars().all()

        for rel in relationships:
            user = rel.user
            persona = rel.persona
            if not user or not persona or user.is_banned:
                continue
            if user.active_persona_id != persona.id:
                continue
            if not is_within_user_awake_window(now, user.timezone_offset or 3):
                continue

            last_dt = rel.last_message_at
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            idle_hours = (now - last_dt).total_seconds() / 3600.0

            stage_needed = None
            if rel.proactive_pings_sent == 0 and idle_hours >= 6.0:
                stage_needed = 0
            elif rel.proactive_pings_sent == 1 and idle_hours >= 24.0:
                stage_needed = 1
            elif rel.proactive_pings_sent == 2 and idle_hours >= 72.0:
                stage_needed = 2

            if stage_needed is None:
                continue

            text = compose_contextual_proactive_message(persona, rel, user, stage_needed)

            if not dry_run and settings.has_real_bot_token:
                client = tg_client if isinstance(tg_client, NativeTelegramClient) else NativeTelegramClient()
                try:
                    if stage_needed == 1:
                        ogg = await synthesize_voice_note(persona, text)
                        await client.send_voice_file(chat_id=user.tg_id, ogg_path=ogg, caption=text)
                    else:
                        await client.send_message(chat_id=user.tg_id, text=text)
                except Exception as exc:
                    logger.warning("Proactive send failed for tg_id=%s: %s", user.tg_id, exc)
                    rel.proactive_pings_sent = 3
                    await db.commit()
                    continue
                finally:
                    if not isinstance(tg_client, NativeTelegramClient):
                        await client.close()

            rel.proactive_pings_sent += 1
            rel.last_message_at = now
            sent_count += 1
            await db.commit()

    return sent_count


async def worker_loop() -> None:
    await init_db()
    client = NativeTelegramClient() if settings.has_real_bot_token else None
    logger.info("VelvetPulse Proactive Re-Engagement Worker started.")
    try:
        while True:
            dispatched = await run_proactive_reengagement_sweep(tg_client=client)
            if dispatched:
                logger.info("Dispatched %d proactive re-engagement touches.", dispatched)
            await asyncio.sleep(900)
    finally:
        if client is not None:
            await client.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(worker_loop())
