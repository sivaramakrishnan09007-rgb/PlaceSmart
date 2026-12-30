"""Student zone.

Phase 2 shipped the role-protected dashboard; phase 3 added Profile &
Academics; phase 4 added certificate and activity submissions with proof
uploads; phase 5 adds the resume review screen with parsing, the ATS
checklist and version history; phase 6 adds the timed online tests (list, exam
window, results and answer-key review). Later phases attach drives.
"""

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user

from app.extensions import db
from app.forms.academics import ProfileForm, SemesterMarkForm
from app.forms.resumes import ResumeSkillForm, ResumeUploadForm
from app.forms.uploads import ActivityForm, CertificateForm
from app.models.academic import SemesterMark
from app.models.activity import Activity
from app.models.certificate import Certificate
from app.models.drive import CompanyDrive, DriveApplication
from app.models.enums import ApplicationStatus, AttemptStatus, DriveStatus, ResumeStatus, ReviewStatus
from app.models.resume import Resume, ResumeSkill
from app.models.skill import Skill
from app.models.testing import Test, TestAttempt
from app.security import current_student, owned_by_student, student_required
from app.services import academics, drives as drive_service, resumes, scoring, submissions
from app.services import testing as test_service

student_bp = Blueprint("student", __name__, url_prefix="/student")


@student_bp.get("/dashboard")
@student_required
def dashboard():
    student = current_student()

    certificates = list(student.certificates)
    activities = list(student.activities)

    summary = {
        "profile_completion": student.profile_completion,
        "cgpa": student.cgpa,
        "active_arrears": student.active_arrears,
        "certificates_total": len(certificates),
        "certificates_approved": sum(
            1 for c in certificates if c.review_status == ReviewStatus.APPROVED
        ),
        "activities_total": len(activities),
        "activities_approved": sum(
            1 for a in activities if a.review_status == ReviewStatus.APPROVED
        ),
        "resume_confirmed": bool(student.confirmed_resume),
    }

    # Refresh this student's snapshot against the active weight version so the
    # dashboard always reflects the latest verified data. The snapshot table is
    # a derived cache; recomputing it here is idempotent.
    score = scoring.recompute_student(student)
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
        "student/dashboard.html",
        student=student,
        user=current_user,
        summary=summary,
        score=score,
        rank=scoring.rank_of(student) if score is not None else None,
        cohort=scoring.department_cohort(student.department_id) if score is not None else 0,
        component_rows=component_rows,
    )


# ---------------------------------------------------------------------------
# Profile & Academics
# ---------------------------------------------------------------------------
def _populate_profile_form(form: ProfileForm, student, academic) -> None:
    form.full_name.data = student.full_name
    form.phone.data = student.phone
    form.date_of_birth.data = student.date_of_birth
    form.linkedin_url.data = student.linkedin_url
    form.tenth_percentage.data = academic.tenth_percentage
    form.twelfth_percentage.data = academic.twelfth_percentage
    form.cgpa.data = academic.cgpa
    form.active_arrears.data = academic.active_arrears
    form.cleared_arrears.data = academic.cleared_arrears


@student_bp.route("/profile", methods=["GET", "POST"])
@student_required
def profile():
    student = current_student()
    # The row is created lazily and only persisted when the student actually
    # saves; on a plain GET it exists just for the lifetime of this request.
    academic = academics.ensure_academic_profile(student)
    locked = academics.is_academic_locked(academic)

    form = ProfileForm()
    if form.validate_on_submit():
        ok, error = academics.save_profile(
            student,
            full_name=form.full_name.data,
            phone=form.phone.data,
            date_of_birth=form.date_of_birth.data,
            linkedin_url=form.linkedin_url.data,
            tenth_percentage=form.tenth_percentage.data,
            twelfth_percentage=form.twelfth_percentage.data,
            cgpa=form.cgpa.data,
            active_arrears=form.active_arrears.data,
            cleared_arrears=form.cleared_arrears.data,
            request=request,
        )
        if ok:
            flash("Profile and academic details saved.", "success")
            return redirect(url_for("student.profile"))
        flash(error, "warning")

    if request.method == "GET":
        _populate_profile_form(form, student, academic)

    return render_template(
        "student/profile.html",
        student=student,
        academic=academic,
        form=form,
        semester_form=SemesterMarkForm(),
        semester_marks=sorted(student.semester_marks, key=lambda m: m.semester_no),
        locked=locked,
        academic_score=academics.academic_score(academic),
        formula=academics.ACADEMIC_FORMULA,
        review_status=ReviewStatus,
    )


@student_bp.post("/profile/semesters")
@student_required
def save_semester():
    student = current_student()
    form = SemesterMarkForm()
    if not form.validate_on_submit():
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
        return redirect(url_for("student.profile"))

    mark, error = academics.save_semester(
        student,
        semester_no=form.semester_no.data,
        sgpa=form.sgpa.data,
        active_arrears=form.active_arrears.data,
        request=request,
    )
    if error:
        flash(error, "warning")
    else:
        flash(f"Semester {mark.semester_no} saved and sent for verification.", "success")
    return redirect(url_for("student.profile"))


@student_bp.post("/profile/semesters/<int:mark_id>/delete")
@student_required
def delete_semester(mark_id):
    student = current_student()
    mark = owned_by_student(db.session.get(SemesterMark, mark_id), student)

    ok, error = academics.delete_semester(student, mark, request=request)
    if ok:
        flash("Semester record removed.", "success")
    else:
        flash(error, "warning")
    return redirect(url_for("student.profile"))


# ---------------------------------------------------------------------------
# Certificates
# ---------------------------------------------------------------------------
def _upload_context() -> dict:
    extensions = sorted(current_app.config["PROOF_EXTENSIONS"])
    return {
        "accept": ",".join(f".{e}" for e in extensions),
        "max_mb": current_app.config["MAX_UPLOAD_MB"],
    }


@student_bp.get("/certificates")
@student_required
def certificates():
    student = current_student()
    return render_template(
        "student/certificates.html",
        student=student,
        form=CertificateForm(),
        certificates=sorted(student.certificates, key=lambda c: c.created_at, reverse=True),
        review_status=ReviewStatus,
        **_upload_context(),
    )


@student_bp.post("/certificates")
@student_required
def upload_certificate():
    student = current_student()
    form = CertificateForm()
    if not form.validate_on_submit():
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
        return redirect(url_for("student.certificates"))

    certificate, error = submissions.submit_certificate(
        student,
        cert_type=form.cert_type.data,
        title=form.title.data,
        issuer=form.issuer.data,
        issued_on=form.issued_on.data,
        credential_id=form.credential_id.data,
        proof_file=form.proof.data,
        request=request,
    )
    if error:
        flash(error, "danger")
    else:
        flash(f"“{certificate.title}” was submitted and is awaiting verification.", "success")
    return redirect(url_for("student.certificates"))


@student_bp.post("/certificates/<int:certificate_id>/delete")
@student_required
def delete_certificate(certificate_id):
    student = current_student()
    certificate = owned_by_student(db.session.get(Certificate, certificate_id), student)

    ok, error = submissions.delete_certificate(certificate, request=request)
    if ok:
        flash("Certificate withdrawn.", "success")
    else:
        flash(error, "warning")
    return redirect(url_for("student.certificates"))


# ---------------------------------------------------------------------------
# Activities
# ---------------------------------------------------------------------------
@student_bp.get("/activities")
@student_required
def activities():
    student = current_student()
    return render_template(
        "student/activities.html",
        student=student,
        form=ActivityForm(),
        activities=sorted(student.activities, key=lambda a: a.created_at, reverse=True),
        review_status=ReviewStatus,
        **_upload_context(),
    )


@student_bp.post("/activities")
@student_required
def create_activity():
    student = current_student()
    form = ActivityForm()
    if not form.validate_on_submit():
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
        return redirect(url_for("student.activities"))

    activity, error = submissions.submit_activity(
        student,
        activity_type=form.activity_type.data,
        title=form.title.data,
        organization=form.organization.data,
        description=form.description.data,
        event_date=form.event_date.data,
        is_winner=form.is_winner.data,
        award_position=form.award_position.data,
        proof_file=form.proof.data,
        request=request,
    )
    if error:
        flash(error, "danger")
    else:
        flash(f"“{activity.title}” was submitted and is awaiting verification.", "success")
    return redirect(url_for("student.activities"))


@student_bp.post("/activities/<int:activity_id>/delete")
@student_required
def delete_activity(activity_id):
    student = current_student()
    activity = owned_by_student(db.session.get(Activity, activity_id), student)

    ok, error = submissions.delete_activity(activity, request=request)
    if ok:
        flash("Activity withdrawn.", "success")
    else:
        flash(error, "warning")
    return redirect(url_for("student.activities"))


# ---------------------------------------------------------------------------
# Resume review
# ---------------------------------------------------------------------------
def _skill_choices(selected: Resume | None) -> list[tuple[int, str]]:
    """Skills not already on ``selected``, for the 'add a skill' dropdown."""
    taken = {row.skill_id for row in selected.skills} if selected else set()
    choices: list[tuple[int, str]] = [(0, "Choose a skill…")]
    for skill in Skill.query.filter_by(is_active=True).order_by(Skill.name):
        if skill.id not in taken:
            choices.append((skill.id, f"{skill.name} · {skill.category}"))
    return choices


@student_bp.get("/resume")
@student_required
def resume():
    student = current_student()
    history = sorted(student.resumes, key=lambda item: item.version, reverse=True)

    selected = resumes.current_resume(student)
    requested_id = request.args.get("version", type=int)
    if requested_id is not None:
        selected = owned_by_student(db.session.get(Resume, requested_id), student)

    skill_form = ResumeSkillForm()
    skill_form.skill.choices = _skill_choices(selected)

    return render_template(
        "student/resume.html",
        student=student,
        history=history,
        selected=selected,
        upload_form=ResumeUploadForm(),
        skill_form=skill_form,
        checklist=resumes.ats_checklist_for(selected) if selected else [],
        resume_score=resumes.resume_score(selected),
        formula=resumes.RESUME_FORMULA,
        resume_status=ResumeStatus,
        accept=",".join(f".{ext}" for ext in sorted(current_app.config["RESUME_EXTENSIONS"])),
        max_mb=current_app.config["MAX_UPLOAD_MB"],
    )


@student_bp.post("/resume/upload")
@student_required
def upload_resume():
    student = current_student()
    form = ResumeUploadForm()
    if not form.validate_on_submit():
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
        return redirect(url_for("student.resume"))

    record, error = resumes.submit_resume(
        student, file_storage=form.document.data, request=request
    )
    if error:
        flash(error, "danger")
    else:
        warning = resumes.checklist_warning(record.raw_text or "")
        if warning:
            flash(warning, "warning")
        else:
            flash(
                f"Version {record.version} analysed — {record.skill_count} skill(s) detected. "
                "Review it below and confirm when it looks right.",
                "success",
            )
    return redirect(url_for("student.resume"))


@student_bp.post("/resume/<int:resume_id>/confirm")
@student_required
def confirm_resume(resume_id):
    student = current_student()
    record = owned_by_student(db.session.get(Resume, resume_id), student)

    ok, error = resumes.confirm_resume(student, record, request=request)
    if ok:
        flash(
            f"Version {record.version} confirmed. It now feeds your Resume score.",
            "success",
        )
    else:
        flash(error, "warning")
    return redirect(url_for("student.resume", version=record.id))


@student_bp.post("/resume/<int:resume_id>/discard")
@student_required
def discard_resume(resume_id):
    student = current_student()
    record = owned_by_student(db.session.get(Resume, resume_id), student)

    ok, error = resumes.discard_resume(student, record, request=request)
    if ok:
        flash("Resume version removed.", "success")
    else:
        flash(error, "warning")
    return redirect(url_for("student.resume"))


@student_bp.post("/resume/<int:resume_id>/skills")
@student_required
def add_resume_skill(resume_id):
    student = current_student()
    record = owned_by_student(db.session.get(Resume, resume_id), student)

    form = ResumeSkillForm()
    form.skill.choices = _skill_choices(record)
    if not form.validate_on_submit():
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
        return redirect(url_for("student.resume", version=record.id))

    ok, error = resumes.add_skill(student, record, skill_id=form.skill.data, request=request)
    if ok:
        flash("Skill added to this version.", "success")
    else:
        flash(error, "warning")
    return redirect(url_for("student.resume", version=record.id))


@student_bp.post("/resume/skills/<int:resume_skill_id>/delete")
@student_required
def delete_resume_skill(resume_skill_id):
    student = current_student()
    row = db.session.get(ResumeSkill, resume_skill_id)
    if row is None:
        abort(404)
    record = owned_by_student(row.resume, student)

    ok, error = resumes.remove_skill(student, record, row, request=request)
    if ok:
        flash("Skill removed from this version.", "success")
    else:
        flash(error, "warning")
    return redirect(url_for("student.resume", version=record.id))


# ---------------------------------------------------------------------------
# Online tests
# ---------------------------------------------------------------------------
@student_bp.get("/tests")
@student_required
def tests():
    student = current_student()

    rows = []
    for test in test_service.visible_tests(student):
        used = test_service.attempts_used(test, student)
        allowed, reason = test_service.can_attempt(test, student)
        rows.append(
            {
                "test": test,
                "question_count": len(test.questions),
                "used": used,
                "remaining": max(0, (test.max_attempts or 1) - used),
                "open": test_service.open_attempt(test, student),
                "latest": test_service.latest_attempt(test, student),
                "best": test_service.best_percentage(test, student),
                "can_start": allowed,
                "reason": reason,
                "is_open": test.is_open(),
            }
        )

    return render_template(
        "student/tests.html",
        student=student,
        rows=rows,
        attempt_status=AttemptStatus,
    )


@student_bp.get("/tests/<int:test_id>/take")
@student_required
def take_test(test_id):
    student = current_student()
    test = db.session.get(Test, test_id)
    if test is None or not test.is_published:
        abort(404)

    attempt, error = test_service.start_or_resume(test, student, request=request)
    if error:
        flash(error, "warning")
        return redirect(url_for("student.tests"))

    return render_template(
        "student/test_window.html",
        student=student,
        test=test,
        attempt=attempt,
        paper=test_service.build_paper(attempt),
        remaining=attempt.seconds_remaining,
    )


def _answers_from_form(form) -> list[dict]:
    """Turn the exam form's ``q_<id>`` radio groups into answer payloads."""
    answers = []
    for key in form.keys():
        if not key.startswith("q_") or not key[2:].isdigit():
            continue
        question_id = key[2:]
        selected = form.get(key)
        answers.append(
            {
                "question_id": int(question_id),
                "selected_index": selected if selected not in (None, "") else None,
                "marked": form.get(f"mark_{question_id}") is not None,
            }
        )
    return answers


@student_bp.post("/tests/attempts/<int:attempt_id>/autosave")
@student_required
def autosave_attempt(attempt_id):
    student = current_student()
    attempt = owned_by_student(db.session.get(TestAttempt, attempt_id), student)
    test_service.load_attempt(attempt, request=request)

    if attempt.status != AttemptStatus.IN_PROGRESS:
        return jsonify(
            {"expired": True, "redirect": url_for("student.result_detail", attempt_id=attempt.id)}
        ), 409

    payload = request.get_json(silent=True) or {}
    ok, error = test_service.save_answers(attempt, payload.get("answers") or [], request=request)
    if not ok:
        if attempt.status != AttemptStatus.IN_PROGRESS:
            return jsonify(
                {"expired": True, "redirect": url_for("student.result_detail", attempt_id=attempt.id)}
            ), 409
        return jsonify({"saved": False, "error": error}), 400

    return jsonify(
        {
            "saved": True,
            "remaining_seconds": attempt.seconds_remaining,
            "answered": attempt.answered_count,
            "saved_at": attempt.last_autosave_at.strftime("%H:%M:%S"),
        }
    )


@student_bp.post("/tests/attempts/<int:attempt_id>/submit")
@student_required
def submit_attempt(attempt_id):
    student = current_student()
    attempt = owned_by_student(db.session.get(TestAttempt, attempt_id), student)

    if attempt.status != AttemptStatus.IN_PROGRESS:
        flash("That attempt has already been submitted.", "info")
    else:
        ok, _error = test_service.save_answers(
            attempt, _answers_from_form(request.form), request=request
        )
        if not ok:
            # save_answers already auto-submitted the attempt when time lapsed.
            flash("Time was up — your attempt was submitted automatically.", "warning")
        else:
            test_service.submit(attempt, request=request)
            flash("Your test was submitted. Here is your result.", "success")

    return redirect(url_for("student.result_detail", attempt_id=attempt.id))


@student_bp.get("/results")
@student_required
def results():
    student = current_student()
    return render_template(
        "student/results.html",
        student=student,
        results=test_service.student_results(student),
        attempt_status=AttemptStatus,
    )


@student_bp.get("/results/<int:attempt_id>")
@student_required
def result_detail(attempt_id):
    student = current_student()
    attempt = owned_by_student(db.session.get(TestAttempt, attempt_id), student)

    if attempt.status == AttemptStatus.IN_PROGRESS:
        flash("That attempt is still open — resume it below.", "info")
        return redirect(url_for("student.take_test", test_id=attempt.test_id))

    return render_template(
        "student/result_detail.html",
        student=student,
        attempt=attempt,
        summary=test_service.result_summary(attempt),
        review=test_service.review_paper(attempt),
        attempt_status=AttemptStatus,
    )


# ---------------------------------------------------------------------------
# Company Drives
# ---------------------------------------------------------------------------
@student_bp.get("/drives")
@student_required
def drives():
    student = current_student()
    filter_mode = (request.args.get("filter") or "all").strip().lower()

    all_drives = (
        CompanyDrive.query.filter(CompanyDrive.status != DriveStatus.DRAFT)
        .order_by(CompanyDrive.drive_date.asc(), CompanyDrive.id.desc())
        .all()
    )
    apps_by_drive = {
        app.drive_id: app
        for app in DriveApplication.query.filter_by(student_id=student.id).all()
    }

    rows = []
    for drive in all_drives:
        evaluation = drive_service.evaluate_eligibility(student, drive)
        application = apps_by_drive.get(drive.id)
        if filter_mode == "eligible" and not evaluation["eligible"]:
            continue
        if filter_mode == "applied" and (
            application is None or application.status == ApplicationStatus.WITHDRAWN
        ):
            continue
        rows.append(
            {
                "drive": drive,
                "evaluation": evaluation,
                "application": application,
            }
        )

    return render_template(
        "student/drives.html",
        student=student,
        rows=rows,
        filter_mode=filter_mode,
        app_status=ApplicationStatus,
    )


@student_bp.post("/drives/<int:drive_id>/apply")
@student_required
def apply_drive(drive_id):
    student = current_student()
    drive = db.session.get(CompanyDrive, drive_id)
    if drive is None or drive.status == DriveStatus.DRAFT:
        abort(404)

    application, error = drive_service.apply_to_drive(student, drive, request=request)
    if error:
        flash(error, "warning")
    else:
        flash(f"Application submitted to {drive.company_name} ({drive.role_title}).", "success")
    return redirect(url_for("student.drives"))


@student_bp.post("/drives/<int:drive_id>/withdraw")
@student_required
def withdraw_drive(drive_id):
    student = current_student()
    drive = db.session.get(CompanyDrive, drive_id)
    if drive is None:
        abort(404)

    ok, error = drive_service.withdraw_application(student, drive, request=request)
    flash("Application withdrawn." if ok else error, "info" if ok else "warning")
    return redirect(url_for("student.drives"))
