"""AI-powered resume analyzer with a system prompt and strict JSON output schema.

Right after a resume is uploaded and its plain text is extracted,
:func:`analyze_resume_text` sends the extracted text to a configured AI model
(Gemini via ``GEMINI_API_KEY`` or OpenAI-compatible via ``OPENAI_API_KEY``)
with a structured system prompt (role + rules) and strict JSON output schema.
When no API key is configured (or in offline/test environments), a deterministic
local analyzer produces the exact same JSON schema so the UI always renders
scores, keywords, and feedback cleanly.
"""

import json
import os
import urllib.error
import urllib.request

SYSTEM_PROMPT = """You are an expert ATS (Applicant Tracking System) and Campus Placement Resume Reviewer.

Rules:
1. Analyze ONLY the extracted resume text provided by the user. Do not invent experience, skills, or projects that are not in the text.
2. Score each area objectively on a 0 to 100 integer scale.
3. Return ONLY a valid JSON object matching the exact schema below — no markdown fences, no commentary outside JSON.
4. Keep keywords concise (1-3 words each) and feedback actionable for a college placement candidate.

Required JSON Schema:
{
  "overall_score": <integer 0-100>,
  "section_scores": {
    "skills": <integer 0-100>,
    "projects": <integer 0-100>,
    "experience": <integer 0-100>,
    "formatting_ats": <integer 0-100>
  },
  "keywords_found": [<string>, ...],
  "missing_keywords": [<string>, ...],
  "strengths": [<string>, ...],
  "improvements": [<string>, ...],
  "summary_feedback": <string>
}"""

RECOMMENDED_KEYWORDS = [
    "Python",
    "Java",
    "SQL",
    "Git",
    "Data Structures",
    "REST API",
    "React",
    "Docker",
    "Problem Solving",
    "Unit Testing",
]


def _clamp_score(value, default: int = 0) -> int:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(0, min(100, num))


def _str_list(value, limit: int = 12) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        text = str(item).strip()
        if text and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def validate_analysis_schema(raw: dict, *, source: str) -> dict:
    """Normalize and validate an analyzer payload against the strict schema."""
    sections = raw.get("section_scores") if isinstance(raw.get("section_scores"), dict) else {}
    return {
        "overall_score": _clamp_score(raw.get("overall_score")),
        "section_scores": {
            "skills": _clamp_score(sections.get("skills")),
            "projects": _clamp_score(sections.get("projects")),
            "experience": _clamp_score(sections.get("experience")),
            "formatting_ats": _clamp_score(sections.get("formatting_ats")),
        },
        "keywords_found": _str_list(raw.get("keywords_found"), limit=15),
        "missing_keywords": _str_list(raw.get("missing_keywords"), limit=8),
        "strengths": _str_list(raw.get("strengths"), limit=5),
        "improvements": _str_list(raw.get("improvements"), limit=5),
        "summary_feedback": str(raw.get("summary_feedback") or "").strip()[:600],
        "analysis_source": source,
    }


def _call_gemini(text: str, api_key: str) -> dict | None:
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}"
        f":generateContent?key={api_key}"
    )
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": f"Resume Text:\n\n{text[:12000]}"}]}],
        "generationConfig": {
            "temperature": 0.2,
            "response_mime_type": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        content = payload["candidates"][0]["content"]["parts"][0]["text"]
        return validate_analysis_schema(json.loads(content), source="ai_model")
    except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError):
        return None


def _call_openai(text: str, api_key: str) -> dict | None:
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    body = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Resume Text:\n\n{text[:12000]}"},
        ],
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        content = payload["choices"][0]["message"]["content"]
        return validate_analysis_schema(json.loads(content), source="ai_model")
    except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError):
        return None


def _local_fallback(text: str, parsed: dict | None = None) -> dict:
    """Deterministic fallback producing the exact same strict JSON schema."""
    parsed = parsed or {}
    skill_names = [item["skill"].name for item in parsed.get("skills", [])]
    projects = parsed.get("projects", [])
    internships = parsed.get("internships", [])
    experiences = parsed.get("experiences", [])

    lower_text = (text or "").lower()
    if not skill_names:
        skill_names = [kw for kw in RECOMMENDED_KEYWORDS if kw.lower() in lower_text]

    found_lower = {s.lower() for s in skill_names}
    missing = [kw for kw in RECOMMENDED_KEYWORDS if kw.lower() not in found_lower][:6]

    skills_score = min(100, round(len(skill_names) * 100 / 10)) if skill_names else 15
    projects_score = min(100, round(len(projects) * 100 / 3)) if projects else 20
    exp_count = len(internships) + len(experiences)
    experience_score = min(100, round(exp_count * 100 / 2)) if exp_count else 25
    formatting_score = 85 if len(text.strip()) >= 300 else (55 if text.strip() else 10)

    overall = round(
        0.35 * skills_score
        + 0.25 * projects_score
        + 0.20 * experience_score
        + 0.20 * formatting_score
    )

    strengths = []
    if skill_names:
        strengths.append(f"Identified {len(skill_names)} relevant technical skill(s).")
    if projects:
        strengths.append(f"Includes {len(projects)} project section entry/entries.")
    if exp_count:
        strengths.append(f"Demonstrates {exp_count} internship/experience entry/entries.")
    if len(text.strip()) >= 300:
        strengths.append("Machine-readable text extracted cleanly for ATS parsing.")

    improvements = []
    if len(skill_names) < 6:
        improvements.append("Add more role-specific technical skills and tools.")
    if len(projects) < 2:
        improvements.append("Describe at least 2 projects with measurable outcomes.")
    if exp_count == 0:
        improvements.append("Include internships, workshops, or hands-on lab experience.")
    if not text.strip():
        improvements.append("Upload a text-based PDF or DOCX instead of a scanned image.")

    summary = (
        f"Resume scored {overall}/100 with {len(skill_names)} matched keyword(s). "
        + ("Focus on adding missing keywords and quantified project results."
           if improvements else "Strong ATS-ready structure.")
    )

    return validate_analysis_schema(
        {
            "overall_score": overall,
            "section_scores": {
                "skills": skills_score,
                "projects": projects_score,
                "experience": experience_score,
                "formatting_ats": formatting_score,
            },
            "keywords_found": skill_names,
            "missing_keywords": missing,
            "strengths": strengths,
            "improvements": improvements,
            "summary_feedback": summary,
        },
        source="local_analyzer",
    )


def analyze_resume_text(text: str, *, parsed: dict | None = None) -> dict:
    """Analyze extracted resume text and return strict-schema JSON feedback."""
    clean_text = (text or "").strip()
    if clean_text:
        gemini_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
        if gemini_key:
            result = _call_gemini(clean_text, gemini_key)
            if result is not None:
                return result

        openai_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
        if openai_key:
            result = _call_openai(clean_text, openai_key)
            if result is not None:
                return result

    return _local_fallback(clean_text, parsed=parsed)
