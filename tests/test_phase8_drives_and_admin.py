"""Phase 8 tests: company drives, eligibility, shortlisting, student directory, reports, and admin views."""

from app.models.department import Department
from app.models.drive import CompanyDrive, DriveApplication
from app.models.enums import ApplicationStatus, DriveStatus, EligibilityStatus, Role
from app.models.student import Student
from app.models.user import User
from app.seed import ADMIN_EMAIL, ADMIN_PASSWORD, OFFICER_EMAIL, OFFICER_PASSWORD, STUDENT_PASSWORD
from app.services import drives as drive_service


def _login(client, email, password):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def test_student_drives_eligibility_and_apply(app, client, seed):
    with app.app_context():
        student, target_drive = next(
            (s, d)
            for d in CompanyDrive.query.all()
            for s in Student.query.all()
            if drive_service.evaluate_eligibility(s, d)["eligible"]
        )
        email = student.email
        drive_id = target_drive.id
        company_name = target_drive.company_name
        student_id = student.id

    _login(client, email, STUDENT_PASSWORD)
    resp = client.get("/student/drives")
    assert resp.status_code == 200
    assert company_name.encode() in resp.data

    # Apply to drive
    resp = client.post(f"/student/drives/{drive_id}/apply", follow_redirects=True)
    assert resp.status_code == 200
    assert f"Application submitted to {company_name}".encode() in resp.data

    with app.app_context():
        app_row = DriveApplication.query.filter_by(
            drive_id=drive_id, student_id=student_id
        ).one()
        assert app_row.status == ApplicationStatus.APPLIED
        assert app_row.eligibility_status == EligibilityStatus.ELIGIBLE

    # Withdraw and verify
    resp = client.post(f"/student/drives/{drive_id}/withdraw", follow_redirects=True)
    assert resp.status_code == 200
    assert b"Application withdrawn" in resp.data


def test_ineligible_student_blocked_on_server(app, client, seed):
    with app.app_context():
        # Find a student ineligible for Atlassian Campus
        atlassian = CompanyDrive.query.filter_by(company_name="Atlassian Campus").one()
        target = None
        for s in Student.query.all():
            ev = drive_service.evaluate_eligibility(s, atlassian)
            if not ev["eligible"]:
                target = s
                break
        assert target is not None
        email = target.email
        drive_id = atlassian.id

    _login(client, email, STUDENT_PASSWORD)
    resp = client.post(f"/student/drives/{drive_id}/apply", follow_redirects=True)
    assert resp.status_code == 200
    assert b"Not eligible to apply" in resp.data


def test_officer_drives_shortlist_override_and_export(app, client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)

    # Create a new drive
    resp = client.post(
        "/officer/drives",
        data={
            "company_name": "Acme Robotics",
            "role_title": "Embedded Engineer",
            "job_location": "Chennai",
            "package_lpa": "10.50",
            "status": DriveStatus.OPEN.value,
            "min_cgpa": "7.00",
            "max_active_arrears": "0",
            "require_verified_academics": "y",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Acme Robotics" in resp.data

    with app.app_context():
        drive = CompanyDrive.query.filter_by(company_name="Acme Robotics").one()
        student = Student.query.first()
        drive_id = drive.id
        student_id = student.id

    # Override without reason must fail
    resp = client.post(
        f"/officer/shortlist/{drive_id}/override",
        data={"student_id": student_id, "override_reason": ""},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"written override reason is required" in resp.data

    # Override with written reason succeeds
    resp = client.post(
        f"/officer/shortlist/{drive_id}/override",
        data={
            "student_id": student_id,
            "override_reason": "Won national robotics hackathon",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"shortlisted via documented override" in resp.data

    # Notify & export CSV
    resp = client.post(f"/officer/shortlist/{drive_id}/notify", follow_redirects=True)
    assert resp.status_code == 200
    assert b"Notified 1" in resp.data

    csv_resp = client.get(f"/officer/shortlist/{drive_id}/export")
    assert csv_resp.status_code == 200
    assert csv_resp.mimetype == "text/csv"
    assert b"Won national robotics hackathon" in csv_resp.data


def test_officer_students_profile_and_reports(app, client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)

    resp = client.get("/officer/students")
    assert resp.status_code == 200
    assert b"Student Directory" in resp.data

    with app.app_context():
        student = Student.query.first()
        sid = student.id
        reg = student.register_number

    resp = client.get(f"/officer/students/{sid}")
    assert resp.status_code == 200
    assert reg.encode() in resp.data

    resp = client.get("/officer/reports")
    assert resp.status_code == 200
    assert b"Placement Reports" in resp.data

    csv_resp = client.get("/officer/reports/export")
    assert csv_resp.status_code == 200
    assert csv_resp.mimetype == "text/csv"


def test_admin_departments_officers_and_audit_log(app, client, seed):
    _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)

    # Create department
    resp = client.post(
        "/admin/departments",
        data={
            "code": "AIDS",
            "name": "Artificial Intelligence & Data Science",
            "degree_program": "B.Tech",
            "batch_year": "2027",
            "intake_capacity": "60",
            "is_active": "y",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Department AIDS created" in resp.data

    with app.app_context():
        dept = Department.query.filter_by(code="AIDS").one()
        assert dept.intake_capacity == 60

    # Provision officer account
    resp = client.post(
        "/admin/officers",
        data={
            "email": "incharge.aids@place-smart.edu",
            "password": "Officer@999",
            "is_active": "y",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"incharge.aids@place-smart.edu provisioned" in resp.data

    with app.app_context():
        officer = User.query.filter_by(email="incharge.aids@place-smart.edu").one()
        assert officer.role == Role.OFFICER

    # View audit log
    resp = client.get("/admin/audit-log?action=officer.created")
    assert resp.status_code == 200
    assert b"officer.created" in resp.data


def test_incharge_registration_optional_linkedin_and_ai_resume(app, client, seed):
    # 1. Placement Incharge self-registration
    resp = client.get("/register/incharge")
    assert resp.status_code == 200
    assert b"Placement Incharge Registration" in resp.data

    resp = client.post(
        "/register/incharge",
        data={
            "email": "new.incharge@place-smart.edu",
            "password": "Officer@1234",
            "confirm_password": "Officer@1234",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Placement Incharge account created" in resp.data

    with app.app_context():
        u = User.query.filter_by(email="new.incharge@place-smart.edu").one()
        assert u.role == Role.OFFICER

    client.post("/logout")

    # 2. Optional LinkedIn ID (plain ID or empty accepted on unlocked profile)
    with app.app_context():
        dept = Department.query.filter_by(code="CSE").one()
        dept_id = dept.id

    resp = client.post(
        "/register",
        data={
            "full_name": "LinkedIn Test Student",
            "register_number": "23CSE9999",
            "email": "linkedin.test@place-smart.edu",
            "phone": "9876543210",
            "department": dept_id,
            "batch_year": "2027",
            "password": "Student@1234",
            "confirm_password": "Student@1234",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200

    resp = client.post(
        "/student/profile",
        data={"full_name": "LinkedIn Test Student", "linkedin_url": "aarav-k-dev"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        student = Student.query.filter_by(register_number="23CSE9999").one()
        assert student.linkedin_url == "aarav-k-dev"

    # 3. AI resume analyzer strict JSON schema
    from app.services import resume_ai

    analysis = resume_ai.analyze_resume_text(
        "Skills: Python, SQL, Git, React. Projects: Built a placement portal REST API."
    )
    assert 0 <= analysis["overall_score"] <= 100
    assert set(analysis["section_scores"].keys()) == {
        "skills",
        "projects",
        "experience",
        "formatting_ats",
    }
    assert isinstance(analysis["keywords_found"], list)
    assert isinstance(analysis["missing_keywords"], list)
    assert isinstance(analysis["strengths"], list)
    assert isinstance(analysis["improvements"], list)
    assert isinstance(analysis["summary_feedback"], str)
