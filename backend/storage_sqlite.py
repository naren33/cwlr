from __future__ import annotations

import datetime
import json
import os
import sqlite3
import uuid
from typing import Any, Dict, Iterable, List, Optional

import hashlib


DEFAULT_DB_PATH = os.environ.get(
    "JOB_FETCHER_SQLITE_PATH",
    os.path.join(os.path.dirname(__file__), "job_fetcher.sqlite3"),
)


def _utcnow_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS batches (
            batch_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            request_params_json TEXT NOT NULL,
            query TEXT,
            locale TEXT,
            location TEXT,
            client_lat REAL,
            client_lon REAL,
            start_date TEXT,
            end_date TEXT,
            days_filter INTEGER,
            sort_by TEXT,
            sort_mode TEXT,
            start INTEGER,
            max_results INTEGER,
            allow_html_fallback INTEGER,
            response_time_seconds REAL
        );
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS qualcomm_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id TEXT NOT NULL,
            qualcomm_job_id TEXT,
            ats_job_id TEXT,
            title TEXT,
            department TEXT,
            job_url TEXT,
            locations_json TEXT,
            standardized_locations_json TEXT,
            posted_ts REAL,
            posted_date TEXT,
            work_location_option TEXT,
            raw_json TEXT,
            inserted_at TEXT NOT NULL,
            UNIQUE(batch_id, qualcomm_job_id, ats_job_id),
            FOREIGN KEY(batch_id) REFERENCES batches(batch_id) ON DELETE CASCADE
        );
        """
    )
    
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS resume_matches (
            match_id INTEGER PRIMARY KEY AUTOINCREMENT,
            resume_hash TEXT NOT NULL,
            qualcomm_job_id TEXT NOT NULL,
            ats_score REAL,
            score_details_json TEXT,
            matched_at TEXT NOT NULL,
            UNIQUE(resume_hash, qualcomm_job_id)
        );
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS resumes (
            resume_id INTEGER PRIMARY KEY AUTOINCREMENT,
            resume_name TEXT NOT NULL,
            resume_text TEXT NOT NULL,
            resume_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL
        );
        """
    )
    
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS candidates (
            candidate_id INTEGER PRIMARY KEY AUTOINCREMENT,
            resume_hash TEXT NOT NULL UNIQUE,
            profile_json TEXT,
            created_at TEXT NOT NULL
        );
        """
    )
    # Add a foreign key to resume_matches
    try:
        conn.execute("ALTER TABLE resume_matches ADD COLUMN candidate_id INTEGER REFERENCES candidates(candidate_id);")
    except sqlite3.OperationalError:
        pass # Column already exists





    conn.commit()


def create_batch(
    *,
    batch_id: Optional[str] = None,
    request_params: Dict[str, Any],
    query: Optional[str] = None,
    locale: Optional[str] = None,
    location: Optional[str] = None,
    client_lat: Optional[float] = None,
    client_lon: Optional[float] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    days_filter: Optional[int] = None,
    sort_by: Optional[str] = None,
    sort_mode: Optional[str] = None,
    start: int = 0,
    max_results: Optional[int] = None,
    allow_html_fallback: bool = False,
    response_time_seconds: Optional[float] = None,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH,
) -> str:
    bid = batch_id or str(uuid.uuid4())

    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)

        conn.execute(
            """
            INSERT INTO batches (
                batch_id,
                created_at,
                request_params_json,
                query,
                locale,
                location,
                client_lat,
                client_lon,
                start_date,
                end_date,
                days_filter,
                sort_by,
                sort_mode,
                start,
                max_results,
                allow_html_fallback,
                response_time_seconds
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                bid,
                _utcnow_iso(),
                json.dumps(request_params, ensure_ascii=False),
                query,
                locale,
                location,
                client_lat,
                client_lon,
                start_date,
                end_date,
                days_filter,
                sort_by,
                sort_mode,
                start,
                max_results,
                1 if allow_html_fallback else 0,
                response_time_seconds,
            ),
        )
        conn.commit()
        return bid
    finally:
        if owns_conn and conn is not None:
            conn.close()


def add_resume(
    *,
    resume_name: str,
    resume_text: str,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Saves a new resume version to the database."""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)
        resume_hash = hashlib.sha256(resume_text.encode('utf-8')).hexdigest()
        created_at = _utcnow_iso()

        cur = conn.cursor()
        cur.execute(
            "INSERT OR IGNORE INTO resumes (resume_name, resume_text, resume_hash, created_at) VALUES (?, ?, ?, ?)",
            (resume_name, resume_text, resume_hash, created_at)
        )
        conn.commit()

        # Fetch the record to return it
        cur.execute("SELECT resume_id, resume_name, created_at FROM resumes WHERE resume_hash = ?", (resume_hash,))
        row = cur.fetchone()
        return dict(row)
    finally:
        if owns_conn and conn is not None:
            conn.close()

def add_or_update_candidate(
    *,
    resume_hash: str,
    profile: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH
) -> int:
    """Saves or updates a candidate profile based on resume hash."""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)
        created_at = _utcnow_iso()
        profile_json = json.dumps(profile)

        cur = conn.cursor()
        # Check if candidate exists
        cur.execute("SELECT candidate_id FROM candidates WHERE resume_hash = ?", (resume_hash,))
        row = cur.fetchone()
        if row:
            candidate_id = row['candidate_id']
            cur.execute("UPDATE candidates SET profile_json = ? WHERE candidate_id = ?", (profile_json, candidate_id))
        else:
            cur.execute(
                "INSERT INTO candidates (resume_hash, profile_json, created_at) VALUES (?, ?, ?)",
                (resume_hash, profile_json, created_at)
            )
            candidate_id = cur.lastrowid
        conn.commit()
        return candidate_id
    finally:
        if owns_conn and conn is not None:
            conn.close()

def get_all_resumes(
    *,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH
) -> List[Dict[str, Any]]:
    """Retrieves all saved resume versions."""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)
        cur = conn.execute("SELECT resume_id, resume_name, created_at FROM resumes ORDER BY created_at DESC")
        return [dict(row) for row in cur.fetchall()]
    finally:
        if owns_conn and conn is not None:
            conn.close()


def get_resume_text_by_id(resume_id: int, db_path: str = DEFAULT_DB_PATH) -> Optional[str]:
    """Retrieves the text of a specific resume by its ID."""
    with get_connection(db_path) as conn:
        ensure_schema(conn)
        cur = conn.execute("SELECT resume_text FROM resumes WHERE resume_id = ?", (resume_id,))
        row = cur.fetchone()
        return row['resume_text'] if row else None


def update_resume_name(
    *,
    resume_id: int,
    new_name: str,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH
) -> bool:
    """Updates the name of a saved resume."""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)
        cur = conn.cursor()
        cur.execute(
            "UPDATE resumes SET resume_name = ? WHERE resume_id = ?",
            (new_name, resume_id)
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        if owns_conn and conn is not None:
            conn.close()

def delete_resume(
    *,
    resume_id: int,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH
) -> bool:
    """Deletes a resume and all its associated match scores."""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)
        cur = conn.cursor()

        # First, find the hash of the resume to be deleted
        cur.execute("SELECT resume_hash FROM resumes WHERE resume_id = ?", (resume_id,))
        row = cur.fetchone()
        if not row:
            return False # Resume not found

        resume_hash = row['resume_hash']

        # Delete the resume and its matches
        cur.execute("DELETE FROM resumes WHERE resume_id = ?", (resume_id,))
        deleted_resume_count = cur.rowcount
        cur.execute("DELETE FROM resume_matches WHERE resume_hash = ?", (resume_hash,))
        conn.commit()
        return deleted_resume_count > 0
    finally:
        if owns_conn and conn is not None:
            conn.close()


def clear_all_jobs(
    *,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH
) -> None:
    """Deletes all jobs and batches from the database."""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)
    
    try:
        ensure_schema(conn)
        conn.execute("DELETE FROM qualcomm_jobs;")
        conn.execute("DELETE FROM resume_matches;")
        conn.execute("DELETE FROM candidates;")
        conn.execute("DELETE FROM resumes;")
        conn.execute("DELETE FROM batches;")
        conn.commit()
    finally:
        if owns_conn and conn is not None:
            conn.close()


def get_cached_matches(
    *,
    resume_hash: str,
    job_ids: List[str],
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH
) -> Dict[str, Dict[str, Any]]:
    """Retrieves cached ATS scores for a given resume and list of job IDs."""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)
        placeholders = ",".join("?" for _ in job_ids)
        query = f"""
            SELECT qualcomm_job_id, score_details_json
            FROM resume_matches
            WHERE resume_hash = ? AND qualcomm_job_id IN ({placeholders})
        """
        params = [resume_hash] + job_ids
        
        cached_results = {}
        cur = conn.execute(query, params)
        for row in cur.fetchall():
            try:
                cached_results[row["qualcomm_job_id"]] = json.loads(row["score_details_json"])
            except (json.JSONDecodeError, TypeError):
                continue
        return cached_results
    finally:
        if owns_conn and conn is not None:
            conn.close()


def insert_matches(
    *,
    resume_hash: str,
    matches: List[Dict[str, Any]],
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH,
    candidate_id: Optional[int] = None,
) -> None:
    """Inserts or updates a batch of match results."""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)
        matched_at = _utcnow_iso()
        
        records_to_insert = []
        for match in matches:
            job_id = match.get("qualcomm_job_id")
            if not job_id:
                continue
            
            records_to_insert.append((
                resume_hash,
                job_id,
                match.get("ats_score"),
                json.dumps(match),
                matched_at,
                candidate_id
            ))

        conn.executemany(
            "INSERT OR REPLACE INTO resume_matches (resume_hash, qualcomm_job_id, ats_score, score_details_json, matched_at, candidate_id) VALUES (?, ?, ?, ?, ?, ?)",
            records_to_insert
        )
        conn.commit()
    finally:
        if owns_conn and conn is not None:
            conn.close()


def get_all_jobs(
    *,
    limit: Optional[int] = None,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """Return jobs for the most recent batch.

    Phase 1 requires resume-only matching against ALL fetched jobs.
    This uses the latest batch_id available in the DB.
    """

    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)

        # Latest batch by created_at.
        # If there are no batches yet (e.g., jobs inserted during local tests),
        # fall back to the latest batch_id found in qualcomm_jobs.
        row = conn.execute(
            """
            SELECT batch_id
            FROM batches
            ORDER BY created_at DESC
            LIMIT 1
            """
        ).fetchone()

        batch_id = None
        if row:
            batch_id = row["batch_id"]

        if not batch_id:
            row2 = conn.execute(
                """
                SELECT batch_id
                FROM qualcomm_jobs
                ORDER BY inserted_at DESC
                LIMIT 1
                """
            ).fetchone()
            if not row2:
                return []
            batch_id = row2["batch_id"]

        q = """
            SELECT
                qualcomm_job_id,
                ats_job_id,
                title,
                department,
                job_url,
                locations_json,
                standardized_locations_json,
                work_location_option,
                raw_json
            FROM qualcomm_jobs
            WHERE batch_id = ?
            ORDER BY inserted_at DESC

        """

        params: List[Any] = [batch_id]
        if limit is not None and isinstance(limit, int) and limit > 0:
            q += " LIMIT ?"
            params.append(limit)

        cur = conn.execute(q, params)
        out: List[Dict[str, Any]] = []
        for r in cur.fetchall():
            locations = []
            std_locations = []
            raw = None

            # sqlite3.Row doesn't support .get(); treat it like a dict-like row.
            if r["locations_json"]:
                try:
                    locations = json.loads(r["locations_json"]) or []
                except Exception:
                    locations = []

            if r["standardized_locations_json"]:
                try:
                    std_locations = json.loads(r["standardized_locations_json"]) or []
                except Exception:
                    std_locations = []

            if r["raw_json"]:
                try:
                    raw = (
                        json.loads(r["raw_json"]) if isinstance(r["raw_json"], str) else r["raw_json"]
                    )
                except Exception:
                    raw = None


            out.append(
                {
                    "qualcomm_job_id": r["qualcomm_job_id"],
                    "ats_job_id": r["ats_job_id"],

                    "title": r["title"],
                    "department": r["department"],
                    "job_url": r["job_url"],

                    "locations": locations,
                    "standardized_locations": std_locations,
                    "work_location_option": r["work_location_option"],
                    # posted_date may be missing in some rows; default to None
                    "posted_date": r["posted_date"] if "posted_date" in r.keys() else None,
                    "raw": raw,
                }
            )

        return out
    finally:
        if owns_conn and conn is not None:
            conn.close()


def insert_qualcomm_jobs(

    *,
    batch_id: str,
    jobs: Iterable[Dict[str, Any]],
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH,
) -> None:
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)

        inserted_at = _utcnow_iso()

        for job in jobs:
            qualcomm_job_id = job.get("id")
            ats_job_id = job.get("atsJobId") or job.get("ats_job_id")

            conn.execute(
                """
                INSERT OR IGNORE INTO qualcomm_jobs (
                    batch_id,
                    qualcomm_job_id,
                    ats_job_id,
                    title,
                    department,
                    job_url,
                    locations_json,
                    standardized_locations_json,
                    posted_ts,
                    posted_date,
                    work_location_option,
                    raw_json,
                    inserted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    batch_id,
                    qualcomm_job_id,
                    ats_job_id,
                    job.get("title"),
                    job.get("department"),
                    job.get("job_url"),
                    json.dumps(job.get("locations") or [], ensure_ascii=False),
                    json.dumps(job.get("standardized_locations") or [], ensure_ascii=False),
                    job.get("posted_ts"),
                    job.get("posted_date"),
                    job.get("work_location_option"),
                    json.dumps(job.get("raw") or job, ensure_ascii=False),
                    inserted_at,
                ),
            )

        conn.commit()
    finally:
        if owns_conn and conn is not None:
            conn.close()


def get_scheduler_candidates(
    *,
    ats_cutoff: float,
    limit: int = 100,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """Return candidate-job matches above a given ATS score cutoff.

    Important: some historical DB rows may have stale/incorrect resume_matches.candidate_id.
    To make the scheduler resilient, we join candidates <-> resume_matches via resume_hash,
    which is stable.

    The scheduler UI expects each candidate to be repeated for each matched job.
    """
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)

    try:
        ensure_schema(conn)

        query = """
            SELECT
                c.candidate_id,
                c.profile_json,
                rm.ats_score,
                rm.score_details_json,
                qj.title as job_title,
                qj.job_url,
                qj.qualcomm_job_id
            FROM resume_matches rm
            JOIN candidates c ON c.resume_hash = rm.resume_hash
            JOIN qualcomm_jobs qj ON rm.qualcomm_job_id = qj.qualcomm_job_id
            WHERE rm.ats_score >= ?
            ORDER BY rm.ats_score DESC
            LIMIT ?;
        """

        cur = conn.execute(query, (ats_cutoff, limit))
        return [dict(row) for row in cur.fetchall()]

    finally:
        if owns_conn and conn is not None:
            conn.close()


