"""Phase 1 acceptance tests: schema, sample data, and the foundation contracts
they rely on (unique keys, enums, password policy, scoring-config validation).

Run with:  python -m pytest
"""

from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    AcademicProfile,
    Department,
    ReviewStatus,
    Role,
    ScoreWeightVersion,
    SemesterMark,
    Student,
    UploadedFile,
    User,
)

EXPECTED_TABLES = {
    "activities",
    "academic_profiles",
    "audit_logs",
    "certificates",
    "company_drives",
    "departments",
    "drive_applications",
    "drive_skills",
    "password_reset_tokens",
    "questions",
    "resume_experiences",
    "resume_internships",
    "resume_projects",
    "resume_skills",
    "resumes",
    "score_weight_versions",
    "semester_marks",
    "skill_aliases",
    "skills",
    "student_scores",
    "students",
    "test_answers",
    "test_attempts",
    "test_questions",
    "tests",
    "uploaded_files",
    "users",
}


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
def test_every_table_is_created(app, db_session):
    assert set(db.metadata.tables) == EXPECTED_TABLES
    rows = db.session.execute(
        text("SELECT name FROM sqlite_master WHERE type = 'table'")
    ).scalars().all()
    assert EXPECTED_TABLES.issubset(set(rows))


def test_health_endpoint_reports_database(app, client):
    response = client.get("/healthz")
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["config"] == "testing"


# ---------------------------------------------------------------------------
# Sample data
# ---------------------------------------------------------------------------
def test_seed_populates_every_module(app, db_session, seed):
    from app.models import (
        Activity,
        Certificate,
        CompanyDrive,
        Question,
        Resume,
        ScoreWeightVersion,
        Skill,
        SkillAlias,
        Student,
        Test,
    )
    from app.seed import SKILL_COUNT

    assert Department.query.count() == 5
    assert Student.query.count() == 8
    assert Skill.query.count() == SKILL_COUNT
    assert SkillAlias.query.count() > SKILL_COUNT
    assert Resume.query.count() == 8
    assert all(r.is_confirmed for r in Resume.query.all())
    assert Certificate.query.count() == 12
    assert Activity.query.count() == 15
    assert Test.query.count() == 2
    assert Question.query.count() == 25
    assert CompanyDrive.query.count() == 3
    assert ScoreWeightVersion.query.count() == 1
    assert ScoreWeightVersion.active().version_label == "v1.0"
    assert any("fictitious" in line for line in seed)


def test_seed_is_idempotent(app, db_session, seed):
    from app.models import Question, Skill, Student, User

    counts_before = (
        Student.query.count(),
        User.query.count(),
        Skill.query.count(),
        Question.query.count(),
    )
    from app.seed import seed_all

    seed_all()
    counts_after = (
        Student.query.count(),
        User.query.count(),
        Skill.query.count(),
        Question.query.count(),
    )
    assert counts_before == counts_after


def test_every_certificate_and_activity_has_a_review_state(app, db_session, seed):
    from app.models import Activity, Certificate

    valid = {ReviewStatus.PENDING, ReviewStatus.APPROVED, ReviewStatus.REJECTED}
    assert {c.review_status for c in Certificate.query.all()} <= valid
    assert {a.review_status for a in Activity.query.all()} <= valid
    # The verification queue must not be empty in the sample data.
    assert Certificate.query.filter_by(review_status=ReviewStatus.PENDING).count() > 0


# ---------------------------------------------------------------------------
# Constraints and data integrity
# ---------------------------------------------------------------------------
def test_register_number_must_be_unique(app, db_session, seed):
    existing = Student.query.first()
    duplicate = Student(
        user_id=User.query.filter_by(email="diya.n@place-smart.edu").one().id,
        register_number=existing.register_number,
        full_name="Duplicate Student",
        department_id=existing.department_id,
        batch_year=2027,
    )
    db.session.add(duplicate)
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_email_must_be_unique(app, db_session, seed):
    db.session.add(User(email="aarav.k@place-smart.edu", role=Role.STUDENT))
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_one_academic_profile_per_student(app, db_session, seed):
    student = Student.query.first()
    db.session.add(AcademicProfile(student_id=student.id, cgpa=Decimal("8.00")))
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_one_semester_row_per_student_and_number(app, db_session, seed):
    student = Student.query.first()
    db.session.add(SemesterMark(student_id=student.id, semester_no=1, sgpa=Decimal("9.00")))
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_enum_values_are_stored_as_lowercase_values(app, db_session, seed):
    role = db.session.execute(
        text("SELECT role FROM users WHERE email = :email"),
        {"email": "aarav.k@place-smart.edu"},
    ).scalar()
    assert role == "student"


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------
def test_password_hashing_and_verification(app, db_session):
    user = User(email="new.user@place-smart.edu", role=Role.STUDENT)
    user.set_password("Student@12345")
    db.session.add(user)
    db.session.commit()

    assert user.password_hash != "Student@12345"
    assert user.password_hash.startswith("pbkdf2:sha256:1000$")
    assert user.check_password("Student@12345") is True
    assert user.check_password("wrong-password") is False


def test_lockout_after_repeated_failures(app, db_session):
    from flask import current_app

    user = User(email="lock.me@place-smart.edu", role=Role.STUDENT)
    user.set_password("Student@12345")
    db.session.add(user)
    db.session.commit()

    max_attempts = current_app.config["LOGIN_MAX_ATTEMPTS"]
    lockout_minutes = current_app.config["LOGIN_LOCKOUT_MINUTES"]

    for _ in range(max_attempts - 1):
        assert user.register_failed_login(max_attempts, lockout_minutes) is False
    assert user.register_failed_login(max_attempts, lockout_minutes) is True
    assert user.lock_state() == "locked"
    assert user.locked_until is not None

    user.register_successful_login()
    assert user.lock_state() == "active"
    assert user.failed_login_attempts == 0
    assert user.last_login_at is not None


def test_disabled_account_is_reported_as_disabled(app, db_session):
    user = User(email="off@place-smart.edu", role=Role.STUDENT, is_active=False)
    user.set_password("Student@12345")
    assert user.lock_state() == "disabled"


@pytest.mark.parametrize(
    "password, expected_error",
    [
        ("short1", "at least 8"),
        ("onlyletters", "at least one number"),
        ("12345678", "at least one letter"),
        ("Student@12345", None),
    ],
)
def test_password_policy(app, password, expected_error):
    from app.services.accounts import validate_password_strength

    error = validate_password_strength(password)
    if expected_error is None:
        assert error is None
    else:
        assert expected_error in error


# ---------------------------------------------------------------------------
# Upload safety
# ---------------------------------------------------------------------------
def test_upload_path_cannot_escape_the_upload_directory(app, db_session, tmp_path):
    record = UploadedFile(
        kind="resume",
        original_name="cv.pdf",
        stored_name="abc123.pdf",
        relative_path="../../etc/passwd",
        extension="pdf",
        size_bytes=10,
    )
    with pytest.raises(ValueError):
        record.absolute_path(str(tmp_path))


def test_upload_path_resolves_inside_the_upload_directory(app, db_session, tmp_path):
    record = UploadedFile(
        kind="resume",
        original_name="cv.pdf",
        stored_name="abc123.pdf",
        relative_path="resumes/abc123.pdf",
        extension="pdf",
        size_bytes=10,
    )
    resolved = record.absolute_path(str(tmp_path))
    assert resolved.startswith(str(tmp_path))


# ---------------------------------------------------------------------------
# Academic derivation and scoring configuration
# ---------------------------------------------------------------------------
def test_semester_average_is_derived_from_verified_marks(app, db_session, seed):
    student = Student.query.filter_by(register_number="23CSE1042").one()
    # 7.90, 8.10, 8.25, 8.40, 8.55, 8.70 -> mean 8.3166.. -> 83.17
    assert round(float(student.academic_profile.semester_average), 2) == 83.17


def test_semester_average_falls_back_to_cgpa(app, db_session):
    department = Department(code="TST", name="Test Department")
    user = User(email="t@place-smart.edu", role=Role.STUDENT)
    user.set_password("Student@12345")
    db.session.add_all([department, user])
    db.session.flush()
    student = Student(
        user_id=user.id,
        register_number="TST1001",
        full_name="Test Student",
        department_id=department.id,
        batch_year=2027,
    )
    db.session.add(student)
    db.session.flush()
    db.session.add(AcademicProfile(student_id=student.id, cgpa=Decimal("8.00")))
    db.session.flush()

    assert student.academic_profile.semester_average == Decimal("80.00")


def test_weight_version_must_total_100_percent(app, db_session):
    version = ScoreWeightVersion(
        version_no=9,
        version_label="v9.0",
        academic_weight=Decimal("40"),
        test_weight=Decimal("30"),
        resume_weight=Decimal("20"),
        certificate_weight=Decimal("10"),
        activity_weight=Decimal("10"),
        skill_match_weight=Decimal("30"),
        change_reason="Broken total on purpose",
    )
    with pytest.raises(ValueError):
        version.validate()


def test_weight_version_requires_a_written_reason(app, db_session):
    version = ScoreWeightVersion(
        version_no=10,
        version_label="v10.0",
        academic_weight=Decimal("30"),
        test_weight=Decimal("30"),
        resume_weight=Decimal("20"),
        certificate_weight=Decimal("10"),
        activity_weight=Decimal("10"),
        skill_match_weight=Decimal("30"),
        change_reason="   ",
    )
    with pytest.raises(ValueError):
        version.validate()


def test_active_weight_version_exposes_formula(app, db_session, seed):
    version = ScoreWeightVersion.active()
    assert version.validate() is None
    assert version.overall_weight == Decimal("70")
    assert "30.00% A" in version.formula_text or "30% A" in version.formula_text


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------
def test_audit_log_records_actor_and_payload(app, db_session, seed):
    from app.models import AuditLog

    actor = User.query.filter_by(email="superadmin@place-smart.edu").one()
    entry = AuditLog.record(
        action="weight.publish",
        entity_type="ScoreWeightVersion",
        entity_id=1,
        actor=actor,
        before={"academic": 30},
        after={"academic": 35},
        reason="Align with 2026-27 drives",
    )
    db.session.add(entry)
    db.session.commit()

    stored = AuditLog.query.one()
    assert stored.actor_email == actor.email
    assert stored.actor_role == "admin"
    assert stored.reason == "Align with 2026-27 drives"
    assert stored.after == {"academic": 35}
    assert stored.created_at is not None
