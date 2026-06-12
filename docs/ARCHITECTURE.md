# Architecture

## Overview
The system is split into two parts:
- **Backend** (`backend/`) – Responsible for fetching and normalizing job listings.
- **Frontend** (`frontend/`) – Provides a UI for querying jobs and rendering results.

## Current backend design
- `backend/server.py`
  - HTTP endpoints:
    - `/health`
    - `/qualcomm`
  - Parses query parameters and calls `backend/acquisition.fetch_qualcomm_jobs()`.

- `backend/acquisition.py`
  - Calls Qualcomm internal JSON API:
    - `https://careers.qualcomm.com/api/pcsx/search`
  - Normalizes data into a common schema:
    - `title`, `department`, `locations`, `standardized_locations`, `posted_date`, `job_url`, etc.

## Extensibility model
Next step is to formalize a shared interface for portals.

Proposed interface (future):
- `PortalClient.search(query, filters) -> NormalizedResults`

## Future FastAPI migration
Planned refactor:
- Convert `backend/server.py` to FastAPI.
- Add OpenAPI docs.
- Add Pydantic validation for query params.
- Add async HTTP client for improved throughput.

