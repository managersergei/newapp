from __future__ import annotations

import uuid
from typing import Any, Optional

from app.billing.catalog import get_product
from app.bot.native_tg_client import NativeTelegramClient
from app.config import settings
from app.db.models import VaultMedia

try:
    from aiogram.types import (
        FSInputFile,
        InlineKeyboardButton,
        InlineKeyboardMarkup,
        InputPaidMediaPhoto,
        LabeledPrice,
        WebAppInfo,
    )

    HAS_AIOGRAM = True
except ImportError:
    HAS_AIOGRAM = False


def encode_stars_payload(product_code: str, user_id: int, vault_media_id: Optional[int] = None) -> str:
    vm_part = str(vault_media_id) if vault_media_id is not None else "0"
    nonce = uuid.uuid4().hex[:8]
    return f"vp:{product_code}:{user_id}:{vm_part}:{nonce}"


def decode_stars_payload(payload: str) -> tuple[str, int, Optional[int]]:
    parts = payload.split(":")
    if len(parts) < 4 or parts[0] != "vp":
        raise ValueError(f"Malformed Stars payload: {payload}")
    product_code = parts[1]
    user_id = int(parts[2])
    vm_raw = int(parts[3])
    return product_code, user_id, (vm_raw if vm_raw > 0 else None)


async def send_paid_photo_with_vault_shield(
    bot: Any,
    chat_id: int,
    vault_item: VaultMedia,
    lang: str = "ru",
) -> None:
    """
    Sends native 1-tap Telegram Paid Media (Stars / XTR) with Two-Tier Vault Shield.
    Works seamlessly with both aiogram.Bot and NativeTelegramClient.
    """
    media_file_path = vault_item.tease_path if settings.safe_stars_mode else vault_item.full_path
    payload = vault_item.tg_paid_payload or encode_stars_payload(
        "photo_unlock", vault_item.user_id, vault_item.id
    )
    is_ru = lang.startswith("ru")

    caption = (
        "Личное фото только для тебя. Разблокируй в 1 касание — полная 18+ версия также откроется в твоём Private Vault."
        if is_ru
        else "Private photo just for you. Unlock in 1 tap — full 18+ edition also unlocks in your Private Vault."
    )

    if isinstance(bot, NativeTelegramClient) or not HAS_AIOGRAM:
        client = bot if isinstance(bot, NativeTelegramClient) else NativeTelegramClient()
        try:
            await client.send_paid_media_photo(
                chat_id=chat_id,
                star_count=vault_item.star_price,
                photo_path=media_file_path,
                payload=payload,
                caption=caption,
            )
        finally:
            if not isinstance(bot, NativeTelegramClient):
                await client.close()
        return

    await bot.send_paid_media(
        chat_id=chat_id,
        star_count=vault_item.star_price,
        media=[InputPaidMediaPhoto(media=FSInputFile(media_file_path))],
        payload=payload,
        caption=caption,
    )

    if vault_item.rating == "nsfw" and settings.webapp_public_url.startswith("https://"):
        vault_url = f"{settings.webapp_public_url}?tab=vault&media_id={vault_item.id}"
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="Открыть 18+ Private Vault" if is_ru else "Open 18+ Private Vault",
                        web_app=WebAppInfo(url=vault_url),
                    )
                ]
            ]
        )
        await bot.send_message(
            chat_id=chat_id,
            text=(
                "После разблокировки полная версия без цензуры доступна в закрытом сейфе:"
                if is_ru
                else "Once unlocked, the uncensored edition is ready inside your Private Vault:"
            ),
            reply_markup=kb,
        )


async def send_stars_invoice_in_chat(
    bot: Any,
    chat_id: int,
    product_code: str,
    user_id: int,
    lang: str = "ru",
    vault_media_id: Optional[int] = None,
    discount_pct: int = 0,
) -> None:
    product = get_product(product_code)
    if not product:
        raise ValueError(f"Unknown product: {product_code}")

    is_ru = lang.startswith("ru")
    star_amount = max(1, int(round(product.stars_price * (100 - discount_pct) / 100.0)))
    payload = encode_stars_payload(product.code, user_id, vault_media_id)
    title = product.title_ru if is_ru else product.title_en
    desc = product.desc_ru if is_ru else product.desc_en

    if isinstance(bot, NativeTelegramClient) or not HAS_AIOGRAM:
        client = bot if isinstance(bot, NativeTelegramClient) else NativeTelegramClient()
        try:
            await client.call(
                "sendInvoice",
                {
                    "chat_id": chat_id,
                    "title": title,
                    "description": desc,
                    "payload": payload,
                    "provider_token": "",
                    "currency": "XTR",
                    "prices": [{"label": title, "amount": star_amount}],
                },
            )
        finally:
            if not isinstance(bot, NativeTelegramClient):
                await client.close()
        return

    await bot.send_invoice(
        chat_id=chat_id,
        title=title,
        description=desc,
        payload=payload,
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=title, amount=star_amount)],
    )


async def create_stars_webapp_invoice_link(
    bot: Optional[Any],
    product_code: str,
    user_id: int,
    lang: str = "ru",
    vault_media_id: Optional[int] = None,
) -> str:
    """Generates a native t.me/$... Stars invoice URL for Telegram.WebApp.openInvoice()."""
    product = get_product(product_code)
    if not product:
        raise ValueError(f"Unknown product: {product_code}")

    is_ru = lang.startswith("ru")
    payload = encode_stars_payload(product.code, user_id, vault_media_id)
    title = product.title_ru if is_ru else product.title_en
    desc = product.desc_ru if is_ru else product.desc_en

    if not settings.has_real_bot_token:
        return f"https://t.me/${payload}"

    if bot is not None and HAS_AIOGRAM and not isinstance(bot, NativeTelegramClient):
        return await bot.create_invoice_link(
            title=title,
            description=desc,
            payload=payload,
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=title, amount=product.stars_price)],
        )

    client = bot if isinstance(bot, NativeTelegramClient) else NativeTelegramClient()
    try:
        return await client.create_stars_invoice_link(title, desc, payload, product.stars_price)
    finally:
        if not isinstance(bot, NativeTelegramClient):
            await client.close()
