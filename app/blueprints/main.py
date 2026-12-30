"""Public zone: landing page, role redirect and the health probe."""

from flask import Blueprint, current_app, jsonify, redirect, render_template, url_for
from flask_login import current_user
from sqlalchemy import text

from app.security import role_home_endpoint

main_bp = Blueprint("main", __name__)


@main_bp.get("/")
def landing():
    """Front page: send authenticated users to their home, others to login."""
    if current_user.is_authenticated:
        return redirect(url_for(role_home_endpoint(current_user.role)))
    return redirect(url_for("auth.login"))


@main_bp.get("/overview")
def overview():
    """Program overview + role-based sign-in entry."""
    if current_user.is_authenticated:
        return redirect(url_for(role_home_endpoint(current_user.role)))

    from app.models.department import Department
    from app.models.drive import CompanyDrive
    from app.models.enums import DriveStatus
    from app.models.student import Student

    stats = {
        "departments": Department.query.filter_by(is_active=True).count(),
        "students": Student.query.count(),
        "open_drives": CompanyDrive.query.filter_by(status=DriveStatus.OPEN).count(),
    }
    return render_template("public/landing.html", stats=stats)


@main_bp.get("/dashboard")
def dashboard():
    """Single entry point that forwards each role to its own home."""
    if not current_user.is_authenticated:
        return redirect(url_for("auth.login"))
    return redirect(url_for(role_home_endpoint(current_user.role)))


@main_bp.get("/healthz")
def healthz():
    """Liveness + database connectivity probe (used by deployment and tests)."""
    database_ok = True
    try:
        from app.extensions import db

        db.session.execute(text("SELECT 1"))
    except Exception:  # pragma: no cover - only on a broken database
        database_ok = False

    payload = {
        "status": "ok" if database_ok else "degraded",
        "database": "ok" if database_ok else "unreachable",
        "config": current_app.config.get("CONFIG_NAME"),
    }
    return jsonify(payload), (200 if database_ok else 503)
