"""Pydantic request/response shapes for the REST API (/api/v1)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import AlertState, Channel, Parameter, Role, SiteType

# --- shared input field types -------------------------------------------
# Column sizes come from models.py; validating here turns an oversized or
# malformed value into a clear 422 instead of a database error (or, on
# SQLite, silently storing it).

Username = Annotated[str, Field(min_length=3, max_length=64,
                                pattern=r"^[a-z0-9_.-]+$")]
Password = Annotated[str, Field(min_length=8, max_length=128)]
DisplayName = Annotated[str, Field(min_length=1, max_length=128)]
PlaceName = Annotated[str, Field(min_length=1, max_length=128)]
# E.164: a plus sign then 8-15 digits, e.g. +237650000001.
Phone = Annotated[str, Field(pattern=r"^\+[1-9][0-9]{7,14}$")]
# Deliberately loose (one @, a dot in the domain): deliverability is the
# mail provider's job, this only catches typos like a missing @.
Email = Annotated[str, Field(max_length=128,
                             pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Language = Literal["en", "fr"]


class LoginRequest(BaseModel):
    # Only upper bounds here: a too-short or unknown username must still get
    # the generic 401, not a 422 that would reveal the account rules.
    """A username and password."""
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)


class UserOut(BaseModel):
    """A user as the API shows them."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    username: str
    name: str
    role: Role
    language: str
    preferred_channel: Channel
    site_id: str | None
    phone: str | None
    email: str | None
    active: bool
    locked_until: datetime | None = None
    quiet_start: int | None = None
    quiet_end: int | None = None


class LoginResponse(BaseModel):
    """A new session token and who it belongs to."""
    token: str
    user: UserOut


class CropProfileOut(BaseModel):
    """A crop's target bands."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    crop_name: str
    organisation_id: str | None = None  # None = built-in, read-only
    ph_min: float
    ph_max: float
    ec_min: float
    ec_max: float
    water_temp_min: float
    water_temp_max: float
    air_temp_min: float
    air_temp_max: float
    humidity_min: float
    humidity_max: float
    water_level_min: float
    water_level_max: float
    light_min: float
    light_max: float


class SiteCard(BaseModel):
    """One card on the multi-site overview."""
    id: str
    name: str
    site_type: SiteType
    location: str
    crop_name: str
    status: str  # green | amber | red | offline | inactive
    active_alerts: int
    last_updated: datetime | None
    node_online: bool
    active: bool = True
    latitude: float | None = None
    longitude: float | None = None


class SiteBands(BaseModel):
    """The effective bands for one site: its crop profile with any per-site
    overrides applied. `overridden` lists the parameters that differ from
    the crop default."""
    crop_name: str
    ph_min: float
    ph_max: float
    ec_min: float
    ec_max: float
    water_temp_min: float
    water_temp_max: float
    air_temp_min: float
    air_temp_max: float
    humidity_min: float
    humidity_max: float
    water_level_min: float
    water_level_max: float
    light_min: float
    light_max: float
    overridden: list[str] = []


class SiteDetail(SiteCard):
    """Everything the site page needs: card, crop, bands, nodes and operators."""
    crop_profile: CropProfileOut
    thresholds: SiteBands
    nodes: list["NodeOut"] = []
    operators: list[UserOut]


Connectivity = Literal["wifi", "gsm"]


class SiteCreate(BaseModel):
    """A new site to register."""
    name: PlaceName
    site_type: SiteType
    location: PlaceName
    crop_name: str = Field(min_length=1, max_length=64)
    connectivity: Connectivity = "wifi"


class SiteUpdate(BaseModel):
    """Changes to a site's name, place, type or coordinates."""
    name: PlaceName | None = None
    location: PlaceName | None = None
    site_type: SiteType | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)


# Physically possible ranges per parameter. A band edge outside these is a
# typo (pH 65 instead of 6.5), so it is refused rather than stored.
PH = Annotated[float, Field(ge=0, le=14)]
NonNegative = Annotated[float, Field(ge=0)]
Celsius = Annotated[float, Field(ge=-20, le=60)]
Percent = Annotated[float, Field(ge=0, le=100)]


CropName = Annotated[str, Field(min_length=1, max_length=64,
                                pattern=r"^[a-z0-9][a-z0-9 _-]*$")]


class CropCreate(BaseModel):
    """A new organisation-owned crop profile: every band is required."""
    crop_name: CropName
    ph_min: PH
    ph_max: PH
    ec_min: NonNegative
    ec_max: NonNegative
    water_temp_min: Celsius
    water_temp_max: Celsius
    air_temp_min: Celsius
    air_temp_max: Celsius
    humidity_min: Percent
    humidity_max: Percent
    water_level_min: NonNegative
    water_level_max: NonNegative
    light_min: NonNegative
    light_max: NonNegative

    @model_validator(mode="after")
    def _bands_not_inverted(self):
        """Reject any band whose minimum is above its maximum."""
        for param in Parameter:
            lo, hi = getattr(self, f"{param.value}_min"), getattr(self, f"{param.value}_max")
            if lo > hi:
                raise ValueError(f"{param.value}_min must not exceed {param.value}_max")
        return self


class ThresholdUpdate(BaseModel):
    """Partial update of the site's crop band. Only provided fields change;
    every change is tamper-logged with old and new values (SRS 5.4)."""
    ph_min: PH | None = None
    ph_max: PH | None = None
    ec_min: NonNegative | None = None
    ec_max: NonNegative | None = None
    water_temp_min: Celsius | None = None
    water_temp_max: Celsius | None = None
    air_temp_min: Celsius | None = None
    air_temp_max: Celsius | None = None
    humidity_min: Percent | None = None
    humidity_max: Percent | None = None
    water_level_min: NonNegative | None = None
    water_level_max: NonNegative | None = None
    light_min: NonNegative | None = None
    light_max: NonNegative | None = None
    crop_name: str | None = None  # switch the site to a different crop entirely


class ReadingPoint(BaseModel):
    """One reading on a chart."""
    ts: datetime
    value: float


class ParameterSeries(BaseModel):
    """A parameter's band, latest value and recent points."""
    parameter: Parameter
    band_min: float
    band_max: float
    latest: float | None
    latest_ts: datetime | None
    in_band: bool | None
    points: list[ReadingPoint]


class AlertOut(BaseModel):
    """An alert as the API shows it."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    site_id: str
    parameter: Parameter
    state: AlertState
    severity: str
    trigger_value: float
    band_min: float
    band_max: float
    created_at: datetime
    raised_at: datetime | None
    notified_at: datetime | None
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    resolved_at: datetime | None
    closed_at: datetime | None
    close_reason: str | None
    site_name: str | None = None


class NotificationOut(BaseModel):
    """A notification as the API shows it."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    alert_id: str
    site_id: str
    channel: Channel
    recipient: str
    message: str
    status: str
    sent_at: datetime
    read: bool
    # Structured alert facts, so the dashboard can compose the banner text
    # in the viewer's current UI language instead of showing the stored
    # `message` (which is fixed in the recipient's language at send time —
    # the right record for the outbox, the wrong thing for a banner).
    site_name: str | None = None
    parameter: Parameter | None = None
    trigger_value: float | None = None
    band_min: float | None = None
    band_max: float | None = None


class AuditEntry(BaseModel):
    """One line of the audit trail."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    ts: datetime
    actor: str
    action: str
    detail: str
    site_id: str | None


class NodeCreate(BaseModel):
    """A new node for a site."""
    label: str = Field(min_length=1, max_length=64)
    connectivity: Connectivity = "wifi"


class NodeOut(BaseModel):
    """A node, with only the prefix of its key."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    label: str
    connectivity: str
    last_seen: datetime | None
    key_prefix: str | None = None     # e.g. "vbk_Ab3xYz"; the key itself is never shown again
    key_created_at: datetime | None = None


class NodeKey(BaseModel):
    """A freshly issued device key, shown once."""
    node_id: str
    device_key: str  # shown exactly once


class NodeHealth(BaseModel):
    """A node's last contact, battery and signal."""
    site_id: str
    site_name: str
    node_id: str
    label: str = "Main node"
    connectivity: str
    last_seen: datetime | None
    online: bool
    battery_pct: float | None = None
    rssi_dbm: int | None = None
    firmware: str | None = None


class UssdRequest(BaseModel):
    """Mimics an Africa's Talking-style USSD webhook: `text` accumulates the
    user's keypresses joined by '*' over one session."""
    phone: str = Field(max_length=32)
    # Keypad input only. Real gateways cap a session's input well below
    # this; the bound just stops a caller posting megabytes of '*'.
    text: str = Field("", max_length=160, pattern=r"^[0-9*#]*$")


class UssdResponse(BaseModel):
    """What the phone shows and whether the session ends."""
    message: str  # what the phone screen shows (<= 182 chars, SRS 2.5)
    end: bool     # True = session terminated (CON/END in aggregator terms)


class OperatorCreate(BaseModel):
    """A new user account."""
    username: Username
    password: Password
    name: DisplayName
    role: Role
    site_id: str | None = None
    phone: Phone | None = None
    email: Email | None = None
    language: Language = "en"
    preferred_channel: Channel = Channel.dashboard

    @model_validator(mode="after")
    def _site_matches_role(self):
        """Operators look after exactly one site; staff roles oversee the
        whole programme and have none."""
        is_operator = self.role in (Role.school_operator, Role.cb_operator)
        if is_operator and self.site_id is None:
            raise ValueError("operators must be assigned to a site")
        if not is_operator and self.site_id is not None:
            raise ValueError(f"{self.role.value} accounts are not tied to a site")
        return self


class OperatorUpdate(BaseModel):
    """Changes to a user's site, contact details or preferences."""
    site_id: str | None = None
    phone: Phone | None = None
    email: Email | None = None
    language: Language | None = None
    preferred_channel: Channel | None = None
    active: bool | None = None
    quiet_start: int | None = Field(None, ge=0, le=23)
    quiet_end: int | None = Field(None, ge=0, le=23)


# --- device ingestion -----------------------------------------------------

class IngestReading(BaseModel):
    """One reading sent by a node."""
    parameter: Parameter
    # allow_inf_nan=False: a probe glitch that sends NaN must never be
    # stored, it would poison every chart and comparison downstream.
    value: float = Field(allow_inf_nan=False)
    ts: datetime | None = None  # measurement time; defaults to arrival time


class IngestBatch(BaseModel):
    """Up to 200 readings sent together."""
    readings: list[IngestReading] = Field(min_length=1, max_length=200)


class IngestRejection(BaseModel):
    """Which reading in a batch was refused, and why."""
    index: int
    reason: str


class IngestResult(BaseModel):
    """How many readings were stored and which were refused."""
    accepted: int
    rejected: list[IngestRejection] = []


class Heartbeat(BaseModel):
    """A node checking in with its battery, signal and firmware."""
    battery_pct: float | None = Field(None, ge=0, le=100)
    rssi_dbm: int | None = Field(None, ge=-130, le=0)
    firmware: str | None = Field(None, max_length=32)


class RollupPoint(BaseModel):
    """Count, min, max and mean for one hour or day."""
    model_config = ConfigDict(from_attributes=True)
    bucket: datetime
    count: int
    min: float
    max: float
    mean: float


class RollupSeries(BaseModel):
    """A parameter's hourly or daily rollups."""
    parameter: Parameter
    period: str
    points: list[RollupPoint]


class ParameterSummary(BaseModel):
    """A parameter's count, min, max and mean against its band."""
    parameter: Parameter
    count: int
    min: float | None
    max: float | None
    mean: float | None
    band_min: float
    band_max: float


class PasswordChange(BaseModel):
    """The current password and the new one."""
    current_password: str = Field(max_length=128)
    new_password: Password


class ProfileUpdate(BaseModel):
    """What a user may change about themselves (role and site are the
    admin's call)."""
    name: DisplayName | None = None
    email: Email | None = None
    language: Language | None = None
    preferred_channel: Channel | None = None
    quiet_start: int | None = Field(None, ge=0, le=23)
    quiet_end: int | None = Field(None, ge=0, le=23)
