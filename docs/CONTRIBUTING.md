# Contributing

## Development workflow
1. Create a feature branch:
   - `git checkout -b feature/<name>`
2. Implement changes.
3. Add/Update tests (when present) and documentation.
4. Commit with Conventional Commits (recommended):
   - `feat: ...`
   - `fix: ...`
   - `docs: ...`
5. Open a PR into `develop`.

## Code style
- Python: follow PEP 8.
- Keep network calls isolated in acquisition/scraper modules.
- Prefer small, testable functions.

## Future test strategy
- Add unit tests for normalization + date parsing.
- Add integration tests with mocked HTTP responses.

