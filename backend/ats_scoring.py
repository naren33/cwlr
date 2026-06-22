from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Set, Tuple


_STOPWORDS: Set[str] = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "has",
    "have",
    "i",
    "in",
    "is",
    "it",
    "its",
    "may",
    "not",
    "of",
    "on",
    "or",
    "our",
    "s",
    "such",
    "t",
    "that",
    "the",
    "their",
    "them",
    "then",
    "there",
    "these",
    "they",
    "this",
    "to",
    "u",
    "was",
    "we",
    "with",
    "you",
    "your",
    "will",
    "would",
    "can",
    "could",
    "should",
}


_WORD_RE = re.compile(r"[a-zA-Z0-9_\-\+\.]+")


def _normalize(text: str) -> str:
    text = text or ""
    text = text.replace("/", " ")
    text = re.sub(r"\s+", " ", text)
    return text


def tokenize(text: str) -> List[str]:
    text = _normalize(text).lower()
    tokens: List[str] = []
    for w in _WORD_RE.findall(text):
        w = w.strip(" .,_-\t\n\r")
        if not w:
            continue
        if w in _STOPWORDS:
            continue
        # normalize some common variations
        if w.endswith("s") and len(w) > 4:
            w = w[:-1]
        tokens.append(w)
    return tokens


def extract_keywords(jd_text: str, top_n: int = 28) -> List[str]:
    tokens = tokenize(jd_text)
    if not tokens:
        return []

    # Prefer terms that look like skills/tech or role tokens.
    # Heuristics: alnum with length >= 3.
    candidates = [t for t in tokens if len(t) >= 3]

    # Frequency-based extraction.
    freq = Counter(candidates)

    # Additional boosts for tech-like tokens.
    tech_boost_words = {
        "python",
        "java",
        "c++",
        "c#",
        "golang",
        "go",
        "sql",
        "aws",
        "gcp",
        "azure",
        "linux",
        "docker",
        "kubernetes",
        "k8s",
        "spark",
        "pandas",
        "numpy",
        "terraform",
        "ansible",
        "react",
        "node",
        "typescript",
        "javascript",
        "jest",
        "pytest",
        "selenium",
        "cypress",
        "sdet",
        "automation",
        "testing",
        "test",
        "ci",
        "cd",
        "jenkins",
        "maven",
        "gradle",
        "rest",
        "api",
        "microservice",
        "microservice",
        "kafka",
        "airflow",
        "ml",
        "nlp",
        "gnss",
    }

    scored: List[Tuple[str, float]] = []
    for tok, cnt in freq.items():
        score = float(cnt)
        if tok in tech_boost_words:
            score += 3.0
        # boost tokens that include digits (e.g., 5g, gnss2)
        if any(ch.isdigit() for ch in tok):
            score += 1.0
        scored.append((tok, score))

    scored.sort(key=lambda x: x[1], reverse=True)

    # De-dupe while preserving order.
    seen: Set[str] = set()
    out: List[str] = []
    for tok, _ in scored:
        if tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
        if len(out) >= top_n:
            break
    return out


def _coverage_score(matched: int, total: int) -> float:
    if total <= 0:
        return 0.0

    # Smooth a bit so 0 coverage is 0, full is 100.
    raw = matched / total
    return max(0.0, min(1.0, raw)) * 100.0


@dataclass
class MatchResult:
    match_percent: float
    matched_keywords: List[str]
    missing_keywords: List[str]


def score_resume_to_jd(resume_text: str, jd_text: str, *, jd_keywords: Sequence[str] | None = None) -> MatchResult:
    jd_text = jd_text or ""
    resume_text = resume_text or ""

    if not jd_text.strip():
        return MatchResult(0.0, [], [])

    if jd_keywords is None:
        jd_keywords = extract_keywords(jd_text)

    if not jd_keywords:
        return MatchResult(0.0, [], [])

    resume_norm = _normalize(resume_text).lower()

    matched: List[str] = []
    missing: List[str] = []

    for kw in jd_keywords:
        if not kw:
            continue
        # keyword presence heuristic
        if kw.lower() in resume_norm:
            matched.append(kw)
        else:
            missing.append(kw)

    pct = _coverage_score(len(matched), len(jd_keywords))
    # Small compression for very small keyword sets (keeps UI stable)
    if len(jd_keywords) < 10:
        pct = pct * 0.98

    # Round for UI
    pct = float(f"{pct:.1f}")
    return MatchResult(match_percent=pct, matched_keywords=matched, missing_keywords=missing)


def score_text_to_keywords(text: str, jd_keywords: Sequence[str]) -> MatchResult:
    text = text or ""
    text_norm = _normalize(text).lower()

    matched: List[str] = []
    missing: List[str] = []

    for kw in jd_keywords:
        if not kw:
            continue
        if kw.lower() in text_norm:
            matched.append(kw)
        else:
            missing.append(kw)

    pct = _coverage_score(len(matched), len(jd_keywords))
    pct = float(f"{pct:.1f}")
    return MatchResult(match_percent=pct, matched_keywords=matched, missing_keywords=missing)


def score_resume_against_jobs(*, resume_text: str, jobs: Iterable[dict]) -> List[dict]:
    """Phase 1 scorer.

    Architecture goal (Phase 1): Resume-only matching against ALL fetched jobs.

    For now we reuse the existing keyword-coverage logic by extracting keywords from each job's
    title/department/raw description (best available text), then scoring keyword presence in the
    resume text.

    Returns per-job objects compatible with the Phase-1 frontend table.
    """

    resume_text = resume_text or ""
    resume_text_norm = _normalize(resume_text).lower()

    def _job_text(job: dict) -> str:
        parts: List[str] = []
        for key in ("description", "summary", "raw_text", "title", "department", "work_location_option"):
            v = job.get(key)
            if isinstance(v, str) and v.strip():
                parts.append(v)
        raw = job.get("raw") or job.get("raw_json")
        if isinstance(raw, dict):
            for k in ("description", "jobDescription", "about", "summary"):
                v = raw.get(k)
                if isinstance(v, str) and v.strip():
                    parts.append(v)
        if isinstance(raw, str) and raw.strip():
            parts.append(raw)
        return "\n".join(parts)

    scored: List[dict] = []

    for job in jobs or []:
        job_text = _job_text(job)
        jd_keywords = extract_keywords(job_text)
        matched = []
        missing = []

        for kw in jd_keywords:
            if not kw:
                continue
            if kw.lower() in resume_text_norm:
                matched.append(kw)
            else:
                missing.append(kw)

        pct = _coverage_score(len(matched), len(jd_keywords))
        pct = float(f"{pct:.1f}")

        # Phase 1 mapping: keep a single keyword-based score and fan it out.
        skill_match = pct
        experience_match = pct

        job_title = job.get("title") or job.get("job_title") or "Untitled"
        company = job.get("department") or job.get("company") or ""
        location = None
        if job.get("location"):
            location = job.get("location")
        elif job.get("standardized_locations"):
            locs = job.get("standardized_locations")
            if isinstance(locs, list) and locs:
                location = locs[0]
        elif job.get("locations"):
            locs = job.get("locations")
            if isinstance(locs, list) and locs:
                location = locs[0]
        if not location:
            location = job.get("work_location_option") or ""

        apply_link = job.get("job_url") or job.get("apply_link") or ""

        summary = (
            "Strong match" if pct >= 70 else "Moderate match" if pct >= 40 else "Weak match"
        )
        if matched:
            summary += f" in {', '.join(matched[:5])}."
        else:
            summary += "."

        scored.append(
            {
                "job_title": job_title,
                "company": company,
                "location": location,
                "ats_score": pct,
                "skill_match": skill_match,
                "experience_match": experience_match,
                "summary": summary,
                "apply_link": apply_link,
            }
        )

    scored.sort(key=lambda x: float(x.get("ats_score", 0)), reverse=True)
    return scored


