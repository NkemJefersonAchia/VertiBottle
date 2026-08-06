# VertiBottle roadmap

v1.0 proved the loop end to end: simulated sensors → rule engine → alert
state machine → multi-channel notifications → dashboard. This roadmap takes
it from a five-site pilot to something a growing farm network can run on.

Items are ticked as they land on `main`.

## Phase 1 — Developer experience and hardening

- [x] Configurable password hashing cost (fast tests, strong production default)
- [x] Shared `PaginationParams` with bounded `limit`/`offset` on every list endpoint
- [x] Bound `hours`/`days` query windows on readings and export
- [x] Input validation on schemas (lengths, phone/e-mail format, language codes)
- [x] Threshold updates reject `min > max`
- [ ] `mark_read` checks the notification belongs to the caller
- [x] Token expiry and logout
- [x] Login rate limiting / lockout after repeated failures
- [x] Consistent JSON error envelope
- [x] Request ID middleware and structured logging
- [x] `ruff` lint config, wired into CI (format deliberately not enforced: it
  would undo the hand-aligned seed and test tables)
- [x] `pyproject.toml` with ruff, pytest and coverage configuration

## Phase 2 — Data model for growth

- [x] Farms / organisations above sites (multi-tenant)
- [x] Per-site threshold overrides on top of shared crop profiles
- [x] Multiple sensor nodes per site
- [x] Crop profile CRUD for coordinators
- [x] Site deactivation (soft delete) instead of hard removal
- [x] Alembic migrations for every schema change (enforced by a test)

## Phase 3 — Real sensor ingestion

- [x] Device API keys per sensor node
- [x] `POST /api/v1/ingest` batch endpoint for real nodes
- [x] Plausibility checks (reject physically impossible values)
- [x] Duplicate / out-of-order reading handling
- [x] Node heartbeat endpoint and battery/RSSI telemetry
- [x] Simulator and device API share one ingestion path (`app/ingest.py`)

## Phase 4 — Insight

- [x] Hourly/daily rollups for long-range charts
- [x] Summary statistics per site and parameter
- [x] Alert analytics (MTTA, MTTR, alerts per site per week)
- [x] Trend detection: warn when a parameter is drifting toward its band edge
- [x] Harvest log and yield tracking per site
- [x] Nutrient dosing log

## Phase 5 — Notifications for real

- [x] Pluggable notification provider interface
- [x] SMTP e-mail provider
- [x] SMS provider adapter (Africa's Talking)
- [x] SMS delivery receipts
- [x] Quiet hours and per-user channel preferences
- [x] Escalation to coordinator when an alert goes unacknowledged
- [x] Daily digest

## Phase 6 — Frontend

- [ ] Accessibility pass (labels, focus, contrast, keyboard)
- [ ] Complete French translation coverage
- [ ] Offline-capable PWA shell
- [ ] Site management and crop editing screens
- [ ] Analytics dashboard

## Phase 7 — Operations

- [x] Dockerfile and docker-compose for local Postgres
- [x] Readiness probe that checks the database
- [x] Prometheus metrics endpoint
- [x] Backup / restore guide
- [x] Load-test script
