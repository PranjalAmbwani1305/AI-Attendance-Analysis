# Backup and recovery

Scope: the **application database** (users, audit log). The client's attendance DB is theirs to back up; we only read it.

## Backup
```bash
# daily, from the host running compose
docker compose exec -T db pg_dump -U pulse -Fc pulse > backups/pulse_$(date +%F).dump
```
- Keep 7 daily + 4 weekly + 6 monthly copies; store **off-host and encrypted** (dumps contain password hashes + audit data).
- Always back up immediately before a migration.
- Never commit backups (`backups/` is git-ignored).

## Restore (tested procedure - rehearse it on a scratch DB first)
```bash
docker compose stop backend
docker compose exec -T db dropdb -U pulse pulse && docker compose exec -T db createdb -U pulse pulse
docker compose exec -T db pg_restore -U pulse -d pulse < backups/pulse_YYYY-MM-DD.dump
docker compose run --rm migrate alembic current       # confirm revision matches the code you will run
docker compose up -d backend
```
## Targets (set with the client)
RPO: up to 24 h with daily dumps (use WAL archiving/managed Postgres PITR for less). RTO: ~30 min.
Loss of the app DB is recoverable: users can be recreated with `create-admin`; attendance data is unaffected.
Test a restore at least quarterly.
