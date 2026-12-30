"""Shared model helpers: UTC timestamps, helper column factories."""

from datetime import datetime, timezone

from sqlalchemy import Enum as SAEnum

from app.extensions import db


def utcnow() -> datetime:
    """Naive UTC timestamp (MySQL DATETIME columns are timezone-naive)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def enum_column(enum_cls, *, default=None, nullable=False, length=32, index=False):
    """Portable enum column.

    ``native_enum=False`` stores a VARCHAR + CHECK constraint, which behaves
    identically on MySQL 8 and SQLite (used by the test suite). Values are the
    short lowercase enum *values*, not the Python member names.
    """
    return db.Column(
        SAEnum(
            enum_cls,
            values_callable=lambda cls: [member.value for member in cls],
            native_enum=False,
            length=max(length, max(len(m.value) for m in enum_cls)),
            validate_strings=True,
        ),
        nullable=nullable,
        default=default,
        index=index,
    )


class TimestampMixin:
    """Adds ``created_at`` / ``updated_at`` to a model."""

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
