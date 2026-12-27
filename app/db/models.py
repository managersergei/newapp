from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    username: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    first_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    lang_code: Mapped[str] = mapped_column(String(8), default="ru", nullable=False)
    timezone_offset: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    source_tag: Mapped[Optional[str]] = mapped_column(String(128), index=True, nullable=True)
    referrer_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )

    energy_balance: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    free_voice_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    free_photo_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    vip_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    daily_vip_photos_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    daily_vip_voices_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    total_stars_spent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_usd_spent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    partner_balance_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    partner_total_earned_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # v2.0 Daily Check-In Streak Engine
    streak_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    streak_best: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_streak_claim_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    active_persona_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("personas.id", ondelete="SET NULL"), nullable=True
    )
    safety_strikes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    last_active_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    relationships: Mapped[List["Relationship"]] = relationship(
        "Relationship", back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def is_vip(self) -> bool:
        if not self.vip_until:
            return False
        vip_dt = self.vip_until
        if vip_dt.tzinfo is None:
            vip_dt = vip_dt.replace(tzinfo=timezone.utc)
        return vip_dt > utcnow()

    def touch_activity(self, now: Optional[datetime] = None) -> None:
        """Updates last_active_at and resets daily VIP photo/voice counters on UTC date rollover."""
        ts = now or utcnow()
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        prev = self.last_active_at
        if prev is not None:
            if prev.tzinfo is None:
                prev = prev.replace(tzinfo=timezone.utc)
            if prev.date() < ts.date():
                self.daily_vip_photos_used = 0
                self.daily_vip_voices_used = 0
        self.last_active_at = ts


class Persona(Base):
    __tablename__ = "personas"
    __table_args__ = (CheckConstraint("age >= 21", name="ck_persona_adult_21_plus"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name_i18n: Mapped[Dict[str, str]] = mapped_column(JSON, nullable=False)
    tagline_i18n: Mapped[Dict[str, str]] = mapped_column(JSON, default=dict, nullable=False)
    bio_i18n: Mapped[Dict[str, str]] = mapped_column(JSON, default=dict, nullable=False)
    age: Mapped[int] = mapped_column(Integer, nullable=False)
    archetype: Mapped[str] = mapped_column(String(64), nullable=False)

    visual_dna: Mapped[str] = mapped_column(Text, nullable=False)
    system_prompt_ru: Mapped[str] = mapped_column(Text, nullable=False)
    system_prompt_en: Mapped[str] = mapped_column(Text, nullable=False)
    opening_scenes_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    voice_style: Mapped[str] = mapped_column(String(64), default="warm_playful", nullable=False)
    voice_ref_path: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    face_ref_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    lora_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    preview_media_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    is_custom: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    owner_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    def display_name(self, lang: str = "ru") -> str:
        key = "ru" if lang.startswith("ru") else "en"
        return self.name_i18n.get(key) or self.name_i18n.get("en") or self.slug


class Relationship(Base):
    __tablename__ = "relationships"
    __table_args__ = (UniqueConstraint("user_id", "persona_id", name="uq_user_persona_rel"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    persona_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("personas.id", ondelete="CASCADE"), index=True, nullable=False
    )
    active_scene_slug: Mapped[str] = mapped_column(String(64), default="default", nullable=False)

    intimacy_xp: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    intimacy_level: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    turns_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    user_dossier_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    scene_state_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    proactive_pings_sent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_user_msg_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="relationships")
    persona: Mapped["Persona"] = relationship("Persona")
    messages: Mapped[List["Message"]] = relationship(
        "Message", back_populates="relationship", cascade="all, delete-orphan"
    )
    memories: Mapped[List["MemoryFact"]] = relationship(
        "MemoryFact", back_populates="relationship", cascade="all, delete-orphan"
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_rel_created", "relationship_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    relationship_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("relationships.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant | system
    content: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(String(24), default="none", nullable=False)
    media_file_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    vault_media_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("vault_media.id", ondelete="SET NULL"), nullable=True
    )
    tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # v2.0: Read-Her-Mind + Dynamic Mood + Plot-Choice Chips
    inner_thought: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    mood: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    suggested_choices_json: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    thought_revealed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    relationship: Mapped["Relationship"] = relationship("Relationship", back_populates="messages")


class MemoryFact(Base):
    __tablename__ = "memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    relationship_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("relationships.id", ondelete="CASCADE"), index=True, nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), default="episodic", nullable=False)
    fact_text: Mapped[str] = mapped_column(Text, nullable=False)
    importance: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    embedding_json: Mapped[List[float]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    relationship: Mapped["Relationship"] = relationship("Relationship", back_populates="memories")


class VaultMedia(Base):
    """Stores both App-Store-safe Tease previews and Private 18+ Vault renders."""

    __tablename__ = "vault_media"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    relationship_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("relationships.id", ondelete="CASCADE"), index=True, nullable=False
    )
    persona_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("personas.id", ondelete="CASCADE"), nullable=False
    )
    rating: Mapped[str] = mapped_column(String(16), default="tease", nullable=False)  # sfw | tease | nsfw
    caption: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    prompt_used: Mapped[str] = mapped_column(Text, nullable=False)
    blurred_path: Mapped[str] = mapped_column(String(512), nullable=False)
    tease_path: Mapped[str] = mapped_column(String(512), nullable=False)
    full_path: Mapped[str] = mapped_column(String(512), nullable=False)
    tg_paid_payload: Mapped[Optional[str]] = mapped_column(String(128), unique=True, index=True, nullable=True)
    star_price: Mapped[int] = mapped_column(Integer, default=69, nullable=False)
    is_unlocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    unlock_source: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    partner_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    partner_commission_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    provider: Mapped[str] = mapped_column(String(24), nullable=False)  # tg_stars | cryptopay | sbp
    external_tx_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    product_code: Mapped[str] = mapped_column(String(64), nullable=False)
    vault_media_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("vault_media.id", ondelete="SET NULL"), nullable=True
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(16), nullable=False)  # XTR | USDT | TON | RUB
    usd_equivalent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)  # pending | paid | refunded
    payload_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SafetyIncident(Base):
    __tablename__ = "safety_incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)
    surface: Mapped[str] = mapped_column(String(32), nullable=False)  # chat | custom_persona | image_prompt
    raw_excerpt: Mapped[str] = mapped_column(String(512), nullable=False)
    matched_rule: Mapped[str] = mapped_column(String(128), nullable=False)
    action_taken: Mapped[str] = mapped_column(String(32), nullable=False)  # blocked | banned
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
