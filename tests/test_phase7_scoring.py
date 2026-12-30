"""Phase 7 acceptance tests: the composite placement score and ranking.

Covers:

* each of the five component formulas (academics, tests, resume, certificates,
  activities) and the rule that only approved evidence counts;
* the weighted Overall score and the explanation payload stored on each
  snapshot;
* department ranking with competition-style ties;
* publishing a new weight version — validation, archiving the previous version,
  the forced rescore and the audit trail;
* the Super Admin ``/admin/weights`` page (access control, publish, reject) and
  the student dashboard score card.

Run with:  python -m pytest
"""

from decimal import ROUND_HALF_UP, Decimal

from app.extensions import db
from app.models import (
    AuditLog,
    ScoreWeightVersion,
    Student,
    StudentScore,
    User,
)
from app.models import Test as ExamPaper
from app.services import academics, resumes, scoring
from app.services import testing as test_service

STUDENT_PASSWORD = "Student@12345"
ADMIN_EMAIL = "superadmin@place-smart.edu"
ADMIN_PASSWORD = "Admin@12345"
OFFICER_EMAIL = "incharge.cse@place-smart.edu"
OFFICER_PASSWORD = "Officer@12345"
SEED_STUDENT = "aarav.k@place-smart.edu"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _login(client, email, password):
    return client.post(
        "/login", data={"email": email, "password": password}, follow_redirects=False
    )


def _student(email):
    """``Student.email`` is a derived property, so resolve through ``User``."""
    return User.query.filter_by(email=email).one().student


def _aptitude_questions(count=4):
    from app.models import Question, QuestionCategory, QuestionDifficulty

    questions = []
    for index in range(count):
        question = Question(
            category=QuestionCategory.APTITUDE,
            difficulty=QuestionDifficulty.EASY,
            question_text=f"Aptitude question {index + 1}?",
            options=["a", "b", "c", "d"],
            correct_index=index % 4,
            marks=Decimal("1"),
            is_active=True,
        )
        db.session.add(question)
        questions.append(question)
    db.session.flush()
    return questions


def _make_test(*, title="Scored Paper", questions=(), weights=("100", "0", "0", "0", "0")):
    from app.models import TestQuestion, utcnow
    from datetime import timedelta

    wa, wl, wc, wp, wt = weights
    test = ExamPaper(
        title=title,
        duration_minutes=30,
        is_published=True,
        shuffle_questions=False,
        shuffle_options=False,
        max_attempts=1,
        pass_percentage=Decimal("0"),
        weight_aptitude=Decimal(wa),
        weight_logical=Decimal(wl),
        weight_communication=Decimal(wc),
        weight_programming=Decimal(wp),
        weight_technical=Decimal(wt),
        start_at=utcnow() - timedelta(minutes=5),
        end_at=utcnow() + timedelta(days=5),
    )
    db.session.add(test)
    db.session.flush()
    for index, question in enumerate(questions):
        db.session.add(
            TestQuestion(test_id=test.id, question_id=question.id, order_index=index)
        )
    db.session.commit()
    return test


def _snapshot(student, overall, version):
    row = StudentScore(
        student_id=student.id,
        weight_version_id=version.id,
        overall_score=Decimal(overall),
        is_current=True,
    )
    db.session.add(row)
    return row


# ---------------------------------------------------------------------------
# Component formulas
# ---------------------------------------------------------------------------
def test_certificate_component_counts_approved_points(seed):
    aarav = _student(SEED_STUDENT)
    # approved: technical (20) + course-completion (10)
    assert scoring.certificate_component(aarav) == Decimal("30.00")


def test_certificate_component_ignores_pending(seed):
    diya = _student("diya.n@place-smart.edu")
    # approved: technical (20) + academic (15); the pending ML cert is excluded
    assert scoring.certificate_component(diya) == Decimal("35.00")


def test_activity_component_includes_winner_bonus(seed):
    diya = _student("diya.n@place-smart.edu")
    # hackathon winner 20+10, competition winner 15+10, leadership 20
    assert scoring.activity_component(diya) == Decimal("75.00")


def test_academic_component_matches_the_academic_formula(seed):
    aarav = _student(SEED_STUDENT)
    expected = academics.academic_score(aarav.academic_profile)
    assert scoring.academic_component(aarav) == expected


def test_resume_component_uses_the_confirmed_version(seed):
    aarav = _student(SEED_STUDENT)
    assert scoring.confirmed_resume(aarav) is not None
    assert scoring.resume_component(aarav) == resumes.resume_score(aarav.confirmed_resume)


def test_resume_component_is_zero_without_a_confirmed_resume(seed):
    rohan = _student("rohan.v@place-smart.edu")
    # drop the seeded confirmed resume
    for resume in list(rohan.resumes):
        db.session.delete(resume)
    db.session.commit()

    assert scoring.confirmed_resume(rohan) is None
    assert scoring.resume_component(rohan) == Decimal("0.00")


def test_test_component_averages_best_percentage_including_unattempted(seed):
    aarav = _student(SEED_STUDENT)
    # hide the seeded papers so only the two created here are visible
    for paper in ExamPaper.query.all():
        paper.is_published = False
    db.session.commit()

    questions = _aptitude_questions(2)
    attempted = _make_test(title="Scored Paper", questions=questions)
    _make_test(title="Never taken", questions=_aptitude_questions(2))

    attempt, error = test_service.start_or_resume(attempted, aarav)
    assert error is None
    answers = {a.question_id: a for a in attempt.answers}
    for question in questions:
        answers[question.id].selected_index = question.correct_index
    db.session.commit()
    test_service.submit(attempt)

    # 100 on the paper taken + 0 on the paper never taken -> mean 50
    assert scoring.test_component(aarav) == Decimal("50.00")


def test_compute_components_returns_every_component(seed):
    aarav = _student(SEED_STUDENT)
    components = scoring.compute_components(aarav)
    assert set(components) == set(scoring.COMPONENTS)


# ---------------------------------------------------------------------------
# Weighted overall + stored explanation
# ---------------------------------------------------------------------------
def test_recompute_student_stores_the_weighted_overall(seed):
    aarav = _student(SEED_STUDENT)
    score = scoring.recompute_student(aarav)
    db.session.commit()

    version = ScoreWeightVersion.active()
    expected = (
        version.academic_weight * score.academic_score
        + version.test_weight * score.test_score
        + version.resume_weight * score.resume_score
        + version.certificate_weight * score.certificate_score
        + version.activity_weight * score.activity_score
    ) / Decimal("100")
    assert score.overall_score == expected.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert score.is_current is True


def test_snapshot_breakdown_explains_the_score(seed):
    aarav = _student(SEED_STUDENT)
    score = scoring.recompute_student(aarav)
    db.session.commit()

    breakdown = score.breakdown
    assert breakdown["formula"] == ScoreWeightVersion.active().formula_text
    assert set(breakdown["components"]) == {
        "academic", "test", "resume", "certificate", "activity",
    }
    assert breakdown["inputs"]["certificate"]  # at least one approved certificate
    assert breakdown["inputs"]["academic"]["cgpa"] == str(aarav.academic_profile.cgpa)


def test_recompute_is_idempotent(seed):
    aarav = _student(SEED_STUDENT)
    first = scoring.recompute_student(aarav)
    db.session.commit()
    first_id = first.id
    second = scoring.recompute_student(aarav)
    db.session.commit()
    assert second.id == first_id
    assert StudentScore.query.filter_by(student_id=aarav.id).count() == 1


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------
def test_department_ranking_shares_rank_on_ties(seed):
    version = ScoreWeightVersion.active()
    aarav = _student(SEED_STUDENT)
    diya = _student("diya.n@place-smart.edu")
    rohan = _student("rohan.v@place-smart.edu")

    _snapshot(aarav, "90", version)
    _snapshot(diya, "90", version)
    _snapshot(rohan, "70", version)
    db.session.commit()

    ranks = {row.student_id: rank for row, rank in scoring.department_ranking(aarav.department_id)}
    assert ranks[aarav.id] == 1
    assert ranks[diya.id] == 1
    assert ranks[rohan.id] == 3  # the tie consumes rank 2
    assert scoring.rank_of(rohan) == 3


def test_department_ranking_is_scoped_to_the_department(seed):
    version = ScoreWeightVersion.active()
    aarav = _student(SEED_STUDENT)                     # CSE
    ishita = _student("ishita.r@place-smart.edu")      # IT

    _snapshot(aarav, "80", version)
    _snapshot(ishita, "95", version)
    db.session.commit()

    cse = list(scoring.department_ranking(aarav.department_id))
    assert all(row.student.department_id == aarav.department_id for row, _ in cse)
    assert scoring.rank_of(aarav) == 1  # the only scored CSE student
    assert scoring.rank_of(ishita) == 1  # the only scored IT student
    assert scoring.department_cohort(aarav.department_id) == 1


# ---------------------------------------------------------------------------
# Publishing weight versions
# ---------------------------------------------------------------------------
def _weights(**overrides):
    data = {
        "academic_weight": "40",
        "test_weight": "20",
        "resume_weight": "20",
        "certificate_weight": "10",
        "activity_weight": "10",
        "skill_match_weight": "30",
        "change_reason": "Rebalance towards academics for the 2027 batch.",
    }
    data.update(overrides)
    return data


def test_publish_version_archives_the_previous_and_rescores(seed):
    admin = User.query.filter_by(email=ADMIN_EMAIL).one()
    old = ScoreWeightVersion.active()

    version, error = scoring.publish_version(_weights(), actor=admin)

    assert error is None
    assert version.is_active is True
    assert version.version_no == old.version_no + 1
    assert old.is_active is False
    assert ScoreWeightVersion.active().id == version.id
    # every student got a current snapshot under the new version
    assert (
        StudentScore.query.filter_by(weight_version_id=version.id, is_current=True).count()
        == Student.query.count()
    )
    assert AuditLog.query.filter_by(action="weights.published").count() == 1


def test_publish_version_rejects_weights_that_do_not_total_100(seed):
    version, error = scoring.publish_version(
        _weights(academic_weight="50", test_weight="50")  # 50+50+20+10+10 = 140
    )
    assert version is None
    assert "100" in error
    assert ScoreWeightVersion.query.count() == 1
    assert AuditLog.query.filter_by(action="weights.published").count() == 0


def test_publish_version_rejects_a_duplicate_label(seed):
    version, error = scoring.publish_version(_weights(version_label="v1.0"))
    assert version is None
    assert "already in use" in error
    assert ScoreWeightVersion.query.count() == 1


def test_publish_version_requires_a_reason(seed):
    version, error = scoring.publish_version(_weights(change_reason=""))
    assert version is None
    assert "reason" in error.lower()


def test_recalculate_refreshes_all_snapshots_and_audits(seed):
    admin = User.query.filter_by(email=ADMIN_EMAIL).one()
    count = scoring.recalculate(actor=admin)
    assert count == Student.query.count()
    assert StudentScore.query.count() == Student.query.count()
    assert AuditLog.query.filter_by(action="scores.recalculated").count() == 1


# ---------------------------------------------------------------------------
# HTTP — admin weights page
# ---------------------------------------------------------------------------
def test_weights_page_requires_admin(client, seed):
    assert client.get("/admin/weights").status_code == 302  # anonymous -> login

    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    assert client.get("/admin/weights").status_code == 403
    assert client.post("/admin/scores/recalculate").status_code == 403
    client.post("/logout")

    _login(client, SEED_STUDENT, STUDENT_PASSWORD)
    assert client.get("/admin/weights").status_code == 403


def test_admin_can_publish_weights_via_form(client, seed):
    _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)

    response = client.post(
        "/admin/weights",
        data={
            "academic_weight": "35",
            "test_weight": "25",
            "resume_weight": "20",
            "certificate_weight": "10",
            "activity_weight": "10",
            "skill_match_weight": "40",
            "version_label": "v2.0",
            "change_reason": "Academics uplift for the 2027 batch.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    active = ScoreWeightVersion.active()
    assert active.version_label == "v2.0"
    assert float(active.academic_weight) == 35.0
    assert float(active.skill_match_weight) == 40.0
    assert AuditLog.query.filter_by(action="weights.published").count() == 1


def test_weights_form_rejects_a_bad_total(client, seed):
    _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    before = ScoreWeightVersion.query.count()

    response = client.post(
        "/admin/weights",
        data={
            "academic_weight": "50",
            "test_weight": "30",
            "resume_weight": "20",
            "certificate_weight": "10",
            "activity_weight": "10",
            "skill_match_weight": "30",
            "change_reason": "Wrong on purpose.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert ScoreWeightVersion.query.count() == before
    assert "must total exactly 100%" in response.get_data(as_text=True)


def test_admin_recalculate_endpoint_refreshes_scores(client, seed):
    _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    response = client.post("/admin/scores/recalculate", follow_redirects=True)
    assert response.status_code == 200
    assert StudentScore.query.count() == Student.query.count()
    assert AuditLog.query.filter_by(action="scores.recalculated").count() == 1


# ---------------------------------------------------------------------------
# HTTP — student dashboard score card
# ---------------------------------------------------------------------------
def test_student_dashboard_shows_the_placement_score(client, seed):
    _login(client, SEED_STUDENT, STUDENT_PASSWORD)
    response = client.get("/student/dashboard")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Placement score" in body
    assert "Department rank" in body

    aarav = _student(SEED_STUDENT)
    score = StudentScore.query.filter_by(student_id=aarav.id).one()
    assert score.is_current is True
