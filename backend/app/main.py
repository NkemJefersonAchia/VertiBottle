"""VertiBottle backend entry point.

Startup sequence (one command, per the deliverable requirement):
  1. create tables if missing (Alembic owns real migrations; create_all
     makes the first run frictionless),
  2. try to enable TimescaleDB (falls back silently — see database.py),
  3. seed the 5 pilot sites / 4 crops / demo users if the DB is empty,
  4. start the maintenance loop (alert timeouts, retention),
  5. start the sensor simulator (unless SIM_ENABLED=false) so the dashboard
     has live data within seconds of launching.

The frontend is plain static files served straight from FastAPI, so the
whole app is a single process on one port.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from . import errors, logging_setup, metrics, providers
from .config import settings
from .database import engine, session_scope, try_enable_timescale
from .maintenance import maintenance
from .models import Base
from .request_id import RequestIdMiddleware
from .routers import (
    actuators,
    admin,
    alerts,
    analytics,
    auth,
    batches,
    calibrations,
    callbacks,
    crops,
    dosings,
    equipment,
    finance,
    harvests,
    ingest,
    issues,
    labour,
    lessons,
    notes,
    notifications,
    orders,
    readings,
    recipes,
    reports,
    sites,
    stock,
    tasks,
    trays,
    ussd,
    water,
)
from .seed import seed
from .simulator import simulator

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: logging, tables, TimescaleDB if available, seed data, providers, and the
    background loops. Shutdown stops the loops.
    """
    logging_setup.configure(settings.LOG_FORMAT, settings.LOG_LEVEL)
    Base.metadata.create_all(engine)
    app.state.timescale = try_enable_timescale()
    db = session_scope()
    try:
        seed(db)
    finally:
        db.close()
    providers.configure_from_settings()
    maintenance.start()
    if settings.SIM_ENABLED:
        simulator.start()
    yield
    simulator.stop()
    maintenance.stop()


app = FastAPI(
    title="VertiBottle API",
    version="1.0",
    description=(
        "Sensor-based monitoring for hydroponic bottle farms. "
        "REST surface for the dashboard, USSD simulator and admin console. "
        "See docs/API.md for the written guide."
    ),
    lifespan=lifespan,
)

app.add_middleware(RequestIdMiddleware)
errors.install(app)

app.include_router(auth.router)
app.include_router(sites.router)
app.include_router(crops.router)
app.include_router(readings.router)
app.include_router(ingest.router)
app.include_router(analytics.router)
app.include_router(harvests.router)
app.include_router(batches.router)
app.include_router(tasks.router)
app.include_router(stock.router)
app.include_router(actuators.router)
app.include_router(finance.router)
app.include_router(reports.router)
app.include_router(reports.org_router)
app.include_router(water.router)
app.include_router(notes.router)
app.include_router(issues.router)
app.include_router(trays.router)
app.include_router(orders.router)
app.include_router(equipment.router)
app.include_router(labour.router)
app.include_router(recipes.router)
app.include_router(lessons.router)
app.include_router(calibrations.router)
app.include_router(dosings.router)
app.include_router(callbacks.router)
app.include_router(alerts.router)
app.include_router(notifications.router)
app.include_router(ussd.router)
app.include_router(admin.router)


@app.get("/api/v1/status", tags=["meta"])
def status():
    """Liveness probe + whether the TimescaleDB fallback is in effect.
    (timescaledb is None if the lifespan hasn't run, e.g. under TestClient.)"""
    return {"ok": True, "timescaledb": getattr(app.state, "timescale", None)}


@app.get("/api/v1/ready", tags=["meta"])
def ready():
    """Readiness probe: 200 only when the database answers."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse({"ready": False}, status_code=503)
    return {"ready": True}


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    """Prometheus scrape endpoint (text exposition format)."""
    db = session_scope()
    try:
        return PlainTextResponse(metrics.render(db), media_type="text/plain; version=0.0.4")
    finally:
        db.close()


class NoStaleCache(StaticFiles):
    """Static files with forced revalidation. Without this, browsers keep a
    heuristically-cached app.js across releases and users see stale UI
    against a newer API. ETags make the revalidation round-trip cheap."""

    def file_response(self, *args, **kwargs):
        """Serve static files with no-cache so a new deploy's app.js is picked up on the next
        load.
        """
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response


# Mounted last so /api/* wins routing; html=True serves index.html at /.
app.mount("/", NoStaleCache(directory=FRONTEND_DIR, html=True), name="frontend")
