from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


from backend.semantic_matching import semantic_match_score, extract_jd_skills
_WORD_RE = re.compile(r"[a-zA-Z0-9_\-\+\.]+")


def _normalize(text: str) -> str:
    text = text or ""
    text = text.replace("/", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _tokens(text: str) -> List[str]:
    text = _normalize(text).lower()
    return [t.strip(" .,_-\t\n\r") for t in _WORD_RE.findall(text) if t.strip()]


def _extract_job_text(job: Dict[str, Any]) -> str:
    parts: List[str] = []
    for k in ("title", "department", "work_location_option"):
        v = job.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())

    # SQLite stores the full raw payload under raw (dict)
    raw = job.get("raw")
    if isinstance(raw, dict):
        for k in ("description", "jobDescription", "about", "summary"):
            v = raw.get(k)
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())

    if isinstance(raw, str) and raw.strip():
        parts.append(raw.strip())

    return "\n".join(parts)


def generate_rule_based_insights(*, resume_text: str, job: Dict[str, Any], matches: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Phase-1 rule-based insights.

    Generates stable outputs without external LLMs.
    """

    resume_text = resume_text or ""
    job_text = _extract_job_text(job)

    # Use semantic matching to get matched/missing keywords
    # This is more robust than simple token intersection.
    jd_keywords = extract_jd_skills(job_text, top_n=15)
    semantic_results = semantic_match_score(
        resume_text=resume_text,
        job_text=job_text,
        jd_keywords=jd_keywords,
        top_k_keywords=10, # Get a good number of keywords for insights
    )
    
    matched = semantic_results.matched
    missing = semantic_results.missing

    def _top_missing_sentence():
        if not missing:
            return "No major gaps detected from the resume text."
        return "Potential gaps: " + ", ".join(missing[:5]) + "."

    def _why_matched_sentence():
        if matched:
            return "Matched because the resume mentions: " + ", ".join(matched[:6]) + "."
        return "Matched based on overall keyword coverage between your resume and the job text."

    return {
        "job_title": job.get("title"),
        "company": job.get("department"),
        "location": job.get("location"),
        "why_matched": _why_matched_sentence(),
        "missing_skills": missing[:10],
        "resume_improvements": [
            "Mirror the job's core keywords in relevant sections (skills, projects, and responsibilities).",
            "Add concrete bullets with metrics for the top missing areas.",
            "Include specific tooling/technology names found in the job description.",
        ],
        "interview_topics": [
            "Walk through a recent project that demonstrates your strongest matched skills.",
            "Explain how you used relevant tools (systems, automation, APIs, etc.) in production.",
            _top_missing_sentence(),
        ],
        "mode": "rule_based",
    }


def generate_ai_insights(*, resume_text: str, job: Dict[str, Any], matches: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """AI-insights entrypoint.

    Gemini/OpenRouter integration is Phase-2. For now, always fallback to rule-based.
    """

    return generate_rule_based_insights(resume_text=resume_text, job=job, matches=matches)
