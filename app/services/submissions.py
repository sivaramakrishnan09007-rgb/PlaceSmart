"""Student submissions: certificates and co-curricular activities.

Each submission always has three parts, and they must succeed or fail together:

1. the proof document (validated and stored by :mod:`app.services.storage`),
2. the metadata row (certificate / activity), and
3. the audit entry.

Everything lands in ``pending`` state — a Placement Incharge makes the decision
later via :mod:`app.services.verification`. Approved rows are locked and cannot
be removed by the student because they already count towards the score.
"""

from flask import current_app

from app.extensions import db
from app.models.activity import Activity
from app.models.audit import AuditLog
from app.models.certificate import Certificate
from app.models.enums import ActivityType, CertificateType, ReviewStatus, UploadKind
from app.services import storage


def _proof_extensions():
    return current_app.config["PROOF_EXTENSIONS"]


# ---------------------------------------------------------------------------
# Certificates
# ---------------------------------------------------------------------------
def submit_certificate(
    student,
    *,
    cert_type,
    title,
    issuer=None,
    issued_on=None,
    credential_id=None,
    proof_file=None,
    request=None,
) -> tuple[Certificate | None, str | None]:
    upload, error = storage.save_upload(
        proof_file,
        kind=UploadKind.CERTIFICATE,
        allowed_extensions=_proof_extensions(),
        student=student,
        uploaded_by=student.user,
        request=request,
    )
    if error:
        return None, error

    # ``cert_type`` arrives from a WTForms SelectField as the raw enum value
    # ("technical"), so coerce it back to the enum member before it is stored.
    cert_type = CertificateType(cert_type)

    certificate = Certificate(
        student_id=student.id,
        file_id=upload.id,
        cert_type=cert_type,
        title=(title or "").strip(),
        issuer=(issuer or "").strip() or None,
        issued_on=issued_on,
        credential_id=(credential_id or "").strip() or None,
        review_status=ReviewStatus.PENDING,
    )
    db.session.add(certificate)
    db.session.flush()

    db.session.add(
        AuditLog.record(
            action="certificate.submitted",
            entity_type="certificate",
            actor=student.user,
            entity_id=certificate.id,
            after={"title": certificate.title, "type": cert_type.value, "file_id": upload.id},
            request=request,
        )
    )
    db.session.commit()
    return certificate, None


def delete_certificate(certificate: Certificate, *, request=None) -> tuple[bool, str | None]:
    if certificate.review_status == ReviewStatus.APPROVED:
        return False, "Approved certificates are locked and cannot be removed."
    upload = certificate.file
    record_id = certificate.id
    db.session.add(
        AuditLog.record(
            action="certificate.withdrawn",
            entity_type="certificate",
            actor=certificate.student.user,
            entity_id=record_id,
            before={"title": certificate.title, "status": certificate.review_status.value},
            request=request,
        )
    )
    db.session.delete(certificate)
    db.session.flush()
    storage.remove_upload(upload)
    db.session.commit()
    return True, None


# ---------------------------------------------------------------------------
# Activities
# ---------------------------------------------------------------------------
def submit_activity(
    student,
    *,
    activity_type,
    title,
    organization=None,
    description=None,
    event_date=None,
    is_winner=False,
    award_position=None,
    proof_file=None,
    request=None,
) -> tuple[Activity | None, str | None]:
    upload, error = storage.save_upload(
        proof_file,
        kind=UploadKind.ACTIVITY_PROOF,
        allowed_extensions=_proof_extensions(),
        student=student,
        uploaded_by=student.user,
        request=request,
    )
    if error:
        return None, error

    # Same coercion as certificates: the SelectField gives us the raw value.
    activity_type = ActivityType(activity_type)

    activity = Activity(
        student_id=student.id,
        file_id=upload.id,
        activity_type=activity_type,
        title=(title or "").strip(),
        organization=(organization or "").strip() or None,
        description=(description or "").strip() or None,
        event_date=event_date,
        is_winner=bool(is_winner),
        award_position=(award_position or "").strip() or None,
        review_status=ReviewStatus.PENDING,
    )
    db.session.add(activity)
    db.session.flush()

    db.session.add(
        AuditLog.record(
            action="activity.submitted",
            entity_type="activity",
            actor=student.user,
            entity_id=activity.id,
            after={"title": activity.title, "type": activity_type.value, "file_id": upload.id},
            request=request,
        )
    )
    db.session.commit()
    return activity, None


def delete_activity(activity: Activity, *, request=None) -> tuple[bool, str | None]:
    if activity.review_status == ReviewStatus.APPROVED:
        return False, "Approved activities are locked and cannot be removed."
    upload = activity.file
    record_id = activity.id
    db.session.add(
        AuditLog.record(
            action="activity.withdrawn",
            entity_type="activity",
            actor=activity.student.user,
            entity_id=record_id,
            before={"title": activity.title, "status": activity.review_status.value},
            request=request,
        )
    )
    db.session.delete(activity)
    db.session.flush()
    storage.remove_upload(upload)
    db.session.commit()
    return True, None
