"""Scoring configuration (versioned weights) and computed score snapshots.

The five component weights must total exactly 100%. Publishing a new version
archives the previous one and forces a recalculation, so every stored score can
be traced back to the exact weight version that produced it.
"""

from decimal import Decimal

from app.extensions import db
from app.models.base import TimestampMixin, utcnow
from app.models.enums import ScoreComponent


class ScoreWeightVersion(db.Model):
    __tablename__ = "score_weight_versions"
    __table_args__ = (
        db.CheckConstraint("skill_match_weight >= 0 AND skill_match_weight <= 100",
                           name="skill_match_weight_range"),
    )

    id = db.Column(db.Integer, primary_key=True)
    version_no = db.Column(db.Integer, nullable=False, unique=True, index=True)
    version_label = db.Column(db.String(20), nullable=False, unique=True)

    # Component weights (%) — must total 100.
    academic_weight = db.Column(db.Numeric(5, 2), nullable=False, default=30)
    test_weight = db.Column(db.Numeric(5, 2), nullable=False, default=30)
    resume_weight = db.Column(db.Numeric(5, 2), nullable=False, default=20)
    certificate_weight = db.Column(db.Numeric(5, 2), nullable=False, default=10)
    activity_weight = db.Column(db.Numeric(5, 2), nullable=False, default=10)

    # Match = (100 - skill_match_weight)% × Overall + skill_match_weight% × skill match %
    skill_match_weight = db.Column(db.Numeric(5, 2), nullable=False, default=30)

    change_reason = db.Column(db.Text, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=False, index=True)
    published_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    published_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    published_by = db.relationship("User", foreign_keys=[published_by_id])
    scores = db.relationship("StudentScore", back_populates="weight_version")

    # --- validation --------------------------------------------------------
    def component_total(self) -> Decimal:
        return sum(
            (Decimal(str(v or 0)) for v in (
                self.academic_weight,
                self.test_weight,
                self.resume_weight,
                self.certificate_weight,
                self.activity_weight,
            )),
            Decimal("0"),
        )

    def validate(self) -> None:
        """Raise ``ValueError`` when the configuration is not publishable."""
        total = self.component_total()
        if total != Decimal("100"):
            raise ValueError(
                f"Component weights must total exactly 100% (got {total}%)."
            )
        for name in ("academic_weight", "test_weight", "resume_weight",
                     "certificate_weight", "activity_weight", "skill_match_weight"):
            value = Decimal(str(getattr(self, name) or 0))
            if value < 0 or value > 100:
                raise ValueError(f"{name} must be between 0 and 100 (got {value}).")
        if not (self.change_reason or "").strip():
            raise ValueError("A written reason is required when publishing a weight version.")

    # --- accessors ---------------------------------------------------------
    def weight_for(self, component) -> Decimal:
        key = component.value if isinstance(component, ScoreComponent) else str(component)
        return Decimal(str(getattr(self, f"{key}_weight")))

    @property
    def overall_weight(self) -> Decimal:
        return Decimal("100") - Decimal(str(self.skill_match_weight or 0))

    @property
    def as_dict(self) -> dict:
        return {
            "academic": float(self.academic_weight),
            "test": float(self.test_weight),
            "resume": float(self.resume_weight),
            "certificate": float(self.certificate_weight),
            "activity": float(self.activity_weight),
            "skill_match": float(self.skill_match_weight),
        }

    @property
    def formula_text(self) -> str:
        return (
            f"Overall = {self.academic_weight}% A + {self.test_weight}% T + "
            f"{self.resume_weight}% R + {self.certificate_weight}% C + "
            f"{self.activity_weight}% V  |  Match = {self.overall_weight}% Overall + "
            f"{self.skill_match_weight}% skill match"
        )

    @classmethod
    def active(cls):
        return cls.query.filter_by(is_active=True).order_by(cls.version_no.desc()).first()

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ScoreWeightVersion {self.version_label} active={self.is_active}>"


class StudentScore(db.Model):
    """A computed snapshot of one student's placement score.

    ``breakdown`` stores every intermediate value (raw inputs, per-item points,
    the formula string) so a student can always see exactly how the number was
    produced — and so an appeal can be answered from the stored record.
    """

    __tablename__ = "student_scores"
    __table_args__ = (
        db.UniqueConstraint("student_id", "weight_version_id", name="uq_score_student_version"),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    weight_version_id = db.Column(
        db.Integer,
        db.ForeignKey("score_weight_versions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    academic_score = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    test_score = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    resume_score = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    certificate_score = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    activity_score = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    overall_score = db.Column(db.Numeric(6, 2), nullable=False, default=0)

    breakdown = db.Column(db.JSON, nullable=True)
    computed_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    is_current = db.Column(db.Boolean, nullable=False, default=True, index=True)

    student = db.relationship("Student", back_populates="scores")
    weight_version = db.relationship("ScoreWeightVersion", back_populates="scores")

    def component_score(self, component) -> Decimal:
        key = component.value if isinstance(component, ScoreComponent) else str(component)
        return Decimal(str(getattr(self, f"{key}_score") or 0))

    @property
    def as_dict(self) -> dict:
        return {
            "academic": float(self.academic_score or 0),
            "test": float(self.test_score or 0),
            "resume": float(self.resume_score or 0),
            "certificate": float(self.certificate_score or 0),
            "activity": float(self.activity_score or 0),
            "overall": float(self.overall_score or 0),
        }

    def __repr__(self) -> str:  # pragma: no cover
        return f"<StudentScore student={self.student_id} overall={self.overall_score}>"
