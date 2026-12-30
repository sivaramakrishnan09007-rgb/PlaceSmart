"""ORM models for Place Smart.

Importing this package registers every model on the shared ``db`` metadata,
which is what ``db.create_all()``, Flask-Migrate and ``schema.sql`` rely on.
"""

from app.models.academic import AcademicProfile, SemesterMark
from app.models.activity import Activity
from app.models.audit import AuditLog
from app.models.base import TimestampMixin, enum_column, utcnow
from app.models.certificate import Certificate
from app.models.department import Department
from app.models.document import UploadedFile
from app.models.drive import CompanyDrive, DriveApplication, DriveSkill
from app.models.enums import (
    ActivityType,
    ApplicationStatus,
    AttemptStatus,
    CertificateType,
    DriveStatus,
    EligibilityStatus,
    QuestionCategory,
    QuestionDifficulty,
    ResumeStatus,
    ReviewStatus,
    Role,
    ScoreComponent,
    UploadKind,
)
from app.models.resume import (
    Resume,
    ResumeExperience,
    ResumeInternship,
    ResumeProject,
    ResumeSkill,
)
from app.models.scoring import ScoreWeightVersion, StudentScore
from app.models.skill import Skill, SkillAlias, normalize_skill_term
from app.models.student import Student
from app.models.testing import Question, Test, TestAnswer, TestAttempt, TestQuestion
from app.models.user import PasswordResetToken, User

__all__ = [
    # helpers
    "TimestampMixin",
    "enum_column",
    "utcnow",
    "normalize_skill_term",
    # enums
    "Role",
    "ReviewStatus",
    "UploadKind",
    "ResumeStatus",
    "CertificateType",
    "ActivityType",
    "QuestionCategory",
    "QuestionDifficulty",
    "AttemptStatus",
    "DriveStatus",
    "EligibilityStatus",
    "ApplicationStatus",
    "ScoreComponent",
    # accounts
    "User",
    "PasswordResetToken",
    # academics
    "Department",
    "Student",
    "AcademicProfile",
    "SemesterMark",
    # documents
    "UploadedFile",
    "Resume",
    "ResumeSkill",
    "ResumeProject",
    "ResumeInternship",
    "ResumeExperience",
    "Certificate",
    "Activity",
    # skills
    "Skill",
    "SkillAlias",
    # tests
    "Test",
    "Question",
    "TestQuestion",
    "TestAttempt",
    "TestAnswer",
    # scoring
    "ScoreWeightVersion",
    "StudentScore",
    # drives
    "CompanyDrive",
    "DriveSkill",
    "DriveApplication",
    # audit
    "AuditLog",
]
