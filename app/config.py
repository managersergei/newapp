from __future__ import annotations

from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
GENERATED_MEDIA_DIR = DATA_DIR / "media"
PROMO_OUTPUT_DIR = DATA_DIR / "promo"


class Settings(BaseSettings):
    # Reads .env then overrides with .env.local — standard local-vs-template pattern.
    # .env may hold shared non-secret defaults (template/example) while .env.local holds the
    # actual production/dev keys and never enters git (listed in .gitignore).
    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR / ".env"), str(BASE_DIR / ".env.local")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "VelvetPulse"
    env: str = "development"
    host: str = "0.0.0.0"
    port: int = 8090

    # Telegram Bot & TMA
    bot_token: str = "1234567890:DEV_PLACEHOLDER_TOKEN"
    bot_username: str = "VelvetPulseBot"
    delivery_bot_token: str = ""
    webapp_public_url: str = "http://127.0.0.1:8090/app"
    webhook_url: str = ""
    webhook_secret: str = "velvet_webhook_secret_change_me"
    admin_api_key: str = "velvet_admin_secret_change_me"
    allow_dev_webapp_auth: bool = True
    # Max age of a Telegram Mini App initData payload (in seconds). Only enforced in production.
    # 300 seconds = 5 minutes — lines up with Telegram's own WebApp init signing window and kills replay
    # of a stolen initData string pulled out of a victim's device inspector.
    init_data_max_age_seconds: int = 300

    # Two-Tier Vault Shield: keeps sendPaidMedia App-Store/Fragment safe while serving 18+ in TMA Vault
    safe_stars_mode: bool = True

    # Storage
    database_url: str = f"sqlite+aiosqlite:///{DATA_DIR / 'companion.db'}"
    redis_url: str = "memory://"

    # LLM Router
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    primary_rp_model: str = "anthracite-org/magnum-v4-72b"
    fallback_rp_model: str = "thedrummer/unslopnemo-12b"
    extract_model: str = "deepseek/deepseek-chat"
    openrouter_provider_order: str = "Venice,DeepInfra,Novita"

    # Consistent Face Image Pipeline (Tier 1: fal.ai PuLID-Flux | Tier 2 18+ Vault: Novita AI & RunPod ComfyUI)
    fal_api_key: str = ""
    fal_pulid_endpoint: str = "https://fal.run/fal-ai/flux-pulid"
    novita_api_key: str = ""
    novita_base_url: str = "https://api.novita.ai/v3"
    novita_nsfw_model: str = "lustifySDXLNSFW_v10_112450.safetensors"
    runpod_api_key: str = ""
    runpod_comfy_endpoint_id: str = ""
    uncensored_img_api_url: str = ""
    uncensored_img_api_key: str = ""

    # Voice Engine
    tts_api_url: str = ""
    tts_api_key: str = ""
    tts_model: str = "fish-speech-1.5"
    ffmpeg_bin: str = "ffmpeg"

    # Incoming Voice STT (Whisper-compatible: Groq / OpenAI / OpenRouter)
    stt_api_url: str = ""
    stt_api_key: str = ""
    stt_model: str = "whisper-large-v3-turbo"

    # Multi-Billing
    cryptopay_api_token: str = ""
    cryptopay_base_url: str = "https://pay.crypt.bot/api"
    crypto_bonus_pct: int = 25
    sbp_payment_base_url: str = ""
    sbp_webhook_secret: str = "sbp_secret_change_me"

    # Unit Economics
    free_start_energy: int = Field(default=20, ge=1)
    photo_unlock_stars: int = Field(default=69, ge=1)
    voice_energy_cost: int = Field(default=2, ge=1)
    partner_revshare_pct: int = Field(default=35, ge=0, le=80)
    stars_to_usd_net_rate: float = 0.013

    @property
    def provider_order_list(self) -> List[str]:
        return [p.strip() for p in self.openrouter_provider_order.split(",") if p.strip()]

    @property
    def has_real_bot_token(self) -> bool:
        return (
            bool(self.bot_token)
            and ":" in self.bot_token
            and "PLACEHOLDER" not in self.bot_token
            and "REPLACE" not in self.bot_token
        )


settings = Settings()
for directory in (DATA_DIR, GENERATED_MEDIA_DIR, PROMO_OUTPUT_DIR):
    directory.mkdir(parents=True, exist_ok=True)
