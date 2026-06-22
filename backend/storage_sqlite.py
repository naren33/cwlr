from __future__ import annotations

import datetime
import json
import os
import sqlite3
import uuid
from typing import Any, Dict, Iterable, List, Optional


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

        # Latest batch by created_at
        row = conn.execute(
            """
            SELECT batch_id
            FROM batches
            ORDER BY created_at DESC
            LIMIT 1
            """
        ).fetchone()
        if not row:
            return []

        batch_id = row["batch_id"]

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

