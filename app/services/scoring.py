"""The composite placement score and department ranking.

One number decides how a student is ranked, so it is computed here — on the
server, from verified records only — and never accepted from the browser.

Overall score (0–100)
---------------------
Five components, each on a 0–100 scale, combined with the weights of the
**active** :class:`ScoreWeightVersion`::

    Overall = (w_A·A + w_T·T + w_R·R + w_C·C + w_V·V) / 100

Component sources (verified data only):

* **A — Academic**     :func:`app.services.academics.academic_score`
  (CGPA, semester average, 10th/12th %, minus arrears).
* **T — Test**         the mean of the student's best percentage on every
  published test open to their department; a test not yet attempted counts
  as 0, so the whole cohort is measured on the same paper set.
* **R — Resume**       :func:`app.services.resumes.resume_score` for the
  student's *confirmed* resume version (``0`` when none is confirmed).
* **C — Certificate**  approved certificates only: technical 20, academic 15,
  course-completion 10 points each.
* **V — Activity**     approved activities only: hackathon 20, leadership 20,
  competition 15, sports 10, workshop 5, other 5, plus a 10-point winner
  bonus.

Ranking is a **department** ranking (competition style: equal scores share a
rank and the next rank is skipped), recomputed from the same snapshots.

Every computation is stored as a :class:`StudentScore` snapshot keyed to the
exact weight version that produced it, so a score can always be explained or
appealed from the stored record.
"""

from decimal import ROUND_HALF_UP, Decimal

from app.extensions import db
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.enums import (
    ActivityType,
    CertificateType,
    ResumeStatus,
    ReviewStatus,
    ScoreComponent,
)
from app.models.resume import Resume
from app.models.scoring import ScoreWeightVersion, StudentScore
from app.models.student import Student
from app.services import academics, resumes, testing

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")

COMPONENTS = (
    ScoreComponent.ACADEMIC,
    ScoreComponent.TEST,
    ScoreComponent.RESUME,
    ScoreComponent.CERTIFICATE,
    ScoreComponent.ACTIVITY,
)

# Point tables — mirrored in the model docstrings and shown to students.
CERTIFICATE_POINTS = {
    CertificateType.TECHNICAL: Decimal("20"),
    CertificateType.ACADEMIC: Decimal("15"),
    CertificateType.COURSE_COMPLETION: Decimal("10"),
}
ACTIVITY_POINTS = {
    ActivityType.HACKATHON: Decimal("20"),
    ActivityType.LEADERSHIP: Decimal("20"),
    ActivityType.COMPETITION: Decimal("15"),
    ActivityType.SPORTS: Decimal("10"),
    ActivityType.WORKSHOP: Decimal("5"),
    ActivityType.OTHER: Decimal("5"),
}
WINNER_BONUS = Decimal("10")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _dec(value) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    return Decimal(str(value))


def _q2(value: Decimal) -> Decimal:
    return Decimal(value).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _clamp(value: Decimal) -> Decimal:
    return _q2(max(Decimal("0"), min(_HUNDRED, value)))


# ---------------------------------------------------------------------------
# Individual components (each 0–100)
# ---------------------------------------------------------------------------
def academic_component(student) -> Decimal:
    return _clamp(_dec(academics.academic_score(student.academic_profile)))


def confirmed_resume(student) -> Resume | None:
    """The resume version that feeds the score — confirmed versions only."""
    return (
        Resume.query.filter_by(student_id=student.id, status=ResumeStatus.CONFIRMED)
        .order_by(Resume.version.desc())
        .first()
    )


def resume_component(student) -> Decimal:
    return _clamp(_dec(resumes.resume_score(confirmed_resume(student))))


def certificate_component(student) -> Decimal:
    total = Decimal("0")
    for certificate in student.certificates:
        if certificate.review_status != ReviewStatus.APPROVED:
            continue
        total += CERTIFICATE_POINTS.get(certificate.cert_type, Decimal("0"))
    return _clamp(total)


def activity_component(student) -> Decimal:
    total = Decimal("0")
    for activity in student.activities:
        if activity.review_status != ReviewStatus.APPROVED:
            continue
        total += ACTIVITY_POINTS.get(activity.activity_type, Decimal("0"))
        if activity.is_winner:
            total += WINNER_BONUS
    return _clamp(total)


def test_component(student) -> Decimal:
    """Mean of the best percentage on every published test open to the student.

    A published test the student has not attempted counts as 0, so every
    student in a department is scored against the same set of papers.
    """
    papers = testing.visible_tests(student)
    if not papers:
        return Decimal("0")
    total = Decimal("0")
    for paper in papers:
        total += _dec(testing.best_percentage(paper, student) or 0)
    return _clamp(total / Decimal(len(papers)))


def compute_components(student) -> dict[ScoreComponent, Decimal]:
    return {
        ScoreComponent.ACADEMIC: academic_component(student),
        ScoreComponent.TEST: test_component(student),
        ScoreComponent.RESUME: resume_component(student),
        ScoreComponent.CERTIFICATE: certificate_component(student),
        ScoreComponent.ACTIVITY: activity_component(student),
    }


def compute_overall(components: dict, version: ScoreWeightVersion) -> Decimal:
    total = sum(
        (version.weight_for(component) * components[component] for component in COMPONENTS),
        Decimal("0"),
    )
    return _q2(total / _HUNDRED)


# ---------------------------------------------------------------------------
# Explanation payload (stored on the snapshot)
# ---------------------------------------------------------------------------
def _certificate_inputs(student) -> tuple[Decimal, list[dict]]:
    total = Decimal("0")
    items = []
    for certificate in sorted(student.certificates, key=lambda c: c.id):
        if certificate.review_status != ReviewStatus.APPROVED:
            continue
        points = CERTIFICATE_POINTS.get(certificate.cert_type, Decimal("0"))
        total += points
        items.append(
            {"title": certificate.title, "type": certificate.cert_type.value,
             "points": float(points)}
        )
    return total, items


def _activity_inputs(student) -> tuple[Decimal, list[dict]]:
    total = Decimal("0")
    items = []
    for activity in sorted(student.activities, key=lambda a: a.id):
        if activity.review_status != ReviewStatus.APPROVED:
            continue
        points = ACTIVITY_POINTS.get(activity.activity_type, Decimal("0"))
        if activity.is_winner:
            points += WINNER_BONUS
        total += points
        items.append(
            {"title": activity.title, "type": activity.activity_type.value,
             "winner": bool(activity.is_winner), "points": float(points)}
        )
    return total, items


def _breakdown(student, components, version, overall) -> dict:
    profile = student.academic_profile
    resume = confirmed_resume(student)
    papers = testing.visible_tests(student)
    _, certificates = _certificate_inputs(student)
    _, activities = _activity_inputs(student)
    return {
        "version": version.version_label,
        "formula": version.formula_text,
        "weights": version.as_dict,
        "components": {component.value: float(components[component]) for component in COMPONENTS},
        "overall": float(overall),
        "inputs": {
            "academic": {
                "cgpa": str(profile.cgpa) if profile and profile.cgpa is not None else None,
                "semester_average": str(profile.semester_average) if profile else None,
                "tenth_percentage": (
                    str(profile.tenth_percentage)
                    if profile and profile.tenth_percentage is not None else None
                ),
                "twelfth_percentage": (
                    str(profile.twelfth_percentage)
                    if profile and profile.twelfth_percentage is not None else None
                ),
                "active_arrears": profile.active_arrears if profile else 0,
                "cleared_arrears": profile.cleared_arrears if profile else 0,
            },
            "test": [
                {"title": paper.title, "best": testing.best_percentage(paper, student)}
                for paper in papers
            ],
            "resume": {"version": resume.version if resume else None},
            "certificate": certificates,
            "activity": activities,
        },
    }


# ---------------------------------------------------------------------------
# Snapshot writes
# ---------------------------------------------------------------------------
def recompute_student(student, version: ScoreWeightVersion | None = None) -> StudentScore | None:
    """Compute and store one snapshot. Builds only — the caller commits."""
    version = version or ScoreWeightVersion.active()
    if version is None:
        return None

    components = compute_components(student)
    overall = compute_overall(components, version)

    row = StudentScore.query.filter_by(
        student_id=student.id, weight_version_id=version.id
    ).first()
    if row is None:
        row = StudentScore(student_id=student.id, weight_version_id=version.id)
        db.session.add(row)
        db.session.flush()

    row.academic_score = components[ScoreComponent.ACADEMIC]
    row.test_score = components[ScoreComponent.TEST]
    row.resume_score = components[ScoreComponent.RESUME]
    row.certificate_score = components[ScoreComponent.CERTIFICATE]
    row.activity_score = components[ScoreComponent.ACTIVITY]
    row.overall_score = overall
    row.breakdown = _breakdown(student, components, version, overall)
    row.computed_at = utcnow()

    # Only the active version's snapshot is "current" for a student.
    StudentScore.query.filter(
        StudentScore.student_id == student.id, StudentScore.id != row.id
    ).update({"is_current": False}, synchronize_session=False)
    row.is_current = True
    return row


def recompute_all(version: ScoreWeightVersion | None = None, *, commit: bool = True) -> int:
    """Recompute every student's snapshot against ``version``."""
    version = version or ScoreWeightVersion.active()
    if version is None:
        return 0
    count = 0
    for student in Student.query.order_by(Student.id).all():
        recompute_student(student, version)
        count += 1
    if commit:
        db.session.commit()
    return count


def publish_version(data, *, actor=None, request=None) -> tuple[ScoreWeightVersion | None, str | None]:
    """Publish a new weight version, archive the previous one and rescore everyone.

    ``data`` keys: ``academic_weight``, ``test_weight``, ``resume_weight``,
    ``certificate_weight``, ``activity_weight``, ``skill_match_weight``,
    ``change_reason`` and an optional ``version_label``.
    """
    latest_no = db.session.query(db.func.max(ScoreWeightVersion.version_no)).scalar() or 0
    next_no = int(latest_no) + 1
    label = (data.get("version_label") or "").strip() or f"v{next_no}.0"

    if ScoreWeightVersion.query.filter_by(version_label=label).first() is not None:
        return None, f"Version label “{label}” is already in use."

    version = ScoreWeightVersion(
        version_no=next_no,
        version_label=label,
        academic_weight=_dec(data.get("academic_weight")),
        test_weight=_dec(data.get("test_weight")),
        resume_weight=_dec(data.get("resume_weight")),
        certificate_weight=_dec(data.get("certificate_weight")),
        activity_weight=_dec(data.get("activity_weight")),
        skill_match_weight=_dec(data.get("skill_match_weight")),
        change_reason=(data.get("change_reason") or "").strip(),
    )
    try:
        version.validate()
    except ValueError as error:
        return None, str(error)

    previous = ScoreWeightVersion.query.filter_by(is_active=True).all()
    before = {row.version_label: row.as_dict for row in previous}
    for row in previous:
        row.is_active = False

    version.is_active = True
    version.published_by_id = getattr(actor, "id", None)
    version.published_at = utcnow()
    db.session.add(version)
    db.session.flush()

    db.session.add(
        AuditLog.record(
            action="weights.published",
            entity_type="score_weight_version",
            actor=actor,
            entity_id=version.id,
            before={"archived": before},
            after={"version": version.version_label, "weights": version.as_dict,
                   "reason": version.change_reason},
            reason=version.change_reason,
            request=request,
        )
    )

    # New weights mean every stored score is now stale.
    recompute_all(version, commit=False)
    db.session.commit()
    return version, None


def recalculate(*, actor=None, request=None) -> int:
    """Refresh every snapshot under the active version (e.g. after a verification)."""
    version = ScoreWeightVersion.active()
    if version is None:
        return 0
    count = recompute_all(version, commit=False)
    db.session.add(
        AuditLog.record(
            action="scores.recalculated",
            entity_type="score_weight_version",
            actor=actor,
            entity_id=version.id,
            after={"version": version.version_label, "students": count},
            request=request,
        )
    )
    db.session.commit()
    return count


# ---------------------------------------------------------------------------
# Ranking (department, competition style)
# ---------------------------------------------------------------------------
def current_scores(version: ScoreWeightVersion | None = None) -> list[StudentScore]:
    """Current snapshots for the active version, best overall first."""
    version = version or ScoreWeightVersion.active()
    if version is None:
        return []
    return (
        StudentScore.query.filter_by(weight_version_id=version.id, is_current=True)
        .order_by(StudentScore.overall_score.desc(), StudentScore.student_id.asc())
        .all()
    )


def _ranked(rows: list[StudentScore]) -> list[tuple[StudentScore, int]]:
    ranked: list[tuple[StudentScore, int]] = []
    previous_score = None
    previous_rank = 0
    for index, row in enumerate(rows, start=1):
        score = Decimal(str(row.overall_score))
        rank = previous_rank if (previous_score is not None and score == previous_score) else index
        ranked.append((row, rank))
        previous_score, previous_rank = score, rank
    return ranked


def overall_ranking(version: ScoreWeightVersion | None = None) -> list[tuple[StudentScore, int]]:
    return _ranked(current_scores(version))


def department_ranking(
    department_id: int, version: ScoreWeightVersion | None = None
) -> list[tuple[StudentScore, int]]:
    rows = [row for row in current_scores(version) if row.student.department_id == department_id]
    return _ranked(rows)


def rank_of(student, version: ScoreWeightVersion | None = None) -> int | None:
    """The student's rank inside their department, or ``None`` when unscored."""
    for row, rank in department_ranking(student.department_id, version):
        if row.student_id == student.id:
            return rank
    return None


def department_cohort(department_id: int, version: ScoreWeightVersion | None = None) -> int:
    return len(department_ranking(department_id, version))


def score_for(student, version: ScoreWeightVersion | None = None) -> StudentScore | None:
    version = version or ScoreWeightVersion.active()
    if version is None:
        return None
    return StudentScore.query.filter_by(
        student_id=student.id, weight_version_id=version.id
    ).first()
