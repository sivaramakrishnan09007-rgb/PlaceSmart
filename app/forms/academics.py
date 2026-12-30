"""Forms for the student's Profile & Academics screen."""

from flask_wtf import FlaskForm
from wtforms import DateField, DecimalField, IntegerField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, NumberRange, Optional, Regexp, URL

from app.models.academic import SEMESTER_COUNT


class ProfileForm(FlaskForm):
    """Personal details + schooling percentages + current CGPA/arrears."""

    full_name = StringField(
        "Full name",
        validators=[
            DataRequired(message="Enter your full name."),
            Length(min=3, max=150, message="Name must be 3–150 characters."),
        ],
    )
    phone = StringField(
        "Mobile number",
        validators=[
            Optional(),
            Regexp(r"^[0-9+\-\s]{8,20}$", message="Enter a valid mobile number."),
        ],
    )
    date_of_birth = DateField(
        "Date of birth",
        validators=[Optional()],
        format="%Y-%m-%d",
    )
    linkedin_url = StringField(
        "LinkedIn ID / URL (optional)",
        validators=[
            Optional(),
            Length(max=255, message="That value is too long."),
        ],
    )

    tenth_percentage = DecimalField(
        "10th percentage",
        places=2,
        validators=[Optional(), NumberRange(min=0, max=100, message="Enter a value between 0 and 100.")],
    )
    twelfth_percentage = DecimalField(
        "12th / Diploma percentage",
        places=2,
        validators=[Optional(), NumberRange(min=0, max=100, message="Enter a value between 0 and 100.")],
    )
    cgpa = DecimalField(
        "CGPA (out of 10)",
        places=2,
        validators=[Optional(), NumberRange(min=0, max=10, message="CGPA must be between 0 and 10.")],
    )
    active_arrears = IntegerField(
        "Active arrears",
        validators=[Optional(), NumberRange(min=0, max=100, message="Enter a value between 0 and 100.")],
    )
    cleared_arrears = IntegerField(
        "Cleared arrears",
        validators=[Optional(), NumberRange(min=0, max=100, message="Enter a value between 0 and 100.")],
    )
    submit = SubmitField("Save profile changes")


class SemesterMarkForm(FlaskForm):
    """One semester's SGPA and arrears."""

    semester_no = SelectField(
        "Semester",
        coerce=int,
        choices=[(n, f"Semester {n}") for n in range(1, SEMESTER_COUNT + 1)],
        validators=[DataRequired(message="Choose a semester.")],
    )
    sgpa = DecimalField(
        "SGPA",
        places=2,
        validators=[
            DataRequired(message="Enter the SGPA."),
            NumberRange(min=0, max=10, message="SGPA must be between 0 and 10."),
        ],
    )
    active_arrears = IntegerField(
        "Active arrears",
        default=0,
        validators=[Optional(), NumberRange(min=0, max=100, message="Enter a value between 0 and 100.")],
    )
    submit = SubmitField("Save semester")
