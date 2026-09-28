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
- [x] `mark_read` checks the notification belongs to the caller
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

- [x] Accessibility pass (labels, focus, contrast, keyboard)
- [x] Complete French translation coverage
- [x] Offline-capable PWA shell
- [x] Site management and crop editing screens
- [x] Analytics dashboard

## Phase 7 — Operations

- [x] Dockerfile and docker-compose for local Postgres
- [x] Readiness probe that checks the database
- [x] Prometheus metrics endpoint
- [x] Backup / restore guide
- [x] Load-test script

## Phase 8 — Accounts and self-service

- [x] Password login alongside demo accounts
- [x] Change own password and profile
- [x] Password reset by admin
- [x] Per-user notification preferences screen
- [x] Session list and revoke

## Phase 9 — Crop cycles

- [x] Planting batches per site (crop, date, quantity)
- [x] Growth stages (from batch age)
- [x] Stage-specific target bands (EC follows the youngest batch)
- [x] Expected harvest date and days-to-harvest
- [x] Link harvests to batches; yield per batch

## Phase 10 — Tasks and maintenance

- [x] Recurring maintenance tasks (clean reservoir, calibrate probes)
- [x] Task assignment and completion
- [x] Overdue tasks flagged (audit + site page)
- [x] Overdue task notifications to the assignee
- [x] Probe calibration log

## Phase 11 — Inventory

- [x] Nutrient and supply stock levels
- [x] Dosing deducts from stock
- [x] Low-stock alerts
- [x] Seed inventory

## Phase 12 — Actuators

- [x] Command queue for nodes (pump, valve, light relay)
- [x] Commands delivered in the heartbeat response
- [x] Pump schedules
- [x] Manual override with audit
- [x] Automatic responses to alerts (e.g. pump on when water low)

## Phase 13 — Sales and costs

- [x] Sales records per harvest
- [x] Cost entries per site
- [x] Profit per crop and season

## Phase 14 — Weather

- [x] Forecast for each site (Open-Meteo)
- [x] Heat-wave warnings
- [x] Weather on the site page

## Phase 15 — Reports and integrations

- [x] Monthly site report (CSV and printable HTML)
- [x] Outbound webhooks for alerts
- [x] Personal API tokens for integrations
- [x] WhatsApp notification channel

## Phase 16 — Scale

- [x] Query performance pass and indexes
- [x] Response caching for overview
- [x] Postgres partitioning guide for readings (docs/PARTITIONING.md)
- [x] Background job queue for slow notifications (queued rows, sent by maintenance)

## Phase 17 — Field crew
- [x] Offline queue for farm-log entries made without signal
- [x] Photo notes (on handover notes, shrunk on the phone)
- [ ] QR codes on nodes that open the site page
- [x] Shift handover notes per site

## Phase 18 — Water and energy
- [x] Reservoir top-up log and water use per kg harvested
- [x] Solar battery tracking from node heartbeats
- [x] Pump runtime totals from commands

## Phase 19 — Network view
- [x] Map of sites with status colours
- [x] Compare two sites side by side
- [x] Organisation-wide monthly report


## Phase 20 — Plant health
- [x] Pest and disease log per site, with treatments
- [x] Open plant issues in the daily digest
- [x] Plant losses and survival rate per batch
- [x] Withholding periods after spraying, with a warning on early harvests


## Phase 21 — Nursery
- [x] Seed trays with germination counts
- [x] Planting out seedlings into a batch
- [x] Germination rate per crop
- [x] Trays due for planting out in the daily digest


## Phase 22 — Planning ahead
- [x] Harvest forecast from past yields
- [x] Customer orders that become sales on delivery
- [x] Warning when the growing crops will not cover an order
- [x] Sowing plan worked back from open orders


## Phase 23 — Upkeep
- [x] Equipment register with service intervals
- [x] Service history, with costs in the accounts
- [x] Broken and overdue equipment in the daily digest


## Phase 24 — Labour
- [x] Work log with hours per person and job
- [x] Pay recorded as a labour cost
- [x] Hours per kilogram harvested


## Phase 25 — Looking back
- [x] Season report per crop, from seed to sale
- [x] Waste per harvest, left out of yields and forecasts
- [x] Customers with what they bought and have on order


## Phase 26 — Mixing
- [x] Nutrient recipes per site, written per 10 litres
- [x] Mix calculator with a stock check, logging every dose


## Phase 27 — Teaching
- [x] Lessons and visits per farm, with learners reached
- [x] Learners in the monthly and network reports
