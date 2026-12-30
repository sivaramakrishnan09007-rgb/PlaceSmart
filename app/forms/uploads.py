"""Forms for student submissions and Incharge verification decisions."""

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    FileField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Length, Optional

from app.models.enums import ActivityType, CertificateType


def _enum_choices(enum_cls):
    return [(member.value, member.value.replace("_", " ").title()) for member in enum_cls]


class CertificateForm(FlaskForm):
    """A student's certificate submission (the scan is validated in the route)."""

    cert_type = SelectField(
        "Certificate type",
        choices=_enum_choices(CertificateType),
        validators=[DataRequired(message="Choose a certificate type.")],
    )
    title = StringField(
        "Certificate title",
        validators=[
            DataRequired(message="Enter the certificate title."),
            Length(max=200, message="Keep the title under 200 characters."),
        ],
    )
    issuer = StringField(
        "Issuing body",
        validators=[Optional(), Length(max=150, message="Keep the issuer under 150 characters.")],
    )
    issued_on = DateField("Date of issue", validators=[Optional()], format="%Y-%m-%d")
    credential_id = StringField(
        "Credential ID",
        validators=[
            Optional(),
            Length(max=120, message="Keep the credential ID under 120 characters."),
        ],
    )
    proof = FileField("Certificate scan (PDF or image)")
    submit = SubmitField("Submit for verification")


class ActivityForm(FlaskForm):
    """A student's co-curricular activity entry with proof."""

    activity_type = SelectField(
        "Activity type",
        choices=_enum_choices(ActivityType),
        validators=[DataRequired(message="Choose an activity type.")],
    )
    title = StringField(
        "Title",
        validators=[
            DataRequired(message="Enter the activity title."),
            Length(max=200, message="Keep the title under 200 characters."),
        ],
    )
    organization = StringField(
        "Organisation",
        validators=[Optional(), Length(max=150, message="Keep the organisation under 150 characters.")],
    )
    event_date = DateField("Date", validators=[Optional()], format="%Y-%m-%d")
    description = TextAreaField(
        "Description",
        validators=[Optional(), Length(max=2000, message="Keep the description under 2000 characters.")],
    )
    is_winner = BooleanField("I won / placed in this event")
    award_position = StringField(
        "Award / position",
        validators=[Optional(), Length(max=60, message="Keep the position under 60 characters.")],
    )
    proof = FileField("Proof document (PDF or image)")
    submit = SubmitField("Submit for verification")


class ReviewForm(FlaskForm):
    """Shared Incharge decision form.

    The Approve/Reject choice arrives as the value of the clicked submit button
    (``name="decision"``); this form carries the CSRF token and the optional
    remark that a rejection requires.
    """

    remark = TextAreaField(
        "Remark",
        validators=[Optional(), Length(max=1000, message="Keep the remark under 1000 characters.")],
    )
    submit = SubmitField("Submit")
