# Configuration reference

All settings live in `backend/app/config.py` and can be overridden by
environment variables of the same name, or by a `.env` file in the
directory you launch from (`backend/` when using run.sh). Defaults are
chosen so that `./run.sh` works with zero configuration on a fresh
Postgres.app install.

| Variable | Default | What it does |
|---|---|---|
| `DATABASE_URL` | *(empty → auto)* | SQLAlchemy connection URL. When empty, resolves to `postgresql+pg8000://<your-macos-user>@localhost:5432/vertibottle`, which matches Postgres.app's trust setup. Set explicitly for Homebrew/remote Postgres, e.g. `postgresql+pg8000://user:pass@host:5432/vertibottle`. |
| `SIM_ENABLED` | `true` | Run the sensor simulator. Set `false` for an installation with only real hardware. Even when on, the simulator never writes for a node that has a device key, so demo and real sites can share one deployment. |
| `SIM_INTERVAL_SECONDS` | `10.0` | Seconds between simulator ticks. Real hardware samples every 5–30 min (FR 1.2); the compressed default keeps a demo visibly alive. Raise it to reduce data volume. |
| `SIM_DRIFT_PROBABILITY` | `0.005` | Per tick, per (site, parameter) chance that a drift episode starts. 0.005 ≈ one new excursion somewhere every ~5–6 ticks across 35 channels: enough for a demo alert within a couple of minutes without the whole board turning red. Set to `0` for a perfectly calm board, `0.02` for a stress demo. |
| `SIM_DRIFT_DURATION_TICKS` | `6` | How many ticks a drift episode lasts before the value recovers. At the default interval that's ~1 minute out of band — long enough to walk through Watch → Alert → acknowledge → Resolved. |
| `ALERT_ACK_TIMEOUT_SECONDS` | `600` | Alerts sitting in Notification Sent longer than this take the `timeoutExpired` shortcut to Closed. 10 minutes is demo-friendly; the SRS envisions an operator-configured window in production. |
| `NODE_OFFLINE_AFTER_SECONDS` | `120` | A node silent this long shows as offline (grey card, FR 8.2/NFR 2.2). The SRS says 60 min for real 15-min-cadence hardware; scaled to the compressed simulator cadence. Stop the backend and the cards go grey — that's this. |
| `NOTIFICATION_DAILY_LIMIT` | `20` | Max dispatches per channel per site per rolling 24 h (SRS business rule, protects SMS/USSD spend). Hitting the cap is itself audit-logged. |
| `PASSWORD_HASH_ITERATIONS` | `200000` | PBKDF2-SHA256 rounds for newly set passwords. The count is stored in each hash, so raising it never breaks existing logins; users pick up the new cost the next time their password is set. Only lower it for tests. |
| `TOKEN_TTL_HOURS` | `168` | How long a login token stays valid (one week). Expired tokens get a 401 and are deleted during the periodic housekeeping pass. `0` disables expiry. |
| `LOGIN_MAX_FAILURES` | `5` | Consecutive wrong passwords before an account is locked. |
| `LOGIN_LOCKOUT_MINUTES` | `15` | How long the lock lasts. Admins can clear it early with `POST /admin/users/{id}/unlock`. |
| `MAINTENANCE_INTERVAL_SECONDS` | `10` | How often the maintenance loop runs the alert-timeout sweep; every 50th pass also prunes old readings and expired tokens. Runs whether or not the simulator does. |
| `INGEST_MAX_CLOCK_SKEW_SECONDS` | `300` | How far in the future a device reading's timestamp may be before it is rejected as a broken node clock. |
| `ESCALATE_AFTER_SECONDS` | `300` | Unacknowledged alerts are escalated to coordinators after this long (0 disables). |
| `DIGEST_HOUR` | `7` | Local hour for the daily summary e-mail to coordinators (-1 disables). |
| `LOCAL_UTC_OFFSET_HOURS` | `1` | Farm local time offset, used for quiet hours. |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` | empty / `587` | Real e-mail delivery. Empty host keeps e-mail simulated. |
| `AT_USERNAME` / `AT_API_KEY` / `AT_SENDER_ID` / `AT_SANDBOX` | `sandbox` / empty | Real SMS through Africa's Talking. Empty key keeps SMS simulated. |
| `CALLBACK_TOKEN` | empty | Secret for provider callback URLs (SMS delivery receipts at `/api/v1/callbacks/sms-delivery?token=…`). Empty disables them. |
| `WEATHER_ENABLED` / `HEAT_WARNING_C` | `true` / `38` | Five-day forecasts from Open-Meteo for sites with coordinates; days at or above the heat threshold are flagged. |
| `SMS_TRANSPORT` | `sms` | Set to `whatsapp` to send phone alerts through the WhatsApp Cloud API instead of Africa's Talking. |
| `WA_TOKEN` / `WA_PHONE_ID` / `WA_TEMPLATE` | empty | WhatsApp Cloud API access token, sender phone-number id, and an optional approved template for messages outside the 24-hour window. |
| `OVERVIEW_CACHE_SECONDS` | `5` | Serve the site overview from memory for this long per organisation; `0` disables. |
| `NOTIFY_QUEUE` | `true` | Queue e-mail, SMS and USSD notifications and send them from the maintenance loop (every `MAINTENANCE_INTERVAL_SECONDS`). `false` sends inline. |
| `LOW_BATTERY_PCT` | `20` | Audit a node whose heartbeat battery is at or below this; `0` disables. |
| `LOG_FORMAT` | `text` | `text` for readable terminal lines, `json` for one JSON object per line (log collectors). Every line written while serving a request carries its request id. |
| `LOG_LEVEL` | `INFO` | Minimum level for the app's own loggers (`vertibottle.*`). One `vertibottle.access` line is written per API request. |
| `HOST` | `127.0.0.1` | Bind address (used by run.sh). Use `0.0.0.0` to demo to other devices on your network. |
| `PORT` | `8000` | HTTP port (used by run.sh). |

Example — calm simulation, fast timeout, alternative port:

```bash
SIM_DRIFT_PROBABILITY=0.002 ALERT_ACK_TIMEOUT_SECONDS=180 PORT=8010 ./run.sh
```

Frontend knobs (constants in `frontend/app.js` and `frontend/farm3d.js`, not
env vars, since they are static files):

- `POLL_MS = 30000` — the dashboard/chart poll interval from the SRS.
- The 3D digital twin refreshes on its own 10 s timer (`farm3d.js`),
  matching the simulator tick so fix animations track the data closely.

URL parameters (no configuration needed, useful for demos):
`?auto=<username>` auto-logs-in with the demo password, `?lang=en|fr`
forces the interface language.
