"""Online tests: question bank, generated papers, timed attempts and answers.

Design decisions that matter:
* The countdown is enforced **server-side**: ``TestAttempt.expires_at`` is set
  when the attempt starts and is re-checked on every read/write.
* Questions are objective only. Programming is assessed with objective
  questions — student code is never executed anywhere in this system.
* ``question_order`` freezes the shuffled paper for that attempt so refreshing
  the page never reveals a different order.
"""

from app.extensions import db
from app.models.base import TimestampMixin, enum_column, utcnow
from app.models.enums import AttemptStatus, QuestionCategory, QuestionDifficulty


class Question(TimestampMixin, db.Model):
    """A single objective question in the bank."""

    __tablename__ = "questions"

    id = db.Column(db.Integer, primary_key=True)
    category = enum_column(QuestionCategory, nullable=False, index=True)
    difficulty = enum_column(QuestionDifficulty, default=QuestionDifficulty.MEDIUM, index=True)
    question_text = db.Column(db.Text, nullable=False)
    options = db.Column(db.JSON, nullable=False)          # ["opt A", "opt B", "opt C", "opt D"]
    correct_index = db.Column(db.Integer, nullable=False)  # 0-based index into ``options``
    marks = db.Column(db.Numeric(5, 2), nullable=False, default=1)
    explanation = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))

    def is_correct(self, selected_index: int | None) -> bool:
        return selected_index is not None and int(selected_index) == int(self.correct_index)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Question {self.id} {self.category.value}>"


class Test(TimestampMixin, db.Model):
    __tablename__ = "tests"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    duration_minutes = db.Column(db.Integer, nullable=False, default=60)

    start_at = db.Column(db.DateTime, nullable=True)
    end_at = db.Column(db.DateTime, nullable=True)
    is_published = db.Column(db.Boolean, nullable=False, default=False, index=True)

    shuffle_questions = db.Column(db.Boolean, nullable=False, default=True)
    shuffle_options = db.Column(db.Boolean, nullable=False, default=True)
    max_attempts = db.Column(db.Integer, nullable=False, default=1)
    pass_percentage = db.Column(db.Numeric(5, 2), nullable=False, default=40)

    # Section weights used to build this test's own 0–100 score.
    weight_aptitude = db.Column(db.Numeric(5, 2), nullable=False, default=20)
    weight_logical = db.Column(db.Numeric(5, 2), nullable=False, default=20)
    weight_communication = db.Column(db.Numeric(5, 2), nullable=False, default=15)
    weight_programming = db.Column(db.Numeric(5, 2), nullable=False, default=25)
    weight_technical = db.Column(db.Numeric(5, 2), nullable=False, default=20)

    # NULL = open to every department, otherwise a JSON list of department ids.
    target_department_ids = db.Column(db.JSON, nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))

    questions = db.relationship(
        "TestQuestion",
        back_populates="test",
        cascade="all, delete-orphan",
        order_by="TestQuestion.order_index",
    )
    attempts = db.relationship("TestAttempt", back_populates="test", cascade="all, delete-orphan")

    @property
    def duration_seconds(self) -> int:
        return int(self.duration_minutes or 0) * 60

    @property
    def section_weights(self) -> dict:
        return {
            QuestionCategory.APTITUDE.value: float(self.weight_aptitude or 0),
            QuestionCategory.LOGICAL.value: float(self.weight_logical or 0),
            QuestionCategory.COMMUNICATION.value: float(self.weight_communication or 0),
            QuestionCategory.PROGRAMMING.value: float(self.weight_programming or 0),
            QuestionCategory.TECHNICAL.value: float(self.weight_technical or 0),
        }

    def is_open(self) -> bool:
        if not self.is_published:
            return False
        now = utcnow()
        if self.start_at and now < self.start_at:
            return False
        if self.end_at and now > self.end_at:
            return False
        return True

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Test {self.id} {self.title}>"


class TestQuestion(db.Model):
    """Association between a generated paper and its questions."""

    __tablename__ = "test_questions"
    __table_args__ = (
        db.UniqueConstraint("test_id", "question_id", name="uq_test_question"),
    )

    id = db.Column(db.Integer, primary_key=True)
    test_id = db.Column(
        db.Integer, db.ForeignKey("tests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id = db.Column(
        db.Integer, db.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_index = db.Column(db.Integer, nullable=False, default=0)
    marks_override = db.Column(db.Numeric(5, 2), nullable=True)

    test = db.relationship("Test", back_populates="questions")
    question = db.relationship("Question")

    @property
    def effective_marks(self):
        return self.marks_override if self.marks_override is not None else self.question.marks

    def __repr__(self) -> str:  # pragma: no cover
        return f"<TestQuestion test={self.test_id} question={self.question_id}>"


class TestAttempt(db.Model):
    __tablename__ = "test_attempts"
    __table_args__ = (
        db.UniqueConstraint("test_id", "student_id", "attempt_no", name="uq_attempt_unique"),
    )

    id = db.Column(db.Integer, primary_key=True)
    test_id = db.Column(
        db.Integer, db.ForeignKey("tests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_no = db.Column(db.Integer, nullable=False, default=1)
    status = enum_column(AttemptStatus, default=AttemptStatus.IN_PROGRESS, index=True)

    started_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    submitted_at = db.Column(db.DateTime, nullable=True)
    last_autosave_at = db.Column(db.DateTime, nullable=True)

    # Frozen, per-attempt question order (list of question ids).
    question_order = db.Column(db.JSON, nullable=True)

    total_score = db.Column(db.Numeric(6, 2), nullable=True)
    max_score = db.Column(db.Numeric(6, 2), nullable=True)
    percentage = db.Column(db.Numeric(5, 2), nullable=True)
    section_scores = db.Column(db.JSON, nullable=True)
    is_passed = db.Column(db.Boolean, nullable=True)

    ip_address = db.Column(db.String(45), nullable=True)
    user_agent = db.Column(db.String(255), nullable=True)

    test = db.relationship("Test", back_populates="attempts")
    student = db.relationship("Student", back_populates="attempts")
    answers = db.relationship(
        "TestAnswer", back_populates="attempt", cascade="all, delete-orphan"
    )

    @property
    def is_open(self) -> bool:
        return self.status == AttemptStatus.IN_PROGRESS and utcnow() < self.expires_at

    @property
    def seconds_remaining(self) -> int:
        return max(0, int((self.expires_at - utcnow()).total_seconds()))

    @property
    def answered_count(self) -> int:
        return len([a for a in self.answers if a.selected_index is not None])

    def __repr__(self) -> str:  # pragma: no cover
        return f"<TestAttempt {self.id} test={self.test_id} student={self.student_id} {self.status.value}>"


class TestAnswer(db.Model):
    __tablename__ = "test_answers"
    __table_args__ = (
        db.UniqueConstraint("attempt_id", "question_id", name="uq_attempt_question_answer"),
    )

    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(
        db.Integer, db.ForeignKey("test_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id = db.Column(
        db.Integer, db.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    selected_index = db.Column(db.Integer, nullable=True)   # NULL = not answered
    is_marked_for_review = db.Column(db.Boolean, nullable=False, default=False)
    is_correct = db.Column(db.Boolean, nullable=True)
    awarded_marks = db.Column(db.Numeric(5, 2), nullable=False, default=0)
    time_spent_seconds = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    attempt = db.relationship("TestAttempt", back_populates="answers")
    question = db.relationship("Question")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<TestAnswer attempt={self.attempt_id} question={self.question_id}>"
