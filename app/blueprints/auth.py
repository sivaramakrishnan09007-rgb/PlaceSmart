"""Authentication: sign-in, sign-out, self-registration, password reset.

Routes are intentionally thin — all credential decisions are delegated to
``app.services.accounts`` so the same rules apply to the web UI, the CLI and
the tests.
"""

from datetime import date

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from app.forms.auth import (
    ForgotPasswordForm,
    InchargeLoginForm,
    InchargeRegistrationForm,
    LoginForm,
    RegistrationForm,
    ResetPasswordForm,
)
from app.models.department import Department
from app.models.enums import Role
from app.models.user import User
from app.security import is_safe_next_url, role_home_endpoint
from app.services import accounts, notifications

auth_bp = Blueprint("auth", __name__)


def _batch_choices() -> list[tuple[int, str]]:
    """Graduation-year options: the current year through +5."""
    first = date.today().year
    return [(year, str(year)) for year in range(first, first + 6)]


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for(role_home_endpoint(current_user.role)))

    form = LoginForm()
    if form.validate_on_submit():
        user, error = accounts.authenticate(
            form.email.data,
            form.password.data,
            max_attempts=current_app.config["LOGIN_MAX_ATTEMPTS"],
            lockout_minutes=current_app.config["LOGIN_LOCKOUT_MINUTES"],
            request=request,
        )
        if error:
            flash(error, "danger")
        else:
            login_user(user, remember=form.remember.data)
            flash(f"Welcome back, {user.display_name}.", "success")
            target = request.args.get("next")
            if is_safe_next_url(target):
                return redirect(target)
            return redirect(url_for(role_home_endpoint(user.role)))

    return render_template("auth/login.html", form=form)


@auth_bp.route("/login/incharge", methods=["GET", "POST"])
def login_incharge():
    if current_user.is_authenticated:
        return redirect(url_for(role_home_endpoint(current_user.role)))

    form = InchargeLoginForm()
    if form.validate_on_submit():
        user, error = accounts.authenticate(
            form.email.data,
            form.password.data,
            max_attempts=current_app.config["LOGIN_MAX_ATTEMPTS"],
            lockout_minutes=current_app.config["LOGIN_LOCKOUT_MINUTES"],
            request=request,
        )
        if error:
            flash(error, "danger")
        elif user.role == Role.STUDENT:
            flash("Students should sign in on the Student Login page.", "warning")
            return redirect(url_for("auth.login"))
        else:
            login_user(user, remember=form.remember.data)
            flash(f"Welcome back, {user.display_name}.", "success")
            target = request.args.get("next")
            if is_safe_next_url(target):
                return redirect(target)
            return redirect(url_for(role_home_endpoint(user.role)))

    return render_template("auth/login_incharge.html", form=form)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for(role_home_endpoint(current_user.role)))

    form = RegistrationForm()
    form.department.choices = [
        (d.id, d.label) for d in Department.query.filter_by(is_active=True).order_by(Department.name)
    ]
    form.batch_year.choices = _batch_choices()

    if form.validate_on_submit():
        user, error = accounts.register_student(
            full_name=form.full_name.data,
            register_number=form.register_number.data,
            email=form.email.data,
            password=form.password.data,
            department_id=form.department.data,
            batch_year=form.batch_year.data,
            phone=form.phone.data,
            date_of_birth=form.date_of_birth.data,
            request=request,
        )
        if error:
            flash(error, "danger")
        else:
            login_user(user)
            flash("Registration complete. Your account is ready.", "success")
            return redirect(url_for(role_home_endpoint(Role.STUDENT)))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/register/incharge", methods=["GET", "POST"])
def register_incharge():
    if current_user.is_authenticated:
        return redirect(url_for(role_home_endpoint(current_user.role)))

    form = InchargeRegistrationForm()
    if form.validate_on_submit():
        user, error = accounts.register_incharge(
            email=form.email.data,
            password=form.password.data,
            request=request,
        )
        if error:
            flash(error, "danger")
        else:
            login_user(user)
            flash("Placement Incharge account created.", "success")
            return redirect(url_for(role_home_endpoint(Role.OFFICER)))

    return render_template("auth/register_incharge.html", form=form)


@auth_bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    form = ForgotPasswordForm()
    reset_link = None
    if form.validate_on_submit():
        user = User.query.filter_by(email=accounts.normalise_email(form.email.data)).first()
        # A generic response avoids revealing which emails exist.
        flash("If that email is registered, a reset link has been sent.", "info")
        if user is not None and user.is_active:
            raw_token = accounts.issue_password_reset(
                user,
                ttl_minutes=current_app.config["PASSWORD_RESET_TOKEN_TTL_MINUTES"],
                request=request,
            )
            reset_link = notifications.send_password_reset(user.email, raw_token)
        return render_template("auth/forgot_password.html", form=form, reset_link=reset_link)
    return render_template("auth/forgot_password.html", form=form, reset_link=None)


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    if current_user.is_authenticated:
        return redirect(url_for(role_home_endpoint(current_user.role)))

    form = ResetPasswordForm()
    if form.validate_on_submit():
        user, error = accounts.consume_password_reset(
            token, form.password.data, request=request
        )
        if error:
            flash(error, "danger")
        else:
            flash("Your password has been updated. Please sign in.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html", form=form, token=token)
