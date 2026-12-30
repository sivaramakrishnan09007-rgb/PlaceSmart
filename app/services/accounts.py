"""Account policy and authentication helpers.

Everything that decides "may this person sign in / reset their password / sign
up" runs here, on the server. The routes stay thin and the templates never
make security decisions.

Responsibilities:
  * password policy            -> :func:`validate_password_strength`
  * credential check + lockout -> :func:`authenticate`
  * student self-registration  -> :func:`register_student`
  * password-reset tokens      -> :func:`issue_password_reset` / :func:`consume_password_reset`
  * profile-completion percent -> :func:`profile_completion_percent`
"""

import hashlib
import re
import secrets
from datetime import timedelta

from app.extensions import db
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.department import Department
from app.models.enums import Role
from app.models.student import Student
from app.models.user import PasswordResetToken, User

PASSWORD_MIN_LENGTH = 8
_LETTER = re.compile(r"[A-Za-z]")
_DIGIT = re.compile(r"\d")


def validate_password_strength(password: str) -> str | None:
    """Return an error message, or ``None`` when the password is acceptable.

    Policy (mirrors the registration screen): at least 8 characters and it must
    contain both a letter and a digit.
    """
    if not password:
        return "Password is required."
    if len(password) < PASSWORD_MIN_LENGTH:
        return f"Password must be at least {PASSWORD_MIN_LENGTH} characters long."
    if not _LETTER.search(password):
        return "Password must contain at least one letter."
    if not _DIGIT.search(password):
        return "Password must contain at least one number."
    return None


def normalise_email(email: str | None) -> str:
    return (email or "").strip().lower()


def hash_reset_token(raw_token: str) -> str:
    """Only the digest is persisted, so a database leak cannot be replayed."""
    return hashlib.sha256((raw_token or "").encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------
def register_student(
    *,
    full_name: str,
    register_number: str,
    email: str,
    password: str,
    department_id: int,
    batch_year: int,
    phone: str | None = None,
    date_of_birth=None,
    request=None,
):
    """Create a Student account.

    Returns ``(user, None)`` on success or ``(None, error_message)`` when the
    email/register number is taken or the password is too weak. Uniqueness is
    re-checked here so the UI shows a friendly message instead of a 500.
    """
    email = normalise_email(email)
    register_number = (register_number or "").strip().upper()

    if User.query.filter_by(email=email).first():
        return None, "An account with that email already exists."
    if Student.query.filter_by(register_number=register_number).first():
        return None, "That register number is already registered."

    error = validate_password_strength(password)
    if error:
        return None, error

    department = db.session.get(Department, department_id)
    if department is None or not department.is_active:
        return None, "Choose a valid department."

    user = User(email=email, role=Role.STUDENT)
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    student = Student(
        user_id=user.id,
        register_number=register_number,
        full_name=(full_name or "").strip(),
        department_id=department.id,
        batch_year=batch_year,
        phone=(phone or "").strip() or None,
        date_of_birth=date_of_birth,
    )
    student.profile_completion = profile_completion_percent(student)
    db.session.add(student)

    db.session.add(
        AuditLog.record(
            action="account.register",
            entity_type="student",
            actor=user,
            entity_id=user.id,
            after={"email": email, "register_number": register_number},
            request=request,
        )
    )
    db.session.commit()
    return user, None


def register_incharge(*, email: str, password: str, request=None):
    """Create a Placement Incharge (officer) account."""
    email = normalise_email(email)
    if User.query.filter_by(email=email).first():
        return None, "An account with that email already exists."

    error = validate_password_strength(password)
    if error:
        return None, error

    user = User(email=email, role=Role.OFFICER, is_active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    db.session.add(
        AuditLog.record(
            action="officer.registered",
            entity_type="user",
            actor=user,
            entity_id=user.id,
            after={"email": email, "role": Role.OFFICER.value},
            request=request,
        )
    )
    db.session.commit()
    return user, None


def profile_completion_percent(student: Student) -> int:
    """Share of the *currently collectable* profile fields that are filled in.

    The checklist spans personal details (phase 2) and academics (phase 3); later
    phases extend it further (resume, certificates, activities). The value is
    always derived on the server so the student cannot fake it.
    """
    academic = student.academic_profile
    checks = [
        bool(student.full_name),
        bool(student.register_number),
        bool(student.department_id),
        bool(student.batch_year),
        bool(student.phone),
        bool(student.date_of_birth),
        bool(academic is not None and academic.cgpa is not None),
        bool(academic is not None and academic.tenth_percentage is not None),
        bool(academic is not None and academic.twelfth_percentage is not None),
        bool(student.semester_marks),
    ]
    return round(100 * sum(checks) / len(checks))


# ---------------------------------------------------------------------------
# Sign-in
# ---------------------------------------------------------------------------
def authenticate(email: str, password: str, *, max_attempts: int, lockout_minutes: int, request=None):
    """Verify credentials, applying the lockout policy.

    Returns ``(user, None)`` on success, else ``(None, message)``. Every
    outcome touches the audit log, and the failure counter is persisted so the
    lockout survives restarts.
    """
    user = User.query.filter_by(email=normalise_email(email)).first()
    if user is None:
        return None, "Invalid email or password."

    # Release a lockout whose window has elapsed.
    if user.is_locked and user.locked_until and user.locked_until <= utcnow():
        user.unlock()

    if not user.is_active:
        return None, "This account has been deactivated. Contact the placement office."
    if user.is_locked_now():
        return None, "This account is locked. Try again later or reset your password."

    if not user.check_password(password):
        just_locked = user.register_failed_login(max_attempts, lockout_minutes)
        if just_locked:
            db.session.add(
                AuditLog.record(
                    action="account.locked",
                    entity_type="user",
                    actor=user,
                    entity_id=user.id,
                    reason=f"{max_attempts} failed sign-in attempts",
                    request=request,
                )
            )
            db.session.commit()
            return None, (
                f"Too many failed attempts. The account is locked for {lockout_minutes} minutes."
            )
        db.session.commit()
        remaining = max_attempts - user.failed_login_attempts
        return None, f"Invalid email or password. {remaining} attempt(s) left before lockout."

    user.register_successful_login()
    db.session.add(
        AuditLog.record(
            action="auth.login",
            entity_type="user",
            actor=user,
            entity_id=user.id,
            request=request,
        )
    )
    db.session.commit()
    return user, None


# ---------------------------------------------------------------------------
# Password reset
# ---------------------------------------------------------------------------
def issue_password_reset(user: User, *, ttl_minutes: int, request=None) -> str:
    """Create a single-use reset token and return the *raw* value.

    Any previous unused token for the same user is invalidated so only the
    newest link works.
    """
    now = utcnow()
    for old in user.reset_tokens:
        if old.used_at is None:
            old.used_at = now

    raw_token = secrets.token_urlsafe(32)
    token = PasswordResetToken(
        user_id=user.id,
        token_hash=hash_reset_token(raw_token),
        expires_at=now + timedelta(minutes=ttl_minutes),
        requested_ip=(request.remote_addr if request is not None else None),
    )
    db.session.add(token)
    db.session.add(
        AuditLog.record(
            action="password.reset_requested",
            entity_type="user",
            actor=user,
            entity_id=user.id,
            request=request,
        )
    )
    db.session.commit()
    return raw_token


def consume_password_reset(raw_token: str, new_password: str, *, request=None):
    """Redeem a reset token. Returns ``(user, None)`` or ``(None, message)``."""
    token = PasswordResetToken.query.filter_by(token_hash=hash_reset_token(raw_token or "")).first()
    if token is None or not token.is_usable():
        return None, "This reset link is invalid or has expired. Request a new one."

    error = validate_password_strength(new_password)
    if error:
        return None, error

    user = token.user
    user.set_password(new_password)
    user.unlock()
    token.used_at = utcnow()
    db.session.add(
        AuditLog.record(
            action="password.reset",
            entity_type="user",
            actor=user,
            entity_id=user.id,
            request=request,
        )
    )
    db.session.commit()
    return user, None
