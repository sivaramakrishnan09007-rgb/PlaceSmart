"""Sample dataset for Place Smart.

Everything inserted here is **sample data** for demonstration and testing.
Names, register numbers, scores and companies are fictitious.

The seeder is idempotent: it looks rows up by natural keys (department code,
email, register number, test title, ...) and only inserts what is missing.
Run ``flask --app run seed-db --reset`` to rebuild from scratch.

No placeholder/TODO rows are created — every student below has a complete
profile, verified academics, a confirmed resume, certificates, activities,
and every published test has a full question set.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from app.extensions import db
from app.models import (
    AcademicProfile,
    Activity,
    ActivityType,
    Certificate,
    CertificateType,
    CompanyDrive,
    Department,
    DriveSkill,
    DriveStatus,
    Question,
    QuestionCategory,
    QuestionDifficulty,
    Resume,
    ResumeExperience,
    ResumeInternship,
    ResumeProject,
    ResumeSkill,
    ResumeStatus,
    ReviewStatus,
    Role,
    ScoreWeightVersion,
    SemesterMark,
    Skill,
    SkillAlias,
    Student,
    Test,
    TestQuestion,
    User,
)
from app.models.skill import normalize_skill_term

# ---------------------------------------------------------------------------
# Sample passwords (documented in the console output and the README)
# ---------------------------------------------------------------------------
ADMIN_EMAIL = "superadmin@place-smart.edu"
ADMIN_PASSWORD = "Admin@12345"
OFFICER_EMAIL = "incharge.cse@place-smart.edu"
OFFICER_PASSWORD = "Officer@12345"
STUDENT_PASSWORD = "Student@12345"

NOW = datetime(2026, 12, 20, 9, 0, 0)


def _get_or_create(model, defaults=None, **keys):
    instance = model.query.filter_by(**keys).first()
    if instance is not None:
        return instance, False
    instance = model(**(defaults or {}), **keys)
    db.session.add(instance)
    db.session.flush()
    return instance, True


def _count(created, total):
    return f"  created {created}, already present {total - created}"


# ---------------------------------------------------------------------------
# 1. Departments
# ---------------------------------------------------------------------------
DEPARTMENTS = [
    ("CSE", "Computer Science & Engineering", "B.Tech", 2027, 120),
    ("IT", "Information Technology", "B.Tech", 2027, 120),
    ("ECE", "Electronics & Communication Engineering", "B.Tech", 2027, 90),
    ("EEE", "Electrical & Electronics Engineering", "B.Tech", 2027, 60),
    ("MECH", "Mechanical Engineering", "B.Tech", 2027, 60),
]


def seed_departments() -> str:
    created = 0
    for code, name, degree, batch, intake in DEPARTMENTS:
        _, is_new = _get_or_create(
            Department,
            code=code,
            defaults={
                "name": name,
                "degree_program": degree,
                "batch_year": batch,
                "intake_capacity": intake,
                "is_active": True,
            },
        )
        created += is_new
    db.session.flush()
    return f"Departments: {len(DEPARTMENTS)} total" + _count(created, len(DEPARTMENTS))


# ---------------------------------------------------------------------------
# 2. Skill dictionary (canonical name, category, aliases)
# ---------------------------------------------------------------------------
SKILLS = [
    ("Python", "programming", ["python3", "py", "python 3"]),
    ("Java", "programming", ["java 8", "core java", "java se"]),
    ("C", "programming", ["c language", "ansi c"]),
    ("C++", "programming", ["cpp", "c plus plus"]),
    ("C#", "programming", ["csharp", "c sharp", ".net c#"]),
    ("JavaScript", "programming", ["js", "es6", "ecmascript"]),
    ("TypeScript", "programming", ["ts"]),
    ("PHP", "programming", ["php7"]),
    ("Go", "programming", ["golang"]),
    ("SQL", "database", ["structured query language", "ansi sql"]),
    ("MySQL", "database", ["my sql", "mariadb"]),
    ("PostgreSQL", "database", ["postgres", "postgre sql"]),
    ("MongoDB", "database", ["mongo", "mongo db"]),
    ("Redis", "database", ["redis cache"]),
    ("HTML", "web", ["html5"]),
    ("CSS", "web", ["css3", "cascading style sheets"]),
    ("Bootstrap", "web", ["bootstrap 5", "bootstrap5"]),
    ("React", "web", ["reactjs", "react.js", "react js"]),
    ("Node.js", "web", ["nodejs", "node", "node js"]),
    ("Express.js", "web", ["expressjs", "express"]),
    ("Angular", "web", ["angularjs", "angular 2+"]),
    ("Flask", "web", ["flask framework", "python flask"]),
    ("Django", "web", ["django rest framework", "drf"]),
    ("Spring Boot", "web", ["springboot", "spring"]),
    ("REST API", "web", ["restful api", "rest apis", "restful services"]),
    ("Git", "devops", ["git scm"]),
    ("GitHub", "devops", ["github actions"]),
    ("Docker", "devops", ["containerization", "docker containers"]),
    ("Kubernetes", "devops", ["k8s"]),
    ("Jenkins", "devops", ["ci cd", "ci/cd pipeline"]),
    ("AWS", "cloud", ["amazon web services", "ec2", "s3"]),
    ("Azure", "cloud", ["microsoft azure"]),
    ("Linux", "systems", ["unix", "ubuntu", "shell scripting"]),
    ("Machine Learning", "ai", ["ml", "supervised learning"]),
    ("Deep Learning", "ai", ["dl", "neural networks"]),
    ("TensorFlow", "ai", ["tensorflow 2", "keras"]),
    ("PyTorch", "ai", ["torch"]),
    ("Pandas", "data", ["pandas library"]),
    ("NumPy", "data", ["numpy library"]),
    ("Data Analysis", "data", ["data analytics", "exploratory data analysis"]),
    ("Power BI", "data", ["powerbi"]),
    ("Tableau", "data", ["tableau desktop"]),
    ("MATLAB", "core", ["matlab programming"]),
    ("Embedded C", "core", ["embedded systems programming"]),
    ("VLSI", "core", ["vlsi design"]),
    ("Verilog", "core", ["verilog hdl", "system verilog"]),
    ("AutoCAD", "core", ["auto cad"]),
    ("SolidWorks", "core", ["solid works"]),
    ("Data Structures", "cs-core", ["dsa", "data structure", "algorithms", "data structures and algorithms"]),
    ("OOP", "cs-core", ["object oriented programming", "object-oriented design"]),
    ("DBMS", "cs-core", ["database management systems"]),
    ("Operating Systems", "cs-core", ["os concepts"]),
    ("Computer Networks", "cs-core", ["networking", "cn"]),
    ("Software Testing", "cs-core", ["manual testing", "qa testing"]),
    ("Selenium", "cs-core", ["selenium webdriver"]),
    ("Android", "mobile", ["android development", "kotlin android"]),
    ("Kotlin", "mobile", ["kotlin language"]),
    ("Figma", "design", ["figma design"]),
    ("UI/UX Design", "design", ["ui ux", "user experience design"]),
]

# The canonical list length is asserted in the test suite; keep them in sync.
SKILL_COUNT = len(SKILLS)


def seed_skills() -> str:
    created = 0
    for name, category, aliases in SKILLS:
        skill, is_new = _get_or_create(
            Skill, name=name, defaults={"category": category, "is_active": True}
        )
        created += is_new
        for alias in aliases:
            normalized = normalize_skill_term(alias)
            if not normalized:
                continue
            _get_or_create(
                SkillAlias, normalized=normalized, defaults={"skill_id": skill.id, "alias": alias}
            )
    db.session.flush()
    total = Skill.query.count()
    alias_total = SkillAlias.query.count()
    return (f"Skills: {total} total, {alias_total} aliases "
            f"({created} skills created in this run)")


# ---------------------------------------------------------------------------
# 3. Accounts: Super Admin, Placement Incharge, students
# ---------------------------------------------------------------------------
STUDENTS = [
    {
        "register_number": "23CSE1042",
        "full_name": "Aarav Kulkarni",
        "department": "CSE",
        "email": "aarav.k@place-smart.edu",
        "phone": "+91 98765 43210",
        "batch_year": 2027,
        "academic": dict(cgpa="8.40", tenth="90.00", twelfth="85.00", active=0, cleared=1),
        "semesters": ["7.90", "8.10", "8.25", "8.40", "8.55", "8.70"],
        "skills": ["Python", "SQL", "Flask", "REST API", "Git", "Docker", "Data Structures", "MySQL"],
        "projects": [("Placement Analytics Dashboard", "Web dashboard for placement metrics", "Flask, MySQL, Bootstrap")],
        "internships": [("Infosys", "Software Engineering Intern", 3)],
        "experiences": [],
    },
    {
        "register_number": "23CSE1017",
        "full_name": "Diya Nair",
        "department": "CSE",
        "email": "diya.n@place-smart.edu",
        "phone": "+91 98765 43211",
        "batch_year": 2027,
        "academic": dict(cgpa="9.10", tenth="95.00", twelfth="92.00", active=0, cleared=0),
        "semesters": ["8.70", "8.90", "9.05", "9.20", "9.30", "9.40"],
        "skills": ["Python", "Machine Learning", "TensorFlow", "Pandas", "NumPy", "SQL",
                   "Data Analysis", "Git", "Docker"],
        "projects": [
            ("Campus Attendance Vision", "Face-recognition attendance system", "Python, OpenCV, Flask"),
            ("Retail Demand Forecasting", "Time-series demand prediction", "Pandas, scikit-learn"),
            ("Resume Skill Extractor", "NLP pipeline for resume parsing", "spaCy, Flask"),
        ],
        "internships": [("Zoho Corp", "Data Science Intern", 6), ("Freshworks", "ML Intern", 2)],
        "experiences": [],
    },
    {
        "register_number": "23CSE1103",
        "full_name": "Rohan Verma",
        "department": "CSE",
        "email": "rohan.v@place-smart.edu",
        "phone": "+91 98765 43212",
        "batch_year": 2027,
        "academic": dict(cgpa="7.20", tenth="82.00", twelfth="78.00", active=2, cleared=0),
        "semesters": ["7.60", "7.10", "6.90", "7.30", "7.20", "7.05"],
        "skills": ["Java", "SQL", "HTML", "CSS", "Git"],
        "projects": [("Library Management System", "Console CRUD application", "Java, MySQL")],
        "internships": [],
        "experiences": [("Freelance Web Support", 7)],
    },
    {
        "register_number": "23IT2011",
        "full_name": "Ishita Rao",
        "department": "IT",
        "email": "ishita.r@place-smart.edu",
        "phone": "+91 98765 43213",
        "batch_year": 2027,
        "academic": dict(cgpa="8.75", tenth="91.00", twelfth="88.00", active=0, cleared=0),
        "semesters": ["8.30", "8.50", "8.65", "8.80", "8.90", "9.00"],
        "skills": ["JavaScript", "React", "Node.js", "MongoDB", "REST API", "Docker", "AWS", "Git"],
        "projects": [
            ("Smart Campus Portal", "Full-stack campus services app", "React, Node.js, MongoDB"),
            ("DevOps Starter Kit", "CI/CD templates for student projects", "Docker, GitHub Actions"),
        ],
        "internships": [("TCS", "Full Stack Intern", 4)],
        "experiences": [],
    },
    {
        "register_number": "23IT2045",
        "full_name": "Karthik Menon",
        "department": "IT",
        "email": "karthik.m@place-smart.edu",
        "phone": "+91 98765 43214",
        "batch_year": 2027,
        "academic": dict(cgpa="6.90", tenth="76.00", twelfth="74.00", active=1, cleared=2),
        "semesters": ["6.40", "6.70", "6.80", "7.10", "7.00", "6.85"],
        "skills": ["PHP", "MySQL", "HTML", "CSS", "Bootstrap"],
        "projects": [("College Event Booking", "Event registration portal", "PHP, MySQL")],
        "internships": [],
        "experiences": [("Campus IT Support", 6)],
    },
    {
        "register_number": "23ECE3008",
        "full_name": "Meera Iyer",
        "department": "ECE",
        "email": "meera.i@place-smart.edu",
        "phone": "+91 98765 43215",
        "batch_year": 2027,
        "academic": dict(cgpa="8.05", tenth="88.00", twelfth="83.00", active=0, cleared=0),
        "semesters": ["7.80", "7.95", "8.00", "8.10", "8.20", "8.25"],
        "skills": ["Embedded C", "Verilog", "VLSI", "MATLAB", "C", "Linux"],
        "projects": [
            ("IoT Soil Monitor", "LoRa sensor network for farms", "Embedded C, ESP32"),
            ("Traffic Light Controller", "FSM based controller on FPGA", "Verilog"),
        ],
        "internships": [("Bosch", "Embedded Systems Intern", 2)],
        "experiences": [],
    },
    {
        "register_number": "23ECE3021",
        "full_name": "Arjun Sharma",
        "department": "ECE",
        "email": "arjun.s@place-smart.edu",
        "phone": "+91 98765 43216",
        "batch_year": 2027,
        "academic": dict(cgpa="7.85", tenth="85.00", twelfth="80.00", active=0, cleared=1),
        "semesters": ["7.40", "7.60", "7.80", "7.90", "8.00", "8.05"],
        "skills": ["C", "C++", "Python", "Data Structures", "Linux"],
        "projects": [("Signal Filter Simulator", "Digital filter design tool", "C++, MATLAB")],
        "internships": [],
        "experiences": [],
    },
    {
        "register_number": "23MECH4005",
        "full_name": "Sneha Patil",
        "department": "MECH",
        "email": "sneha.p@place-smart.edu",
        "phone": "+91 98765 43217",
        "batch_year": 2027,
        "academic": dict(cgpa="8.30", tenth="87.00", twelfth="84.00", active=0, cleared=0),
        "semesters": ["8.00", "8.10", "8.25", "8.35", "8.40", "8.50"],
        "skills": ["AutoCAD", "SolidWorks", "MATLAB", "Python", "Data Analysis"],
        "projects": [
            ("Brake Rotor Optimisation", "FEA based weight reduction study", "SolidWorks, ANSYS"),
            ("Cost Analytics for Shop Floor", "Manufacturing cost dashboard", "Python, Power BI"),
        ],
        "internships": [("Ashok Leyland", "Design Intern", 2)],
        "experiences": [],
    },
]


def _get_or_create_user(email: str, password: str, role: Role):
    """Accounts need their hash set *before* the INSERT, so they get their own helper."""
    user = User.query.filter_by(email=email).first()
    if user is not None:
        return user, False
    user = User(email=email, role=role, is_active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    return user, True


def seed_accounts() -> str:
    created = 0

    _, is_new = _get_or_create_user(ADMIN_EMAIL, ADMIN_PASSWORD, Role.ADMIN)
    created += is_new

    _, is_new = _get_or_create_user(OFFICER_EMAIL, OFFICER_PASSWORD, Role.OFFICER)
    created += is_new

    for spec in STUDENTS:
        user, is_new = _get_or_create_user(spec["email"], STUDENT_PASSWORD, Role.STUDENT)
        created += is_new

        department = Department.query.filter_by(code=spec["department"]).first()
        student, is_new = _get_or_create(
            Student,
            register_number=spec["register_number"],
            defaults={
                "user_id": user.id,
                "full_name": spec["full_name"],
                "department_id": department.id,
                "batch_year": spec["batch_year"],
                "phone": spec["phone"],
            },
        )
        created += is_new
        if is_new:
            student.profile_completion = 95
    db.session.flush()
    total = User.query.count()
    return f"Accounts: {total} users ({len(STUDENTS)} students) — {created} created in this run"


# ---------------------------------------------------------------------------
# 4. Academics
# ---------------------------------------------------------------------------
def seed_academics() -> str:
    created = 0
    for spec in STUDENTS:
        student = Student.query.filter_by(register_number=spec["register_number"]).one()
        academic = spec["academic"]
        profile, is_new = _get_or_create(
            AcademicProfile,
            student_id=student.id,
            defaults={
                "cgpa": Decimal(academic["cgpa"]),
                "tenth_percentage": Decimal(academic["tenth"]),
                "twelfth_percentage": Decimal(academic["twelfth"]),
                "active_arrears": academic["active"],
                "cleared_arrears": academic["cleared"],
                "verification_status": ReviewStatus.APPROVED,
                "reviewed_at": NOW,
                "remark": "Mark sheets verified against the uploaded transcript (sample data).",
            },
        )
        created += is_new
        for index, sgpa in enumerate(spec["semesters"], start=1):
            _, is_new = _get_or_create(
                SemesterMark,
                student_id=student.id,
                semester_no=index,
                defaults={
                    "sgpa": Decimal(sgpa),
                    "active_arrears": 0,
                    "verification_status": ReviewStatus.APPROVED,
                    "reviewed_at": NOW,
                },
            )
            created += is_new
    db.session.flush()
    return f"Academics: {AcademicProfile.query.count()} profiles, " \
           f"{SemesterMark.query.count()} semester records ({created} created in this run)"


# ---------------------------------------------------------------------------
# 5. Resumes (confirmed, so they feed the Resume score)
# ---------------------------------------------------------------------------
def seed_resumes() -> str:
    created = 0
    for spec in STUDENTS:
        student = Student.query.filter_by(register_number=spec["register_number"]).one()
        if Resume.query.filter_by(student_id=student.id).first():
            continue

        resume = Resume(
            student_id=student.id,
            version=1,
            status=ResumeStatus.CONFIRMED,
            confirmed_at=NOW,
            raw_text=f"Sample resume text for {spec['full_name']} ({spec['register_number']}).",
            parsed_payload={"source": "seed", "note": "Sample Data"},
            reviewed_at=NOW,
            officer_remark="Parsed skills confirmed by the student (sample data).",
        )
        db.session.add(resume)
        db.session.flush()
        created += 1

        for skill_name in spec["skills"]:
            skill = Skill.query.filter_by(name=skill_name).first()
            if skill is None:  # pragma: no cover - guards against typo'd sample data
                continue
            db.session.add(
                ResumeSkill(resume_id=resume.id, skill_id=skill.id, confidence=1.0)
            )
        for title, description, stack in spec["projects"]:
            db.session.add(
                ResumeProject(resume_id=resume.id, title=title, description=description,
                              tech_stack=stack)
            )
        for company, role, months in spec["internships"]:
            db.session.add(
                ResumeInternship(resume_id=resume.id, company=company, role=role,
                                 months=months, description="Sample internship.")
            )
        for organization, months in spec["experiences"]:
            db.session.add(
                ResumeExperience(resume_id=resume.id, organization=organization,
                                 months=months, description="Sample experience.")
            )
        db.session.flush()
        resume.recount()

    db.session.flush()
    return f"Resumes: {Resume.query.count()} confirmed versions ({created} created in this run)"


# ---------------------------------------------------------------------------
# 6. Certificates (mixed review states so the verification queue is not empty)
# ---------------------------------------------------------------------------
CERTIFICATES = [
    ("23CSE1042", CertificateType.TECHNICAL, "AWS Certified Cloud Practitioner",
     "Amazon Web Services", "2026-06-14", ReviewStatus.APPROVED),
    ("23CSE1042", CertificateType.COURSE_COMPLETION, "Python for Everybody",
     "Coursera", "2025-11-02", ReviewStatus.APPROVED),
    ("23CSE1017", CertificateType.TECHNICAL, "TensorFlow Developer Certificate",
     "Google", "2026-04-20", ReviewStatus.APPROVED),
    ("23CSE1017", CertificateType.ACADEMIC, "NPTEL Data Science (Elite + Silver)",
     "NPTEL", "2025-10-30", ReviewStatus.APPROVED),
    ("23CSE1017", CertificateType.COURSE_COMPLETION, "Machine Learning Specialization",
     "Coursera", "2026-01-18", ReviewStatus.PENDING),
    ("23CSE1103", CertificateType.COURSE_COMPLETION, "Java Programming Fundamentals",
     "Udemy", "2026-02-09", ReviewStatus.PENDING),
    ("23IT2011", CertificateType.TECHNICAL, "Docker Certified Associate",
     "Docker Inc.", "2026-07-01", ReviewStatus.APPROVED),
    ("23IT2011", CertificateType.COURSE_COMPLETION, "React - The Complete Guide",
     "Udemy", "2025-12-12", ReviewStatus.APPROVED),
    ("23IT2045", CertificateType.COURSE_COMPLETION, "PHP & MySQL Bootcamp",
     "Udemy", "2026-03-15", ReviewStatus.REJECTED),
    ("23ECE3008", CertificateType.TECHNICAL, "Embedded Systems Design (NPTEL)",
     "NPTEL", "2026-05-05", ReviewStatus.APPROVED),
    ("23ECE3021", CertificateType.ACADEMIC, "Digital Signal Processing (Elite)",
     "NPTEL", "2025-11-21", ReviewStatus.PENDING),
    ("23MECH4005", CertificateType.TECHNICAL, "SolidWorks Associate (CSWA)",
     "Dassault Systemes", "2026-06-02", ReviewStatus.APPROVED),
]


def seed_certificates() -> str:
    created = 0
    for reg_no, cert_type, title, issuer, issued_on, status in CERTIFICATES:
        student = Student.query.filter_by(register_number=reg_no).one()
        _, is_new = _get_or_create(
            Certificate,
            student_id=student.id,
            title=title,
            defaults={
                "cert_type": cert_type,
                "issuer": issuer,
                "issued_on": datetime.strptime(issued_on, "%Y-%m-%d").date(),
                "review_status": status,
                "reviewed_at": NOW if status != ReviewStatus.PENDING else None,
                "remark": None if status == ReviewStatus.APPROVED else (
                    "Illegible scan, please re-upload a clearer copy." if status == ReviewStatus.REJECTED
                    else None
                ),
            },
        )
        created += is_new
    db.session.flush()
    return f"Certificates: {Certificate.query.count()} records ({created} created in this run)"


# ---------------------------------------------------------------------------
# 7. Activities
# ---------------------------------------------------------------------------
ACTIVITIES = [
    ("23CSE1042", ActivityType.HACKATHON, "Smart India Hackathon 2026 (Campus Round)",
     "Ministry of Education", "2026-08-16", False, None, ReviewStatus.APPROVED),
    ("23CSE1042", ActivityType.LEADERSHIP, "Secretary, Coding Club",
     "Place Smart Institute", "2026-01-10", False, None, ReviewStatus.APPROVED),
    ("23CSE1042", ActivityType.WORKSHOP, "Hands-on Docker & Kubernetes",
     "Cloud Native Chapter", "2026-03-02", False, None, ReviewStatus.APPROVED),
    ("23CSE1017", ActivityType.HACKATHON, "AI for Bharat Hackathon",
     "NASSCOM", "2026-09-05", True, "1st place", ReviewStatus.APPROVED),
    ("23CSE1017", ActivityType.COMPETITION, "Kaggle Campus Challenge",
     "Kaggle", "2026-05-22", True, "Runner-up", ReviewStatus.APPROVED),
    ("23CSE1017", ActivityType.LEADERSHIP, "AI Club Lead",
     "Place Smart Institute", "2026-02-01", False, None, ReviewStatus.APPROVED),
    ("23CSE1103", ActivityType.SPORTS, "Inter-College Cricket Tournament",
     "State Sports Council", "2026-02-18", False, None, ReviewStatus.APPROVED),
    ("23CSE1103", ActivityType.WORKSHOP, "Competitive Programming Bootcamp",
     "Place Smart Institute", "2026-06-11", False, None, ReviewStatus.PENDING),
    ("23IT2011", ActivityType.HACKATHON, "HackFest 2026",
     "IIT Madras", "2026-07-19", False, None, ReviewStatus.APPROVED),
    ("23IT2011", ActivityType.COMPETITION, "National Web Design Contest",
     "NPTEL", "2026-04-08", True, "2nd place", ReviewStatus.APPROVED),
    ("23ECE3008", ActivityType.COMPETITION, "Robotics Line Follower Championship",
     "Techfest", "2026-03-27", True, "1st place", ReviewStatus.APPROVED),
    ("23ECE3008", ActivityType.WORKSHOP, "IoT & Embedded Systems Workshop",
     "IIT Bombay", "2026-01-23", False, None, ReviewStatus.APPROVED),
    ("23ECE3021", ActivityType.SPORTS, "State Level Basketball",
     "State Sports Council", "2025-12-05", False, None, ReviewStatus.PENDING),
    ("23MECH4005", ActivityType.LEADERSHIP, "SAE Baja Team Manager",
     "SAE India", "2026-02-12", False, None, ReviewStatus.APPROVED),
    ("23MECH4005", ActivityType.COMPETITION, "National Design Challenge",
     "ASME", "2026-06-30", False, None, ReviewStatus.APPROVED),
]


def seed_activities() -> str:
    created = 0
    for (reg_no, activity_type, title, organization, event_date,
         is_winner, position, status) in ACTIVITIES:
        student = Student.query.filter_by(register_number=reg_no).one()
        _, is_new = _get_or_create(
            Activity,
            student_id=student.id,
            title=title,
            defaults={
                "activity_type": activity_type,
                "organization": organization,
                "event_date": datetime.strptime(event_date, "%Y-%m-%d").date(),
                "is_winner": is_winner,
                "award_position": position,
                "review_status": status,
                "reviewed_at": NOW if status != ReviewStatus.PENDING else None,
            },
        )
        created += is_new
    db.session.flush()
    return f"Activities: {Activity.query.count()} records ({created} created in this run)"


# ---------------------------------------------------------------------------
# 8. Score weight version
# ---------------------------------------------------------------------------
def seed_weights() -> str:
    version, is_new = _get_or_create(
        ScoreWeightVersion,
        version_label="v1.0",
        defaults={
            "version_no": 1,
            "academic_weight": Decimal("30.00"),
            "test_weight": Decimal("30.00"),
            "resume_weight": Decimal("20.00"),
            "certificate_weight": Decimal("10.00"),
            "activity_weight": Decimal("10.00"),
            "skill_match_weight": Decimal("30.00"),
            "change_reason": "Baseline 2026-27 policy (sample data).",
            "is_active": True,
            "published_at": NOW,
        },
    )
    db.session.flush()
    return f"Score weights: {ScoreWeightVersion.query.count()} versions, active = {version.version_label}"


# ---------------------------------------------------------------------------
# 9. Tests + question bank
# ---------------------------------------------------------------------------
# (category, difficulty, question, options, correct_index, explanation)
QUESTIONS_SCREENING = [
    (QuestionCategory.APTITUDE, QuestionDifficulty.EASY,
     "A shopkeeper marks an item at Rs 1,200 and offers a 15% discount. What is the selling price?",
     ["Rs 1,020", "Rs 1,080", "Rs 1,000", "Rs 1,050"], 0,
     "1200 x 0.85 = 1020."),
    (QuestionCategory.APTITUDE, QuestionDifficulty.EASY,
     "A train travels 240 km in 3 hours. What is its average speed?",
     ["60 km/h", "70 km/h", "80 km/h", "90 km/h"], 2, "240 / 3 = 80 km/h."),
    (QuestionCategory.APTITUDE, QuestionDifficulty.MEDIUM,
     "The average of 5 numbers is 42. If the number 30 is removed, what is the average of the remaining four?",
     ["44", "45", "46", "47"], 1, "(42 x 5 - 30) / 4 = 180 / 4 = 45."),
    (QuestionCategory.APTITUDE, QuestionDifficulty.MEDIUM,
     "Rs 8,000 earns Rs 960 simple interest in 2 years. What is the annual rate of interest?",
     ["5%", "6%", "7%", "8%"], 1, "960 = 8000 x r x 2 / 100  =>  r = 6%."),
    (QuestionCategory.LOGICAL, QuestionDifficulty.EASY,
     "Find the next number in the series: 3, 6, 11, 18, 27, ?",
     ["36", "37", "38", "39"], 2, "Differences increase by 2: 3, 5, 7, 9, 11 -> 27 + 11 = 38."),
    (QuestionCategory.LOGICAL, QuestionDifficulty.MEDIUM,
     "All roses are flowers. Some flowers fade quickly. Which conclusion follows?",
     ["All roses fade quickly", "Some roses fade quickly",
      "No rose fades quickly", "Neither conclusion follows"], 3,
     "The premises do not link roses to fading, so neither conclusion is forced."),
    (QuestionCategory.LOGICAL, QuestionDifficulty.MEDIUM,
     "Pointing at a photograph Ravi said, 'She is the daughter of my grandfather's only son.' "
     "How is she related to Ravi?",
     ["Cousin", "Sister", "Niece", "Aunt"], 1,
     "Grandfather's only son is Ravi's father; his daughter is Ravi's sister."),
    (QuestionCategory.COMMUNICATION, QuestionDifficulty.EASY,
     "Choose the grammatically correct sentence.",
     ["He has been working here since five years.", "He has been working here for five years.",
      "He is working here since five years.", "He works here since five years."], 1,
     "A duration uses 'for'; a point in time uses 'since'."),
    (QuestionCategory.COMMUNICATION, QuestionDifficulty.EASY,
     "Select the word closest in meaning to 'meticulous'.",
     ["Careless", "Thorough", "Rapid", "Reluctant"], 1,
     "Meticulous means showing great attention to detail, i.e. thorough."),
    (QuestionCategory.COMMUNICATION, QuestionDifficulty.MEDIUM,
     "Which sentence uses the apostrophe correctly?",
     ["The students book was lost.", "The student's book was lost.",
      "The students book was lost by him and her's.", "The students books' were lost."], 1,
     "A single owner takes 's: the student's book."),
    (QuestionCategory.PROGRAMMING, QuestionDifficulty.EASY,
     "What is the time complexity of binary search on a sorted array of n elements?",
     ["O(n)", "O(log n)", "O(n log n)", "O(1)"], 1, "The search space halves each step."),
    (QuestionCategory.PROGRAMMING, QuestionDifficulty.EASY,
     "In Python, what does len({1, 2, 2, 3}) evaluate to?",
     ["2", "3", "4", "Raises an error"], 1, "A set drops duplicates: {1, 2, 3} has length 3."),
    (QuestionCategory.PROGRAMMING, QuestionDifficulty.MEDIUM,
     "What is the output of print(3 // 2, 3 % 2) in Python 3?",
     ["1 1", "1.5 1", "1 0", "1.5 0"], 0,
     "// is floor division (1) and % is the remainder (1)."),
    (QuestionCategory.TECHNICAL, QuestionDifficulty.EASY,
     "Which HTTP status code indicates a successful request?",
     ["200", "301", "404", "500"], 0, "2xx means success; 200 is OK."),
    (QuestionCategory.TECHNICAL, QuestionDifficulty.MEDIUM,
     "In a relational database, what does a FOREIGN KEY enforce?",
     ["Uniqueness of a column", "Referential integrity between two tables",
      "Automatic indexing", "Data compression"], 1,
     "It guarantees the referenced row exists, preserving referential integrity."),
]

QUESTIONS_MOCK = [
    (QuestionCategory.PROGRAMMING, QuestionDifficulty.EASY,
     "Which data structure follows First-In-First-Out order?",
     ["Stack", "Queue", "Tree", "Graph"], 1, "A queue removes the oldest element first."),
    (QuestionCategory.PROGRAMMING, QuestionDifficulty.MEDIUM,
     "What is the value of 5 ^ 1 in Python?",
     ["4", "5", "6", "1"], 0, "^ is bitwise XOR: 101 ^ 001 = 100 = 4."),
    (QuestionCategory.PROGRAMMING, QuestionDifficulty.MEDIUM,
     "Which SQL clause filters rows after aggregation?",
     ["WHERE", "GROUP BY", "HAVING", "ORDER BY"], 2,
     "WHERE filters before grouping; HAVING filters the grouped result."),
    (QuestionCategory.PROGRAMMING, QuestionDifficulty.MEDIUM,
     "Which of these is NOT a built-in Python type?",
     ["tuple", "dictionary", "int[]", "set"], 2,
     "Python has list/tuple/set/dict; int[] is Java/C# syntax."),
    (QuestionCategory.TECHNICAL, QuestionDifficulty.MEDIUM,
     "Which normal form removes partial dependency on a composite primary key?",
     ["1NF", "2NF", "3NF", "BCNF"], 1, "2NF removes partial dependencies; 3NF removes transitives."),
    (QuestionCategory.TECHNICAL, QuestionDifficulty.EASY,
     "Which OSI layer is responsible for routing packets between networks?",
     ["Data Link", "Network", "Transport", "Session"], 1, "Routers operate at layer 3, the network layer."),
    (QuestionCategory.TECHNICAL, QuestionDifficulty.EASY,
     "Which Git command creates a new branch and switches to it in one step?",
     ["git branch -m", "git checkout -b", "git merge", "git rebase"], 1,
     "git checkout -b <name> (or git switch -c) creates and switches."),
    (QuestionCategory.LOGICAL, QuestionDifficulty.EASY,
     "Book is to Reading as Fork is to:",
     ["Drawing", "Writing", "Eating", "Cutting"], 2, "A fork is a tool used for eating."),
    (QuestionCategory.LOGICAL, QuestionDifficulty.MEDIUM,
     "If MONDAY is coded as NPOEBZ, how is FRIDAY coded?",
     ["GSJEBZ", "GSJFBZ", "ESHCZX", "GSKEBZ"], 0,
     "Each letter shifts forward by one: F->G, R->S, I->J, D->E, A->B, Y->Z."),
    (QuestionCategory.APTITUDE, QuestionDifficulty.EASY,
     "What is 15% of 480?",
     ["62", "68", "72", "78"], 2, "480 x 0.15 = 72."),
]

TESTS = [
    {
        "title": "Aptitude & Technical Screening Test",
        "description": "Campus screening paper covering aptitude, logical reasoning, "
                       "communication, programming and core technical questions.",
        "duration_minutes": 45,
        "questions": QUESTIONS_SCREENING,
        "weights": (20, 20, 15, 25, 20),
        "start_at": NOW,
        "end_at": NOW + timedelta(days=120),
    },
    {
        "title": "Programming & Logical Reasoning Mock",
        "description": "Additional practice paper focused on programming, data structures "
                       "and reasoning.",
        "duration_minutes": 30,
        "questions": QUESTIONS_MOCK,
        "weights": (10, 20, 0, 45, 25),
        "start_at": NOW,
        "end_at": NOW + timedelta(days=120),
    },
]


def seed_tests() -> str:
    tests_created = 0
    questions_created = 0

    for spec in TESTS:
        wa, wl, wc, wp, wt = spec["weights"]
        test, is_new = _get_or_create(
            Test,
            title=spec["title"],
            defaults={
                "description": spec["description"],
                "duration_minutes": spec["duration_minutes"],
                "start_at": spec["start_at"],
                "end_at": spec["end_at"],
                "is_published": True,
                "shuffle_questions": True,
                "shuffle_options": True,
                "max_attempts": 1,
                "weight_aptitude": Decimal(str(wa)),
                "weight_logical": Decimal(str(wl)),
                "weight_communication": Decimal(str(wc)),
                "weight_programming": Decimal(str(wp)),
                "weight_technical": Decimal(str(wt)),
            },
        )
        tests_created += is_new

        for order_index, (category, difficulty, text, options, correct, explanation) in enumerate(
            spec["questions"]
        ):
            question, is_new = _get_or_create(
                Question,
                question_text=text,
                defaults={
                    "category": category,
                    "difficulty": difficulty,
                    "options": options,
                    "correct_index": correct,
                    "marks": Decimal("1.00"),
                    "explanation": explanation,
                    "is_active": True,
                },
            )
            questions_created += is_new
            _get_or_create(
                TestQuestion,
                test_id=test.id,
                question_id=question.id,
                defaults={"order_index": order_index},
            )

    db.session.flush()
    return (f"Tests: {Test.query.count()} published, {Question.query.count()} questions, "
            f"{TestQuestion.query.count()} paper links "
            f"({tests_created} tests / {questions_created} questions created in this run)")


# ---------------------------------------------------------------------------
# 10. Company drives
# ---------------------------------------------------------------------------
DRIVES = [
    {
        "company_name": "TCS Digital",
        "role_title": "Systems Engineer",
        "description": "Digital track role working on enterprise application development.",
        "job_location": "Pune / Bengaluru",
        "package_lpa": "7.20",
        "drive_date": "2027-01-18",
        "application_deadline": NOW + timedelta(days=21),
        "min_cgpa": "7.50",
        "max_active_arrears": 0,
        "max_cleared_arrears": 2,
        "min_tenth_percentage": "60.00",
        "min_twelfth_percentage": "60.00",
        "min_skill_match_percentage": "40.00",
        "departments": ["CSE", "IT", "ECE"],
        "skills": ["Java", "SQL", "Data Structures", "OOP"],
    },
    {
        "company_name": "Atlassian Campus",
        "role_title": "SDE Intern + FTE",
        "description": "Product engineering role across the Jira/Confluence platform teams.",
        "job_location": "Bengaluru",
        "package_lpa": "18.00",
        "drive_date": "2027-02-09",
        "application_deadline": NOW + timedelta(days=35),
        "min_cgpa": "8.50",
        "max_active_arrears": 0,
        "max_cleared_arrears": 0,
        "min_tenth_percentage": "75.00",
        "min_twelfth_percentage": "75.00",
        "min_skill_match_percentage": "60.00",
        "departments": ["CSE", "IT"],
        "skills": ["Python", "Data Structures", "React", "SQL", "Git"],
    },
    {
        "company_name": "Zoho Corp",
        "role_title": "Software Developer",
        "description": "Full-stack product development across the Zoho suite.",
        "job_location": "Chennai",
        "package_lpa": "8.40",
        "drive_date": "2027-01-22",
        "application_deadline": NOW + timedelta(days=25),
        "min_cgpa": "7.00",
        "max_active_arrears": 1,
        "max_cleared_arrears": 2,
        "min_tenth_percentage": "60.00",
        "min_twelfth_percentage": "60.00",
        "min_skill_match_percentage": "40.00",
        "departments": None,
        "skills": ["Java", "JavaScript", "SQL"],
    },
]


def seed_drives() -> str:
    created = 0
    for spec in DRIVES:
        department_ids = None
        if spec["departments"]:
            department_ids = [
                Department.query.filter_by(code=code).one().id for code in spec["departments"]
            ]
        drive, is_new = _get_or_create(
            CompanyDrive,
            company_name=spec["company_name"],
            role_title=spec["role_title"],
            defaults={
                "description": spec["description"],
                "job_location": spec["job_location"],
                "package_lpa": Decimal(spec["package_lpa"]),
                "drive_date": datetime.strptime(spec["drive_date"], "%Y-%m-%d").date(),
                "application_deadline": spec["application_deadline"],
                "status": DriveStatus.OPEN,
                "min_cgpa": Decimal(spec["min_cgpa"]),
                "max_active_arrears": spec["max_active_arrears"],
                "max_cleared_arrears": spec["max_cleared_arrears"],
                "min_tenth_percentage": Decimal(spec["min_tenth_percentage"]),
                "min_twelfth_percentage": Decimal(spec["min_twelfth_percentage"]),
                "min_skill_match_percentage": Decimal(spec["min_skill_match_percentage"]),
                "allowed_department_ids": department_ids,
                "require_verified_academics": True,
            },
        )
        created += is_new
        for skill_name in spec["skills"]:
            skill = Skill.query.filter_by(name=skill_name).first()
            if skill is None:  # pragma: no cover
                continue
            _get_or_create(
                DriveSkill,
                drive_id=drive.id,
                skill_id=skill.id,
                defaults={"is_mandatory": True},
            )
    db.session.flush()
    return f"Company drives: {CompanyDrive.query.count()} drives, " \
           f"{DriveSkill.query.count()} required-skill links ({created} created in this run)"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def seed_all(reset: bool = False) -> list[str]:
    """Insert the sample dataset. Returns a list of human-readable summary lines."""
    if reset:
        db.drop_all()
        db.create_all()

    summary = ["--- Place Smart sample data (all records are fictitious) ---"]
    summary.append(seed_departments())
    summary.append(seed_skills())
    summary.append(seed_accounts())
    summary.append(seed_academics())
    summary.append(seed_resumes())
    summary.append(seed_certificates())
    summary.append(seed_activities())
    summary.append(seed_weights())
    summary.append(seed_tests())
    summary.append(seed_drives())
    db.session.commit()

    summary.append("")
    summary.append(f"Super Admin  : {ADMIN_EMAIL} / {ADMIN_PASSWORD}")
    summary.append(f"Placement Incharge : {OFFICER_EMAIL} / {OFFICER_PASSWORD}")
    summary.append(f"Students (all)     : <register-email> / {STUDENT_PASSWORD}")
    summary.append("  e.g. aarav.k@place-smart.edu, diya.n@place-smart.edu, "
                   "ishita.r@place-smart.edu")
    return summary
