# Changelog

## Unreleased

### Added
- Agent harness: LLM and tool loop, human approval for `create_incident`, step and time limits.
- Tool executor with input and output validation, timeouts and retries.
- Runs and events saved in SQLite, so a waiting run survives a restart.
- HTTP API to start, read and approve runs, and to read their events.
- Rate limit on `POST /runs`: 20 new runs in 60 seconds, then status 429 with `Retry-After`.
- Report, English README, Postman collection and dataset card.
- English sheets in the test-case workbook, next to the Vietnamese ones.

### Fixed
- An LLM reply that cannot be stored as JSON is now treated as a malformed reply. Before, it
  crashed the request and left the run stuck in `running`.
