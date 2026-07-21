# TODO

## Fix: "Endpoint not found" when opening scheduler

- [x] Verify available backend endpoints from `backend/server.py`.
- [x] Inspect `frontend/scheduler.html` to confirm it calls `/scheduler?ats_cutoff=...`.
- [ ] Add a minimal static file handler to serve `/frontend/*` so `http://127.0.0.1:8000/frontend/scheduler.html` works.

- [ ] Alternatively: instruct user to open `frontend/scheduler.html` via a static server (e.g. `python3 -m http.server`).


