"""Company recruitment drives, their criteria, and student applications.

Eligibility is always evaluated **on the server** and every failed rule is
persisted verbatim so the student sees exactly *why* they were filtered out
(e.g. "Minimum CGPA 8.50 required (your verified CGPA is 8.40)").

The system only recommends. Shortlisting and selection are recorded as
human decisions, and an override without a written reason is refused.
"""

from app.extensions import db
from app.models.base import TimestampMixin, enum_column, utcnow
from app.models.enums import ApplicationStatus, DriveStatus, EligibilityStatus


class CompanyDrive(TimestampMixin, db.Model):
    __tablename__ = "company_drives"

    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(150), nullable=False, index=True)
    role_title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    job_location = db.Column(db.String(150), nullable=True)
    package_lpa = db.Column(db.Numeric(6, 2), nullable=True)
    drive_date = db.Column(db.Date, nullable=True)
    application_deadline = db.Column(db.DateTime, nullable=True)
    status = enum_column(DriveStatus, default=DriveStatus.DRAFT, index=True)

    # --- eligibility criteria (NULL / 0 = no constraint) -------------------
    min_cgpa = db.Column(db.Numeric(4, 2), nullable=True)
    max_active_arrears = db.Column(db.Integer, nullable=True)
    max_cleared_arrears = db.Column(db.Integer, nullable=True)
    min_tenth_percentage = db.Column(db.Numeric(5, 2), nullable=True)
    min_twelfth_percentage = db.Column(db.Numeric(5, 2), nullable=True)
    min_skill_match_percentage = db.Column(db.Numeric(5, 2), nullable=True)
    # NULL = all departments; otherwise a JSON list of department ids.
    allowed_department_ids = db.Column(db.JSON, nullable=True)
    require_verified_academics = db.Column(db.Boolean, nullable=False, default=True)

    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))

    required_skills = db.relationship(
        "DriveSkill", back_populates="drive", cascade="all, delete-orphan"
    )
    applications = db.relationship(
        "DriveApplication", back_populates="drive", cascade="all, delete-orphan"
    )

    def allows_department(self, department_id: int | None) -> bool:
        if not self.allowed_department_ids:
            return True
        return department_id in self.allowed_department_ids

    @property
    def required_skill_ids(self) -> list[int]:
        return [ds.skill_id for ds in self.required_skills]

    def is_accepting_applications(self) -> bool:
        if self.status != DriveStatus.OPEN:
            return False
        if self.application_deadline and utcnow() > self.application_deadline:
            return False
        return True

    def __repr__(self) -> str:  # pragma: no cover
        return f"<CompanyDrive {self.id} {self.company_name} ({self.status.value})>"


class DriveSkill(db.Model):
    """A skill a drive asks for. Required skills define the match percentage."""

    __tablename__ = "drive_skills"
    __table_args__ = (
        db.UniqueConstraint("drive_id", "skill_id", name="uq_drive_skill"),
    )

    id = db.Column(db.Integer, primary_key=True)
    drive_id = db.Column(
        db.Integer, db.ForeignKey("company_drives.id", ondelete="CASCADE"), nullable=False, index=True
    )
    skill_id = db.Column(
        db.Integer, db.ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    is_mandatory = db.Column(db.Boolean, nullable=False, default=True)

    drive = db.relationship("CompanyDrive", back_populates="required_skills")
    skill = db.relationship("Skill")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<DriveSkill drive={self.drive_id} skill={self.skill_id}>"


class DriveApplication(TimestampMixin, db.Model):
    __tablename__ = "drive_applications"
    __table_args__ = (
        db.UniqueConstraint("drive_id", "student_id", name="uq_drive_student_application"),
    )

    id = db.Column(db.Integer, primary_key=True)
    drive_id = db.Column(
        db.Integer, db.ForeignKey("company_drives.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )

    eligibility_status = enum_column(EligibilityStatus, nullable=False, index=True)
    # [{"code": "min_cgpa", "label": ..., "required": ..., "actual": ..., "passed": false, "message": ...}]
    rule_results = db.Column(db.JSON, nullable=True)
    eligibility_checked_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    overall_score_at_apply = db.Column(db.Numeric(6, 2), nullable=True)
    skill_match_at_apply = db.Column(db.Numeric(5, 2), nullable=True)
    match_score_at_apply = db.Column(db.Numeric(6, 2), nullable=True)

    status = enum_column(ApplicationStatus, default=ApplicationStatus.APPLIED, index=True)
    rank_in_drive = db.Column(db.Integer, nullable=True)

    is_overridden = db.Column(db.Boolean, nullable=False, default=False)
    override_reason = db.Column(db.Text, nullable=True)
    decision_remark = db.Column(db.Text, nullable=True)
    decided_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    decided_at = db.Column(db.DateTime, nullable=True)
    notified_at = db.Column(db.DateTime, nullable=True)

    drive = db.relationship("CompanyDrive", back_populates="applications")
    student = db.relationship("Student", back_populates="applications")
    decided_by = db.relationship("User", foreign_keys=[decided_by_id])

    @property
    def failed_rules(self) -> list[dict]:
        return [r for r in (self.rule_results or []) if not r.get("passed")]

    @property
    def is_eligible(self) -> bool:
        return self.eligibility_status == EligibilityStatus.ELIGIBLE

    def __repr__(self) -> str:  # pragma: no cover
        return (f"<DriveApplication drive={self.drive_id} student={self.student_id} "
                f"{self.status.value}>")
