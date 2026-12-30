"""Forms for resume upload, skill editing and Placement Incharge feedback."""

from flask_wtf import FlaskForm
from wtforms import FileField, SelectField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length


class ResumeUploadForm(FlaskForm):
    """Upload a new resume version (the file itself is validated in the route)."""

    document = FileField("Resume file (PDF or DOCX)")
    submit = SubmitField("Upload & analyse")


class ResumeSkillForm(FlaskForm):
    """Add a skill the parser missed. ``choices`` are filled in by the route."""

    skill = SelectField(
        "Add a skill",
        coerce=int,
        choices=[],
        validators=[DataRequired(message="Choose a skill to add.")],
    )
    submit = SubmitField("Add skill")


class ResumeFeedbackForm(FlaskForm):
    """The Placement Incharge's comment shown on the student's resume screen."""

    remark = TextAreaField(
        "Feedback for the student",
        validators=[
            DataRequired(message="Enter the feedback before sending it."),
            Length(max=2000, message="Keep the feedback under 2000 characters."),
        ],
    )
    submit = SubmitField("Send feedback")
