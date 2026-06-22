# Phase 1 TODO (ATS match all jobs without JD textbox)

- [ ] Implement `get_all_jobs()` in `backend/storage_sqlite.py` to return persisted jobs from DB.
- [ ] Implement `score_resume_against_jobs()` in `backend/ats_scoring.py`:
  - Use existing keyword coverage logic as fallback.
  - For each job, produce: job_title/title, company/department, location, apply_link/job_url, ats_score, skill_match, experience_match, summary.
  - Sort results by ats_score desc.
- [ ] Verify end-to-end flow:
  - Fetch jobs -> upload resume only -> POST /ats/match_resume -> table renders.
  - Filter uses ats_score >= minMatch (client safety) and server >= 60.
- [ ] Run `python3 -m py_compile` for backend modules.

