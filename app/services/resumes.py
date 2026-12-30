"""Resume analysis: upload, text extraction, skill parsing and the ATS checklist.

Flow
----
1. A student uploads a PDF or DOCX. The file goes through
   :mod:`app.services.storage` (extension + magic-byte + MIME checks) and lands
   in the ``resumes/`` bucket — never inside ``static/``.
2. The text is extracted **server-side** (``pdfplumber`` for PDF, ``python-docx``
   for DOCX). A scanned, image-only PDF yields no text; the student is told.
3. The text is scanned against the skill dictionary (canonical names *and*
   aliases, via :func:`app.models.skill.normalize_skill_term`) and the
   ``Projects`` / ``Internships`` / ``Experience`` sections are parsed into rows.
4. The version is stored as ``pending_review``. The student reviews it, may add
   or remove skills, and then **confirms** it. Confirming locks the version and
   supersedes the previously confirmed one, so exactly one version feeds the
   Resume (R) score at a time.

Scoring
-------
The R component (0–100) is computed here and re-used by the phase 7 scoring
service. Values are always recomputed on the server; the browser never sends a
score:

    40 × min(skills, 12)/12  +  25 × min(projects, 3)/3
    +  20 × min(internships, 2)/2  +  15 × (checklist items passed / total)
"""

import re
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO

from flask import current_app

from app.extensions import db
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.enums import ResumeStatus, UploadKind
from app.models.resume import (
    Resume,
    ResumeExperience,
    ResumeInternship,
    ResumeProject,
    ResumeSkill,
)
from app.models.skill import Skill, normalize_skill_term
from app.services import resume_ai, storage

# --- scoring constants (documented above and shown to the student) ---------
MAX_SKILLS_SCORED = 12
MAX_PROJECTS_SCORED = 3
MAX_INTERNSHIPS_SCORED = 2
SKILL_POINTS = Decimal("40")
PROJECT_POINTS = Decimal("25")
INTERNSHIP_POINTS = Decimal("20")
CHECKLIST_POINTS = Decimal("15")

RESUME_FORMULA = (
    "40 × min(skills, 12)/12  +  25 × min(projects, 3)/3  +  "
    "20 × min(internships, 2)/2  +  15 × (checklist passed / total)"
)

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")


# ---------------------------------------------------------------------------
# 1. Text extraction
# ---------------------------------------------------------------------------
def extract_text(data: bytes, extension: str) -> str:
    """Pull the plain text out of a PDF/DOCX. Never raises — returns ``""``."""
    if not data:
        return ""
    if extension == "pdf":
        return _extract_pdf(data)
    if extension == "docx":
        return _extract_docx(data)
    return ""


def _extract_pdf(data: bytes) -> str:
    try:
        import pdfplumber
    except ImportError:  # pragma: no cover - dependency is pinned in requirements
        return ""
    try:
        with pdfplumber.open(BytesIO(data)) as document:
            pages = [(page.extract_text() or "") for page in document.pages]
    except Exception:
        # A malformed, encrypted or image-only PDF is not an error we can fix;
        # the checklist will simply flag "not machine-readable".
        return ""
    return "\n".join(pages).strip()


def _extract_docx(data: bytes) -> str:
    try:
        from docx import Document
    except ImportError:  # pragma: no cover
        return ""
    try:
        document = Document(BytesIO(data))
    except Exception:
        return ""
    lines = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            lines.extend(cell.text for cell in row.cells)
    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# 2. Skill recognition
# ---------------------------------------------------------------------------
def _skill_index() -> dict:
    """``normalized term -> (Skill, confidence)`` for every active skill.

    Canonical names win over aliases: the name is inserted first and later
    aliases never overwrite an existing key.
    """
    index: dict[str, tuple[Skill, float]] = {}
    for skill in Skill.query.filter_by(is_active=True).all():
        name_term = normalize_skill_term(skill.name)
        if name_term:
            index[name_term] = (skill, 1.0)
        for alias in skill.aliases:
            if alias.normalized and alias.normalized not in index:
                index[alias.normalized] = (skill, 0.8)
    return index


def _term_pattern(term: str) -> re.Pattern:
    # Whole-token matching so "Java" never matches inside "JavaScript" and a
    # lone "C" never matches the "c" in "CSS".
    return re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])")


def extract_skills(text: str) -> list[dict]:
    """Return ``[{skill, term, confidence}]`` for skills mentioned in ``text``."""
    normalized = normalize_skill_term(text)
    if not normalized:
        return []

    index = _skill_index()
    found: dict[int, dict] = {}
    # Longest term first so "Node.js" is reported ahead of a bare "node".
    for term in sorted(index, key=len, reverse=True):
        skill, confidence = index[term]
        if skill.id in found:
            continue
        if _term_pattern(term).search(normalized):
            found[skill.id] = {"skill": skill, "term": term, "confidence": confidence}
    return [found[key] for key in sorted(found, key=lambda k: found[k]["skill"].name)]


# ---------------------------------------------------------------------------
# 3. Section parsing (projects / internships / experience)
# ---------------------------------------------------------------------------
_SECTION_HEADINGS = {
    "projects": {"project", "projects", "academic projects", "personal projects", "projects undertaken"},
    "internships": {"internship", "internships", "internship experience", "industrial training",
                    "industrial experience", "training"},
    "experiences": {"experience", "work experience", "professional experience", "employment",
                    "volunteering", "volunteer experience", "extra curricular", "extracurricular",
                    "co curricular", "cocurricular"},
}

_BULLET = re.compile(r"^\s*(?:[-•*·▪◦‣]|\d+[.)])\s*")
_TITLE_SPLIT = re.compile(r"\s*(?:[—–|]|:|\s-\s|,)\s*")

_MONTHS_WORD = re.compile(r"(\d+)\s*\+?\s*(?:months?|mos?)\b", re.IGNORECASE)
_MONTH_NAMES = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9,
    "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_MONTH_RANGE = re.compile(
    r"([A-Za-z]{3,9})\.?\s+(\d{4})\s*(?:[–\-]|to)\s*([A-Za-z]{3,9}|present|current|till date|date)"
    r"\.?\s*(\d{4})?",
    re.IGNORECASE,
)


def _heading_key(line: str) -> str | None:
    """Map a line to a section key when it is a heading, else ``None``."""
    stripped = line.strip().strip(":").strip("* ").strip()
    if not stripped or len(stripped) > 45 or _BULLET.match(line):
        return None
    lowered = re.sub(r"[^a-z ]+", " ", stripped.lower())
    lowered = re.sub(r"\s+", " ", lowered).strip()
    if not lowered:
        return None
    for key, phrases in _SECTION_HEADINGS.items():
        if lowered in phrases:
            return key
    return None


def _split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current = "head"
    sections[current] = []
    for line in (text or "").splitlines():
        key = _heading_key(line)
        if key is not None:
            current = key
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line.strip())
    return sections


def _section_entries(lines: list[str]) -> list[str]:
    """One entry per non-empty line; a leading bullet marker is stripped.

    This is deliberately predictable: resumes list each project/role on its own
    line, so line-per-entry never merges two unrelated items together.
    """
    return [_BULLET.sub("", line).strip() for line in lines if line and line.strip()]


def _split_title(text: str) -> tuple[str, str]:
    parts = _TITLE_SPLIT.split(text.strip(), maxsplit=1)
    title = parts[0].strip()
    description = parts[1].strip() if len(parts) > 1 else ""
    return title[:200], description


def _tech_stack(text: str) -> str | None:
    names = [item["skill"].name for item in extract_skills(text)]
    return ", ".join(names[:8]) or None


def _month_index(token: str) -> int | None:
    return _MONTH_NAMES.get((token or "").strip().lower().rstrip("."))


def _months(text: str) -> int:
    match = _MONTHS_WORD.search(text)
    if match:
        return min(int(match.group(1)), 120)

    match = _MONTH_RANGE.search(text)
    if not match:
        return 0
    start = _month_index(match.group(1))
    end_token = match.group(3).lower()
    if end_token in {"present", "current", "till date", "date"}:
        now = utcnow()
        end, end_year = now.month, now.year
    else:
        end = _month_index(match.group(3))
        end_year = int(match.group(4) or match.group(2))
    if not start or not end:
        return 0
    span = (end_year - int(match.group(2))) * 12 + (end - start) + 1
    return max(0, min(span, 120))


def parse_resume(text: str) -> dict:
    """Parse raw resume text into structured rows (no writes, no DB commits)."""
    sections = _split_sections(text)

    projects = []
    for raw in _section_entries(sections.get("projects", [])):
        title, description = _split_title(raw)
        if not title:
            continue
        projects.append(
            {
                "title": title,
                "description": description or None,
                "tech_stack": _tech_stack(raw),
            }
        )

    internships = []
    for raw in _section_entries(sections.get("internships", [])):
        company, role = _split_title(raw)
        if not company:
            continue
        internships.append(
            {
                "company": company[:150],
                "role": role[:150] or None,
                "months": _months(raw),
                "description": None,
            }
        )

    experiences = []
    for raw in _section_entries(sections.get("experiences", [])):
        organization, description = _split_title(raw)
        if not organization:
            continue
        experiences.append(
            {
                "organization": organization[:150],
                "description": description or None,
                "months": _months(raw),
            }
        )

    return {
        "skills": extract_skills(text),
        "projects": projects,
        "internships": internships,
        "experiences": experiences,
    }


# ---------------------------------------------------------------------------
# 4. ATS / completeness checklist
# ---------------------------------------------------------------------------
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(\+?\d[\d\s().-]{7,}\d)")
_EDUCATION = re.compile(
    r"\b(b\.?\s?tech|b\.?\s?e\b|bachelor|master|m\.?\s?tech|degree|university|college|"
    r"institute|cgpa|sgpa|gpa|percentage|semester)\b",
    re.IGNORECASE,
)
_QUANTIFIED = re.compile(r"\d+\s*%|\b\d+\s*(?:lakh|crore|k|users|students|records|requests)\b",
                         re.IGNORECASE)


def ats_checklist(text: str, *, skills, projects, internships, experiences) -> list[dict]:
    """The ATS/completeness checklist shown to the student.

    ``skills``/``projects``/... are the child rows (or the parsed lists while
    previewing), so this works both before and after confirmation.
    """
    body = text or ""
    words = len(body.split())
    checks = [
        {
            "key": "readable",
            "label": "Machine-readable text",
            "passed": bool(body.strip()),
            "hint": "Upload a text-based PDF or DOCX (scans and photos cannot be read).",
        },
        {
            "key": "contact",
            "label": "Contact details (email or phone)",
            "passed": bool(_EMAIL.search(body) or _PHONE.search(body)),
            "hint": "Add your college email and mobile number at the top.",
        },
        {
            "key": "education",
            "label": "Education / academic details",
            "passed": bool(_EDUCATION.search(body)),
            "hint": "Mention your degree, institute and CGPA or percentage.",
        },
        {
            "key": "skills",
            "label": f"At least 5 recognised skills (found {len(skills)})",
            "passed": len(skills) >= 5,
            "hint": "List your programming languages, frameworks and tools by name.",
        },
        {
            "key": "projects",
            "label": "At least one project",
            "passed": len(projects) >= 1,
            "hint": "Add a 'Projects' section — one project per line.",
        },
        {
            "key": "experience",
            "label": "Internship or work experience",
            "passed": bool(internships or experiences),
            "hint": "Add an 'Internships' or 'Experience' section with the role and duration.",
        },
        {
            "key": "quantified",
            "label": "Quantified achievements",
            "passed": bool(_QUANTIFIED.search(body)),
            "hint": "Use numbers, e.g. 'reduced load time by 35%'.",
        },
        {
            "key": "length",
            "label": "Appropriate length (150–1200 words)",
            "passed": 150 <= words <= 1200,
            "hint": "A campus resume should be one to two pages.",
        },
    ]
    return checks


def checklist_warning(text: str) -> str | None:
    """Human-readable warning when the upload produced no usable text."""
    if (text or "").strip():
        return None
    return (
        "We could not read any text from that file. If it is a scanned copy, "
        "please upload a text-based PDF or a DOCX so the skills can be analysed."
    )


# ---------------------------------------------------------------------------
# 5. Resume read helpers
# ---------------------------------------------------------------------------
def latest_resume(student) -> Resume | None:
    return (
        Resume.query.filter_by(student_id=student.id)
        .order_by(Resume.version.desc())
        .first()
    )


def current_resume(student) -> Resume | None:
    """The confirmed resume if one exists, otherwise the newest version."""
    confirmed = (
        Resume.query.filter_by(student_id=student.id, status=ResumeStatus.CONFIRMED)
        .order_by(Resume.version.desc())
        .first()
    )
    return confirmed or latest_resume(student)


def ats_checklist_for(resume: Resume) -> list[dict]:
    return ats_checklist(
        resume.raw_text or "",
        skills=resume.skills,
        projects=resume.projects,
        internships=resume.internships,
        experiences=resume.experiences,
    )


def resume_score(resume: Resume | None) -> Decimal:
    """The Resume (R) component, 0–100. ``None`` scores 0."""
    if resume is None:
        return Decimal("0")

    skills = min(len(resume.skills), MAX_SKILLS_SCORED)
    projects = min(len(resume.projects), MAX_PROJECTS_SCORED)
    internships = min(len(resume.internships), MAX_INTERNSHIPS_SCORED)

    checklist = ats_checklist_for(resume)
    ratio = (
        Decimal(sum(1 for item in checklist if item["passed"])) / Decimal(len(checklist))
        if checklist
        else Decimal("0")
    )

    raw = (
        SKILL_POINTS * Decimal(skills) / MAX_SKILLS_SCORED
        + PROJECT_POINTS * Decimal(projects) / MAX_PROJECTS_SCORED
        + INTERNSHIP_POINTS * Decimal(internships) / MAX_INTERNSHIPS_SCORED
        + CHECKLIST_POINTS * ratio
    )
    return max(Decimal("0"), min(_HUNDRED, raw)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# 6. Writes (always audited, always transactional)
# ---------------------------------------------------------------------------
def _owns(student, resume: Resume) -> bool:
    return resume is not None and resume.student_id == student.id


def _next_version(student) -> int:
    latest = (
        db.session.query(db.func.max(Resume.version))
        .filter(Resume.student_id == student.id)
        .scalar()
    )
    return int(latest or 0) + 1


def submit_resume(student, *, file_storage, request=None) -> tuple[Resume | None, str | None]:
    """Validate, store, parse and persist a new resume version."""
    # Read the bytes once so the same document is both stored and parsed.
    data = file_storage.read() if file_storage is not None else b""
    if file_storage is not None and hasattr(file_storage, "stream"):
        try:
            file_storage.stream.seek(0)
        except (OSError, ValueError):  # pragma: no cover - defensive
            pass

    upload, error = storage.save_upload(
        file_storage,
        kind=UploadKind.RESUME,
        allowed_extensions=current_app.config["RESUME_EXTENSIONS"],
        student=student,
        uploaded_by=student.user,
        request=request,
    )
    if error:
        return None, error

    text = extract_text(data, upload.extension)
    parsed = parse_resume(text)
    ai_analysis = resume_ai.analyze_resume_text(text, parsed=parsed)

    resume = Resume(
        student_id=student.id,
        file_id=upload.id,
        version=_next_version(student),
        status=ResumeStatus.PENDING_REVIEW,
        raw_text=text or None,
        parsed_payload={
            "source": upload.original_name,
            "extension": upload.extension,
            "characters": len(text),
            "skills": [
                {"name": item["skill"].name, "term": item["term"],
                 "confidence": item["confidence"]}
                for item in parsed["skills"]
            ],
            "projects": parsed["projects"],
            "internships": parsed["internships"],
            "experiences": parsed["experiences"],
            "ai_analysis": ai_analysis,
        },
    )
    db.session.add(resume)
    db.session.flush()

    for item in parsed["skills"]:
        db.session.add(
            ResumeSkill(
                resume_id=resume.id,
                skill_id=item["skill"].id,
                evidence=(item["term"] or "")[:255] or None,
                confidence=item["confidence"],
                added_by_student=False,
            )
        )
    for project in parsed["projects"]:
        db.session.add(ResumeProject(resume_id=resume.id, **project))
    for internship in parsed["internships"]:
        db.session.add(ResumeInternship(resume_id=resume.id, **internship))
    for experience in parsed["experiences"]:
        db.session.add(ResumeExperience(resume_id=resume.id, **experience))
    db.session.flush()
    resume.recount()

    db.session.add(
        AuditLog.record(
            action="resume.uploaded",
            entity_type="resume",
            actor=student.user,
            entity_id=resume.id,
            after={
                "version": resume.version,
                "file_id": upload.id,
                "skills": resume.skill_count,
                "projects": resume.project_count,
                "internships": resume.internship_count,
            },
            request=request,
        )
    )
    db.session.commit()
    return resume, None


def confirm_resume(student, resume: Resume, *, request=None) -> tuple[bool, str | None]:
    """Lock the version in and supersede the previously confirmed one."""
    if not _owns(student, resume):
        return False, "That resume does not belong to you."
    if resume.status == ResumeStatus.CONFIRMED:
        return False, "That version is already confirmed."

    superseded = []
    for other in student.resumes:
        if other.id != resume.id and other.status == ResumeStatus.CONFIRMED:
            other.status = ResumeStatus.SUPERSEDED
            superseded.append(other.version)

    resume.confirm()
    db.session.add(
        AuditLog.record(
            action="resume.confirmed",
            entity_type="resume",
            actor=student.user,
            entity_id=resume.id,
            before={"status": ResumeStatus.PENDING_REVIEW.value},
            after={"status": resume.status.value, "superseded": superseded,
                   "skills": resume.skill_count},
            request=request,
        )
    )
    db.session.commit()
    return True, None


def discard_resume(student, resume: Resume, *, request=None) -> tuple[bool, str | None]:
    """Remove an unconfirmed version (and its file). The confirmed one is locked."""
    if not _owns(student, resume):
        return False, "That resume does not belong to you."
    if resume.status == ResumeStatus.CONFIRMED:
        return False, "The confirmed resume cannot be removed — upload a new version instead."

    upload = resume.file
    db.session.add(
        AuditLog.record(
            action="resume.discarded",
            entity_type="resume",
            actor=student.user,
            entity_id=resume.id,
            before={"version": resume.version, "status": resume.status.value},
            request=request,
        )
    )
    db.session.delete(resume)
    db.session.flush()

    if upload is not None and Resume.query.filter_by(file_id=upload.id).count() == 0:
        storage.remove_upload(upload)
    db.session.commit()
    return True, None


def add_skill(student, resume: Resume, *, skill_id, request=None) -> tuple[bool, str | None]:
    """Let the student add a skill the parser missed."""
    if not _owns(student, resume):
        return False, "That resume does not belong to you."
    if resume.status == ResumeStatus.CONFIRMED:
        return False, "A confirmed resume is locked — upload a new version to make changes."

    skill = db.session.get(Skill, skill_id)
    if skill is None:
        return False, "Choose a skill from the list."

    existing = ResumeSkill.query.filter_by(resume_id=resume.id, skill_id=skill.id).first()
    if existing is not None:
        return False, f"“{skill.name}” is already listed on this version of your resume."

    db.session.add(
        ResumeSkill(
            resume_id=resume.id,
            skill_id=skill.id,
            evidence="Added by student",
            confidence=1.0,
            added_by_student=True,
        )
    )
    db.session.flush()
    resume.recount()
    db.session.add(
        AuditLog.record(
            action="resume.skill_added",
            entity_type="resume",
            actor=student.user,
            entity_id=resume.id,
            after={"skill": skill.name, "version": resume.version},
            request=request,
        )
    )
    db.session.commit()
    return True, None


def remove_skill(student, resume: Resume, resume_skill: ResumeSkill, *,
                 request=None) -> tuple[bool, str | None]:
    if not _owns(student, resume) or resume_skill.resume_id != resume.id:
        return False, "That skill is not on this resume."
    if resume.status == ResumeStatus.CONFIRMED:
        return False, "A confirmed resume is locked — upload a new version to make changes."

    name = resume_skill.skill.name if resume_skill.skill else str(resume_skill.skill_id)
    db.session.add(
        AuditLog.record(
            action="resume.skill_removed",
            entity_type="resume",
            actor=student.user,
            entity_id=resume.id,
            before={"skill": name, "version": resume.version},
            request=request,
        )
    )
    db.session.delete(resume_skill)
    db.session.flush()
    resume.recount()
    db.session.commit()
    return True, None


def record_feedback(resume: Resume, *, officer, remark, request=None) -> tuple[bool, str | None]:
    """The Placement Incharge's comment shown back on the student's screen."""
    remark = (remark or "").strip()
    if not remark:
        return False, "Enter the feedback before sending it."
    if len(remark) > 2000:
        return False, "Keep the feedback under 2000 characters."

    db.session.add(
        AuditLog.record(
            action="resume.feedback",
            entity_type="resume",
            actor=officer,
            entity_id=resume.id,
            before={"officer_remark": resume.officer_remark},
            after={"officer_remark": remark},
            reason=remark,
            request=request,
        )
    )
    resume.officer_remark = remark
    resume.reviewed_by_id = officer.id
    resume.reviewed_at = utcnow()
    db.session.commit()
    return True, None
