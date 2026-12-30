"""Phase 6 acceptance tests: the timed online tests.

Covers the whole attempt lifecycle end-to-end:

* access control for the student tests / results pages and the officer builder;
* starting vs. resuming an attempt, with a frozen paper and a server-set
  ``expires_at``;
* server-side countdown enforcement (auto-submit on read, on autosave and on
  submit) and the rule that answers posted after time-up are discarded;
* objective marking, per-section accuracy, the weighted 0–100 score, the pass
  flag, percentile ranking and the answer-key review;
* the officer Test Builder: question bank, paper assembly, targeting and
  publishing, plus attempt invalidation.

Run with:  python -m pytest
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.extensions import db
from app.models import (
    AttemptStatus,
    AuditLog,
    Department,
    Question,
    QuestionCategory,
    QuestionDifficulty,
    Test,
    TestAnswer,
    TestAttempt,
    TestQuestion,
    User,
    utcnow,
)
from app.services import testing as test_service

STUDENT_PASSWORD = "Student@12345"
SEED_STUDENT_EMAIL = "aarav.k@place-smart.edu"
OFFICER_EMAIL = "incharge.cse@place-smart.edu"
OFFICER_PASSWORD = "Officer@12345"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _login(client, email, password):
    return client.post(
        "/login", data={"email": email, "password": password}, follow_redirects=False
    )


def _register(client, *, suffix="01"):
    department = Department.query.first()
    payload = {
        "full_name": f"Beta Student {suffix}",
        "register_number": f"24CSE8{suffix}",
        "email": f"beta.student{suffix}@place-smart.edu",
        "phone": "9876543210",
        "department": department.id,
        "batch_year": date.today().year,
        "date_of_birth": "2004-05-10",
        "password": STUDENT_PASSWORD,
        "confirm_password": STUDENT_PASSWORD,
    }
    response = client.post("/register", data=payload, follow_redirects=False)
    assert response.status_code == 302
    return payload["email"]


def _student(email):
    """``Student.email`` is a derived property, so resolve through ``User``."""
    return User.query.filter_by(email=email).one().student


def _question(text, category, options, correct, marks="1"):
    question = Question(
        category=category,
        difficulty=QuestionDifficulty.EASY,
        question_text=text,
        options=options,
        correct_index=correct,
        marks=Decimal(marks),
        is_active=True,
    )
    db.session.add(question)
    db.session.flush()
    return question


def _aptitude_questions(count=4):
    return [
        _question(
            f"Aptitude question {index + 1}?",
            QuestionCategory.APTITUDE,
            [f"opt {index + 1}a", f"opt {index + 1}b", f"opt {index + 1}c", f"opt {index + 1}d"],
            correct=index % 4,
        )
        for index in range(count)
    ]


def _make_test(
    *,
    title="Sample Paper",
    questions=(),
    published=True,
    duration=30,
    pass_pct="50",
    max_attempts=1,
    weights=("100", "0", "0", "0", "0"),
    shuffle_questions=False,
    shuffle_options=False,
    targets=None,
):
    wa, wl, wc, wp, wt = weights
    test = Test(
        title=title,
        duration_minutes=duration,
        is_published=published,
        shuffle_questions=shuffle_questions,
        shuffle_options=shuffle_options,
        max_attempts=max_attempts,
        pass_percentage=Decimal(pass_pct),
        weight_aptitude=Decimal(wa),
        weight_logical=Decimal(wl),
        weight_communication=Decimal(wc),
        weight_programming=Decimal(wp),
        weight_technical=Decimal(wt),
        start_at=utcnow() - timedelta(minutes=5),
        end_at=utcnow() + timedelta(days=5),
        target_department_ids=targets,
    )
    db.session.add(test)
    db.session.flush()
    for index, question in enumerate(questions):
        db.session.add(
            TestQuestion(test_id=test.id, question_id=question.id, order_index=index)
        )
    db.session.commit()
    return test


def _start(student, test):
    attempt, error = test_service.start_or_resume(test, student)
    assert error is None, error
    return attempt


def _expire(attempt):
    attempt.expires_at = utcnow() - timedelta(seconds=1)
    db.session.commit()
    return attempt


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------
def test_anonymous_is_redirected_to_login(client, seed):
    response = client.get("/student/tests")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_officer_cannot_reach_student_tests(client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    assert client.get("/student/tests").status_code == 403
    assert client.get("/student/results").status_code == 403


def test_student_cannot_reach_the_officer_builder(client, seed):
    _login(client, SEED_STUDENT_EMAIL, STUDENT_PASSWORD)
    assert client.get("/officer/tests/builder").status_code == 403


# ---------------------------------------------------------------------------
# Test list
# ---------------------------------------------------------------------------
def test_test_list_shows_scheduled_tests(client, seed):
    _login(client, SEED_STUDENT_EMAIL, STUDENT_PASSWORD)
    response = client.get("/student/tests")
    assert response.status_code == 200
    assert "Online Tests" in response.get_data(as_text=True)
    assert "Aptitude &amp; Technical Screening Test" in response.get_data(as_text=True)


def test_department_targeting_hides_other_departments_tests(seed):
    student = _student(SEED_STUDENT_EMAIL)
    other = Department.query.filter(Department.id != student.department_id).first()
    if other is None:
        pytest.skip("seed has only one department")

    hidden = _make_test(title="Other Dept Paper", questions=_aptitude_questions(1), targets=[other.id])
    visible_titles = [test.title for test in test_service.visible_tests(student)]
    assert "Other Dept Paper" not in visible_titles
    assert hidden.target_department_ids == [other.id]


# ---------------------------------------------------------------------------
# Attempt lifecycle
# ---------------------------------------------------------------------------
def test_start_creates_a_frozen_timed_attempt(seed):
    student = _student(SEED_STUDENT_EMAIL)
    questions = _aptitude_questions(3)
    test = _make_test(questions=questions, duration=30)

    attempt = _start(student, test)

    assert attempt.status == AttemptStatus.IN_PROGRESS
    assert len(attempt.question_order) == 3
    assert set(attempt.question_order) == {q.id for q in questions}
    # 30 minutes of runway (both bounds are inside the test window).
    delta = (attempt.expires_at - attempt.started_at).total_seconds()
    assert 1790 <= delta <= 1810
    # one answer row per question, all unanswered
    assert TestAnswer.query.filter_by(attempt_id=attempt.id).count() == 3
    assert attempt.answered_count == 0
    assert AuditLog.query.filter_by(action="test.attempt_started").count() == 1


def test_take_page_resumes_the_open_attempt(client, seed):
    student = _student(SEED_STUDENT_EMAIL)
    test = _make_test(questions=_aptitude_questions(3))
    _login(client, SEED_STUDENT_EMAIL, STUDENT_PASSWORD)

    first = client.get(f"/student/tests/{test.id}/take")
    assert first.status_code == 200
    body = first.get_data(as_text=True)
    assert "Question palette" in body
    assert "Aptitude question 1?" in body

    second = client.get(f"/student/tests/{test.id}/take")
    assert second.status_code == 200
    assert TestAttempt.query.filter_by(test_id=test.id, student_id=student.id).count() == 1


def test_attempts_are_capped_by_max_attempts(client, seed):
    student = _student(SEED_STUDENT_EMAIL)
    test = _make_test(questions=_aptitude_questions(2), max_attempts=1)
    attempt = _start(student, test)
    test_service.submit(attempt)

    second, error = test_service.start_or_resume(test, student)
    assert second is None
    assert "attempts" in error.lower()


def test_student_only_sees_their_own_attempt(client, seed):
    student = _student(SEED_STUDENT_EMAIL)
    test = _make_test(questions=_aptitude_questions(2))
    attempt = _start(student, test)
    test_service.submit(attempt)

    other_email = _register(client, suffix="77")
    _login(client, other_email, STUDENT_PASSWORD)
    assert client.get(f"/student/results/{attempt.id}").status_code == 404


# ---------------------------------------------------------------------------
# Server-side clock
# ---------------------------------------------------------------------------
def test_expired_attempt_is_auto_submitted_on_read(seed):
    student = _student(SEED_STUDENT_EMAIL)
    test = _make_test(questions=_aptitude_questions(2))
    attempt = _start(student, test)
    _expire(attempt)

    test_service.load_attempt(attempt)
    assert attempt.status == AttemptStatus.AUTO_SUBMITTED
    assert attempt.submitted_at is not None
    assert AuditLog.query.filter_by(action="test.attempt_auto_submitted").count() == 1


def test_autosave_after_expiry_returns_conflict(client, seed):
    student = _student(SEED_STUDENT_EMAIL)
    test = _make_test(questions=_aptitude_questions(2))
    attempt = _start(student, test)
    question_id = attempt.question_order[0]
    _expire(attempt)

    _login(client, SEED_STUDENT_EMAIL, STUDENT_PASSWORD)
    response = client.post(
        f"/student/tests/attempts/{attempt.id}/autosave",
        json={"answers": [{"question_id": question_id, "selected_index": 0}]},
    )
    assert response.status_code == 409
    assert response.get_json()["expired"] is True
    assert db.session.get(TestAttempt, attempt.id).status == AttemptStatus.AUTO_SUBMITTED


def test_answers_posted_after_time_up_are_discarded(client, seed):
    student = _student(SEED_STUDENT_EMAIL)
    questions = _aptitude_questions(3)
    test = _make_test(questions=questions)
    attempt = _start(student, test)
    _expire(attempt)

    _login(client, SEED_STUDENT_EMAIL, STUDENT_PASSWORD)
    client.post(
        f"/student/tests/attempts/{attempt.id}/submit",
        data={f"q_{q.id}": str(q.correct_index) for q in questions},
    )

    fresh = db.session.get(TestAttempt, attempt.id)
    assert fresh.status == AttemptStatus.AUTO_SUBMITTED
    assert float(fresh.total_score) == 0.0  # the late answers never counted


# ---------------------------------------------------------------------------
# Autosave
# ---------------------------------------------------------------------------
def test_autosave_persists_answers_and_reports_progress(client, seed):
    student = _student(SEED_STUDENT_EMAIL)
    test = _make_test(questions=_aptitude_questions(3))
    attempt = _start(student, test)
    ids = attempt.question_order

    _login(client, SEED_STUDENT_EMAIL, STUDENT_PASSWORD)
    response = client.post(
        f"/student/tests/attempts/{attempt.id}/autosave",
        json={
            "answers": [
                {"question_id": ids[0], "selected_index": 2, "marked": True},
                {"question_id": ids[1], "selected_index": 1},
                {"question_id": ids[2], "selected_index": None},
                {"question_id": 999999, "selected_index": 3},  # not on this paper
            ]
        },
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["saved"] is True
    assert payload["answered"] == 2

    answers = {a.question_id: a for a in db.session.get(TestAttempt, attempt.id).answers}
    assert answers[ids[0]].selected_index == 2
    assert answers[ids[0]].is_marked_for_review is True
    assert answers[ids[2]].selected_index is None
    assert 999999 not in answers


# ---------------------------------------------------------------------------
# Marking & scoring
# ---------------------------------------------------------------------------
def test_submit_marks_objective_answers_and_passes(client, seed):
    student = _student(SEED_STUDENT_EMAIL)
    questions = _aptitude_questions(4)
    test = _make_test(questions=questions, pass_pct="50")

    _login(client, SEED_STUDENT_EMAIL, STUDENT_PASSWORD)
    client.get(f"/student/tests/{test.id}/take")
    attempt = TestAttempt.query.filter_by(test_id=test.id, student_id=student.id).one()

    # three correct, one wrong
    data = {}
    for index, question in enumerate(questions):
        chosen = question.correct_index if index < 3 else (question.correct_index + 1) % 4
        data[f"q_{question.id}"] = str(chosen)
    response = client.post(
        f"/student/tests/attempts/{attempt.id}/submit", data=data, follow_redirects=True
    )

    assert response.status_code == 200
    assert "Passed" in response.get_data(as_text=True)

    fresh = db.session.get(TestAttempt, attempt.id)
    assert fresh.status == AttemptStatus.SUBMITTED
    assert float(fresh.total_score) == 3.0
    assert float(fresh.max_score) == 4.0
    assert float(fresh.percentage) == 75.0
    assert fresh.is_passed is True
    assert AuditLog.query.filter_by(action="test.attempt_submitted").count() == 1


def test_failed_attempt_is_not_passed(seed):
    student = _student(SEED_STUDENT_EMAIL)
    questions = _aptitude_questions(4)
    test = _make_test(questions=questions, pass_pct="80")
    attempt = _start(student, test)

    first_id = questions[0].id
    for question in questions:
        answer = TestAnswer.query.filter_by(
            attempt_id=attempt.id, question_id=question.id
        ).one()
        answer.selected_index = question.correct_index if question.id == first_id else 0
    db.session.commit()

    test_service.submit(attempt)
    assert float(attempt.percentage) == 25.0
    assert attempt.is_passed is False


def test_weighted_score_uses_section_weights(seed):
    student = _student(SEED_STUDENT_EMAIL)
    aptitude = _aptitude_questions(2)
    logical = [
        _question("Logical 1?", QuestionCategory.LOGICAL, ["a", "b", "c", "d"], correct=0),
        _question("Logical 2?", QuestionCategory.LOGICAL, ["a", "b", "c", "d"], correct=0),
    ]
    test = _make_test(
        questions=[*aptitude, *logical],
        weights=("50", "50", "0", "0", "0"),
    )
    attempt = _start(student, test)

    # all aptitude correct (2/2), no logical correct (0/2)
    answers = {a.question_id: a for a in attempt.answers}
    for question in aptitude:
        answers[question.id].selected_index = question.correct_index
    db.session.commit()

    test_service.submit(attempt)
    # 50% * (2/2) + 50% * (0/2) = 50
    assert float(attempt.percentage) == 50.0
    assert attempt.section_scores["aptitude"]["accuracy"] == 100.0
    assert attempt.section_scores["logical"]["accuracy"] == 0.0


def test_empty_weighted_section_is_rescaled(seed):
    student = _student(SEED_STUDENT_EMAIL)
    aptitude = _aptitude_questions(2)
    # logical carries half the weight but has no questions on the paper
    test = _make_test(questions=aptitude, weights=("50", "50", "0", "0", "0"))
    attempt = _start(student, test)

    answers = {a.question_id: a for a in attempt.answers}
    for question in aptitude:
        answers[question.id].selected_index = question.correct_index
    db.session.commit()

    test_service.submit(attempt)
    # remaining weight is rescaled, so a perfect paper still scores 100
    assert float(attempt.percentage) == 100.0
    assert float(attempt.total_score) == 2.0


def test_marks_override_changes_the_score(seed):
    student = _student(SEED_STUDENT_EMAIL)
    questions = _aptitude_questions(2)
    test = _make_test(questions=questions)
    attempt = _start(student, test)

    link = TestQuestion.query.filter_by(
        test_id=test.id, question_id=questions[0].id
    ).one()
    link.marks_override = Decimal("3")
    db.session.commit()

    answers = {a.question_id: a for a in TestAnswer.query.filter_by(attempt_id=attempt.id)}
    answers[questions[0].id].selected_index = questions[0].correct_index
    db.session.commit()

    test_service.submit(attempt)
    assert float(attempt.max_score) == 4.0  # 3 + 1
    assert float(attempt.total_score) == 3.0
    assert float(attempt.percentage) == 75.0


# ---------------------------------------------------------------------------
# Percentile
# ---------------------------------------------------------------------------
def test_percentile_ranks_against_all_attempts(seed):
    student = _student(SEED_STUDENT_EMAIL)
    test = _make_test(questions=_aptitude_questions(2))

    def _row(student_ref, percentage, attempt_no):
        row = TestAttempt(
            test_id=test.id,
            student_id=student_ref.id,
            attempt_no=attempt_no,
            status=AttemptStatus.SUBMITTED,
            started_at=utcnow(),
            expires_at=utcnow() + timedelta(minutes=10),
            submitted_at=utcnow(),
            percentage=Decimal(str(percentage)),
        )
        db.session.add(row)
        return row

    top = _row(student, "90", 1)
    db.session.commit()

    # only one attempt on record -> the student is at the 100th percentile
    assert test_service.percentile_for(top) == 100.0


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
def test_results_list_and_answer_key_render(client, seed):
    student = _student(SEED_STUDENT_EMAIL)
    questions = _aptitude_questions(2)
    test = _make_test(questions=questions)
    attempt = _start(student, test)

    answers = {a.question_id: a for a in attempt.answers}
    answers[questions[0].id].selected_index = questions[0].correct_index
    answers[questions[1].id].selected_index = (questions[1].correct_index + 1) % 4
    db.session.commit()
    test_service.submit(attempt)

    _login(client, SEED_STUDENT_EMAIL, STUDENT_PASSWORD)

    results = client.get("/student/results")
    assert results.status_code == 200
    assert "Sample Paper" in results.get_data(as_text=True)

    detail = client.get(f"/student/results/{attempt.id}")
    assert detail.status_code == 200
    body = detail.get_data(as_text=True)
    assert "Answer key" in body
    assert "Section accuracy" in body
    # one of two aptitude questions correct -> 50.0%; marks are 1 each
    assert "50" in body


def test_invalidated_attempt_is_excluded_and_flagged(client, seed):
    student = _student(SEED_STUDENT_EMAIL)
    test = _make_test(questions=_aptitude_questions(2))
    attempt = _start(student, test)
    test_service.submit(attempt)

    officer = User.query.filter_by(email=OFFICER_EMAIL).one()
    ok, error = test_service.invalidate(attempt, officer=officer, reason="Malpractice")
    assert ok and error is None
    assert attempt.status == AttemptStatus.INVALIDATED
    assert test_service.best_percentage(test, student) is None
    assert AuditLog.query.filter_by(action="test.attempt_invalidated").count() == 1

    _login(client, SEED_STUDENT_EMAIL, STUDENT_PASSWORD)
    body = client.get("/student/results").get_data(as_text=True)
    assert "Invalidated" in body


# ---------------------------------------------------------------------------
# Officer Test Builder
# ---------------------------------------------------------------------------
def test_officer_builder_page_renders(client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    response = client.get("/officer/tests/builder")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Test Builder" in body
    assert "Question bank" in body


def test_officer_can_add_a_question_to_the_bank(client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    before = Question.query.count()

    response = client.post(
        "/officer/questions",
        data={
            "category": "technical",
            "difficulty": "easy",
            "question_text": "What does HTTP status 404 mean?",
            "option_a": "Not Found",
            "option_b": "Bad Request",
            "option_c": "",
            "option_d": "",
            "correct_index": "0",
            "marks": "2",
            "explanation": "404 is the Not Found status.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert Question.query.count() == before + 1

    question = Question.query.filter_by(
        question_text="What does HTTP status 404 mean?"
    ).one()
    assert question.options == ["Not Found", "Bad Request"]  # blanks dropped
    assert question.correct_index == 0
    assert float(question.marks) == 2.0
    assert AuditLog.query.filter_by(action="question.created").count() == 1


def test_officer_can_create_a_test_and_manage_its_paper(client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    department = Department.query.first()
    question = _question(
        "Fresh technical question?", QuestionCategory.TECHNICAL, ["a", "b", "c", "d"], 1
    )
    db.session.commit()

    response = client.post(
        "/officer/tests",
        data={
            "title": "Campus Drive Screening",
            "description": "Newly authored paper",
            "duration_minutes": "40",
            "pass_percentage": "45",
            "max_attempts": "2",
            "start_at": "",
            "end_at": "",
            "weight_aptitude": "20",
            "weight_logical": "20",
            "weight_communication": "20",
            "weight_programming": "20",
            "weight_technical": "20",
            "target_department_ids": [str(department.id)],
            "shuffle_questions": "y",
            "shuffle_options": "y",
            "is_published": "y",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    test = Test.query.filter_by(title="Campus Drive Screening").one()
    assert test.is_published is True
    assert test.duration_minutes == 40
    assert test.max_attempts == 2
    assert test.target_department_ids == [department.id]
    assert AuditLog.query.filter_by(action="test.created").count() == 1

    # add the question to the paper
    client.post(
        f"/officer/tests/{test.id}/questions",
        data={"question_id": str(question.id)},
        follow_redirects=True,
    )
    link = TestQuestion.query.filter_by(test_id=test.id, question_id=question.id).one()

    # adding it twice is refused
    client.post(
        f"/officer/tests/{test.id}/questions",
        data={"question_id": str(question.id)},
        follow_redirects=True,
    )
    assert TestQuestion.query.filter_by(test_id=test.id, question_id=question.id).count() == 1

    # remove it again
    client.post(
        f"/officer/tests/{test.id}/questions/{link.id}/remove", follow_redirects=True
    )
    assert TestQuestion.query.filter_by(test_id=test.id).count() == 0


def test_officer_can_unpublish_a_test(client, seed):
    _login(client, OFFICER_EMAIL, OFFICER_PASSWORD)
    test = _make_test(title="To Draft", questions=_aptitude_questions(1), published=True)

    client.post(
        f"/officer/tests/{test.id}/publish", data={"publish": "0"}, follow_redirects=True
    )
    assert db.session.get(Test, test.id).is_published is False
    assert AuditLog.query.filter_by(action="test.unpublished").count() == 1
