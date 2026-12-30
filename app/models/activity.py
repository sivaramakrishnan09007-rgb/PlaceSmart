"""Co-curricular activities (workshops, hackathons, sports, competitions,
leadership, achievements) with proof and officer approval.

Approved entries only: hackathon 20, leadership 20, competition 15, sports 10,
workshop 5, other 5, plus a +10 winner bonus.
"""

from app.extensions import db
from app.models.base import TimestampMixin, enum_column, utcnow
from app.models.enums import ActivityType, ReviewStatus


class Activity(TimestampMixin, db.Model):
    __tablename__ = "activities"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_id = db.Column(
        db.Integer, db.ForeignKey("uploaded_files.id", ondelete="SET NULL"), nullable=True
    )
    activity_type = enum_column(ActivityType, nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    organization = db.Column(db.String(150), nullable=True)
    description = db.Column(db.Text, nullable=True)
    event_date = db.Column(db.Date, nullable=True)
    is_winner = db.Column(db.Boolean, nullable=False, default=False)
    award_position = db.Column(db.String(60), nullable=True)   # e.g. "1st place", "Runner-up"

    review_status = enum_column(ReviewStatus, default=ReviewStatus.PENDING, index=True)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = db.Column(db.DateTime, nullable=True)
    remark = db.Column(db.Text, nullable=True)

    student = db.relationship("Student", back_populates="activities")
    file = db.relationship("UploadedFile", foreign_keys=[file_id])
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])

    def mark_reviewed(self, status: ReviewStatus, officer_id: int, remark: str | None = None) -> None:
        self.review_status = status
        self.reviewed_by_id = officer_id
        self.reviewed_at = utcnow()
        self.remark = remark

    @property
    def is_approved(self) -> bool:
        return self.review_status == ReviewStatus.APPROVED

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Activity {self.id} {self.activity_type.value} {self.review_status.value}>"
