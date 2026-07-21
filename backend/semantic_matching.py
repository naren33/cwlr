from __future__ import annotations

from dataclasses import dataclass
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass
class SemanticMatchResult:
    similarity: float
    matched: List[str]
    missing: List[str]

@dataclass
class CandidateProfile:
    resume_title: str = "Unspecified"
    years_of_experience: int = 0
    email: Optional[str] = None
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None
    skills: Optional[List[str]] = None
    companies: Optional[List[str]] = None
    notice_period: Optional[str] = None
    availability: Optional[str] = None



def _safe_float(x, default: float = 0.0) -> float:
    try:
        v = float(x)
        if v != v:  # NaN
            return default
        return v
    except Exception:
        return default


_embedder_cache: Dict[Tuple[str, Optional[str]], MiniLMEmbedder] = {}


def get_embedder(
    model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
    device: Optional[str] = None,
) -> MiniLMEmbedder:
    """Get or create a cached MiniLMEmbedder instance."""
    key = (model_name, device)
    if key not in _embedder_cache:
        embedder = MiniLMEmbedder(model_name=model_name, device=device)
        embedder.load()
        _embedder_cache[key] = embedder
    return _embedder_cache[key]


class MiniLMEmbedder:
    """Lazy-load sentence-transformers model.

    Uses sentence-transformers' MiniLM variants by default.

    If the model/dependency isn't available, falls back to keyword-based similarity
    (0..1) so the pipeline stays alive.
    """

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        *,
        device: Optional[str] = None,
    ):
        self.model_name = model_name
        self.device = device
        self._model = None
        self._backend = None  # sentence-transformers

    def load(self) -> None:
        if self._model is not None:
            return

        try:
            from sentence_transformers import SentenceTransformer  # type: ignore

            self._model = SentenceTransformer(self.model_name, device=self.device)
            self._backend = "sentence-transformers"
        except Exception:
            # Keep running: caller can do keyword-only.
            self._model = None
            self._backend = None

    @property
    def backend(self) -> Optional[str]:
        return self._backend

    def embed(self, texts: Sequence[str]) -> List[List[float]]:
        self.load()
        if self._model is None:
            return []

        # sentence-transformers returns list[np.array]
        vecs = self._model.encode(list(texts), normalize_embeddings=True)
        return [list(v) for v in vecs]


def cosine_similarity_unit_vectors(a: Sequence[float], b: Sequence[float]) -> float:
    # Assume embeddings are L2-normalized; cosine = dot product.
    # Still safe with non-unit vectors.
    if not a or not b or len(a) != len(b):
        return 0.0
    s = 0.0
    for i in range(len(a)):
        s += float(a[i]) * float(b[i])
    return s


def semantic_similarity(
    *,
    embedder: MiniLMEmbedder,
    resume_text: str,
    jd_text: str,
) -> float:
    """Return cosine similarity in [0,1-ish] for normalized embeddings.

    If embedding backend unavailable, returns 0.0.
    """

    embedder.load()
    if embedder._model is None:
        return 0.0

    resume_vec = embedder.embed([resume_text])
    jd_vec = embedder.embed([jd_text])
    if not resume_vec or not jd_vec:
        return 0.0

    sim = cosine_similarity_unit_vectors(resume_vec[0], jd_vec[0])
    # cosine can be [-1,1], clamp to [0,1]
    sim = max(-1.0, min(1.0, sim))
    if sim < 0:
        return 0.0
    return float(sim)


def semantic_match_score(
    *,
    resume_text: str,
    job_text: str,
    jd_keywords: Optional[Sequence[str]] = None,
    top_k_keywords: int = 6,
    model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
) -> SemanticMatchResult:
    """Compute semantic similarity and provide best-effort matched/missing tokens.

    matched/missing are derived from lexical keyword presence for now;
    this keeps UI explainability stable while semantic score improves.

    TODO: later replace matched/missing with embedding-based token grouping.
    """

    resume_text = resume_text or ""
    job_text = job_text or ""

    embedder = get_embedder(model_name=model_name)
    sim = semantic_similarity(embedder=embedder, resume_text=resume_text, jd_text=job_text)

    matched: List[str] = []
    missing: List[str] = []

    if jd_keywords:
        # quick lexical token presence for now
        job_norm = job_text.lower()
        res_norm = resume_text.lower()
        for kw in jd_keywords:
            if not kw:
                continue
            if kw.lower() in res_norm:
                matched.append(kw)
            else:
                missing.append(kw)

    # Cap lists to avoid huge UI payloads
    return SemanticMatchResult(
        similarity=_safe_float(sim, 0.0),
        matched=matched[:top_k_keywords],
        missing=missing[:top_k_keywords],
    )


import re

_COMMON_SKILLS_AND_ROLES = {
    # Roles
    "android developer", "ios developer", "software engineer", "backend engineer", 
    "frontend engineer", "full stack engineer", "fullstack developer", "qa automation",
    "qa engineer", "sdet", "devops engineer", "cloud architect", "data scientist",
    "data engineer", "machine learning engineer", "ml engineer", "system administrator",
    # Skill areas / Tech
    "android sdk", "ios sdk", "web services", "relational databases", "cloud infrastructure", "rest api",
    "restful services", "soap api", "web development", "mobile development",
    "version control", "continuous integration", "continuous deployment", "ci/cd",
    "agile methodology", "scrum master", "project management", "deep learning",
    "natural language processing", "computer vision", "location services", "gps navigation",
    "unit testing", "integration testing", "test automation", "database management",
    "microservices architecture", "distributed systems", "object oriented programming",
    "ui design", "ux design", "user interface", "user experience",
    "embedded systems", "operating systems", "network security", "cyber security",
    "data structures", "algorithms",
    # Databases & Tools
    "sql database", "nosql database", "google cloud", "amazon web services",
    "microsoft azure", "git github", "git lab", "docker containers", "kubernetes orchestration"
}

_TECH_BOOST_WORDS = {
    "python", "java", "c++", "c#", "golang", "go", "sql", "aws", "gcp", "azure", "linux",
    "docker", "kubernetes", "k8s", "spark", "pandas", "numpy", "terraform", "ansible",
    "react", "node", "typescript", "javascript", "jest", "pytest", "selenium", "cypress",
    "sdet", "automation", "testing", "test", "ci", "cd", "jenkins", "maven", "gradle",
    "rest", "api", "microservice", "kafka", "airflow", "ml", "nlp", "gnss"
}

_DOMAINS = {
    "Android": ["android", "kotlin", "jetpack", "mobile dev", "android sdk"],
    "iOS": ["ios", "swift", "objective-c", "xcode", "cocoapods", "uikit"],
    "Frontend": ["frontend", "react", "angular", "vue", "javascript", "typescript", "css", "html", "web dev", "frontend engineer"],
    "Backend": ["backend", "python", "django", "flask", "fastapi", "spring", "java", "golang", "go", "node", "express", "postgresql", "mysql", "mongodb", "backend engineer", "rest api"],
    "Data Engineering": ["data engineer", "spark", "hadoop", "etl", "airflow", "sql", "snowflake", "big data", "data pipeline"],
    "Machine Learning/AI": ["machine learning", "ml", "nlp", "computer vision", "tensorflow", "pytorch", "deep learning", "ai", "artificial intelligence"],
    "Embedded/Systems": ["embedded", "c++", "c ", "rtos", "firmware", "iot", "microcontroller", "hardware"],
    "DevOps/QA": ["devops", "qa", "sdet", "jenkins", "docker", "kubernetes", "ansible", "terraform", "ci/cd", "automation", "testing"]
}

_ROLE_ALIASES = {
    # QA/Automation roles
    "SDET": ["QA Automation Engineer", "Software Development Engineer in Test", "Test Automation Engineer", "Software Engineer in Test"],
    "Software Development Engineer in Test": ["QA Automation Engineer", "SDET", "Test Automation Engineer"],
    "QA Engineer": ["QA Automation Engineer", "Quality Engineer", "Test Engineer"],
    "Quality Engineer": ["QA Engineer", "QA Automation Engineer"],
    "Test Engineer": ["QA Engineer", "QA Automation Engineer", "SDET"],
    
    # Backend roles
    "Backend Engineer": ["Software Engineer", "Backend Developer", "Server Engineer"],
    "Backend Developer": ["Backend Engineer", "Software Engineer"],
    "Software Engineer": ["Backend Engineer", "Frontend Engineer", "Full Stack Engineer"],
    
    # Frontend roles
    "Frontend Engineer": ["Frontend Developer", "UI Engineer", "Web Developer"],
    "Frontend Developer": ["Frontend Engineer", "Web Developer"],
    "Web Developer": ["Frontend Developer", "Full Stack Developer"],
    
    # DevOps roles
    "DevOps Engineer": ["Site Reliability Engineer", "Platform Engineer", "Infrastructure Engineer"],
    "Site Reliability Engineer": ["DevOps Engineer", "Platform Engineer"],
    
    # Data roles
    "Data Scientist": ["Machine Learning Engineer", "ML Engineer", "Data Analyst"],
    "Machine Learning Engineer": ["Data Scientist", "ML Engineer", "AI Engineer"],
    "ML Engineer": ["Machine Learning Engineer", "Data Scientist"],
    
    # Mobile roles
    "Android Developer": ["Mobile Developer", "Android Engineer"],
    "iOS Developer": ["Mobile Developer", "iOS Engineer"],
    "Mobile Developer": ["Android Developer", "iOS Developer"],
    
    # Full stack
    "Full Stack Engineer": ["Full Stack Developer", "Software Engineer"],
    "Full Stack Developer": ["Full Stack Engineer", "Software Engineer"],
}

_SOFT_SKILLS = {
    "Leadership": ["led", "managed", "mentored", "spearheaded", "directed", "oversaw", "co-ordinated"],
    "Communication": ["communicated", "presented", "authored", "negotiated", "liaised", "documented"],
    "Teamwork": ["collaborated", "partnered", "cross-functional", "team player", "worked with", "paired with"],
    "Problem-Solving": ["resolved", "solved", "analyzed", "troubleshot", "optimized", "debugged"],
    "Initiative": ["created", "initiated", "developed", "introduced", "pioneered", "prototyped"],
}



def normalize_title_with_aliases(title: str) -> str:
    """Normalize a job title using role aliases for better matching."""
    if not title:
        return title
    
    title_lower = title.lower().strip()
    
    # 1. Prioritize exact matches for both canonical and alias titles
    for canonical, aliases in _ROLE_ALIASES.items():
        if title_lower == canonical.lower():
            return canonical
        for alias in aliases:
            if title_lower == alias.lower():
                return canonical
    
    # 2. Fallback to partial/contained matches if no exact match was found
    for canonical, aliases in _ROLE_ALIASES.items():
        if canonical.lower() in title_lower:
            return canonical
        for alias in aliases:
            if alias.lower() in title_lower:
                return canonical
    
    return title


def _extract_resume_title_ner(resume_text: str, model_path: str = "./ner_job_title_model") -> Optional[str]:
    """
    Extracts a job title using a custom-trained spaCy NER model.
    
    This function attempts to load a spaCy model from `model_path`. If the model
    is found, it will identify and return the first text segment labeled as "JOB_TITLE".
    
    Args:
        resume_text: The full text of the resume.
        model_path: Path to the trained spaCy NER model directory.
        
    Returns:
        The text of the job title if found, otherwise None.
    """
    try:
        import spacy
        nlp_ner = spacy.load(model_path)
        doc = nlp_ner(resume_text)
        for ent in doc.ents:
            if ent.label_ == "JOB_TITLE":
                return ent.text
    except (OSError, ImportError):
        return None # Model not found or spaCy not installed

def extract_resume_title(resume_text: str) -> str:
    """
    Extracts the most likely job title from the resume text using a ranked candidate approach.
    It prioritizes shorter lines near the top that contain known role keywords.
    """
    if not resume_text:
        return "Unspecified"

    # --- NER-based Extraction (Preferred Method) ---
    # Attempt to use the custom NER model first. If it returns a title, use it.
    ner_title = _extract_resume_title_ner(resume_text)
    if ner_title:
        return ner_title
    # --- Fallback to Heuristic Method if NER fails or is not available ---

    lines = [line.strip() for line in resume_text.split("\n") if line.strip()]
    if not lines:
        return "Unspecified"

    # Use a comprehensive set of keywords from existing role definitions
    title_keywords = _COMMON_SKILLS_AND_ROLES | set(_ROLE_ALIASES.keys()) | {"developer", "engineer", "architect", "analyst", "manager", "lead", "specialist", "programmer", "consultant"}

    candidates = []
    # Search the top 8 lines for potential titles
    for i, line in enumerate(lines[:8]):
        line_lower = line.lower()

        # --- Exclusion Rules ---
        # Exclude contact info, links, or summary-like long lines.
        # Allow a long first line if it contains a clear title keyword to support one-line resume headers.
        if "@" in line or "http" in line or "linkedin.com" in line:
            continue
        if len(line) > 70 and not any(kw in line_lower for kw in title_keywords):
            continue
        # Exclude lines that look like phone numbers
        if re.search(r'\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b', line):
            continue
        # Exclude lines that look like locations
        if re.search(r'\b(india|usa|uk|hyderabad|bangalore|pune|delhi)\b', line_lower) and len(line.split()) < 5:
            continue

        # Check if the line contains any title keywords
        if any(kw in line_lower for kw in title_keywords):
            # Score candidates: higher score is better.
            # Prioritize lines closer to the top and shorter lines.
            score = (10 - i) - (len(line) / 10.0)
            
            # Boost score for lines that are *only* a title (e.g., "Software Engineer")
            if len(line.split()) <= 4:
                score += 5

            candidates.append({"title": line, "score": score})

    if not candidates:
        # Fallback to the second line if it's not contact info, as it's a common pattern
        if len(lines) > 1 and "@" not in lines[1] and "http" not in lines[1]:
            return lines[1]
        return "Unspecified"

    # Return the title from the highest-scored candidate
    best_candidate = sorted(candidates, key=lambda x: x["score"], reverse=True)[0]
    return best_candidate["title"]


def extract_candidate_resume_phrases(resume_text: str) -> List[str]:
    if not resume_text:
        return []
        
    # Split by common delimiters: newlines, commas, semicolons, bullet points, pipes
    delimiters = re.compile(r"[\n,;•\-\*\|\t\(\)]+")
    phrases = delimiters.split(resume_text)
    
    unique_phrases = []
    seen = set()
    for p in phrases:
        p_clean = p.strip(" ._-\t\n\r")
        if len(p_clean) >= 2:
            p_lower = p_clean.lower()
            if p_lower not in seen:
                seen.add(p_lower)
                unique_phrases.append(p_clean)
    return unique_phrases


def classify_domains(title: str, text: str) -> List[str]:
    title_lower = (title or "").lower()
    text_lower = (text or "").lower()
    
    matched_domains = []
    for domain, keywords in _DOMAINS.items():
        # Higher weight to title matches
        title_match = any(kw in title_lower for kw in keywords)
        # Check text matches
        text_match_count = sum(1 for kw in keywords if kw in text_lower)
        
        # If it's in the title, or we have multiple keyword matches in the text
        if title_match or text_match_count >= 2:
            matched_domains.append(domain)
            
    # Fallback ONLY if the title actually suggests they are a software engineer/developer
    if not matched_domains:
        if any(term in title_lower for term in ["software", "engineer", "developer", "programmer", "architect", "sdet", "analyst"]):
            if "react" in text_lower or "html" in text_lower or "js" in text_lower:
                matched_domains.append("Frontend")
            else:
                matched_domains.append("Backend")
            
    return matched_domains


def extract_years_of_experience(text: str) -> int:
    """Extract years of experience from text.
    
    Returns 0 if no experience is found.
    """
    if not text:
        return 0
    
    import re
    text_lower = text.lower()
    
    # Pattern 1: "X+ years" or "X+ years of experience"
    pattern1 = r'(\d+)\+?\s*years?(?:\s*of\s*experience)?'
    match1 = re.search(pattern1, text_lower)
    if match1:
        return int(match1.group(1))
    
    # Pattern 2: "X years" or "X years experience"
    pattern2 = r'(\d+)\s*years?(?:\s*of\s*experience)?'
    match2 = re.search(pattern2, text_lower)
    if match2:
        return int(match2.group(1))
    
    # Pattern 3: "X-Y years" range - take the higher end
    pattern3 = r'(\d+)\s*-\s*(\d+)\s*years?'
    match3 = re.search(pattern3, text_lower)
    if match3:
        return int(match3.group(2))
    
    return 0


def _format_skill_display_name(skill: str) -> str:
    """Applies consistent capitalization for display."""
    s_lower = skill.lower()
    # Handle special cases for consistent display
    if s_lower in ["aws", "gcp", "azure", "sdet", "ci", "cd", "api", "ml", "nlp", "gnss", "k8s"]:
        return s_lower.upper()
    if s_lower == "c++":
        return "C++"
    if s_lower == "c#":
        return "C#"
    # Default to title case for multi-word or single-word skills
    return skill.title()


def _fallback_extract_keywords(text: str, top_n: int = 25) -> List[str]:
    """
    Frequency-based keyword extraction. Moved from ats_scoring to avoid circular dependency.
    """
    from backend.ats_scoring import tokenize  # Local import to prevent circular dependency at module level

    tokens = tokenize(text)
    if not tokens:
        return []

    # Prefer terms that look like skills/tech or role tokens.
    candidates = [t for t in tokens if len(t) >= 3]
    freq = Counter(candidates)

    # Additional boosts for tech-like tokens.
    scored: List[Tuple[str, float]] = []
    for tok, cnt in freq.items():
        score = float(cnt)
        if tok in _TECH_BOOST_WORDS:
            score += 3.0
        if any(ch.isdigit() for ch in tok):
            score += 1.0
        scored.append((tok, score))

    scored.sort(key=lambda x: x[1], reverse=True)

    # De-dupe while preserving order.
    seen: set[str] = set()
    out: List[str] = []
    for tok, _ in scored:
        if tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
        if len(out) >= top_n:
            break
    return out


def extract_jd_skills(jd_text: str, top_n: int = 15) -> List[str]:
    """
    Extracts skills from a job description using a single-pass regex for performance
    and clarity, with a fallback to frequency-based extraction.
    """
    jd_text = jd_text or ""
    if not jd_text.strip():
        return []

    # Combine all known skills and tech words into a single regex for one-pass extraction.
    # Sort by length descending to match longer phrases first (e.g., "React Native" before "React").
    all_known_terms = sorted(
        list(_COMMON_SKILLS_AND_ROLES | _TECH_BOOST_WORDS),
        key=len,
        reverse=True
    )
    
    # Create a regex pattern that finds any of these terms as whole words.
    pattern = r"\b(" + "|".join(re.escape(term) for term in all_known_terms) + r")\b"
    
    # Find all matches in a case-insensitive way.
    matches = re.finditer(pattern, jd_text, re.IGNORECASE)
    
    # Use a set to store the lowercase version of seen skills to handle duplicates.
    seen_lower = set()
    extracted = []
    for match in matches:
        skill = match.group(0)
        if skill.lower() not in seen_lower:
            seen_lower.add(skill.lower())
            extracted.append(_format_skill_display_name(skill))

    # Fallback to frequency-based extraction if the regex method found too few skills.
    generic_words_to_ignore = {
        "seeking", "required", "skill", "skills", "experience", "years", "candidate", 
        "role", "position", "company", "team", "work", "job", "description", "details",
        "looking", "strong", "ability", "written", "verbal", "communication", "plus",
        "nice", "have", "want", "need", "degree", "field", "related"
    }
    if len(extracted) < 5:
        legacy_kws = _fallback_extract_keywords(jd_text, top_n=25)
        for kw in legacy_kws:
            kw_lower = kw.lower()
            if kw_lower not in seen_lower and len(kw_lower) >= 3 and kw_lower not in generic_words_to_ignore:
                seen_lower.add(kw_lower)
                extracted.append(_format_skill_display_name(kw))
                
    return extracted[:top_n]


def extract_soft_skills(
    text: str,
    phrases_to_check: List[str],
    embedder: MiniLMEmbedder,
    text_phrase_embs: List[List[float]],
    threshold: float = 0.50
) -> Dict[str, float]:
    """
    Analyzes text for demonstrated soft skills using semantic similarity.

    Args:
        text: The text to analyze (e.g., a resume).
        phrases_to_check: A list of phrases from the text to check against soft skills.
        embedder: The sentence transformer embedder instance.
        text_phrase_embs: Pre-computed embeddings for phrases_to_check.
        threshold: The minimum similarity score to be considered a match.

    Returns:
        A dictionary mapping detected soft skills to a confidence score.
    """
    if not text or not phrases_to_check or embedder.backend is None:
        return {}

    detected_skills = {}

    for skill, keywords in _SOFT_SKILLS.items():
        # Embed the representative keywords for the soft skill
        skill_embs = embedder.embed(keywords)
        
        max_sim = 0.0
        for phrase_emb in text_phrase_embs:
            for skill_emb in skill_embs:
                sim = cosine_similarity_unit_vectors(phrase_emb, skill_emb)
                if sim > max_sim:
                    max_sim = sim
        
        if max_sim >= threshold:
            detected_skills[skill] = round(max_sim, 2)
            
    return detected_skills


def extract_contact_info(text: str) -> Dict[str, Optional[str]]:
    """Extracts email, phone, and LinkedIn URL from text."""
    text_lower = text.lower()
    contact_info = {"email": None, "phone": None, "linkedin_url": None}

    # Email
    email_match = re.search(r"[\w\.\-]+@[\w\.\-]+\.\w+", text_lower)
    if email_match:
        contact_info["email"] = email_match.group(0)

    # Phone (handles various formats)
    phone_match = re.search(r"(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}", text)
    if phone_match:
        contact_info["phone"] = phone_match.group(0)

    # LinkedIn URL
    linkedin_match = re.search(r"linkedin\.com/in/[\w\-]+", text_lower)
    if linkedin_match:
        contact_info["linkedin_url"] = f"https://www.{linkedin_match.group(0)}"

    return contact_info


def extract_notice_period(text: str) -> Optional[str]:
    """Extracts notice period from text."""
    text_lower = text.lower()
    # Look for patterns like "30 days", "1 month", "immediate"
    match = re.search(r"(immediate(?:ly)?|\d{1,2}\s*(?:days?|weeks?|months?))(?:\s*notice)?", text_lower)
    if match:
        return match.group(1).title()
    return None


def extract_companies(text: str) -> List[str]:
    """A simple heuristic to extract company names from experience sections."""
    companies = []
    # Look for lines that might be company names (often followed by a date range)
    lines = text.split('\n')
    for i, line in enumerate(lines):
        # A company name is often on a line by itself, before a line with a date
        if len(line.split()) < 4 and i + 1 < len(lines) and re.search(r'\d{4}', lines[i+1]):
            # Exclude lines that are just job titles
            if not any(kw in line.lower() for kw in ["engineer", "developer", "lead", "manager"]):
                companies.append(line.strip())
    return list(set(companies))[:3] # Return top 3 unique


def extract_full_candidate_profile(resume_text: str) -> CandidateProfile:
    """
    Extracts a comprehensive profile from a resume text.
    """
    contact_info = extract_contact_info(resume_text)
    
    # Use existing functions for consistency
    title = extract_resume_title(resume_text)
    experience = extract_years_of_experience(resume_text)
    skills = extract_jd_skills(resume_text, top_n=20) # Get more skills for profile
    
    # Use new functions
    companies = extract_companies(resume_text)
    notice = extract_notice_period(resume_text)

    return CandidateProfile(
        resume_title=title,
        years_of_experience=experience,
        email=contact_info.get("email"),
        phone=contact_info.get("phone"),
        linkedin_url=contact_info.get("linkedin_url"),
        skills=skills,
        companies=companies,
        notice_period=notice,
        availability=None # Availability is too complex for reliable regex
    )
