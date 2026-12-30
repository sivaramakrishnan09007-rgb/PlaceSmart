"""Role and record-ownership enforcement.

Every protected view runs through one of these helpers. The check happens on
the server for each request; the browser never decides who may see what.

Usage::

    @student_bp.get("/dashboard")
    @student_required
    def dashboard():
        student = current_student()          # owner record or 403
        ...

    @officer_bp.get("/students/<int:student_id>")
    @officer_required
    def student_detail(student_id):
        student = db.session.get(Student, student_id) or abort(404)
"""

from functools import wraps
from urllib.parse import urljoin, urlparse

from flask import abort, request
from flask_login import current_user

from app.extensions import login_manager
from app.models.enums import Role


def roles_required(*roles: Role):
    """Allow only the given roles. Anonymous users are sent to the login page."""
    allowed = set(roles)

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if current_user.role not in allowed:
                abort(403)
            return view(*args, **kwargs)

        return wrapper

    return decorator


student_required = roles_required(Role.STUDENT)
officer_required = roles_required(Role.OFFICER)
admin_required = roles_required(Role.ADMIN)


def current_student():
    """The :class:`Student` owned by the signed-in user (403 if there is none)."""
    if not current_user.is_authenticated or current_user.role != Role.STUDENT:
        abort(403)
    student = current_user.student
    if student is None:
        abort(403)
    return student


def owned_by_student(record, student):
    """Assert ``record`` belongs to ``student``; 404 otherwise.

    Returned so callers can chain: ``doc = owned_by_student(doc, student)``.
    """
    if record is None or getattr(record, "student_id", None) != student.id:
        abort(404)
    return record


def role_home_endpoint(role: Role | None) -> str:
    """Landing endpoint used after sign-in and for ``/dashboard`` redirects."""
    if role == Role.STUDENT:
        return "student.dashboard"
    if role == Role.OFFICER:
        return "officer.dashboard"
    if role == Role.ADMIN:
        return "admin.dashboard"
    return "main.landing"


def is_safe_next_url(target: str | None) -> bool:
    """True when ``target`` is a path on this same host (no open redirects)."""
    if not target:
        return False
    reference = urlparse(request.host_url)
    candidate = urlparse(urljoin(request.host_url, target))
    return candidate.scheme in {"http", "https"} and reference.netloc == candidate.netloc
