#!/usr/bin/env python3
"""
Accuracy Validation Script for ATS Scoring System

Tests the scoring algorithm with known good/bad matches to estimate accuracy.
"""

import sys
import os
from dataclasses import dataclass
from typing import Dict, Any, List, Tuple

sys.path.insert(0, os.path.dirname(__file__))

from ats_scoring import score_resume_against_jobs


@dataclass
class MatchTestCase:
    job: Dict[str, Any]
    expected_match: str
    expected_score_range: Tuple[int, int]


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
    # Perfect Match - Same role, same domain, overlapping skills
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
        "expected_match": "high",
        "expected_score_range": (85, 100)
    },

    # Good Match - Similar role (SDET alias), related domain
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
        "expected_match": "high",
        "expected_score_range": (70, 90)
    },

    # Moderate Match - Related role but different domain focus
    {
        "title": "QA Engineer - Mobile Apps",
        "department": "Tech Startup",
        "location": "Mumbai",
        "job_url": "https://example.com/job/3",
        "description": """
        QA Engineer for mobile application testing. 3+ years experience required.
        Skills: Java, Appium, Selenium, manual testing.
        Experience with Android and iOS testing.
        """,
        "expected_match": "moderate",
        "expected_score_range": (45, 65)
    },

    # Low Match - Different role entirely
    {
        "title": "Data Scientist",
        "department": "AI Company",
        "location": "Delhi",
        "job_url": "https://example.com/job/4",
        "description": """
        Data Scientist for ML model development. 3+ years experience required.
        Skills: Python, TensorFlow, PyTorch, NLP, deep learning.
        Experience with data pipelines and statistical analysis.
        """,
        "expected_match": "low",
        "expected_score_range": (15, 40)
    },

    # Very Low Match - Completely unrelated
    {
        "title": "Marketing Manager",
        "department": "Retail",
        "location": "Chennai",
        "job_url": "https://example.com/job/5",
        "description": """
        Marketing Manager for digital campaigns. 5+ years experience required.
        Skills: SEO, social media marketing, content strategy.
        Experience with brand management and customer engagement.
        """,
        "expected_match": "very_low",
        "expected_score_range": (0, 25)
    },

    # Theoretically Perfect Match - To demonstrate 100% is possible
    {
        "title": "Senior QA Automation Engineer",
        "department": "Qualcomm",
        "location": "Hyderabad",
        "job_url": "https://careers.qualcomm.com/job/6",
        "description": """
        Senior QA Automation Engineer with 6+ years experience.
        Skills: Python, Java, C++, JavaScript, Selenium, PyTest, Appium, 
        REST Assured, JUnit, Jenkins, Docker, Kubernetes, Git, JIRA.
        Domains: GNSS, GPS, Embedded Systems, IoT, Mobile Testing.
        CI/CD: Continuous Integration, Continuous Deployment.
        """,
        "expected_match": "high",
        "expected_score_range": (100, 100)
    },

    # Test for Soft Skills
    {
        "title": "QA Automation Lead",
        "department": "Innovate Inc.",
        "location": "Remote",
        "job_url": "https://example.com/job/7",
        "description": """
        We are looking for a QA Automation Lead to guide our testing team.
        You will be responsible for mentoring junior engineers, collaborating with
        cross-functional teams, and are expected to solve complex automation challenges.
        Must have experience with Python and CI/CD.
        """,
        "expected_match": "moderate",
        "expected_score_range": (60, 75)
    },
]


def get_match_level(score: float) -> str:
    """Converts a numerical score into a qualitative match level."""
    if score >= 80:
        return "high"
    if score >= 60:
        return "moderate"
    if score >= 40:
        return "low"
    return "very_low"


def run_scoring(resume_text: str, test_cases: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Runs the ATS scoring for all test cases."""
    print(f"Testing with {len(test_cases)} job matches\n")
    print("-" * 70)
    return score_resume_against_jobs(resume_text=resume_text, jobs=test_cases)


def evaluate_test_case(result: Dict[str, Any], test_case: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluates a single test case result against its expectations."""
    expected_match = test_case["expected_match"]
    expected_range = test_case["expected_score_range"]
    actual_score = result.get("ats_score", 0)
    actual_match = get_match_level(actual_score)

    is_correct = actual_match == expected_match

    return {
        "test_case": test_case,
        "result": result,
        "actual_score": actual_score,
        "actual_match": actual_match,
        "is_correct": is_correct,
    }


def print_test_result(evaluation: Dict[str, Any], index: int):
    """Prints the formatted result for a single test case."""
    test_case = evaluation["test_case"]
    result = evaluation["result"]
    status = "✓ CORRECT" if evaluation["is_correct"] else "✗ INCORRECT"

    print(f"\nTest {index}: {test_case['title']}")
    print(f"  Expected: {test_case['expected_match']} (score: {test_case['expected_score_range'][0]}-{test_case['expected_score_range'][1]})")
    print(f"  Actual:   {evaluation['actual_match']} (score: {evaluation['actual_score']:.1f})")
    print(f"  Status:   {status}")
    print(f"  Breakdown:")
    print(f"    - Exact Title Match: {result.get('exact_title_score', 0):.1f}%")
    print(f"    - Semantic Title Match: {result.get('semantic_title_score', 0):.1f}%")
    print(f"    - Skill Coverage: {result.get('skill_coverage_score', 0):.1f}%")
    print(f"    - Domain Similarity: {result.get('domain_similarity_score', 0):.1f}%")
    print(f"    - Matched Skills: {len(result.get('matched_skills', []))}")
    if result.get("soft_skill_score", 0) > 0:
        print(f"    - Soft Skill Score: {result.get('soft_skill_score', 0):.1f}%")
    print(f"    - Semantic Matches: {len(result.get('semantic_matches', []))}")
    print(f"    - Missing Skills: {len(result.get('missing_skills', []))}")


def print_summary(evaluations: List[Dict[str, Any]]):
    """Prints the final summary and analysis of the test run."""
    total_tests = len(evaluations)
    correct_predictions = sum(1 for e in evaluations if e["is_correct"])
    accuracy = (correct_predictions / total_tests) * 100 if total_tests > 0 else 0

    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Accuracy: {accuracy:.1f}% ({correct_predictions}/{total_tests} correct predictions)")
    print()

    print("ANALYSIS")
    print("-" * 70)
    if accuracy >= 80:
        print("✓ HIGH ACCURACY: The scoring system reliably distinguishes between\n  good and bad matches.")
    elif accuracy >= 60:
        print("○ MODERATE ACCURACY: The system works reasonably well but may need\n  tuning for edge cases.")
    else:
        print("✗ LOW ACCURACY: The scoring system needs significant improvement.")

    print("\nSTRENGTHS:")
    print("  - Multi-factor scoring (title, skills, domain)")
    print("  - Semantic matching for related terms")
    print("  - Domain classification for industry relevance")

    print("\nLIMITATIONS:")
    print("  - Keyword-based extraction may miss contextual skills")
    print("  - Semantic matching threshold (0.55) may be too strict")
    print("  - No experience level validation (years vs requirements)")
    print("  - No company culture/team fit assessment")
    print("  - Resume parsing relies on simple heuristics")


def run_unit_tests():
    """Runs simple unit tests for helper functions."""
    print("=" * 70)
    print("RUNNING UNIT TESTS")
    print("=" * 70)
    
    # Test cases for get_match_level
    test_cases = {
        95: "high",
        80: "high",
        79.9: "moderate",
        60: "moderate",
        59.9: "low",
        40: "low",
        39.9: "very_low",
        0: "very_low",
        -10: "very_low",
    }
    
    for score, expected in test_cases.items():
        assert get_match_level(score) == expected, f"Failed: get_match_level({score}) should be {expected}"
        
    print("✓ All unit tests passed for get_match_level.")
    print()


def main():
    """Main function to run the accuracy validation suite."""
    run_unit_tests()

    print("=" * 70)
    print("RUNNING ATS SCORING ACCURACY VALIDATION")
    print("=" * 70)

    # 1. Run scoring
    results = run_scoring(SAMPLE_RESUME, TEST_CASES)

    # 2. Evaluate results
    evaluations = [evaluate_test_case(res, TEST_CASES[i]) for i, res in enumerate(results)]

    # 3. Print results
    for i, evaluation in enumerate(evaluations, 1):
        print_test_result(evaluation, i)

    # 4. Print summary
    print_summary(evaluations)

    correct_predictions = sum(1 for e in evaluations if e["is_correct"])
    return (correct_predictions / len(evaluations)) * 100 if evaluations else 0


if __name__ == "__main__":
    try:
        accuracy = main()
        sys.exit(0 if accuracy >= 60 else 1)
    except Exception as e:
        print(f"Error during validation: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
