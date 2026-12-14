# Data connectors

## Sample SQL connector (implemented)
Driven by `backend/mapping/sample_mapping.yaml`. **The shipped names are placeholders** - edit them after reading the
schema report from `tools/extract_schema.py`. On a wrong name the app reports `mapping_error` listing the missing
columns; it never guesses. Supports: separate departments table (`department_lookup`), DATETIME or TIME check-in/out,
status codes via `status_map`, or status derived from check-in when no status column exists.

Databases: MySQL/MariaDB, PostgreSQL, SQLite, and **Oracle** (`requirements-oracle.txt`, untested against a live server). Tables in another
owner schema are supported via the optional `schema:` key in the mapping. Moving to the client's OCI/ERP: see `docs/OCI.md`.

Safety: read-only session (`SET SESSION TRANSACTION READ ONLY` on MySQL), SELECT-only code, bound parameters,
identifiers validated + checked against the reflected schema, driver errors never surfaced.

## Live connector (NOT implemented - by design)
`connectors/live_stub.py` contains no endpoint, credential or field name, because none were provided.
`DATA_SOURCE=live` currently returns `503 data_source_unavailable`.

### Checklist to implement it later
1. Get **written authorisation** and the client's API/DB documentation + a **read-only** credential.
2. Implement `AttendanceDataSource` (3 methods + `health`), mapping live fields to the canonical models.
3. Add its settings to `core/config.py` (secrets from env only) and register it in `connectors/registry.py`.
4. Add it to the `connector` fixture in `tests/test_connector_contract.py` - it must pass unchanged.
5. Handle: authentication refresh, pagination, rate limits, timeouts, retries with backoff, and map failures to
   `DataSourceUnavailable`. Never log credentials or payloads.
6. Nothing in analytics, AI, API or the dashboard changes.
