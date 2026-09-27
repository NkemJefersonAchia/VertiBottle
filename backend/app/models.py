"""SQLAlchemy models.

These mirror the SRS Appendix B class diagram. One deliberate divergence:
the diagram models Operator/Administrator/ProgrammeCoordinator/Agronomist
as subclasses of User. In the database we use a single `users` table with a
`role` column instead of joined-table inheritance — the subclasses carry no
extra persistent state, only behaviour, so separate tables would add joins
for nothing. docs/ARCHITECTURE.md records this and the other divergences.
"""

import enum
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, object_session, relationship


def utcnow() -> datetime:
    """The current time as timezone-aware UTC. Use it everywhere instead of datetime.now()."""
    return datetime.now(UTC)


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalise a DB-loaded timestamp to timezone-aware UTC.

    PostgreSQL returns aware datetimes for TIMESTAMPTZ columns, but SQLite
    (used by the test suite) returns naive ones; arithmetic against
    utcnow() must not depend on which backend is underneath."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def new_id() -> str:
    """A random UUID4 string for primary keys."""
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    """Base class for every table."""
    pass


class Role(enum.StrEnum):
    """What a user is allowed to do."""
    school_operator = "school_operator"
    cb_operator = "cb_operator"
    coordinator = "coordinator"
    agronomist = "agronomist"
    admin = "admin"


class SiteType(enum.StrEnum):
    """Whether a site is a school or a community farm."""
    school = "school"
    community = "community"


class Parameter(enum.StrEnum):
    """What a sensor measures."""
    ph = "ph"
    ec = "ec"
    water_temp = "water_temp"
    air_temp = "air_temp"
    humidity = "humidity"
    water_level = "water_level"
    light = "light"


class AlertState(enum.StrEnum):
    # Full lifecycle from the SRS state machine diagram. `normal` never
    # appears on a persisted Alert row (no alert exists while readings are
    # in band); it exists here so the state machine module can name it.
    """Where an alert is in its lifecycle."""
    normal = "normal"
    watch = "watch"
    alert_raised = "alert_raised"
    notification_sent = "notification_sent"
    acknowledged = "acknowledged"
    resolved = "resolved"
    closed = "closed"


class Channel(enum.StrEnum):
    """How a notification reaches someone."""
    dashboard = "dashboard"
    email = "email"
    sms = "sms"
    ussd = "ussd"


class Organisation(Base):
    """A farm network: an NGO programme, a cooperative, a single farm owner.
    Sites and users belong to exactly one organisation, and nobody can see
    or change anything outside their own."""

    __tablename__ = "organisations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class User(Base):
    """A person who signs in: operator, coordinator, agronomist or admin."""
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    name: Mapped[str] = mapped_column(String(128))
    role: Mapped[Role] = mapped_column(Enum(Role))
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    language: Mapped[str] = mapped_column(String(2), default="en")  # en | fr
    preferred_channel: Mapped[Channel] = mapped_column(Enum(Channel), default=Channel.dashboard)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Login lockout bookkeeping (see LOGIN_MAX_FAILURES).
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Quiet hours (local hour of day, 0-23). Warning-level SMS/e-mail are
    # held back between start and end; critical alerts always go out.
    quiet_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quiet_end: Mapped[int | None] = mapped_column(Integer, nullable=True)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), index=True)
    organisation: Mapped[Organisation] = relationship()

    site_id: Mapped[str | None] = mapped_column(
        ForeignKey("sites.id"), nullable=True
    )  # operators are assigned to one site; staff roles have none
    site: Mapped["Site | None"] = relationship(back_populates="operators")


class AuthToken(Base):
    """Opaque bearer tokens. Deliberately simple — the SRS-level auth
    (bcrypt cost 12, 2FA for admins) is out of scope for the demo, but the
    role checks behind these tokens are enforced at the API layer for real."""

    __tablename__ = "auth_tokens"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Personal API tokens have a name and their own expiry (instead of
    # TOKEN_TTL_HOURS); sign-in sessions leave both empty.
    name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship()


class CropProfile(Base):
    """Target bands for a crop. Profiles with no organisation are the
    built-in library every tenant can use but nobody can edit; a tenant's
    own profiles are private to it and its coordinators manage them."""

    __tablename__ = "crop_profiles"
    __table_args__ = (
        UniqueConstraint("organisation_id", "crop_name", name="uq_crop_profiles_org_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    crop_name: Mapped[str] = mapped_column(String(64))
    organisation_id: Mapped[str | None] = mapped_column(
        ForeignKey("organisations.id"), nullable=True, index=True)
    # Target bands per parameter. Readings outside [min, max] are out-of-band.
    ph_min: Mapped[float] = mapped_column(Float)
    ph_max: Mapped[float] = mapped_column(Float)
    ec_min: Mapped[float] = mapped_column(Float)      # µS/cm
    ec_max: Mapped[float] = mapped_column(Float)
    water_temp_min: Mapped[float] = mapped_column(Float)  # °C
    water_temp_max: Mapped[float] = mapped_column(Float)
    air_temp_min: Mapped[float] = mapped_column(Float)    # °C
    air_temp_max: Mapped[float] = mapped_column(Float)
    humidity_min: Mapped[float] = mapped_column(Float)    # %RH
    humidity_max: Mapped[float] = mapped_column(Float)
    water_level_min: Mapped[float] = mapped_column(Float)  # cm from sensor: lower = fuller
    water_level_max: Mapped[float] = mapped_column(Float)
    light_min: Mapped[float] = mapped_column(Float)        # lux
    light_max: Mapped[float] = mapped_column(Float)

    def band(self, parameter: "Parameter") -> tuple[float, float]:
        p = parameter.value
        return getattr(self, f"{p}_min"), getattr(self, f"{p}_max")


# Young plants burn at full-strength nutrient: run the EC band at a fraction
# of the crop profile's while the youngest batch is still small. Explicit
# site overrides always win.
EC_STAGE_FACTOR = {"seedling": 0.5, "vegetative": 0.8}


class Site(Base):
    """A farm, with its crop, nodes, operators and any band overrides."""
    __tablename__ = "sites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(128))
    site_type: Mapped[SiteType] = mapped_column(Enum(SiteType))
    location: Mapped[str] = mapped_column(String(128))
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    # Soft delete: a closed-down farm keeps its readings, alerts and audit
    # trail but stops being simulated, evaluated and shown by default.
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Maintenance mode: while set and in the future, out-of-band readings
    # start no new alerts (reservoir cleaning, probe calibration).
    alerts_paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                                 nullable=True)
    crop_profile_id: Mapped[str] = mapped_column(ForeignKey("crop_profiles.id"))
    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), index=True)

    crop_profile: Mapped[CropProfile] = relationship()
    organisation: Mapped[Organisation] = relationship()
    sensor_nodes: Mapped[list["SensorNode"]] = relationship(
        back_populates="site", order_by="SensorNode.created_at")
    operators: Mapped[list[User]] = relationship(back_populates="site")
    alerts: Mapped[list["Alert"]] = relationship(back_populates="site")
    threshold_overrides: Mapped[list["SiteThreshold"]] = relationship(
        cascade="all, delete-orphan")

    @property
    def sensor_node(self) -> "SensorNode | None":
        """The site's primary node (the first registered one). Sites start
        with exactly one; extra nodes are added for bigger installations."""
        return self.sensor_nodes[0] if self.sensor_nodes else None

    @property
    def last_seen(self) -> datetime | None:
        """Most recent contact from any of the site's nodes."""
        seen = [ensure_utc(n.last_seen) for n in self.sensor_nodes if n.last_seen]
        return max(seen) if seen else None

    def band(self, parameter: Parameter) -> tuple[float, float]:
        """Effective band: the site's override if it has one, otherwise the
        crop profile's."""
        for o in self.threshold_overrides:
            if o.parameter == parameter:
                return o.band_min, o.band_max
        lo, hi = self.crop_profile.band(parameter)
        if parameter == Parameter.ec:
            factor = EC_STAGE_FACTOR.get(self.youngest_stage() or "", 1.0)
            lo, hi = round(lo * factor, 1), round(hi * factor, 1)
        return lo, hi

    @property
    def alerts_paused(self) -> bool:
        return self.alerts_paused_until is not None and \
            ensure_utc(self.alerts_paused_until) > utcnow()

    def youngest_stage(self) -> str | None:
        """Growth stage of the most recently planted growing batch, which
        sets the feed strength the whole system should run at."""
        db = object_session(self)
        if db is None:
            return None
        batch = db.query(Batch).filter(Batch.site_id == self.id, Batch.status == "growing") \
            .order_by(Batch.planted_on.desc()).first()
        return batch.stage if batch else None


class SiteThreshold(Base):
    """A per-site override of one parameter's band. Where none exists the
    site uses its crop profile's band, so crop defaults stay shared while
    one greenhouse can still run, say, a slightly wider humidity band."""

    __tablename__ = "site_thresholds"

    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), primary_key=True)
    parameter: Mapped[Parameter] = mapped_column(Enum(Parameter), primary_key=True)
    band_min: Mapped[float] = mapped_column(Float)
    band_max: Mapped[float] = mapped_column(Float)


class SensorNode(Base):
    """A device at a site that sends readings and runs equipment."""
    __tablename__ = "sensor_nodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    label: Mapped[str] = mapped_column(String(64), default="Main node",
                                       server_default="Main node")
    connectivity: Mapped[str] = mapped_column(String(16), default="wifi")  # wifi | gsm
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 server_default=func.now())
    # Device credential. Only a SHA-256 of the key is stored (the key is 32
    # random bytes, so a slow hash adds nothing); the prefix lets an admin
    # tell keys apart without ever seeing one again.
    key_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    key_prefix: Mapped[str | None] = mapped_column(String(12), nullable=True)
    key_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                            nullable=True)
    # Last self-reported device telemetry (heartbeat endpoint).
    battery_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    rssi_dbm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    firmware: Mapped[str | None] = mapped_column(String(32), nullable=True)

    site: Mapped[Site] = relationship(back_populates="sensor_nodes")


class Reading(Base):
    """Time-series table. In production this is a TimescaleDB hypertable
    partitioned on ts; without the extension the composite index below
    serves the same per-site range queries."""

    __tablename__ = "readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"))
    node_id: Mapped[str] = mapped_column(ForeignKey("sensor_nodes.id"))
    parameter: Mapped[Parameter] = mapped_column(Enum(Parameter))
    value: Mapped[float] = mapped_column(Float)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    __table_args__ = (Index("ix_readings_site_param_ts", "site_id", "parameter", "ts"),)


class ReadingRollup(Base):
    """Pre-aggregated readings per hour or day. Raw readings are pruned after
    RETENTION_HOURS; rollups are kept much longer, so a season-long chart
    reads a few hundred rows instead of hundreds of thousands."""

    __tablename__ = "reading_rollups"

    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), primary_key=True)
    parameter: Mapped[Parameter] = mapped_column(Enum(Parameter), primary_key=True)
    period: Mapped[str] = mapped_column(String(4), primary_key=True)  # "hour" | "day"
    bucket: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
    min: Mapped[float] = mapped_column(Float)
    max: Mapped[float] = mapped_column(Float)
    mean: Mapped[float] = mapped_column(Float)


class Batch(Base):
    """One planting: a crop sown at a site on a date, followed to harvest."""

    __tablename__ = "batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    crop_name: Mapped[str] = mapped_column(String(64))
    planted_on: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    plants: Mapped[int] = mapped_column(Integer)
    days_to_harvest: Mapped[int] = mapped_column(Integer, default=45)
    status: Mapped[str] = mapped_column(String(16), default="growing")  # growing|harvested|failed
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    @property
    def expected_harvest(self) -> datetime:
        return ensure_utc(self.planted_on) + timedelta(days=self.days_to_harvest)

    @property
    def stage(self) -> str:
        """seedling for the first quarter of the cycle, vegetative to three
        quarters, then mature (ready to harvest at the end)."""
        if self.status != "growing":
            return self.status
        progress = (utcnow() - ensure_utc(self.planted_on)) / timedelta(days=self.days_to_harvest)
        if progress < 0.25:
            return "seedling"
        if progress < 0.75:
            return "vegetative"
        return "mature" if progress < 1 else "ready"


class PlantLoss(Base):
    """Plants in a batch that died or were pulled out before harvest."""

    __tablename__ = "plant_losses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id"), index=True)
    plants: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lost_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class SeedTray(Base):
    """Seeds sown in the nursery, followed until the seedlings are planted out."""

    __tablename__ = "seed_trays"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    crop_name: Mapped[str] = mapped_column(String(64))
    seeds: Mapped[int] = mapped_column(Integer)
    sown_on: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    days_to_transplant: Mapped[int] = mapped_column(Integer, default=14)
    germinated: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = not counted
    transplanted: Mapped[int] = mapped_column(Integer, default=0)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sown_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    @property
    def ready_on(self) -> datetime:
        """The day the seedlings should be big enough to plant out."""
        return ensure_utc(self.sown_on) + timedelta(days=self.days_to_transplant)

    @property
    def germination_percent(self) -> float | None:
        """The share of seeds that came up, or None before they are counted."""
        return None if self.germinated is None else round(self.germinated * 100 / self.seeds, 1)

    @property
    def seedlings_left(self) -> int:
        """Seedlings that came up and have not been planted out; 0 once the tray is closed."""
        return 0 if self.closed_at else (self.germinated or 0) - self.transplanted


class Task(Base):
    """A recurring chore at a site: clean the reservoir every 14 days,
    calibrate the pH probe monthly..."""

    __tablename__ = "tasks"
    __table_args__ = (Index("ix_tasks_open_due", "done", "due_on"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    every_days: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = one-off
    due_on: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    assigned_to: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    last_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Calibration(Base):
    """A probe calibration: when, which parameter, and the measured offset."""

    __tablename__ = "calibrations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    node_id: Mapped[str] = mapped_column(ForeignKey("sensor_nodes.id"), index=True)
    parameter: Mapped[Parameter] = mapped_column(Enum(Parameter))
    reference_value: Mapped[float] = mapped_column(Float)
    measured_value: Mapped[float] = mapped_column(Float)
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    done_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    @property
    def offset(self) -> float:
        """What to add to this probe's raw values: the reference solution's value minus what the
        probe read.
        """
        return round(self.reference_value - self.measured_value, 4)


class StockItem(Base):
    """Supplies kept at a site: nutrient concentrate, pH down, seeds..."""

    __tablename__ = "stock_items"
    __table_args__ = (UniqueConstraint("site_id", "name", name="uq_stock_site_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16), default="nutrient")  # nutrient|seed|other
    unit: Mapped[str] = mapped_column(String(8), default="ml")
    quantity: Mapped[float] = mapped_column(Float, default=0)
    reorder_level: Mapped[float] = mapped_column(Float, default=0)
    low_flagged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def low(self) -> bool:
        """True when the quantity is at or below the reorder level."""
        return self.quantity <= self.reorder_level


class Actuator(Base):
    """Something a node can switch: a pump, valve, grow light or fan relay."""

    __tablename__ = "actuators"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    node_id: Mapped[str] = mapped_column(ForeignKey("sensor_nodes.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # pump|valve|light|fan
    label: Mapped[str] = mapped_column(String(64))
    channel: Mapped[int] = mapped_column(Integer, default=0)  # relay number on the node
    state: Mapped[bool] = mapped_column(Boolean, default=False)  # last state the node confirmed
    # Daily on/off window in minutes after local midnight; None = no schedule.
    schedule_on: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schedule_off: Mapped[int | None] = mapped_column(Integer, nullable=True)
    override_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                            nullable=True)

    node: Mapped["SensorNode"] = relationship()


class ActuatorRule(Base):
    """'When pH goes high, turn the dosing pump on': switch an actuator
    automatically when an alert on a parameter is raised."""

    __tablename__ = "actuator_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actuator_id: Mapped[str] = mapped_column(ForeignKey("actuators.id"), index=True)
    parameter: Mapped[Parameter] = mapped_column(Enum(Parameter))
    when: Mapped[str] = mapped_column(String(4))  # low|high
    turn_on: Mapped[bool] = mapped_column(Boolean, default=True)


class Command(Base):
    """A switch instruction queued for a node, delivered with its next
    heartbeat and acknowledged once carried out."""

    __tablename__ = "commands"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    node_id: Mapped[str] = mapped_column(ForeignKey("sensor_nodes.id"), index=True)
    actuator_id: Mapped[str] = mapped_column(ForeignKey("actuators.id"))
    turn_on: Mapped[bool] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(16))  # manual|schedule|rule
    issued_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                          nullable=True)
    acked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Sale(Base):
    """Produce sold from a site. Amounts are whole francs CFA (XAF)."""

    __tablename__ = "sales"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    crop_name: Mapped[str] = mapped_column(String(64))
    quantity_kg: Mapped[float] = mapped_column(Float)
    amount: Mapped[int] = mapped_column(Integer)
    buyer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sold_on: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class Order(Base):
    """Produce a customer has asked for by a date. Delivering it records a sale."""

    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    buyer: Mapped[str] = mapped_column(String(120))
    crop_name: Mapped[str] = mapped_column(String(64))
    quantity_kg: Mapped[float] = mapped_column(Float)
    amount: Mapped[int] = mapped_column(Integer)  # agreed price for the whole order, XAF
    due_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|delivered|cancelled
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    @property
    def overdue(self) -> bool:
        """Still open after the day it was due."""
        return self.status == "open" and self.due_on < utcnow().date()


class Equipment(Base):
    """A pump, filter, probe or other thing at a site that has to be looked after."""

    __tablename__ = "equipment"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(16))  # pump|filter|probe|solar|tank|tool|other
    status: Mapped[str] = mapped_column(String(16), default="working")  # working|broken|retired
    fault: Mapped[str | None] = mapped_column(String(200), nullable=True)
    service_every_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    serviced_on: Mapped[date] = mapped_column(Date)  # last service, or the day it was installed
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    @property
    def next_service_on(self) -> date | None:
        """The day the next service is due, or None if it needs no regular service."""
        if self.service_every_days is None or self.status == "retired":
            return None
        return self.serviced_on + timedelta(days=self.service_every_days)

    @property
    def service_due(self) -> bool:
        """Whether the service day has come."""
        return self.next_service_on is not None and self.next_service_on <= utcnow().date()


class ServiceRecord(Base):
    """One service or repair done on a piece of equipment."""

    __tablename__ = "service_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    equipment_id: Mapped[str] = mapped_column(ForeignKey("equipment.id"), index=True)
    work: Mapped[str] = mapped_column(String(200))
    cost: Mapped[int | None] = mapped_column(Integer, nullable=True)  # XAF
    done_on: Mapped[date] = mapped_column(Date)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class WorkEntry(Base):
    """Hours someone worked at a site, and what they were paid."""

    __tablename__ = "work_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    worker: Mapped[str] = mapped_column(String(120))
    job: Mapped[str] = mapped_column(String(16))  # planting|harvest|upkeep|selling|other
    hours: Mapped[float] = mapped_column(Float)
    worked_on: Mapped[date] = mapped_column(Date)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class Cost(Base):
    """Money spent on a site (XAF)."""

    __tablename__ = "costs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    # nutrients | seeds | equipment | labour | power | other
    category: Mapped[str] = mapped_column(String(16))
    amount: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    spent_on: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class Webhook(Base):
    """An organisation's URL that receives alert events as JSON, signed
    with HMAC-SHA256 of the body using the webhook's secret."""

    __tablename__ = "webhooks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), index=True)
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str] = mapped_column(String(64))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_status: Mapped[int | None] = mapped_column(Integer, nullable=True)


class WaterTopUp(Base):
    """Water added to a site's reservoir. In the dry season water is the
    scarce input, so litres per kilogram harvested is worth tracking."""

    __tablename__ = "water_topups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    litres: Mapped[float] = mapped_column(Float)
    topped_on: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class SiteNote(Base):
    """A handover note: what the morning crew tells the afternoon crew."""

    __tablename__ = "site_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    body: Mapped[str] = mapped_column(Text)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    # A small JPEG as a data: URL, shrunk on the phone before upload. Kept
    # in the row so one backup covers everything; capped at PHOTO_MAX_BYTES.
    photo: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    author: Mapped["User | None"] = relationship()


class PlantIssue(Base):
    """A problem seen on the plants: pests, disease, or a nutrient deficiency. Sensors cannot see
    these, so someone on the round writes them down.
    """

    __tablename__ = "plant_issues"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # pest, disease, deficiency, damage, other
    name: Mapped[str] = mapped_column(String(64))  # e.g. "aphids", "root rot"
    severity: Mapped[int] = mapped_column(Integer)  # 1 mild, 2 moderate, 3 severe
    plants_affected: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    found_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    reported_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    treatment: Mapped[str | None] = mapped_column(String(200), nullable=True)
    treated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Days after the treatment before produce is safe to eat, from the product's label.
    withhold_days: Mapped[int | None] = mapped_column(Integer, nullable=True)

    @property
    def safe_on(self) -> date | None:
        """The first day produce may be harvested after the treatment, if it has a period."""
        if not self.withhold_days or self.treated_at is None:
            return None
        return ensure_utc(self.treated_at).date() + timedelta(days=self.withhold_days)


class Harvest(Base):
    """One harvest at a site: what came off, how much, and when."""

    __tablename__ = "harvests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    crop_name: Mapped[str] = mapped_column(String(64))
    quantity_kg: Mapped[float] = mapped_column(Float)
    harvested_on: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("batches.id"), nullable=True)
    # Part of quantity_kg too damaged, small or bolted to sell or eat.
    waste_kg: Mapped[float] = mapped_column(Float, default=0, server_default="0")


class Dosing(Base):
    """A nutrient or pH adjustment made to a site's reservoir."""

    __tablename__ = "dosings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    product: Mapped[str] = mapped_column(String(64))  # e.g. "pH down", "Part A"
    amount: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(8), default="ml")
    dosed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class Recipe(Base):
    """A nutrient mix a site uses, written per 10 litres of water."""

    __tablename__ = "recipes"
    __table_args__ = (UniqueConstraint("site_id", "name", name="uq_recipes_site_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    items: Mapped[list["RecipeItem"]] = relationship(
        order_by="RecipeItem.position", cascade="all, delete-orphan")


class RecipeItem(Base):
    """One product in a recipe and how much of it goes into 10 litres."""

    __tablename__ = "recipe_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    recipe_id: Mapped[str] = mapped_column(ForeignKey("recipes.id"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)  # the order to add them in
    product: Mapped[str] = mapped_column(String(64))
    per_10_litres: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(8), default="ml")


class Lesson(Base):
    """A class, training or visit held at a farm: what was taught and to how many people."""

    __tablename__ = "lessons"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    held_on: Mapped[date] = mapped_column(Date)
    topic: Mapped[str] = mapped_column(String(120))
    group_name: Mapped[str | None] = mapped_column(String(64), nullable=True)  # "Form 2B"
    learners: Mapped[int] = mapped_column(Integer)
    led_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class Alert(Base):
    """One parameter out of band at one site, from first watch to close."""
    __tablename__ = "alerts"
    # Open-alert lookups (rule engine, overview, sweeps) filter by site and state.
    __table_args__ = (Index("ix_alerts_site_state", "site_id", "state"),
                      Index("ix_alerts_created_at", "created_at"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"))
    parameter: Mapped[Parameter] = mapped_column(Enum(Parameter))
    state: Mapped[AlertState] = mapped_column(Enum(AlertState), default=AlertState.watch)
    severity: Mapped[str] = mapped_column(String(16), default="warning")  # warning | critical
    trigger_value: Mapped[float] = mapped_column(Float)
    band_min: Mapped[float] = mapped_column(Float)
    band_max: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    raised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    close_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    site: Mapped[Site] = relationship(back_populates="alerts")
    notifications: Mapped[list["Notification"]] = relationship(back_populates="alert")


class Notification(Base):
    """One message about an alert, to one person on one channel."""
    __tablename__ = "notifications"
    # The banner feed: a user's unread notifications, newest first.
    __table_args__ = (Index("ix_notifications_recipient_read", "recipient", "read"),
                      Index("ix_notifications_alert_id", "alert_id"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    alert_id: Mapped[str] = mapped_column(ForeignKey("alerts.id"))
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"))
    channel: Mapped[Channel] = mapped_column(Enum(Channel))
    recipient: Mapped[str] = mapped_column(String(128))  # username, email addr, or phone
    message: Mapped[str] = mapped_column(Text)
    # "delivered" for the real dashboard banner; "simulated" for the stubbed
    # email/SMS/USSD channels (no real provider is wired up — see notifier.py).
    status: Mapped[str] = mapped_column(String(16), default="simulated")
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    # Provider's message id, used to match delivery receipts.
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    alert: Mapped[Alert] = relationship(back_populates="notifications")


class AuditLog(Base):
    """Append-only (FR 8.1). No update/delete endpoint exists for this table
    and none may be added — SRS business rule: 'No audit-log entries can be
    edited or deleted, not even by administrators.'"""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(128))  # username or "system"
    action: Mapped[str] = mapped_column(String(64), index=True)
    detail: Mapped[str] = mapped_column(Text)
    site_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Which tenant the entry belongs to. Plain string, not a foreign key,
    # for the same reason as site_id: the trail must outlive what it
    # describes. Null only for events with no tenant at all.
    organisation_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
