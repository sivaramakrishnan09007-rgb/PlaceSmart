"""Super Admin zone.

The dashboard shows live platform counts and the active scoring-weight version;
``/admin/weights`` publishes new weight versions and forces a full rescore. The
audit log, departments and officer accounts attach to this blueprint in later
phases.
"""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.forms.admin import DepartmentForm, OfficerAccountForm
from app.forms.scoring import ScoreWeightForm
from app.models.audit import AuditLog
from app.models.department import Department
from app.models.enums import Role
from app.models.scoring import ScoreWeightVersion
from app.models.student import Student
from app.models.user import User
from app.security import admin_required
from app.services import accounts, scoring

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.get("/dashboard")
@admin_required
def dashboard():
    active_weights = ScoreWeightVersion.active()

    kpis = {
        "students": Student.query.count(),
        "officers": User.query.filter_by(role=Role.OFFICER).count(),
        "admins": User.query.filter_by(role=Role.ADMIN).count(),
        "departments": Department.query.count(),
        "audit_entries": AuditLog.query.count(),
    }

    recent_audit = (
        AuditLog.query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(8).all()
    )

    return render_template(
        "admin/dashboard.html",
        kpis=kpis,
        active_weights=active_weights,
        recent_audit=recent_audit,
    )


# ---------------------------------------------------------------------------
# Score weights
# ---------------------------------------------------------------------------
@admin_bp.route("/weights", methods=["GET", "POST"])
@admin_required
def weights():
    """View and publish the composite placement-score weights."""
    active = ScoreWeightVersion.active()
    form = ScoreWeightForm()

    if request.method == "GET" and active is not None:
        # Pre-fill with the live formula so the admin edits, not retypes.
        form.academic_weight.data = active.academic_weight
        form.test_weight.data = active.test_weight
        form.resume_weight.data = active.resume_weight
        form.certificate_weight.data = active.certificate_weight
        form.activity_weight.data = active.activity_weight
        form.skill_match_weight.data = active.skill_match_weight

    if form.validate_on_submit():
        version, error = scoring.publish_version(
            form.data, actor=current_user, request=request
        )
        if error:
            flash(error, "danger")
        else:
            flash(
                f"Weight version {version.version_label} published — every student "
                "score has been recalculated.",
                "success",
            )
            return redirect(url_for("admin.weights"))

    history = ScoreWeightVersion.query.order_by(ScoreWeightVersion.version_no.desc()).all()
    return render_template(
        "admin/weights.html",
        form=form,
        active=active,
        history=history,
    )


@admin_bp.post("/scores/recalculate")
@admin_required
def recalculate_scores():
    """Refresh every stored snapshot under the active weight version."""
    count = scoring.recalculate(actor=current_user, request=request)
    flash(f"Recalculated {count} student score(s) under the active weights.", "success")
    return redirect(url_for("admin.weights"))


# ---------------------------------------------------------------------------
# Departments
# ---------------------------------------------------------------------------
@admin_bp.route("/departments", methods=["GET", "POST"])
@admin_required
def departments():
    edit_id = request.args.get("edit", type=int) or request.form.get("dept_id", type=int)
    editing = db.session.get(Department, edit_id) if edit_id else None
    if edit_id and editing is None:
        abort(404)

    form = DepartmentForm()
    if request.method == "GET" and editing is not None:
        form.code.data = editing.code
        form.name.data = editing.name
        form.degree_program.data = editing.degree_program
        form.batch_year.data = editing.batch_year
        form.intake_capacity.data = editing.intake_capacity
        form.is_active.data = editing.is_active

    if form.validate_on_submit():
        code = form.code.data.strip().upper()
        conflict = Department.query.filter(
            Department.code == code,
            Department.id != (editing.id if editing else 0),
        ).first()
        if conflict is not None:
            flash(f"Department code '{code}' already exists.", "danger")
        else:
            is_new = editing is None
            dept = editing or Department()
            before = None if is_new else {"code": dept.code, "name": dept.name, "is_active": dept.is_active}
            dept.code = code
            dept.name = form.name.data.strip()
            dept.degree_program = form.degree_program.data.strip()
            dept.batch_year = form.batch_year.data
            dept.intake_capacity = form.intake_capacity.data
            dept.is_active = bool(form.is_active.data)
            if is_new:
                db.session.add(dept)
            db.session.flush()
            db.session.add(
                AuditLog.record(
                    action="department.created" if is_new else "department.updated",
                    entity_type="department",
                    actor=current_user,
                    entity_id=dept.id,
                    before=before,
                    after={"code": dept.code, "name": dept.name, "is_active": dept.is_active},
                    request=request,
                )
            )
            db.session.commit()
            flash(f"Department {dept.code} {'created' if is_new else 'updated'}.", "success")
            return redirect(url_for("admin.departments"))

    all_depts = Department.query.order_by(Department.code.asc()).all()
    return render_template(
        "admin/departments.html",
        departments=all_depts,
        form=form,
        editing=editing,
    )


@admin_bp.post("/departments/<int:dept_id>/toggle")
@admin_required
def toggle_department(dept_id):
    dept = db.session.get(Department, dept_id)
    if dept is None:
        abort(404)
    before = dept.is_active
    dept.is_active = not dept.is_active
    db.session.add(
        AuditLog.record(
            action="department.toggled",
            entity_type="department",
            actor=current_user,
            entity_id=dept.id,
            before={"is_active": before},
            after={"is_active": dept.is_active},
            request=request,
        )
    )
    db.session.commit()
    flash(
        f"Department {dept.code} {'activated' if dept.is_active else 'deactivated'}.",
        "success",
    )
    return redirect(url_for("admin.departments"))


# ---------------------------------------------------------------------------
# Placement Incharge (Officer) Accounts
# ---------------------------------------------------------------------------
@admin_bp.route("/officers", methods=["GET", "POST"])
@admin_required
def officers():
    form = OfficerAccountForm()
    if form.validate_on_submit():
        email = accounts.normalise_email(form.email.data)
        pw_error = accounts.validate_password_strength(form.password.data)
        if pw_error:
            flash(pw_error, "danger")
        elif User.query.filter_by(email=email).first() is not None:
            flash(f"An account with email '{email}' already exists.", "danger")
        else:
            user = User(
                email=email,
                role=Role.OFFICER,
                is_active=bool(form.is_active.data),
            )
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.flush()
            db.session.add(
                AuditLog.record(
                    action="officer.created",
                    entity_type="user",
                    actor=current_user,
                    entity_id=user.id,
                    after={"email": user.email, "role": user.role.value, "is_active": user.is_active},
                    request=request,
                )
            )
            db.session.commit()
            flash(f"Placement Incharge account {user.email} provisioned.", "success")
            return redirect(url_for("admin.officers"))

    officer_users = (
        User.query.filter_by(role=Role.OFFICER).order_by(User.email.asc()).all()
    )
    return render_template("admin/officers.html", officers=officer_users, form=form)


@admin_bp.post("/officers/<int:user_id>/toggle")
@admin_required
def toggle_officer(user_id):
    user = db.session.get(User, user_id)
    if user is None or user.role != Role.OFFICER:
        abort(404)
    before = user.is_active
    user.is_active = not user.is_active
    db.session.add(
        AuditLog.record(
            action="officer.toggled",
            entity_type="user",
            actor=current_user,
            entity_id=user.id,
            before={"is_active": before},
            after={"is_active": user.is_active},
            request=request,
        )
    )
    db.session.commit()
    flash(
        f"Officer {user.email} {'activated' if user.is_active else 'deactivated'}.",
        "success",
    )
    return redirect(url_for("admin.officers"))


@admin_bp.post("/officers/<int:user_id>/unlock")
@admin_required
def unlock_officer(user_id):
    user = db.session.get(User, user_id)
    if user is None or user.role != Role.OFFICER:
        abort(404)
    user.unlock()
    db.session.add(
        AuditLog.record(
            action="officer.unlocked",
            entity_type="user",
            actor=current_user,
            entity_id=user.id,
            after={"email": user.email, "is_locked": False},
            request=request,
        )
    )
    db.session.commit()
    flash(f"Officer {user.email} unlocked.", "success")
    return redirect(url_for("admin.officers"))


# ---------------------------------------------------------------------------
# Immutable Audit Log
# ---------------------------------------------------------------------------
@admin_bp.get("/audit-log")
@admin_required
def audit_log():
    action_filter = (request.args.get("action") or "").strip()
    entity_filter = (request.args.get("entity") or "").strip()
    actor_filter = (request.args.get("actor") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))
    per_page = 25

    query = AuditLog.query
    if action_filter:
        query = query.filter(AuditLog.action.ilike(f"%{action_filter}%"))
    if entity_filter:
        query = query.filter(AuditLog.entity_type == entity_filter)
    if actor_filter:
        query = query.filter(AuditLog.actor_email.ilike(f"%{actor_filter}%"))

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, total_pages)
    entries = (
        query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )
    entity_types = [
        row[0]
        for row in db.session.query(AuditLog.entity_type).distinct().order_by(AuditLog.entity_type).all()
    ]

    return render_template(
        "admin/audit_log.html",
        entries=entries,
        entity_types=entity_types,
        action_filter=action_filter,
        entity_filter=entity_filter,
        actor_filter=actor_filter,
        page=page,
        total_pages=total_pages,
        total=total,
    )
