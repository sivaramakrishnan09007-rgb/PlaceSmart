"""Forms for the officer Test Builder and the student exam window."""

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateTimeField,
    DecimalField,
    IntegerField,
    SelectField,
    SelectMultipleField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange, Optional

from app.models.enums import QuestionCategory, QuestionDifficulty


def _enum_choices(enum_cls):
    return [(member.value, member.value.replace("_", " ").title()) for member in enum_cls]


class TestBuilderForm(FlaskForm):
    """Create or edit a test: metadata, section weights and targeting."""

    title = StringField(
        "Test title",
        validators=[
            DataRequired(message="Give the test a title."),
            Length(max=150, message="Keep the title under 150 characters."),
        ],
    )
    description = TextAreaField(
        "Description",
        validators=[Optional(), Length(max=2000, message="Keep the description under 2000 characters.")],
    )
    duration_minutes = IntegerField(
        "Duration (minutes)",
        default=45,
        validators=[
            DataRequired(message="Enter the duration."),
            NumberRange(min=1, max=600, message="Duration must be between 1 and 600 minutes."),
        ],
    )
    pass_percentage = DecimalField(
        "Pass mark (%)",
        places=2,
        default=40,
        validators=[
            InputRequired(message="Enter the pass mark."),
            NumberRange(min=0, max=100, message="Pass mark must be between 0 and 100."),
        ],
    )
    max_attempts = IntegerField(
        "Allowed attempts",
        default=1,
        validators=[
            DataRequired(message="Enter the allowed attempts."),
            NumberRange(min=1, max=10, message="Allow between 1 and 10 attempts."),
        ],
    )
    start_at = DateTimeField(
        "Opens at",
        format="%Y-%m-%dT%H:%M",
        validators=[Optional()],
        render_kw={"type": "datetime-local"},
    )
    end_at = DateTimeField(
        "Closes at",
        format="%Y-%m-%dT%H:%M",
        validators=[Optional()],
        render_kw={"type": "datetime-local"},
    )

    weight_aptitude = DecimalField(
        "Aptitude weight", places=2, default=20,
        validators=[InputRequired(), NumberRange(min=0, max=100, message="Weights must be 0–100.")],
    )
    weight_logical = DecimalField(
        "Logical weight", places=2, default=20,
        validators=[InputRequired(), NumberRange(min=0, max=100, message="Weights must be 0–100.")],
    )
    weight_communication = DecimalField(
        "Communication weight", places=2, default=15,
        validators=[InputRequired(), NumberRange(min=0, max=100, message="Weights must be 0–100.")],
    )
    weight_programming = DecimalField(
        "Programming weight", places=2, default=25,
        validators=[InputRequired(), NumberRange(min=0, max=100, message="Weights must be 0–100.")],
    )
    weight_technical = DecimalField(
        "Technical weight", places=2, default=20,
        validators=[InputRequired(), NumberRange(min=0, max=100, message="Weights must be 0–100.")],
    )

    target_department_ids = SelectMultipleField(
        "Target departments", coerce=int, validators=[Optional()]
    )

    shuffle_questions = BooleanField("Shuffle question order", default=True)
    shuffle_options = BooleanField("Shuffle answer options", default=True)
    is_published = BooleanField("Published")
    submit = SubmitField("Save test")


class QuestionForm(FlaskForm):
    """Add one objective question to the bank (four options, one correct)."""

    category = SelectField(
        "Section",
        choices=_enum_choices(QuestionCategory),
        validators=[DataRequired(message="Choose a section.")],
    )
    difficulty = SelectField(
        "Difficulty",
        choices=_enum_choices(QuestionDifficulty),
        default=QuestionDifficulty.MEDIUM.value,
        validators=[DataRequired(message="Choose a difficulty.")],
    )
    question_text = TextAreaField(
        "Question",
        validators=[
            DataRequired(message="Enter the question text."),
            Length(max=2000, message="Keep the question under 2000 characters."),
        ],
    )
    option_a = StringField("Option A", validators=[Optional(), Length(max=500)])
    option_b = StringField("Option B", validators=[Optional(), Length(max=500)])
    option_c = StringField("Option C", validators=[Optional(), Length(max=500)])
    option_d = StringField("Option D", validators=[Optional(), Length(max=500)])
    correct_index = SelectField(
        "Correct option",
        coerce=int,
        choices=[(0, "Option A"), (1, "Option B"), (2, "Option C"), (3, "Option D")],
        default=0,
        validators=[InputRequired(message="Choose the correct option.")],
    )
    marks = DecimalField(
        "Marks",
        places=2,
        default=1,
        validators=[
            DataRequired(message="Enter the marks."),
            NumberRange(min=0.5, max=100, message="Marks must be between 0.5 and 100."),
        ],
    )
    explanation = TextAreaField(
        "Explanation (shown after the test)",
        validators=[Optional(), Length(max=2000, message="Keep the explanation under 2000 characters.")],
    )
    submit = SubmitField("Add question")

    def build_options(self) -> tuple[list[str] | None, int | None, str | None]:
        """Return ``(options, correct_index, error)`` with blanks removed.

        The correct option is chosen by letter (A–D); after empty options are
        dropped the letter is remapped to its position in the compacted list.
        """
        raw = [
            (self.option_a.data or "").strip(),
            (self.option_b.data or "").strip(),
            (self.option_c.data or "").strip(),
            (self.option_d.data or "").strip(),
        ]
        chosen = int(self.correct_index.data or 0)
        if not raw[chosen]:
            return None, None, "The correct option cannot be left blank."
        if len([text for text in raw if text]) < 2:
            return None, None, "Provide at least two answer options."
        options = [text for text in raw if text]
        return options, options.index(raw[chosen]), None
