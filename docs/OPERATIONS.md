# Running VertiBottle in production

## Containers

```bash
docker compose up --build
```

starts Postgres 16 and the app on http://localhost:8000. The app container
applies migrations on start.

## Probes

| Path | Use |
|---|---|
| `/api/v1/status` | Liveness: the process is up |
| `/api/v1/ready` | Readiness: the database answers (503 otherwise) |
| `/metrics` | Prometheus scrape: request counts, active sites, nodes, open alerts, stored readings |

## Backups

The database is the only state. Back it up nightly:

```bash
pg_dump --format=custom --file=vertibottle-$(date +%F).dump "$DATABASE_URL"
```

Restore into an empty database:

```bash
pg_restore --clean --if-exists --no-owner --dbname="$DATABASE_URL" vertibottle-2026-08-06.dump
```

then start the app; `alembic upgrade head` brings an older dump up to date.

With docker compose:

```bash
docker compose exec db pg_dump -U vertibottle -Fc vertibottle > backup.dump
```

Keep at least seven daily dumps and one per month, and test a restore
once a season.

## Load testing

```bash
python scripts/loadtest.py --base http://localhost:8000 --key vbk_... --nodes 50
```

Issue a key for a test node first (see DEVICES.md). Run it against a
staging copy, not the live farm: it writes real readings.
