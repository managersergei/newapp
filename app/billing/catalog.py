from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class ProductSpec:
    code: str
    kind: str  # media | energy | vip | gift | tripwire | anchor
    title_ru: str
    title_en: str
    desc_ru: str
    desc_en: str
    stars_price: int
    usd_price: float
    rub_price: int
    energy_grant: int = 0
    vip_days: int = 0
    intimacy_xp_grant: int = 0
    gift_scene_prompt: str = ""
    # v2.0 psychology-of-pricing fields
    badge: str = ""  # "most_popular" | "best_value" | "one_time_only" | "anchor"
    strikethrough_stars: int = 0  # Shows "~~250~~ 99" style framing
    one_time: bool = False  # Enforced server-side by assert_welcome_tripwire_eligible


PRODUCTS: Dict[str, ProductSpec] = {
    "welcome_tripwire": ProductSpec(
        code="welcome_tripwire",
        kind="tripwire",
        title_ru="Welcome Tripwire (-60%) — 99 Stars",
        title_en="Welcome Tripwire (-60%) — 99 Stars",
        desc_ru="Разовый пакет новичка: 110 Энергии + 60 XP близости. Доступен ТОЛЬКО до первой оплаты.",
        desc_en="One-time welcome offer: 110 Energy + 60 Intimacy XP. Only available before your first purchase.",
        stars_price=99,
        usd_price=1.99,
        rub_price=179,
        energy_grant=110,
        intimacy_xp_grant=60,
        badge="one_time_only",
        strikethrough_stars=250,
        one_time=True,
    ),
    "photo_unlock": ProductSpec(
        code="photo_unlock",
        kind="media",
        title_ru="Открыть приватное фото",
        title_en="Unlock Private Photo",
        desc_ru="Мгновенный доступ к фото в чате и полной 18+ версии в Private Vault",
        desc_en="Instant access to the photo and full 18+ version in Private Vault",
        stars_price=69,
        usd_price=1.39,
        rub_price=129,
        intimacy_xp_grant=45,
    ),
    "starter_pack": ProductSpec(
        code="starter_pack",
        kind="energy",
        title_ru="Starter Pack (160 Энергии)",
        title_en="Starter Pack (160 Energy)",
        desc_ru="160 сообщений, приватные фото и голосовые с дыханием",
        desc_en="160 messages plus private selfies and breathy voice notes",
        stars_price=250,
        usd_price=4.99,
        rub_price=449,
        energy_grant=160,
        intimacy_xp_grant=30,
    ),
    "plus_pack": ProductSpec(
        code="plus_pack",
        kind="energy",
        title_ru="Passion Pack (450 Энергии)",
        title_en="Passion Pack (450 Energy)",
        desc_ru="Большой запас энергии для долгих ночных сцен и кастомных фото",
        desc_en="Deep energy reserve for extended late-night scenes and custom photos",
        stars_price=600,
        usd_price=11.99,
        rub_price=1090,
        energy_grant=450,
        intimacy_xp_grant=80,
    ),
    "vip_week": ProductSpec(
        code="vip_week",
        kind="vip",
        title_ru="VIP Pass — 7 дней безлимита",
        title_en="VIP Pass — 7 Days Unlimited",
        desc_ru="Безлимит 18+ текста, глубокая память, конструктор девушек + 120 бонус-энергии",
        desc_en="Unlimited 18+ text, deep memory, custom girl builder + 120 bonus energy",
        stars_price=750,
        usd_price=9.99,
        rub_price=890,
        energy_grant=120,
        vip_days=7,
        intimacy_xp_grant=110,
    ),
    "vip_month": ProductSpec(
        code="vip_month",
        kind="vip",
        title_ru="VIP Unlimited — 30 дней · ХИТ",
        title_en="VIP Unlimited — 30 Days · MOST POPULAR",
        desc_ru="Полный безлимит текста 18+, доступ ко всем героиням, Private Vault + 400 энергии",
        desc_en="Full 30-day unlimited 18+ chat, Custom Girl Builder, Private Vault + 400 energy",
        stars_price=1750,
        usd_price=19.99,
        rub_price=1890,
        energy_grant=400,
        vip_days=30,
        intimacy_xp_grant=250,
        badge="most_popular",
    ),
    "royal_obsession": ProductSpec(
        code="royal_obsession",
        kind="anchor",
        title_ru="Royal Obsession Pass — 3500 Stars",
        title_en="Royal Obsession Pass — 3500 Stars",
        desc_ru="Премиальный якорный тариф: 90 дней VIP, 1200 Энергии, +500 XP, приоритетная GPU-очередь и эксклюзивные 18+ сцены.",
        desc_en="Premium anchor pass: 90 days VIP, 1200 Energy, +500 XP, priority GPU queue, exclusive 18+ scenes.",
        stars_price=3500,
        usd_price=44.99,
        rub_price=4290,
        energy_grant=1200,
        vip_days=90,
        intimacy_xp_grant=500,
        badge="anchor",
    ),
}

GIFTS: Dict[str, ProductSpec] = {
    "gift_wine": ProductSpec(
        code="gift_wine",
        kind="gift",
        title_ru="Бокал красного вина",
        title_en="Glass of Aged Pinot Noir",
        desc_ru="+55 XP близости и расслабленная вечерняя сцена с селфи",
        desc_en="+55 Intimacy XP and an intimate late-night wine scene with selfie",
        stars_price=120,
        usd_price=2.40,
        rub_price=220,
        intimacy_xp_grant=55,
        gift_scene_prompt="holding a glass of red wine, warm candlelight, flushed cheeks, flirtatious gaze",
    ),
    "gift_lingerie": ProductSpec(
        code="gift_lingerie",
        kind="gift",
        title_ru="Кружевной комплект",
        title_en="Sheer Black Lace Set",
        desc_ru="+130 XP близости — она примерит его прямо сейчас и пришлёт фото в Vault",
        desc_en="+130 Intimacy XP — she tries it on right now and sends a private Vault photo",
        stars_price=350,
        usd_price=6.99,
        rub_price=640,
        intimacy_xp_grant=130,
        gift_scene_prompt="wearing sheer black lace lingerie set in bedroom mirror, sensual pose, soft rim light",
    ),
    "gift_hotel": ProductSpec(
        code="gift_hotel",
        kind="gift",
        title_ru="Номер в панорамном пентхаусе",
        title_en="Panoramic Penthouse Suite",
        desc_ru="+260 XP близости — мгновенный перенос сцены в отель с панорамным видом",
        desc_en="+260 Intimacy XP — moves your current scene to a luxury night penthouse",
        stars_price=650,
        usd_price=12.99,
        rub_price=1190,
        intimacy_xp_grant=260,
        gift_scene_prompt="luxury high-floor hotel penthouse window with city lights at night, silk robe slipping off shoulder",
    ),
    "gift_obsession": ProductSpec(
        code="gift_obsession",
        kind="gift",
        title_ru="Ключ от всех запретов",
        title_en="Velvet Choker & Private Key",
        desc_ru="+450 XP близости — максимальный скачок отношений и эксклюзивная 18+ сцена",
        desc_en="+450 Intimacy XP — massive relationship jump and uninhibited 18+ scene",
        stars_price=1000,
        usd_price=19.99,
        rub_price=1850,
        intimacy_xp_grant=450,
        gift_scene_prompt="velvet choker around neck, intense devoted gaze on king bed, moody crimson and amber glow",
    ),
}

ALL_CATALOG: Dict[str, ProductSpec] = {**PRODUCTS, **GIFTS}


def get_product(code: str) -> Optional[ProductSpec]:
    return ALL_CATALOG.get(code)
