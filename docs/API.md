# VertiBottle API guide

Base URL: `http://127.0.0.1:8000/api/v1`. Everything is JSON. Interactive
OpenAPI docs live at `/docs`; this is the written version for people who
don't want to poke at Swagger.

**Auth:** `POST /auth/login` returns a bearer token. Send it as
`Authorization: Bearer <token>` on every other call. Roles are enforced
server-side; the table below says who may call what.

Roles: `school_operator`, `cb_operator`, `coordinator`, `agronomist`, `admin`.
"any" means any authenticated user.

**Organisations:** every site, user, alert, reading, notification and audit
entry belongs to one organisation, and every endpoint only ever shows or
changes the caller's own. An id from another organisation gets the same 404
as an id that does not exist.

**Paging:** list endpoints take `limit` and `offset`. `limit` must be at
least 1 and at most 1000 (200 for the banner feed); anything outside that
range, or a negative `offset`, is a 422. Results are newest first, so walk
pages by adding `limit` to `offset` until a page comes back short.

## Auth

### POST /auth/login — anyone
```json
{"username": "coordinator", "password": "demo1234"}
```
→ `{"token": "…", "user": {…}}`. 401 on bad credentials.

After `LOGIN_MAX_FAILURES` wrong passwords in a row the account is locked
for `LOGIN_LOCKOUT_MINUTES`: login then answers **429** even with the right
password. Unknown usernames always get the plain 401. Trade-off: a 429 does
reveal that a username exists, which we accept for a small, known user base
in exchange for stopping password guessing.

### POST /auth/logout — any
Revokes the token sent with the request (204). Other tokens for the same
user stay valid. Tokens also expire on their own after `TOKEN_TTL_HOURS`.

### GET /auth/me — any
Returns the current user object.

## Sites

### GET /sites — any
The multi-site overview. One card per site:
```json
{"id": "…", "name": "GSS Maroua Bottle Farm", "site_type": "school",
 "location": "Maroua", "crop_name": "lettuce", "status": "green",
 "active_alerts": 0, "last_updated": "…", "node_online": true}
```
`status` is the traffic light: `green` (all in band), `amber` (Watch or
Acknowledged open), `red` (Alert Raised / Notification Sent open),
`offline` (node silent past the freshness window).

### GET /sites/{id} — any
Card fields plus the full `crop_profile` (all 14 band values), the
effective `thresholds` (the crop profile with this site's overrides
applied, and an `overridden` list of the parameters that differ) and the
assigned `operators`.

### POST /sites — admin only
Register a site (business rule: only administrators).
```json
{"name": "…", "site_type": "school|community", "location": "…",
 "crop_name": "lettuce", "connectivity": "wifi|gsm"}
```
Creates the site and its sensor node; the simulator picks it up on the next
tick, so a new site has live data within seconds.

### POST /sites/{id}/deactivate · POST /sites/{id}/reactivate — admin only
Soft delete and undo. A deactivated site keeps all its history but drops
out of `GET /sites` (pass `include_inactive=true` to list it, with
`status: "inactive"`), is no longer simulated, and has its open alerts
closed with `close_reason: "site_deactivated"`. Sites are never
hard-deleted: the audit trail must keep pointing at real rows.

### POST /sites/{id}/nodes — admin only
`{"label": "Air box", "connectivity": "wifi|gsm"}` registers an extra
sensor node (labels are unique per site). Site detail lists every node
under `nodes`; a site counts as online when any of its nodes has reported
recently, and `last_updated` is the most recent contact from any node.

### PATCH /sites/{id}/thresholds — admin, coordinator
Partial update of this site's bands: any subset of the 14 `*_min`/`*_max`
fields, or `crop_name` to switch crop (which clears the site's overrides).
Changes are stored as per-site overrides; the shared crop profile is never
modified. Returns the effective bands. Every change is tamper-logged with
old and new values.

### DELETE /sites/{id}/thresholds/{parameter} — admin, coordinator
Drops the site's override for one parameter (`ph`, `ec`, `water_temp`,
`air_temp`, `humidity`, `water_level`, `light`) so it follows the crop
default again. Returns the effective bands.

## Crops

### GET /crops — any
The built-in crop library (`organisation_id: null`, read-only) plus your
organisation's own profiles, own ones first.

### POST /crops — admin, coordinator
Create a profile private to your organisation: `crop_name` (lowercase
letters, digits, space, `_`, `-`) and all 14 band values, each within its
physical limits and with `min <= max`. A name may shadow a built-in one;
your own then wins wherever that name is used (site registration, crop
switches). 409 if your organisation already has that name.

### PATCH /crops/{id} — admin, coordinator
Edit bands of one of your own profiles (same fields as the thresholds
endpoint). Moves every site of yours on that crop, except where a site
has its own override. Built-in profiles answer 403.

### DELETE /crops/{id} — admin, coordinator
Delete one of your own profiles. 409 while any site still uses it.

## Readings

### GET /readings?site_id=…&hours=24 — any
`hours` is 1–168 (one week). What the dashboard polls. One entry per parameter:
```json
{"parameter": "ph", "band_min": 5.5, "band_max": 6.5,
 "latest": 6.02, "latest_ts": "…", "in_band": true,
 "points": [{"ts": "…", "value": 6.1}, …]}
```

### GET /readings/export.csv?site_id=…&days=30 — agronomist, coordinator, admin
`days` is 1–366. Note that readings older than `RETENTION_HOURS` have
already been pruned, so a long window only helps if retention is raised.
CSV download (`timestamp_utc,site,parameter,value`). The researcher/export
use case; operators use the charts.

## Your account

| Endpoint | Purpose |
|---|---|
| `PATCH /auth/me` | Change your name, e-mail, language, preferred channel, quiet hours |
| `POST /auth/password` | Change your password (`current_password`, `new_password`); signs out your other devices |
| `GET /auth/sessions` | Your signed-in devices |
| `DELETE /auth/sessions/{id}` | Sign one of them out |
| `POST /admin/users/{id}/reset-password` | Admin: set a temporary password, returned once |

Tokens are stored as SHA-256 digests; the session `id` is the first 8
characters of that digest.

## Plant issues

Pests, disease and deficiencies seen on the round, which no sensor can see.

- `GET /sites/{id}/issues`: newest first; `active=true` leaves out resolved ones
- `POST /sites/{id}/issues`: `{"kind": "pest", "name": "aphids", "severity": 2,
  "plants_affected": 12}`. `kind` is `pest`, `disease`, `deficiency`, `damage` or
  `other`; `severity` is 1 (mild) to 3 (severe). `notes` and `found_at` are optional
- `POST /sites/{id}/issues/{issue_id}/treat`: `{"treatment": "neem oil"}`, with
  `withhold_days` from the product label when produce must not be picked for a while
- `GET /sites/{id}/issues/withholding`: treatments whose produce is not safe yet,
  resolved issues included. A harvest picked before then is still recorded, comes back
  with `unsafe_until`, and leaves a `harvest_in_withholding` audit entry
- `POST /sites/{id}/issues/{issue_id}/resolve` and `/reopen`

Open issues are counted in the daily digest.

## Equipment

What is installed at a site and when it needs attention.

- `GET /sites/{id}/equipment`: broken first, then by service date;
  `include_retired=true` adds what is out of use
- `POST /sites/{id}/equipment`: `{"name": "Main pump", "kind": "pump",
  "service_every_days": 30}`. `kind` is `pump`, `filter`, `probe`, `solar`, `tank`,
  `tool` or `other`. `serviced_on` defaults to today
- `PATCH /sites/{id}/equipment/{item_id}`: name, `service_every_days` or notes
- `GET · POST /sites/{id}/equipment/{item_id}/services`: `{"work": "new seal",
  "cost": 3500}`. Restarts the service clock, marks a broken item working again and
  logs the cost under the site's equipment costs
- `POST /sites/{id}/equipment/{item_id}/broken`: `{"fault": "leaking"}`
- `POST /sites/{id}/equipment/{item_id}/retire`

Equipment that is broken or due for service is counted in the daily digest.

## Lessons and visits

- `GET · POST /sites/{id}/lessons`: `{"topic": "Why pH matters", "learners": 30,
  "group_name": "Form 2B"}`. `held_on` defaults to today; `led_by` is optional
- `DELETE /sites/{id}/lessons/{lesson_id}`

Monthly and network reports count `lessons` and `learners`.

## Work log

- `GET · POST /sites/{id}/work`: `{"worker": "Awa", "job": "harvest", "hours": 3,
  "pay": 1500}`. `job` is `planting`, `harvest`, `upkeep`, `selling` or `other`.
  `worked_on` defaults to today, and `pay` is logged under the site's labour costs
- `DELETE /sites/{id}/work/{entry_id}`: leaves any pay in the costs
- `GET /sites/{id}/work/summary?days=30`: hours by job and worker, and per kg harvested

## Orders

What customers have asked for, and whether the crops will cover it.

- `GET /sites/{id}/orders`: soonest due first; `active=true` lists only open ones
- `POST /sites/{id}/orders`: `{"buyer": "Hotel Sahel", "crop_name": "lettuce",
  "quantity_kg": 5, "amount": 10000, "due_on": "2026-10-03"}`. `amount` is the price
  of the whole order in XAF
- `POST /sites/{id}/orders/{order_id}/deliver`: closes the order and records the
  sale. Send `quantity_kg` or `amount` if they differ from what was ordered
- `POST /sites/{id}/orders/{order_id}/cancel`: closes it without a sale
- `GET /sites/{id}/orders/shortfall`: `short_kg` per open order, from the harvest
  forecast. Earlier orders are filled first. It is null when the yield is unknown,
  and produce already picked is not counted

Orders due within two days, or overdue, are counted in the daily digest.

## Nutrient recipes

- `GET · POST /sites/{id}/recipes`: `{"name": "Leafy greens", "items": [{"product":
  "Part A", "per_10_litres": 20, "unit": "ml"}]}`. Names are unique per site and the
  products keep their order
- `DELETE /sites/{id}/recipes/{recipe_id}`
- `GET /sites/{id}/recipes/{recipe_id}/mix?litres=80`: the amounts for that much
  water, with `in_stock` and `enough` for products stocked under the same name and unit
- `POST /sites/{id}/recipes/{recipe_id}/mix` (`{"litres": 80}`): logs each amount in
  the dosing log and takes it off stock

## Harvest forecast

`GET /sites/{id}/batches/forecast`: what each growing batch should still give,
soonest first. It multiplies the plants still alive by the crop's usual yield and
takes off what has been picked. The usual yield comes from harvested batches at
the site, or from the organisation's other sites if the crop is new there.
`expected_kg` is null until a harvest of that crop has been logged against a batch.

## Nursery

Trays of seeds, followed from sowing until the seedlings are planted out.

- `GET /sites/{id}/trays`: most recently sown first; `active=true` leaves out closed ones
- `POST /sites/{id}/trays`: `{"crop_name": "lettuce", "seeds": 50}`.
  `days_to_transplant` (default 14), `notes` and `sown_on` are optional
- `POST /sites/{id}/trays/{tray_id}/germination`: `{"germinated": 40}`, counting every
  seed that came up, including seedlings already planted out
- `POST /sites/{id}/trays/{tray_id}/transplant`: `{"plants": 30, "days_to_harvest": 45}`.
  Starts a growing batch and returns the tray and the `batch_id`. The tray closes
  when its last seedling is planted out
- `POST /sites/{id}/trays/{tray_id}/discard`: closes a failed tray, keeping its counts
- `GET /sites/{id}/trays/germination`: germination rate per crop, worst first

Trays past their planting-out date are counted in the daily digest.

`GET /sites/{id}/trays/plan`: for each open order the growing crops will not
cover, the seeds to sow and the date to sow by. It counts back from the due date
by the days to harvest of the crop's latest batch (45 if none) and the days to
transplant of its latest tray (14 if none). Seedlings already in the nursery go to
the soonest orders. `seeds` allows for the crop's germination rate once trays of it
have been counted. `plants` and `seeds` are null until the crop has a weighed
harvest. Sowings due within a week are counted in the daily digest.

## Plant losses

`GET · POST /sites/{id}/batches/{batch_id}/losses` (`{"plants": 4, "reason":
"root rot"}`). A batch can only lose plants while it is growing, and never more
than it has left. Batches report `plants_lost` and `survival_percent`.

## Handover notes

`GET · POST /sites/{id}/notes` (`{"body": "…", "pinned": false}`), pinned
first then newest; `DELETE /sites/{id}/notes/{note_id}` by the author or staff.

## Water and energy

- `GET · POST /sites/{id}/water`, `DELETE /sites/{id}/water/{topup_id}`:
  reservoir top-ups in litres.
- `GET /sites/{id}/water/summary?days=30`: litres, kg harvested and
  `litres_per_kg` over the window.
- `GET /sites/{id}/actuators/runtime?days=7`: hours each actuator was on,
  from commands the node acknowledged.
- Nodes whose heartbeat battery is at or below `LOW_BATTERY_PCT` get a
  `battery_low` audit entry, at most once a day.

## Integrations

### Webhooks — admin
`GET · POST /admin/webhooks`, `DELETE /admin/webhooks/{id}`. `POST` takes
an `https://` URL and returns the signing secret once. Every raised alert
is POSTed as

```json
{"event": "alert.raised", "at": "…", "data": {"alert_id": "…", "site": "…",
 "parameter": "ph", "value": 4.7, "band_min": 5.5, "band_max": 6.5, "severity": "warning"}}
```

with `X-VertiBottle-Signature: sha256=<HMAC-SHA256 of the raw body>`.
Verify it before trusting the payload.

### Personal API tokens
`POST /auth/tokens` with `{"name": "…", "days": 90}` (`days: null` never
expires) returns a `vbt_…` token once. Use it as a bearer token; it has your
permissions. It appears in `GET /auth/sessions` with its name and can be
revoked there.

### Reports
`GET /sites/{id}/report?month=YYYY-MM` (JSON) and `/report.csv`.
`GET /report?month=YYYY-MM`: every active site in the organisation with totals.
`GET /sites/{id}/report/crops?days=180`: per crop, seeds sown and germination,
plants and survival, kg harvested and per plant, kg sold, revenue and price per kg.
Spellings of a crop are grouped. Rates are null when there is nothing to divide by.

## Insight

| Endpoint | Purpose |
|---|---|
| `GET /readings/summary?site_id&hours` | Min/max/mean per parameter next to its band |
| `GET /readings/rollups?site_id&period=hour\|day&days` | Pre-aggregated series for long-range charts |
| `GET /analytics/alerts?days` | Alerts, acknowledgements, MTTA and MTTR per site |
| `GET /analytics/trends?site_id` | Drift rate per parameter and hours until the band edge |
| `GET · POST /sites/{id}/harvests`, `DELETE …/{harvest_id}` | Harvest log |
| `GET /sites/{id}/harvests/summary` | Yield totals per crop |
|  | Harvests take `waste_kg`, the part of `quantity_kg` that could not be used. Forecasts and yields count only usable produce; the season report shows `waste_kg` and `waste_percent` |
| `GET · POST /sites/{id}/batches`, `PATCH …/{batch_id}` | Planting batches with stage, expected harvest and yield |
| `GET · POST /sites/{id}/tasks`, `POST …/{task_id}/complete`, `DELETE …/{task_id}` | Maintenance tasks, optionally recurring |
| `GET · POST /sites/{id}/sales`, `DELETE …/{sale_id}` | Produce sold (amounts in XAF) |
| `GET · POST /sites/{id}/costs`, `DELETE …/{cost_id}` | Money spent, by category |
| `GET /sites/{id}/buyers?days=365` | Customers: sales, kg, money spent, last purchase and open orders; spellings of a name are grouped |
| `GET /sites/{id}/profit?days` | Revenue, costs, profit, revenue per crop, price per kg |
| `GET · POST /sites/{id}/stock`, `POST …/{item_id}/adjust`, `DELETE …/{item_id}` | Site inventory (nutrients, seeds, other) with reorder levels; doses of a stocked product are deducted automatically |
| `GET · POST /sites/{id}/nodes/{node_id}/calibrations` | Probe calibrations; the latest offset per parameter corrects ingested readings |
| `GET · POST /sites/{id}/dosings`, `DELETE …/{dosing_id}` | Nutrient dosing log |

## Devices

### POST /ingest — sensor node (`X-Device-Key`)
Batch of up to 200 readings from a physical node. Returns
`{"accepted": n, "rejected": [{"index": i, "reason": "…"}]}`.

### POST /ingest/heartbeat — sensor node (`X-Device-Key`)
Keeps the node online, records `battery_pct`, `rssi_dbm`, `firmware`, and
replies with queued switch commands.

### POST /ingest/commands/{id}/ack — sensor node
Confirms a switch command was carried out.

### Actuators — `/sites/{id}/actuators`
`GET` list · `POST` register (coordinator/admin) · `PUT /{aid}/schedule`
daily window · `POST /{aid}/switch` manual on/off with an override period ·
`GET · POST · DELETE /{aid}/rules` switch on alerts.

### POST · DELETE /sites/{id}/nodes/{node_id}/key — admin only
Issue/rotate (shown once) or revoke a node's device key.

The full device protocol, validation rules and an ESP32 example are in
[DEVICES.md](DEVICES.md).

## Alerts

### GET /alerts?site_id=…&active=true&limit=100&offset=0 — any
Alerts newest-first, each with its current lifecycle state and the
per-state timestamps. `active=true` filters to Watch / Alert Raised /
Notification Sent / Acknowledged.

### POST /alerts/{id}/ack — operator of that site, coordinator, admin
`operatorAcknowledgement`: moves Notification Sent → Acknowledged. 403 if an
operator tries another site's alert (business rule), 409 if the alert isn't
in an acknowledgeable state.

### POST /alerts/{id}/close — coordinator, admin
`closeAlert`: Resolved → Closed. 409 unless the alert is Resolved
(unacknowledged alerts close themselves via the timeout instead).

## Notifications

### GET /notifications?unread_only=true&limit=20&offset=0 — any
The dashboard banner feed: unread dashboard-channel notifications for the
current user. Coordinators/admins see all sites' banners. Each entry
carries the alert's structured facts (`site_name`, `parameter`,
`trigger_value`, `band_min`, `band_max`) alongside the stored `message`,
so the dashboard renders banners in the viewer's current UI language;
the stored `message` is the fixed-at-send-time record.

### POST /notifications/{id}/read — any
Marks a banner dismissed. 204.

### GET /notifications/outbox?channel=sms&limit=100&offset=0 — admin only
Every dispatched notification on every channel, including the exact
email/SMS/USSD text that *would* have been sent (`status: "simulated"`).
This is the dev panel data source.

## USSD

### POST /ussd — no auth token; identity = phone number
Emulates an aggregator webhook. The phone number must belong to a
registered operator (business rule: USSD sessions are tied to the SIM).
```json
{"phone": "+237650000002", "text": "3*1"}
```
`text` is the '*'-joined keypress history for the session ("" = just
dialed). → `{"message": "…", "end": false}`; `end: true` terminates the
session. Menu: 1 today's readings, 2 current alerts, 3 acknowledge
(then alert number — three presses total), 4 language, 0 exit. Screens are
clipped to 182 chars.

## Admin

### GET /admin/audit?action=…&site_id=…&limit=200&offset=0 — admin, coordinator
The append-only audit log, newest first. There is deliberately no write,
update or delete endpoint for audit entries.

### GET /admin/health — any
Node health (FR 8.2): last-seen timestamp and online flag per site.

### GET /admin/users — admin only
All users.

### POST /admin/users — admin only
Create an operator/user: username, password, name, role, optional site
assignment, phone, email, language (`en`/`fr`), preferred channel.

### PATCH /admin/users/{id} — admin only
Update site assignment, contacts, language, channel, or `active`
(deactivation instead of deletion, so audit history keeps its actor names).

### POST /admin/users/{id}/unlock — admin only
Clears a login lockout immediately. Audited as `user_unlocked`.

## Meta

### GET /api/v1/status — anyone
`{"ok": true, "timescaledb": false}` — liveness plus whether the
TimescaleDB extension was available at startup.

## Error shape

Every error has the same body:

```json
{"detail": "Site not found", "code": "not_found", "request_id": "6f1c…"}
```

`detail` is a message string, or for a 422 the list of field problems
(`[{"loc": ["query", "limit"], "msg": "…"}]`). `code` is stable and
machine-readable (`bad_request`, `unauthorized`, `forbidden`, `not_found`,
`conflict`, `validation_error`, `too_many_requests`, `internal_error`).
`request_id` matches the `X-Request-ID` response header and the server's
log lines; quote it when reporting a problem. Send your own
`X-Request-ID` (letters, digits, `._-`, up to 64 chars) to correlate
requests end to end.

Statuses used (401 bad/missing token, 403 wrong role or wrong site,
404 unknown id, 409 illegal state transition, 422 malformed body).

### Validation rules worth knowing

- Usernames: 3–64 characters, lowercase letters, digits, `_`, `.`, `-`.
- Passwords: 8–128 characters when an account is created.
- Phones are E.164 (`+237650000001`); languages are `en` or `fr`.
- Operator accounts (`school_operator`, `cb_operator`) must have a
  `site_id`; staff accounts must not.
- Threshold edits are checked against physical limits (pH 0–14, humidity
  0–100 %, temperatures −20–60 °C, the rest non-negative) and may never
  leave a band with `min > max`.
- USSD `text` accepts only keypad characters (`0-9`, `*`, `#`).
