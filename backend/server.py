#!/usr/bin/env python3

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import urllib.parse
import sys
import traceback
import time
import datetime

from acquisition import fetch_qualcomm_jobs
from ats_scoring import score_resume_against_jobs
from resume_extract import extract_text_from_resume_upload
from storage_sqlite import create_batch, insert_qualcomm_jobs, get_all_jobs
from ai_insights import generate_ai_insights



class Handler(BaseHTTPRequestHandler):

    def _set_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, status_code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        self.send_response(status_code)
        self._set_cors_headers()

        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header(
            "Cache-Control",
            "no-cache, no-store, must-revalidate",
        )

        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._set_cors_headers()
        self.end_headers()

    def _read_json_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (ValueError, TypeError):
            length = 0
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/ai_insights":
            try:
                payload = self._read_json_body()
                resume_text = payload.get("resume_text")
                job_id = payload.get("job_id")

                if not resume_text or not isinstance(resume_text, str):
                    self._send_json(
                        400,
                        {
                            "error": "Missing or invalid resume_text",
                            "available_endpoints": [
                                "/ai_insights",
                                "/ats/match_resume",
                            ],
                        },
                    )
                    return

                if not job_id:
                    self._send_json(
                        400,
                        {
                            "error": "Missing job_id",
                            "hint": "Use job_id from a previous match (or send job_url).",
                        },
                    )
                    return

                jobs = get_all_jobs()
                if not jobs:
                    self._send_json(
                        400,
                        {
                            "error": "No jobs found. Please fetch jobs first before running AI insights.",
                        },
                    )
                    return

                job = None
                for j in jobs:
                    if j.get("qualcomm_job_id") == job_id or j.get("ats_job_id") == job_id:
                        job = j
                        break
                    if j.get("job_url") == job_id:
                        job = j
                        break
                    if j.get("title") and str(j.get("title")) == str(job_id):
                        job = j
                        break

                if job is None:
                    self._send_json(
                        404,
                        {
                            "error": "Job not found for job_id",
                            "job_id": job_id,
                        },
                    )
                    return

                insights = generate_ai_insights(resume_text=resume_text, job=job)

                self._send_json(200, {"insights": insights})
                return

            except Exception as e:
                self._send_json(
                    500,
                    {
                        "error": str(e),
                        "type": type(e).__name__,
                    },
                )
                return

        if parsed.path == "/ats/match_resume":
            # Minimal multipart/form-data parser using stdlib.
            ctype = self.headers.get("Content-Type") or ""
            if "multipart/form-data" not in ctype:
                self._send_json(
                    400,
                    {
                        "error": "Expected multipart/form-data",
                        "content_type": ctype,
                        "available_endpoints": [
                            "/ats/match_resume",
                            "/ai_insights",
                        ],
                    },
                )
                return

            try:
                import re

                raw_len = int(self.headers.get("Content-Length") or 0)
                raw_body = self.rfile.read(raw_len) if raw_len > 0 else b""

                m = re.search(r"boundary=([^;]+)", ctype)
                if not m:
                    self._send_json(
                        400,
                        {
                            "error": "Missing multipart boundary",
                            "content_type": ctype,
                        },
                    )
                    return

                boundary = m.group(1)
                if boundary.startswith('"') and boundary.endswith('"'):
                    boundary = boundary[1:-1]

                delimiter = ("--" + boundary).encode()
                parts = raw_body.split(delimiter)

                def _extract_header_and_content(part_bytes: bytes):
                    part_bytes = part_bytes.strip(b"\r\n")
                    if not part_bytes or part_bytes == b"--":
                        return None, None
                    header_blob, _, content = part_bytes.partition(b"\r\n\r\n")
                    if not _:
                        return None, None
                    headers_text = header_blob.decode("utf-8", errors="ignore")
                    return headers_text, content

                filename = None
                content_type = ""
                file_bytes = b""

                for p in parts:
                    headers_text, content = _extract_header_and_content(p)
                    if headers_text is None:
                        continue

                    if 'name="resume_file"' in headers_text:
                        m_fn = re.search(r'filename="([^"]*)"', headers_text)
                        if m_fn:
                            filename = m_fn.group(1)

                        m_ct = re.search(
                            r"Content-Type:\s*([^\r\n]+)",
                            headers_text,
                            re.IGNORECASE,
                        )
                        if m_ct:
                            content_type = m_ct.group(1).strip()

                        file_bytes = content

                if not filename and not file_bytes:
                    self._send_json(
                        400,
                        {
                            "error": "Missing resume_file upload",
                            "hint": "Use form field name: resume_file",
                        },
                    )
                    return

                resume_text = extract_text_from_resume_upload(
                    filename=filename,
                    content_type=content_type,
                    file_bytes=file_bytes,
                )

                jobs = get_all_jobs()
                if not jobs:
                    self._send_json(
                        400,
                        {
                            "error": "No jobs found. Please fetch jobs first before running ATS matching.",
                        },
                    )
                    return

                matches = score_resume_against_jobs(
                    resume_text=resume_text,
                    jobs=jobs,
                )

                filtered = [
                    m for m in matches
                    if float(m.get("ats_score", 0)) >= 60
                ]

                self._send_json(
                    200,
                    {
                        "matches": filtered,
                        "total_jobs": len(jobs),
                        "filtered_matches": len(filtered),
                        "detected_resume_text_chars": len(resume_text),
                    },
                )
                return

            except Exception as e:
                self._send_json(
                    500,
                    {
                        "error": str(e),
                        "type": type(e).__name__,
                    },
                )
                return

            # Minimal multipart/form-data parser using stdlib.
            ctype = self.headers.get("Content-Type") or ""
            if "multipart/form-data" not in ctype:
                self._send_json(
                    400,
                    {
                        "error": "Expected multipart/form-data",
                        "content_type": ctype,
                        "available_endpoints": ["/ats/match_resume"],
                    },
                )
                return

            try:
                import re

                raw_len = int(self.headers.get("Content-Length") or 0)
                raw_body = self.rfile.read(raw_len) if raw_len > 0 else b""

                m = re.search(r"boundary=([^;]+)", ctype)
                if not m:
                    self._send_json(
                        400,
                        {
                            "error": "Missing multipart boundary",
                            "content_type": ctype,
                        },
                    )
                    return

                boundary = m.group(1)
                if boundary.startswith('"') and boundary.endswith('"'):
                    boundary = boundary[1:-1]

                delimiter = ("--" + boundary).encode()
                parts = raw_body.split(delimiter)

                def _extract_header_and_content(part_bytes: bytes):
                    part_bytes = part_bytes.strip(b"\r\n")
                    if not part_bytes or part_bytes == b"--":
                        return None, None
                    header_blob, _, content = part_bytes.partition(b"\r\n\r\n")
                    if not _:
                        return None, None
                    headers_text = header_blob.decode("utf-8", errors="ignore")
                    return headers_text, content

                filename = None
                content_type = ""
                file_bytes = b""

                for p in parts:
                    headers_text, content = _extract_header_and_content(p)
                    if headers_text is None:
                        continue

                    if 'name="resume_file"' in headers_text:
                        m_fn = re.search(r'filename="([^"]*)"', headers_text)
                        if m_fn:
                            filename = m_fn.group(1)

                        m_ct = re.search(
                            r"Content-Type:\s*([^\r\n]+)",
                            headers_text,
                            re.IGNORECASE,
                        )
                        if m_ct:
                            content_type = m_ct.group(1).strip()

                        file_bytes = content

                if not filename and not file_bytes:
                    self._send_json(
                        400,
                        {
                            "error": "Missing resume_file upload",
                            "hint": "Use form field name: resume_file",
                        },
                    )
                    return

                resume_text = extract_text_from_resume_upload(
                    filename=filename,
                    content_type=content_type,
                    file_bytes=file_bytes,
                )

                jobs = get_all_jobs()
                if not jobs:
                    self._send_json(
                        400,
                        {
                            "error": "No jobs found. Please fetch jobs first before running ATS matching.",
                        },
                    )
                    return

                matches = score_resume_against_jobs(
                    resume_text=resume_text,
                    jobs=jobs,
                )

                # Phase 1 client expects pre-filtered values; do >=60 here too.
                filtered = [
                    m for m in matches
                    if float(m.get("ats_score", 0)) >= 60
                ]

                # Add best-effort job_id so the client can call /ai_insights.
                # SQLite job records include job_url; scoring results include apply_link.
                for m in filtered:
                    if not m.get("job_id"):
                        if m.get("apply_link"):
                            m["job_id"] = m.get("apply_link")
                        elif m.get("job_url"):
                            m["job_id"] = m.get("job_url")

                self._send_json(

                    200,
                    {
                        "matches": filtered,
                        "total_jobs": len(jobs),
                        "filtered_matches": len(filtered),
                        "detected_resume_text_chars": len(resume_text),
                    },
                )

                return

            except Exception as e:
                self._send_json(
                    500,
                    {
                        "error": str(e),
                        "type": type(e).__name__,
                    },
                )
                return

        if parsed.path == "/ai_insights":
            try:
                payload = self._read_json_body()
                resume_text = payload.get("resume_text")
                job_id = payload.get("job_id")

                if not resume_text or not isinstance(resume_text, str):
                    self._send_json(
                        400,
                        {
                            "error": "Missing or invalid resume_text",
                            "available_endpoints": ["/ai_insights", "/ats/match_resume"],
                        },
                    )
                    return
                if not job_id:
                    self._send_json(
                        400,
                        {
                            "error": "Missing job_id",
                            "hint": "Use job_id from a previous match (or send job_url).",
                        },
                    )
                    return

                jobs = get_all_jobs()
                if not jobs:
                    self._send_json(
                        400,
                        {
                            "error": "No jobs found. Please fetch jobs first before running AI insights.",
                        },
                    )
                    return

                job = None
                for j in jobs:
                    # j might be a sqlite3.Row or a plain dict.
                    getv = (lambda k, d=None: j[k] if hasattr(j, "__getitem__") and k in j else d)
                    # try dict-like first
                    try:
                        v_qual = j.get("qualcomm_job_id")
                        v_ats = j.get("ats_job_id")
                        v_url = j.get("job_url")
                        v_title = j.get("title")
                    except Exception:
                        v_qual = getv("qualcomm_job_id")
                        v_ats = getv("ats_job_id")
                        v_url = getv("job_url")
                        v_title = getv("title")

                    if v_qual == job_id or v_ats == job_id:
                        job = j
                        break
                    if v_url == job_id:
                        job = j
                        break
                    if v_title is not None and str(v_title) == str(job_id):
                        job = j
                        break


                if job is None:
                    self._send_json(
                        404,
                        {
                            "error": "Job not found for job_id",
                            "job_id": job_id,
                        },
                    )
                    return

                insights = generate_ai_insights(resume_text=resume_text, job=job)

                self._send_json(200, {"insights": insights})
                return
            except Exception as e:
                self._send_json(
                    500,
                    {
                        "error": str(e),
                        "type": type(e).__name__,
                    },
                )
                return

        self._send_json(
            404,
            {
                "error": "Endpoint not found",
                "available_endpoints": ["/ats/match_resume", "/ai_insights"],
            },
        )


    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)

        # -----------------------------
        # Health endpoint
        # -----------------------------
        if parsed.path == "/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "qualcomm-job-fetcher",
                    "timestamp": int(time.time()),
                },
            )
            return

        # -----------------------------
        # Qualcomm endpoint
        # -----------------------------
        if parsed.path != "/qualcomm":
            self._send_json(
                404,
                {
                    "error": "Endpoint not found",
                    "available_endpoints": [
                        "/qualcomm",
                        "/health",
                    ],
                },
            )
            return

        qs = urllib.parse.parse_qs(parsed.query)

        def get(key, default=None):
            return qs.get(key, [default])[0]

        query = get("query")
        if query is not None:
            query_str = str(query).strip()
            query = query_str if query_str else None

        locale = get("locale")
        location = get("location")

        client_geo = get("client_geo")
        client_lat = None
        client_lon = None
        if client_geo is not None:
            try:
                parts = str(client_geo).split(",")
                if len(parts) == 2:
                    client_lat = float(parts[0].strip())
                    client_lon = float(parts[1].strip())
            except (ValueError, TypeError):
                client_lat = None
                client_lon = None

        # Make location optional.
        if location is not None:
            location_str = str(location).strip()
            if location_str == "" or location_str.lower() == "all":
                location = None

        sort_by = get("sort_by")
        sort_mode = get("sort_mode")

        start_date = get("start_date")
        end_date = get("end_date")

        days_filter = get("days_filter")
        try:
            days_filter_int = int(days_filter) if days_filter is not None else None
        except (ValueError, TypeError):
            days_filter_int = None

        if days_filter_int in (1, 3, 7, 30):
            now = datetime.datetime.now(datetime.timezone.utc)
            start_date = (now - datetime.timedelta(days=days_filter_int)).isoformat()
            end_date = now.isoformat()

        try:
            start = int(get("start") or 0)
        except (ValueError, TypeError):
            start = 0

        try:
            max_results = (
                int(get("max_results"))
                if get("max_results")
                else None
            )
        except (ValueError, TypeError):
            max_results = None

        allow_html_fallback = (
            str(get("allow_html_fallback") or "")
            .lower()
            in ("1", "true", "yes")
        )

        request_start = time.time()

        try:
            result = fetch_qualcomm_jobs(
                query=query,
                locale=locale,
                location=location,
                client_lat=client_lat,
                client_lon=client_lon,
                start=start,
                sort_by=sort_by,
                start_date=start_date,
                end_date=end_date,
                max_results=max_results,
                allow_html_fallback=allow_html_fallback,
                filters={"sort_mode": sort_mode} if sort_mode else None,
            )

            batch_id = None
            persistence_error = None

            try:
                request_params = {
                    "query": query,
                    "locale": locale,
                    "location": location,
                    "client_geo": client_geo if client_geo is not None else None,
                    "client_lat": client_lat,
                    "client_lon": client_lon,
                    "sort_by": sort_by,
                    "sort_mode": sort_mode,
                    "start_date": start_date,
                    "end_date": end_date,
                    "days_filter": days_filter_int,
                    "start": start,
                    "max_results": max_results,
                    "allow_html_fallback": allow_html_fallback,
                }

                elapsed = round(time.time() - request_start, 2)

                batch_id = create_batch(
                    request_params=request_params,
                    query=query,
                    locale=locale,
                    location=location,
                    client_lat=client_lat,
                    client_lon=client_lon,
                    start_date=start_date,
                    end_date=end_date,
                    days_filter=days_filter_int,
                    sort_by=sort_by,
                    sort_mode=sort_mode,
                    start=start,
                    max_results=max_results,
                    allow_html_fallback=allow_html_fallback,
                    response_time_seconds=elapsed,
                )

                if isinstance(result, dict) and result.get("results"):
                    insert_qualcomm_jobs(
                        batch_id=batch_id,
                        jobs=result.get("results") or [],
                    )
            except Exception as e:
                persistence_error = f"{type(e).__name__}: {e}"
                batch_id = None

            elapsed = round(time.time() - request_start, 2)

            if isinstance(result, dict):
                result["response_time_seconds"] = elapsed
                result["batch_id"] = batch_id
                if persistence_error is not None:
                    result["persistence_error"] = persistence_error

            self._send_json(200, result)

        except Exception as e:
            elapsed = round(time.time() - request_start, 2)
            traceback.print_exc()
            self._send_json(
                500,
                {
                    "error": str(e),
                    "type": type(e).__name__,
                    "response_time_seconds": elapsed,
                },
            )

    def log_message(self, format, *args):
        sys.stdout.write(
            "%s - - [%s] %s\n"
            % (
                self.address_string(),
                self.log_date_time_string(),
                format % args,
            )
        )


def run(port: int = 8000):
    server_address = ("", port)
    httpd = HTTPServer(server_address, Handler)

    print("\n" + "=" * 60)
    print("QUALCOMM JOB FETCHER SERVER")
    print("=" * 60)
    print(f"Server running : http://127.0.0.1:{port}")
    print(f"Health Check   : http://127.0.0.1:{port}/health")
    print(f"Jobs API       : http://127.0.0.1:{port}/qualcomm")
    print("=" * 60)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...")
    finally:
        httpd.server_close()
        print("Server stopped.")


if __name__ == "__main__":
    port = 8000

    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except Exception:
            pass

    run(port)

