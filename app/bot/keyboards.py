"""
VelvetPulse — all inline keyboards for the Telegram bot live here.

Two mirrors are kept in lock-step:
  * build_*_kb(...)       → aiogram.InlineKeyboardMarkup
  * native_*_kb(...)      → plain {"inline_keyboard": [...]} dict for
                            app/bot/native_dispatcher.py (the hot runtime path)

Row shape rules per screen:
  * Persona carousel      → 2-col grid of 6 girls with archetype emoji + name + age,
                            then [VIP][Партнёрка] row,
                            then utility row [Дневник][Серия][Помощь],
                            then [Mini App] alone last,
                            with an optional "Продолжить с X" row on top.
  * Chat action bar       → [📸 фото][🎁 подарок] + Mini App row.
  * Energy exhausted      → 3 tier buttons + Royal + crypto/SBP + Mini App link.
  * /vault                → Unlock-all bundle + Mini App.
  * /vip                  → 3 tiers + Royal anchor + crypto/SBP.
  * /partner              → Payout + support.
  * /dnevnik              → Open full journal webapp.
  * /streak               → Claim bonus if eligible.
  * /help                 → Support link.
"""
from __future__ import annotations

from typing import Optional, Sequence

try:
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

    _HAS_AIOGRAM = True
except ImportError:  # pragma: no cover — native runtime doesn't need aiogram
    _HAS_AIOGRAM = False

    class InlineKeyboardButton:  # type: ignore[no-redef]
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class InlineKeyboardMarkup:  # type: ignore[no-redef]
        def __init__(self, inline_keyboard):
            self.inline_keyboard = inline_keyboard

    class WebAppInfo:  # type: ignore[no-redef]
        def __init__(self, url):
            self.url = url

from app.billing.catalog import GIFTS, PRODUCTS
from app.config import settings
from app.core.copy import t
from app.db.models import Persona


ARCHETYPE_EMOJI: dict[str, str] = {
    "strict_boss": "👠",
    "bold_neighbor": "🌙",
    "neon_gamer": "🎮",
    "fitness_muse": "🔥",
    "velvet_hotel": "🥂",
    "midnight_ex": "💋",
}


def persona_emoji(p: Persona) -> str:
    return ARCHETYPE_EMOJI.get(p.archetype, "💎")


def _is_ru(lang: str) -> bool:
    return lang.startswith("ru")


def _can_attach_webapp() -> bool:
    return settings.webapp_public_url.startswith("https://")


# ----------------------------- aiogram markup ------------------------------


def build_persona_carousel_kb(
    personas: Sequence[Persona],
    lang: str = "ru",
    *,
    last_active_slug: Optional[str] = None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if last_active_slug:
        for p in personas:
            if p.slug == last_active_slug:
                label = t("buttons.continue_with", lang, name=p.display_name(lang))
                rows.append(
                    [InlineKeyboardButton(text=label, callback_data=f"pick_persona:{p.slug}")]
                )
                break

    row_buf: list[InlineKeyboardButton] = []
    for p in personas:
        label = f"{persona_emoji(p)} {p.display_name(lang)}, {p.age}"
        row_buf.append(InlineKeyboardButton(text=label[:30], callback_data=f"pick_persona:{p.slug}"))
        if len(row_buf) == 2:
            rows.append(row_buf)
            row_buf = []
    if row_buf:
        rows.append(row_buf)

    rows.append(
        [
            InlineKeyboardButton(text=t("buttons.vip_and_energy", lang), callback_data="open_store"),
            InlineKeyboardButton(text=t("buttons.partner", lang), callback_data="open_partner"),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(text=t("buttons.diary", lang), callback_data="open_diary"),
            InlineKeyboardButton(text=t("buttons.streak", lang), callback_data="open_streak"),
            InlineKeyboardButton(text=t("buttons.help", lang), callback_data="open_help"),
        ]
    )

    if _can_attach_webapp():
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("buttons.miniapp", lang),
                    web_app=WebAppInfo(url=settings.webapp_public_url),
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_chat_action_bar_kb(lang: str = "ru") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(text=t("buttons.ask_photo", lang), callback_data="req_photo"),
            InlineKeyboardButton(text=t("buttons.send_gift", lang), callback_data="open_gifts"),
        ]
    ]
    if _can_attach_webapp():
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("buttons.intimacy_vault", lang),
                    web_app=WebAppInfo(url=f"{settings.webapp_public_url}?tab=vault"),
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_plot_chips_kb(
    assistant_msg_id: int,
    choices: Sequence[str],
    *,
    include_mind: bool,
    lang: str = "ru",
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    chip_row: list[InlineKeyboardButton] = []
    for idx, choice in enumerate(choices[:3]):
        label = choice.strip().split("\n", 1)[0][:22]
        if not label:
            continue
        chip_row.append(
            InlineKeyboardButton(text=label, callback_data=f"act_choice:{assistant_msg_id}:{idx}")
        )
    if chip_row:
        rows.append(chip_row)
    rows.append(
        [
            InlineKeyboardButton(
                text=t("buttons.own_reply", lang), callback_data=f"act_choice_custom:{assistant_msg_id}"
            )
        ]
    )
    if include_mind:
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("buttons.read_mind", lang), callback_data=f"read_mind:{assistant_msg_id}"
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_paywall_kb(lang: str = "ru", discount_pct: int = 0) -> InlineKeyboardMarkup:
    starter = PRODUCTS["starter_pack"]
    plus = PRODUCTS["plus_pack"]
    vw = PRODUCTS["vip_week"]
    vm = PRODUCTS["vip_month"]

    def px(p: int) -> int:
        return int(round(p * (100 - discount_pct) / 100.0))

    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=t("paywall.starter_btn", lang, price=px(starter.stars_price)),
                callback_data=f"buy_stars:starter_pack:{discount_pct}",
            )
        ],
        [
            InlineKeyboardButton(
                text=t("paywall.plus_btn", lang, price=px(plus.stars_price)),
                callback_data=f"buy_stars:plus_pack:{discount_pct}",
            )
        ],
        [
            InlineKeyboardButton(
                text=t("paywall.vip_week_btn", lang, price=px(vw.stars_price)),
                callback_data=f"buy_stars:vip_week:{discount_pct}",
            )
        ],
        [
            InlineKeyboardButton(
                text=t("paywall.vip_month_btn", lang, price=px(vm.stars_price)),
                callback_data=f"buy_stars:vip_month:{discount_pct}",
            )
        ],
        [
            InlineKeyboardButton(
                text=t("paywall.royal_btn", lang),
                callback_data="buy_stars:royal_obsession:0",
            )
        ],
        [
            InlineKeyboardButton(
                text=t("paywall.crypto_btn", lang, bonus=settings.crypto_bonus_pct),
                callback_data="buy_crypto:vip_month",
            )
        ],
    ]
    if _is_ru(lang):
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("paywall.sbp_btn", lang, rub=starter.rub_price),
                    callback_data="buy_sbp:starter_pack",
                )
            ]
        )
    if _can_attach_webapp():
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("paywall.open_miniapp_full", lang),
                    web_app=WebAppInfo(url=f"{settings.webapp_public_url}?tab=store"),
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_gifts_kb(lang: str = "ru") -> InlineKeyboardMarkup:
    is_ru = _is_ru(lang)
    rows = []
    for code, g in GIFTS.items():
        title = g.title_ru if is_ru else g.title_en
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"🎁 {title} (+{g.intimacy_xp_grant} XP · {g.stars_price}⭐)",
                    callback_data=f"buy_stars:{code}:0",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_vault_kb(lang: str, bundle_price: int) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if bundle_price > 0:
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("buttons.unlock_all", lang, stars=bundle_price),
                    callback_data="vault_unlock_all",
                )
            ]
        )
    if _can_attach_webapp():
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("buttons.intimacy_vault", lang),
                    web_app=WebAppInfo(url=f"{settings.webapp_public_url}?tab=vault"),
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_partner_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t("buttons.payout", lang), callback_data="partner_payout")],
            [InlineKeyboardButton(text=t("buttons.support", lang), url="https://t.me/velvetpulse_support")],
        ]
    )


def build_diary_kb(lang: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if _can_attach_webapp():
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("buttons.open_full_journal", lang),
                    web_app=WebAppInfo(url=f"{settings.webapp_public_url}?tab=journal"),
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_streak_kb(lang: str, can_claim: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if can_claim:
        rows.append(
            [InlineKeyboardButton(text=t("buttons.claim_bonus", lang), callback_data="streak_claim")]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_help_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t("buttons.support", lang), url="https://t.me/velvetpulse_support")]
        ]
    )


# ------------------------- native-dict mirrors -----------------------------


def _wa(url: str) -> dict:
    return {"web_app": {"url": url}}


def native_persona_carousel(
    personas: Sequence[Persona], lang: str, *, last_active_slug: Optional[str] = None
) -> dict:
    rows: list[list[dict]] = []
    if last_active_slug:
        for p in personas:
            if p.slug == last_active_slug:
                rows.append(
                    [
                        {
                            "text": t("buttons.continue_with", lang, name=p.display_name(lang)),
                            "callback_data": f"pick_persona:{p.slug}",
                        }
                    ]
                )
                break

    row_buf: list[dict] = []
    for p in personas:
        label = f"{persona_emoji(p)} {p.display_name(lang)}, {p.age}"
        row_buf.append({"text": label[:30], "callback_data": f"pick_persona:{p.slug}"})
        if len(row_buf) == 2:
            rows.append(row_buf)
            row_buf = []
    if row_buf:
        rows.append(row_buf)

    rows.append(
        [
            {"text": t("buttons.vip_and_energy", lang), "callback_data": "open_store"},
            {"text": t("buttons.partner", lang), "callback_data": "open_partner"},
        ]
    )
    rows.append(
        [
            {"text": t("buttons.diary", lang), "callback_data": "open_diary"},
            {"text": t("buttons.streak", lang), "callback_data": "open_streak"},
            {"text": t("buttons.help", lang), "callback_data": "open_help"},
        ]
    )

    if _can_attach_webapp():
        rows.append([{"text": t("buttons.miniapp", lang), **_wa(settings.webapp_public_url)}])
    return {"inline_keyboard": rows}


def native_chat_action_bar(lang: str) -> dict:
    rows: list[list[dict]] = [
        [
            {"text": t("buttons.ask_photo", lang), "callback_data": "req_photo"},
            {"text": t("buttons.send_gift", lang), "callback_data": "open_gifts"},
        ]
    ]
    if _can_attach_webapp():
        rows.append([{"text": t("buttons.intimacy_vault", lang), **_wa(f"{settings.webapp_public_url}?tab=vault")}])
    return {"inline_keyboard": rows}


def native_plot_chips(
    assistant_msg_id: int, choices: Sequence[str], *, include_mind: bool, lang: str
) -> dict:
    rows: list[list[dict]] = []
    chip_row: list[dict] = []
    for idx, choice in enumerate(choices[:3]):
        label = choice.strip().split("\n", 1)[0][:22]
        if not label:
            continue
        chip_row.append({"text": label, "callback_data": f"act_choice:{assistant_msg_id}:{idx}"})
    if chip_row:
        rows.append(chip_row)
    rows.append(
        [{"text": t("buttons.own_reply", lang), "callback_data": f"act_choice_custom:{assistant_msg_id}"}]
    )
    if include_mind:
        rows.append(
            [{"text": t("buttons.read_mind", lang), "callback_data": f"read_mind:{assistant_msg_id}"}]
        )
    return {"inline_keyboard": rows}


def native_paywall(lang: str, discount_pct: int = 0) -> dict:
    starter = PRODUCTS["starter_pack"]
    plus = PRODUCTS["plus_pack"]
    vw = PRODUCTS["vip_week"]
    vm = PRODUCTS["vip_month"]

    def px(p: int) -> int:
        return int(round(p * (100 - discount_pct) / 100.0))

    rows: list[list[dict]] = [
        [
            {
                "text": t("paywall.starter_btn", lang, price=px(starter.stars_price)),
                "callback_data": f"buy_stars:starter_pack:{discount_pct}",
            }
        ],
        [
            {
                "text": t("paywall.plus_btn", lang, price=px(plus.stars_price)),
                "callback_data": f"buy_stars:plus_pack:{discount_pct}",
            }
        ],
        [
            {
                "text": t("paywall.vip_week_btn", lang, price=px(vw.stars_price)),
                "callback_data": f"buy_stars:vip_week:{discount_pct}",
            }
        ],
        [
            {
                "text": t("paywall.vip_month_btn", lang, price=px(vm.stars_price)),
                "callback_data": f"buy_stars:vip_month:{discount_pct}",
            }
        ],
        [{"text": t("paywall.royal_btn", lang), "callback_data": "buy_stars:royal_obsession:0"}],
        [
            {
                "text": t("paywall.crypto_btn", lang, bonus=settings.crypto_bonus_pct),
                "callback_data": "buy_crypto:vip_month",
            }
        ],
    ]
    if _is_ru(lang):
        rows.append(
            [
                {
                    "text": t("paywall.sbp_btn", lang, rub=starter.rub_price),
                    "callback_data": "buy_sbp:starter_pack",
                }
            ]
        )
    if _can_attach_webapp():
        rows.append(
            [
                {
                    "text": t("paywall.open_miniapp_full", lang),
                    **_wa(f"{settings.webapp_public_url}?tab=store"),
                }
            ]
        )
    return {"inline_keyboard": rows}


def native_gifts(lang: str) -> dict:
    is_ru = _is_ru(lang)
    return {
        "inline_keyboard": [
            [
                {
                    "text": f"🎁 {g.title_ru if is_ru else g.title_en} (+{g.intimacy_xp_grant} XP · {g.stars_price}⭐)",
                    "callback_data": f"buy_stars:{code}:0",
                }
            ]
            for code, g in GIFTS.items()
        ]
    }


def native_vault(lang: str, bundle_price: int) -> dict:
    rows: list[list[dict]] = []
    if bundle_price > 0:
        rows.append(
            [{"text": t("buttons.unlock_all", lang, stars=bundle_price), "callback_data": "vault_unlock_all"}]
        )
    if _can_attach_webapp():
        rows.append([{"text": t("buttons.intimacy_vault", lang), **_wa(f"{settings.webapp_public_url}?tab=vault")}])
    return {"inline_keyboard": rows}


def native_partner(lang: str) -> dict:
    return {
        "inline_keyboard": [
            [{"text": t("buttons.payout", lang), "callback_data": "partner_payout"}],
            [{"text": t("buttons.support", lang), "url": "https://t.me/velvetpulse_support"}],
        ]
    }


def native_diary(lang: str) -> dict:
    rows: list[list[dict]] = []
    if _can_attach_webapp():
        rows.append(
            [{"text": t("buttons.open_full_journal", lang), **_wa(f"{settings.webapp_public_url}?tab=journal")}]
        )
    return {"inline_keyboard": rows}


def native_streak(lang: str, can_claim: bool) -> dict:
    rows: list[list[dict]] = []
    if can_claim:
        rows.append([{"text": t("buttons.claim_bonus", lang), "callback_data": "streak_claim"}])
    return {"inline_keyboard": rows}


def native_help(lang: str) -> dict:
    return {
        "inline_keyboard": [[{"text": t("buttons.support", lang), "url": "https://t.me/velvetpulse_support"}]]
    }


MOOD_EMOJI: dict[str, str] = {
    "teasing": "😏",
    "composed": "🫧",
    "flustered": "🙈",
    "jealous": "🔥",
    "aroused": "💋",
    "vulnerable": "🫂",
    "obsessed": "💫",
    "playful": "😜",
    "intriguing": "💭",
}


def mood_prefix(mood: Optional[str]) -> str:
    if not mood:
        return ""
    emoji = MOOD_EMOJI.get(mood.lower().strip(), "")
    return f"{emoji} " if emoji else ""


def typing_dwell_seconds(reply_text: str) -> float:
    length = max(1, len(reply_text or ""))
    return min(3.2, max(0.8, length * 0.012))
