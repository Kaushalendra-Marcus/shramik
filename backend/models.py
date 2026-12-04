"""SQLAlchemy models for workers, documents, applications and conversations."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def utcnow() -> datetime:
    """Naive UTC timestamp, stored consistently across SQLite and Postgres."""

    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id() -> str:
    return uuid.uuid4().hex


class Worker(Base):
    __tablename__ = "workers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    phone: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    language: Mapped[str] = mapped_column(String(8), default="hi")
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(20), nullable=True)

    up_resident: Mapped[bool | None] = mapped_column(nullable=True)
    is_construction_worker: Mapped[bool | None] = mapped_column(nullable=True)
    registered_worker: Mapped[bool | None] = mapped_column(nullable=True)
    registration_active: Mapped[bool | None] = mapped_column(nullable=True)
    membership_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    labour_card_no: Mapped[str | None] = mapped_column(String(80), nullable=True)
    days_worked_12m: Mapped[int | None] = mapped_column(Integer, nullable=True)

    children: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    facts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    memory_summary: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(30), default="web")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    last_active_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    documents: Mapped[list["Document"]] = relationship(
        back_populates="worker", cascade="all, delete-orphan", order_by="Document.doc_type"
    )
    applications: Mapped[list["Application"]] = relationship(
        back_populates="worker", cascade="all, delete-orphan", order_by="Application.created_at"
    )
    messages: Mapped[list["Message"]] = relationship(
        back_populates="worker", cascade="all, delete-orphan", order_by="Message.created_at"
    )
    notes: Mapped[list["CaseNote"]] = relationship(
        back_populates="worker", cascade="all, delete-orphan", order_by="CaseNote.created_at"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Worker {self.name or self.phone}>"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("worker_id", "doc_type", name="uq_worker_document"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    worker_id: Mapped[str] = mapped_column(ForeignKey("workers.id", ondelete="CASCADE"), index=True)
    doc_type: Mapped[str] = mapped_column(String(80), index=True)
    status: Mapped[str] = mapped_column(String(30), default="missing")
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    worker: Mapped[Worker] = relationship(back_populates="documents")


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("worker_id", "scheme_id", name="uq_worker_scheme_app"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    worker_id: Mapped[str] = mapped_column(ForeignKey("workers.id", ondelete="CASCADE"), index=True)
    scheme_id: Mapped[str] = mapped_column(String(80), index=True)
    status: Mapped[str] = mapped_column(String(40), default="documents_pending")
    current_step: Mapped[int] = mapped_column(Integer, default=0)
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    last_action_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    worker: Mapped[Worker] = relationship(back_populates="applications")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    worker_id: Mapped[str] = mapped_column(ForeignKey("workers.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    blocks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    channel: Mapped[str] = mapped_column(String(20), default="web")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    worker: Mapped[Worker] = relationship(back_populates="messages")


class CaseNote(Base):
    __tablename__ = "case_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    worker_id: Mapped[str] = mapped_column(ForeignKey("workers.id", ondelete="CASCADE"), index=True)
    author: Mapped[str] = mapped_column(String(120), default="Staff")
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    worker: Mapped[Worker] = relationship(back_populates="notes")
