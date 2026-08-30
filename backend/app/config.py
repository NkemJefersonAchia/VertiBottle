"""Application configuration.

Every setting can be overridden with an environment variable of the same
name (or via a .env file in the project root). See docs/CONFIG.md for the
full reference.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every setting, read from the environment or a .env file."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # PostgreSQL connection.
    #  - Local dev (empty): Postgres.app default — current macOS user, no
    #    password, pg8000 driver (pure Python, works on the dev machine's
    #    Python 3.14 where psycopg has no wheels).
    #  - Production (set by the host, e.g. Render): a bare
    #    "postgresql://user:pass@host/db" URL. We normalise it below to pick
    #    an installed driver (psycopg on Linux, pg8000 as fallback) and to
    #    require TLS for any non-local host.
    DATABASE_URL: str = ""

    @staticmethod
    def _driver() -> str:
        """The SQLAlchemy Postgres driver to use: psycopg when it is installed (production on
        Linux), otherwise the pure-Python pg8000.
        """
        try:
            import psycopg  # noqa: F401
            return "psycopg"
        except Exception:
            return "pg8000"

    def resolved_database_url(self) -> str:
        """DATABASE_URL rewritten for SQLAlchemy: a bare postgres:// URL gets the installed driver
        and TLS for remote hosts; empty means a local database named after the OS user.
        """
        raw = self.DATABASE_URL
        if not raw:
            import getpass
            return f"postgresql+pg8000://{getpass.getuser()}@localhost:5432/vertibottle"

        scheme, sep, rest = raw.partition("://")
        if not sep:
            return raw  # not a URL we recognise; hand it through untouched
        if scheme not in ("postgres", "postgresql") and not scheme.startswith("postgresql+"):
            return raw  # sqlite:// and friends: nothing to normalise
        # Add a driver if the host gave us a bare postgres/postgresql scheme.
        if "+" not in scheme:
            driver = self._driver()
            raw = f"postgresql+{driver}://{rest}"
            scheme = f"postgresql+{driver}"
        # Managed Postgres requires TLS; psycopg reads sslmode from the URL.
        is_local = "@localhost" in raw or "@127.0.0.1" in raw
        if "psycopg" in scheme and "sslmode=" not in raw and not is_local:
            raw += ("&" if "?" in raw else "?") + "sslmode=require"
        return raw

    # Turn the sensor simulator off for an installation that only has real
    # hardware. With it on, it still never touches nodes that have a device
    # key, so demo sites and real sites can share one deployment.
    SIM_ENABLED: bool = True

    # Simulator cadence. Real hardware samples air params every 5 min and
    # water quality every 15 min (FR 1.2); we compress that to a few seconds
    # so the demo dashboard is visibly alive.
    SIM_INTERVAL_SECONDS: float = 10.0

    # Probability per tick that a healthy site/parameter starts drifting out
    # of its crop band. Tuned so an alert fires within the first couple of
    # minutes of a demo without the whole board turning red.
    SIM_DRIFT_PROBABILITY: float = 0.005

    # How many ticks a drift episode lasts before the value recovers.
    SIM_DRIFT_DURATION_TICKS: int = 6

    # Alerts in Notification Sent that receive no acknowledgement within this
    # window take the timeoutExpired shortcut straight to Closed (SRS state
    # machine, Appendix B diagram 4).
    ALERT_ACK_TIMEOUT_SECONDS: int = 600

    # A node silent for longer than this is shown as offline (NFR 2.2 says
    # 60 minutes for real hardware; scaled down so it is demoable).
    NODE_OFFLINE_AFTER_SECONDS: int = 120

    # SRS business rule: max notification dispatches per channel per site per day.
    NOTIFICATION_DAILY_LIMIT: int = 20

    # Retention window for raw readings and their per-reading audit rows. The
    # simulator periodically prunes anything older, so the readings table stays
    # small and dashboard/chart queries stay fast on a long-running deploy.
    # Set to 0 to disable pruning (keep everything). Charts request up to 24h.
    RETENTION_HOURS: int = 48

    # PBKDF2 rounds for new password hashes. The count is stored inside each
    # hash, so raising it later only affects passwords set after the change
    # and existing logins keep working. The test suite lowers it to keep
    # hundreds of logins fast.
    PASSWORD_HASH_ITERATIONS: int = 200_000

    # Bearer tokens older than this are refused and the user has to log in
    # again. A week suits a shared school tablet that is used daily; set 0
    # to never expire (only sensible for a local demo).
    TOKEN_TTL_HOURS: int = 24 * 7

    # Brute-force protection: after this many consecutive wrong passwords an
    # account is locked for LOGIN_LOCKOUT_MINUTES. A successful login resets
    # the count; an admin can also unlock early.
    LOGIN_MAX_FAILURES: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # How often the maintenance loop runs the alert-timeout sweep (and, every
    # 50th pass, retention pruning and token cleanup).
    MAINTENANCE_INTERVAL_SECONDS: float = 10.0

    # Device ingestion: how far ahead of server time a reading's timestamp
    # may be before it is treated as a node with a broken clock.
    INGEST_MAX_CLOCK_SKEW_SECONDS: int = 300

    # Escalate an unacknowledged alert to coordinators after this long
    # (0 disables). Should be shorter than ALERT_ACK_TIMEOUT_SECONDS.
    ESCALATE_AFTER_SECONDS: int = 300

    # Local hour to send the daily digest e-mail (-1 disables).
    DIGEST_HOUR: int = 7

    # Farm local time relative to UTC, for quiet hours (Cameroon is UTC+1).
    LOCAL_UTC_OFFSET_HOURS: int = 1

    # Outbound e-mail. Leave SMTP_HOST empty to keep e-mail simulated.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "alerts@vertibottle.local"

    # SMS through Africa's Talking. Leave AT_API_KEY empty to keep SMS simulated.
    AT_USERNAME: str = "sandbox"
    AT_API_KEY: str = ""
    AT_SENDER_ID: str = ""
    AT_SANDBOX: bool = True

    # Send phone alerts over WhatsApp instead of SMS ("sms" or "whatsapp").
    SMS_TRANSPORT: str = "sms"
    WA_TOKEN: str = ""
    WA_PHONE_ID: str = ""
    WA_TEMPLATE: str = ""

    # Shared secret in provider callback URLs (delivery receipts). Empty
    # disables the callbacks.
    CALLBACK_TOKEN: str = ""

    # Weather forecasts from Open-Meteo for sites with coordinates.
    WEATHER_ENABLED: bool = True
    HEAT_WARNING_C: float = 38.0

    # The overview is polled by every open dashboard; serve it from memory
    # for this many seconds. 0 disables the cache.
    OVERVIEW_CACHE_SECONDS: float = 5.0

    # Queue e-mail/SMS/USSD and send them from the maintenance loop instead
    # of inside the request that raised the alert.
    NOTIFY_QUEUE: bool = True

    # Audit a node whose heartbeat battery is at or below this (0 = off).
    LOW_BATTERY_PCT: float = 20.0

    # Logging: "text" for a terminal, "json" for a log collector.
    LOG_FORMAT: str = "text"
    LOG_LEVEL: str = "INFO"

    # Bind address for uvicorn (used by run.sh).
    HOST: str = "127.0.0.1"
    PORT: int = 8000


settings = Settings()
