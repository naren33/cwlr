# ATS Job Matcher

## Overview

This project is a resume-to-job matching prototype built around Qualcomm job listings.
It includes:
- job fetching from Qualcomm careers search API (`backend/acquisition.py`)
- SQLite persistence for jobs, resumes, candidate profiles, and match scores (`backend/storage_sqlite.py`)
- ATS-style resume scoring (`backend/ats_scoring.py`)
- semantic matching support and keyword extraction (`backend/semantic_matching.py`)
- resume extraction for PDF and text uploads (`backend/resume_extract.py`)
- a lightweight HTTP server exposing endpoints for job fetch, resume upload, matching, and analytics (`backend/server.py`)
- NER model training support via SpaCy (`train_ner_model.py`)

## AI / ML Usage

Yes, this project already uses AI/ML components:
- `backend/semantic_matching.py` uses `sentence-transformers` embeddings for semantic similarity when available.
- `backend/ats_scoring.py` uses semantic matching, title/domain classification, and skills extraction for scoring.
- `train_ner_model.py` trains a SpaCy NER model for `JOB_TITLE` extraction.

However, the production insights path is currently rule-based.
- `backend/ai_insights.py` is structured for future LLM integration, but today it falls back to rule-based keyword and semantic scoring.

So the project uses AI-style embeddings and NLP, but it does not yet use a generative LLM in active production.

## Installation

1. Create a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. If you use SpaCy NER training, install a model:
   ```bash
   python -m spacy download en_core_web_sm
   ```

## Running the server

From the project root:
```bash
python backend/server.py 8000
```

Then open the frontend pages if you have a static server for `frontend/index.html` or `index.html`.

## Running tests

Install dev dependencies:
```bash
pip install -r requirements-dev.txt
```

Run tests with:
```bash
pytest
```

## Suggested future enhancements

1. Replace the custom stdlib HTTP server with a proper framework like FastAPI or Flask.
   - removes brittle multipart parsing
   - enables cleaner route handling, validation, CORS, and file uploads

2. Add a `README.md` and startup docs. (This file is the first step.)

3. Add automated tests using `pytest`.
   - unit tests for scoring, parsing, DB access, and server endpoints

4. Harden resume uploads.
   - support `.docx` and other popular resume formats
   - avoid custom multipart parsing and use a framework

5. Improve AI insights.
   - integrate an LLM or generative model for smarter resume feedback
   - use the existing `backend/ai_insights.py` structure

6. Add config/environment support.
   - move constants into environment variables
   - make the SQLite path configurable

7. Add frontend/server integration.
   - serve the SPA from the backend or add a small web server
   - improve UI for job matching and candidate scheduler

8. Add data quality and model evaluation.
   - evaluate the NER model and scoring accuracy
   - track performance metrics for match quality

## Notes

- The current backend is a good prototype for resume/job matching.
- The most important next step is strengthening the server layer and UX before adding more advanced AI.
