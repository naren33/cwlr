# Qualcomm Jobs Fetcher

Enterprise-grade job search platform starter for aggregating career portals (Qualcomm first; extendable to Nvidia, Apple, Google, Microsoft, AMD, etc.).

## Status
- Backend implemented as a lightweight Python HTTP service (endpoints: `/health`, `/qualcomm`).
- Frontend is a static HTML/JS UI that calls the backend.

## Features (current)
- Qualcomm job search using Qualcomm’s internal JSON search API.
- Optional best-effort HTML fallback (when the API fails).
- Search parameters: `query`, `location`, `locale`, `start_date`, `end_date`, `max_results`.
- Response normalization into a shared job schema.

## Planned / Roadmap (next iterations)
- FastAPI backend refactor (proper OpenAPI docs, async support, validation).
- Additional portals (Nvidia, Apple, Google, Microsoft, AMD, …) via a common scraper interface.
- Advanced frontend features: job details view, filters, pagination.
- Export: CSV/JSON.
- Alerts: email notifications for new/updated jobs.

## Project structure
- `backend/` – Python backend service + job acquisition logic.
- `frontend/` – Static UI.
- `docs/` – Architecture, API, and contribution docs.

## Installation (backend)
1. Create and activate a virtual environment.
2. Install dependencies.

> Note: current code uses `requests` (and optionally `beautifulsoup4` for HTML fallback).

### Suggested commands
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install requests
# optional (for HTML fallback)
# pip install beautifulsoup4
```

## Running the backend
Run the HTTP service on port 8000:
```bash
python3 backend/server.py 8000
```

Backend endpoints:
- `GET /health`
- `GET /qualcomm?query=...&location=...&max_results=...`

### `/qualcomm` query parameters
- `query` (string, required)
- `location` (string, optional)
- `locale` (string, optional; default `en-US`)
- `start_date` (string, optional; best-effort formats like `YYYY-MM-DD`)
- `end_date` (string, optional; best-effort formats like `YYYY-MM-DD`)
- `sort_by` (string, optional)
- `start` (integer, optional; pagination offset)
- `max_results` (integer, optional)
- `allow_html_fallback` (true/false; optional)

Example:
```bash
curl -s -G 'http://127.0.0.1:8000/qualcomm' \
  --data-urlencode 'query=engineer' \
  --data-urlencode 'location=India' \
  --data-urlencode 'max_results=20' \
  --data-urlencode 'allow_html_fallback=true'
```

## Running the frontend
Serve `frontend/index.html` from a local web server so browser fetch works.

Example (from repo root):
```bash
python3 -m http.server 8001
```
Open:
- http://127.0.0.1:8001

## Example screenshots
(Placeholder)
- UI: main search table + job chips

## Semantic versioning strategy
Use **SemVer**:
- `MAJOR` – breaking API/behavior changes.
- `MINOR` – backward-compatible feature additions.
- `PATCH` – bug fixes.

Current tags:
- `v1.0.0` Initial Working Version
- `v1.1.0` Frontend Improvements
- `v1.2.0` Location Enhancements
- `v1.3.0` Export Features

## Git branching strategy
- `main` – stable production-ready code.
- `develop` – integration branch.
- `feature/*` – feature branches.

## Contribution
See `docs/CONTRIBUTING.md`.

