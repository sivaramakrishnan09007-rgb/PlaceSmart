"""Form for the Super Admin score-weight configuration screen.

The five component weights must total exactly 100%. That rule is enforced both
here (so the admin sees an inline error) and again in
:meth:`app.models.scoring.ScoreWeightVersion.validate` (so a crafted POST that
skips the browser still cannot publish an invalid formula).
"""

from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import DecimalField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange, Optional


class ScoreWeightForm(FlaskForm):
    """Publish a new version of the composite placement-score weights."""

    version_label = StringField(
        "Version label (optional)",
        validators=[
            Optional(),
            Length(max=20, message="Keep the label under 20 characters."),
        ],
    )

    academic_weight = DecimalField(
        "Academics",
        places=2,
        default=30,
        validators=[
            InputRequired(message="Enter the academics weight."),
            NumberRange(min=0, max=100, message="Each weight must be between 0 and 100."),
        ],
    )
    test_weight = DecimalField(
        "Online tests",
        places=2,
        default=30,
        validators=[
            InputRequired(message="Enter the tests weight."),
            NumberRange(min=0, max=100, message="Each weight must be between 0 and 100."),
        ],
    )
    resume_weight = DecimalField(
        "Resume",
        places=2,
        default=20,
        validators=[
            InputRequired(message="Enter the resume weight."),
            NumberRange(min=0, max=100, message="Each weight must be between 0 and 100."),
        ],
    )
    certificate_weight = DecimalField(
        "Certificates",
        places=2,
        default=10,
        validators=[
            InputRequired(message="Enter the certificates weight."),
            NumberRange(min=0, max=100, message="Each weight must be between 0 and 100."),
        ],
    )
    activity_weight = DecimalField(
        "Activities",
        places=2,
        default=10,
        validators=[
            InputRequired(message="Enter the activities weight."),
            NumberRange(min=0, max=100, message="Each weight must be between 0 and 100."),
        ],
    )

    skill_match_weight = DecimalField(
        "Skill match (per drive)",
        places=2,
        default=30,
        validators=[
            InputRequired(message="Enter the skill-match weight."),
            NumberRange(min=0, max=100, message="Skill-match weight must be between 0 and 100."),
        ],
    )

    change_reason = TextAreaField(
        "Reason for this change",
        validators=[
            DataRequired(message="Explain why the weights are changing."),
            Length(max=500, message="Keep the reason under 500 characters."),
        ],
    )

    submit = SubmitField("Publish new weights")

    COMPONENT_FIELDS = (
        "academic_weight",
        "test_weight",
        "resume_weight",
        "certificate_weight",
        "activity_weight",
    )

    def component_total(self) -> Decimal:
        """The five component weights, summed (must equal 100%)."""
        return sum(
            (Decimal(str(getattr(self, name).data or 0)) for name in self.COMPONENT_FIELDS),
            Decimal("0"),
        )

    def validate(self, extra_validators=None) -> bool:
        valid = super().validate(extra_validators=extra_validators)
        total = self.component_total()
        if total != Decimal("100"):
            self.academic_weight.errors.append(
                f"The five component weights must total exactly 100% (currently {total}%)."
            )
            valid = False
        return valid
