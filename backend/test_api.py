import io
from fastapi.testclient import TestClient
from unittest.mock import patch

import backend.server as server

client = TestClient(server.app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "qualcomm-job-fetcher"


def test_upload_and_list_resume(monkeypatch):
    saved_resume = {
        "resume_id": 123,
        "resume_name": "My Resume",
        "created_at": "2026-01-01T00:00:00Z",
    }

    def fake_add_resume(resume_name: str, resume_text: str):
        assert resume_name == "My Resume"
        assert "Python" in resume_text
        return saved_resume

    def fake_get_all_resumes():
        return [saved_resume]

    monkeypatch.setattr(server, "add_resume", fake_add_resume)
    monkeypatch.setattr(server, "get_all_resumes", fake_get_all_resumes)

    response = client.post(
        "/resumes",
        data={"resume_name": "My Resume"},
        files={"resume_file": ("resume.txt", b"Python resume content", "text/plain")},
    )
    assert response.status_code == 201
    assert response.json()["resume"]["resume_name"] == "My Resume"

    response = client.get("/resumes")
    assert response.status_code == 200
    assert response.json() == {"resumes": [saved_resume]}


def test_rename_and_delete_resume(monkeypatch):
    monkeypatch.setattr(server, "update_resume_name", lambda resume_id, new_name: True)
    monkeypatch.setattr(server, "delete_resume", lambda resume_id: True)

    response = client.put("/resumes/1", json={"resume_name": "New Name"})
    assert response.status_code == 200
    assert response.json()["message"] == "Resume renamed successfully."

    response = client.delete("/resumes/1")
    assert response.status_code == 200
    assert response.json()["message"] == "Resume deleted successfully."


def test_qualcomm_background_fetch(monkeypatch):
    def fake_fetch_qualcomm_jobs(*args, **kwargs):
        return {
            "results": [
                {
                    "id": "job-1",
                    "title": "Test Job",
                    "department": "Test Dept",
                    "job_url": "https://example.com/job-1",
                    "locations": [],
                    "standardized_locations": [],
                    "posted_ts": 0,
                    "posted_date": "2026-01-01T00:00:00Z",
                    "work_location_option": "Remote",
                    "raw": {"description": "Test"},
                }
            ],
            "total_results": 1,
        }

    monkeypatch.setattr(server, "fetch_qualcomm_jobs", fake_fetch_qualcomm_jobs)
    monkeypatch.setattr(server, "create_batch", lambda **kwargs: "batch-1")
    monkeypatch.setattr(server, "insert_qualcomm_jobs", lambda batch_id, jobs: None)

    response = client.get("/qualcomm?query=test&clear_data=false")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "running"
    assert body["batch_id"] == "batch-1"
    assert body["status_endpoint"] == "/batch_status?id=batch-1"
    assert server.background_tasks_state["batch-1"]["status"] in {"running", "completed", "failed"}


def test_ai_insights_endpoint(monkeypatch):
    fake_job = {
        "qualcomm_job_id": "job-1",
        "ats_job_id": "ats-1",
        "job_url": "https://example.com/job-1",
        "title": "Test Job",
    }

    monkeypatch.setattr(server, "get_all_jobs", lambda: [fake_job])
    monkeypatch.setattr(server, "generate_ai_insights", lambda resume_text, job: {"job_title": job["title"]})

    response = client.post(
        "/ai_insights",
        json={"resume_text": "My resume text",
              "job_id": "job-1"},
    )
    assert response.status_code == 200
    assert response.json()["insights"]["job_title"] == "Test Job"


def test_match_resume_with_uploaded_file(monkeypatch):
    monkeypatch.setattr(server, "extract_text_from_resume_upload", lambda filename, content_type, file_bytes: "resume text")
    monkeypatch.setattr(server, "extract_full_candidate_profile", lambda resume_text: {"resume_title": "Test"})
    monkeypatch.setattr(server, "add_or_update_candidate", lambda resume_hash, profile: 1)
    monkeypatch.setattr(server, "get_all_jobs", lambda: [{"qualcomm_job_id": "job-1", "ats_job_id": "ats-1", "title": "Test Job", "job_url": "https://example.com/job-1", "raw": {}}])
    monkeypatch.setattr(server, "get_cached_matches", lambda resume_hash, job_ids: {})
    monkeypatch.setattr(server, "score_resume_against_jobs", lambda resume_text, jobs: [{"qualcomm_job_id": "job-1", "ats_score": 50, "hybrid_ats_score": 50}])
    monkeypatch.setattr(server, "insert_matches", lambda resume_hash, matches, candidate_id: None)

    response = client.post(
        "/ats/match_resume",
        files={"resume_file": ("resume.txt", b"resume text", "text/plain")},
    )

    assert response.status_code == 200
    assert response.json()["filtered_matches"] == 1
    assert response.json()["matches"][0]["ats_score"] == 50


def test_bulk_match_and_export_endpoints(monkeypatch):
    monkeypatch.setattr(server, "extract_text_from_resume_upload", lambda filename, content_type, file_bytes: "bulk resume text")
    monkeypatch.setattr(server, "get_resume_text_by_id", lambda resume_id: "stored resume text")
    monkeypatch.setattr(server, "get_all_jobs", lambda: [
        {"qualcomm_job_id": "job-1", "ats_job_id": "ats-1", "title": "Test Job", "job_url": "https://example.com/job-1", "raw": {"description": "Test description."}},
    ])
    monkeypatch.setattr(server, "score_resume_against_jobs", lambda resume_text, jobs: [
        {"job_title": "Test Job", "ats_score": 60.0, "hybrid_ats_score": 60.0, "skill_coverage_score": 80.0, "experience_match_score": 85.0, "summary": "Good match.", "matched_job": "Good match.", "why_matched": ["Good match."], "why_not_perfect": ["Needs improvement."], "improvement_suggestions": ["Add more details."], "matched_skills": [], "semantic_matches": [], "missing_skills": []}
    ])

    response = client.post(
        "/ats/bulk_match",
        data={"resume_ids": "1", "job_ids": "job-1"},
    )
    assert response.status_code == 200
    assert response.json()["total_resumes"] == 1
    assert response.json()["summary"][0]["top_job_title"] == "Test Job"

    response = client.post(
        "/ats/bulk_export?format=csv",
        data={"resume_ids": "1", "job_ids": "job-1"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8" or response.headers["content-type"] == "text/csv"
    assert "resume_source" in response.text


def test_ats_candidates_endpoint(monkeypatch):
    monkeypatch.setattr(server, "get_scheduler_candidates", lambda ats_cutoff, limit: [
        {"candidate_id": 1, "profile_json": "{}", "ats_score": 90.0, "job_title": "Test Job", "job_url": "https://example.com/job-1", "qualcomm_job_id": "job-1"},
    ])

    response = client.get("/ats/candidates?ats_cutoff=40&limit=10")
    assert response.status_code == 200
    assert response.json()["returned"] == 1
    assert response.json()["candidates"][0]["ats_score"] == 90.0
