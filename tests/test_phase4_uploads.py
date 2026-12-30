"""Phase 4 acceptance tests: proof uploads & officer verification.

Covers secure upload handling (extension + magic-byte checks, size limit,
storage outside ``static/``), ownership-enforced downloads, the officer
verification queue, the mandatory rejection reason, and the audit trail.

Run with:  python -m pytest
"""

import zipfile
from datetime import date
from io import BytesIO

import pytest

from app.extensions import db
from app.models import (
    Activity,
    AuditLog,
    Certificate,
    Department,
    ReviewStatus,
    Student,
    UploadedFile,
    User,
)
from app.services import storage

STUDENT_EMAIL = "aarav.k@place-smart.edu"
STUDENT_PASSWORD = "Student@12345"
OFFICER_EMAIL = "incharge.cse@place-smart.edu"
OFFICER_PASSWORD = "Officer@12345"

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 64


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _login(client, email, password):
    return client.post(
        "/login", data={"email": email, "password": password}, follow_redirects=False
    )


def _register(client, *, suffix="01", **overrides):
    """Register and sign in a fresh student, returning their email."""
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


def _docx_bytes(*, valid=True):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        if valid:
            archive.writestr("word/document.xml", "<w:document/>")
        else:
            archive.writestr("hello.txt", "not a word document")
    return buffer.getvalue()


def _certificate_payload(**overrides):
    payload = {
        "cert_type": "technical",
        "title": "AWS Certified Cloud Practitioner",
        "issuer": "Amazon Web Services",
        "issued_on": "2026-06-14",
        "credential_id": "AWS-CP-123",
        "proof": (BytesIO(PDF_BYTES), "scan.pdf"),
    }
    payload.update(overrides)
    return payload


def _activity_payload(**overrides):
    payload = {
        "activity_type": "hackathon",
        "title": "Smart India Hackathon",
        "organization": "Ministry of Education",
        "event_date": "2026-08-16",
        "description": "Built a campus services app over 36 hours.",
        "is_winner": "y",
        "award_position": "2nd place",
        "proof": (BytesIO(PDF_BYTES), "proof.pdf"),
    }
    payload.update(overrides)
    return payload


def _upload_certificate(client, **overrides):
    return client.post(
        "/student/certificates",
        data=_certificate_payload(**overrides),
        content_type="multipart/form-data",
        follow_redirects=True,
    )


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------
def test_submission_pages_require_a_signed_in_student(app, client, seed):
    for path in ("/student/certificates", "/student/activities"):
        response = client.get(path)
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    # A Placement Incharge may not use the student zone.
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    assert client.get("/student/certificates").status_code == 403


def test_student_cannot_open_the_verification_queue(app, client, seed):
    _register(client)
    assert client.get("/officer/verifications").status_code == 403


def test_verification_queue_requires_a_signed_in_officer(app, client, seed):
    anonymous = client.get("/officer/verifications")
    assert anonymous.status_code == 302
    assert "/login" in anonymous.headers["Location"]


# ---------------------------------------------------------------------------
# Certificate uploads
# ---------------------------------------------------------------------------
def test_pdf_certificate_upload_is_stored_and_pending(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = _upload_certificate(client)
    assert response.status_code == 200
    assert "awaiting verification" in response.get_data(as_text=True)

    certificate = Certificate.query.filter_by(student_id=student.id).one()
    assert certificate.review_status == ReviewStatus.PENDING
    assert certificate.title == "AWS Certified Cloud Practitioner"

    upload = UploadedFile.query.filter_by(student_id=student.id).one()
    assert upload.kind.value == "certificate"
    assert upload.extension == "pdf"
    assert upload.size_bytes == len(PDF_BYTES)
    assert upload.checksum_sha256
    # The proof is stored outside static/ and never under the original name.
    assert upload.original_name == "scan.pdf"
    assert upload.stored_name != "scan.pdf"
    assert "static" not in upload.relative_path
    assert upload.relative_path.startswith("certificates/")

    import os

    assert os.path.exists(upload.absolute_path(app.config["UPLOAD_DIR"]))

    assert AuditLog.query.filter_by(action="certificate.submitted").count() == 1


@pytest.mark.parametrize(
    "extension,payload",
    [
        ("png", lambda: (BytesIO(PNG_BYTES), "photo.png")),
        ("docx", lambda: (BytesIO(_docx_bytes()), "cert.docx")),
    ],
)
def test_image_and_word_proofs_are_accepted(app, client, seed, extension, payload):
    email = _register(client)
    student = _student_for(email)

    _upload_certificate(client, proof=payload())
    upload = UploadedFile.query.filter_by(student_id=student.id).one()
    assert upload.extension == extension


def test_renamed_file_with_wrong_magic_bytes_is_rejected(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = _upload_certificate(
        client, proof=(BytesIO(b"this is definitely not a pdf"), "scan.pdf")
    )
    assert "does not look like a real PDF file" in response.get_data(as_text=True)
    assert Certificate.query.filter_by(student_id=student.id).count() == 0
    assert UploadedFile.query.filter_by(student_id=student.id).count() == 0


def test_fake_docx_archive_is_rejected(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = _upload_certificate(client, proof=(BytesIO(_docx_bytes(valid=False)), "cert.docx"))
    assert "does not look like a real DOCX file" in response.get_data(as_text=True)
    assert Certificate.query.filter_by(student_id=student.id).count() == 0


def test_unsupported_extension_is_rejected(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = _upload_certificate(client, proof=(BytesIO(PDF_BYTES), "payload.exe"))
    assert "Unsupported file type" in response.get_data(as_text=True)
    assert Certificate.query.filter_by(student_id=student.id).count() == 0


def test_mismatched_content_type_is_rejected(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = _upload_certificate(
        client, proof=(BytesIO(PDF_BYTES), "scan.pdf", "image/png")
    )
    assert "does not match its extension" in response.get_data(as_text=True)
    assert Certificate.query.filter_by(student_id=student.id).count() == 0


def test_certificate_without_a_proof_is_rejected(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = _upload_certificate(client, proof=(BytesIO(b""), ""))
    assert "Choose a file to upload" in response.get_data(as_text=True)
    assert Certificate.query.filter_by(student_id=student.id).count() == 0


def test_oversize_upload_is_refused(app, client, seed, monkeypatch):
    _register(client)
    monkeypatch.setitem(app.config, "MAX_CONTENT_LENGTH", 512)

    response = client.post(
        "/student/certificates",
        data=_certificate_payload(proof=(BytesIO(b"%PDF-1.4\n" + b"x" * 4096), "big.pdf")),
        content_type="multipart/form-data",
    )
    assert response.status_code == 413
    assert "too large" in response.get_data(as_text=True)


def test_validate_upload_reports_the_size_limit(app):
    """The service enforces the byte ceiling even if the request limit is raised."""
    from werkzeug.datastructures import FileStorage

    file_storage = FileStorage(stream=BytesIO(PDF_BYTES), filename="scan.pdf", content_type="application/pdf")
    _data, _ext, error = storage.validate_upload(
        file_storage, allowed_extensions={"pdf"}, max_bytes=4
    )
    assert error is not None and "too large" in error.lower()


# ---------------------------------------------------------------------------
# Activity uploads
# ---------------------------------------------------------------------------
def test_activity_upload_is_stored_and_pending(app, client, seed):
    email = _register(client)
    student = _student_for(email)

    response = client.post(
        "/student/activities",
        data=_activity_payload(),
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "awaiting verification" in response.get_data(as_text=True)

    activity = Activity.query.filter_by(student_id=student.id).one()
    assert activity.review_status == ReviewStatus.PENDING
    assert activity.is_winner is True
    assert activity.award_position == "2nd place"
    assert activity.file is not None

    assert AuditLog.query.filter_by(action="activity.submitted").count() == 1


# ---------------------------------------------------------------------------
# Officer verification decisions
# ---------------------------------------------------------------------------
def _pending_certificate():
    return Certificate.query.filter_by(review_status=ReviewStatus.PENDING).first()


def test_officer_queue_lists_pending_seed_items(app, client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    response = client.get("/officer/verifications")
    assert response.status_code == 200

    body = response.get_data(as_text=True)
    pending = _pending_certificate()
    assert pending is not None
    assert pending.title in body
    assert "Verification queue" in body


def test_rejection_without_a_reason_is_refused(app, client, seed):
    certificate = _pending_certificate()
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)

    response = client.post(
        f"/officer/verifications/certificate/{certificate.id}",
        data={"decision": "reject", "remark": "   "},
        follow_redirects=True,
    )
    assert "reason is required" in response.get_data(as_text=True)

    db.session.refresh(certificate)
    assert certificate.review_status == ReviewStatus.PENDING
    assert AuditLog.query.filter_by(action="certificate.rejected").count() == 0


def test_officer_can_approve_a_certificate(app, client, seed):
    certificate = _pending_certificate()
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)

    response = client.post(
        f"/officer/verifications/certificate/{certificate.id}",
        data={"decision": "approve", "remark": "Verified against the issuer portal."},
        follow_redirects=True,
    )
    assert response.status_code == 200

    db.session.refresh(certificate)
    assert certificate.review_status == ReviewStatus.APPROVED
    assert certificate.reviewed_by_id is not None
    assert certificate.reviewed_at is not None

    audit = AuditLog.query.filter_by(action="certificate.approved").one()
    assert audit.entity_id == certificate.id
    assert audit.before == {"review_status": "pending"}
    assert audit.after == {"review_status": "approved"}


def test_rejected_entry_shows_its_reason_to_the_student(app, client, seed):
    email = _register(client, suffix="55")
    _upload_certificate(client)
    student = _student_for(email)
    certificate = Certificate.query.filter_by(student_id=student.id).one()

    client.post("/logout")
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    client.post(
        f"/officer/verifications/certificate/{certificate.id}",
        data={"decision": "reject", "remark": "The scan is illegible, please re-upload."},
        follow_redirects=True,
    )
    db.session.refresh(certificate)
    assert certificate.review_status == ReviewStatus.REJECTED
    assert certificate.remark == "The scan is illegible, please re-upload."
    assert AuditLog.query.filter_by(action="certificate.rejected").count() == 1

    client.post("/logout")
    _login(client, email, STUDENT_PASSWORD)
    body = client.get("/student/certificates").get_data(as_text=True)
    assert "The scan is illegible, please re-upload." in body


def test_decision_on_an_unknown_record_is_a_404(app, client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    response = client.post(
        "/officer/verifications/certificate/999999",
        data={"decision": "approve"},
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Download ownership
# ---------------------------------------------------------------------------
def test_owner_can_download_their_upload(app, client, seed):
    email = _register(client)
    student = _student_for(email)
    _upload_certificate(client)
    upload = UploadedFile.query.filter_by(student_id=student.id).one()

    response = client.get(f"/files/{upload.id}")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.get_data() == PDF_BYTES


def test_another_student_cannot_download_someone_elses_upload(app, client, seed):
    _register(client, suffix="01")
    first = _student_for("new.student01@place-smart.edu")
    _upload_certificate(client)
    upload = UploadedFile.query.filter_by(student_id=first.id).one()
    client.post("/logout")

    _register(client, suffix="02")
    response = client.get(f"/files/{upload.id}")
    assert response.status_code == 403


def test_officer_can_download_any_upload(app, client, seed):
    email = _register(client)
    student = _student_for(email)
    _upload_certificate(client)
    upload = UploadedFile.query.filter_by(student_id=student.id).one()
    client.post("/logout")

    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    response = client.get(f"/files/{upload.id}")
    assert response.status_code == 200


def test_anonymous_download_redirects_to_login(app, client, seed):
    email = _register(client)
    student = _student_for(email)
    _upload_certificate(client)
    upload = UploadedFile.query.filter_by(student_id=student.id).one()
    client.post("/logout")

    response = client.get(f"/files/{upload.id}")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


# ---------------------------------------------------------------------------
# Withdrawal rules
# ---------------------------------------------------------------------------
def test_student_can_withdraw_a_pending_certificate(app, client, seed):
    email = _register(client)
    student = _student_for(email)
    _upload_certificate(client)
    certificate = Certificate.query.filter_by(student_id=student.id).one()
    upload = UploadedFile.query.filter_by(student_id=student.id).one()

    response = client.post(
        f"/student/certificates/{certificate.id}/delete", follow_redirects=True
    )
    assert response.status_code == 200
    assert db.session.get(Certificate, certificate.id) is None
    # The proof row is removed together with the certificate.
    assert db.session.get(UploadedFile, upload.id) is None
    assert AuditLog.query.filter_by(action="certificate.withdrawn").count() == 1


def test_approved_certificate_cannot_be_withdrawn(app, client, seed):
    _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    student = _student_for(STUDENT_EMAIL)
    certificate = Certificate.query.filter_by(
        student_id=student.id, review_status=ReviewStatus.APPROVED
    ).first()
    assert certificate is not None

    response = client.post(
        f"/student/certificates/{certificate.id}/delete", follow_redirects=True
    )
    assert "locked" in response.get_data(as_text=True)
    assert db.session.get(Certificate, certificate.id) is not None
