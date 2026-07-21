from backend.semantic_matching import extract_jd_skills, normalize_title_with_aliases, classify_domains, extract_resume_title


def test_extract_jd_skills_returns_keyword_list():
    text = "Experience with Python, Selenium, Jenkins, Docker, and CI/CD."
    keywords = extract_jd_skills(text, top_n=5)

    assert isinstance(keywords, list)
    assert "python" in [k.lower() for k in keywords]
    assert "selenium" in [k.lower() for k in keywords]


def test_normalize_title_with_aliases_maps_similar_titles():
    assert normalize_title_with_aliases("SDET - GNSS Testing") == normalize_title_with_aliases("QA Automation Engineer")


def test_classify_domains_detects_relevant_domains():
    domains = classify_domains("Senior QA Automation Engineer", "Experience with GNSS, embedded systems, and test automation.")
    assert "DevOps/QA" in domains or "Embedded/Systems" in domains


def test_extract_resume_title_from_resume_text():
    resume_text = "Narendra Test\nSenior QA Automation Engineer\nExperienced test engineer."
    title = extract_resume_title(resume_text)
    assert "Senior QA Automation Engineer" in title
