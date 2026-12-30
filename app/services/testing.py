"""Online tests: attempt lifecycle, server-side timing, marking and results.

Design rules enforced here (never in the browser):

* **The clock lives on the server.** An attempt gets an ``expires_at`` when it
  starts; every read/write re-checks it and auto-submits once the window closes,
  so a stopped or tampered-with browser cannot buy extra time.
* **The paper is frozen per attempt.** ``TestAttempt.question_order`` stores the
  exact question order shown to that student; option order is derived
  deterministically from ``(attempt id, question id)`` so a refresh never
  reshuffles the paper.
* **Only objective questions.** Marking compares the selected index with the
  stored ``correct_index``. Student code is never executed anywhere in the
  system.

Scoring
-------
Each question carries marks (a paper may override them via
``TestQuestion.marks_override``). Marking produces three numbers:

* ``total_score`` / ``max_score`` — raw marks earned vs. available;
* ``section_scores`` — per-category awarded marks, available marks and accuracy;
* ``percentage`` — the test's 0–100 score, the weighted sum of section
  accuracies using the test's own section weights. When a section the test
  weights has no questions, the remaining weights are rescaled so 100 stays
  achievable (this keeps the score comparable across papers).

``percentage`` is what the pass mark and the phase-7 placement score use.
"""

import random
from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.extensions import db
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.enums import AttemptStatus, QuestionCategory
from app.models.testing import Question, Test, TestAnswer, TestAttempt, TestQuestion

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")

# Once an attempt is finalised it is immutable except for officer invalidation.
_FINISHED = (AttemptStatus.SUBMITTED, AttemptStatus.AUTO_SUBMITTED)


def _q2(value) -> Decimal:
    return Decimal(str(value)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _client_meta(request) -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    ip = (request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
          or request.remote_addr)
    user_agent = (request.user_agent.string or "")[:255] or None
    return ip, user_agent


# ---------------------------------------------------------------------------
# Visibility
# ---------------------------------------------------------------------------
def is_targeted(test: Test, student) -> bool:
    """True when the test is open to the student's department.

    ``target_department_ids`` of ``None`` (or an empty list) means every
    department.
    """
    targets = test.target_department_ids
    if not targets:
        return True
    return student.department_id in targets


def visible_tests(student) -> list[Test]:
    """Published tests the student may see (scheduled today or in the past)."""
    tests = Test.query.filter_by(is_published=True).order_by(Test.start_at, Test.id).all()
    return [test for test in tests if is_targeted(test, student)]


def attempts_used(test: Test, student) -> int:
    return TestAttempt.query.filter(
        TestAttempt.test_id == test.id,
        TestAttempt.student_id == student.id,
        TestAttempt.status != AttemptStatus.INVALIDATED,
    ).count()


def latest_attempt(test: Test, student, *, finished=True) -> TestAttempt | None:
    query = TestAttempt.query.filter_by(test_id=test.id, student_id=student.id)
    if finished:
        query = query.filter(TestAttempt.status.in_(_FINISHED))
    return query.order_by(TestAttempt.attempt_no.desc()).first()


def best_percentage(test: Test, student) -> float | None:
    rows = TestAttempt.query.filter(
        TestAttempt.test_id == test.id,
        TestAttempt.student_id == student.id,
        TestAttempt.status.in_(_FINISHED),
        TestAttempt.percentage.isnot(None),
    ).all()
    if not rows:
        return None
    return max(float(row.percentage) for row in rows)


def open_attempt(test: Test, student) -> TestAttempt | None:
    """The student's still-running attempt for this test, if any."""
    return (
        TestAttempt.query.filter_by(
            test_id=test.id, student_id=student.id, status=AttemptStatus.IN_PROGRESS
        )
        .filter(TestAttempt.expires_at > utcnow())
        .order_by(TestAttempt.attempt_no.desc())
        .first()
    )


def can_attempt(test: Test, student) -> tuple[bool, str | None]:
    """Whether the student may start (or resume) this test."""
    if not test.is_published:
        return False, "This test is not published yet."
    if not is_targeted(test, student):
        return False, "This test is not open to your department."
    if open_attempt(test, student) is not None:
        return True, None  # an open attempt can always be resumed
    if not test.is_open():
        return False, "This test is currently closed."
    used = attempts_used(test, student)
    if used >= (test.max_attempts or 1):
        return False, "You have used all the allowed attempts for this test."
    return True, None


# ---------------------------------------------------------------------------
# Paper construction
# ---------------------------------------------------------------------------
def _build_question_order(test: Test) -> list[int]:
    rows = sorted(test.questions, key=lambda link: (link.order_index, link.id))
    ids = [link.question_id for link in rows]
    if test.shuffle_questions and len(ids) > 1:
        random.shuffle(ids)
    return ids


def option_order(test: Test, question: Question, *, attempt_id: int) -> list[int]:
    """Deterministic per-attempt option order (frozen without extra storage)."""
    indices = list(range(len(question.options or [])))
    if not test.shuffle_options or len(indices) < 2:
        return indices
    random.Random(f"opt:{attempt_id}:{question.id}").shuffle(indices)
    return indices


def _effective_marks(test: Test) -> dict[int, Decimal]:
    return {
        link.question_id: Decimal(str(link.effective_marks or 0))
        for link in test.questions
    }


def attempt_questions(attempt: TestAttempt) -> list[Question]:
    ids = list(attempt.question_order or [])
    if not ids:
        return []
    found = {q.id: q for q in Question.query.filter(Question.id.in_(ids)).all()}
    return [found[qid] for qid in ids if qid in found]


def build_paper(attempt: TestAttempt) -> list[dict]:
    """The frozen paper as the exam window renders it, in stored order."""
    test = attempt.test
    answers = {answer.question_id: answer for answer in attempt.answers}
    paper = []
    for position, question in enumerate(attempt_questions(attempt), start=1):
        order = option_order(test, question, attempt_id=attempt.id)
        paper.append(
            {
                "position": position,
                "question": question,
                "options": [(index, (question.options or [])[index]) for index in order],
                "answer": answers.get(question.id),
            }
        )
    return paper


# ---------------------------------------------------------------------------
# Attempt lifecycle
# ---------------------------------------------------------------------------
def start_or_resume(test: Test, student, *, request=None) -> tuple[TestAttempt | None, str | None]:
    """Start a fresh attempt, or resume the open one.

    An open attempt is returned as-is. An expired attempt is auto-submitted and
    counted before a new one is considered.
    """
    now = utcnow()

    open_attempt = (
        TestAttempt.query.filter_by(
            test_id=test.id,
            student_id=student.id,
            status=AttemptStatus.IN_PROGRESS,
        )
        .order_by(TestAttempt.attempt_no.desc())
        .first()
    )
    if open_attempt is not None:
        if now < open_attempt.expires_at:
            return open_attempt, None
        finalise(open_attempt, auto=True, request=request)

    allowed, error = can_attempt(test, student)
    if not allowed:
        return None, error

    used = attempts_used(test, student)
    expires_at = now + timedelta(seconds=test.duration_seconds)
    if test.end_at and test.end_at < expires_at:
        expires_at = test.end_at

    marks_total = sum(_effective_marks(test).values(), Decimal("0"))

    ip_address, user_agent = _client_meta(request)
    attempt = TestAttempt(
        test_id=test.id,
        student_id=student.id,
        attempt_no=used + 1,
        status=AttemptStatus.IN_PROGRESS,
        started_at=now,
        expires_at=expires_at,
        question_order=_build_question_order(test),
        max_score=_q2(marks_total),
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.session.add(attempt)
    db.session.flush()

    for question_id in attempt.question_order or []:
        db.session.add(
            TestAnswer(attempt_id=attempt.id, question_id=question_id, awarded_marks=0)
        )

    db.session.add(
        AuditLog.record(
            action="test.attempt_started",
            entity_type="test_attempt",
            actor=student.user,
            entity_id=attempt.id,
            after={"test_id": test.id, "attempt_no": attempt.attempt_no},
            request=request,
        )
    )
    db.session.commit()
    return attempt, None


def load_attempt(attempt: TestAttempt, *, request=None) -> TestAttempt:
    """Enforce the countdown on every access (auto-submit once it lapses)."""
    if attempt.status == AttemptStatus.IN_PROGRESS and utcnow() >= attempt.expires_at:
        finalise(attempt, auto=True, request=request)
    return attempt


def save_answers(attempt: TestAttempt, answers: list[dict], *, request=None) -> tuple[bool, str | None]:
    """Persist a batch of answer updates (used by autosave and submit).

    ``answers`` is a list of ``{"question_id", "selected_index", "marked",
    "time_spent_seconds"}`` dicts. Unknown questions are ignored; ``None`` or an
    empty ``selected_index`` clears the answer.
    """
    if attempt.status != AttemptStatus.IN_PROGRESS:
        return False, "This attempt has already been submitted."
    if utcnow() >= attempt.expires_at:
        finalise(attempt, auto=True, request=request)
        return False, "Time is up — your attempt was submitted automatically."

    valid_ids = set(attempt.question_order or [])
    existing = {answer.question_id: answer for answer in attempt.answers}

    for item in answers:
        try:
            question_id = int(item.get("question_id"))
        except (TypeError, ValueError):
            continue
        if question_id not in valid_ids:
            continue

        row = existing.get(question_id)
        if row is None:
            row = TestAnswer(attempt_id=attempt.id, question_id=question_id, awarded_marks=0)
            db.session.add(row)
            existing[question_id] = row

        selected = item.get("selected_index")
        if selected is None or selected == "":
            row.selected_index = None
        else:
            try:
                row.selected_index = int(selected)
            except (TypeError, ValueError):
                row.selected_index = None
        row.is_marked_for_review = bool(item.get("marked"))

        spent = item.get("time_spent_seconds")
        if spent:
            try:
                row.time_spent_seconds = (row.time_spent_seconds or 0) + int(spent)
            except (TypeError, ValueError):
                pass

    attempt.last_autosave_at = utcnow()
    db.session.commit()
    return True, None


def finalise(attempt: TestAttempt, *, auto: bool = False, request=None) -> TestAttempt:
    """Mark the attempt and lock it. Safe to call when already finished."""
    if attempt.status != AttemptStatus.IN_PROGRESS:
        return attempt

    test = attempt.test
    marks = _effective_marks(test)
    weights = test.section_weights
    answers = {answer.question_id: answer for answer in attempt.answers}

    awarded_by_category: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    max_by_category: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    earned = Decimal("0")
    available = Decimal("0")

    for question in attempt_questions(attempt):
        question_marks = marks.get(question.id, Decimal(str(question.marks or 0)))
        available += question_marks
        key = question.category.value
        max_by_category[key] += question_marks

        row = answers.get(question.id)
        if row is None:
            row = TestAnswer(attempt_id=attempt.id, question_id=question.id, awarded_marks=0)
            db.session.add(row)
            answers[question.id] = row

        is_correct = question.is_correct(row.selected_index)
        row.is_correct = bool(is_correct)
        row.awarded_marks = question_marks if is_correct else Decimal("0")

        if is_correct:
            earned += question_marks
            awarded_by_category[key] += question_marks

    section_scores: dict[str, dict] = {}
    weighted = Decimal("0")
    weight_total = Decimal("0")
    for category in QuestionCategory:
        key = category.value
        category_max = max_by_category.get(key, Decimal("0"))
        category_awarded = awarded_by_category.get(key, Decimal("0"))
        weight = Decimal(str(weights.get(key, 0)))
        accuracy = (category_awarded / category_max) if category_max > 0 else None
        section_scores[key] = {
            "weight": float(weight),
            "awarded": float(_q2(category_awarded)),
            "max": float(_q2(category_max)),
            "accuracy": float(_q2(accuracy * _HUNDRED)) if accuracy is not None else None,
        }
        if category_max > 0:
            weighted += weight * accuracy
            weight_total += weight

    percentage = (weighted / weight_total) * _HUNDRED if weight_total > 0 else Decimal("0")

    attempt.total_score = _q2(earned)
    attempt.max_score = _q2(available)
    attempt.percentage = _q2(percentage)
    attempt.section_scores = section_scores
    attempt.is_passed = bool(percentage >= Decimal(str(test.pass_percentage or 0)))
    attempt.status = AttemptStatus.AUTO_SUBMITTED if auto else AttemptStatus.SUBMITTED
    attempt.submitted_at = utcnow()
    attempt.last_autosave_at = utcnow()

    db.session.add(
        AuditLog.record(
            action="test.attempt_auto_submitted" if auto else "test.attempt_submitted",
            entity_type="test_attempt",
            actor=attempt.student.user,
            entity_id=attempt.id,
            after={
                "test_id": test.id,
                "score": float(attempt.total_score),
                "percentage": float(attempt.percentage),
                "passed": attempt.is_passed,
            },
            request=request,
        )
    )
    db.session.commit()
    return attempt


def submit(attempt: TestAttempt, *, auto: bool = False, request=None) -> TestAttempt:
    finalise(attempt, auto=auto, request=request)
    return attempt


def invalidate(attempt: TestAttempt, *, officer, reason=None, request=None) -> tuple[bool, str | None]:
    """Void an attempt (officer action) so it stops counting towards the score."""
    if attempt.status == AttemptStatus.INVALIDATED:
        return False, "That attempt is already invalidated."
    before = {"status": attempt.status.value}
    attempt.status = AttemptStatus.INVALIDATED
    db.session.add(
        AuditLog.record(
            action="test.attempt_invalidated",
            entity_type="test_attempt",
            actor=officer,
            entity_id=attempt.id,
            before=before,
            reason=reason,
            request=request,
        )
    )
    db.session.commit()
    return True, None


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
def percentile_for(attempt: TestAttempt) -> float | None:
    """Share of this test's finished attempts this one matched or beat (0–100)."""
    if attempt.percentage is None:
        return None
    rows = TestAttempt.query.filter(
        TestAttempt.test_id == attempt.test_id,
        TestAttempt.status.in_(_FINISHED),
        TestAttempt.percentage.isnot(None),
    ).all()
    if not rows:
        return None
    at_or_below = sum(1 for row in rows if row.percentage <= attempt.percentage)
    return round(100.0 * at_or_below / len(rows), 1)


def student_results(student) -> list[dict]:
    """Every finished attempt, newest first, with its review payload for the UI."""
    attempts = (
        TestAttempt.query.filter(
            TestAttempt.student_id == student.id,
            TestAttempt.status.in_((*_FINISHED, AttemptStatus.INVALIDATED)),
        )
        .order_by(TestAttempt.submitted_at.desc(), TestAttempt.id.desc())
        .all()
    )
    return [result_summary(attempt) for attempt in attempts]


def result_summary(attempt: TestAttempt) -> dict:
    test = attempt.test
    return {
        "attempt": attempt,
        "test": test,
        "percentile": None if attempt.status == AttemptStatus.INVALIDATED else percentile_for(attempt),
        "sections": _section_rows(attempt),
        "passed": attempt.is_passed,
    }


def _section_rows(attempt: TestAttempt) -> list[dict]:
    scores = attempt.section_scores or {}
    rows = []
    for category in QuestionCategory:
        data = scores.get(category.value)
        if not data or data.get("max", 0) == 0:
            continue
        rows.append(
            {
                "label": category.value.replace("_", " ").title(),
                "awarded": data.get("awarded", 0),
                "max": data.get("max", 0),
                "accuracy": data.get("accuracy"),
            }
        )
    return rows


def review_paper(attempt: TestAttempt) -> list[dict]:
    """Answer-key view: every question with the student's choice and the truth."""
    answers = {answer.question_id: answer for answer in attempt.answers}
    rows = []
    for position, question in enumerate(attempt_questions(attempt), start=1):
        answer = answers.get(question.id)
        selected = answer.selected_index if answer else None
        rows.append(
            {
                "position": position,
                "question": question,
                "selected_index": selected,
                "is_correct": bool(answer.is_correct) if answer else False,
                "awarded_marks": float(answer.awarded_marks) if answer else 0.0,
                "options": [
                    (index, text, index == question.correct_index)
                    for index, text in enumerate(question.options or [])
                ],
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Officer: test builder
# ---------------------------------------------------------------------------
def tests_overview() -> list[Test]:
    return Test.query.order_by(Test.created_at.desc(), Test.id.desc()).all()


def question_bank() -> list[Question]:
    return Question.query.order_by(Question.category, Question.id).all()


def apply_form(test: Test | None, data: dict, *, actor=None, request=None) -> Test:
    """Create or update a test from validated builder data."""
    is_new = test is None
    if is_new:
        test = Test()
        db.session.add(test)

    test.title = data["title"].strip()
    test.description = (data.get("description") or "").strip() or None
    test.duration_minutes = int(data["duration_minutes"])
    test.pass_percentage = Decimal(str(data.get("pass_percentage") or 0))
    test.max_attempts = int(data.get("max_attempts") or 1)
    test.start_at = data.get("start_at")
    test.end_at = data.get("end_at")
    test.shuffle_questions = bool(data.get("shuffle_questions"))
    test.shuffle_options = bool(data.get("shuffle_options"))
    test.is_published = bool(data.get("is_published"))
    test.weight_aptitude = Decimal(str(data["weight_aptitude"]))
    test.weight_logical = Decimal(str(data["weight_logical"]))
    test.weight_communication = Decimal(str(data["weight_communication"]))
    test.weight_programming = Decimal(str(data["weight_programming"]))
    test.weight_technical = Decimal(str(data["weight_technical"]))

    targets = data.get("target_department_ids") or []
    test.target_department_ids = [int(value) for value in targets] or None

    if is_new and actor is not None:
        test.created_by_id = getattr(actor, "id", None)

    db.session.flush()
    db.session.add(
        AuditLog.record(
            action="test.created" if is_new else "test.updated",
            entity_type="test",
            actor=actor,
            entity_id=test.id,
            after={"title": test.title, "duration_minutes": test.duration_minutes},
            request=request,
        )
    )
    db.session.commit()
    return test


def create_question(data: dict, *, actor=None, request=None) -> Question:
    question = Question(
        category=data["category"],
        difficulty=data.get("difficulty"),
        question_text=data["question_text"].strip(),
        options=data["options"],
        correct_index=int(data["correct_index"]),
        marks=Decimal(str(data.get("marks") or 1)),
        explanation=(data.get("explanation") or "").strip() or None,
        is_active=True,
        created_by_id=getattr(actor, "id", None),
    )
    db.session.add(question)
    db.session.flush()
    db.session.add(
        AuditLog.record(
            action="question.created",
            entity_type="question",
            actor=actor,
            entity_id=question.id,
            after={"category": question.category.value},
            request=request,
        )
    )
    db.session.commit()
    return question


def add_question_to_test(test: Test, question: Question, *, request=None) -> tuple[bool, str | None]:
    exists = TestQuestion.query.filter_by(test_id=test.id, question_id=question.id).first()
    if exists is not None:
        return False, "That question is already on this test."
    next_order = (
        db.session.query(db.func.coalesce(db.func.max(TestQuestion.order_index), -1))
        .filter(TestQuestion.test_id == test.id)
        .scalar()
    )
    db.session.add(
        TestQuestion(test_id=test.id, question_id=question.id, order_index=int(next_order) + 1)
    )
    db.session.commit()
    return True, None


def remove_question_from_test(link: TestQuestion, *, request=None) -> None:
    test_id = link.test_id
    db.session.delete(link)
    db.session.flush()
    for index, row in enumerate(
        TestQuestion.query.filter_by(test_id=test_id).order_by(TestQuestion.order_index, TestQuestion.id)
    ):
        row.order_index = index
    db.session.commit()


def set_published(test: Test, published: bool, *, actor=None, request=None) -> None:
    test.is_published = bool(published)
    db.session.add(
        AuditLog.record(
            action="test.published" if published else "test.unpublished",
            entity_type="test",
            actor=actor,
            entity_id=test.id,
            after={"is_published": test.is_published},
            request=request,
        )
    )
    db.session.commit()
