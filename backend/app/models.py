"""Data model.

The core object is the *cultural node* (عقدة ثقافية): an oral narrative that has been
transcribed, pinned to a place in Al-Ahsa and verified by the community. Every node maps
onto CIDOC-CRM on export (see cidoc.py).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """A heritage ambassador (سفير التراث), reviewer or institution admin. Narrators are NOT users."""

    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20), default="ambassador")  # ambassador | reviewer | admin
    points: Mapped[int] = mapped_column(Integer, default=0)
    is_minor: Mapped[bool] = mapped_column(Boolean, default=False)
    guardian_name: Mapped[str | None] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Place(Base):
    __tablename__ = "places"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name_ar: Mapped[str] = mapped_column(String(160))
    name_en: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(40))  # heritage | village | spring | market | landmark | lake | port | farm
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    unesco_component: Mapped[bool] = mapped_column(Boolean, default=False)
    unesco_id: Mapped[str | None] = mapped_column(String(20))  # e.g. 1563-005
    coord_precision: Mapped[str] = mapped_column(String(20), default="approximate")  # approximate | surveyed
    description_ar: Mapped[str | None] = mapped_column(Text)


class Narrator(Base):
    """The elder who tells the story (الراوي). Never logs in."""

    __tablename__ = "narrators"
    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(120))
    birth_year: Mapped[int | None] = mapped_column(Integer)
    gender: Mapped[str | None] = mapped_column(String(10))
    hometown_place_id: Mapped[int | None] = mapped_column(ForeignKey("places.id"))
    relation_to_collector: Mapped[str | None] = mapped_column(String(60))  # جد، جدة، عم...
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    hometown: Mapped[Place | None] = relationship()
    consents: Mapped[list[Consent]] = relationship(back_populates="narrator")


class Consent(Base):
    """Informed consent from the narrator, witnessed by a family member.

    Scopes are separate so a family can allow research use but not public audio, etc.
    The narrator's spoken consent is stored as an encrypted audio file.
    """

    __tablename__ = "consents"
    id: Mapped[int] = mapped_column(primary_key=True)
    narrator_id: Mapped[int] = mapped_column(ForeignKey("narrators.id"))
    collector_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    form_version: Mapped[str] = mapped_column(String(20))
    witness_name: Mapped[str] = mapped_column(String(120))
    witness_relation: Mapped[str | None] = mapped_column(String(60))
    allow_archive: Mapped[bool] = mapped_column(Boolean, default=True)  # preserve in the heritage archive
    allow_public_text: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_public_audio: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_public_name: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_model_training: Mapped[bool] = mapped_column(Boolean, default=False)
    spoken_consent_path: Mapped[str | None] = mapped_column(String(300))
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    narrator: Mapped[Narrator] = relationship(back_populates="consents")

    @property
    def active(self) -> bool:
        return self.revoked_at is None


class Recording(Base):
    __tablename__ = "recordings"
    id: Mapped[int] = mapped_column(primary_key=True)
    narrator_id: Mapped[int] = mapped_column(ForeignKey("narrators.id"))
    collector_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    consent_id: Mapped[int] = mapped_column(ForeignKey("consents.id"))
    title: Mapped[str | None] = mapped_column(String(200))
    prompt_id: Mapped[int | None] = mapped_column(ForeignKey("prompts.id"))
    original_filename: Mapped[str | None] = mapped_column(String(200))
    audio_path: Mapped[str] = mapped_column(String(300))  # encrypted raw upload
    clean_audio_path: Mapped[str | None] = mapped_column(String(300))  # encrypted 16 kHz cleaned WAV
    duration_s: Mapped[float | None] = mapped_column(Float)
    speech_s: Mapped[float | None] = mapped_column(Float)
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    # uploaded -> processing -> transcribed | failed
    status: Mapped[str] = mapped_column(String(20), default="uploaded")
    stage: Mapped[str | None] = mapped_column(String(20))  # current pipeline stage
    stage_log: Mapped[list] = mapped_column(JSON, default=list)  # [{stage, started, seconds, info}]
    error: Mapped[str | None] = mapped_column(Text)
    asr_model: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    narrator: Mapped[Narrator] = relationship()
    consent: Mapped[Consent] = relationship()
    segments: Mapped[list[Segment]] = relationship(
        back_populates="recording", order_by="Segment.idx", cascade="all, delete-orphan"
    )
    entities: Mapped[list[Entity]] = relationship(back_populates="recording", cascade="all, delete-orphan")
    node: Mapped[Node | None] = relationship(back_populates="recording", uselist=False)


class Segment(Base):
    __tablename__ = "segments"
    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[int] = mapped_column(ForeignKey("recordings.id"))
    idx: Mapped[int] = mapped_column(Integer)
    start_s: Mapped[float] = mapped_column(Float)
    end_s: Mapped[float] = mapped_column(Float)
    text_asr: Mapped[str] = mapped_column(Text, default="")
    text_corrected: Mapped[str | None] = mapped_column(Text)
    corrected_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    avg_logprob: Mapped[float | None] = mapped_column(Float)

    recording: Mapped[Recording] = relationship(back_populates="segments")

    @property
    def text(self) -> str:
        return self.text_corrected if self.text_corrected is not None else self.text_asr


class Node(Base):
    """Cultural node (عقدة ثقافية) — the North Star unit."""

    __tablename__ = "nodes"
    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[int] = mapped_column(ForeignKey("recordings.id"), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text)
    place_id: Mapped[int | None] = mapped_column(ForeignKey("places.id"))
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    place_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    period_label: Mapped[str | None] = mapped_column(String(80))  # e.g. "خمسينيات القرن الماضي"
    year_from: Mapped[int | None] = mapped_column(Integer)
    year_to: Mapped[int | None] = mapped_column(Integer)
    themes: Mapped[list] = mapped_column(JSON, default=list)
    # draft -> in_review -> verified | rejected
    status: Mapped[str] = mapped_column(String(20), default="draft")
    approvals: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    recording: Mapped[Recording] = relationship(back_populates="node")
    place: Mapped[Place | None] = relationship()
    reviews: Mapped[list[Review]] = relationship(back_populates="node", cascade="all, delete-orphan")


class Entity(Base):
    __tablename__ = "entities"
    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[int] = mapped_column(ForeignKey("recordings.id"))
    kind: Mapped[str] = mapped_column(String(20))  # place | person | term | event | period | craft
    text: Mapped[str] = mapped_column(String(200))
    normalized: Mapped[str | None] = mapped_column(String(200))
    place_id: Mapped[int | None] = mapped_column(ForeignKey("places.id"))
    term_id: Mapped[int | None] = mapped_column(ForeignKey("lexicon_terms.id"))
    note: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20))  # gazetteer | lexicon | llm | human
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    accepted: Mapped[bool | None] = mapped_column(Boolean)  # None = not yet reviewed

    recording: Mapped[Recording] = relationship(back_populates="entities")
    place: Mapped[Place | None] = relationship()


class LexiconTerm(Base):
    """Hasawi vocabulary — grows from reviewer contributions."""

    __tablename__ = "lexicon_terms"
    __table_args__ = (UniqueConstraint("term"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    term: Mapped[str] = mapped_column(String(80))
    variants: Mapped[list] = mapped_column(JSON, default=list)
    meaning_ar: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(40))  # نخيل، بحر، بيت، حِرف...
    status: Mapped[str] = mapped_column(String(20), default="approved")  # proposed | approved
    proposed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("node_id", "reviewer_id", name="one_vote_per_reviewer"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id"))
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(10))  # approve | reject
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    node: Mapped[Node] = relationship(back_populates="reviews")


class Prompt(Base):
    """Opening questions that help the grandchild break the ice, tied to a place or theme."""

    __tablename__ = "prompts"
    id: Mapped[int] = mapped_column(primary_key=True)
    place_id: Mapped[int | None] = mapped_column(ForeignKey("places.id"))
    theme: Mapped[str] = mapped_column(String(40))
    text_ar: Mapped[str] = mapped_column(Text)


class PointsEvent(Base):
    __tablename__ = "points_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    points: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(40))
    ref: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    """Who accessed or changed sensitive data (raw audio, consent). Required for PDPL accountability."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Visitor(Base):
    """One browser that opened the platform (anonymous id kept in its localStorage), and whether it liked it."""

    __tablename__ = "visitors"
    id: Mapped[int] = mapped_column(primary_key=True)
    visitor_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    liked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    liked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
