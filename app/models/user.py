"""Accounts, credentials and password-reset tokens."""

from datetime import timedelta

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models.base import TimestampMixin, enum_column, utcnow
from app.models.enums import Role


def _configured_hash_method():
    """Allow tests to pick a cheap hash method; default to Werkzeug's choice."""
    try:
        from flask import current_app

        return current_app.config.get("PASSWORD_HASH_METHOD")
    except (RuntimeError, ImportError):  # pragma: no cover - outside an app context
        return None


class User(TimestampMixin, UserMixin, db.Model):
    """A login account. Exactly one role per account.

    Personal/educational data lives in ``Student`` and is only reachable
    through the account that owns it.
    """

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(190), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = enum_column(Role, default=Role.STUDENT, index=True)

    # Account state
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_locked = db.Column(db.Boolean, nullable=False, default=False)
    failed_login_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime, nullable=True)
    last_login_at = db.Column(db.DateTime, nullable=True)
    password_changed_at = db.Column(db.DateTime, nullable=True)

    student = db.relationship(
        "Student", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    reset_tokens = db.relationship(
        "PasswordResetToken",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="PasswordResetToken.id.desc()",
    )

    # --- password handling -------------------------------------------------
    def set_password(self, raw_password: str) -> None:
        method = _configured_hash_method()
        self.password_hash = (
            generate_password_hash(raw_password, method=method)
            if method
            else generate_password_hash(raw_password)
        )
        self.password_changed_at = utcnow()

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password or "")

    # --- lockout handling --------------------------------------------------
    def lock_state(self) -> str:
        """``active`` | ``locked`` | ``disabled`` — evaluated on the server."""
        if not self.is_active:
            return "disabled"
        if self.is_locked or (self.locked_until and self.locked_until > utcnow()):
            return "locked"
        return "active"

    def is_locked_now(self) -> bool:
        return self.lock_state() == "locked"

    def register_failed_login(self, max_attempts: int, lockout_minutes: int) -> bool:
        """Increment the failure counter. Returns True when the account locks."""
        self.failed_login_attempts = (self.failed_login_attempts or 0) + 1
        if self.failed_login_attempts >= max_attempts:
            self.is_locked = True
            self.locked_until = utcnow() + timedelta(minutes=lockout_minutes)
            return True
        return False

    def register_successful_login(self) -> None:
        self.failed_login_attempts = 0
        self.is_locked = False
        self.locked_until = None
        self.last_login_at = utcnow()

    def unlock(self) -> None:
        self.is_locked = False
        self.locked_until = None
        self.failed_login_attempts = 0

    # --- role helpers ------------------------------------------------------
    @property
    def is_student(self) -> bool:
        return self.role == Role.STUDENT

    @property
    def is_officer(self) -> bool:
        return self.role == Role.OFFICER

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN

    @property
    def display_name(self) -> str:
        if self.student:
            return self.student.full_name
        return self.email.split("@")[0].replace(".", " ").title()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<User {self.id} {self.email} ({self.role.value})>"


class PasswordResetToken(db.Model):
    """Single-use password-reset token. Only the SHA-256 digest is stored."""

    __tablename__ = "password_reset_tokens"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash = db.Column(db.String(128), nullable=False, unique=True, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    requested_ip = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="reset_tokens")

    def is_usable(self) -> bool:
        return self.used_at is None and self.expires_at > utcnow()

    def __repr__(self) -> str:  # pragma: no cover
        return f"<PasswordResetToken user_id={self.user_id} used={bool(self.used_at)}>"
