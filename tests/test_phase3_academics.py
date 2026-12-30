"""Phase 3 acceptance tests: student profile & academic records.

Covers the academic score formula, profile editing, semester marks, the
"verified records are read-only" rule, ownership, validation and auditing.
Run with:  python -m pytest
"""

from datetime import date
from decimal import Decimal

import pytest

from app.extensions import db
from app.models import (
    AcademicProfile,
    AuditLog,
    Department,
    ReviewStatus,
    SemesterMark,
    Student,
    User,
)
from app.services import academics

STUDENT_EMAIL = "aarav.k@place-smart.edu"
STUDENT_PASSWORD = "Student@12345"
OFFICER_EMAIL = "incharge.cse@place-smart.edu"
OFFICER_PASSWORD = "Officer@12345"


def _login(client, email, password):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=False)


def _register(client, *, suffix="01", **overrides):
    """Register and sign in a fresh student, returning their register number."""
    department = Department.query.first()
    payload = {
        "full_name": f"New Student {suffix}",
        "register_number": f"23CSE9{suffix}",
        "email": f"new.student{suffix}@place-smart.edu",
        "phone": "9876543210",
        "department": department.id,
        "batch_year": date.today().year,
        "date_of_birth": "2004-05-10",
        "password": "Student@12345",
        "confirm_password": "Student@12345",
    }
    payload.update(overrides)
    response = client.post("/register", data=payload, follow_redirects=False)
    assert response.status_code == 302
    return payload["register_number"]


def _seeded_student():
    """The seeded student owning ``STUDENT_EMAIL`` (``Student.email`` is a
    derived property, so the lookup goes through the ``User`` row)."""
    return User.query.filter_by(email=STUDENT_EMAIL).one().student


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------
def test_profile_requires_a_signed_in_student(app, client, seed):
    anonymous = client.get("/student/profile")
    assert anonymous.status_code == 302
    assert "/login" in anonymous.headers["Location"]

    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    assert client.get("/student/profile").status_code == 403


def test_registered_student_sees_the_profile_page(app, client, seed):
    _register(client)
    page = client.get("/student/profile")
    assert page.status_code == 200
    assert "Profile &amp; Academic Records" in page.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Saving academics
# ---------------------------------------------------------------------------
def _profile_payload(**overrides):
    payload = {
        "full_name": "New Student 01",
        "phone": "9876543210",
        "date_of_birth": "2004-05-10",
        "linkedin_url": "https://linkedin.com/in/new-student",
        "tenth_percentage": "90.00",
        "twelfth_percentage": "85.00",
        "cgpa": "8.40",
        "active_arrears": "0",
        "cleared_arrears": "1",
    }
    payload.update(overrides)
    return payload


def test_saving_academics_persists_the_values(app, client, seed):
    register_number = _register(client)
    response = client.post("/student/profile", data=_profile_payload(), follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/student/profile")

    student = Student.query.filter_by(register_number=register_number).one()
    profile = student.academic_profile
    assert profile.cgpa == Decimal("8.40")
    assert profile.tenth_percentage == Decimal("90.00")
    assert profile.twelfth_percentage == Decimal("85.00")
    assert profile.cleared_arrears == 1
    assert profile.verification_status == ReviewStatus.PENDING
    assert student.linkedin_url == "https://linkedin.com/in/new-student"


def test_saving_academics_is_audited(app, client, seed):
    _register(client)
    client.post("/student/profile", data=_profile_payload())
    assert AuditLog.query.filter_by(action="profile.updated").count() == 1


def test_profile_completion_reflects_academics(app, client, seed):
    register_number = _register(client)
    student = Student.query.filter_by(register_number=register_number).one()
    before = student.profile_completion

    client.post("/student/profile", data=_profile_payload())
    db.session.refresh(student)
    after_academics = student.profile_completion
    assert after_academics > before

    client.post(
        "/student/profile/semesters",
        data={"semester_no": 1, "sgpa": "8.50", "active_arrears": 0},
    )
    db.session.refresh(student)
    assert student.profile_completion == 100


def test_invalid_cgpa_is_rejected(app, client, seed):
    register_number = _register(client)
    response = client.post("/student/profile", data=_profile_payload(cgpa="17.00"))
    assert response.status_code == 200
    assert "CGPA must be between 0 and 10" in response.get_data(as_text=True)

    student = Student.query.filter_by(register_number=register_number).one()
    assert student.academic_profile is None or student.academic_profile.cgpa is None


# ---------------------------------------------------------------------------
# Academic score formula
# ---------------------------------------------------------------------------
def test_academic_score_matches_the_published_formula(app, seed):
    student = _seeded_student()
    # Seed: CGPA 8.40, 10th 90, 12th 85, 0 active, 1 cleared,
    # semesters 7.90–8.70  ->  0.60·8.40·10 + 0.20·83.1666… + 9 + 8.5 − 0 − 2
    assert academics.academic_score(student.academic_profile) == Decimal("82.53")


def test_academic_score_is_clamped_to_zero(app):
    profile = AcademicProfile(
        cgpa=Decimal("1.00"),
        active_arrears=20,
        semester_average_override=Decimal("0"),
    )
    assert academics.academic_score(profile) == Decimal("0")


# ---------------------------------------------------------------------------
# Verified records are read-only
# ---------------------------------------------------------------------------
def test_seeded_student_has_a_locked_verified_profile(app, client, seed):
    _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    body = client.get("/student/profile").get_data(as_text=True)
    assert "read-only" in body
    assert "Verified" in body


def test_verified_profile_cannot_be_overwritten(app, client, seed):
    _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    student = _seeded_student()
    original = student.academic_profile.cgpa

    response = client.post(
        "/student/profile",
        data=_profile_payload(cgpa="5.00"),
        follow_redirects=True,
    )
    assert "read-only" in response.get_data(as_text=True)
    db.session.refresh(student)
    assert student.academic_profile.cgpa == original


# ---------------------------------------------------------------------------
# Semester marks
# ---------------------------------------------------------------------------
def test_new_semester_is_saved_as_pending(app, client, seed):
    register_number = _register(client)
    client.post(
        "/student/profile/semesters",
        data={"semester_no": 3, "sgpa": "8.25", "active_arrears": 1},
    )
    student = Student.query.filter_by(register_number=register_number).one()
    mark = SemesterMark.query.filter_by(student_id=student.id, semester_no=3).one()
    assert mark.sgpa == Decimal("8.25")
    assert mark.active_arrears == 1
    assert mark.verification_status == ReviewStatus.PENDING


def test_approved_semester_cannot_be_edited(app, client, seed):
    _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    student = _seeded_student()
    mark = SemesterMark.query.filter_by(student_id=student.id, semester_no=1).one()
    original = mark.sgpa

    response = client.post(
        "/student/profile/semesters",
        data={"semester_no": 1, "sgpa": "5.00", "active_arrears": 0},
        follow_redirects=True,
    )
    assert "read-only" in response.get_data(as_text=True)
    db.session.refresh(mark)
    assert mark.sgpa == original


def test_semester_can_be_deleted_by_its_owner(app, client, seed):
    register_number = _register(client)
    client.post("/student/profile/semesters", data={"semester_no": 2, "sgpa": "7.50"})

    student = Student.query.filter_by(register_number=register_number).one()
    mark = SemesterMark.query.filter_by(student_id=student.id, semester_no=2).one()

    response = client.post(f"/student/profile/semesters/{mark.id}/delete", follow_redirects=False)
    assert response.status_code == 302
    assert db.session.get(SemesterMark, mark.id) is None
    assert AuditLog.query.filter_by(action="academics.semester_deleted").count() == 1


def test_student_cannot_delete_another_students_semester(app, client, seed):
    # Student A adds a semester.
    _register(client, suffix="01")
    student_a = Student.query.filter_by(register_number="23CSE901").one()
    client.post("/student/profile/semesters", data={"semester_no": 4, "sgpa": "8.00"})
    mark_a = SemesterMark.query.filter_by(student_id=student_a.id, semester_no=4).one()

    client.post("/logout")

    # Student B tries to delete it.
    _register(client, suffix="02")
    response = client.post(f"/student/profile/semesters/{mark_a.id}/delete")
    assert response.status_code == 404
    assert db.session.get(SemesterMark, mark_a.id) is not None


def test_semester_number_out_of_range_is_rejected(app, client, seed):
    register_number = _register(client)
    student = Student.query.filter_by(register_number=register_number).one()
    response = client.post(
        "/student/profile/semesters",
        data={"semester_no": 9, "sgpa": "8.00"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert SemesterMark.query.filter_by(student_id=student.id).count() == 0


def test_academics_service_creates_the_profile_once(app, client, seed):
    register_number = _register(client)
    student = Student.query.filter_by(register_number=register_number).one()
    assert student.academic_profile is None

    client.post("/student/profile", data=_profile_payload())
    db.session.refresh(student)
    assert AcademicProfile.query.filter_by(student_id=student.id).count() == 1

    client.post("/student/profile", data=_profile_payload(cgpa="9.00"))
    assert AcademicProfile.query.filter_by(student_id=student.id).count() == 1
