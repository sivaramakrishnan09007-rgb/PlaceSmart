"""Placement Incharge (officer) zone.

Phase 2 shipped the role-protected dashboard with live queue counts; phase 4
adds the verification queue where submitted certificates, activities and
academic records are approved or rejected (with a mandatory reason); phase 5
adds resume review, where the Incharge leaves feedback on a student's resume
version; phase 6 adds the Test Builder (tests, the question bank, section
weights and target departments).
"""

import csv
import io

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.forms.drives import DriveForm, ShortlistDecisionForm
from app.forms.resumes import ResumeFeedbackForm
from app.forms.tests import QuestionForm, TestBuilderForm
from app.forms.uploads import ReviewForm
from app.models.activity import Activity
from app.models.certificate import Certificate
from app.models.department import Department
from app.models.drive import CompanyDrive, DriveApplication
from app.models.enums import (
    ApplicationStatus,
    DriveStatus,
    QuestionCategory,
    QuestionDifficulty,
    ResumeStatus,
    ReviewStatus,
)
from app.models.resume import Resume
from app.models.skill import Skill
from app.models.student import Student
from app.models.testing import Question, Test, TestQuestion
from app.security import officer_required
from app.services import drives as drive_service
from app.services import resumes as resume_service
from app.services import scoring
from app.services import testing as test_service
from app.services import verification

officer_bp = Blueprint("officer", __name__, url_prefix="/officer")


@officer_bp.get("/dashboard")
@officer_required
def dashboard():
    kpis = {
        "students": Student.query.count(),
        "departments": Department.query.filter_by(is_active=True).count(),
        "pending_certificates": Certificate.query.filter_by(
            review_status=ReviewStatus.PENDING
        ).count(),
        "pending_activities": Activity.query.filter_by(
            review_status=ReviewStatus.PENDING
        ).count(),
        "pending_resumes": Resume.query.filter_by(
            status=ResumeStatus.PENDING_REVIEW
        ).count(),
        "open_drives": CompanyDrive.query.filter_by(status=DriveStatus.OPEN).count(),
    }

    by_department = [
        {
            "code": department.code,
            "name": department.name,
            "students": len(department.students),
        }
        for department in Department.query.filter_by(is_active=True).order_by(Department.code)
    ]

    return render_template("officer/dashboard.html", kpis=kpis, by_department=by_department)


# ---------------------------------------------------------------------------
# Verification queue
# ---------------------------------------------------------------------------
@officer_bp.get("/verifications")
@officer_required
def verifications():
    kind = request.args.get("type")
    if kind not in verification.TYPES:
        kind = None

    queue = verification.build_queue(kind)

    selected = None
    selected_id = request.args.get("item", type=int)
    if selected_id is not None:
        selected = next(
            (entry for entry in queue if entry["id"] == selected_id and (kind is None or entry["kind"] == kind)),
            None,
        )
    if selected is None and queue:
        selected = queue[0]

    return render_template(
        "officer/verifications.html",
        queue=queue,
        counts=verification.pending_counts(),
        kind=kind,
        selected=selected,
        form=ReviewForm(),
        types=list(verification.TYPES),
    )


@officer_bp.post("/verifications/<kind>/<int:record_id>")
@officer_required
def decide(kind, record_id):
    record = verification.get_record(kind, record_id)
    if record is None:
        abort(404)

    form = ReviewForm()
    if not form.validate_on_submit():
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
        return redirect(url_for("officer.verifications", type=kind, item=record_id))

    decision = (request.form.get("decision") or "").strip()
    ok, error = verification.review(
        kind,
        record,
        decision=decision,
        officer=current_user,
        remark=form.remark.data,
        request=request,
    )
    if ok:
        verb = "approved" if decision.lower() == "approve" else "rejected"
        flash(f"Entry {verb}.", "success")
    else:
        flash(error, "warning")
    return redirect(url_for("officer.verifications", type=kind))


# ---------------------------------------------------------------------------
# Resume review (feedback comments only — the student confirms the version)
# ---------------------------------------------------------------------------
@officer_bp.get("/resumes")
@officer_required
def resume_reviews():
    items = Resume.query.order_by(Resume.created_at.desc()).all()

    selected = None
    selected_id = request.args.get("item", type=int)
    if selected_id is not None:
        selected = db.session.get(Resume, selected_id)
    if selected is None and items:
        selected = items[0]

    return render_template(
        "officer/resumes.html",
        items=items,
        selected=selected,
        form=ResumeFeedbackForm(),
        checklist=resume_service.ats_checklist_for(selected) if selected else [],
        score=resume_service.resume_score(selected) if selected else None,
        resume_status=ResumeStatus,
        pending_count=Resume.query.filter_by(status=ResumeStatus.PENDING_REVIEW).count(),
    )


@officer_bp.post("/resumes/<int:resume_id>/feedback")
@officer_required
def resume_feedback(resume_id):
    record = db.session.get(Resume, resume_id)
    if record is None:
        abort(404)

    form = ResumeFeedbackForm()
    if not form.validate_on_submit():
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
        return redirect(url_for("officer.resume_reviews", item=resume_id))

    ok, error = resume_service.record_feedback(
        record, officer=current_user, remark=form.remark.data, request=request
    )
    if ok:
        flash(f"Feedback sent to {record.student.full_name}.", "success")
    else:
        flash(error, "warning")
    return redirect(url_for("officer.resume_reviews", item=resume_id))


# ---------------------------------------------------------------------------
# Test Builder (tests, question bank, weights, targeting)
# ---------------------------------------------------------------------------
def _department_choices() -> list[tuple[int, str]]:
    return [
        (department.id, f"{department.code} — {department.name}")
        for department in Department.query.filter_by(is_active=True).order_by(Department.code)
    ]


def _flash_form_errors(form) -> None:
    for errors in form.errors.values():
        for error in errors:
            flash(error, "danger")


def _populate_test_form(form: TestBuilderForm, test: Test) -> None:
    form.title.data = test.title
    form.description.data = test.description
    form.duration_minutes.data = test.duration_minutes
    form.pass_percentage.data = test.pass_percentage
    form.max_attempts.data = test.max_attempts
    form.start_at.data = test.start_at
    form.end_at.data = test.end_at
    form.weight_aptitude.data = test.weight_aptitude
    form.weight_logical.data = test.weight_logical
    form.weight_communication.data = test.weight_communication
    form.weight_programming.data = test.weight_programming
    form.weight_technical.data = test.weight_technical
    form.target_department_ids.data = list(test.target_department_ids or [])
    form.shuffle_questions.data = test.shuffle_questions
    form.shuffle_options.data = test.shuffle_options
    form.is_published.data = test.is_published


def _test_payload(form: TestBuilderForm) -> dict:
    return {
        "title": form.title.data,
        "description": form.description.data,
        "duration_minutes": form.duration_minutes.data,
        "pass_percentage": form.pass_percentage.data,
        "max_attempts": form.max_attempts.data,
        "start_at": form.start_at.data,
        "end_at": form.end_at.data,
        "shuffle_questions": form.shuffle_questions.data,
        "shuffle_options": form.shuffle_options.data,
        "is_published": form.is_published.data,
        "weight_aptitude": form.weight_aptitude.data,
        "weight_logical": form.weight_logical.data,
        "weight_communication": form.weight_communication.data,
        "weight_programming": form.weight_programming.data,
        "weight_technical": form.weight_technical.data,
        "target_department_ids": form.target_department_ids.data,
    }


def _warn_weights(form: TestBuilderForm) -> None:
    total = sum(
        float(getattr(form, f"weight_{key}").data or 0)
        for key in ("aptitude", "logical", "communication", "programming", "technical")
    )
    if abs(total - 100) > 0.01:
        flash(
            f"Section weights total {total:.2f}%. They are rescaled at scoring time, "
            "but 100% is recommended.",
            "warning",
        )


@officer_bp.get("/tests/builder")
@officer_required
def test_builder():
    tests = test_service.tests_overview()

    selected = None
    selected_id = request.args.get("test", type=int)
    if selected_id is not None:
        selected = db.session.get(Test, selected_id)
    if selected is None and tests:
        selected = tests[0]

    choices = _department_choices()
    create_form = TestBuilderForm()
    create_form.target_department_ids.choices = choices

    edit_form = None
    available_questions = []
    if selected is not None:
        edit_form = TestBuilderForm(prefix="edit")
        edit_form.target_department_ids.choices = choices
        _populate_test_form(edit_form, selected)
        attached = {link.question_id for link in selected.questions}
        available_questions = [
            question for question in test_service.question_bank() if question.id not in attached
        ]

    return render_template(
        "officer/test_builder.html",
        tests=tests,
        selected=selected,
        create_form=create_form,
        edit_form=edit_form,
        question_form=QuestionForm(),
        bank=test_service.question_bank(),
        available_questions=available_questions,
        categories=list(QuestionCategory),
    )


@officer_bp.post("/tests")
@officer_required
def create_test():
    form = TestBuilderForm()
    form.target_department_ids.choices = _department_choices()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(url_for("officer.test_builder"))

    test = test_service.apply_form(None, _test_payload(form), actor=current_user, request=request)
    _warn_weights(form)
    flash(f"Test “{test.title}” created.", "success")
    return redirect(url_for("officer.test_builder", test=test.id))


@officer_bp.post("/tests/<int:test_id>")
@officer_required
def update_test(test_id):
    test = db.session.get(Test, test_id)
    if test is None:
        abort(404)

    form = TestBuilderForm(prefix="edit")
    form.target_department_ids.choices = _department_choices()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(url_for("officer.test_builder", test=test.id))

    test_service.apply_form(test, _test_payload(form), actor=current_user, request=request)
    _warn_weights(form)
    flash("Test updated.", "success")
    return redirect(url_for("officer.test_builder", test=test.id))


@officer_bp.post("/tests/<int:test_id>/publish")
@officer_required
def publish_test(test_id):
    test = db.session.get(Test, test_id)
    if test is None:
        abort(404)

    publish = request.form.get("publish") == "1"
    test_service.set_published(test, publish, actor=current_user, request=request)
    flash(f"Test {'published' if publish else 'moved back to draft'}.", "success")
    return redirect(url_for("officer.test_builder", test=test.id))


@officer_bp.post("/tests/<int:test_id>/questions")
@officer_required
def add_test_question(test_id):
    test = db.session.get(Test, test_id)
    if test is None:
        abort(404)

    question = db.session.get(Question, request.form.get("question_id", type=int))
    if question is None:
        flash("Choose a question to add.", "warning")
        return redirect(url_for("officer.test_builder", test=test.id))

    ok, error = test_service.add_question_to_test(test, question, request=request)
    flash("Question added to the paper." if ok else error, "success" if ok else "warning")
    return redirect(url_for("officer.test_builder", test=test.id))


@officer_bp.post("/tests/<int:test_id>/questions/<int:link_id>/remove")
@officer_required
def remove_test_question(test_id, link_id):
    link = db.session.get(TestQuestion, link_id)
    if link is None or link.test_id != test_id:
        abort(404)

    test_service.remove_question_from_test(link, request=request)
    flash("Question removed from the paper.", "success")
    return redirect(url_for("officer.test_builder", test=test_id))


@officer_bp.post("/questions")
@officer_required
def create_question():
    form = QuestionForm()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(url_for("officer.test_builder"))

    options, correct_index, error = form.build_options()
    if error:
        flash(error, "danger")
        return redirect(url_for("officer.test_builder"))

    test_service.create_question(
        {
            "category": QuestionCategory(form.category.data),
            "difficulty": QuestionDifficulty(form.difficulty.data),
            "question_text": form.question_text.data,
            "options": options,
            "correct_index": correct_index,
            "marks": form.marks.data,
            "explanation": form.explanation.data,
        },
        actor=current_user,
        request=request,
    )
    flash("Question added to the bank.", "success")
    return redirect(url_for("officer.test_builder"))


# ---------------------------------------------------------------------------
# Company Drives
# ---------------------------------------------------------------------------
def _skill_choices() -> list[tuple[int, str]]:
    return [(s.id, s.name) for s in Skill.query.order_by(Skill.name).all()]


def _populate_drive_form(form: DriveForm, drive: CompanyDrive) -> None:
    form.company_name.data = drive.company_name
    form.role_title.data = drive.role_title
    form.job_location.data = drive.job_location
    form.package_lpa.data = drive.package_lpa
    form.drive_date.data = drive.drive_date
    form.application_deadline.data = drive.application_deadline
    form.status.data = drive.status.value
    form.description.data = drive.description
    form.min_cgpa.data = drive.min_cgpa
    form.max_active_arrears.data = drive.max_active_arrears
    form.max_cleared_arrears.data = drive.max_cleared_arrears
    form.min_tenth_percentage.data = drive.min_tenth_percentage
    form.min_twelfth_percentage.data = drive.min_twelfth_percentage
    form.min_skill_match_percentage.data = drive.min_skill_match_percentage
    form.allowed_department_ids.data = list(drive.allowed_department_ids or [])
    form.required_skill_ids.data = list(drive.required_skill_ids)
    form.require_verified_academics.data = drive.require_verified_academics


@officer_bp.route("/drives", methods=["GET", "POST"])
@officer_required
def drives():
    drive_id = request.args.get("edit", type=int) or request.form.get("drive_id", type=int)
    editing = db.session.get(CompanyDrive, drive_id) if drive_id else None
    if drive_id and editing is None:
        abort(404)

    form = DriveForm()
    form.allowed_department_ids.choices = _department_choices()
    form.required_skill_ids.choices = _skill_choices()

    if request.method == "GET" and editing is not None:
        _populate_drive_form(form, editing)

    if form.validate_on_submit():
        saved = drive_service.save_drive(
            form.data, drive=editing, actor=current_user, request=request
        )
        verb = "updated" if editing else "created"
        flash(f"Drive {saved.company_name} ({saved.role_title}) {verb}.", "success")
        return redirect(url_for("officer.drives"))

    if request.method == "POST":
        _flash_form_errors(form)

    all_drives = CompanyDrive.query.order_by(CompanyDrive.drive_date.asc(), CompanyDrive.id.desc()).all()
    return render_template(
        "officer/drives.html",
        drives=all_drives,
        form=form,
        editing=editing,
        drive_status=DriveStatus,
    )


# ---------------------------------------------------------------------------
# Ranking & Shortlist
# ---------------------------------------------------------------------------
@officer_bp.get("/shortlist")
@officer_required
def shortlist():
    all_drives = CompanyDrive.query.order_by(CompanyDrive.drive_date.asc(), CompanyDrive.id.desc()).all()
    drive_id = request.args.get("drive", type=int)
    selected_drive = db.session.get(CompanyDrive, drive_id) if drive_id else (all_drives[0] if all_drives else None)

    applications = []
    other_students = []
    if selected_drive is not None:
        applications = drive_service.ranked_applications(selected_drive)
        db.session.commit()
        applied_ids = {app.student_id for app in applications}
        other_students = (
            Student.query.filter(~Student.id.in_(applied_ids)).order_by(Student.full_name).all()
            if applied_ids
            else Student.query.order_by(Student.full_name).all()
        )

    return render_template(
        "officer/shortlist.html",
        drives=all_drives,
        selected_drive=selected_drive,
        applications=applications,
        other_students=other_students,
        decision_form=ShortlistDecisionForm(),
        app_status=ApplicationStatus,
    )


@officer_bp.post("/shortlist/<int:application_id>/decide")
@officer_required
def decide_shortlist(application_id):
    application = db.session.get(DriveApplication, application_id)
    if application is None:
        abort(404)

    form = ShortlistDecisionForm()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(url_for("officer.shortlist", drive=application.drive_id))

    ok, error = drive_service.decide_application(
        application,
        decision=form.decision.data,
        remark=form.remark.data or "",
        is_override=bool((form.override_reason.data or "").strip()),
        override_reason=form.override_reason.data or "",
        actor=current_user,
        request=request,
    )
    flash(
        f"Updated {application.student.full_name} to {form.decision.data}." if ok else error,
        "success" if ok else "danger",
    )
    return redirect(url_for("officer.shortlist", drive=application.drive_id))


@officer_bp.post("/shortlist/<int:drive_id>/override")
@officer_required
def override_shortlist(drive_id):
    drive = db.session.get(CompanyDrive, drive_id)
    if drive is None:
        abort(404)

    student_id = request.form.get("student_id", type=int)
    student = db.session.get(Student, student_id) if student_id else None
    if student is None:
        flash("Select a student to override into the shortlist.", "warning")
        return redirect(url_for("officer.shortlist", drive=drive_id))

    _, error = drive_service.override_shortlist_student(
        drive,
        student,
        override_reason=request.form.get("override_reason", ""),
        remark=request.form.get("remark", ""),
        actor=current_user,
        request=request,
    )
    if error:
        flash(error, "danger")
    else:
        flash(f"{student.full_name} shortlisted via documented override.", "success")
    return redirect(url_for("officer.shortlist", drive=drive_id))


@officer_bp.post("/shortlist/<int:drive_id>/notify")
@officer_required
def notify_shortlist(drive_id):
    drive = db.session.get(CompanyDrive, drive_id)
    if drive is None:
        abort(404)
    count = drive_service.notify_shortlisted(drive, actor=current_user, request=request)
    if count:
        flash(f"Notified {count} newly shortlisted/selected candidate(s).", "success")
    else:
        flash("No unnotified shortlisted or selected candidates.", "info")
    return redirect(url_for("officer.shortlist", drive=drive_id))


@officer_bp.get("/shortlist/<int:drive_id>/export")
@officer_required
def export_shortlist(drive_id):
    drive = db.session.get(CompanyDrive, drive_id)
    if drive is None:
        abort(404)

    applications = drive_service.ranked_applications(drive)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Rank",
            "Register Number",
            "Student Name",
            "Department",
            "Overall Score",
            "Skill Match %",
            "Match Score",
            "Eligibility",
            "Status",
            "Overridden",
            "Override Reason",
        ]
    )
    for app in applications:
        writer.writerow(
            [
                app.rank_in_drive or "",
                app.student.register_number,
                app.student.full_name,
                app.student.department_code,
                app.overall_score_at_apply or "",
                app.skill_match_at_apply or "",
                app.match_score_at_apply or "",
                app.eligibility_status.value,
                app.status.value,
                "Yes" if app.is_overridden else "No",
                app.override_reason or "",
            ]
        )
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="shortlist_drive_{drive.id}.csv"'
        },
    )


# ---------------------------------------------------------------------------
# Student Directory & 360° Student Profile
# ---------------------------------------------------------------------------
@officer_bp.get("/students")
@officer_required
def students():
    q = (request.args.get("q") or "").strip()
    dept_id = request.args.get("department", type=int)
    verified_only = request.args.get("verified") == "1"
    sort_by = request.args.get("sort") or "score_desc"
    page = max(1, request.args.get("page", 1, type=int))
    per_page = 15

    query = Student.query
    if dept_id:
        query = query.filter(Student.department_id == dept_id)
    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(
                Student.full_name.ilike(like),
                Student.register_number.ilike(like),
            )
        )

    all_students = query.order_by(Student.full_name.asc()).all()
    rows = []
    for s in all_students:
        academic = s.academic_profile
        is_verified = academic is not None and academic.verification_status == ReviewStatus.APPROVED
        if verified_only and not is_verified:
            continue
        score = scoring.score_for(s) or scoring.recompute_student(s)
        rows.append(
            {
                "student": s,
                "academic": academic,
                "is_verified": is_verified,
                "overall_score": float(score.overall_score) if score else 0.0,
                "cgpa": float(academic.cgpa) if (academic and academic.cgpa is not None) else 0.0,
                "active_arrears": academic.active_arrears if academic else 0,
            }
        )

    db.session.commit()

    if sort_by == "name_asc":
        rows.sort(key=lambda r: r["student"].full_name.lower())
    elif sort_by == "cgpa_desc":
        rows.sort(key=lambda r: (-r["cgpa"], r["student"].full_name.lower()))
    else:
        rows.sort(key=lambda r: (-r["overall_score"], r["student"].full_name.lower()))

    total = len(rows)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, total_pages)
    start = (page - 1) * per_page
    paged_rows = rows[start : start + per_page]

    return render_template(
        "officer/students.html",
        rows=paged_rows,
        departments=Department.query.filter_by(is_active=True).order_by(Department.code).all(),
        q=q,
        dept_id=dept_id,
        verified_only=verified_only,
        sort_by=sort_by,
        page=page,
        total_pages=total_pages,
        total=total,
    )


@officer_bp.get("/students/<int:student_id>")
@officer_required
def student_detail(student_id):
    student = db.session.get(Student, student_id)
    if student is None:
        abort(404)

    score = scoring.score_for(student) or scoring.recompute_student(student)
    if score is not None:
        db.session.commit()

    component_rows = []
    if score is not None:
        for component in scoring.COMPONENTS:
            component_rows.append(
                {
                    "label": component.value.replace("_", " ").title(),
                    "score": float(score.component_score(component)),
                    "weight": float(score.weight_version.weight_for(component)),
                }
            )

    return render_template(
        "officer/student_profile.html",
        student=student,
        academic=student.academic_profile,
        semester_marks=student.semester_marks,
        confirmed_resume=scoring.confirmed_resume(student),
        certificates=student.certificates,
        activities=student.activities,
        attempts=test_service.student_results(student),
        applications=student.applications,
        score=score,
        rank=scoring.rank_of(student) if score is not None else None,
        cohort=scoring.department_cohort(student.department_id) if score is not None else 0,
        component_rows=component_rows,
    )


# ---------------------------------------------------------------------------
# Placement Reports & Institutional Analytics
# ---------------------------------------------------------------------------
def _build_report_rows():
    departments = Department.query.filter_by(is_active=True).order_by(Department.code).all()
    dept_rows = []
    for dept in departments:
        students_in_dept = Student.query.filter_by(department_id=dept.id).all()
        total = len(students_in_dept)
        verified = sum(
            1
            for s in students_in_dept
            if s.academic_profile and s.academic_profile.verification_status == ReviewStatus.APPROVED
        )
        placed = sum(
            1
            for s in students_in_dept
            if any(app.status == ApplicationStatus.SELECTED for app in s.applications)
        )
        shortlisted = sum(
            1
            for s in students_in_dept
            if any(
                app.status in (ApplicationStatus.SHORTLISTED, ApplicationStatus.SELECTED)
                for app in s.applications
            )
        )
        scores = [
            float(sc.overall_score)
            for s in students_in_dept
            if (sc := scoring.score_for(s)) is not None
        ]
        avg_score = round(sum(scores) / len(scores), 2) if scores else 0.0
        dept_rows.append(
            {
                "code": dept.code,
                "name": dept.name,
                "total": total,
                "verified": verified,
                "shortlisted": shortlisted,
                "placed": placed,
                "avg_score": avg_score,
            }
        )
    return dept_rows


@officer_bp.get("/reports")
@officer_required
def reports():
    dept_rows = _build_report_rows()
    totals = {
        "students": sum(r["total"] for r in dept_rows),
        "verified": sum(r["verified"] for r in dept_rows),
        "shortlisted": sum(r["shortlisted"] for r in dept_rows),
        "placed": sum(r["placed"] for r in dept_rows),
        "drives": CompanyDrive.query.count(),
        "applications": DriveApplication.query.filter(
            DriveApplication.status != ApplicationStatus.WITHDRAWN
        ).count(),
    }

    drive_rows = [
        {
            "company_name": d.company_name,
            "role_title": d.role_title,
            "package_lpa": float(d.package_lpa) if d.package_lpa else None,
            "status": d.status.value,
            "applied": sum(1 for a in d.applications if a.status != ApplicationStatus.WITHDRAWN),
            "shortlisted": sum(
                1 for a in d.applications if a.status == ApplicationStatus.SHORTLISTED
            ),
            "selected": sum(1 for a in d.applications if a.status == ApplicationStatus.SELECTED),
        }
        for d in CompanyDrive.query.order_by(CompanyDrive.drive_date.asc(), CompanyDrive.id.desc()).all()
    ]

    return render_template(
        "officer/reports.html",
        dept_rows=dept_rows,
        drive_rows=drive_rows,
        totals=totals,
    )


@officer_bp.get("/reports/export")
@officer_required
def export_reports():
    dept_rows = _build_report_rows()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["Department Code", "Department Name", "Students", "Verified Academics", "Shortlisted", "Placed", "Avg Score"]
    )
    for r in dept_rows:
        writer.writerow(
            [r["code"], r["name"], r["total"], r["verified"], r["shortlisted"], r["placed"], r["avg_score"]]
        )
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": 'attachment; filename="placement_summary_report.csv"'},
    )
