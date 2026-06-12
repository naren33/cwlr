# API

## Base URL
- http://127.0.0.1:8000

## Endpoints

### `GET /health`
Returns service status.

Response:
```json
{
  "status": "ok",
  "service": "qualcomm-job-fetcher",
  "timestamp": 1781167795
}
```

### `GET /qualcomm`
Search Qualcomm jobs.

Query params:
- `query` (string, required)
- `location` (string, optional)
- `locale` (string, optional; default `en-US`)
- `start_date` (string, optional)
- `end_date` (string, optional)
- `sort_by` (string, optional)
- `start` (integer, optional; pagination offset)
- `max_results` (integer, optional)
- `allow_html_fallback` (true/false, optional)

Response:
```json
{
  "source": "qualcomm",
  "results": [
    {
      "id": "...",
      "title": "...",
      "department": "...",
      "locations": ["..."],
      "standardized_locations": ["..."],
      "posted_ts": 1712345678,
      "posted_date": "2026-04-30T00:00:00+00:00Z",
      "job_url": "https://...",
      "raw": { }
    }
  ],
  "total_results": 398
}
```

