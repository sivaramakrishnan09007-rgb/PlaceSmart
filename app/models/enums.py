"""Enumerations shared by the ORM models.

All enums are stored as short lowercase strings so that ``schema.sql`` (MySQL
``ENUM``) and the SQLAlchemy models stay in sync and remain readable in raw SQL.
"""

import enum


class Role(str, enum.Enum):
    STUDENT = "student"
    OFFICER = "officer"      # Placement Incharge
    ADMIN = "admin"          # Super Admin


class ReviewStatus(str, enum.Enum):
    """Approval state for anything an officer must verify."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class UploadKind(str, enum.Enum):
    RESUME = "resume"
    CERTIFICATE = "certificate"
    ACTIVITY_PROOF = "activity_proof"
    MARKSHEET = "marksheet"


class ResumeStatus(str, enum.Enum):
    PENDING_REVIEW = "pending_review"   # parsed, waiting for the student to confirm
    CONFIRMED = "confirmed"             # student confirmed -> counts towards scoring
    SUPERSEDED = "superseded"           # replaced by a newer version


class CertificateType(str, enum.Enum):
    TECHNICAL = "technical"
    ACADEMIC = "academic"
    COURSE_COMPLETION = "course_completion"


class ActivityType(str, enum.Enum):
    WORKSHOP = "workshop"
    HACKATHON = "hackathon"
    SPORTS = "sports"
    COMPETITION = "competition"
    LEADERSHIP = "leadership"
    ACHIEVEMENT = "achievement"
    OTHER = "other"


class QuestionCategory(str, enum.Enum):
    APTITUDE = "aptitude"
    LOGICAL = "logical"
    COMMUNICATION = "communication"
    PROGRAMMING = "programming"
    TECHNICAL = "technical"


class QuestionDifficulty(str, enum.Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class AttemptStatus(str, enum.Enum):
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    AUTO_SUBMITTED = "auto_submitted"   # window expired while open
    INVALIDATED = "invalidated"         # officer voided the attempt


class DriveStatus(str, enum.Enum):
    DRAFT = "draft"
    OPEN = "open"
    CLOSED = "closed"


class EligibilityStatus(str, enum.Enum):
    ELIGIBLE = "eligible"
    NOT_ELIGIBLE = "not_eligible"


class ApplicationStatus(str, enum.Enum):
    APPLIED = "applied"
    SHORTLISTED = "shortlisted"
    SELECTED = "selected"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class ScoreComponent(str, enum.Enum):
    """The five weighted components of the Overall placement score."""

    ACADEMIC = "academic"
    TEST = "test"
    RESUME = "resume"
    CERTIFICATE = "certificate"
    ACTIVITY = "activity"
