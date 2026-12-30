"""Student profile and academic records.

Everything that writes a student's personal/academic data — and the academic
component of the placement score — lives here, so the routes stay thin and the
arithmetic stays testable without HTTP.

Academic component formula (0–100), exactly as shown to students:

    0.60 × CGPA × 10  +  0.20 × semester average  +  0.10 × 10th %
    +  0.10 × 12th %  −  10 × active arrears  −  2 × cleared arrears

Values are always recomputed on the server; the browser never sends a score.
"""

from decimal import Decimal, ROUND_HALF_UP

from app.extensions import db
from app.models.academic import AcademicProfile, SemesterMark
from app.models.audit import AuditLog
from app.models.enums import ReviewStatus
from app.services.accounts import profile_completion_percent

ACADEMIC_FORMULA = (
    "0.60 × CGPA × 10  +  0.20 × semester average  +  0.10 × 10th %  "
    "+  0.10 × 12th %  −  10 × active arrears  −  2 × cleared arrears"
)

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")


def _dec(value) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    return Decimal(str(value))


def _clamp(value: Decimal) -> Decimal:
    return max(Decimal("0"), min(_HUNDRED, value)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def academic_score(profile: "AcademicProfile | None") -> Decimal:
    """The academic component (0–100). ``None`` profile scores 0."""
    if profile is None:
        return Decimal("0")
    raw = (
        Decimal("0.60") * _dec(profile.cgpa) * Decimal("10")
        + Decimal("0.20") * _dec(profile.semester_average)
        + Decimal("0.10") * _dec(profile.tenth_percentage)
        + Decimal("0.10") * _dec(profile.twelfth_percentage)
        - Decimal("10") * _dec(profile.active_arrears)
        - Decimal("2") * _dec(profile.cleared_arrears)
    )
    return _clamp(raw)


def ensure_academic_profile(student) -> AcademicProfile:
    """Return the student's academic profile, creating an empty one if needed."""
    if student.academic_profile is None:
        profile = AcademicProfile(student=student, verification_status=ReviewStatus.PENDING)
        db.session.add(profile)
        db.session.flush()
    return student.academic_profile


def is_academic_locked(profile: AcademicProfile | None) -> bool:
    """Verified academic records are immutable, so the form becomes read-only."""
    return bool(profile is not None and profile.verification_status == ReviewStatus.APPROVED)


def _snapshot(profile: AcademicProfile | None) -> dict:
    if profile is None:
        return {}
    return {
        "cgpa": str(profile.cgpa) if profile.cgpa is not None else None,
        "tenth_percentage": str(profile.tenth_percentage) if profile.tenth_percentage is not None else None,
        "twelfth_percentage": str(profile.twelfth_percentage) if profile.twelfth_percentage is not None else None,
        "active_arrears": profile.active_arrears,
        "cleared_arrears": profile.cleared_arrears,
    }


def save_profile(
    student,
    *,
    full_name,
    phone,
    date_of_birth,
    linkedin_url,
    tenth_percentage,
    twelfth_percentage,
    cgpa,
    active_arrears,
    cleared_arrears,
    request=None,
):
    """Persist the student's personal + academic details.

    Returns ``(True, None)`` on success or ``(False, message)`` when the
    academic record has already been verified. The caller owns the response.
    """
    profile = ensure_academic_profile(student)
    if is_academic_locked(profile):
        return False, (
            "Your academic records have been verified and are read-only. "
            "Contact the placement office to make a correction."
        )

    student.full_name = (full_name or "").strip()
    student.phone = (phone or "").strip() or None
    student.date_of_birth = date_of_birth
    student.linkedin_url = (linkedin_url or "").strip() or None

    profile.tenth_percentage = tenth_percentage
    profile.twelfth_percentage = twelfth_percentage
    profile.cgpa = cgpa
    profile.active_arrears = int(active_arrears or 0)
    profile.cleared_arrears = int(cleared_arrears or 0)

    student.profile_completion = profile_completion_percent(student)
    db.session.add(
        AuditLog.record(
            action="profile.updated",
            entity_type="student",
            actor=student.user,
            entity_id=student.id,
            after=_snapshot(profile),
            request=request,
        )
    )
    db.session.commit()
    return True, None


def save_semester(student, *, semester_no, sgpa, active_arrears, request=None):
    """Create or update one semester's mark.

    Returns ``(mark, None)`` or ``(None, message)`` when the semester has already
    been verified. Re-saving always returns the row to ``pending`` so new data is
    re-checked by the officer.
    """
    mark = SemesterMark.query.filter_by(student_id=student.id, semester_no=semester_no).first()
    if mark is not None and mark.verification_status == ReviewStatus.APPROVED:
        return None, f"Semester {semester_no} has already been verified and is read-only."

    created = mark is None
    if created:
        mark = SemesterMark(student_id=student.id, semester_no=semester_no)
        db.session.add(mark)

    mark.sgpa = sgpa
    mark.active_arrears = int(active_arrears or 0)
    mark.verification_status = ReviewStatus.PENDING
    mark.reviewed_by_id = None
    mark.reviewed_at = None
    mark.remark = None

    db.session.flush()  # assign a primary key before the audit row references it
    mark_id = mark.id
    student.profile_completion = profile_completion_percent(student)
    db.session.add(
        AuditLog.record(
            action="academics.semester_saved",
            entity_type="semester_mark",
            actor=student.user,
            entity_id=mark_id,
            after={"semester_no": semester_no, "sgpa": str(sgpa), "active_arrears": mark.active_arrears},
            request=request,
        )
    )
    db.session.commit()
    return mark, None


def delete_semester(student, mark: SemesterMark, *, request=None):
    """Remove a semester mark. Verified rows cannot be deleted."""
    if mark.verification_status == ReviewStatus.APPROVED:
        return False, "Verified semester records cannot be removed."

    mark_id = mark.id
    semester_no = mark.semester_no
    db.session.delete(mark)
    student.profile_completion = profile_completion_percent(student)
    db.session.add(
        AuditLog.record(
            action="academics.semester_deleted",
            entity_type="semester_mark",
            actor=student.user,
            entity_id=mark_id,
            before={"semester_no": semester_no},
            request=request,
        )
    )
    db.session.commit()
    return True, None
