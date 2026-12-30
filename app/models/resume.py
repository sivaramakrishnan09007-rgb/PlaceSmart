"""Resume versions and the structured data extracted from them.

Flow: a student uploads PDF/DOCX  ->  the parser fills a ``Resume`` row with
``status = pending_review``  ->  the student reviews/edits  ->  Confirmation
flips the row to ``confirmed`` and supersedes older versions. Only confirmed
rows contribute to the Resume (R) score.
"""

from app.extensions import db
from app.models.base import TimestampMixin, enum_column, utcnow
from app.models.enums import ResumeStatus


class Resume(TimestampMixin, db.Model):
    __tablename__ = "resumes"
    __table_args__ = (
        db.UniqueConstraint("student_id", "version", name="uq_resume_student_version"),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_id = db.Column(
        db.Integer, db.ForeignKey("uploaded_files.id", ondelete="SET NULL"), nullable=True
    )
    version = db.Column(db.Integer, nullable=False, default=1)
    status = enum_column(ResumeStatus, default=ResumeStatus.PENDING_REVIEW, index=True)

    raw_text = db.Column(db.Text, nullable=True)
    # Full parser payload kept for the review screen and for auditability.
    parsed_payload = db.Column(db.JSON, nullable=True)
    # Counts materialised at confirmation time; used by the scoring service.
    skill_count = db.Column(db.Integer, nullable=False, default=0)
    project_count = db.Column(db.Integer, nullable=False, default=0)
    internship_count = db.Column(db.Integer, nullable=False, default=0)
    experience_months = db.Column(db.Integer, nullable=False, default=0)

    officer_remark = db.Column(db.Text, nullable=True)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = db.Column(db.DateTime, nullable=True)
    confirmed_at = db.Column(db.DateTime, nullable=True)

    student = db.relationship("Student", back_populates="resumes")
    file = db.relationship("UploadedFile", foreign_keys=[file_id])
    skills = db.relationship(
        "ResumeSkill", back_populates="resume", cascade="all, delete-orphan"
    )
    projects = db.relationship(
        "ResumeProject", back_populates="resume", cascade="all, delete-orphan"
    )
    internships = db.relationship(
        "ResumeInternship", back_populates="resume", cascade="all, delete-orphan"
    )
    experiences = db.relationship(
        "ResumeExperience", back_populates="resume", cascade="all, delete-orphan"
    )

    # --- lifecycle ---------------------------------------------------------
    def confirm(self) -> None:
        """Lock the resume in as the scoring source of truth."""
        self.status = ResumeStatus.CONFIRMED
        self.confirmed_at = utcnow()
        self.recount()

    def recount(self) -> None:
        """Refresh the materialised counts straight from the database.

        Counting with queries (rather than the loaded relationship collections)
        keeps the numbers correct even when ``skills``/``projects`` were already
        read earlier in the same request — the cached collection would not yet
        include a child added by foreign key, or would still hold a deleted one.
        """
        self.skill_count = ResumeSkill.query.filter_by(resume_id=self.id).count()
        self.project_count = ResumeProject.query.filter_by(resume_id=self.id).count()
        self.internship_count = ResumeInternship.query.filter_by(resume_id=self.id).count()
        total = (
            db.session.query(db.func.coalesce(db.func.sum(ResumeExperience.months), 0))
            .filter(ResumeExperience.resume_id == self.id)
            .scalar()
        )
        self.experience_months = int(total or 0)

    @property
    def is_confirmed(self) -> bool:
        return self.status == ResumeStatus.CONFIRMED

    @property
    def label(self) -> str:
        return f"v{self.version}"

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Resume student={self.student_id} v{self.version} {self.status.value}>"


class ResumeSkill(db.Model):
    __tablename__ = "resume_skills"
    __table_args__ = (
        db.UniqueConstraint("resume_id", "skill_id", name="uq_resume_skill"),
    )

    id = db.Column(db.Integer, primary_key=True)
    resume_id = db.Column(
        db.Integer, db.ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    skill_id = db.Column(
        db.Integer, db.ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence = db.Column(db.String(255), nullable=True)   # where it was found in the resume
    confidence = db.Column(db.Float, nullable=False, default=1.0)
    added_by_student = db.Column(db.Boolean, nullable=False, default=False)

    resume = db.relationship("Resume", back_populates="skills")
    skill = db.relationship("Skill")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ResumeSkill resume={self.resume_id} skill={self.skill_id}>"


class ResumeProject(db.Model):
    __tablename__ = "resume_projects"

    id = db.Column(db.Integer, primary_key=True)
    resume_id = db.Column(
        db.Integer, db.ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    tech_stack = db.Column(db.String(255), nullable=True)

    resume = db.relationship("Resume", back_populates="projects")


class ResumeInternship(db.Model):
    __tablename__ = "resume_internships"

    id = db.Column(db.Integer, primary_key=True)
    resume_id = db.Column(
        db.Integer, db.ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company = db.Column(db.String(150), nullable=False)
    role = db.Column(db.String(150), nullable=True)
    months = db.Column(db.Integer, nullable=False, default=0)
    description = db.Column(db.Text, nullable=True)

    resume = db.relationship("Resume", back_populates="internships")


class ResumeExperience(db.Model):
    """Non-internship experience (freelance, part-time, teaching, volunteering)."""

    __tablename__ = "resume_experiences"

    id = db.Column(db.Integer, primary_key=True)
    resume_id = db.Column(
        db.Integer, db.ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    months = db.Column(db.Integer, nullable=False, default=0)

    resume = db.relationship("Resume", back_populates="experiences")
