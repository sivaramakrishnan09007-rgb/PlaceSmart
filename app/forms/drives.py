"""WTForms for company drives and shortlisting decisions."""

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    DateTimeLocalField,
    DecimalField,
    IntegerField,
    SelectField,
    SelectMultipleField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Length, NumberRange, Optional

from app.models.enums import DriveStatus


class DriveForm(FlaskForm):
    company_name = StringField(
        "Company Name", validators=[DataRequired(), Length(max=150)]
    )
    role_title = StringField(
        "Role Title", validators=[DataRequired(), Length(max=150)]
    )
    job_location = StringField(
        "Location", validators=[Optional(), Length(max=150)]
    )
    package_lpa = DecimalField(
        "Package (LPA)",
        places=2,
        validators=[Optional(), NumberRange(min=0, max=200)],
    )
    drive_date = DateField("Drive Date", format="%Y-%m-%d", validators=[Optional()])
    application_deadline = DateTimeLocalField(
        "Application Deadline",
        format="%Y-%m-%dT%H:%M",
        validators=[Optional()],
    )
    status = SelectField(
        "Drive Status",
        choices=[
            (DriveStatus.DRAFT.value, "Draft"),
            (DriveStatus.OPEN.value, "Open"),
            (DriveStatus.CLOSED.value, "Closed"),
        ],
        default=DriveStatus.OPEN.value,
    )
    description = TextAreaField(
        "Role Description", validators=[Optional(), Length(max=4000)]
    )

    min_cgpa = DecimalField(
        "Minimum CGPA",
        places=2,
        validators=[Optional(), NumberRange(min=0, max=10)],
    )
    max_active_arrears = IntegerField(
        "Max Active Arrears", validators=[Optional(), NumberRange(min=0, max=50)]
    )
    max_cleared_arrears = IntegerField(
        "Max Cleared Arrears", validators=[Optional(), NumberRange(min=0, max=50)]
    )
    min_tenth_percentage = DecimalField(
        "Minimum 10th %",
        places=2,
        validators=[Optional(), NumberRange(min=0, max=100)],
    )
    min_twelfth_percentage = DecimalField(
        "Minimum 12th %",
        places=2,
        validators=[Optional(), NumberRange(min=0, max=100)],
    )
    min_skill_match_percentage = DecimalField(
        "Minimum Skill Match %",
        places=2,
        validators=[Optional(), NumberRange(min=0, max=100)],
    )
    allowed_department_ids = SelectMultipleField(
        "Eligible Departments (leave empty for all)",
        coerce=int,
        validators=[Optional()],
    )
    required_skill_ids = SelectMultipleField(
        "Required Skills",
        coerce=int,
        validators=[Optional()],
    )
    require_verified_academics = BooleanField(
        "Require verified academic profile", default=True
    )
    submit = SubmitField("Save Drive")


class ShortlistDecisionForm(FlaskForm):
    decision = SelectField(
        "Decision",
        choices=[
            ("shortlisted", "Shortlist"),
            ("selected", "Select"),
            ("rejected", "Reject"),
            ("applied", "Reset to Applied"),
        ],
        validators=[DataRequired()],
    )
    remark = StringField("Remark", validators=[Optional(), Length(max=500)])
    override_reason = TextAreaField(
        "Override Reason (required for ineligible candidates)",
        validators=[Optional(), Length(max=1000)],
    )
    submit = SubmitField("Update Decision")
