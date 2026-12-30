"""Company drives, server-side eligibility evaluation, ranking and shortlisting.

Eligibility is evaluated exclusively on the server against verified academic
data and confirmed resume skills. Every rule outcome is recorded verbatim so
students see exact reasons when they are not eligible. Shortlisting and
selection remain human decisions, and any override requires a written reason.
"""

from decimal import ROUND_HALF_UP, Decimal

from app.extensions import db
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.department import Department
from app.models.drive import CompanyDrive, DriveApplication, DriveSkill
from app.models.enums import (
    ApplicationStatus,
    DriveStatus,
    EligibilityStatus,
    ReviewStatus,
)
from app.models.scoring import ScoreWeightVersion
from app.models.skill import Skill
from app.services import notifications, scoring

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")


def _q2(value: Decimal) -> Decimal:
    return Decimal(value).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def skill_match_for(student, drive: CompanyDrive) -> tuple[Decimal, list[str], list[str]]:
    """Return (match_pct, matched_skill_names, missing_skill_names)."""
    required_skills = [ds.skill for ds in drive.required_skills if ds.skill is not None]
    if not required_skills:
        return Decimal("100.00"), [], []

    resume = scoring.confirmed_resume(student)
    if resume is None:
        return Decimal("0.00"), [], [s.name for s in required_skills]

    student_skill_ids = {rs.skill_id for rs in resume.skills}
    matched = [s.name for s in required_skills if s.id in student_skill_ids]
    missing = [s.name for s in required_skills if s.id not in student_skill_ids]
    pct = _q2(Decimal(len(matched)) * _HUNDRED / Decimal(len(required_skills)))
    return pct, matched, missing


def evaluate_eligibility(student, drive: CompanyDrive) -> dict:
    """Evaluate all drive criteria for ``student`` on the server."""
    academic = student.academic_profile
    rules: list[dict] = []

    if drive.require_verified_academics:
        passed = academic is not None and academic.verification_status == ReviewStatus.APPROVED
        actual = academic.verification_status.value if academic else "not submitted"
        rules.append(
            {
                "code": "verified_academics",
                "label": "Verified Academics",
                "required": "Approved",
                "actual": actual,
                "passed": passed,
                "message": (
                    "Academic profile is verified."
                    if passed
                    else f"Verified academic profile required (current status: {actual})."
                ),
            }
        )

    if drive.allowed_department_ids:
        passed = drive.allows_department(student.department_id)
        allowed_codes = [
            d.code
            for d in Department.query.filter(
                Department.id.in_(drive.allowed_department_ids)
            ).order_by(Department.code)
        ]
        rules.append(
            {
                "code": "department",
                "label": "Eligible Departments",
                "required": ", ".join(allowed_codes),
                "actual": student.department_code,
                "passed": passed,
                "message": (
                    f"Department {student.department_code} is eligible."
                    if passed
                    else f"Open to {', '.join(allowed_codes)} only (your department is {student.department_code})."
                ),
            }
        )

    if drive.min_cgpa is not None:
        req = Decimal(str(drive.min_cgpa))
        actual = Decimal(str(academic.cgpa)) if (academic and academic.cgpa is not None) else None
        passed = actual is not None and actual >= req
        actual_str = f"{actual:.2f}" if actual is not None else "not provided"
        rules.append(
            {
                "code": "min_cgpa",
                "label": "Minimum CGPA",
                "required": f"{req:.2f}",
                "actual": actual_str,
                "passed": passed,
                "message": (
                    f"CGPA {actual_str} meets minimum {req:.2f}."
                    if passed
                    else f"Minimum CGPA {req:.2f} required (your CGPA is {actual_str})."
                ),
            }
        )

    if drive.max_active_arrears is not None:
        req = int(drive.max_active_arrears)
        actual = academic.active_arrears if academic else None
        passed = actual is not None and actual <= req
        actual_str = str(actual) if actual is not None else "not provided"
        rules.append(
            {
                "code": "max_active_arrears",
                "label": "Max Active Arrears",
                "required": str(req),
                "actual": actual_str,
                "passed": passed,
                "message": (
                    f"Active arrears ({actual_str}) within limit ({req})."
                    if passed
                    else f"Maximum {req} active arrear(s) allowed (you have {actual_str})."
                ),
            }
        )

    if drive.max_cleared_arrears is not None:
        req = int(drive.max_cleared_arrears)
        actual = academic.cleared_arrears if academic else None
        passed = actual is not None and actual <= req
        actual_str = str(actual) if actual is not None else "not provided"
        rules.append(
            {
                "code": "max_cleared_arrears",
                "label": "Max Cleared Arrears",
                "required": str(req),
                "actual": actual_str,
                "passed": passed,
                "message": (
                    f"Cleared arrears ({actual_str}) within limit ({req})."
                    if passed
                    else f"Maximum {req} cleared arrear(s) allowed (you have {actual_str})."
                ),
            }
        )

    if drive.min_tenth_percentage is not None:
        req = Decimal(str(drive.min_tenth_percentage))
        actual = (
            Decimal(str(academic.tenth_percentage))
            if (academic and academic.tenth_percentage is not None)
            else None
        )
        passed = actual is not None and actual >= req
        actual_str = f"{actual:.2f}%" if actual is not None else "not provided"
        rules.append(
            {
                "code": "min_tenth_percentage",
                "label": "Minimum 10th %",
                "required": f"{req:.2f}%",
                "actual": actual_str,
                "passed": passed,
                "message": (
                    f"10th percentage ({actual_str}) meets minimum {req:.2f}%."
                    if passed
                    else f"Minimum 10th percentage {req:.2f}% required (yours is {actual_str})."
                ),
            }
        )

    if drive.min_twelfth_percentage is not None:
        req = Decimal(str(drive.min_twelfth_percentage))
        actual = (
            Decimal(str(academic.twelfth_percentage))
            if (academic and academic.twelfth_percentage is not None)
            else None
        )
        passed = actual is not None and actual >= req
        actual_str = f"{actual:.2f}%" if actual is not None else "not provided"
        rules.append(
            {
                "code": "min_twelfth_percentage",
                "label": "Minimum 12th %",
                "required": f"{req:.2f}%",
                "actual": actual_str,
                "passed": passed,
                "message": (
                    f"12th percentage ({actual_str}) meets minimum {req:.2f}%."
                    if passed
                    else f"Minimum 12th percentage {req:.2f}% required (yours is {actual_str})."
                ),
            }
        )

    skill_match_pct, matched_skills, missing_skills = skill_match_for(student, drive)
    if drive.min_skill_match_percentage is not None and drive.required_skills:
        req = Decimal(str(drive.min_skill_match_percentage))
        passed = skill_match_pct >= req
        rules.append(
            {
                "code": "min_skill_match_percentage",
                "label": "Minimum Skill Match",
                "required": f"{req:.0f}%",
                "actual": f"{skill_match_pct:.0f}%",
                "passed": passed,
                "message": (
                    f"Skill match ({skill_match_pct:.0f}%) meets minimum {req:.0f}%."
                    if passed
                    else f"Minimum {req:.0f}% skill match required (your confirmed resume matches {skill_match_pct:.0f}%)."
                ),
            }
        )

    failed_rules = [r for r in rules if not r["passed"]]
    eligible = len(failed_rules) == 0

    score_row = scoring.score_for(student) or scoring.recompute_student(student)
    overall = Decimal(str(score_row.overall_score)) if score_row else Decimal("0.00")
    version = score_row.weight_version if score_row else ScoreWeightVersion.active()
    sm_weight = Decimal(str(version.skill_match_weight)) if version else Decimal("30")
    ov_weight = _HUNDRED - sm_weight
    match_score = _q2((ov_weight * overall + sm_weight * skill_match_pct) / _HUNDRED)

    return {
        "eligible": eligible,
        "status": EligibilityStatus.ELIGIBLE if eligible else EligibilityStatus.NOT_ELIGIBLE,
        "rules": rules,
        "failed_rules": failed_rules,
        "skill_match_pct": skill_match_pct,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "overall_score": overall,
        "match_score": match_score,
    }


def apply_to_drive(
    student, drive: CompanyDrive, *, request=None
) -> tuple[DriveApplication | None, str | None]:
    """Submit a student's application to an open drive after server-side checks."""
    if not drive.is_accepting_applications():
        return None, "This drive is not currently accepting applications."

    existing = DriveApplication.query.filter_by(
        drive_id=drive.id, student_id=student.id
    ).first()
    if existing is not None and existing.status != ApplicationStatus.WITHDRAWN:
        return existing, "You have already applied to this drive."

    evaluation = evaluate_eligibility(student, drive)
    if not evaluation["eligible"]:
        first_reason = evaluation["failed_rules"][0]["message"]
        return None, f"Not eligible to apply: {first_reason}"

    if existing is not None:
        application = existing
    else:
        application = DriveApplication(drive_id=drive.id, student_id=student.id)
        db.session.add(application)

    application.eligibility_status = evaluation["status"]
    application.rule_results = evaluation["rules"]
    application.eligibility_checked_at = utcnow()
    application.overall_score_at_apply = evaluation["overall_score"]
    application.skill_match_at_apply = evaluation["skill_match_pct"]
    application.match_score_at_apply = evaluation["match_score"]
    application.status = ApplicationStatus.APPLIED
    application.is_overridden = False
    application.override_reason = None
    application.decision_remark = None
    application.decided_by_id = None
    application.decided_at = None
    db.session.flush()

    db.session.add(
        AuditLog.record(
            action="drive.applied",
            entity_type="drive_application",
            actor=student.user,
            entity_id=application.id,
            after={
                "drive_id": drive.id,
                "company": drive.company_name,
                "match_score": float(evaluation["match_score"]),
            },
            request=request,
        )
    )
    db.session.commit()
    return application, None


def withdraw_application(
    student, drive: CompanyDrive, *, request=None
) -> tuple[bool, str | None]:
    application = DriveApplication.query.filter_by(
        drive_id=drive.id, student_id=student.id
    ).first()
    if application is None or application.status not in (
        ApplicationStatus.APPLIED,
        ApplicationStatus.SHORTLISTED,
    ):
        return False, "No active application found to withdraw."

    before_status = application.status.value
    application.status = ApplicationStatus.WITHDRAWN
    db.session.add(
        AuditLog.record(
            action="drive.withdrawn",
            entity_type="drive_application",
            actor=student.user,
            entity_id=application.id,
            before={"status": before_status},
            after={"status": ApplicationStatus.WITHDRAWN.value},
            request=request,
        )
    )
    db.session.commit()
    return True, None


# ---------------------------------------------------------------------------
# Officer drive management
# ---------------------------------------------------------------------------
def save_drive(
    data: dict, *, drive: CompanyDrive | None = None, actor=None, request=None
) -> CompanyDrive:
    """Create or update a CompanyDrive and sync its required skills."""
    is_new = drive is None
    if is_new:
        drive = CompanyDrive(created_by_id=getattr(actor, "id", None))
        db.session.add(drive)

    before = None if is_new else {
        "company_name": drive.company_name,
        "status": drive.status.value,
        "min_cgpa": str(drive.min_cgpa) if drive.min_cgpa is not None else None,
    }

    drive.company_name = data["company_name"].strip()
    drive.role_title = data["role_title"].strip()
    drive.description = (data.get("description") or "").strip() or None
    drive.job_location = (data.get("job_location") or "").strip() or None
    drive.package_lpa = data.get("package_lpa")
    drive.drive_date = data.get("drive_date")
    drive.application_deadline = data.get("application_deadline")
    drive.status = DriveStatus(data.get("status") or DriveStatus.DRAFT.value)
    drive.min_cgpa = data.get("min_cgpa")
    drive.max_active_arrears = data.get("max_active_arrears")
    drive.max_cleared_arrears = data.get("max_cleared_arrears")
    drive.min_tenth_percentage = data.get("min_tenth_percentage")
    drive.min_twelfth_percentage = data.get("min_twelfth_percentage")
    drive.min_skill_match_percentage = data.get("min_skill_match_percentage")
    dept_ids = data.get("allowed_department_ids") or []
    drive.allowed_department_ids = list(dept_ids) if dept_ids else None
    drive.require_verified_academics = bool(data.get("require_verified_academics", True))
    db.session.flush()

    skill_ids = set(data.get("required_skill_ids") or [])
    DriveSkill.query.filter_by(drive_id=drive.id).delete()
    for sid in sorted(skill_ids):
        if db.session.get(Skill, sid) is not None:
            db.session.add(DriveSkill(drive_id=drive.id, skill_id=sid, is_mandatory=True))

    db.session.add(
        AuditLog.record(
            action="drive.created" if is_new else "drive.updated",
            entity_type="company_drive",
            actor=actor,
            entity_id=drive.id,
            before=before,
            after={
                "company_name": drive.company_name,
                "role_title": drive.role_title,
                "status": drive.status.value,
                "min_cgpa": str(drive.min_cgpa) if drive.min_cgpa is not None else None,
            },
            request=request,
        )
    )
    db.session.commit()
    return drive


# ---------------------------------------------------------------------------
# Ranking, shortlisting & human override
# ---------------------------------------------------------------------------
def ranked_applications(drive: CompanyDrive) -> list[DriveApplication]:
    """Return active applications ordered by match score, then overall score."""
    apps = (
        DriveApplication.query.filter(
            DriveApplication.drive_id == drive.id,
            DriveApplication.status != ApplicationStatus.WITHDRAWN,
        )
        .order_by(
            DriveApplication.match_score_at_apply.desc(),
            DriveApplication.overall_score_at_apply.desc(),
            DriveApplication.student_id.asc(),
        )
        .all()
    )
    for idx, app in enumerate(apps, start=1):
        app.rank_in_drive = idx
    db.session.flush()
    return apps


def decide_application(
    application: DriveApplication,
    *,
    decision: str,
    remark: str = "",
    is_override: bool = False,
    override_reason: str = "",
    actor=None,
    request=None,
) -> tuple[bool, str | None]:
    """Record a human shortlisting/selection/rejection decision on an application."""
    try:
        new_status = ApplicationStatus(decision)
    except ValueError:
        return False, "Invalid decision status."

    reason_clean = (override_reason or "").strip()
    if is_override or application.eligibility_status == EligibilityStatus.NOT_ELIGIBLE:
        if not reason_clean:
            return False, "A written override reason is required for ineligible or overridden candidates."
        application.is_overridden = True
        application.override_reason = reason_clean

    before_status = application.status.value
    application.status = new_status
    application.decision_remark = (remark or "").strip() or None
    application.decided_by_id = getattr(actor, "id", None)
    application.decided_at = utcnow()

    db.session.add(
        AuditLog.record(
            action=f"application.{new_status.value}",
            entity_type="drive_application",
            actor=actor,
            entity_id=application.id,
            before={"status": before_status},
            after={
                "status": new_status.value,
                "is_overridden": application.is_overridden,
            },
            reason=reason_clean or application.decision_remark,
            request=request,
        )
    )
    db.session.commit()
    return True, None


def override_shortlist_student(
    drive: CompanyDrive,
    student,
    *,
    override_reason: str,
    remark: str = "",
    actor=None,
    request=None,
) -> tuple[DriveApplication | None, str | None]:
    """Allow an officer to shortlist an unapplied/ineligible student with a written reason."""
    reason_clean = (override_reason or "").strip()
    if not reason_clean:
        return None, "A written override reason is required."

    evaluation = evaluate_eligibility(student, drive)
    application = DriveApplication.query.filter_by(
        drive_id=drive.id, student_id=student.id
    ).first()
    if application is None:
        application = DriveApplication(drive_id=drive.id, student_id=student.id)
        db.session.add(application)

    application.eligibility_status = evaluation["status"]
    application.rule_results = evaluation["rules"]
    application.eligibility_checked_at = utcnow()
    application.overall_score_at_apply = evaluation["overall_score"]
    application.skill_match_at_apply = evaluation["skill_match_pct"]
    application.match_score_at_apply = evaluation["match_score"]
    application.status = ApplicationStatus.SHORTLISTED
    application.is_overridden = True
    application.override_reason = reason_clean
    application.decision_remark = (remark or "").strip() or None
    application.decided_by_id = getattr(actor, "id", None)
    application.decided_at = utcnow()
    db.session.flush()

    db.session.add(
        AuditLog.record(
            action="application.override_shortlisted",
            entity_type="drive_application",
            actor=actor,
            entity_id=application.id,
            after={
                "drive_id": drive.id,
                "student_id": student.id,
                "is_overridden": True,
            },
            reason=reason_clean,
            request=request,
        )
    )
    db.session.commit()
    return application, None


def notify_shortlisted(drive: CompanyDrive, *, actor=None, request=None) -> int:
    """Mark shortlisted/selected candidates as notified and log the notification."""
    candidates = DriveApplication.query.filter(
        DriveApplication.drive_id == drive.id,
        DriveApplication.status.in_(
            [ApplicationStatus.SHORTLISTED, ApplicationStatus.SELECTED]
        ),
        DriveApplication.notified_at.is_(None),
    ).all()

    now = utcnow()
    for app in candidates:
        app.notified_at = now
        notifications.logger.info(
            "Shortlist notification sent to %s for %s (%s)",
            app.student.email,
            drive.company_name,
            app.status.value,
        )

    if candidates:
        db.session.add(
            AuditLog.record(
                action="drive.shortlist_notified",
                entity_type="company_drive",
                actor=actor,
                entity_id=drive.id,
                after={"notified_count": len(candidates)},
                request=request,
            )
        )
        db.session.commit()
    return len(candidates)
