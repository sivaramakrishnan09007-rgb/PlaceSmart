"""Phase 2 acceptance tests: authentication, roles and server-side access control.

Covers sign-in, lockout, registration, password reset, sign-out, role
boundaries and the audit trail. Run with:  python -m pytest
"""

import re
from datetime import date

import pytest

from app.extensions import db
from app.models import AuditLog, Department, PasswordResetToken, Role, Student, User
from app.services import accounts

STUDENT_EMAIL = "aarav.k@place-smart.edu"
STUDENT_PASSWORD = "Student@12345"
OFFICER_EMAIL = "incharge.cse@place-smart.edu"
OFFICER_PASSWORD = "Officer@12345"
ADMIN_EMAIL = "superadmin@place-smart.edu"
ADMIN_PASSWORD = "Admin@12345"


def _login(client, email, password):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=False,
    )


# ---------------------------------------------------------------------------
# Public pages
# ---------------------------------------------------------------------------
def test_landing_page_renders_with_live_counts(app, client, seed):
    root = client.get("/", follow_redirects=False)
    assert root.status_code == 302
    assert root.headers["Location"].endswith("/login")

    response = client.get("/overview")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Smart Student Placement Selection System" in body
    assert "Registered students" in body


def test_login_and_register_pages_render(app, client, seed):
    login_page = client.get("/login")
    assert login_page.status_code == 200
    assert "Student Email" in login_page.get_data(as_text=True)

    incharge_page = client.get("/login/incharge")
    assert incharge_page.status_code == 200
    assert "Incharge Email" in incharge_page.get_data(as_text=True)

    assert client.get("/register").status_code == 200


# ---------------------------------------------------------------------------
# Sign-in
# ---------------------------------------------------------------------------
def test_seeded_student_can_sign_in_and_lands_on_their_dashboard(app, client, seed):
    response = _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/student/dashboard")

    page = client.get("/student/dashboard")
    assert page.status_code == 200
    assert "Aarav" in page.get_data(as_text=True)


def test_officer_and_admin_land_on_their_own_dashboards(app, client, seed):
    officer = _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    assert officer.headers["Location"].endswith("/officer/dashboard")
    client.post("/logout")

    admin = _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    assert admin.headers["Location"].endswith("/admin/dashboard")


def test_wrong_password_is_rejected(app, client, seed):
    response = _login(client, STUDENT_EMAIL, "WrongPassword1")
    assert response.status_code == 200
    assert "Invalid email or password" in response.get_data(as_text=True)


def test_successful_login_is_audited(app, client, seed):
    _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    assert AuditLog.query.filter_by(action="auth.login").count() == 1


def test_account_locks_after_repeated_failures(app, client, seed):
    max_attempts = app.config["LOGIN_MAX_ATTEMPTS"]
    for _ in range(max_attempts):
        _login(client, STUDENT_EMAIL, "WrongPassword1")

    user = User.query.filter_by(email=STUDENT_EMAIL).one()
    assert user.is_locked_now() is True
    assert AuditLog.query.filter_by(action="account.locked").count() == 1

    # Even the correct password is refused while the lock is active.
    response = _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    assert "locked" in response.get_data(as_text=True).lower()


def test_disabled_account_cannot_sign_in(app, client, seed):
    user = User.query.filter_by(email=STUDENT_EMAIL).one()
    user.is_active = False
    db.session.commit()

    response = _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    assert "deactivated" in response.get_data(as_text=True).lower()


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------
def _registration_payload(**overrides):
    department = Department.query.first()
    payload = {
        "full_name": "New Student",
        "register_number": "23CSE9001",
        "email": "new.student@place-smart.edu",
        "phone": "9876543210",
        "department": department.id,
        "batch_year": date.today().year,
        "date_of_birth": "2004-05-10",
        "password": "Student@12345",
        "confirm_password": "Student@12345",
    }
    payload.update(overrides)
    return payload


def test_registration_creates_account_and_signs_in(app, client, seed):
    before = Student.query.count()
    response = client.post("/register", data=_registration_payload(), follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/student/dashboard")
    assert Student.query.count() == before + 1

    student = Student.query.filter_by(register_number="23CSE9001").one()
    assert student.profile_completion > 0
    assert student.user.check_password("Student@12345")
    assert AuditLog.query.filter_by(action="account.register").count() == 1


def test_registration_rejects_duplicate_email(app, client, seed):
    response = client.post(
        "/register", data=_registration_payload(email=STUDENT_EMAIL), follow_redirects=False
    )
    assert response.status_code == 200
    assert "already exists" in response.get_data(as_text=True)


def test_registration_rejects_duplicate_register_number(app, client, seed):
    existing = Student.query.first()
    response = client.post(
        "/register",
        data=_registration_payload(register_number=existing.register_number, email="fresh@place-smart.edu"),
        follow_redirects=False,
    )
    assert response.status_code == 200
    assert "already registered" in response.get_data(as_text=True)


def test_registration_enforces_password_policy(app, client, seed):
    response = client.post(
        "/register",
        data=_registration_payload(password="weak", confirm_password="weak"),
        follow_redirects=False,
    )
    assert response.status_code == 200
    assert "at least 8" in response.get_data(as_text=True)


def test_registration_rejects_mismatched_passwords(app, client, seed):
    response = client.post(
        "/register",
        data=_registration_payload(confirm_password="Different@123"),
        follow_redirects=False,
    )
    assert response.status_code == 200
    assert "do not match" in response.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Role and ownership enforcement
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/student/dashboard", "/officer/dashboard", "/admin/dashboard"])
def test_anonymous_users_are_sent_to_login(app, client, path):
    response = client.get(path)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_student_cannot_open_officer_or_admin_areas(app, client, seed):
    _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    assert client.get("/officer/dashboard").status_code == 403
    assert client.get("/admin/dashboard").status_code == 403


def test_officer_cannot_open_student_or_admin_areas(app, client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    assert client.get("/student/dashboard").status_code == 403
    assert client.get("/admin/dashboard").status_code == 403


def test_admin_cannot_open_operational_areas(app, client, seed):
    _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    assert client.get("/student/dashboard").status_code == 403
    assert client.get("/officer/dashboard").status_code == 403


def test_dashboard_redirects_each_role_home(app, client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    response = client.get("/dashboard")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/officer/dashboard")


def test_unsafe_next_url_is_ignored(app, client, seed):
    response = client.post(
        "/login?next=https://evil.example.com/steal",
        data={"email": STUDENT_EMAIL, "password": STUDENT_PASSWORD},
        follow_redirects=False,
    )
    assert response.headers["Location"].endswith("/student/dashboard")


def test_sign_out_clears_the_session(app, client, seed):
    _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    client.post("/logout")
    response = client.get("/student/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


# ---------------------------------------------------------------------------
# Password reset
# ---------------------------------------------------------------------------
def test_password_reset_end_to_end(app, client, seed):
    response = client.post("/forgot-password", data={"email": STUDENT_EMAIL})
    assert response.status_code == 200
    link = re.search(r"/reset-password/([A-Za-z0-9_\-]+)", response.get_data(as_text=True))
    assert link, "the development reset link should be exposed in the testing config"
    token = link.group(1)

    # Only the digest is stored.
    assert PasswordResetToken.query.filter_by(token_hash=accounts.hash_reset_token(token)).count() == 1

    page = client.get(f"/reset-password/{token}")
    assert page.status_code == 200

    posted = client.post(
        f"/reset-password/{token}",
        data={"password": "Brand@New99", "confirm_password": "Brand@New99"},
        follow_redirects=False,
    )
    assert posted.status_code == 302
    assert posted.headers["Location"].endswith("/login")

    assert _login(client, STUDENT_EMAIL, "Brand@New99").headers["Location"].endswith("/student/dashboard")
    assert AuditLog.query.filter_by(action="password.reset").count() == 1


def test_reset_token_is_single_use(app, client, seed):
    response = client.post("/forgot-password", data={"email": STUDENT_EMAIL})
    token = re.search(r"/reset-password/([A-Za-z0-9_\-]+)", response.get_data(as_text=True)).group(1)

    client.post(
        f"/reset-password/{token}",
        data={"password": "Brand@New99", "confirm_password": "Brand@New99"},
    )
    again = client.post(
        f"/reset-password/{token}",
        data={"password": "Another@New11", "confirm_password": "Another@New11"},
    )
    assert "invalid or has expired" in again.get_data(as_text=True)


def test_forgot_password_does_not_reveal_unknown_emails(app, client, seed):
    response = client.post("/forgot-password", data={"email": "nobody@place-smart.edu"})
    assert response.status_code == 200
    assert "If that email is registered" in response.get_data(as_text=True)
    assert PasswordResetToken.query.count() == 0


def test_issuing_a_new_token_invalidates_the_old_one(app, client, seed):
    first = client.post("/forgot-password", data={"email": STUDENT_EMAIL})
    first_token = re.search(r"/reset-password/([A-Za-z0-9_\-]+)", first.get_data(as_text=True)).group(1)

    second = client.post("/forgot-password", data={"email": STUDENT_EMAIL})
    second_token = re.search(r"/reset-password/([A-Za-z0-9_\-]+)", second.get_data(as_text=True)).group(1)
    assert first_token != second_token

    stale = client.get(f"/reset-password/{first_token}")
    stale_post = client.post(
        f"/reset-password/{first_token}",
        data={"password": "Brand@New99", "confirm_password": "Brand@New99"},
    )
    assert stale.status_code == 200
    assert "invalid or has expired" in stale_post.get_data(as_text=True)
