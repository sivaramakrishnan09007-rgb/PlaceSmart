"""Placement Incharge verification decisions.

A single place decides how certificates, activities, academic profiles and
semester marks change state when an officer approves or rejects them. Two rules
are absolute and enforced here — not in the UI:

1. A rejection **must** carry a reason (stored on the record and in the audit
   log) so the student knows what to fix.
2. Every decision is appended to the audit log with the previous and new state.

The student's own pages only ever *read* these statuses.
"""

from app.extensions import db
from app.models.academic import AcademicProfile, SemesterMark
from app.models.activity import Activity
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.certificate import Certificate
from app.models.enums import ReviewStatus
from app.services import storage

DECISIONS = {"approve": ReviewStatus.APPROVED, "reject": ReviewStatus.REJECTED}


def _apply(record, *, decision, officer, remark, entity_type, status_attr, request):
    """Set the review state on ``record`` and append the audit entry.

    Certificates and activities carry the state on ``review_status``; academic
    profiles and semester marks use ``verification_status``. ``status_attr``
    tells us which one this record has.
    """
    status = DECISIONS.get((decision or "").strip().lower())
    if status is None:
        return False, "Choose either Approve or Reject."

    remark = (remark or "").strip() or None
    if status == ReviewStatus.REJECTED and remark is None:
        return False, "A reason is required when rejecting an entry."

    before = {status_attr: getattr(record, status_attr).value}
    setattr(record, status_attr, status)
    record.reviewed_by_id = officer.id
    record.reviewed_at = utcnow()
    record.remark = remark

    db.session.add(
        AuditLog.record(
            action=f"{entity_type}.{status.value}",
            entity_type=entity_type,
            actor=officer,
            entity_id=record.id,
            before=before,
            after={status_attr: status.value},
            reason=remark,
            request=request,
        )
    )
    db.session.commit()
    return True, None


def review_certificate(certificate: Certificate, *, decision, officer, remark=None, request=None):
    return _apply(
        certificate,
        decision=decision,
        officer=officer,
        remark=remark,
        entity_type="certificate",
        status_attr="review_status",
        request=request,
    )


def review_activity(activity: Activity, *, decision, officer, remark=None, request=None):
    return _apply(
        activity,
        decision=decision,
        officer=officer,
        remark=remark,
        entity_type="activity",
        status_attr="review_status",
        request=request,
    )


def review_academic_profile(profile: AcademicProfile, *, decision, officer, remark=None, request=None):
    return _apply(
        profile,
        decision=decision,
        officer=officer,
        remark=remark,
        entity_type="academic_profile",
        status_attr="verification_status",
        request=request,
    )


def review_semester_mark(mark: SemesterMark, *, decision, officer, remark=None, request=None):
    return _apply(
        mark,
        decision=decision,
        officer=officer,
        remark=remark,
        entity_type="semester_mark",
        status_attr="verification_status",
        request=request,
    )


# ---------------------------------------------------------------------------
# Queue building
# ---------------------------------------------------------------------------
# kind -> (model, review-status attribute name)
TYPES = {
    "certificate": (Certificate, "review_status"),
    "activity": (Activity, "review_status"),
    "academic": (AcademicProfile, "verification_status"),
    "semester": (SemesterMark, "verification_status"),
}


def pending_counts() -> dict:
    """How many items of each kind are waiting for a decision."""
    return {
        kind: model.query.filter_by(**{status_attr: ReviewStatus.PENDING}).count()
        for kind, (model, status_attr) in TYPES.items()
    }


def _file_meta(upload) -> dict:
    return {
        "file": upload,
        "previewable": storage.is_previewable(upload),
        "is_image": storage.is_image(upload),
    }


def _describe_certificate(record) -> dict:
    return {
        "title": record.title,
        "subtitle": f"{record.cert_type.value.replace('_', ' ').title()}"
        + (f" · {record.issuer}" if record.issuer else ""),
        "meta": record.issued_on.strftime("%d %b %Y") if record.issued_on else None,
        **_file_meta(record.file),
    }


def _describe_activity(record) -> dict:
    position = f" · {record.award_position}" if record.award_position else ""
    return {
        "title": record.title,
        "subtitle": record.activity_type.value.replace("_", " ").title()
        + (f" · {record.organization}" if record.organization else "")
        + position,
        "meta": record.event_date.strftime("%d %b %Y") if record.event_date else None,
        **_file_meta(record.file),
    }


def _describe_academic(record) -> dict:
    return {
        "title": f"Academic profile — {record.student.full_name}",
        "subtitle": f"CGPA {record.cgpa} · 10th {record.tenth_percentage}% · "
        f"12th {record.twelfth_percentage}%",
        "meta": f"{record.active_arrears} active / {record.cleared_arrears} cleared arrear(s)",
        **_file_meta(record.marksheet_file),
    }


def _describe_semester(record) -> dict:
    return {
        "title": f"Semester {record.semester_no} — {record.student.full_name}",
        "subtitle": f"SGPA {record.sgpa} · {record.active_arrears} active arrear(s)",
        "meta": f"Academic record · {record.student.register_number}",
        **_file_meta(None),
    }


_DESCRIBERS = {
    "certificate": _describe_certificate,
    "activity": _describe_activity,
    "academic": _describe_academic,
    "semester": _describe_semester,
}


def build_queue(kind: str | None = None) -> list[dict]:
    """Pending items, newest first, optionally filtered to one ``kind``.

    Only the kinds the officer can act on are returned, so the verification
    screen can render a single uniform list.
    """
    kinds = [kind] if kind in TYPES else list(TYPES)
    entries: list[dict] = []
    for key in kinds:
        model, status_attr = TYPES[key]
        records = (
            model.query.filter_by(**{status_attr: ReviewStatus.PENDING})
            .order_by(model.created_at.desc())
            .all()
        )
        for record in records:
            described = _DESCRIBERS[key](record)
            entries.append(
                {
                    "kind": key,
                    "id": record.id,
                    "student": getattr(record, "student", None),
                    "created_at": record.created_at,
                    **described,
                }
            )
    entries.sort(key=lambda e: e["created_at"] or utcnow(), reverse=True)
    return entries


def get_record(kind: str, record_id: int):
    """Fetch a pending-reviewable record by ``kind`` and id, or ``None``."""
    entry = TYPES.get(kind)
    if entry is None:
        return None
    return db.session.get(entry[0], record_id)


def review(kind: str, record, *, decision, officer, remark=None, request=None):
    """Dispatch a decision to the right reviewer for ``kind``."""
    handlers = {
        "certificate": review_certificate,
        "activity": review_activity,
        "academic": review_academic_profile,
        "semester": review_semester_mark,
    }
    handler = handlers.get(kind)
    if handler is None:
        return False, "That item cannot be verified."
    return handler(record, decision=decision, officer=officer, remark=remark, request=request)
