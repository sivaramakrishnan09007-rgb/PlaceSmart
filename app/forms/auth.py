"""Authentication forms: sign-in, self-registration and password reset.

Validation lives here (shape/format) and in ``app.services.accounts`` (policy,
uniqueness). CSRF is provided by Flask-WTF for every form.
"""

from datetime import date

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
)
from wtforms.validators import (
    DataRequired,
    Email,
    EqualTo,
    Length,
    Optional,
    Regexp,
    ValidationError,
)

from app.services.accounts import validate_password_strength


class PasswordStrengthMixin:
    """Re-uses the server-side password policy inside form validation."""

    def _check_password(self, field):
        error = validate_password_strength(field.data)
        if error:
            raise ValidationError(error)


class LoginForm(FlaskForm):
    email = StringField(
        "Student Email",
        validators=[DataRequired(message="Enter your email."), Email("Enter a valid email address.")],
        render_kw={"placeholder": "e.g. aarav.k@place-smart.edu"},
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Enter your password.")],
        render_kw={"placeholder": "Enter your password"},
    )
    remember = BooleanField("Keep me signed in")
    submit = SubmitField("Sign in")


class InchargeLoginForm(FlaskForm):
    email = StringField(
        "Incharge Email",
        validators=[DataRequired(message="Enter your institutional email."), Email("Enter a valid email address.")],
        render_kw={"placeholder": "e.g. incharge.cse@place-smart.edu"},
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Enter your password.")],
        render_kw={"placeholder": "Enter your password"},
    )
    remember = BooleanField("Keep me signed in")
    submit = SubmitField("Sign in as Placement Incharge")


class RegistrationForm(FlaskForm, PasswordStrengthMixin):
    full_name = StringField(
        "Full name",
        validators=[
            DataRequired(message="Enter your full name."),
            Length(min=3, max=150, message="Name must be 3–150 characters."),
        ],
    )
    register_number = StringField(
        "Register number",
        validators=[
            DataRequired(message="Enter your register number."),
            Regexp(r"^[A-Za-z0-9/\-]{4,30}$", message="Register number contains invalid characters."),
        ],
    )
    email = StringField(
        "Student email",
        validators=[DataRequired(message="Enter your email."), Email("Enter a valid email address.")],
    )
    phone = StringField(
        "Mobile number",
        validators=[
            DataRequired(message="Enter your mobile number."),
            Regexp(r"^[0-9+\-\s]{8,20}$", message="Enter a valid mobile number."),
        ],
    )
    department = SelectField(
        "Department",
        coerce=int,
        validators=[DataRequired(message="Choose your department.")],
        choices=[],  # populated per-request from the database
    )
    batch_year = SelectField(
        "Batch",
        coerce=int,
        validators=[DataRequired(message="Choose your batch.")],
        choices=[],  # populated per-request
    )
    date_of_birth = DateField(
        "Date of birth",
        validators=[Optional()],
        format="%Y-%m-%d",
    )
    password = PasswordField("Password", validators=[DataRequired(message="Choose a password.")])
    confirm_password = PasswordField(
        "Confirm password",
        validators=[
            DataRequired(message="Re-enter your password."),
            EqualTo("password", message="Passwords do not match."),
        ],
    )
    submit = SubmitField("Create account")

    def validate_password(self, field):
        self._check_password(field)

    def validate_date_of_birth(self, field):
        if field.data is None:
            return
        today = date.today()
        if field.data > today:
            raise ValidationError("Date of birth cannot be in the future.")
        if field.data.year < 1950 or (today.year - field.data.year) < 15:
            raise ValidationError("Enter a valid date of birth.")


class InchargeRegistrationForm(FlaskForm, PasswordStrengthMixin):
    email = StringField(
        "Incharge Email",
        validators=[DataRequired(message="Enter your institutional email."), Email("Enter a valid email address.")],
        render_kw={"placeholder": "e.g. incharge.it@place-smart.edu"},
    )
    password = PasswordField("Password", validators=[DataRequired(message="Choose a password.")])
    confirm_password = PasswordField(
        "Confirm password",
        validators=[
            DataRequired(message="Re-enter your password."),
            EqualTo("password", message="Passwords do not match."),
        ],
    )
    submit = SubmitField("Create Incharge account")

    def validate_password(self, field):
        self._check_password(field)


class ForgotPasswordForm(FlaskForm):
    email = StringField(
        "Email",
        validators=[DataRequired(message="Enter your email."), Email("Enter a valid email address.")],
    )
    submit = SubmitField("Send reset link")


class ResetPasswordForm(FlaskForm, PasswordStrengthMixin):
    password = PasswordField("New password", validators=[DataRequired(message="Choose a new password.")])
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[
            DataRequired(message="Re-enter the new password."),
            EqualTo("password", message="Passwords do not match."),
        ],
    )
    submit = SubmitField("Update password")

    def validate_password(self, field):
        self._check_password(field)
