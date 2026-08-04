"""The maintenance loop runs independently of the simulator."""

import asyncio
import contextlib

from app import maintenance
from app.config import settings


def test_loop_survives_a_failing_pass(SessionFactory, seeded_db, monkeypatch):
    monkeypatch.setattr(maintenance, "session_scope", lambda: SessionFactory())
    monkeypatch.setattr(settings, "MAINTENANCE_INTERVAL_SECONDS", 0.01)
    loop = maintenance.Maintenance()
    real = loop.run_once
    calls = {"n": 0}

    def flaky(db):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient DB blip")
        real(db)

    monkeypatch.setattr(loop, "run_once", flaky)

    async def drive():
        task = asyncio.create_task(loop.run())
        for _ in range(500):
            if calls["n"] >= 3:
                break
            await asyncio.sleep(0.01)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(drive())
    assert calls["n"] >= 3 and loop.passes >= 2


def test_housekeeping_only_on_every_nth_pass(seeded_db, monkeypatch):
    runs = []
    monkeypatch.setattr(maintenance, "housekeeping", lambda db: runs.append(1))
    loop = maintenance.Maintenance()
    for _ in range(maintenance.HOUSEKEEPING_EVERY + 1):
        loop.run_once(seeded_db)
    assert len(runs) == 2  # pass 0 and pass HOUSEKEEPING_EVERY
