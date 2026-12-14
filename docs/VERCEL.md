# Deploying Pulse on Vercel (frontend + backend, one project)

One Vercel project, one domain. `vercel.json` defines two **services**:

| Path | Service | Source |
|---|---|---|
| `/api/*`, `/health/*` | FastAPI backend | `backend/` (entrypoint `backend/main.py` -> `main:app`) |
| everything else | Vite/React frontend | `frontend/` |

Because both share one origin, the frontend's relative `/api/v1` calls work unchanged and CORS is not involved.
(Vercel Services is currently **Beta**.)

## 1. Database (application DB: users + audit log)
Vercel has no persistent disk, so SQLite is not an option (production config already refuses it).
Vercel dashboard -> Storage / Marketplace -> **Neon** (Postgres). Use the **pooled** connection string
(host contains `-pooler`) - the backend opens one short-lived connection per request on Vercel.

## 2. Push to GitHub, import into Vercel
Import the repo root (not a subfolder). Framework preset: **Services** (auto-detected from `vercel.json`).

## 3. Environment variables (Project -> Settings -> Environment Variables, Production)
| Name | Value |
|---|---|
| `APP_ENV` | `production` |
| `SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `APP_DATABASE_URL` | Neon pooled URL, e.g. `postgresql+psycopg2://user:pass@ep-xxx-pooler.region.aws.neon.tech/db?sslmode=require` |
| `ALLOWED_HOSTS` | your domain(s), comma-separated, e.g. `pulse.company.com,pulse-company.vercel.app` (use `*.vercel.app` to also allow preview URLs; bare `*` is rejected) |
| `CORS_ORIGINS` | `https://pulse.company.com` |
| `TRUST_FORWARDED_FOR` | `true` (Vercel overwrites `X-Forwarded-For`; needed for correct rate limiting + audit IPs) |
| `SAMPLE_DB_URL` | read-only client DB URL (see warning below). Leave empty until you have it - data endpoints return 503 |
| `DATA_SOURCE` | `sample_sql` |
| `METRICS_TOKEN`, `LATE_AFTER` | optional |

## 4. Run migrations + create the admin (from your machine, once)
Nothing runs `alembic` for you on Vercel. Point your local shell at the production DB:
```bash
cd backend && python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
export APP_ENV=production SECRET_KEY='<same as Vercel>' ALLOWED_HOSTS=pulse.company.com \
       CORS_ORIGINS=https://pulse.company.com \
       APP_DATABASE_URL='postgresql+psycopg2://...?sslmode=require'
alembic upgrade head
python -m app.cli create-admin --username admin     # prompts for password
python -m app.cli check-config
```
Re-run `alembic upgrade head` before deploying any release that adds a migration (take a Neon branch/backup first).

## 5. Deploy and verify
```bash
curl -fsS https://<your-domain>/health/live
curl -fsS https://<your-domain>/health/ready      # app_database: ok
```
Then open the site and log in. **Disable Deployment Protection / Vercel Authentication** on Production if users
outside your Vercel team must reach it.

## Things to know before going live with the client
1. **Client database reachability.** Vercel functions have no fixed outbound IP. If the client's MySQL only accepts
   allow-listed IPs you need Vercel *Static IPs* (paid plans) or a VPN/tunnel; exposing MySQL to the whole internet
   is not recommended. Ask the client how the DB can be reached **before** promising a date.
2. **Plan.** Vercel's free Hobby plan is for non-commercial use. This is client work, so use **Pro** (or have the
   client's own Vercel team own the project).
3. **Region.** Set the Function Region (Settings -> Functions) next to the Neon and client DB regions.
4. **Rate limiting and the 60-s cache are per function instance** (already listed in SECURITY.md). They still
   slow brute force down, and lockout is stored in Postgres, so it is global. For strict limits add Upstash Redis.
5. **Timeouts.** Large date ranges run inside a function; keep the 366-day cap and ask the client's DBA for an index
   on `(employee, date)` as noted in DEPLOYMENT.md.
6. **Rollback.** Vercel -> Deployments -> previous deployment -> *Promote to Production*. If a migration was applied,
   follow the migration rows in DEPLOYMENT.md first.
7. **Local dev is unchanged** (`uvicorn` + `npm run dev`). `vercel dev -L` runs both services together.
