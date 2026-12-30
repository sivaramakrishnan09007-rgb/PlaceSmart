"""Phase 5 acceptance tests: resume upload, parsing, ATS checklist and versions.

Covers the secure resume upload path (PDF/DOCX only), server-side text
extraction, whole-token skill recognition, section parsing, the ATS checklist,
the version lifecycle (pending -> confirmed -> superseded, discard), the
student-locked confirmed version, the officer feedback screen and the audit
trail.

Run with:  python -m pytest
"""

import os
import zipfile
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest

from app.extensions import db
from app.models import (
    AuditLog,
    Department,
    Resume,
    ResumeInternship,
    ResumeProject,
    ResumeSkill,
    ResumeStatus,
    Skill,
    UploadedFile,
    User,
    utcnow,
)
from app.services import resumes as resume_service

STUDENT_PASSWORD = "Student@12345"
SEED_STUDENT_EMAIL = "aarav.k@place-smart.edu"
OFFICER_EMAIL = "incharge.cse@place-smart.edu"
OFFICER_PASSWORD = "Officer@12345"

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"

# A realistic one-line-per-entry resume used by the parser tests.
RESUME_LINES = [
    "Aarav Kulkarni",
    "aarav.k@place-smart.edu | +91 98765 43210",
    "Education",
    "B.Tech Computer Science, Place Smart University, CGPA 8.40",
    "Skills",
    "Python, SQL, Flask, Docker, Git, MySQL, REST API, Data Structures",
    "Projects",
    "Placement Analytics Dashboard — web dashboard that cut report time by 40%",
    "Campus Chatbot — Flask bot that answers student queries",
    "Internships",
    "Infosys — Software Engineering Intern (3 months)",
    "Experience",
    "Freelance Web Support (7 months)",
]

# Long enough (150+ words) to satisfy the length check and rich enough to pass
# every other ATS rule — used by the resume-score unit test.
FULL_RESUME_TEXT = (
    "Aarav Kulkarni aarav.k@place-smart.edu +91 98765 43210\n"
    "B.Tech Computer Science, Place Smart University, CGPA 8.40\n"
    "Skills Python SQL Flask Docker Git MySQL REST API\n"
    "Projects: Analytics Dashboard reduced reporting time by 40%\n"
    "Internships: Infosys Software Engineering Intern three months\n"
    + ("Delivered reliable services and documented the work for the team. " * 40)
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _login(client, email, password):
    return client.post(
        "/login", data={"email": email, "password": password}, follow_redirects=False
    )


def _register(client, *, suffix="01", **overrides):
    department = Department.query.first()
    payload = {
        "full_name": f"New Student {suffix}",
        "register_number": f"23CSE9{suffix}",
        "email": f"new.student{suffix}@place-smart.edu",
        "phone": "9876543210",
        "department": department.id,
        "batch_year": date.today().year,
        "date_of_birth": "2004-05-10",
        "password": STUDENT_PASSWORD,
        "confirm_password": STUDENT_PASSWORD,
    }
    payload.update(overrides)
    response = client.post("/register", data=payload, follow_redirects=False)
    assert response.status_code == 302
    return payload["email"]


def _student_for(email):
    """``Student.email`` is a derived property, so resolve through ``User``."""
    return User.query.filter_by(email=email).one().student


def _docx_bytes(paragraphs):
    """A real DOCX (openable by python-docx), not just a fake zip."""
    from docx import Document

    buffer = BytesIO()
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    document.save(buffer)
    return buffer.getvalue()


def _pdf_bytes(lines):
    """A real, text-based PDF that pdfplumber can extract."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    _, height = A4
    y = height - 48
    for line in lines:
        pdf.drawString(40, y, line)
        y -= 16
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _upload(client, *, data, filename, content_type=None):
    part = (BytesIO(data), filename) if content_type is None else (BytesIO(data), filename, content_type)
    return client.post(
        "/student/resume/upload",
        data={"document": part},
        content_type="multipart/form-data",
        follow_redirects=True,
    )


def _upload_resume(client, paragraphs=None):
    """Upload the standard parsed resume and return the created ``Resume``."""
    return _upload(
        client,
        data=_docx_bytes(paragraphs or RESUME_LINES),
        filename="resume.docx",
    )


def _build_scored_resume(student, *, raw_text, skills=0, projects=0, internships=0):
    resume = Resume(
        student_id=student.id,
        version=1,
        status=ResumeStatus.CONFIRMED,
        raw_text=raw_text,
        confirmed_at=utcnow(),
    )
    db.session.add(resume)
    db.session.flush()
    picked = Skill.query.filter_by(is_active=True).order_by(Skill.id).limit(skills).all()
    for skill in picked:
        db.session.add(ResumeSkill(resume_id=resume.id, skill_id=skill.id, confidence=1.0))
    for index in range(projects):
        db.session.add(ResumeProject(resume_id=resume.id, title=f"Project {index}"))
    for index in range(internships):
        db.session.add(ResumeInternship(resume_id=resume.id, company=f"Company {index}", months=2))
    db.session.flush()
    resume.recount()
    db.session.commit()
    return resume


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------
def test_resume_page_requires_a_signed_in_student(app, client, seed):
    anonymous = client.get("/student/resume")
    assert anonymous.status_code == 302
    assert "/login" in anonymous.headers["Location"]

    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    assert client.get("/student/resume").status_code == 403


def test_resume_review_page_requires_an_officer(app, client, seed):
    anonymous = client.get("/officer/resumes")
    assert anonymous.status_code == 302
    assert "/login" in anonymous.headers["Location"]

    _register(client)
    assert client.get("/officer/resumes").status_code == 403


# ---------------------------------------------------------------------------
# Uploads: accepted formats
# ---------------------------------------------------------------------------
def test_docx_upload_is_parsed_and_pending(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = _upload_resume(client)
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "analysed" in body and "skill(s) detected" in body

    resume = Resume.query.filter_by(student_id=student.id).one()
    assert resume.status == ResumeStatus.PENDING_REVIEW
    assert resume.version == 1
    assert resume.skill_count >= 8
    assert resume.project_count == 2
    assert resume.internship_count == 1

    detected = {row.skill.name for row in resume.skills}
    assert {"Python", "SQL", "Flask", "Docker", "Git", "MySQL"} <= detected

    upload = UploadedFile.query.filter_by(student_id=student.id).one()
    assert upload.kind.value == "resume"
    assert upload.extension == "docx"
    assert upload.relative_path.startswith("resumes/")
    assert "static" not in upload.relative_path
    assert os.path.exists(upload.absolute_path(app.config["UPLOAD_DIR"]))

    assert AuditLog.query.filter_by(action="resume.uploaded").count() == 1


def test_pdf_upload_extracts_text_and_skills(app, client, seed):
    _register(client)
    response = _upload(
        client,
        data=_pdf_bytes(
            [
                "Ishita Rao",
                "ishita.r@place-smart.edu",
                "Built services with JavaScript and Node.js plus React.",
            ]
        ),
        filename="resume.pdf",
    )
    assert response.status_code == 200

    resume = Resume.query.order_by(Resume.id.desc()).first()
    assert resume is not None and resume.raw_text
    detected = {row.skill.name for row in resume.skills}
    assert "JavaScript" in detected
    assert "React" in detected


def test_pdf_empty_text_is_flagged_as_unreadable(app, client, seed):
    """A minimal (image-only style) PDF extracts nothing and warns the student."""
    _register(client)
    response = _upload(client, data=PDF_BYTES, filename="scan.pdf")

    assert "could not read any text" in response.get_data(as_text=True)
    resume = Resume.query.order_by(Resume.id.desc()).first()
    assert resume is not None
    assert resume.raw_text is None
    assert resume.skill_count == 0


# ---------------------------------------------------------------------------
# Uploads: rejected formats
# ---------------------------------------------------------------------------
def test_fake_pdf_is_rejected(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = _upload(client, data=b"this is not a pdf", filename="resume.pdf")
    assert "does not look like a real PDF file" in response.get_data(as_text=True)
    assert Resume.query.filter_by(student_id=student.id).count() == 0


def test_unsupported_extension_is_rejected(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = _upload(client, data=PDF_BYTES, filename="resume.exe")
    assert "Unsupported file type" in response.get_data(as_text=True)
    assert Resume.query.filter_by(student_id=student.id).count() == 0


def test_invalid_docx_archive_is_rejected(app, client, seed):
    """A zip that is not a Word document fails the OOXML check."""
    email = _register(client)
    student = _student_for(email)

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("hello.txt", "not a word document")
    response = _upload(client, data=buffer.getvalue(), filename="resume.docx")
    assert "does not look like a real DOCX file" in response.get_data(as_text=True)
    assert Resume.query.filter_by(student_id=student.id).count() == 0


def test_oversize_upload_is_refused(app, client, seed, monkeypatch):
    _register(client)
    monkeypatch.setitem(app.config, "MAX_CONTENT_LENGTH", 512)

    response = client.post(
        "/student/resume/upload",
        data={"document": (BytesIO(b"%PDF-1.4\n" + b"x" * 4096), "big.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 413
    assert "too large" in response.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Parsing internals
# ---------------------------------------------------------------------------
def test_skill_recognition_is_whole_token(app, seed):
    names = {
        item["skill"].name
        for item in resume_service.extract_skills(
            "Built the interface with JavaScript and Node.js on the server."
        )
    }
    assert "JavaScript" in names
    assert "Node.js" in names
    # "Java" must not be pulled out of "JavaScript".
    assert "Java" not in names


def test_parse_resume_extracts_sections_and_months(app, seed):
    text = "\n".join(
        [
            "Projects",
            "Campus Chatbot — Flask bot for student queries",
            "Internships",
            "Infosys — Software Engineering Intern (Jan 2024 - Mar 2024)",
            "Experience",
            "Freelance Web Support (7 months)",
        ]
    )
    parsed = resume_service.parse_resume(text)

    assert [p["title"] for p in parsed["projects"]] == ["Campus Chatbot"]
    assert parsed["internships"][0]["company"] == "Infosys"
    assert parsed["internships"][0]["months"] == 3
    assert parsed["experiences"][0]["organization"] == "Freelance Web Support (7 months)"
    assert parsed["experiences"][0]["months"] == 7


def test_ats_checklist_flags_missing_content(app, seed):
    checks = resume_service.ats_checklist(
        "", skills=[], projects=[], internships=[], experiences=[]
    )
    failed = {item["key"] for item in checks if not item["passed"]}
    assert "readable" in failed
    assert "contact" in failed
    assert "skills" in failed


# ---------------------------------------------------------------------------
# Resume score
# ---------------------------------------------------------------------------
def test_resume_score_is_zero_without_a_resume(app, seed):
    assert resume_service.resume_score(None) == Decimal("0")


def test_resume_score_reaches_one_hundred_when_everything_is_present(app, client, seed):
    _register(client)
    student = _student_for("new.student01@place-smart.edu")

    resume = _build_scored_resume(
        student, raw_text=FULL_RESUME_TEXT, skills=12, projects=3, internships=2
    )
    assert resume_service.resume_score(resume) == Decimal("100.00")


def test_resume_score_caps_the_components(app, client, seed):
    _register(client)
    student = _student_for("new.student01@place-smart.edu")

    # More than the caps: 15 skills / 5 projects / 4 internships must not exceed
    # the component maxima (40 + 25 + 20) plus the checklist 15.
    resume = _build_scored_resume(
        student, raw_text=FULL_RESUME_TEXT, skills=15, projects=5, internships=4
    )
    assert resume_service.resume_score(resume) == Decimal("100.00")


def test_resume_score_skills_only(app, client, seed):
    _register(client)
    student = _student_for("new.student01@place-smart.edu")

    resume = _build_scored_resume(student, raw_text="", skills=12, projects=0, internships=0)
    # 40 (full skills) + 15 × (1 of 8 checks passed) = 41.875 -> 41.88
    assert resume_service.resume_score(resume) == Decimal("41.88")


# ---------------------------------------------------------------------------
# Version lifecycle
# ---------------------------------------------------------------------------
def test_second_upload_creates_a_new_version(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    _upload_resume(client)
    _upload_resume(client)

    versions = sorted(r.version for r in Resume.query.filter_by(student_id=student.id))
    assert versions == [1, 2]


def test_confirm_supersedes_the_previous_version(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    _upload_resume(client)
    first = Resume.query.filter_by(student_id=student.id, version=1).one()
    client.post(f"/student/resume/{first.id}/confirm", follow_redirects=True)
    db.session.refresh(first)
    assert first.status == ResumeStatus.CONFIRMED

    _upload_resume(client)
    second = Resume.query.filter_by(student_id=student.id, version=2).one()
    response = client.post(f"/student/resume/{second.id}/confirm", follow_redirects=True)
    assert "now feeds your Resume score" in response.get_data(as_text=True)

    db.session.refresh(first)
    db.session.refresh(second)
    assert second.status == ResumeStatus.CONFIRMED
    assert first.status == ResumeStatus.SUPERSEDED
    assert AuditLog.query.filter_by(action="resume.confirmed").count() == 2


def test_confirmed_version_is_locked(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    _upload_resume(client)
    resume = Resume.query.filter_by(student_id=student.id).one()
    client.post(f"/student/resume/{resume.id}/confirm", follow_redirects=True)
    db.session.refresh(resume)
    assert resume.is_confirmed

    taken = {row.skill_id for row in resume.skills}
    spare = Skill.query.filter(~Skill.id.in_(taken), Skill.is_active.is_(True)).first()
    before = resume.skill_count

    add = client.post(
        f"/student/resume/{resume.id}/skills",
        data={"skill": spare.id},
        follow_redirects=True,
    )
    assert "locked" in add.get_data(as_text=True)

    discard = client.post(f"/student/resume/{resume.id}/discard", follow_redirects=True)
    assert "cannot be removed" in discard.get_data(as_text=True)

    row = resume.skills[0]
    remove = client.post(f"/student/resume/skills/{row.id}/delete", follow_redirects=True)
    assert "locked" in remove.get_data(as_text=True)

    db.session.refresh(resume)
    assert Resume.query.filter_by(student_id=student.id).count() == 1
    assert resume.skill_count == before


def test_discard_removes_the_version_and_its_file(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    _upload_resume(client)
    resume = Resume.query.filter_by(student_id=student.id).one()
    upload = UploadedFile.query.filter_by(student_id=student.id).one()
    path = upload.absolute_path(app.config["UPLOAD_DIR"])
    resume_id, upload_id = resume.id, upload.id
    assert os.path.exists(path)

    response = client.post(f"/student/resume/{resume_id}/discard", follow_redirects=True)
    assert "version removed" in response.get_data(as_text=True)

    assert db.session.get(Resume, resume_id) is None
    assert db.session.get(UploadedFile, upload_id) is None
    assert not os.path.exists(path)
    assert AuditLog.query.filter_by(action="resume.discarded").count() == 1


def test_student_can_add_and_remove_a_skill_on_a_pending_version(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    _upload_resume(client)
    resume = Resume.query.filter_by(student_id=student.id).one()
    taken = {row.skill_id for row in resume.skills}
    spare = Skill.query.filter(~Skill.id.in_(taken), Skill.is_active.is_(True)).first()
    before = resume.skill_count

    add = client.post(
        f"/student/resume/{resume.id}/skills",
        data={"skill": spare.id},
        follow_redirects=True,
    )
    assert "Skill added" in add.get_data(as_text=True)
    db.session.refresh(resume)
    assert resume.skill_count == before + 1
    assert AuditLog.query.filter_by(action="resume.skill_added").count() == 1

    row = ResumeSkill.query.filter_by(resume_id=resume.id, skill_id=spare.id).one()
    remove = client.post(f"/student/resume/skills/{row.id}/delete", follow_redirects=True)
    assert "Skill removed" in remove.get_data(as_text=True)
    db.session.refresh(resume)
    assert resume.skill_count == before
    assert AuditLog.query.filter_by(action="resume.skill_removed").count() == 1


def test_student_cannot_touch_another_students_resume(app, client, seed):
    _register(client, suffix="01")
    _upload_resume(client)
    resume = Resume.query.order_by(Resume.id.desc()).first()
    resume_id = resume.id
    client.post("/logout")

    _register(client, suffix="02")
    assert client.get(f"/student/resume?version={resume_id}").status_code == 404
    assert client.post(f"/student/resume/{resume_id}/confirm").status_code == 404
    assert client.post(f"/student/resume/{resume_id}/discard").status_code == 404


# ---------------------------------------------------------------------------
# Officer review
# ---------------------------------------------------------------------------
def test_officer_resume_page_lists_resumes(app, client, seed):
    _register(client)
    _upload_resume(client)
    client.post("/logout")

    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    response = client.get("/officer/resumes")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Resume review" in body
    assert "New Student 01" in body


def test_officer_feedback_is_shown_back_to_the_student(app, client, seed):
    email = _register(client)
    _upload_resume(client)
    resume = Resume.query.order_by(Resume.id.desc()).first()
    resume_id = resume.id
    client.post("/logout")

    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    response = client.post(
        f"/officer/resumes/{resume_id}/feedback",
        data={"remark": "Add a quantified achievement to the projects section."},
        follow_redirects=True,
    )
    assert response.status_code == 200

    db.session.refresh(resume)
    assert resume.officer_remark == "Add a quantified achievement to the projects section."
    assert resume.reviewed_by_id is not None
    assert resume.reviewed_at is not None
    assert AuditLog.query.filter_by(action="resume.feedback").count() == 1

    client.post("/logout")
    _login(client, email, STUDENT_PASSWORD)
    body = client.get(f"/student/resume?version={resume_id}").get_data(as_text=True)
    assert "Add a quantified achievement to the projects section." in body


def test_empty_feedback_is_refused(app, client, seed):
    _register(client)
    _upload_resume(client)
    resume = Resume.query.order_by(Resume.id.desc()).first()
    resume_id = resume.id
    client.post("/logout")

    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    response = client.post(
        f"/officer/resumes/{resume_id}/feedback",
        data={"remark": "   "},
        follow_redirects=True,
    )
    assert response.status_code == 200
    db.session.refresh(resume)
    assert resume.officer_remark is None
    assert AuditLog.query.filter_by(action="resume.feedback").count() == 0
