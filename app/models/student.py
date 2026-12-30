"""Student profile.

Privacy note (enforced by design): gender, religion, caste, photograph,
family income and postal address are deliberately NOT modelled anywhere in the
system, so they can never leak into scoring, ranking or shortlisting.
"""

from app.extensions import db
from app.models.base import TimestampMixin


class Student(TimestampMixin, db.Model):
    __tablename__ = "students"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    register_number = db.Column(db.String(30), nullable=False, unique=True, index=True)
    full_name = db.Column(db.String(150), nullable=False)
    department_id = db.Column(
        db.Integer, db.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    batch_year = db.Column(db.Integer, nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=True)
    linkedin_url = db.Column(db.String(255), nullable=True)
    date_of_birth = db.Column(db.Date, nullable=True)
    profile_completion = db.Column(db.Integer, nullable=False, default=0)

    user = db.relationship("User", back_populates="student")
    department = db.relationship("Department", back_populates="students")

    academic_profile = db.relationship(
        "AcademicProfile",
        back_populates="student",
        uselist=False,
        cascade="all, delete-orphan",
    )
    semester_marks = db.relationship(
        "SemesterMark",
        back_populates="student",
        cascade="all, delete-orphan",
        order_by="SemesterMark.semester_no",
    )
    resumes = db.relationship(
        "Resume",
        back_populates="student",
        cascade="all, delete-orphan",
        order_by="Resume.version.desc()",
    )
    certificates = db.relationship(
        "Certificate", back_populates="student", cascade="all, delete-orphan"
    )
    activities = db.relationship(
        "Activity", back_populates="student", cascade="all, delete-orphan"
    )
    uploads = db.relationship(
        "UploadedFile", back_populates="student", cascade="all, delete-orphan"
    )
    attempts = db.relationship(
        "TestAttempt", back_populates="student", cascade="all, delete-orphan"
    )
    applications = db.relationship(
        "DriveApplication", back_populates="student", cascade="all, delete-orphan"
    )
    scores = db.relationship(
        "StudentScore", back_populates="student", cascade="all, delete-orphan"
    )

    # --- convenience accessors -------------------------------------------
    @property
    def email(self) -> str:
        return self.user.email if self.user else ""

    @property
    def department_code(self) -> str:
        return self.department.code if self.department else ""

    @property
    def cgpa(self):
        return self.academic_profile.cgpa if self.academic_profile else None

    @property
    def active_arrears(self) -> int:
        return self.academic_profile.active_arrears if self.academic_profile else 0

    @property
    def confirmed_resume(self):
        for resume in self.resumes:
            if resume.status.value == "confirmed":
                return resume
        return None

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Student {self.register_number} {self.full_name}>"
