- [ ] Create branch feature/empty-query-handling
- [ ] Update backend/server.py to accept empty/whitespace query and treat it as None/no query filter
- [ ] Update backend/acquisition.py (_build_search_params) so query="" does not get sent as an empty string filter (send no query param or treat as None)
- [ ] Update frontend/index.html to remove the client-side validation that blocks empty query (or only block truly null/undefined cases)
- [ ] Sanity test: start server, call /qualcomm?location=India with no query (or query=) and confirm results returned
- [ ] Run a second test: empty query + blank location returns all jobs globally
- [ ] Commit with message `fix: allow empty search query to fetch jobs by location`

