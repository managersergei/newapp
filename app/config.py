from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "ConnecticaGrowth"
    ENV: str = "development"
    HOST: str = "127.0.0.1"
    PORT: int = 8099
    PUBLIC_BASE_URL: str = "http://127.0.0.1:8099"
    ADMIN_API_KEY: str = "connectica_admin_secret_change_me"

    CONNECTICA_TG_BOT: str = "ConnecticaBot"
    CONNECTICA_DEFAULT_CITY: str = "msk"

    DATABASE_PATH: str = str(BASE_DIR / "data" / "connectica_traffic.db")
    STORAGE_DIR: str = str(BASE_DIR / "data" / "creatives")

    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = "https://openrouter.ai/api/v1"
    LLM_MODEL: str = "deepseek/deepseek-chat"

    KUDAGO_API_ENABLED: bool = False
    TIMEPAD_API_TOKEN: str = ""
    VK_ACCESS_TOKEN: str = ""
    SCRAPER_PROXY_URL: str = ""
    IG_SESSION_COOKIE: str = ""

    # Instagram Graph API (business discovery: public posts of business accounts).
    IG_GRAPH_ACCESS_TOKEN: str = ""
    IG_BUSINESS_ACCOUNT_ID: str = ""
    IG_GRAPH_API_VERSION: str = ""

    # Afisha harvesting.
    HARVEST_WINDOW_DAYS: int = 14
    HARVEST_INTERVAL_MINUTES: int = 0
    HARVEST_CITIES: str = ""

    # Funnel.
    PRIVACY_URL: str = ""
    JOIN_RATE_LIMIT_PER_MINUTE: int = 20
    JOIN_COUNTED_PER_ADDRESS: int = 5
    TRUST_PROXY_HEADERS: bool = False
    START_PARAM_CLICK_ID: bool = False
    BOT_CALLBACK_SECRET: str = ""

    # Autopilot: background orchestrator and content publishers.
    AUTOPILOT_ENABLED: bool = True
    AUTOPILOT_HARVEST_MINUTES: int = 180
    AUTOPILOT_INTENT_MINUTES: int = 120
    AUTOPILOT_CREATIVES_MINUTES: int = 720
    AUTOPILOT_B2B_MINUTES: int = 1440
    AUTOPILOT_PACKS_MINUTES: int = 1440
    AUTOPILOT_PUBLISHER_MINUTES: int = 1440
    AUTOPILOT_NOTIFIER_MINUTES: int = 1440
    AUTOPILOT_INTENT_MODE: str = "demo_or_live"
    # Brand channel publishing: empty values keep the publisher in dry-run mode.
    BRAND_TG_BOT_TOKEN: str = ""
    BRAND_TG_CHANNEL: str = ""
    OWNER_TG_CHAT_ID: str = ""
    # Shared token the external farm presents when pulling tasks.
    FARM_WORKER_TOKEN: str = ""


settings = Settings()
