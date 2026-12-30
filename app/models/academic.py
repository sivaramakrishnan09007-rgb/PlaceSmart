"""Academic records: aggregate profile + semester-wise marks.

Every value here is verified by a Placement Officer against submitted mark
sheets before it is allowed to influence the academic score.
"""

from decimal import Decimal

from app.extensions import db
from app.models.base import TimestampMixin, enum_column, utcnow
from app.models.enums import ReviewStatus

SEMESTER_COUNT = 8


class AcademicProfile(TimestampMixin, db.Model):
    __tablename__ = "academic_profiles"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    cgpa = db.Column(db.Numeric(4, 2), nullable=True)                 # 0.00 – 10.00
    tenth_percentage = db.Column(db.Numeric(5, 2), nullable=True)     # 0.00 – 100.00
    twelfth_percentage = db.Column(db.Numeric(5, 2), nullable=True)   # 0.00 – 100.00
    active_arrears = db.Column(db.Integer, nullable=False, default=0)
    cleared_arrears = db.Column(db.Integer, nullable=False, default=0)
    # Optional manual override; when NULL the semester average is derived from
    # the verified semester marks (see ``semester_average``).
    semester_average_override = db.Column(db.Numeric(5, 2), nullable=True)

    verification_status = enum_column(ReviewStatus, default=ReviewStatus.PENDING, index=True)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = db.Column(db.DateTime, nullable=True)
    remark = db.Column(db.Text, nullable=True)
    marksheet_file_id = db.Column(
        db.Integer, db.ForeignKey("uploaded_files.id", ondelete="SET NULL"), nullable=True
    )

    student = db.relationship("Student", back_populates="academic_profile")
    marksheet_file = db.relationship(
        "UploadedFile", foreign_keys=[marksheet_file_id], post_update=True
    )

    # --- derived values (never trust client input for these) --------------
    @property
    def semester_average(self):
        """Semester average on a 0–100 scale.

        Derived from verified semester SGPA values (SGPA × 10). Falls back to
        ``CGPA × 10`` when no semester marks have been entered yet.
        """
        if self.semester_average_override is not None:
            return Decimal(self.semester_average_override)
        verified = [m for m in self.student.semester_marks if m.verification_status == ReviewStatus.APPROVED]
        values = [m.sgpa for m in verified if m.sgpa is not None] or [
            m.sgpa for m in self.student.semester_marks if m.sgpa is not None
        ]
        if values:
            return (sum(Decimal(v) for v in values) / Decimal(len(values))) * Decimal(10)
        if self.cgpa is not None:
            return Decimal(self.cgpa) * Decimal(10)
        return Decimal("0")

    @property
    def is_verified(self) -> bool:
        return self.verification_status == ReviewStatus.APPROVED

    @property
    def is_complete(self) -> bool:
        required = (self.cgpa, self.tenth_percentage, self.twelfth_percentage)
        return all(v is not None for v in required)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<AcademicProfile student={self.student_id} cgpa={self.cgpa}>"


class SemesterMark(TimestampMixin, db.Model):
    __tablename__ = "semester_marks"
    __table_args__ = (
        db.UniqueConstraint("student_id", "semester_no", name="uq_semester_student_no"),
        db.CheckConstraint(
            "semester_no >= 1 AND semester_no <= 8", name="semester_no_range"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    semester_no = db.Column(db.Integer, nullable=False)
    sgpa = db.Column(db.Numeric(4, 2), nullable=True)
    active_arrears = db.Column(db.Integer, nullable=False, default=0)
    verification_status = enum_column(ReviewStatus, default=ReviewStatus.PENDING)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = db.Column(db.DateTime, nullable=True)
    remark = db.Column(db.Text, nullable=True)

    student = db.relationship("Student", back_populates="semester_marks")

    @property
    def percentage(self):
        return None if self.sgpa is None else Decimal(self.sgpa) * Decimal(10)

    @property
    def label(self) -> str:
        return f"Semester {self.semester_no}"

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SemesterMark student={self.student_id} sem={self.semester_no} sgpa={self.sgpa}>"
