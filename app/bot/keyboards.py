from __future__ import annotations

from typing import Sequence

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from app.billing.catalog import GIFTS, PRODUCTS
from app.config import settings
from app.db.models import Persona


def _can_attach_webapp() -> bool:
    return settings.webapp_public_url.startswith("https://")


def build_persona_carousel_kb(personas: Sequence[Persona], lang: str = "ru") -> InlineKeyboardMarkup:
    is_ru = lang.startswith("ru")
    rows: list[list[InlineKeyboardButton]] = []

    if _can_attach_webapp():
        rows.append(
            [
                InlineKeyboardButton(
                    text="Открыть 3D Галерею и Сейф (Mini App)" if is_ru else "Open Character Gallery & Vault",
                    web_app=WebAppInfo(url=settings.webapp_public_url),
                )
            ]
        )

    for p in personas:
        name = p.display_name(lang)
        tagline = (p.tagline_i18n or {}).get("ru" if is_ru else "en", "")
        label = f"{name}, {p.age} — {tagline}"[:58]
        rows.append([InlineKeyboardButton(text=label, callback_data=f"pick_persona:{p.slug}")])

    rows.append(
        [
            InlineKeyboardButton(
                text="VIP & Энергия" if is_ru else "VIP & Energy",
                callback_data="open_store",
            ),
            InlineKeyboardButton(
                text="Партнёрка 35%" if is_ru else "35% Affiliate",
                callback_data="open_partner",
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_chat_action_bar_kb(lang: str = "ru") -> InlineKeyboardMarkup:
    is_ru = lang.startswith("ru")
    row1 = [
        InlineKeyboardButton(
            text="Попросить фото" if is_ru else "Ask for Selfie",
            callback_data="req_photo",
        ),
        InlineKeyboardButton(
            text="Сделать подарок" if is_ru else "Send Gift",
            callback_data="open_gifts",
        ),
    ]
    rows = [row1]
    if _can_attach_webapp():
        rows.append(
            [
                InlineKeyboardButton(
                    text="Шкала близости и 18+ Vault" if is_ru else "Intimacy & 18+ Vault",
                    web_app=WebAppInfo(url=f"{settings.webapp_public_url}?tab=vault"),
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_paywall_kb(lang: str = "ru", discount_pct: int = 0) -> InlineKeyboardMarkup:
    is_ru = lang.startswith("ru")
    starter = PRODUCTS["starter_pack"]
    vip_w = PRODUCTS["vip_week"]
    vip_m = PRODUCTS["vip_month"]

    s_stars = int(round(starter.stars_price * (100 - discount_pct) / 100.0))
    vw_stars = int(round(vip_w.stars_price * (100 - discount_pct) / 100.0))
    vm_stars = int(round(vip_m.stars_price * (100 - discount_pct) / 100.0))

    rows = [
        [
            InlineKeyboardButton(
                text=(
                    f"Starter 160 Энергии — {s_stars} Stars"
                    if is_ru
                    else f"Starter 160 Energy — {s_stars} Stars"
                ),
                callback_data=f"buy_stars:starter_pack:{discount_pct}",
            )
        ],
        [
            InlineKeyboardButton(
                text=(
                    f"VIP 7 Дней Безлимит — {vw_stars} Stars"
                    if is_ru
                    else f"VIP 7 Days Unlimited — {vw_stars} Stars"
                ),
                callback_data=f"buy_stars:vip_week:{discount_pct}",
            )
        ],
        [
            InlineKeyboardButton(
                text=(
                    f"VIP 30 Дней — {vm_stars} Stars"
                    if is_ru
                    else f"VIP 30 Days — {vm_stars} Stars"
                ),
                callback_data=f"buy_stars:vip_month:{discount_pct}",
            )
        ],
        [
            InlineKeyboardButton(
                text=(
                    f"USDT / TON (+{settings.crypto_bonus_pct}% бонус энергии)"
                    if is_ru
                    else f"USDT / TON (+{settings.crypto_bonus_pct}% Bonus Energy)"
                ),
                callback_data="buy_crypto:vip_month",
            )
        ],
    ]
    if is_ru:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"СБП / Карта РФ — {starter.rub_price} RUB",
                    callback_data="buy_sbp:starter_pack",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_gifts_kb(lang: str = "ru") -> InlineKeyboardMarkup:
    is_ru = lang.startswith("ru")
    rows = []
    for code, g in GIFTS.items():
        title = g.title_ru if is_ru else g.title_en
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{title} (+{g.intimacy_xp_grant} XP) — {g.stars_price} Stars",
                    callback_data=f"buy_stars:{code}:0",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)
