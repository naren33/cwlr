from __future__ import annotations

import datetime
import hashlib
import json
import os
import time
from typing import Any, Dict, List, Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.acquisition import fetch_qualcomm_jobs
from backend.ai_insights import generate_ai_insights
from backend.ats_scoring import score_resume_against_jobs, build_ats_report
from backend.resume_extract import extract_text_from_resume_upload
from backend.semantic_matching import CandidateProfile, extract_full_candidate_profile
from backend.storage_sqlite import (
    add_or_update_candidate,
    add_resume,
    clear_all_jobs,
    create_batch,
    delete_resume,
    get_all_jobs,
    get_all_resumes,
    get_cached_matches,
    get_resume_text_by_id,
    get_scheduler_candidates,
    insert_matches,
    insert_qualcomm_jobs,
    update_resume_name,
)

app = FastAPI(title="Qualcomm Job Matcher")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

background_tasks_state: Dict[str, Dict[str, Any]] = {}

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend")
if os.path.isdir(FRONTEND_DIR):
    app.mount("/frontend", StaticFiles(directory=FRONTEND_DIR), name="frontend")


def _parse_client_geo(client_geo: Optional[str]) -> tuple[Optional[float], Optional[float]]:
    if not client_geo:
        return None, None

    try:
        parts = str(client_geo).split(",")
        if len(parts) != 2:
            return None, None
        return float(parts[0].strip()), float(parts[1].strip())
    except (ValueError, TypeError):
        return None, None


def _normalize_query(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _parse_comma_separated_values(value: Optional[str]) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        values = [item.strip() for item in value.split(",")]
    elif isinstance(value, list):
        values = [str(item).strip() for item in value]
    else:
        values = [str(value).strip()]
    return [item for item in values if item]


def _select_jobs(
    all_jobs: List[Dict[str, Any]],
    job_ids: Optional[List[str]] = None,
    job_urls: Optional[List[str]] = None,
    job_titles: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    job_ids = job_ids or []
    job_urls = job_urls or []
    job_titles = job_titles or []
    if not (job_ids or job_urls or job_titles):
        return all_jobs

    selected: List[Dict[str, Any]] = []
    seen: set[str] = set()

    def _match(identifier: str, job: Dict[str, Any]) -> bool:
        return any(
            str(job.get(key, "")) == identifier
            for key in ("qualcomm_job_id", "ats_job_id", "job_url", "title", "department")
        )

    for job in all_jobs:
        for identifier in job_ids + job_urls + job_titles:
            if _match(identifier, job):
                key = str(job.get("qualcomm_job_id") or job.get("ats_job_id") or job.get("job_url") or job.get("title") or identifier)
                if key not in seen:
                    selected.append(job)
                    seen.add(key)
                break

    return selected


async def _build_bulk_match_payload(
    resume_id: Optional[int],
    resume_ids: Optional[str],
    resume_file_ids: Optional[str],
    resume_files: Optional[List[UploadFile]],
    job_id: Optional[str],
    job_ids: Optional[str],
    job_url: Optional[str],
    job_urls: Optional[str],
    job_title: Optional[str],
    job_titles: Optional[str],
    manual_job_description: Optional[str],
) -> Dict[str, Any]:
    resume_texts: List[Dict[str, str]] = []
    if resume_files:
        for file in resume_files:
            file_bytes = await file.read()
            resume_texts.append(
                {
                    "source": file.filename,
                    "text": extract_text_from_resume_upload(
                        filename=file.filename,
                        content_type=file.content_type,
                        file_bytes=file_bytes,
                    ),
                }
            )

    if resume_file_ids:
        for rid in _parse_comma_separated_values(resume_file_ids):
            try:
                resume_id_value = int(rid)
            except ValueError:
                continue
            resume_text = get_resume_text_by_id(resume_id_value)
            if resume_text:
                resume_texts.append({"source": f"resume_id:{resume_id_value}", "text": resume_text})

    if resume_ids or resume_id is not None:
        resume_ids_list = _parse_comma_separated_values(resume_ids or str(resume_id))
        for rid in resume_ids_list:
            try:
                resume_id_value = int(rid)
            except ValueError:
                continue
            resume_text = get_resume_text_by_id(resume_id_value)
            if resume_text:
                resume_texts.append({"source": f"resume_id:{resume_id_value}", "text": resume_text})

    if not resume_texts:
        raise HTTPException(status_code=400, detail="No resumes provided for bulk scoring.")

    selected_job_ids = _parse_comma_separated_values(job_ids or job_id)
    selected_job_urls = _parse_comma_separated_values(job_urls or job_url)
    selected_job_titles = _parse_comma_separated_values(job_titles or job_title)

    jobs: List[Dict[str, Any]] = []
    if manual_job_description:
        jobs = [{
            "title": job_title or job_id or job_url or "Manual Job Description",
            "department": "Manual",
            "location": "",
            "job_url": job_url or "",
            "raw": {"description": manual_job_description},
        }]
    else:
        all_jobs = get_all_jobs()
        if not all_jobs:
            raise HTTPException(status_code=400, detail="No jobs found. Please fetch jobs first or provide a manual job description.")

        jobs = _select_jobs(
            all_jobs,
            job_ids=selected_job_ids,
            job_urls=selected_job_urls,
            job_titles=selected_job_titles,
        )

        if (selected_job_ids or selected_job_urls or selected_job_titles) and not jobs:
            raise HTTPException(status_code=404, detail="No jobs found for the provided identifier(s).")

        if not jobs:
            jobs = all_jobs

    reports: List[Dict[str, Any]] = []
    summary: List[Dict[str, Any]] = []
    for resume in resume_texts:
        if not resume["text"]:
            continue
        score_results = score_resume_against_jobs(resume_text=resume["text"], jobs=jobs)
        detailed = [build_ats_report(result, job) for job, result in zip(jobs, score_results)]

        reports.append({
            "resume_source": resume["source"],
            "scores": score_results,
            "reports": detailed,
        })

        if score_results:
            top = score_results[0]
            summary.append(
                {
                    "resume_source": resume["source"],
                    "top_job_title": top.get("job_title"),
                    "top_ats_score": top.get("ats_score"),
                    "top_job_url": top.get("apply_link") or top.get("job_url"),
                }
            )

    return {
        "total_resumes": len(reports),
        "total_jobs": len(jobs),
        "results": reports,
        "summary": summary,
    }


def _format_csv_value(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("\n", " ").replace("\r", " ").replace(",", ";")


def _build_csv_from_bulk_output(bulk_output: Dict[str, Any]) -> str:
    headers = [
        "resume_source",
        "job_title",
        "ats_score",
        "skill_match",
        "experience_match",
        "summary",
        "why_matched",
        "why_not_perfect",
        "improvement_suggestions",
    ]

    rows: List[List[str]] = []
    for report in bulk_output.get("results", []):
        for detail in report.get("reports", []):
            rows.append([
                _format_csv_value(report.get("resume_source")),
                _format_csv_value(detail.get("job_title")),
                _format_csv_value(detail.get("ats_score")),
                _format_csv_value(detail.get("skill_coverage_score")),
                _format_csv_value(detail.get("experience_match_score")),
                _format_csv_value(detail.get("matched_job")),
                _format_csv_value(" | ".join(detail.get("why_matched", []))),
                _format_csv_value(" | ".join(detail.get("why_not_perfect", []))),
                _format_csv_value(" | ".join(detail.get("improvement_suggestions", []))),
            ])

    output_lines = [",".join(headers)]
    for row in rows:
        output_lines.append(",".join(row))
    return "\n".join(output_lines)


@app.get("/ats/candidates")
def ats_candidates(
    ats_cutoff: float = Query(40.0, ge=0, le=100),
    limit: int = Query(100, ge=1),
) -> Dict[str, Any]:
    candidates = get_scheduler_candidates(ats_cutoff=ats_cutoff, limit=limit)
    return {
        "candidates": candidates,
        "ats_cutoff": ats_cutoff,
        "returned": len(candidates),
    }


@app.post("/ats/bulk_export")
async def bulk_export(
    resume_id: Optional[int] = Form(None),
    resume_ids: Optional[str] = Form(None),
    resume_file_ids: Optional[str] = Form(None),
    resume_files: Optional[List[UploadFile]] = File(None),
    job_id: Optional[str] = Form(None),
    job_ids: Optional[str] = Form(None),
    job_url: Optional[str] = Form(None),
    job_urls: Optional[str] = Form(None),
    job_title: Optional[str] = Form(None),
    job_titles: Optional[str] = Form(None),
    manual_job_description: Optional[str] = Form(None),
    format: Optional[str] = Query("json"),
) -> Response:
    bulk_output = await _build_bulk_match_payload(
        resume_id=resume_id,
        resume_ids=resume_ids,
        resume_file_ids=resume_file_ids,
        resume_files=resume_files,
        job_id=job_id,
        job_ids=job_ids,
        job_url=job_url,
        job_urls=job_urls,
        job_title=job_title,
        job_titles=job_titles,
        manual_job_description=manual_job_description,
    )

    if format and format.lower() == "csv":
        csv_text = _build_csv_from_bulk_output(bulk_output)
        return Response(content=csv_text, media_type="text/csv")

    return JSONResponse(content=bulk_output)


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": "qualcomm-job-fetcher",
        "timestamp": int(time.time()),
    }


@app.get("/batch_status")
def batch_status(id: str = Query(...)) -> Dict[str, Any]:
    task = background_tasks_state.get(id)
    if not task:
        raise HTTPException(status_code=404, detail="Batch not found")

    elapsed = round(time.time() - task["start_time"], 2)
    return {
        "batch_id": id,
        "status": task["status"],
        "error": task.get("error"),
        "total_results": task.get("total_results", 0),
        "response_time_seconds": task.get("elapsed", elapsed),
    }


@app.get("/jobs")
def jobs() -> Dict[str, Any]:
    return {"jobs": get_all_jobs(), "total_jobs": len(get_all_jobs())}


@app.get("/scheduler")
def scheduler(
    ats_cutoff: float = Query(70.0, ge=0, le=100),
    limit: int = Query(100, ge=1),
) -> Dict[str, Any]:
    candidates = get_scheduler_candidates(ats_cutoff=ats_cutoff, limit=limit)
    by_candidate: Dict[int, Dict[str, Any]] = {}
    for row in candidates:
        cid = row["candidate_id"]
        if cid not in by_candidate:
            profile = row.get("profile_json")
            try:
                profile_obj = json.loads(profile) if isinstance(profile, str) else (profile or {})
            except Exception:
                profile_obj = {}
            by_candidate[cid] = {
                "candidate_id": cid,
                "profile_json": json.dumps(profile_obj, ensure_ascii=False),
                "matched_jobs": [],
            }

        by_candidate[cid]["matched_jobs"].append(
            {
                "ats_score": row.get("ats_score"),
                "job_title": row.get("job_title"),
                "job_url": row.get("job_url"),
                "qualcomm_job_id": row.get("qualcomm_job_id"),
            }
        )

    candidates_out = []
    for cand in by_candidate.values():
        jobs_sorted = sorted(
            cand["matched_jobs"], key=lambda j: float(j.get("ats_score") or 0), reverse=True
        )
        top = jobs_sorted[0] if jobs_sorted else {}
        candidates_out.append(
            {
                "candidate_id": cand["candidate_id"],
                "profile_json": cand["profile_json"],
                "ats_score": top.get("ats_score") or 0,
                "job_title": top.get("job_title"),
                "job_url": top.get("job_url"),
                "matched_jobs": jobs_sorted,
            }
        )

    candidates_out.sort(key=lambda c: float(c.get("ats_score") or 0), reverse=True)
    return {"candidates": candidates_out, "ats_cutoff": ats_cutoff, "returned": len(candidates_out)}


@app.get("/qualcomm")
def qualcomm(
    background_tasks: BackgroundTasks,
    query: Optional[str] = Query(None),
    locale: Optional[str] = Query(None),
    location: Optional[str] = Query(None),
    client_geo: Optional[str] = Query(None),
    pid: Optional[str] = Query(None),
    sort_by: Optional[str] = Query(None),
    sort_mode: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    days_filter: Optional[int] = Query(None),
    start: int = Query(0),
    max_results: Optional[int] = Query(None),
    allow_html_fallback: bool = Query(False),
    clear_data: bool = Query(True),
) -> Dict[str, Any]:
    query = _normalize_query(query)
    locale = _normalize_query(locale)
    location = _normalize_query(location)
    client_lat, client_lon = _parse_client_geo(client_geo)

    if clear_data:
        clear_all_jobs()

    def _run_fetch_in_background(batch_id: str) -> None:
        task_start = time.time()
        try:
            result = fetch_qualcomm_jobs(
                query=query,
                locale=locale,
                location=location,
                client_lat=client_lat,
                client_lon=client_lon,
                start=start,
                pid=pid,
                sort_by=sort_by,
                filters={"sort_mode": sort_mode} if sort_mode else None,
                start_date=start_date,
                end_date=end_date,
                max_results=max_results,
                allow_html_fallback=allow_html_fallback,
            )
            if isinstance(result, dict) and result.get("results"):
                insert_qualcomm_jobs(batch_id=batch_id, jobs=result.get("results") or [])

            elapsed = round(time.time() - task_start, 2)
            background_tasks_state[batch_id].update(
                {
                    "status": "completed",
                    "total_results": result.get("total_results", 0),
                    "elapsed": elapsed,
                }
            )
        except Exception as exc:
            background_tasks_state[batch_id].update(
                {
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "elapsed": round(time.time() - task_start, 2),
                }
            )

    request_params = {
        "query": query,
        "locale": locale,
        "location": location,
        "client_geo": client_geo,
        "client_lat": client_lat,
        "client_lon": client_lon,
        "pid": pid,
        "sort_by": sort_by,
        "sort_mode": sort_mode,
        "start_date": start_date,
        "end_date": end_date,
        "days_filter": days_filter,
        "start": start,
        "max_results": max_results,
        "allow_html_fallback": allow_html_fallback,
    }

    batch_id = create_batch(
        request_params=request_params,
        query=query,
        locale=locale,
        location=location,
        client_lat=client_lat,
        client_lon=client_lon,
        start_date=start_date,
        end_date=end_date,
        days_filter=days_filter,
        sort_by=sort_by,
        sort_mode=sort_mode,
        start=start,
        max_results=max_results,
        allow_html_fallback=allow_html_fallback,
        response_time_seconds=None,
    )

    background_tasks_state[batch_id] = {"status": "running", "start_time": time.time()}
    background_tasks.add_task(_run_fetch_in_background, batch_id)

    return {
        "message": "Job fetch started in the background.",
        "status": "running",
        "batch_id": batch_id,
        "status_endpoint": f"/batch_status?id={batch_id}",
    }


@app.get("/resumes")
def resumes() -> Dict[str, Any]:
    return {"resumes": get_all_resumes()}


@app.post("/resumes", status_code=201)
async def upload_resume(
    resume_name: str = Form("Untitled Resume"),
    resume_file: UploadFile = File(...),
) -> Dict[str, Any]:
    file_bytes = await resume_file.read()
    resume_text = extract_text_from_resume_upload(
        filename=resume_file.filename,
        content_type=resume_file.content_type,
        file_bytes=file_bytes,
    )
    saved_resume = add_resume(resume_name=resume_name, resume_text=resume_text)
    return {"message": "Resume saved successfully", "resume": saved_resume}


@app.post("/ats/match_resume")
async def match_resume(
    resume_file: Optional[UploadFile] = File(None),
    resume_id: Optional[int] = Form(None),
) -> Dict[str, Any]:
    resume_text = None
    if resume_file is not None:
        file_bytes = await resume_file.read()
        resume_text = extract_text_from_resume_upload(
            filename=resume_file.filename,
            content_type=resume_file.content_type,
            file_bytes=file_bytes,
        )
    elif resume_id is not None:
        resume_text = get_resume_text_by_id(resume_id)
        if not resume_text:
            raise HTTPException(status_code=400, detail=f"No resume found for ID: {resume_id}")
    else:
        raise HTTPException(status_code=400, detail="Missing resume_file or resume_id")

    resume_hash = hashlib.sha256(resume_text.encode("utf-8")).hexdigest()
    profile = extract_full_candidate_profile(resume_text)
    candidate_id = add_or_update_candidate(resume_hash=resume_hash, profile=profile.__dict__ if hasattr(profile, '__dict__') else profile)

    jobs = get_all_jobs()
    if not jobs:
        raise HTTPException(status_code=400, detail="No jobs found. Please fetch jobs first before running ATS matching.")

    job_ids_to_score = [j["qualcomm_job_id"] for j in jobs if j.get("qualcomm_job_id")]
    cached_matches = get_cached_matches(resume_hash=resume_hash, job_ids=job_ids_to_score)
    jobs_to_process = [job for job in jobs if job.get("qualcomm_job_id") not in cached_matches]

    newly_scored_matches: List[Dict[str, Any]] = []
    if jobs_to_process:
        newly_scored_matches = score_resume_against_jobs(resume_text=resume_text, jobs=jobs_to_process)
        insert_matches(resume_hash=resume_hash, matches=newly_scored_matches, candidate_id=candidate_id)

    all_matches = list(cached_matches.values()) + newly_scored_matches
    filtered = [m for m in all_matches if float(m.get("ats_score", 0)) >= 40.0]
    filtered.sort(key=lambda x: float(x.get("hybrid_ats_score", x.get("ats_score", 0)) or 0), reverse=True)

    return {
        "matches": filtered,
        "total_jobs": len(jobs),
        "filtered_matches": len(filtered),
        "detected_resume_text_chars": len(resume_text),
    }


class BulkScoreRequest(BaseModel):
    resume_ids: Optional[List[int]] = None
    job_id: Optional[str] = None
    job_url: Optional[str] = None
    manual_job_description: Optional[str] = None
    resume_file_ids: Optional[List[int]] = None
    resume_files: Optional[List[UploadFile]] = None


@app.post("/ats/bulk_match")
async def bulk_match(
    resume_id: Optional[int] = Form(None),
    resume_ids: Optional[str] = Form(None),
    resume_file_ids: Optional[str] = Form(None),
    resume_files: Optional[List[UploadFile]] = File(None),
    job_id: Optional[str] = Form(None),
    job_ids: Optional[str] = Form(None),
    job_url: Optional[str] = Form(None),
    job_urls: Optional[str] = Form(None),
    job_title: Optional[str] = Form(None),
    job_titles: Optional[str] = Form(None),
    manual_job_description: Optional[str] = Form(None),
) -> Dict[str, Any]:
    return await _build_bulk_match_payload(
        resume_id=resume_id,
        resume_ids=resume_ids,
        resume_file_ids=resume_file_ids,
        resume_files=resume_files,
        job_id=job_id,
        job_ids=job_ids,
        job_url=job_url,
        job_urls=job_urls,
        job_title=job_title,
        job_titles=job_titles,
        manual_job_description=manual_job_description,
    )


@app.post("/ats/improvement_summary")
async def improvement_summary(
    resume_file: Optional[UploadFile] = File(None),
    resume_id: Optional[int] = Form(None),
    job_id: Optional[str] = Form(None),
    job_url: Optional[str] = Form(None),
    manual_job_description: Optional[str] = Form(None),
) -> Dict[str, Any]:
    resume_text = None
    if resume_file is not None:
        file_bytes = await resume_file.read()
        resume_text = extract_text_from_resume_upload(
            filename=resume_file.filename,
            content_type=resume_file.content_type,
            file_bytes=file_bytes,
        )
    elif resume_id is not None:
        resume_text = get_resume_text_by_id(resume_id)
        if not resume_text:
            raise HTTPException(status_code=400, detail=f"No resume found for ID: {resume_id}")
    else:
        raise HTTPException(status_code=400, detail="Missing resume_file or resume_id")

    jobs: List[Dict[str, Any]] = []
    if manual_job_description:
        jobs = [{
            "title": job_id or job_url or "Manual Job Description",
            "department": "Manual",
            "location": "",
            "job_url": job_url or "",
            "raw": {"description": manual_job_description},
        }]
    else:
        all_jobs = get_all_jobs()
        if not all_jobs:
            raise HTTPException(status_code=400, detail="No jobs found. Please fetch jobs first or provide a manual job description.")
        selected = [j for j in all_jobs if str(j.get("qualcomm_job_id")) == str(job_id) or str(j.get("job_url")) == str(job_url) or str(j.get("title")) == str(job_id)]
        if not selected:
            raise HTTPException(status_code=404, detail="Job not found for the provided identifier.")
        jobs = selected

    score_results = score_resume_against_jobs(resume_text=resume_text, jobs=jobs)
    summaries = [build_ats_report(result, job) for job, result in zip(jobs, score_results)]

    return {
        "resume_source": resume_file.filename if resume_file is not None else f"resume_id:{resume_id}",
        "summaries": summaries,
        "total_jobs": len(jobs),
    }


@app.post("/ai_insights")
def ai_insights(payload: Dict[str, Any]) -> Dict[str, Any]:
    resume_text = payload.get("resume_text")
    job_id = payload.get("job_id")
    if not resume_text or not isinstance(resume_text, str):
        raise HTTPException(status_code=400, detail="Missing or invalid resume_text")
    if not job_id:
        raise HTTPException(status_code=400, detail="Missing job_id")

    jobs = get_all_jobs()
    if not jobs:
        raise HTTPException(status_code=400, detail="No jobs found. Please fetch jobs first before running AI insights.")

    job = next(
        (j for j in jobs if j.get("qualcomm_job_id") == job_id or j.get("ats_job_id") == job_id or j.get("job_url") == job_id or str(j.get("title")) == str(job_id)),
        None,
    )
    if not job:
        raise HTTPException(status_code=404, detail="Job not found for job_id")

    insights = generate_ai_insights(resume_text=resume_text, job=job)
    return {"insights": insights}


@app.delete("/resumes/{resume_id}")
def remove_resume(resume_id: int) -> Dict[str, Any]:
    success = delete_resume(resume_id=resume_id)
    if not success:
        raise HTTPException(status_code=404, detail="Resume not found.")
    return {"message": "Resume deleted successfully."}


@app.put("/resumes/{resume_id}")
def rename_resume(resume_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    new_name = payload.get("resume_name")
    if not new_name or not isinstance(new_name, str):
        raise HTTPException(status_code=400, detail="Missing or invalid 'resume_name' in request body.")
    success = update_resume_name(resume_id=resume_id, new_name=new_name)
    if not success:
        raise HTTPException(status_code=404, detail="Resume not found.")
    return {"message": "Resume renamed successfully."}


def run(port: int = 8000) -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError(
            "uvicorn is required to run the server. Install it with: pip install uvicorn"
        ) from exc

    uvicorn.run("backend.server:app", host="0.0.0.0", port=port, log_level="info")


if __name__ == "__main__":
    import sys

    port = 8000
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass
    run(port)
