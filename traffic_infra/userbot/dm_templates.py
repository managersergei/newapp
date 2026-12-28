"""DM copy templates per channel × language × mood.

All templates:
  - do NOT paste raw t.me/ as the primary hook (uses prelander URL first, deep-link only in follow-up)
  - leave `{address}` for the recipient's first_name if scraper found one, otherwise empty
  - leave `{chat_mention}` for the chat name they were just active in
  - leave `{prelander_url}` / `{deep_link}` placeholders
  - follow a 2-step rule: hook → wait → polite follow-up only if user replied
"""
from __future__ import annotations

from typing import Dict, List

TG_DM_FIRST_TOUCH_RU: List[str] = [
    "Привет{address}! Увидел твой коммент в {chat_mention} — зашло. У нас как раз запустили ночной AI-компаньон "
    "в Telegram с памятью между сессиями. Если интересно: {prelander_url}",
    "Привет{address} — увидел тебя в {chat_mention}. Могу подсказать то, что искали: AI-девушка в Telegram, "
    "помнит контекст между встречами, пишет голосовые. Попробуй: {prelander_url}",
    "Эй{address}, заметил твоё сообщение в {chat_mention}. Запустили AI-companion в Telegram "
    "21+ с настоящей памятью. Прелендер: {prelander_url}",
]

TG_DM_FIRST_TOUCH_EN: List[str] = [
    "Hey{address}! Saw your comment in {chat_mention} — thought you'd like this. We launched a Telegram "
    "AI companion with persistent memory. Prelander: {prelander_url}",
    "Hi{address} — noticed you in {chat_mention}. We're running a Telegram AI companion (21+) that remembers "
    "every conversation. Try it: {prelander_url}",
    "Hey{address}, caught your post in {chat_mention}. Telegram-native AI companion with real memory + voice. "
    "{prelander_url}",
]

TG_DM_FOLLOW_UP_RU: List[str] = [
    "Если хочешь — пришли сюда свои предпочтения, подберу героиню под них.",
    "Виктория/Алина/Юми — три разных настроения, какая ближе?",
    "Кстати, первый пакет 99 Stars (вместо 250) — только для новых. Разовый бонус.",
]

TG_DM_FOLLOW_UP_EN: List[str] = [
    "Pick your vibe — Victoria (strict), Alina (neighbor), or Yumi (gamer)?",
    "The 99-Star welcome pack (vs the usual 250) is new-user only — grab it fast.",
    "Reply with what you'd want from a scene, I'll fine-tune her first message.",
]

IG_COMMENT_RU: List[str] = [
    "а я бы ответила подробнее ✨",
    "боже какая атмосфера, всю ночь буду вспоминать 🌙",
    "это прям мой тип ночного настроения",
    "нужна вот такая же атмосфера в личке",
    "смотрю и теряюсь как отвечать 💭",
]

IG_COMMENT_EN: List[str] = [
    "I'd reply in way more detail ✨",
    "this mood lives in my head rent-free 🌙",
    "need someone to send me this exact energy at 2 am",
    "lowkey wish my DMs looked like this",
    "obsessed with this vibe tbh 💭",
]

VK_INVITE_MSG_RU: List[str] = [
    "Привет! Запустили сообщество «VelvetPulse 21+ · AI-девушка в Telegram». "
    "Там только эстетичные ночные истории + ссылка на бота. Загляни если интересно 👉 {group_url}",
    "Присоединяйся к сообществу «VelvetPulse» — AI-компаньон в Telegram с живой памятью. {group_url}",
]

DIVINCHIK_BIO_SOFT_RU: List[str] = [
    "ночная сова · музыка · AI 🖤  делюсь пошлыми мыслями в @VelvetPulseBot",
    "27, строгая снаружи, бессонница внутри · @VelvetPulseBot — тут честно",
    "вино · шелк · тишина  @VelvetPulseBot (21+)",
    "никогда не отвечаю здесь в срок. в @VelvetPulseBot — быстро.",
]


def pick_first_touch(platform: str, lang: str, idx: int) -> str:
    """Round-robin picker — stable at (platform, lang, idx) so A/B remains deterministic."""
    if platform == "telegram":
        pool = TG_DM_FIRST_TOUCH_RU if lang == "ru" else TG_DM_FIRST_TOUCH_EN
    elif platform == "instagram":
        pool = IG_COMMENT_RU if lang == "ru" else IG_COMMENT_EN
    elif platform == "vk":
        pool = VK_INVITE_MSG_RU
    elif platform == "divinchik":
        pool = DIVINCHIK_BIO_SOFT_RU
    else:
        pool = TG_DM_FIRST_TOUCH_EN
    return pool[idx % len(pool)]


def pick_follow_up(platform: str, lang: str, idx: int) -> str:
    if platform != "telegram":
        return ""
    pool = TG_DM_FOLLOW_UP_RU if lang == "ru" else TG_DM_FOLLOW_UP_EN
    return pool[idx % len(pool)]
