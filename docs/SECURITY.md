# Security

## Implemented
- **Secrets**: env vars only; production refuses to start with a weak `SECRET_KEY`, `*` in CORS/hosts, or SQLite app DB.
- **Passwords**: bcrypt (cost 12), min length 12 + letters/digits, 72-byte limit enforced, constant-time check for unknown users.
- **Tokens**: HS256 JWT, 30-min expiry, issuer checked, `alg=none` rejected; role and active flag re-read from DB on every request (deactivation is immediate).
- **Brute force**: lockout after 5 failures (15 min), per-IP login rate limit, identical error for every login failure.
- **RBAC + scoping**: enforced server-side (see ARCHITECTURE).
- **No default accounts**: first admin via `python -m app.cli create-admin` (hidden prompt or env).
- **Injection**: bound parameters; identifiers validated; CSV exports neutralise `= + - @` formula prefixes.
- **HTTP hardening**: security headers, HSTS (prod), CORS allow-list, TrustedHost, 100 KB body cap, API docs disabled in prod.
- **Audit log**: logins, failures, lockouts, user changes, exports.
- **Logs**: structured JSON, request-id correlated; never bodies, passwords, tokens or names.
- **Containers**: non-root, read-only filesystem, all capabilities dropped, DB not published.

## Known limitations (be honest with the client)
- Rate limiting and the cache are **per process**. With several replicas, move both to Redis.
- Access tokens only (no refresh/revocation list); logout is client-side. Deactivating a user blocks them immediately.
- `--forwarded-allow-ips "*"` in the Dockerfile assumes the API is reachable ONLY via your proxy (compose does this). Restrict it to the proxy IP otherwise.
- Body-size cap checks `Content-Length`; also set a limit at the reverse proxy (nginx config does).
- TLS is terminated by your load balancer/reverse proxy - not included.
- Dependency scanning runs in CI (`pip-audit`); review results regularly.
- Not independently pen-tested.

## Privacy rule
Client data is never sent to an LLM. If one is added, implement `ai/providers.py::LLMProvider` and send only
aggregated, de-identified numbers.
