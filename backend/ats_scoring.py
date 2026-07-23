from __future__ import annotations

import re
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

    if not jd_text.strip():
        return MatchResult(0.0, [], [])

    if not jd_keywords:
        return MatchResult(0.0, [], [])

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
    """Phase 1 Scorer - Advanced Role Matching Engine.

    Combines Exact Title Match, Semantic Title Match, Required Skill Coverage,
    and Domain Similarity into a weighted ATS score.
    """
    resume_text = resume_text or ""
    resume_text_norm = _normalize(resume_text).lower()

    # Convert iterable to list
    job_list = list(jobs or [])
    if not job_list:
        return []

    # 1. Extract Resume details
    from backend.semantic_matching import (
        extract_resume_title,
        extract_candidate_resume_phrases,
        classify_domains,
        extract_jd_skills,
        normalize_title_with_aliases,
        extract_years_of_experience,
        extract_soft_skills,
    )

    # Ensure this scorer also works when called from within the `backend` package.
    # (Avoid `from semantic_matching import ...` style imports.)


    resume_title = extract_resume_title(resume_text)
    resume_title_normalized = normalize_title_with_aliases(resume_title)
    resume_phrases = extract_candidate_resume_phrases(resume_text)
    resume_domains = classify_domains(resume_title, resume_text)
    resume_years_exp = extract_years_of_experience(resume_text)

    # 2. Setup Embedder
    embedder = None
    resume_title_emb = None
    resume_phrase_embs = []
    try:
        from backend.semantic_matching import get_embedder
        embedder = get_embedder()

        if embedder is not None and embedder.backend is not None:

            # Embed resume title
            title_embs = embedder.embed([resume_title])
            if title_embs:
                resume_title_emb = title_embs[0]
            # Embed resume phrases
            if resume_phrases:
                resume_phrase_embs = embedder.embed(resume_phrases)
    except Exception:
        embedder = None

    # Helper to concatenate job text fields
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

    # 3. Extract Job details & unique items for batch embedding
    job_titles = []
    job_titles_normalized = []
    job_skills_list = []
    unique_skills_set = set()

    for job in job_list:
        title = job.get("title") or job.get("job_title") or "Untitled"
        title_normalized = normalize_title_with_aliases(title)
        job_titles.append(title)
        job_titles_normalized.append(title_normalized)
        
        skills = extract_jd_skills(_job_text(job))
        job_skills_list.append(skills)
        for sk in skills:
            unique_skills_set.add(sk.lower())

    unique_job_titles = list(set(job_titles))
    unique_skills = list(unique_skills_set)

    # 4. Batch Embed job titles and skills
    title_emb_map = {}
    skill_emb_map = {}

    if embedder is not None and embedder.backend is not None:
        try:
            if unique_job_titles:
                title_embs = embedder.embed(unique_job_titles)
                for t, emb in zip(unique_job_titles, title_embs):
                    title_emb_map[t] = emb
            if unique_skills:
                skill_embs = embedder.embed(unique_skills)
                for s, emb in zip(unique_skills, skill_embs):
                    skill_emb_map[s] = emb
        except Exception:
            pass

    scored: List[dict] = []

    # 5. Score each job against the resume
    for i, job in enumerate(job_list):
        jd_title = job_titles[i]
        jd_title_normalized = normalize_title_with_aliases(jd_title)
        jd_skills = job_skills_list[i]
        jd_domains = classify_domains(jd_title, _job_text(job))
        jd_years_exp = extract_years_of_experience(_job_text(job))

        # If the resume is empty, return zeroed scores for all jobs.
        if not resume_text_norm:
            summary = "No resume content provided."
            scored.append(
                {
                    "job_title": jd_title,
                    "company": job.get("department") or job.get("company") or "",
                    "location": job.get("location") or "",
                    "ats_score": 0.0,
                    "skill_match": 0.0,
                    "experience_match": 0.0,
                    "semantic_similarity_score": 0.0,
                    "hybrid_ats_score": 0.0,
                    "summary": summary,
                    "apply_link": job.get("job_url") or job.get("apply_link") or "",
                    "resume_title": resume_title,
                    "resume_domains": resume_domains,
                    "job_domains": jd_domains,
                    "exact_title_score": 0.0,
                    "semantic_title_score": 0.0,
                    "skill_coverage_score": 0.0,
                    "domain_similarity_score": 0.0,
                    "experience_match_score": 0.0,
                    "matched_skills": [],
                    "semantic_matches": [],
                    "missing_skills": jd_skills,
                    "soft_skill_score": 0.0,
                    "detected_soft_skills": {},
                }
            )
            continue

        # Extract required soft skills from JD (simple keyword check)
        from backend.semantic_matching import _SOFT_SKILLS
        jd_text_lower = _job_text(job).lower()
        required_soft_skills = []
        for skill, keywords in _SOFT_SKILLS.items():
            if any(kw in jd_text_lower for kw in keywords):
                required_soft_skills.append(skill)

        # A. Exact Title Match (15% - reduced from 30%)
        jd_title_clean = jd_title_normalized.lower().strip()
        res_title_clean = resume_title_normalized.lower().strip()
        
        exact_title_score = 0.0
        if jd_title_clean == res_title_clean:
            exact_title_score = 100.0
        elif jd_title_clean in res_title_clean or res_title_clean in jd_title_clean:
            exact_title_score = 80.0
        else:
            # If the extracted title appears verbose, use the first phrase for title matching.
            resume_title_short = res_title_clean
            if len(res_title_clean) > 40:
                resume_title_short = re.split(r"\bwith\b| - |\||/|\\n", res_title_clean)[0].strip()

            if resume_title_short and (jd_title_clean in resume_title_short or resume_title_short in jd_title_clean):
                exact_title_score = 80.0
            else:
                jd_tokens = set(re.findall(r"[a-zA-Z0-9_\-\+\.]+", jd_title_clean))
                res_tokens = set(re.findall(r"[a-zA-Z0-9_\-\+\.]+", resume_title_short))
                overlap = jd_tokens.intersection(res_tokens)
                if len(overlap) >= 2 and len(jd_tokens) >= 3:
                    exact_title_score = 40.0
                else:
                    exact_title_score = 0.0

        # B. Semantic Title Match (30%)
        semantic_title_score = 0.0
        if resume_title_emb is not None and jd_title in title_emb_map:
            try:
                from backend.semantic_matching import cosine_similarity_unit_vectors
                sim = cosine_similarity_unit_vectors(resume_title_emb, title_emb_map[jd_title])

                sim = max(-1.0, min(1.0, sim))
                semantic_title_score = max(0.0, sim * 100.0)
            except Exception:
                pass

        if semantic_title_score < 80.0:
            raw_jd_tokens = set(re.findall(r"[a-zA-Z0-9_\-\+\.]+", jd_title.lower()))
            raw_resume_tokens = set(re.findall(r"[a-zA-Z0-9_\-\+\.]+", resume_title.lower()))
            if len(raw_jd_tokens.intersection(raw_resume_tokens)) >= 2:
                semantic_title_score = max(semantic_title_score, 80.0)

        # C. Domain Similarity (20%)
        has_domain_overlap = any(d in resume_domains for d in jd_domains)
        domain_similarity_score = 100.0 if has_domain_overlap else 0.0

        # D. Experience Match (10%)
        experience_match_score = 0.0
        implied_jd_years = _implied_years_for_title(jd_title)
        required_years = jd_years_exp if jd_years_exp > 0 else implied_jd_years

        if required_years > 0:
            if resume_years_exp >= required_years:
                experience_match_score = 100.0
            elif resume_years_exp > 0:
                experience_match_score = (resume_years_exp / required_years) * 100.0
            else:
                experience_match_score = 0.0
        else:
            # No explicit requirement and no inferred seniority level.
            # Cap the fallback score so generic job titles do not receive a perfect experience match.
            default_expected_years = 5
            if resume_years_exp > 0:
                experience_match_score = min((resume_years_exp / default_expected_years) * 100.0, 80.0)
            else:
                experience_match_score = 0.0

        # E. Required Skill Coverage (35%)
        matched_skills = []
        semantic_matches = []
        missing_skills = []
        total_skill_score = 0.0

        for sk in jd_skills:
            sk_lower = sk.lower()
            
            # Exact Match check (substring in resume text)
            if sk_lower in resume_text_norm:
                matched_skills.append(sk)
                total_skill_score += 1.0
                continue
                
            # Semantic Match check
            best_sim = 0.0
            best_phrase = None
            if embedder is not None and sk_lower in skill_emb_map and resume_phrase_embs:
                try:
                    from backend.semantic_matching import cosine_similarity_unit_vectors

                    sk_emb = skill_emb_map[sk_lower]
                    for phrase, phrase_emb in zip(resume_phrases, resume_phrase_embs):
                        sim = cosine_similarity_unit_vectors(sk_emb, phrase_emb)
                        if sim > best_sim:
                            best_sim = sim
                            best_phrase = phrase
                except Exception:
                    pass
            
            if best_sim >= 0.55:
                semantic_matches.append({
                    "job_term": sk,
                    "resume_term": best_phrase,
                    "similarity": round(best_sim, 2)
                })
                total_skill_score += best_sim
            else:
                missing_skills.append(sk)

        if jd_skills:
            skill_coverage_score = (total_skill_score / len(jd_skills)) * 100.0
        else:
            skill_coverage_score = 0.0

        # F. Soft Skill Match (10%)
        soft_skill_score = 0.0
        detected_soft_skills = {}
        if required_soft_skills and embedder is not None:
            detected_soft_skills = extract_soft_skills(resume_text, resume_phrases, embedder, resume_phrase_embs)
            
            matched_soft_skill_count = 0
            for skill in required_soft_skills:
                if skill in detected_soft_skills:
                    matched_soft_skill_count += 1
            
            if required_soft_skills:
                soft_skill_score = (matched_soft_skill_count / len(required_soft_skills)) * 100.0

        # G. Combine Scores (With Soft Skills)
        # Weights: 15% exact title, 25% semantic title, 30% skills, 10% domain, 10% experience, 10% soft skills
        ats_score = (
            (0.15 * exact_title_score) +
            (0.25 * semantic_title_score) +
            (0.30 * skill_coverage_score) +
            (0.10 * domain_similarity_score) +
            (0.10 * experience_match_score) +
            (0.10 * soft_skill_score)
        )
        ats_score = float(f"{ats_score:.1f}")

        # Summary Generation
        summary_parts = []
        if exact_title_score >= 100.0:
            summary_parts.append("Exact title match.")
        elif exact_title_score >= 80.0:
            summary_parts.append("Close title match.")
        elif semantic_title_score >= 70.0:
            summary_parts.append("Strong semantic title alignment.")
            
        if domain_similarity_score >= 100.0:
            summary_parts.append(f"Shares domain ({', '.join(jd_domains[:2])}).")
            
        if matched_skills:
            summary_parts.append(f"Matched {len(matched_skills)} skills.")
        if semantic_matches:
            summary_parts.append(f"Matched {len(semantic_matches)} skills semantically.")
            
        summary = " ".join(summary_parts) if summary_parts else "Moderate match."

        # Keep existing fields for client backward compatibility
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

        scored.append(
            {
                "job_title": jd_title,
                "company": company,
                "location": location,
                "ats_score": ats_score,
                "skill_match": float(f"{skill_coverage_score:.1f}"),
                "experience_match": float(f"{experience_match_score:.1f}"),
                "semantic_similarity_score": float(f"{semantic_title_score / 100.0:.2f}"),
                "hybrid_ats_score": ats_score,
                "summary": summary,
                "apply_link": apply_link,
                # New detailed fields
                "resume_title": resume_title,
                "resume_domains": resume_domains,
                "job_domains": jd_domains,
                "exact_title_score": exact_title_score,
                "semantic_title_score": float(f"{semantic_title_score:.1f}"),
                "skill_coverage_score": float(f"{skill_coverage_score:.1f}"),
                "domain_similarity_score": domain_similarity_score,
                "experience_match_score": float(f"{experience_match_score:.1f}"),
                "matched_skills": matched_skills,
                "semantic_matches": semantic_matches,
                "missing_skills": missing_skills,
                "soft_skill_score": float(f"{soft_skill_score:.1f}"),
                "detected_soft_skills": detected_soft_skills,
            }
        )

    # Sort by the new ATS score
    scored.sort(key=lambda x: float(x.get("ats_score", 0)), reverse=True)
    return scored


def _implied_years_for_title(title: str) -> int:
    title_lower = (title or "").lower()
    if any(keyword in title_lower for keyword in ["director", "head", "principal", "vp", "vice president"]):
        return 7
    if any(keyword in title_lower for keyword in ["lead", "manager", "senior", "sr", "staff"]):
        return 5
    if any(keyword in title_lower for keyword in ["junior", "entry", "associate", "intern"]):
        return 1
    return 0


def _recommend_role_aliases(job_title: str) -> list[str]:
    from backend.semantic_matching import _ROLE_ALIASES, normalize_title_with_aliases

    if not job_title:
        return []

    canonical = normalize_title_with_aliases(job_title)
    aliases = []
    if canonical in _ROLE_ALIASES:
        aliases = _ROLE_ALIASES.get(canonical, [])
    else:
        for canonical_name, alias_list in _ROLE_ALIASES.items():
            if canonical_name.lower() == job_title.lower() or job_title.lower() in [a.lower() for a in alias_list]:
                aliases = alias_list
                break
    return aliases


def build_ats_report(result: dict, job: dict) -> dict:
    """Build a user-facing detailed report for a single resume/job match."""
    from backend.semantic_matching import _SOFT_SKILLS

    report = {
        "job_title": job.get("title") or job.get("job_title"),
        "ats_score": result.get("ats_score", 0.0),
        "matched_job": result.get("summary", ""),
        "why_matched": [],
        "why_not_perfect": [],
        "improvement_suggestions": [],
    }

    if result.get("domain_similarity_score", 0.0) >= 100.0:
        report["why_matched"].append("Resume and job share the same domain.")
    if result.get("skill_coverage_score", 0.0) >= 60.0:
        report["why_matched"].append("Resume covers many required skills.")
    if result.get("exact_title_score", 0.0) >= 80.0:
        report["why_matched"].append("Resume title matches the job role closely.")
    elif result.get("semantic_title_score", 0.0) >= 70.0:
        report["why_matched"].append("Resume title is semantically similar to the job title.")
    if result.get("experience_match_score", 0.0) >= 80.0:
        report["why_matched"].append("Resume demonstrates sufficient experience for the role.")

    if result.get("exact_title_score", 0.0) < 100.0:
        report["why_not_perfect"].append("No exact title equality.")
    if 0.0 <= result.get("semantic_title_score", 0.0) < 70.0:
        report["why_not_perfect"].append("Semantic title similarity is not strong enough.")
    if result.get("skill_coverage_score", 0.0) < 80.0:
        report["why_not_perfect"].append("Skill coverage is below the high-match threshold.")
    if result.get("experience_match_score", 0.0) < 80.0:
        report["why_not_perfect"].append("Experience does not fully meet the role expectations.")
    if result.get("domain_similarity_score", 0.0) < 100.0:
        report["why_not_perfect"].append("Domain alignment could be improved.")

    missing_skills = result.get("missing_skills", []) or []
    if missing_skills:
        report["improvement_suggestions"].append(
            f"Add or highlight skills: {', '.join(missing_skills[:6])}."
        )

    if result.get("exact_title_score", 0.0) < 100.0:
        title = report["job_title"] or "target role"
        report["improvement_suggestions"].append(
            f"Use the exact job title '{title}' or known aliases in your resume header or summary."
        )
        aliases = _recommend_role_aliases(title)
        if aliases:
            report["improvement_suggestions"].append(
                f"Also include equivalent role names such as: {', '.join(aliases)}."
            )

    if result.get("semantic_title_score", 0.0) < 70.0 and result.get("exact_title_score", 0.0) == 0.0:
        report["improvement_suggestions"].append(
            "Add related title terms and role context to improve semantic title alignment."
        )

    if result.get("experience_match_score", 0.0) < 100.0:
        report["improvement_suggestions"].append(
            "Provide quantified experience, project duration, or leadership scope to improve experience matching."
        )

    if result.get("skill_coverage_score", 0.0) < 80.0:
        report["improvement_suggestions"].append(
            "Strengthen your resume by listing more of the required skills and tools used in the role."
        )

    if result.get("soft_skill_score", 0.0) < 50.0 and any(sk in result.get("detected_soft_skills", {}) for sk in _SOFT_SKILLS):
        report["improvement_suggestions"].append(
            "Add concrete examples of soft skills such as leadership, communication, or teamwork."
        )

    if not report["why_matched"]:
        report["why_matched"].append("The resume has some overlap, but it does not strongly match this job.")
    if not report["why_not_perfect"]:
        report["why_not_perfect"].append("This is a strong match, but there may still be room for improvement.")

    return report
