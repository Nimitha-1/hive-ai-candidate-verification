from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import String, ForeignKey, DateTime, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


def generate_id():
    return str(uuid4())


def utc_now():
    return datetime.now(timezone.utc)


class Candidate(Base):

    __tablename__ = "candidates"

    candidate_id: Mapped[str] = mapped_column(
        String(100), primary_key=True
    )

    name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(String(1000))

    version: Mapped[int] = mapped_column(
        Integer, default=1
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now
    )

    __mapper_args__ = {
        "version_id_col": version
    }


class InterviewSession(Base):

    __tablename__ = "interview_sessions"

    session_id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    candidate_id: Mapped[str] = mapped_column(
        ForeignKey("candidates.candidate_id"),
        index=True
    )

    status: Mapped[str] = mapped_column(
        String(50),
        default="VERIFYING"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now
    )


class Correction(Base):

    __tablename__ = "corrections"

    correction_id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    session_id: Mapped[str] = mapped_column(
        ForeignKey("interview_sessions.session_id"),
        index=True
    )

    field_name: Mapped[str] = mapped_column(String(50))

    proposed_value: Mapped[str] = mapped_column(String(1000))

    candidate_version: Mapped[int] = mapped_column(Integer)

    status: Mapped[str] = mapped_column(
        String(30),
        default="PENDING"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now
    )


class AuditLog(Base):

    __tablename__ = "audit_logs"

    audit_id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    candidate_id: Mapped[str] = mapped_column(
        ForeignKey("candidates.candidate_id"),
        index=True
    )

    correction_id: Mapped[str] = mapped_column(
        ForeignKey("corrections.correction_id"),
        unique=True
    )

    field_name: Mapped[str] = mapped_column(String(50))

    action: Mapped[str] = mapped_column(
        String(50),
        default="CANDIDATE_CONFIRMED"
    )

    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now
    )