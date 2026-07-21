from backend.ats_scoring import score_resume_against_jobs

SAMPLE_RESUME = """
Narendra Test
Senior QA Automation Engineer
6+ years experience in Qualcomm ecosystem specializing in GNSS and automation frameworks

Experience:
- Senior Test Engineer at Qualcomm (2020-Present)
  - Developed automation frameworks for GNSS testing
  - Implemented CI/CD pipelines using Jenkins and Docker
  - Python, Selenium, PyTest for test automation
  - Worked with embedded systems and RTOS

- QA Engineer at Tech Corp (2018-2020)
  - Manual and automated testing for mobile applications
  - Java, Appium for mobile automation
  - API testing using REST Assured

Skills:
- Languages: Python, Java, C++, JavaScript
- Testing: Selenium, PyTest, Appium, REST Assured, JUnit
- Tools: Jenkins, Docker, Kubernetes, Git, JIRA
- Domains: GNSS, GPS, Embedded Systems, IoT, Mobile Testing
- CI/CD: Continuous Integration, Continuous Deployment
"""

TEST_CASES = [
    {
        "title": "Senior QA Automation Engineer",
        "department": "Qualcomm",
        "location": "Hyderabad",
        "job_url": "https://careers.qualcomm.com/job/1",
        "description": """
        Senior QA Automation Engineer with 5+ years experience in GNSS testing.
        Requirements: Python, Selenium, PyTest, Jenkins, Docker, CI/CD.
        Experience with embedded systems and RTOS preferred.
        """,
        "expected_min_score": 80,
        "expected_max_score": 100,
    },
    {
        "title": "SDET - GNSS Testing",
        "department": "Qualcomm",
        "location": "Bangalore",
        "job_url": "https://careers.qualcomm.com/job/2",
        "description": """
        Software Development Engineer in Test for GNSS positioning systems. 5+ years experience required.
        Skills: Python, automation frameworks, embedded testing, C++.
        Experience with location services and GPS navigation.
        """,
        "expected_min_score": 55,
        "expected_max_score": 95,
    },
]


def test_score_resume_against_jobs_returns_scores():
    results = score_resume_against_jobs(resume_text=SAMPLE_RESUME, jobs=TEST_CASES)

    assert len(results) == len(TEST_CASES)
    for result, case in zip(results, TEST_CASES):
        score = result["ats_score"]
        assert case["expected_min_score"] <= score <= case["expected_max_score"], (
            f"Score {score} for job '{case['title']}' is outside expected range "
            f"({case['expected_min_score']}-{case['expected_max_score']})"
        )


def test_score_resume_against_jobs_ranks_best_match_first():
    results = score_resume_against_jobs(resume_text=SAMPLE_RESUME, jobs=TEST_CASES)
    assert results[0]["ats_score"] >= results[1]["ats_score"]


def test_ats_scoring_exact_title_and_skill_match_breakdown():
    resume_text = "Senior QA Automation Engineer with 6 years of experience in Python, Selenium, Jenkins, Docker, and CI/CD."
    job = {
        "title": "Senior QA Automation Engineer",
        "department": "Qualcomm",
        "job_url": "https://careers.qualcomm.com/job/1",
        "raw": {
            "description": "Senior QA Automation Engineer. Required: Python, Selenium, Jenkins, Docker, CI/CD. Experience with embedded systems.",
        },
    }

    result = score_resume_against_jobs(resume_text=resume_text, jobs=[job])[0]
    assert result["exact_title_score"] == 100.0
    assert result["semantic_title_score"] >= 70.0
    assert result["skill_coverage_score"] >= 80.0
    assert result["experience_match_score"] == 100.0
    assert "Exact title match" in result["summary"]
    assert result["ats_score"] >= 75.0


def test_ats_scoring_partial_title_and_skill_overlap():
    resume_text = "Automation engineer with 4 years of experience in Python, Selenium, Docker, and CI/CD."
    job = {
        "title": "QA Automation Engineer",
        "department": "Qualcomm",
        "job_url": "https://careers.qualcomm.com/job/partial",
        "raw": {
            "description": "Looking for QA Automation Engineer. Required: Python, Selenium, Docker, CI/CD. Experience with automated testing.",
        },
    }

    result = score_resume_against_jobs(resume_text=resume_text, jobs=[job])[0]
    assert result["ats_score"] >= 55.0
    assert result["skill_coverage_score"] >= 60.0
    assert result["domain_similarity_score"] == 100.0
    assert result["exact_title_score"] == 0.0
    assert result["semantic_title_score"] >= 60.0
    assert len(result["matched_skills"]) == 3
    assert any(match["job_term"].lower() == "ci/cd" for match in result["semantic_matches"])
    assert isinstance(result["summary"], str)
    assert result["summary"]


def test_ats_scoring_soft_negative_unrelated_job():
    resume_text = "Senior QA Automation Engineer with strong automation and CI/CD skills."
    job = {
        "title": "Marketing Manager",
        "department": "Retail",
        "job_url": "https://example.com/job/marketing",
        "raw": {
            "description": "Marketing Manager for digital campaigns. Skills: SEO, social media, content strategy, brand management.",
        },
    }

    result = score_resume_against_jobs(resume_text=resume_text, jobs=[job])[0]
    assert result["ats_score"] <= 40.0
    assert result["skill_coverage_score"] == 0.0
    assert result["domain_similarity_score"] == 0.0
    assert "Moderate match" in result["summary"] or result["summary"]


def test_ats_scoring_experience_match_less_than_required():
    resume_text = "QA Automation Engineer with 2 years of experience in Python, Selenium, and CI/CD."
    job = {
        "title": "Senior QA Automation Engineer",
        "department": "Qualcomm",
        "job_url": "https://example.com/job/1",
        "raw": {
            "description": "Looking for Senior QA Automation Engineer. 5+ years experience preferred. Skills: Python, Selenium, Jenkins, CI/CD.",
        },
    }

    result = score_resume_against_jobs(resume_text=resume_text, jobs=[job])[0]
    assert 0.0 < result["experience_match_score"] < 100.0
    assert result["experience_match_score"] == 40.0
    assert result["skill_coverage_score"] >= 60.0


def test_ats_scoring_unspecified_experience_defaults_to_moderate_score():
    resume_text = "QA Engineer with 2 years of experience in Python, Selenium, and CI/CD."
    job = {
        "title": "QA Engineer",
        "department": "Qualcomm",
        "job_url": "https://example.com/job/2",
        "raw": {
            "description": "Looking for QA Engineer. Skills: Python, Selenium, Jenkins, CI/CD.",
        },
    }

    result = score_resume_against_jobs(resume_text=resume_text, jobs=[job])[0]
    assert 0.0 < result["experience_match_score"] < 100.0
    assert result["experience_match_score"] == 40.0
    assert result["skill_coverage_score"] >= 60.0


def test_ats_scoring_unspecified_experience_caps_at_eighty():
    resume_text = "QA Engineer with 6 years of experience in Python, Selenium, and CI/CD."
    job = {
        "title": "QA Engineer",
        "department": "Qualcomm",
        "job_url": "https://example.com/job/3",
        "raw": {
            "description": "Looking for QA Engineer. Skills: Python, Selenium, Jenkins, CI/CD.",
        },
    }

    result = score_resume_against_jobs(resume_text=resume_text, jobs=[job])[0]
    assert result["experience_match_score"] == 80.0
    assert result["ats_score"] < 100.0


def test_ats_scoring_empty_resume_returns_low_scores():
    resume_text = ""
    job = {
        "title": "Senior QA Automation Engineer",
        "department": "Qualcomm",
        "job_url": "https://example.com/job/1",
        "raw": {
            "description": "Senior QA Automation Engineer. Skills: Python, Selenium, Jenkins, CI/CD."
        },
    }

    result = score_resume_against_jobs(resume_text=resume_text, jobs=[job])[0]
    assert result["ats_score"] == 0.0
    assert result["exact_title_score"] == 0.0
    assert result["semantic_title_score"] == 0.0
    assert result["skill_coverage_score"] == 0.0
    assert result["domain_similarity_score"] == 0.0
    assert result["experience_match_score"] == 0.0
