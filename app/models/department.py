"""Departments (academic programmes) — managed by the Super Admin."""

from app.extensions import db
from app.models.base import TimestampMixin


class Department(TimestampMixin, db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), nullable=False, unique=True, index=True)
    name = db.Column(db.String(150), nullable=False)
    degree_program = db.Column(db.String(80), nullable=False, default="B.Tech")
    batch_year = db.Column(db.Integer, nullable=True)
    intake_capacity = db.Column(db.Integer, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    students = db.relationship("Student", back_populates="department")

    @property
    def label(self) -> str:
        return f"{self.name} ({self.code})"

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Department {self.code}>"
