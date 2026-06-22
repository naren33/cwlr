# TODO - Phase 1 ATS Upload Only + AI Insights (Rule-based)

## Frontend
- [ ] Remove JD textbox and resume textbox paste UI (if still present)
- [ ] Add/ensure `#aiInsightsBtn` exists and is disabled until ATS results are ready
- [ ] Ensure Score & Filter triggers only `POST /ats/match_resume` using multipart `resume_file`

## Backend
- [ ] Ensure `POST /ats/match_resume` filters `ats_score >= 60` and returns `matches` in new format
- [ ] Add `POST /ai_insights` endpoint (JSON input: `{resume_text, job_id}`) with rule-based fallback

## Storage
- [ ] Add helper to fetch a single job by id for `ai_insights`

## ATS scoring
- [ ] Ensure `backend/ats_scoring.py` Phase 1 scorer outputs components + summary consistent with new table

## New file
- [ ] Create `backend/ai_insights.py` implementing rule-based insights fallback

## Testing
- [ ] Restart server
- [ ] `GET /health`
- [ ] `GET /qualcomm`
- [ ] `POST /ats/match_resume` with multipart resume
- [ ] `POST /ai_insights` with JSON payload


