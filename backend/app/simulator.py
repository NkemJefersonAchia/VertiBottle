"""Software sensor-node simulator.

Stands in for the real field layer (ESP32 + probes + MQTT): every tick it
produces one reading per parameter per site, writes it through the same
ingestion path a real MQTT subscriber would use, and lets the rule engine
evaluate it. From the backend's point of view a simulated reading is
indistinguishable from a hardware one — which is the point: the entire
pipeline (sense -> store -> evaluate -> alert -> notify) runs for real.

Realism model:
  - Each (site, parameter) has a slowly wandering baseline near the middle
    of its crop band plus gaussian noise, so charts look organic.
  - Air temperature and light follow a day curve (Far North afternoons are
    the documented danger window in the SRS problem statement).
  - Occasionally a channel enters a "drift episode": the value walks out of
    band for a few ticks, which is exactly what makes Watch -> Alert fire
    during a demo.

Alert-coupled physics (what makes acknowledgement matter):
  - While a channel has an alert in Alert Raised / Notification Sent, the
    value SUSTAINS out of band. A real problem does not fix itself while
    everyone ignores the alert — pre-acknowledgement auto-recovery would
    make the whole notification chain pointless in the demo.
  - Once the alert is Acknowledged, the channel enters a RECOVERY ramp:
    the value eases back toward the middle of the band over several ticks,
    modelling the operator's corrective action taking effect. When it
    re-enters the band, the rule engine flips the alert to Resolved
    (correctiveActionVerified) — so the fix the dashboard animates is the
    fix that is actually happening in the data.
  - Modes are derived from the alert table every tick, not from in-memory
    flags, so a backend restart mid-alert resumes the right behaviour.

Also runs the timeoutExpired sweep: alerts stuck in Notification Sent past
the acknowledgement window take the shortcut to Closed (state machine's
right-side edge).
"""

import asyncio
import logging
import math
import random

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .config import settings
from .database import session_scope
from .ingest import record_reading
from .models import Alert, AlertState, Parameter, Site, utcnow

log = logging.getLogger("vertibottle.simulator")

# Per-parameter noise scale (in parameter units) — roughly the sensor
# accuracy figures from SRS 3.2.
NOISE = {
    Parameter.ph: 0.05,
    Parameter.ec: 15.0,
    Parameter.water_temp: 0.2,
    Parameter.air_temp: 0.3,
    Parameter.humidity: 1.5,
    Parameter.water_level: 0.4,
    Parameter.light: 800.0,
}

# How far past the band edge a drift episode pushes, as a fraction of band width.
DRIFT_OVERSHOOT = 0.35

# Sustain mode: how fast the value settles onto its held out-of-band level.
SUSTAIN_EASE = 0.5

# Recovery mode: fraction of the distance back to band-centre covered per
# tick after acknowledgement. 0.25 ≈ visibly back in band within 4-6 ticks
# (under a minute at the default cadence) — long enough to watch, short
# enough for a live demo.
RECOVERY_PULL = 0.25


class ChannelSim:
    """Value generator for one (site, parameter) channel."""

    def __init__(self, band_min: float, band_max: float, param: Parameter):
        """Start the channel at a random baseline near the middle of its band, with no drift
        under way.
        """
        self.param = param
        self.band_min = band_min
        self.band_max = band_max
        mid = (band_min + band_max) / 2
        width = band_max - band_min
        self.baseline = random.uniform(mid - width * 0.15, mid + width * 0.15)
        self.drift_ticks_left = 0
        self.drift_direction = 1
        self.settle_ticks_left = 0

    def retarget(self, band_min: float, band_max: float) -> None:
        """Follow a threshold edit. The baseline keeps its relative position
        in the band, so a channel that was healthy stays healthy rather than
        suddenly sitting outside (or deep inside) the new band."""
        if (band_min, band_max) == (self.band_min, self.band_max):
            return
        old_width = self.band_max - self.band_min
        rel = (self.baseline - self.band_min) / old_width if old_width else 0.5
        self.band_min, self.band_max = band_min, band_max
        self.baseline = band_min + rel * (band_max - band_min)

    def _finish(self, value: float) -> float:
        """Apply physical floors (no negative lux, level, EC, humidity or pH;
        temperatures may go below zero) and round to two decimals."""
        if self.param is not Parameter.water_temp and self.param is not Parameter.air_temp:
            value = max(value, 0.0)
        return round(value, 2)

    def sustain_value(self, direction: int) -> float:
        """Hold the value out of band (unacknowledged raised alert). The
        baseline eases onto a level past the band edge and sits there."""
        width = self.band_max - self.band_min
        edge = self.band_max if direction > 0 else self.band_min
        target = edge + direction * width * DRIFT_OVERSHOOT
        self.drift_ticks_left = 0
        self.baseline += (target - self.baseline) * SUSTAIN_EASE
        return self._finish(self.baseline + random.gauss(0, NOISE[self.param]))

    def recover_value(self) -> float:
        """Ramp back toward band centre (acknowledged alert: the operator's
        corrective action is taking effect)."""
        mid = (self.band_min + self.band_max) / 2
        self.drift_ticks_left = 0
        # The alert resolves on the FIRST in-band reading, which happens
        # while the baseline is still near the band edge. Without a settling
        # tail, normal mode's seasonal swing (up to ±0.35×width for light)
        # would immediately push the channel back out and re-raise the alert
        # it just resolved — observed live before this existed.
        self.settle_ticks_left = 6
        self.baseline += (mid - self.baseline) * RECOVERY_PULL
        return self._finish(self.baseline + random.gauss(0, NOISE[self.param]))

    def next_value(self, tick: int) -> float:
        """The channel's next reading for this tick."""
        # Post-recovery settling: keep easing to band centre with seasonal
        # and drift suppressed, so the hand-back to normal mode starts from
        # the middle of the band instead of the edge it recovered across.
        if self.settle_ticks_left > 0:
            self.settle_ticks_left -= 1
            mid = (self.band_min + self.band_max) / 2
            self.baseline += (mid - self.baseline) * RECOVERY_PULL
            return self._finish(self.baseline + random.gauss(0, NOISE[self.param]))

        width = self.band_max - self.band_min

        # Day curve for the outdoor-ish parameters. One simulated "day" is
        # compressed into 180 ticks so a demo session sees rise and fall.
        day_phase = math.sin(2 * math.pi * (tick % 180) / 180)
        seasonal = 0.0
        if self.param is Parameter.air_temp:
            seasonal = day_phase * width * 0.25
        elif self.param is Parameter.light:
            seasonal = day_phase * width * 0.35
        elif self.param is Parameter.humidity:
            seasonal = -day_phase * width * 0.2  # dry afternoons

        # Maybe start a drift episode.
        if self.drift_ticks_left == 0 and random.random() < settings.SIM_DRIFT_PROBABILITY:
            self.drift_ticks_left = settings.SIM_DRIFT_DURATION_TICKS
            self.drift_direction = random.choice([-1, 1])

        drift = 0.0
        if self.drift_ticks_left > 0:
            # Push past the band edge; strongest mid-episode.
            progress = 1 - abs(self.drift_ticks_left - settings.SIM_DRIFT_DURATION_TICKS / 2) / (
                settings.SIM_DRIFT_DURATION_TICKS / 2
            )
            edge = self.band_max if self.drift_direction > 0 else self.band_min
            target = edge + self.drift_direction * width * DRIFT_OVERSHOOT
            drift = (target - self.baseline) * max(progress, 0.55)
            self.drift_ticks_left -= 1

        # The baseline itself wanders a little.
        self.baseline += random.gauss(0, NOISE[self.param] * 0.2)
        mid = (self.band_min + self.band_max) / 2
        self.baseline += (mid - self.baseline) * 0.02  # gentle pull back to centre

        value = self.baseline + seasonal + drift + random.gauss(0, NOISE[self.param])
        return self._finish(value)


class Simulator:
    """Writes plausible readings for nodes that have no real hardware."""
    def __init__(self) -> None:
        self.channels: dict[tuple[str, str], ChannelSim] = {}
        self._sustained: set[tuple[str, str]] = set()
        self.tick = 0
        self._task: asyncio.Task | None = None

    def _ensure_channels(self, db: Session, sites: list[Site]) -> None:
        """Create a simulated channel for every site and parameter that lacks one, and follow
        band changes on existing ones.
        """
        for site in sites:
            for param in Parameter:
                key = (site.id, param.value)
                lo, hi = site.band(param)
                if key not in self.channels:
                    self.channels[key] = ChannelSim(lo, hi, param)
                else:
                    self.channels[key].retarget(lo, hi)

    def _alert_modes(self, db: Session) -> dict[tuple[str, str], tuple[str, int]]:
        """Map (site_id, parameter) -> ("sustain"|"recover", direction).
        Derived from the alert table so behaviour survives restarts:
        raised-but-unacknowledged alerts sustain, acknowledged ones recover."""
        rows = db.scalars(
            select(Alert).where(Alert.state.in_((
                AlertState.alert_raised,
                AlertState.notification_sent,
                AlertState.acknowledged,
            )))
        ).all()
        modes: dict[tuple[str, str], tuple[str, int]] = {}
        for a in rows:
            direction = 1 if a.trigger_value > a.band_max else -1
            mode = "recover" if a.state is AlertState.acknowledged else "sustain"
            modes[(a.site_id, a.parameter.value)] = (mode, direction)
        return modes

    def step(self, db: Session) -> int:
        """One simulation tick: emit readings for every simulated site
        through the shared ingestion path. Returns readings written.
        Timeouts and retention are app/maintenance.py's job."""
        sites = db.scalars(
            select(Site).where(Site.active.is_(True)).options(
                selectinload(Site.crop_profile),
                selectinload(Site.threshold_overrides),
                selectinload(Site.sensor_nodes),
                selectinload(Site.operators),
            )
        ).all()
        self._ensure_channels(db, sites)
        alert_modes = self._alert_modes(db)
        # A channel that was sustaining an alert last tick and now has no
        # alert at all was closed without an acknowledgement (timeout, site
        # admin). There is no recovery ramp for it, so reset it toward band
        # centre; otherwise it sits out of band and re-raises forever.
        for key in self._sustained - alert_modes.keys():
            channel = self.channels.get(key)
            if channel:
                channel.baseline = (channel.band_min + channel.band_max) / 2
                channel.drift_ticks_left = 0
        self._sustained = {k for k, (mode, _) in alert_modes.items() if mode == "sustain"}
        written = 0

        for site in sites:
            node = site.sensor_node
            # A node with a device key is real hardware posting through the
            # ingest API; inventing readings for it would mix fake data into
            # a real farm's history and alerts.
            if node is None or node.key_hash is not None:
                continue
            node.last_seen = utcnow()
            for param in Parameter:
                sim = self.channels[(site.id, param.value)]
                mode = alert_modes.get((site.id, param.value))
                if mode is None:
                    value = sim.next_value(self.tick)
                elif mode[0] == "recover":
                    value = sim.recover_value()
                else:
                    value = sim.sustain_value(mode[1])
                record_reading(db, site, node, param, value)
                written += 1

        self._carry_out_commands(db, sites)
        self.tick += 1
        return written

    def _carry_out_commands(self, db: Session, sites: list[Site]) -> None:
        """Simulated nodes act on their queued switch commands at once, as
        real firmware would on its next heartbeat."""
        from .models import Actuator, Command

        node_ids = [s.sensor_node.id for s in sites
                    if s.sensor_node is not None and s.sensor_node.key_hash is None]
        if not node_ids:
            return
        now = utcnow()
        for cmd in db.scalars(select(Command).where(Command.node_id.in_(node_ids),
                                                    Command.acked_at.is_(None))):
            cmd.delivered_at = cmd.delivered_at or now
            cmd.acked_at = now
            db.get(Actuator, cmd.actuator_id).state = cmd.turn_on

    async def run(self) -> None:
        """Produce readings every SIM_INTERVAL_SECONDS until cancelled."""
        # The feed must survive a single bad tick. Managed Postgres (e.g.
        # Render) drops idle connections and renegotiates TLS, so an
        # occasional commit fails; re-raising here would kill the task
        # permanently and the dashboard would silently stop updating (no new
        # readings, no alerts to acknowledge). Instead we log, roll back, and
        # keep going, with a short backoff so a persistent fault can't
        # hot-loop. pool_pre_ping on the engine recycles stale connections.
        consecutive_errors = 0
        while True:
            db = session_scope()
            try:
                self.step(db)
                db.commit()
                consecutive_errors = 0
            except asyncio.CancelledError:
                db.rollback()
                raise  # shutdown: let cancellation propagate
            except Exception:
                db.rollback()
                consecutive_errors += 1
                log.warning("simulator tick failed (%d in a row); continuing",
                            consecutive_errors, exc_info=True)
            finally:
                db.close()
            delay = settings.SIM_INTERVAL_SECONDS
            if consecutive_errors:
                # back off in multiples of the normal cadence (so it scales
                # with the configured interval), capped at 30s
                delay = min(30.0, settings.SIM_INTERVAL_SECONDS * (1 + 2 * consecutive_errors))
            await asyncio.sleep(delay)

    def start(self) -> None:
        """Start the simulator as a background task."""
        self._task = asyncio.create_task(self.run())

    def stop(self) -> None:
        """Cancel the simulator task, if running."""
        if self._task:
            self._task.cancel()
            self._task = None


simulator = Simulator()
