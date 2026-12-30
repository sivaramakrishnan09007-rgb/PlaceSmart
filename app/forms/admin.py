"""WTForms for Super Admin department and officer account management."""

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    IntegerField,
    PasswordField,
    StringField,
    SubmitField,
)
from wtforms.validators import DataRequired, Email, Length, NumberRange, Optional


class DepartmentForm(FlaskForm):
    code = StringField("Department Code", validators=[DataRequired(), Length(max=20)])
    name = StringField("Department Name", validators=[DataRequired(), Length(max=150)])
    degree_program = StringField(
        "Degree Program", default="B.Tech", validators=[DataRequired(), Length(max=80)]
    )
    batch_year = IntegerField(
        "Batch Year", validators=[Optional(), NumberRange(min=2000, max=2100)]
    )
    intake_capacity = IntegerField(
        "Intake Capacity", validators=[Optional(), NumberRange(min=1, max=2000)]
    )
    is_active = BooleanField("Active", default=True)
    submit = SubmitField("Save Department")


class OfficerAccountForm(FlaskForm):
    email = StringField(
        "Institutional Email", validators=[DataRequired(), Email(), Length(max=190)]
    )
    password = PasswordField(
        "Temporary Password", validators=[DataRequired(), Length(min=8, max=128)]
    )
    is_active = BooleanField("Active on creation", default=True)
    submit = SubmitField("Provision Officer Account")
