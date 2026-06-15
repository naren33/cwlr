#!/usr/bin/env python3

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import urllib.parse
import sys
import traceback
import time
import datetime



from acquisition import fetch_qualcomm_jobs
from ats_scoring import extract_keywords, score_resume_to_jd, score_text_to_keywords



class Handler(BaseHTTPRequestHandler):

    def _set_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, status_code, payload):
        body = json.dumps(
            payload,
            ensure_ascii=False
        ).encode("utf-8")

        self.send_response(status_code)
        self._set_cors_headers()

        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )
        self.send_header(
            "Content-Length",
            str(len(body))
        )
        self.send_header(
            "Cache-Control",
            "no-cache, no-store, must-revalidate"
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

        if parsed.path == "/ats/score":
            body = self._read_json_body()
            resume_text = body.get("resume_text") or ""
            jd_text = body.get("jd_text") or ""

            # Compute JD keywords + resume match.
            jd_keywords = extract_keywords(jd_text)
            result = score_resume_to_jd(
                resume_text=resume_text,
                jd_text=jd_text,
                jd_keywords=jd_keywords,
            )

            self._send_json(
                200,
                {
                    "match_percent": result.match_percent,
                    "matched_keywords": result.matched_keywords,
                    "missing_keywords": result.missing_keywords,
                    "jd_keywords": jd_keywords,
                },
            )
            return

        self._send_json(
            404,
            {
                "error": "Endpoint not found",
                "available_endpoints": ["/ats/score"],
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
                    "timestamp": int(time.time())
                }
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
                        "/health"
                    ]
                }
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

        # Optional client geolocation for geo-aware sorting.
        # Expected formats:
        # - client_geo=lat,lon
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
        # - empty/whitespace => global jobs (no Qualcomm location filter)
        # - location=all => global jobs (no Qualcomm location filter)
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

        # days_filter maps to posted_date range:
        # 1, 3, 7, 30 days back from now (UTC). Applied server-side.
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
            print("\n" + "=" * 60)
            print("[REQUEST]")
            print(f"query      : {query}")
            print(f"location   : {location}")
            print(f"locale     : {locale}")
            print(f"max_results: {max_results}")
            print("=" * 60)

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



            elapsed = round(
                time.time() - request_start,
                2
            )

            print(
                f"[SUCCESS] Completed in {elapsed} seconds"
            )

            if isinstance(result, dict):
                result["response_time_seconds"] = elapsed

            self._send_json(200, result)

        except Exception as e:
            elapsed = round(
                time.time() - request_start,
                2
            )

            print(
                f"[ERROR] Failed after {elapsed} seconds"
            )

            traceback.print_exc()

            self._send_json(
                500,
                {
                    "error": str(e),
                    "type": type(e).__name__,
                    "response_time_seconds": elapsed
                }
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

    httpd = HTTPServer(
        server_address,
        Handler
    )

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