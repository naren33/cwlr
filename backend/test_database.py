import os
import sqlite3
from backend.storage_sqlite import get_connection, add_resume, get_all_resumes, delete_resume, DEFAULT_DB_PATH


def test_add_and_get_resume(tmp_path):
    db_path = str(tmp_path / "test_jobs.sqlite3")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.close()

    saved = add_resume(resume_name="Test Resume", resume_text="Hello world", db_path=db_path)
    assert saved["resume_name"] == "Test Resume"
    assert "resume_id" in saved

    resumes = get_all_resumes(db_path=db_path)
    assert any(r["resume_name"] == "Test Resume" for r in resumes)

    success = delete_resume(resume_id=saved["resume_id"], db_path=db_path)
    assert success

    resumes_after = get_all_resumes(db_path=db_path)
    assert all(r["resume_name"] != "Test Resume" for r in resumes_after)
