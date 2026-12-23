"""Dashboard definition.

Everything installation-specific — entity ids, labels, colors, URLs, floorplan layout — is
loaded from a YAML file at runtime rather than baked in here. `config.yaml.dist` is a
placeholder copy of the schema; see the README for how to point at your own.
"""

import logging
import re
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    PrivateAttr,
    Tag,
    ValidationError,
    field_validator,
    model_validator,
)

logger = logging.getLogger(__name__)


class Theme(BaseModel):
    """The panel's palette, applied as CSS custom properties."""

    background: str = "#000000"
    foreground: str = "#e1e1e1"
    muted: str = "#999999"
    dim: str = "#666666"
    faint: str = "#333333"
    spent: str = Field(default="#4a4a4a", description="Something the day has already been past")
    accent: str = "#11fcf7"


class Colors(BaseModel):
    """The installation's own colours, named so the rest of the config can point at them.

    Any colour elsewhere in the config may be written as one of these names instead of a value,
    so everything that should match is changed in one place. `primary` and `secondary` tie the
    panel together. The rest are the sky's, for the horizon and the daylight bar, and are muted on
    purpose: the weather should read as part of the panel rather than a picture pasted onto it.
    """

    primary: str = "#f205f2"
    secondary: str = "#00bfff"

    day: str = "#7a8fa0"
    night: str = "#2e2a45"
    twilight: str = "#a0706b"
    sun: str = "#d0a46c"
    sun_below: str = Field(default="#6d5a50", description="The sun while it is below the horizon")


COLORS_SECTION = "colors"
COLOR_KEY = "color"
COLOR_SUFFIX = "_color"
COLORS_SUFFIX = "_colors"


def resolve_named_colors(value: Any, palette: dict[str, str]) -> Any:
    """Swaps a palette name for its colour wherever the config expects a colour.

    Only values under colour keys are looked at: `color`, anything ending `_color`, and the values
    of anything ending `_colors`. A calendar that happens to be called "primary" stays called that.
    """

    if isinstance(value, list):
        return [resolve_named_colors(item, palette) for item in value]

    if not isinstance(value, dict):
        return value

    def named(colour: Any) -> Any:
        return palette.get(colour, colour) if isinstance(colour, str) else colour

    resolved: dict[Any, Any] = {}
    for key, item in value.items():
        colour_key = isinstance(key, str)

        if colour_key and (key == COLOR_KEY or key.endswith(COLOR_SUFFIX)):
            resolved[key] = named(item)
        elif colour_key and key.endswith(COLORS_SUFFIX) and isinstance(item, dict):
            resolved[key] = {state: named(colour) for state, colour in item.items()}
        else:
            resolved[key] = resolve_named_colors(item, palette)

    return resolved


class ThresholdBand(BaseModel):
    """One band of a threshold scale: any value at or above `at` takes `color`."""

    at: float
    color: str


class ThresholdScale(BaseModel):
    """Maps a numeric value onto a color, highest matching band winning."""

    bands: list[ThresholdBand] = Field(default_factory=list)
    default_color: str

    @model_validator(mode="after")
    def sort_bands_descending(self) -> Self:
        self.bands.sort(key=lambda band: band.at, reverse=True)

        return self

    def color_for(self, value: float) -> str:
        for band in self.bands:
            if value >= band.at:
                return band.color

        return self.default_color


class Reading(BaseModel):
    """A value pulled from an entity's state or from one of its attributes."""

    entity_id: str
    attribute: str | None = None


class Extreme(Reading):
    """A forecast high or low, and optionally how far off it is.

    `turning_point_attribute` names a mapping of `temperature`, `hours`, and `upcoming`: the next
    or last point the temperature turns round, tide-table style. When one is there the panel shows
    its temperature and hours in place of the state's; when it is empty the panel shows the state
    alone.
    """

    turning_point_attribute: str | None = None


class Indicator(Reading):
    """A header reading, optionally colored by a threshold scale.

    `bearing` renders a compass point beside the value, for readings that have a direction as
    well as a magnitude. `daylight_meter` names a zone, and draws a slim bar under the reading
    tracing the sun over it: filling from the left to solar noon and emptying from the left to
    sunset, then darkening and clearing the same way through solar midnight to sunrise.
    """

    icon: str = ""
    icon_attribute: str | None = None
    suffix: str = ""
    precision: int | None = Field(default=None, description="Decimal places to round a numeric reading to")
    scale: ThresholdScale | None = None
    bearing: Reading | None = None
    daylight_meter: str | None = Field(default=None, description="The zone whose sun the meter follows")


class StatusIndicator(Reading):
    """A header reading that appears only while an entity is off its nominal state.

    Colors come from the state itself rather than from a numeric scale, and any state listed
    in `pulsing_states` blinks rather than sitting steady.
    """

    icon: str
    nominal_state: str
    state_colors: dict[str, str] = Field(default_factory=dict)
    pulsing_states: list[str] = Field(default_factory=list)


class IncidentsWindow(BaseModel):
    """A notice's window listing traffic incidents, as the departure face's incident band opens."""

    type: Literal["incidents"]
    entity_id: str = Field(description="A sensor whose `incidents` attribute lists the incidents")

    @property
    def entities(self) -> list[str]:
        return [self.entity_id]


# What a tapped notice may open. Each kind names itself with `type`; a new kind joins this union.
NoticeWindow = IncidentsWindow


class Notice(BaseModel):
    """A notice row.

    `conditional` notices render only while their entity is `on`; unconditional ones always
    render. Setting `nominal_state` instead switches the row to a state-driven notice, shown
    whenever the entity is off that state and coloured by whichever state it is in. Either way
    the text and icon come from the entity's attributes. A notice naming a `window` opens it out
    of the row when tapped.
    """

    entity_id: str
    pulsing: bool = False
    conditional: bool = True
    message_attribute: str = "message"
    icon_attribute: str = "icon"
    icon: str = Field(default="", description="Used when the entity names no icon the panel ships")

    nominal_state: str | None = None
    state_colors: dict[str, str] = Field(default_factory=dict)
    pulsing_states: list[str] = Field(default_factory=list)
    window: NoticeWindow | None = Field(default=None, description="What a tap on the notice opens")

    @property
    def entities(self) -> list[str]:
        return [self.entity_id, *(self.window.entities if self.window else [])]


class Side(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    # Calendars belonging to the household rather than to either person. They collect above the
    # timeline as untimed entries rather than taking a column.
    EXTRA = "extra"


class Calendar(BaseModel):
    entity_id: str
    name: str
    color: str
    side: Side = Side.RIGHT
    icon: str = Field(default="", description="Shown when the calendar's events read as notices")
    blocklist: str | None = Field(default=None, description="Regex of event titles to hide")


class SliderFill(StrEnum):
    """What a bar's fill is drawn in."""

    NEUTRAL = "neutral"
    # The light's own colour, as strong as it is bright, for a bar that sets a light's brightness.
    LIGHT = "light"


class FloorplanPadding(BaseModel):
    """Room kept clear above and below a floorplan level on the dashboard face, in percent of the screen's height.

    Each level has its own, so levels meant to line up as they are swiped between want the same. A
    thermostat hung off the bottom wants `bottom` at least its own height, so the level dots sit above it.
    """

    top: float = Field(default=0, ge=0)
    bottom: float = Field(default=0, ge=0)


class BinStates(BaseModel):
    """What a level's bin sensors call each state the bundled stylesheet draws, where they call it something else.

    Any other state a sensor reports is drawn as itself, so only the renames need listing.
    """

    model_config = ConfigDict(extra="forbid")

    home: str | None = None
    away: str | None = None
    take_out: str | None = None
    picked_up: str | None = None


class Floorplan(BaseModel):
    """One floorplan level.

    `image` names an SVG in the resources directory. Each element in that SVG carries an
    entity id as its DOM id, and the browser drives it by setting a class per group; `groups`
    is what says which entity belongs to which group.
    """

    image: str
    groups: dict[str, list[str]] = Field(default_factory=dict)
    fill: SliderFill = Field(
        default=SliderFill.LIGHT,
        description="What the brightness bar in a held light's colour window is filled with",
    )
    padding: FloorplanPadding = Field(default_factory=FloorplanPadding)
    bin_states: BinStates = Field(default_factory=BinStates)

    @property
    def entity_ids(self) -> list[str]:
        return [entity_id for entities in self.groups.values() for entity_id in entities]


class Gauge(BaseModel):
    entity_id: str
    name: str | None = None


class GaugeRow(BaseModel):
    """A row of gauges sharing one set of color segments."""

    gauges: list[Gauge] = Field(default_factory=list)
    scale: ThresholdScale | None = None
    unit: str = ""


RETIRED_RTSP_KEY = "rtsp"
RETIRED_RTSP_MESSAGE = (
    "Camera `{camera}` names an `rtsp` URL, which is no longer read; add the stream to go2rtc and name it with `stream`."
)


class StreamType(StrEnum):
    """How a camera's picture reaches the panel."""

    # Stills fetched through cube, one at a time. The only choice for a camera with no stream of
    # its own — a still-image URL, a file on disk — and the cheap one for anything else.
    POLLING = "polling"
    # Live video from go2rtc, straight to the panel and decoded in hardware there, for as long as
    # the camera's face is the one being looked at.
    GO2RTC = "go2rtc"


class Camera(BaseModel):
    entity_id: str
    title: str | None = None
    stream_type: StreamType = StreamType.POLLING
    polling_interval: float = Field(
        default=60.0,
        description="Seconds between stills for a polled camera on the face being looked at",
    )
    stream: str | None = Field(
        default=None,
        description="The stream go2rtc already has that it is asked to play, by name",
    )

    @model_validator(mode="before")
    @classmethod
    def refuse_rtsp(cls, data: Any) -> Any:
        """Refuses the retired `rtsp` key rather than ignoring it into a dark tile."""

        if isinstance(data, dict) and RETIRED_RTSP_KEY in data:
            raise ValueError(RETIRED_RTSP_MESSAGE.format(camera=data.get("entity_id")))

        return data

    @model_validator(mode="after")
    def name_the_stream(self) -> Self:
        """Settles what go2rtc is asked for: the stream the camera names, or its entity's object id."""

        if self.stream_type != StreamType.GO2RTC:
            return self

        if self.stream is None:
            _, _, object_id = self.entity_id.partition(".")
            self.stream = object_id

        return self


class Go2rtc(BaseModel):
    """Where a camera with `stream_type: go2rtc` gets its video.

    `url` is the base go2rtc serves its API under. A panel connects to it directly rather than
    through cube, so it has to be reachable from the tablets, not only from wherever cube runs.
    """

    url: str


class Agenda(BaseModel):
    """A two-sided timeline: one side's calendars down the left, the other's down the right,
    with the time of day in a gutter between them."""

    calendars: list[Calendar] = Field(default_factory=list)
    side_labels: dict[Side, str] = Field(default_factory=dict)
    hidden_prefixes: list[str] = Field(
        default_factory=list,
        description="Titles starting with any of these are dropped, matched case-insensitively",
    )
    empty_text: str = "Nothing today."
    days: int = 1
    # The list scrolls only once it outgrows the panel; these tune when and how fast.
    scroll_threshold_items: int = 19
    scroll_seconds_per_item: float = 0.75
    scroll_percent_per_item: float = 10.0
    base_scroll_seconds: float = 20.0


class Clock(BaseModel):
    date_format: str = "%A, %B %o, %Y"
    time_format: str = "%H:%M"
    # Replaces the rendered time when it matches, for anyone who has ever lost an afternoon
    # to a status page. Purely decorative; leave empty to disable.
    easter_egg_times: list[str] = Field(default_factory=list)
    easter_egg_text: str = ""


class TemperatureStop(BaseModel):
    """One point on the temperature gradient: `color` at exactly `at`, blended between points."""

    at: float
    color: str


# In Fahrenheit, which is what a `weather` entity reports unless it has been told otherwise.
# An installation in Celsius restates the whole list rather than having it converted, because
# what counts as a warm day is not a unit conversion.
DEFAULT_TEMPERATURE_GRADIENT = [
    TemperatureStop(at=10, color="#8ab4f8"),
    TemperatureStop(at=32, color="#7ecfe0"),
    TemperatureStop(at=50, color="#93d3a2"),
    TemperatureStop(at=70, color="#fbee84"),
    TemperatureStop(at=85, color="#f7b267"),
    TemperatureStop(at=100, color="#f2645a"),
]

DEFAULT_FORECAST_DAYS = 7
DEFAULT_FORECAST_HOURS = 12


# A gust under this, in miles an hour, says nothing the steady wind does not.
DEFAULT_WIND_GUST_THRESHOLD = 15


class Weather(BaseModel):
    entity_id: str
    sun_entity_id: str | None = Field(default=None, description="Distinguishes day from night icons")
    high: Extreme | None = None
    low: Extreme | None = None
    summary_entity_id: str | None = None
    # The summary shrinks as it lengthens so a wordy forecast still fits its panel. The scales
    # multiply the panel's summary size rather than replacing it.
    summary_max_length: int = 150
    summary_min_scale: float = 0.8
    summary_max_scale: float = 1.0

    # The weather face.
    zone_entity_id: str | None = Field(
        default=None,
        description="A zone whose latitude and longitude place the sun and moon; the horizon needs one",
    )
    forecast_days: int = Field(default=DEFAULT_FORECAST_DAYS, ge=1)
    forecast_hours: int = Field(default=DEFAULT_FORECAST_HOURS, ge=1)
    wind_gust_threshold: float = Field(
        default=DEFAULT_WIND_GUST_THRESHOLD,
        ge=0,
        description="Gusts at or over this, in the weather entity's own unit, show at the wind arrow's tail",
    )
    temperature_gradient: list[TemperatureStop] = Field(
        default_factory=lambda: [stop.model_copy() for stop in DEFAULT_TEMPERATURE_GRADIENT],
        min_length=1,
    )

    @model_validator(mode="after")
    def sort_gradient_ascending(self) -> Self:
        self.temperature_gradient.sort(key=lambda stop: stop.at)

        return self


class Transcript(BaseModel):
    """A line along the bottom that types itself out, for whatever was last spoken aloud.

    The pace is set rather than the duration, so a long announcement and a short one are read at
    the same speed instead of taking the same time. It is paced in syllables rather than
    characters, so a long word takes longer than a short one without taking longer in
    proportion to how it is spelled.
    """

    entity_id: str
    syllables_per_second: float = Field(
        default=4.0,
        description="How fast the line types itself out, in the unit speech is measured in",
    )
    content_marker: str | None = Field(
        default=None,
        description="Substring of media_content_id that marks the speaker as saying an announcement",
    )


class ThermostatSide(StrEnum):
    """Which edge of the screen the thermostat hangs off."""

    LEFT = "left"
    RIGHT = "right"
    BOTTOM = "bottom"


class Thermostat(BaseModel):
    """A thermostat hanging off one edge of the dashboard face, over whatever is under it.

    Collapsed, it shows the temperature with the range it is held to; tapped, it slides out with
    its modes and a dial for the setpoint the mode is working to. The entity is a
    `climate` entity with a high and a low setpoint.
    """

    entity_id: str
    side: ThermostatSide = ThermostatSide.LEFT
    offset: float = Field(
        default=0,
        description=(
            "How far below the top of the screen's lower third it hangs, in percent of its height, negative above;"
            " on the bottom, how far right of the middle, in percent of its width, negative left"
        ),
    )


# A chip at rest, in the panel's muted grey. Lit, it takes the primary colour unless it names its
# own, which the panel resolves, since a palette name is swapped for its colour before defaults apply.
DEFAULT_TOGGLE_INACTIVE_COLOR = "#999999"
INVALID_TOGGLE_COLOR_MESSAGE = (
    "Chip `{entity_id}` has {field} {value!r}; a chip's colours must be a palette name such as `primary`, "
    "or a hex colour"
)


class Toggle(BaseModel):
    """A chip that toggles an entity, optionally gated behind another entity being `on`."""

    entity_id: str
    label: str
    icon: str
    active_color: str | None = Field(default=None, description="The chip lit; the primary colour when unset")
    inactive_color: str = DEFAULT_TOGGLE_INACTIVE_COLOR
    visible_when: str | None = None
    hold_seconds: float | None = Field(
        default=None,
        gt=0,
        description="How long the chip is held down to switch it; unset, a tap does",
    )

    @model_validator(mode="after")
    def require_drawable_colors(self) -> Self:
        """Refuses a colour the panel cannot draw, rather than leaving the chip looking the same on and off.

        A palette name has already been swapped for its colour by the time this sees it.
        """

        for field in ("active_color", "inactive_color"):
            value = getattr(self, field)
            if value is not None and not HEX_COLOR.match(value):
                raise ValueError(
                    INVALID_TOGGLE_COLOR_MESSAGE.format(entity_id=self.entity_id, field=field, value=value)
                )

        return self


class VisualizerStyle(StrEnum):
    """Which of the pages shipped with the panel draws the overlay."""

    # Mirrored bars on a flat canvas.
    BARS = "bars"
    # Lines receding over a plane, each trailing a glow.
    RIDGELINE = "ridgeline"
    # One line wrapped round into a glowing ring.
    CORONA = "corona"
    # Twisting ribbons of fine strands wound into a ring, flecked with sparks.
    HALO = "halo"


# Written in place of a reference colour to keep the palette the pages ship with.
DEFAULT_REFERENCE_COLORS = frozenset({"default", "none"})
HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
INVALID_REFERENCE_COLOR_MESSAGE = (
    "`reference_color` must be `default`, `none`, a palette name such as `primary`, or a hex colour; got {value!r}"
)


class Visualizer(BaseModel):
    """A full-screen overlay shown while a media player is playing matching content.

    The page it draws with ships with the panel, so there is nothing to point at: presence of
    this block is what turns the overlay on, and the marker is what decides when it appears.
    """

    content_marker: str = Field(description="Substring of media_content_id that triggers the overlay")
    style: VisualizerStyle = Field(
        default=VisualizerStyle.BARS,
        description="Which shipped page draws the overlay",
    )
    demo: bool = Field(
        default=False,
        description="Put a button on the front page that plays demo_clip through the overlay",
    )
    demo_clip: str | None = Field(
        default=None,
        description="Audio file in the resources directory the demo plays",
    )
    reference_color: str | None = Field(
        default=None,
        description="The colour every other colour in the style's palette is worked out from",
    )
    rotate: bool = Field(
        default=True,
        description="Whether the ring styles, corona and halo, turn slowly clockwise",
    )

    @field_validator("reference_color", mode="before")
    @classmethod
    def read_reference_color(cls, value: Any) -> Any:
        """Keeps the shipped palette for `default` or `none`, and refuses anything but a hex colour.

        A palette name has already been swapped for its colour by the time this sees it.
        """

        if value is None or (isinstance(value, str) and value.lower() in DEFAULT_REFERENCE_COLORS):
            return None

        if not isinstance(value, str) or not HEX_COLOR.match(value):
            raise ValueError(INVALID_REFERENCE_COLOR_MESSAGE.format(value=value))

        return value


class AlertTier(StrEnum):
    """The two alert levels with a master light of their own, most urgent first."""

    WARNING = "warning"
    CAUTION = "caution"


class Mcw(BaseModel):
    """Master warning and master caution lights, across the top of every face.

    Each master is a Home Assistant binary sensor that is `on` while its tier has an alert nobody
    has cleared, and lists every active alert in its `alerts` attribute, cleared or not. Clearing
    is Home Assistant's to record, so every panel goes dark together: the panel only asks for it,
    by an event fired through pyscript.
    """

    warning_entity_id: str = "binary_sensor.master_warning"
    caution_entity_id: str = "binary_sensor.master_caution"
    clear_event: str = Field(default="MCW_CLEAR", description="Event fired, with the tier, to clear a master")
    hold_seconds: float = Field(default=1.0, gt=0, description="How long a master is held down to clear it")
    warning_color: str = "#ff3030"
    caution_color: str = "#ffb000"

    def entity_for(self, tier: AlertTier) -> str:
        return self.warning_entity_id if tier == AlertTier.WARNING else self.caution_entity_id


class Labels(BaseModel):
    """Section headings. Here rather than in the frontend so they stay translatable."""

    notices: str = "Notices"
    agenda: str = "Today"
    sunrise: str = "Sunrise"
    sunset: str = "Sunset"
    now: str = Field(default="Now", description="Where the hourly forecast starts")
    wifi: str = Field(default="Guest WiFi", description="The guest face's network card")
    wifi_network: str = Field(default="SSID", description="What the network's name is labelled")
    wifi_password: str = Field(default="Password", description="What the network's password is labelled")
    flight_status: str = Field(default="Status", description="The guest face's flight: how the flight is doing")
    flight_number: str = Field(default="Flight", description="The guest face's flight: its airline and number")
    flight_route: str = Field(default="Route", description="The guest face's flight: where it leaves from and lands")
    flight_departs: str = Field(default="Departs", description="The guest face's flight: when it leaves")
    flight_gate: str = Field(default="Gate", description="The guest face's flight: the gate it leaves from")
    flight_lands: str = Field(default="Lands", description="The guest face's flight: when it lands")
    flight_on_time: str = Field(default="On time", description="The guest face's flight: no delay reported")
    flight_delayed: str = Field(default="Delayed {minutes} min", description="The guest face's flight: running late; `{minutes}` is replaced with how late")
    flight_taking_off: str = Field(default="Taking off", description="The guest face's flight: about its departure time")
    flight_awaiting_departure: str = Field(default="Awaiting departure", description="The guest face's flight: past its departure time, not reported gone")
    flight_cancelled: str = Field(default="Cancelled", description="The guest face's flight: not flying")
    alarm: str = Field(default="Alarm Clock", description="The guest face's alarm card")
    light_colour: str = Field(default="Colour", description="The label of the wheel in a light's colour window")
    light_brightness: str = Field(default="Brightness", description="The brightness bar in a light's colour window")
    master_warning: str = "Master Warning"
    master_caution: str = "Master Caution"
    alert_cleared: str = Field(default="ACK", description="Tag on an alert that has been cleared")
    travel: str = Field(default="Travel", description="The departure face's travel time card, and the guest face's flight")
    forecast: str = Field(default="Forecast", description="The departure face's forecast heading")
    travel_idle: str = Field(default="No trips", description="What the travel time card says with no route under way")
    travel_more: str = Field(default="More trips", description="What the travel card's chevron is called")
    travel_drive: str = Field(default="Drive", description="A route's window: how long it takes")
    travel_in_traffic: str = Field(default="in traffic", description="A route's window: after what traffic adds")
    travel_distance: str = Field(default="Distance", description="A route's window: how far it is")
    travel_destination: str = Field(default="Destination", description="A route's window: where it goes")
    travel_checked: str = Field(default="Checked", description="A route's window: when its time was asked for")
    travel_checked_note: str = Field(
        default="checked",
        description="A route's window: how fresh its time to leave is, after it and a middle dot",
    )
    travel_all_day: str = Field(default="All day", description="A route's window: an event with no start time")
    travel_countdown: str = Field(default="T", description="A route's window: what its countdown to leave starts with")
    travel_away: str = Field(default="Away", description="A route's window band: where its person is once they have left, when it is nowhere named")
    travel_send: str = Field(default="Send to phone", description="A route's window: the button that sends it")
    travel_sent: str = Field(default="Sent", description="A route's window: the phone once it has sent")
    travel_send_failed: str = Field(default="Not sent", description="A route's window: the phone when it could not send")
    leave_by: str = Field(default="Leave by", description="What a route's departure time is labelled")
    minutes: str = Field(default="min", description="The unit after a route's travel time in its window, and an incident's")
    hours_short: str = Field(default="h", description="The unit after the hours on a route's card")
    minutes_short: str = Field(default="m", description="The unit after the minutes on a route's card")
    leave_now: str = Field(default="Now", description="What a trip's icon is called once its time to leave has come")
    departed: str = Field(default="Gone", description="What a trip's icon is called once its person has left")
    incidents: str = Field(
        default="Active incidents",
        description=(
            "The departure face's incident banner, before the roads, and its window's band, while there is more than "
            "one incident; a lone one is called by its type"
        ),
    )
    incidents_other: str = Field(
        default="and {count} other",
        description="The incident banner's tail for one road it has no room to name; `{count}` is replaced",
    )
    incidents_others: str = Field(
        default="and {count} others",
        description="The incident banner's tail for the roads it has no room to name; `{count}` is replaced",
    )
    incidents_unnamed: str = Field(default="Unnamed road", description="An incident with no road or location")
    incidents_near: str = Field(
        default="near {road}", description="An incident's window: the road it is at; `{road}` is replaced"
    )
    incidents_type_unknown: str = Field(
        default="Incident", description="A lone incident's title, in place of its type, when it has none"
    )
    incidents_closed: str = Field(default="Closed", description="An incident's window: a road that is closed")
    incidents_since: str = Field(
        default="Since", description="An incident's window: before when it began, for one with no end"
    )
    incidents_until: str = Field(
        default="until", description="An incident's window: before when it is due to end, for one with no start"
    )
    incidents_range: str = Field(
        default="{start} to {end}", description="An incident's window: its times; `{start}` and `{end}` are replaced"
    )
    incidents_clears_in: str = Field(
        default="Clears in ~{duration}",
        description="An incident's window: how long until one of a day or less clears; `{duration}` is replaced",
    )
    incidents_clears_on: str = Field(
        default="Clears {day}",
        description="An incident's window: the day an ongoing one clears; `{day}` is replaced",
    )
    incidents_cleared_at: str = Field(
        default="Should have cleared at {time}",
        description="An incident's window: one past its end, as a time of day; `{time}` is replaced",
    )
    incidents_cleared_on: str = Field(
        default="Should have cleared {day}",
        description="An incident's window: an ongoing one past its end on an earlier day; `{day}` is replaced",
    )
    incidents_starts_in: str = Field(
        default="Starts in {duration}",
        description="An incident's window: how long until one a day or less off starts; `{duration}` is replaced",
    )
    incidents_starts_on: str = Field(
        default="Starts {day}",
        description="An incident's window: the day one more than a day off starts; `{day}` is replaced",
    )
    incidents_ongoing: str = Field(
        default="ongoing since {day}",
        description="An incident's window: when one spanning more than a day began; `{day}` is replaced",
    )
    incidents_hours: str = Field(default="hr", description="An incident's window: the unit after a number of hours")
    incidents_today: str = Field(default="Today", description="An incident's window: the day it is")
    clock_utc: str = Field(default="UTC", description="The network face's clock: after the time in UTC")
    clock_ntp: str = Field(default="NTP", description="The network face's clock: before how far a host's clock is off its time source")
    critical_switch_confirm: str = Field(
        default="Are you sure you want to turn off {label}?",
        description="A critical switch's window: what turning it off asks first, unless it says; `{label}` is replaced",
    )
    critical_switch_on: str = Field(default="On", description="A critical switch's window: the key that turns it on")
    critical_switch_off: str = Field(default="Off", description="A critical switch's window: the key that turns it off")
    critical_switch_turn_off: str = Field(
        default="Turn off", description="A critical switch's window: the answer that turns it off"
    )
    critical_switch_cancel: str = Field(
        default="Cancel", description="A critical switch's window: the button that leaves it on"
    )
    route_tools_title: str = Field(
        default="Travel routes",
        description="The route controls' window: its heading",
    )
    route_tools_empty: str = Field(
        default="No routes are currently displayed.",
        description="The route controls' window: what it says with no route on the map",
    )
    route_tools_via: str = Field(
        default="via {count} points",
        description="The route controls' window: a route's via pins; `{count}` is replaced",
    )
    route_tools_cached: str = Field(
        default="Cached {when}",
        description="The route controls' window: when a route's base was built; `{when}` is replaced",
    )
    route_tools_when: str = Field(
        default="{day} · {time}",
        description="The route controls' window: when a base built today or yesterday was built; `{day}` and `{time}` are replaced",
    )
    route_tools_age: str = Field(
        default="{age} ago · {weekday} {time}",
        description="The route controls' window: when a base older than yesterday was built; `{age}`, `{weekday}` and `{time}` are replaced",
    )
    route_tools_today: str = Field(
        default="today",
        description="The route controls' window: a base built today, in its cached line and question",
    )
    route_tools_yesterday: str = Field(
        default="yesterday",
        description="The route controls' window: a base built yesterday, in its cached line and question",
    )
    route_tools_just_now: str = Field(
        default="just now",
        description="The route controls' window: a base built in the last minute",
    )
    route_tools_day: str = Field(
        default="day",
        description="The route controls' window: a base's age, one day",
    )
    route_tools_days: str = Field(
        default="days",
        description="The route controls' window: a base's age in days",
    )
    route_tools_week: str = Field(
        default="week",
        description="The route controls' window: a base's age, one week",
    )
    route_tools_weeks: str = Field(
        default="weeks",
        description="The route controls' window: a base's age in weeks",
    )
    route_tools_month: str = Field(
        default="month",
        description="The route controls' window: a base's age, one month",
    )
    route_tools_months: str = Field(
        default="months",
        description="The route controls' window: a base's age in months",
    )
    route_tools_year: str = Field(
        default="year",
        description="The route controls' window: a base's age, one year",
    )
    route_tools_years: str = Field(
        default="years",
        description="The route controls' window: a base's age in years",
    )
    route_tools_confirm_age: str = Field(
        default="Replace the route from {age} ago?",
        description="The route controls' window: what a row asks before replacing a base older than yesterday; `{age}` is replaced",
    )
    route_tools_confirm_unknown: str = Field(
        default="Replace this route?",
        description="The route controls' window: what a row asks before replacing a base it has no time for",
    )
    route_tools_unknown: str = Field(
        default="Unknown",
        description="The route controls' window: a distance or time it does not have",
    )
    route_tools_unknown_destination: str = Field(
        default="Unknown destination",
        description="The route controls' window: a route with no destination",
    )
    route_tools_regenerate_route: str = Field(
        default="Replace the route for {name}",
        description="The route controls' window: what a screen reader calls a route's refresh icon; `{name}` is replaced",
    )
    route_tools_regenerating: str = Field(
        default="Replacing the route for {name}",
        description="The route controls' window: what a screen reader calls a route's refresh icon while it runs; `{name}` is replaced",
    )
    route_tools_regenerated: str = Field(
        default="Route replaced · conditions in ~{minutes} min",
        description="The route controls' window: a route's base replaced; `{minutes}` is replaced with how long until Home Assistant next reads its conditions",
    )
    route_tools_regenerated_untimed: str = Field(
        default="Route replaced",
        description="The route controls' window: a route's base replaced, when Home Assistant doesn't say when its conditions are next read",
    )
    route_tools_failed: str = Field(
        default="Could not replace the route",
        description="The route controls' window: a replacement that failed without saying why",
    )
    route_tools_confirm: str = Field(
        default="Replace {day}'s route?",
        description="The route controls' window: what a row asks before replacing a base built today or yesterday; `{day}` is replaced",
    )
    route_tools_regenerate: str = Field(
        default="Replace",
        description="The route controls' window: the answer that is held to replace a route's base",
    )
    route_tools_cancel: str = Field(
        default="Keep",
        description="The route controls' window: the answer that keeps a route's base as it is",
    )


BLANK_FACE_CONTENT = "blank"
DASHBOARD_FACE_CONTENT = "dashboard"
CUSTOM_FACE_CONTENT = "custom"
CAMERA_GRID_FACE_CONTENT = "camera-grid"
CAMERA_HERO_FACE_CONTENT = "camera-hero"
WEATHER_FACE_CONTENT = "weather"
GUEST_FACE_CONTENT = "guest"
DEPARTURE_FACE_CONTENT = "departure"
NETWORK_FACE_CONTENT = "network"

FACE_DIRECTORY = "faces"
FACE_ENTRYPOINT = "index.html"

# A page name is one directory under `faces/`, never a path into one. Anything that could
# climb out of the resources directory is rejected here rather than guarded at every reader.
SAFE_PAGE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def is_safe_page_name(name: str) -> bool:
    return SAFE_PAGE_NAME.match(name) is not None


def as_camera(value: Any) -> Any:
    """Reads a camera named on its own as an entity id.

    A wall of cameras is mostly entity ids and nothing else, and writing each one as a mapping
    to say so is noise. The long form is still there for a tile that wants a title or a refresh
    rate of its own, and both arrive as a whole camera.
    """

    return {"entity_id": value} if isinstance(value, str) else value


CameraEntry = Annotated[Camera, BeforeValidator(as_camera)]
CameraRow = Annotated[list[CameraEntry], Field(min_length=1)]


class MapCamera(Camera):
    """One of a list of maps, the dashboard's or a departure face's: shown while `visible_when` is on, or, last, whenever none is."""

    visible_when: str | None = Field(
        default=None,
        description="Show this map while the entity is `on`; unset on the last, the one shown otherwise",
    )


def as_maps(value: Any) -> Any:
    """Reads a single map as a list of one, which is what a face with nothing to swap in has."""

    return value if isinstance(value, list) else [value]


MapCameraEntry = Annotated[MapCamera, BeforeValidator(as_camera)]
MapCameras = Annotated[list[MapCameraEntry], BeforeValidator(as_maps), Field(min_length=1)]

MAP_FALLBACK_MESSAGE = (
    "{owner} ends with the camera it shows when no other is on, the only one without `visible_when`."
)


def require_a_map_to_fall_back_to(maps: list[MapCamera], owner: str) -> None:
    """Refuses a list of maps that could leave nothing showing, or a map that could never show."""

    *swapped_in, fallback = maps

    if fallback.visible_when or any(camera.visible_when is None for camera in swapped_in):
        raise ValueError(MAP_FALLBACK_MESSAGE.format(owner=owner))

# What a popup's window is shaped to until it is told otherwise: most cameras are 16:9.
DEFAULT_POPUP_RATIO = 16 / 9


class Popup(BaseModel):
    """A camera that comes up over whatever face is showing, for as long as a sensor is on.

    It belongs to no face, so it is the same on every one, and every panel shows it unless its
    profile says `popups: false`. A tap on the glass around it puts it away until the sensor has
    gone off and come on again.
    """

    entity_id: str = Field(description="A binary sensor: the camera is up while it is `on`")
    camera: CameraEntry
    ratio: float = Field(
        default=DEFAULT_POPUP_RATIO,
        gt=0,
        description="The picture's width over its height, which the window is shaped to before it has a frame",
    )


class FaceOptions(BaseModel):
    """Options a face's renderer reads, and what they put on a panel.

    Each renderer's options say which entities its cards read and which they act on, so the
    allowlists grow with the faces a config puts up rather than being listed a second time.
    """

    @property
    def cameras(self) -> list[Camera]:
        return []

    @property
    def entities(self) -> list[str]:
        """Everything the face reads, controls included."""

        return []

    @property
    def controls(self) -> list[str]:
        """Everything the face draws as something to press or drag."""

        return []

    @property
    def events(self) -> list[str]:
        """Every event the face fires itself."""

        return []


class CameraFaceOptions(FaceOptions):
    """Options for a face that draws cameras.

    The cameras are enumerated rather than left to the renderer, because the snapshot endpoint
    fetches for the entities the config names and nothing else.
    """

    @property
    def cameras(self) -> list[Camera]:
        raise NotImplementedError


class CameraGridOptions(CameraFaceOptions):
    """A grid of cameras: one inner list per row, each read left to right.

    Rows need not be the same length. A short one's tiles share the width between them rather
    than leaving a hole, which is what a wall of an odd number of cameras wants.
    """

    rows: list[CameraRow] = Field(min_length=1)

    @property
    def cameras(self) -> list[Camera]:
        return [camera for row in self.rows for camera in row]


class CameraHeroOptions(CameraFaceOptions):
    """One camera at size, with the rest stacked in a column beside it."""

    hero: CameraEntry
    side: list[CameraEntry] = Field(default_factory=list)

    @property
    def cameras(self) -> list[Camera]:
        return [self.hero, *self.side]


FRAME_SCHEMES = ("http://", "https://")
UNFRAMEABLE_URL_MESSAGE = "Frame `{url}` is not an http or https address."


class Frame(BaseModel):
    """Somebody else's page, drawn edge to edge with nothing of the panel's around it.

    `title` is never drawn; it is what the page is called to anything reading the panel rather
    than looking at it. A frame takes no touches unless it is `interactive`, because a touch that
    reaches the page is a swipe that never reaches the cube.
    """

    url: str
    title: str | None = None
    interactive: bool = Field(default=False, description="Let touches reach the page instead of turning the cube")

    @model_validator(mode="after")
    def require_web_address(self) -> Self:
        if not self.url.startswith(FRAME_SCHEMES):
            raise ValueError(UNFRAMEABLE_URL_MESSAGE.format(url=self.url))

        return self


# RainViewer serves its free radar tiles no closer than this; past it, every tile is a
# placeholder saying so.
RAINVIEWER_MAX_ZOOM = 7
DEFAULT_RADAR_RINGS = [25.0, 50.0, 100.0]
DEFAULT_RADAR_FRAME_SECONDS = 0.2
DEFAULT_RADAR_PAUSE_SECONDS = 0.5


class DistanceUnit(StrEnum):
    MILES = "mi"
    KILOMETRES = "km"


class Radar(BaseModel):
    """The last couple of hours of rain, looped over a dark map centred on the weather's zone.

    The map neither pans nor zooms. It is the same stretch of country every time, which is what
    makes it readable from across a room.
    """

    zoom: int = Field(
        default=RAINVIEWER_MAX_ZOOM,
        ge=1,
        le=RAINVIEWER_MAX_ZOOM,
        description="How close the map is; RainViewer's free radar goes no closer than 7",
    )
    rings: list[float] = Field(
        default_factory=lambda: list(DEFAULT_RADAR_RINGS),
        description="Distances from home to draw a ring at",
    )
    ring_unit: DistanceUnit = DistanceUnit.MILES
    frame_seconds: float = Field(default=DEFAULT_RADAR_FRAME_SECONDS, gt=0)
    pause_seconds: float = Field(
        default=DEFAULT_RADAR_PAUSE_SECONDS,
        ge=0,
        description="How long the newest frame holds before the loop starts over",
    )


class RadarTile(BaseModel):
    """A tile that is a radar, written `radar:` on its own for the defaults."""

    radar: Radar = Field(default_factory=Radar)

    @field_validator("radar", mode="before")
    @classmethod
    def default_when_bare(cls, value: Any) -> Any:
        return {} if value is None else value


FRAME_TILE = "frame"
RADAR_TILE = "radar"
CAMERA_TILE = "camera"
FRAME_KEY = "url"
RADAR_KEY = "radar"


def tile_kind(value: Any) -> str:
    """A tile naming a `url` is a frame and one naming `radar` is a radar. Anything else, a bare
    entity id included, is a camera."""

    if isinstance(value, Frame):
        return FRAME_TILE

    if isinstance(value, RadarTile):
        return RADAR_TILE

    if isinstance(value, dict):
        if FRAME_KEY in value:
            return FRAME_TILE

        if RADAR_KEY in value:
            return RADAR_TILE

    return CAMERA_TILE


WeatherTile = Annotated[
    Annotated[Frame, Tag(FRAME_TILE)]
    | Annotated[RadarTile, Tag(RADAR_TILE)]
    | Annotated[CameraEntry, Tag(CAMERA_TILE)],
    Discriminator(tile_kind),
]


class WeatherFaceOptions(CameraFaceOptions):
    """Tiles laid out after the weather face's own cards, filling its grid left to right.

    A tile is a camera, written as it would be on a camera face, a frame, or a radar. With no
    tiles the face is its own cards alone.
    """

    tiles: list[WeatherTile] = Field(default_factory=list)

    @property
    def cameras(self) -> list[Camera]:
        return [tile for tile in self.tiles if isinstance(tile, Camera)]

    @property
    def radars(self) -> list[Radar]:
        return [tile.radar for tile in self.tiles if isinstance(tile, RadarTile)]


WIFI_SECURITY_TYPES = ("WPA", "WEP", "nopass")


QR_DATA_PLACEHOLDER = "{data}"
QR_URL_WITHOUT_DATA_MESSAGE = f"`qr_url` has nowhere to put the network: it needs `{QR_DATA_PLACEHOLDER}` in it."


class Wifi(BaseModel):
    """A network a guest can join: its name and password as text, and as a code a phone scans.

    Both come from entities rather than the config, so changing the password in Home Assistant is
    all it takes for every panel to show the new one. The code is drawn by a page of the
    installation's choosing, framed: `qr_url` is its address with `{data}` where the network goes
    and, optionally, `{size}` where the side of the code goes, in pixels.
    """

    ssid_entity_id: str
    password_entity_id: str
    security: str = Field(default=WIFI_SECURITY_TYPES[0], pattern=f"^({'|'.join(WIFI_SECURITY_TYPES)})$")
    hidden: bool = Field(default=False, description="Whether the network hides its name, which the code has to say")
    qr_url: str | None = Field(default=None, description="A page drawing the code, with `{data}` and `{size}` in it")

    @model_validator(mode="after")
    def require_framed_code(self) -> Self:
        if self.qr_url is None:
            return self

        if not self.qr_url.startswith(FRAME_SCHEMES):
            raise ValueError(UNFRAMEABLE_URL_MESSAGE.format(url=self.qr_url))

        if QR_DATA_PLACEHOLDER not in self.qr_url:
            raise ValueError(QR_URL_WITHOUT_DATA_MESSAGE)

        return self


# What a slider can be dragged to set, by domain.
LIGHT_DOMAIN = "light"
COVER_DOMAIN = "cover"
SLIDER_DOMAINS = (LIGHT_DOMAIN, COVER_DOMAIN)
UNSLIDABLE_ENTITY_MESSAGE = "Slider `{entity_id}` is not a light or a cover, so there is nothing to drag it to."


class Slider(BaseModel):
    """A bar dragged along to set a light's brightness or a cover's position, and tapped to switch it.

    A tap toggles it, unless it has a `toggle_position`: then a tap shuts it if it is open at all,
    and opens it to that position if it is shut. Slatted blinds, which are level at half way and
    shut both all the way down and all the way up, want 50.
    """

    entity_id: str
    label: str
    icon: str
    toggle_position: int | None = Field(
        default=None,
        ge=1,
        le=100,
        description="Where a tap opens it to, and shuts it from; unset, a tap toggles it",
    )
    fill: SliderFill = SliderFill.NEUTRAL

    @model_validator(mode="after")
    def require_slidable_domain(self) -> Self:
        domain, _, _ = self.entity_id.partition(".")
        if domain not in SLIDER_DOMAINS:
            raise ValueError(UNSLIDABLE_ENTITY_MESSAGE.format(entity_id=self.entity_id))

        return self


# What the middle of a light's colour wheel sets it to, as a CIE xy point: the warm white of the
# "full" light profile.
DEFAULT_LIGHT_XY = (0.469, 0.403)
XY_POINT_LENGTH = 2


class LightDefaults(BaseModel):
    """What every light the panel can colour shares: the room's light, and the floorplan's."""

    default_xy: list[Annotated[float, Field(ge=0, le=1)]] = Field(
        default_factory=lambda: list(DEFAULT_LIGHT_XY),
        min_length=XY_POINT_LENGTH,
        max_length=XY_POINT_LENGTH,
        description="What the middle of a light's colour wheel sets it to, as a CIE xy point",
    )


DEFAULT_LIGHT_ICON = "mdi:lightbulb"
DEFAULT_LIGHT_OFF_ICON = "mdi:lightbulb-off"
UNDIALABLE_ENTITY_MESSAGE = "The room's light `{entity_id}` is not a light."


class Light(BaseModel):
    """The room's light, drawn large: a bulb that switches it inside an arc that dims it."""

    entity_id: str
    icon: str = DEFAULT_LIGHT_ICON
    off_icon: str = DEFAULT_LIGHT_OFF_ICON
    fill: SliderFill = Field(
        default=SliderFill.LIGHT,
        description="What the brightness bar in its colour window is filled with",
    )

    @model_validator(mode="after")
    def require_light(self) -> Self:
        if domain_of(self.entity_id) != LIGHT_DOMAIN:
            raise ValueError(UNDIALABLE_ENTITY_MESSAGE.format(entity_id=self.entity_id))

        return self


DEFAULT_ALARM_MINUTE_STEP = 15
MINUTES_PER_HOUR = 60


class Alarm(BaseModel):
    """An alarm clock: a switch that arms it, and the time it goes off at.

    What happens when it goes off is Home Assistant's business. The panel only sets the two.
    """

    enabled_entity_id: str
    time_entity_id: str
    minute_step: int = Field(
        default=DEFAULT_ALARM_MINUTE_STEP,
        ge=1,
        le=MINUTES_PER_HOUR,
        description="How far one press of the minutes moves them",
    )


class GuestTravel(BaseModel):
    """A guest's flight out, shown in the network's place until it has left.

    `visible_when` is on while a flight is tracked, and its `stage` attribute says how the flight is
    doing; `entity_id` holds the flight's details in its attributes, `mode` among them, which says
    whether it is a departure.
    """

    visible_when: str
    entity_id: str


class GuestFaceOptions(FaceOptions):
    """What a guest room's panel needs: their flight, the network, the room, the time, and when to wake."""

    travel: GuestTravel | None = None
    wifi: Wifi | None = None
    light: Light | None = None
    sliders: list[Slider] = Field(default_factory=list)
    toggles: list[Toggle] = Field(default_factory=list)
    alarm: Alarm | None = None

    @property
    def entities(self) -> list[str]:
        entities = [*self.controls]

        if self.travel:
            entities += [self.travel.visible_when, self.travel.entity_id]

        if self.wifi:
            entities += [self.wifi.ssid_entity_id, self.wifi.password_entity_id]

        entities += [toggle.visible_when for toggle in self.toggles if toggle.visible_when]

        return entities

    @property
    def controls(self) -> list[str]:
        controls = [self.light.entity_id] if self.light else []
        controls += [slider.entity_id for slider in self.sliders]
        controls += [toggle.entity_id for toggle in self.toggles]

        if self.alarm:
            controls += [self.alarm.enabled_entity_id, self.alarm.time_entity_id]

        return controls


DEPARTURE_MAP_OWNER = "A departure face's `map`"
DASHBOARD_CAMERA_OWNER = "The dashboard's `camera`"
USUAL_WITHOUT_DEPARTURE_MESSAGE = "`usual_entity_id` is for a route with no `departure_entity_id`; a trip is coloured by when to leave."


class TravelTime(BaseModel):
    """A route's travel time, in minutes, from a sensor that reads below nought while the route is
    not being kept up to date.

    A route tied to a particular trip names the sensor holding when to leave for it, as a Unix
    timestamp; one that is always there to be read, like a commute, names none and shows its
    minutes alone. Any route may name the person taking it, whose phone it is sent to; while they
    are anywhere but home they have left or are leaving from somewhere else, so a trip keeps its
    countdown but not its colour, and its window says where they are.
    """

    entity_id: str
    name: str
    short_name: str | None = Field(
        default=None,
        description="What the card calls the route, where `name` is too long for it; its window still says `name`",
    )
    departure_entity_id: str | None = Field(
        default=None,
        description="A sensor holding when to leave, as a Unix timestamp, or anything else when it cannot be known",
    )
    person_entity_id: str | None = Field(
        default=None,
        description="Who takes the route: whose phone it is sent to, and while they are not home, not drawn as due",
    )

    # Details of the route, each left unshown when unset.
    free_flow_entity_id: str | None = Field(
        default=None,
        description="The same route's minutes with no traffic, so the window can say what traffic adds",
    )
    distance_entity_id: str | None = Field(default=None, description="How far the route is, in its own unit")
    destination_entity_id: str | None = Field(default=None, description="Where the route goes")
    destination_attribute: str | None = Field(
        default=None,
        description="The attribute of `destination_entity_id` holding the place, if not its state",
    )
    calendar_entity_id: str | None = Field(
        default=None,
        description="The calendar whose event the trip is for: its title, start, and location",
    )
    checked_entity_id: str | None = Field(
        default=None,
        description="When the route's time was last asked for: a timestamp sensor or an input_datetime",
    )

    # What a route that is always there usually takes at this time of day, to say when it is slower.
    usual_entity_id: str | None = Field(
        default=None,
        description="The route's usual minutes around now, for a route with no departure sensor",
    )

    @model_validator(mode="after")
    def require_usual_only_without_departure(self) -> Self:
        if self.usual_entity_id and self.departure_entity_id:
            raise ValueError(USUAL_WITHOUT_DEPARTURE_MESSAGE)

        return self

    @property
    def entities(self) -> list[str]:
        named = (
            self.entity_id,
            self.departure_entity_id,
            self.person_entity_id,
            self.free_flow_entity_id,
            self.distance_entity_id,
            self.destination_entity_id,
            self.calendar_entity_id,
            self.checked_entity_id,
            self.usual_entity_id,
        )

        return [entity_id for entity_id in named if entity_id]


class MapsLink(StrEnum):
    """Which maps a route sent to a phone opens in."""

    APPLE = "apple"
    GOOGLE = "google"


SOON_BEFORE_IMMINENT_MESSAGE = "`soon_minutes` comes before `imminent_minutes`, so it cannot be fewer."
DEFAULT_DEPARTURE_IMMINENT_MINUTES = 5
DEFAULT_DEPARTURE_SOON_MINUTES = 15
SLOWER_BEFORE_MUCH_SLOWER_MESSAGE = "`much_slower_percent` comes after `slower_percent`, so it cannot be fewer."
DEFAULT_SLOWER_PERCENT = 10
DEFAULT_MUCH_SLOWER_PERCENT = 20
TRAFFIC_SLOWER_BEFORE_MUCH_SLOWER_MESSAGE = (
    "`traffic_much_slower_minutes` and `traffic_much_slower_percent` come after "
    "`traffic_slower_minutes` and `traffic_slower_percent`, so neither can be fewer."
)
DEFAULT_TRAFFIC_SLOWER_MINUTES = 8
DEFAULT_TRAFFIC_SLOWER_PERCENT = 40
DEFAULT_TRAFFIC_MUCH_SLOWER_MINUTES = 15
DEFAULT_TRAFFIC_MUCH_SLOWER_PERCENT = 75
DEFAULT_LEAVE_NOW_ICON = "mdi:run-fast"
DEFAULT_DEPARTED_ICON = "mdi:account-arrow-right-outline"


class RouteTools(BaseModel):
    """The map whose displayed base routes can be rebuilt from a panel."""

    entity_id: str
    map_entity_id: str


class DepartureFaceOptions(CameraFaceOptions):
    """What to look at on the way out: the traffic, and how long the trips under way will take.

    A trip tied to a time to leave counts down to it, and breathes as that time nears: in the
    primary colour once it is soon, and the secondary once it is imminent or gone, as the fuel
    gauges go from one to the other as a tank runs down. A route that is always there, given its
    usual time, takes the same colours once it is slower than usual and once it is much slower;
    with none, from what traffic adds over its free-flow minutes.
    The fuel gauges are the dashboard's own,
    from the top-level `fuel` block, so the two faces cannot disagree about which vehicles there
    are.
    """

    map: MapCameras
    route_tools: RouteTools | None = None
    travel_times: list[TravelTime] = Field(min_length=1)
    send_event: str | None = Field(
        default=None,
        description="An event a route's window fires to send the route to its person's phone; unset, no button",
    )
    maps: MapsLink = Field(
        default=MapsLink.APPLE,
        description="Which maps a route sent to a phone opens in, carried with `send_event`",
    )
    imminent_minutes: float = Field(
        default=DEFAULT_DEPARTURE_IMMINENT_MINUTES,
        ge=0,
        description="Minutes before a trip's time to leave that it is imminent",
    )
    soon_minutes: float = Field(
        default=DEFAULT_DEPARTURE_SOON_MINUTES,
        ge=0,
        description="Minutes before a trip's time to leave that it is soon",
    )
    show_within_minutes: float | None = Field(
        default=None,
        ge=0,
        description="Minutes before a trip's time to leave that it first shows; unset, as soon as it has a travel time",
    )
    slower_percent: float = Field(
        default=DEFAULT_SLOWER_PERCENT,
        ge=0,
        description="How far over its usual time, in percent, a route that is always there is slower",
    )
    much_slower_percent: float = Field(
        default=DEFAULT_MUCH_SLOWER_PERCENT,
        ge=0,
        description="How far over its usual time, in percent, a route that is always there is much slower",
    )

    # With no usual time to go by, a route that is always there is judged by what traffic adds
    # over its free-flow minutes instead, and has to be over both the minutes and the percent.
    traffic_slower_minutes: float = Field(
        default=DEFAULT_TRAFFIC_SLOWER_MINUTES,
        ge=0,
        description="Minutes traffic has to add, with `traffic_slower_percent`, for a route with no usual time to be slower",
    )
    traffic_slower_percent: float = Field(
        default=DEFAULT_TRAFFIC_SLOWER_PERCENT,
        ge=0,
        description="Percent over free flow traffic has to add, with `traffic_slower_minutes`, for it to be slower",
    )
    traffic_much_slower_minutes: float = Field(
        default=DEFAULT_TRAFFIC_MUCH_SLOWER_MINUTES,
        ge=0,
        description="Minutes traffic has to add, with `traffic_much_slower_percent`, for it to be much slower",
    )
    traffic_much_slower_percent: float = Field(
        default=DEFAULT_TRAFFIC_MUCH_SLOWER_PERCENT,
        ge=0,
        description="Percent over free flow traffic has to add, with `traffic_much_slower_minutes`, for it to be much slower",
    )
    leave_now_icon: str = Field(
        default=DEFAULT_LEAVE_NOW_ICON,
        description="What a trip shows in place of its countdown once its time to leave has come",
    )
    departed_icon: str = Field(
        default=DEFAULT_DEPARTED_ICON,
        description="What a trip shows instead, in grey, once its time has come and its person has gone",
    )
    incidents_entity_id: str | None = Field(
        default=None,
        description="A sensor whose `incidents` attribute lists the traffic incidents to raise a banner over the map for",
    )
    banner_entity_id: str | None = Field(
        default=None,
        description="A sensor whose `message`, `detail`, `icon` and `color` attributes raise an outlined band over the map while it is on",
    )

    @model_validator(mode="after")
    def require_soon_before_imminent(self) -> Self:
        if self.soon_minutes < self.imminent_minutes:
            raise ValueError(SOON_BEFORE_IMMINENT_MESSAGE)

        return self

    @model_validator(mode="after")
    def require_slower_before_much_slower(self) -> Self:
        if self.much_slower_percent < self.slower_percent:
            raise ValueError(SLOWER_BEFORE_MUCH_SLOWER_MESSAGE)

        return self

    @model_validator(mode="after")
    def require_traffic_slower_before_much_slower(self) -> Self:
        if (
            self.traffic_much_slower_minutes < self.traffic_slower_minutes
            or self.traffic_much_slower_percent < self.traffic_slower_percent
        ):
            raise ValueError(TRAFFIC_SLOWER_BEFORE_MUCH_SLOWER_MESSAGE)

        return self

    @model_validator(mode="after")
    def require_a_map_to_fall_back_to(self) -> Self:
        require_a_map_to_fall_back_to(self.map, DEPARTURE_MAP_OWNER)

        if self.route_tools and self.route_tools.map_entity_id not in [camera.entity_id for camera in self.map]:
            raise ValueError("Route tools must name one of the departure face's maps")

        return self

    @property
    def cameras(self) -> list[Camera]:
        return list(self.map)

    @property
    def entities(self) -> list[str]:
        routes = [entity_id for travel in self.travel_times for entity_id in travel.entities]
        maps = [camera.visible_when for camera in self.map if camera.visible_when]
        tools = [self.route_tools.entity_id] if self.route_tools else []

        bands = [entity_id for entity_id in (self.incidents_entity_id, self.banner_entity_id) if entity_id]

        return routes + maps + tools + bands

    @property
    def events(self) -> list[str]:
        return [self.send_event] if self.send_event else []


# What a stop on the network map reads as up, unless it says otherwise: a connectivity sensor's own.
DEFAULT_UP_STATES = ["on"]


SWITCH_KEY = "switch"
# As long as a master is held to clear it: the panel's one length for a deliberate press.
DEFAULT_CRITICAL_HOLD_SECONDS = 1.0
MAP_SWITCH_MESSAGE = "The network map takes no `switch`: it shows what is up, and switches nothing."


class CriticalSwitch(BaseModel):
    """A switch held behind a card, for something that should not go off by accident.

    Holding the card opens a window with the switch in it. Turning it on goes straight through;
    turning it off asks first, for as long as it is on. While it is off the card says so, unless
    told not to.
    """

    entity_id: str = Field(description="What the switch toggles, in a domain the panel may toggle")
    label: str = Field(description="What the switch is called, across its window's band")
    confirm: str | None = Field(
        default=None, description="What turning it off asks first; `labels.critical_switch_confirm` until it is given"
    )
    advise_when_off: bool = Field(
        default=True, description="Breathe the card's frame and title in the secondary colour while it is off"
    )
    hold_seconds: float = Field(
        default=DEFAULT_CRITICAL_HOLD_SECONDS, gt=0, description="How long the answer that turns it off is held down"
    )


def _refuse_a_switch(data: Any) -> Any:
    if isinstance(data, dict) and SWITCH_KEY in data:
        raise ValueError(MAP_SWITCH_MESSAGE)

    return data


class NetworkStop(BaseModel):
    """One stop on a network face's map.

    A stop with `branches` is an interchange: each branch leaves it on a rail of its own to the
    right, and a branch can branch again. An `inline` stop is something the line runs through
    rather than stops at, such as the DNS every lookup passes, and is drawn across the line.
    """

    name: str
    name_entity_id: str | None = Field(
        default=None, description="Named by this entity's state, `name` until it has one"
    )
    entity_id: str | None = Field(default=None, description="Whether the stop is up, read against `up_states`")
    up_states: list[str] = Field(default_factory=lambda: list(DEFAULT_UP_STATES))
    latency_entity_id: str | None = Field(default=None, description="Milliseconds to the stop, shown at the right")
    inline: bool = Field(default=False, description="Drawn across the line rather than as a stop on it")
    branches: list["NetworkStop"] = Field(default_factory=list)
    branches_entity_id: str | None = Field(
        default=None,
        description="A sensor whose `branches` attribute lists more, each one's `name` and whether it is `up`, drawn after `branches`",
    )

    _no_switch = model_validator(mode="before")(_refuse_a_switch)

    @property
    def entities(self) -> list[str]:
        own = (self.name_entity_id, self.entity_id, self.latency_entity_id, self.branches_entity_id)
        named = [entity_id for entity_id in own if entity_id]

        return named + [entity_id for branch in self.branches for entity_id in branch.entities]


class NetworkMap(BaseModel):
    """The network drawn as a rail map: the internet above, the house below.

    `upstream` are the places outside the house the line reaches, each rising off its head on a
    rail of its own. `line` runs down from the head, the first stop being where the house meets
    the internet.
    """

    upstream: list[NetworkStop] = Field(default_factory=list)
    line: list[NetworkStop] = Field(min_length=1)

    _no_switch = model_validator(mode="before")(_refuse_a_switch)

    @property
    def entities(self) -> list[str]:
        return [entity_id for stop in (*self.upstream, *self.line) for entity_id in stop.entities]


# How far back the corner's charts run, and the most the proxy's history will give; and the
# latencies from which the internet is slow, and slower.
DEFAULT_WAN_HISTORY_MINUTES = 60
MAX_WAN_HISTORY_MINUTES = 24 * 60
DEFAULT_LATENCY_BUSY_MS = 50
DEFAULT_LATENCY_FULL_MS = 100


class NetworkWan(BaseModel):
    """The house's way out: whether it is up and for how long, the address it goes by, and what is crossing it.

    `entity_id`'s history is the day of uptime drawn under the address, so it wants a sensor whose
    state changes only when the connection does, rather than one rebuilt on every reload.
    """

    entity_id: str = Field(description="Whether the connection is up, read against `up_states`")
    up_states: list[str] = Field(default_factory=lambda: list(DEFAULT_UP_STATES))
    address_entity_id: str | None = Field(default=None, description="The address the house goes by outside")
    download_entity_id: str | None = None
    upload_entity_id: str | None = None
    latency_entity_id: str | None = Field(default=None, description="Milliseconds to the internet, beside the rates")
    history_minutes: int = Field(
        default=DEFAULT_WAN_HISTORY_MINUTES,
        gt=0,
        le=MAX_WAN_HISTORY_MINUTES,
        description="How far back each reading's chart runs",
    )
    latency_busy_ms: float = Field(
        default=DEFAULT_LATENCY_BUSY_MS, gt=0, description="Latency from which it is drawn primary"
    )
    latency_full_ms: float = Field(
        default=DEFAULT_LATENCY_FULL_MS, gt=0, description="Latency from which it is drawn secondary"
    )
    download_capacity: float | None = Field(
        default=None, gt=0, description="What the plan carries down, in the rate's unit"
    )
    upload_capacity: float | None = Field(
        default=None, gt=0, description="What the plan carries up, in the rate's unit"
    )

    @property
    def entities(self) -> list[str]:
        named = (
            self.entity_id,
            self.address_entity_id,
            self.download_entity_id,
            self.upload_entity_id,
            self.latency_entity_id,
        )

        return [entity_id for entity_id in named if entity_id]


# How often a host's heartbeat sensor changes, unless it says otherwise: once a minute.
DEFAULT_HEARTBEAT_SECONDS = 60


HOST_WITHOUT_NAME_MESSAGE = "A network host needs a `name`, a `name_entity_id`, or both."


class NetworkHost(BaseModel):
    """A machine worth a card of its own: whether it has stayed up, how hard it is working, and its power.

    How hard it is working comes either from one sensor's `metrics_entity_id` attributes, as
    fractions, or from a sensor apiece, as percentages. The uptime strip is a connection
    sensor's history, or, for the host doing the pinging, which cannot see itself drop out, the
    gaps in a heartbeat's. Its name is `name`, or the state of `name_entity_id`, for a host known
    by its role, whichever machine is filling it.
    """

    name: str | None = None
    name_entity_id: str | None = Field(
        default=None, description="Named by this entity's state, `name` until it has one"
    )
    connection_entity_id: str | None = Field(
        default=None, description="A connectivity sensor; its history is the card's uptime strip"
    )
    heartbeat_entity_id: str | None = Field(
        default=None,
        description="A sensor that changes every `heartbeat_seconds`, whose gaps are the uptime strip in place of a connection",
    )
    heartbeat_seconds: int = Field(default=DEFAULT_HEARTBEAT_SECONDS, gt=0)
    booted_entity_id: str | None = Field(
        default=None, description="When the host last booted, for how long it has been up"
    )
    booted_attribute: str | None = Field(
        default=None, description="Read the boot time from this attribute rather than the state"
    )
    address_entity_id: str | None = None
    latency_entity_id: str | None = None
    metrics_entity_id: str | None = Field(
        default=None,
        description="A sensor whose `cpu_utilization`, `memory_utilization` and `disk_utilization` attributes are fractions",
    )
    cpu_entity_id: str | None = Field(default=None, description="A sensor whose state is the CPU in use, in percent")
    memory_entity_id: str | None = Field(
        default=None, description="A sensor whose state is the memory in use, in percent"
    )
    disk_entity_id: str | None = Field(default=None, description="A sensor whose state is the disk in use, in percent")
    ups_entity_id: str | None = Field(
        default=None,
        description="A UPS whose state is `normal` on mains, with `capacity` and `runtime_remaining` attributes",
    )
    switch: CriticalSwitch | None = Field(
        default=None, description="Held behind the card; the host's own alerts outrank its advisory"
    )

    @model_validator(mode="after")
    def require_a_name(self) -> Self:
        if self.name is None and self.name_entity_id is None:
            raise ValueError(HOST_WITHOUT_NAME_MESSAGE)

        return self

    @property
    def entities(self) -> list[str]:
        named = (
            self.name_entity_id,
            self.connection_entity_id,
            self.heartbeat_entity_id,
            self.booted_entity_id,
            self.address_entity_id,
            self.latency_entity_id,
            self.metrics_entity_id,
            self.cpu_entity_id,
            self.memory_entity_id,
            self.disk_entity_id,
            self.ups_entity_id,
            self.switch.entity_id if self.switch else None,
        )

        return [entity_id for entity_id in named if entity_id]


DEFAULT_CONTAINERS_COLUMNS = 2
DEFAULT_CONTAINERS_SIZE = "small"


class NetworkContainersSummary(BaseModel):
    """A last row under a card's containers: an icon, what it is, and a reading shown as it is."""

    label: str
    icon: str | None = None
    entity_id: str
    attribute: str | None = Field(default=None, description="Read the value from this attribute rather than the state")


class NetworkContainers(BaseModel):
    """A host's containers, from one sensor listing them."""

    name: str = Field(description="The host they run on, as the card is titled")
    entity_id: str = Field(
        description="A sensor whose `containers` attribute lists each one's `name`, `state`, `status`, `uptime` and optionally `detail`"
    )
    columns: int = Field(
        default=DEFAULT_CONTAINERS_COLUMNS,
        ge=1,
        description="The hosts' columns the card spans, and the columns its list runs down",
    )
    size: Literal["small", "regular"] = Field(
        default=DEFAULT_CONTAINERS_SIZE,
        description="`small` to fit a long list, or `regular` to set its rows as a card of readings sets its own",
    )
    show_jobs: bool = Field(
        default=False,
        description="List one-shot jobs that finished cleanly; a job that failed is listed either way",
    )
    summary: NetworkContainersSummary | None = None
    switch: CriticalSwitch | None = None

    @property
    def entities(self) -> list[str]:
        entities = [self.entity_id] + ([self.summary.entity_id] if self.summary else [])

        return entities + ([self.switch.entity_id] if self.switch else [])


class NetworkVip(BaseModel):
    """A virtual address, and which host holds it: a reading that is a host's name, `offline`, or `split brain (...)`."""

    name: str
    entity_id: str
    attribute: str | None = Field(default=None, description="Read the holder from this attribute rather than the state")


class NetworkStat(BaseModel):
    """One reading on a card of them: an icon, what it is, and its value, from a state or an attribute."""

    label: str
    icon: str | None = None
    entity_id: str
    attribute: str | None = Field(default=None, description="Read the value from this attribute rather than the state")
    decimals: int = Field(default=0, ge=0, description="Places after the point a number is shown to")
    unit: str | None = Field(default=None, description="Set after the value, such as `%` or `°`")


DEFAULT_STATS_SIZE = "regular"


class NetworkStats(BaseModel):
    """A card of readings, one to a row."""

    title: str
    rows: list[NetworkStat] = Field(min_length=1)
    size: Literal["small", "regular"] = Field(
        default=DEFAULT_STATS_SIZE,
        description="`small` to set its rows as a small containers card sets its own, or `regular`",
    )
    switch: CriticalSwitch | None = None

    @property
    def entities(self) -> list[str]:
        return [row.entity_id for row in self.rows] + ([self.switch.entity_id] if self.switch else [])


# How fast a rack fan can run, as fan controllers count it: off at 0 and flat out at 10.
DEFAULT_FAN_MAX = 10
RACK_THRESHOLDS_MESSAGE = "A rack's `warning_above` is past its `caution_above`, so it cannot be lower."


class NetworkRack(BaseModel):
    """The rack: the temperature inside it large, its top and bottom beside, and a day of it with the fan's speed.

    Past `caution_above` the temperature takes the master caution's colour and breathes as a lit
    caution does; past `warning_above`, the master warning's, flashing.
    """

    title: str
    entity_id: str = Field(description="The temperature inside the rack, which the card leads with and draws a day of")
    unit: str | None = Field(default=None, description="Set after each temperature, such as `°`")
    upper_entity_id: str | None = Field(default=None, description="The temperature at the top of the rack")
    lower_entity_id: str | None = Field(default=None, description="The temperature at the bottom of the rack")
    fan_entity_id: str | None = Field(default=None, description="The fan's speed, drawn on its own scale under the day")
    fan_max: int = Field(default=DEFAULT_FAN_MAX, gt=0, description="The top of the fan's scale")
    caution_above: float | None = None
    warning_above: float | None = None
    switch: CriticalSwitch | None = Field(
        default=None, description="Held behind the card; the rack's own caution and warning outrank its advisory"
    )

    @model_validator(mode="after")
    def require_warning_past_caution(self) -> Self:
        if (
            self.caution_above is not None
            and self.warning_above is not None
            and self.warning_above < self.caution_above
        ):
            raise ValueError(RACK_THRESHOLDS_MESSAGE)

        return self

    @property
    def entities(self) -> list[str]:
        named = (
            self.entity_id,
            self.upper_entity_id,
            self.lower_entity_id,
            self.fan_entity_id,
            self.switch.entity_id if self.switch else None,
        )

        return [entity_id for entity_id in named if entity_id]


DEFAULT_MEDIA_TITLE = "Streaming"
DEFAULT_MEDIA_COLUMNS = 1


class NetworkMedia(BaseModel):
    """Who is streaming from the media server, from one sensor listing its sessions."""

    entity_id: str = Field(description="A sensor whose `sessions` attribute lists what is playing, and where")
    title: str = DEFAULT_MEDIA_TITLE
    columns: int = Field(default=DEFAULT_MEDIA_COLUMNS, ge=1, description="The hosts' columns the card spans")
    hide_idle: bool = Field(default=False, description="Leave the card out while nothing is playing")
    switch: CriticalSwitch | None = None

    @property
    def entities(self) -> list[str]:
        return [self.entity_id] + ([self.switch.entity_id] if self.switch else [])


class NetworkClock(BaseModel):
    """The network face's clock: the time to the second, with the time server and UTC under it."""

    ntp_entity_id: str | None = Field(
        default=None,
        description="How far a host's clock is off its time source, signed, in its own `unit_of_measurement`",
    )


class NetworkFaceOptions(FaceOptions):
    """A face given over to the network: its clock, its map down the left, the way out, the hosts, and who is streaming."""

    clock: NetworkClock = Field(default_factory=NetworkClock)
    map: NetworkMap | None = None
    wan: NetworkWan | None = None
    hosts: list[NetworkHost] = Field(default_factory=list)
    containers: list[NetworkContainers] = Field(default_factory=list)
    vips: list[NetworkVip] = Field(default_factory=list)
    stats: NetworkStats | None = Field(default=None, description="The network's vitals, beside the rack")
    bus: NetworkStats | None = Field(default=None, description="How hard the automations are working, under the hosts")
    rack: NetworkRack | None = None
    media: NetworkMedia | None = None

    @property
    def entities(self) -> list[str]:
        entities = [self.clock.ntp_entity_id] if self.clock.ntp_entity_id else []
        entities += self.map.entities if self.map else []
        entities += self.wan.entities if self.wan else []
        entities += [entity_id for host in self.hosts for entity_id in host.entities]
        entities += [entity_id for containers in self.containers for entity_id in containers.entities]
        entities += [vip.entity_id for vip in self.vips]
        entities += self.stats.entities if self.stats else []
        entities += self.bus.entities if self.bus else []
        entities += self.rack.entities if self.rack else []

        return entities + (self.media.entities if self.media else [])

    @property
    def controls(self) -> list[str]:
        """The critical switches held behind its cards."""

        cards = (*self.hosts, *self.containers, self.stats, self.bus, self.rack, self.media)

        return [card.switch.entity_id for card in cards if card is not None and card.switch is not None]


# The renderers that read `options` as something more than a passthrough, and the shape each
# one reads it as. A content name absent from here takes its options untouched.
FACE_OPTIONS: dict[str, type[FaceOptions]] = {
    CAMERA_GRID_FACE_CONTENT: CameraGridOptions,
    CAMERA_HERO_FACE_CONTENT: CameraHeroOptions,
    WEATHER_FACE_CONTENT: WeatherFaceOptions,
    GUEST_FACE_CONTENT: GuestFaceOptions,
    DEPARTURE_FACE_CONTENT: DepartureFaceOptions,
    NETWORK_FACE_CONTENT: NetworkFaceOptions,
}


class Face(BaseModel):
    """One face of the cube.

    `content` names a renderer the frontend knows about. `page` names a directory under
    `faces/` in the resources directory, for a face an installation supplies itself. `options`
    is handed to the renderer: a face's cards are fixed, but what they point at is not.

    `label` is the face's name, set up its left edge in a strip. A face that fills its own
    width — the dashboard — turns the strip off; on anything else it is the only thing saying
    which of the six you are looking at.
    """

    content: str = BLANK_FACE_CONTENT
    label: str = ""
    label_strip: bool = Field(default=True, description="Name this face up its left edge")
    page: str | None = None
    options: dict[str, Any] = Field(default_factory=dict)

    _options: FaceOptions | None = PrivateAttr(default=None)

    def bind(self, model: type[FaceOptions]) -> None:
        """Reads this face's options as its renderer's own type, and normalises them in place.

        The normalisation is what lets a camera be written as a bare entity id: it is a whole
        camera by the time anything downstream sees it, so neither the allowlist nor the
        frontend has two forms to handle.
        """

        parsed = model.model_validate(self.options)

        self._options = parsed
        self.options = parsed.model_dump(mode="json")

    @property
    def cameras(self) -> list[Camera]:
        """The cameras this face draws, and none at all when it draws something else."""

        return self._options.cameras if self._options else []

    @property
    def radars(self) -> list[Radar]:
        """The radars this face draws, each of which needs somewhere to centre on."""

        return self._options.radars if isinstance(self._options, WeatherFaceOptions) else []

    @property
    def entities(self) -> list[str]:
        """The entities this face's own cards read, beyond the sections every face shares."""

        return self._options.entities if self._options else []

    @property
    def controls(self) -> list[str]:
        """The entities this face draws as controls."""

        return self._options.controls if self._options else []

    @property
    def events(self) -> list[str]:
        """The events this face fires itself, which turning it on allows."""

        return self._options.events if self._options else []


class Profile(BaseModel):
    """A panel's identity.

    One instance can serve several panels; the profile decides which cube faces they get,
    which face and floorplan level they open on, and which media player their visualizer follows.

    `popups` is whether the panel shows the dashboard's popups, and is inherited, so a guest room
    and every panel built on it can be kept quiet at once. Unset all the way up, it does.

    `face_entity` names an entity whose state is the face the panel should be showing right now,
    standing in for `default_face` while it holds one; an empty or unrecognised state leaves
    `default_face` in charge. The frontend reads it, so nothing here checks the state itself.
    A child that names `default` follows nothing, whatever its parent follows.

    Every profile but `default` is a delta. `inherits` names the profile it starts from, and
    defaults to `default`, so a panel states only what makes it different. `media_player` is
    the exception that never inherits: a panel following the wrong room's speaker looks
    exactly like one that works, right up until an announcement lights up the wrong wall.
    """

    name: str | None = None
    floorplan: str | None = None
    default_face: str | None = None
    face_entity: str | None = None
    popups: bool | None = None
    media_player: str | None = None
    inherits: str | None = None
    faces: dict[str, Face] = Field(default_factory=dict)


# Domains the panel may toggle. Anything outside this set is read-only, so a panel cannot
# reach past the controls it actually renders.
DEFAULT_TOGGLEABLE_DOMAINS = ["light", "switch", "group", "input_boolean", "cover"]

# Domains the panel may set a value on, and nothing else: a light's brightness, a cover's
# position, the time of day an `input_datetime` holds, and a thermostat's mode and setpoints.
SETTABLE_DOMAINS = frozenset({"light", "cover", "input_datetime", "climate"})

CUBE_FACES = ("front", "back", "left", "right", "up", "down")

# The face a panel opens on, and turns back to once it has been left alone.
DEFAULT_CUBE_FACE = "front"

# What a profile names as its `face_entity` to follow nothing, and keep to `default_face`. An
# entity id always has a domain and a dot, so this can never be mistaken for one.
NO_FACE_ENTITY = "default"

DEFAULT_PROFILE_KEY = "default"

# Whether a panel whose profile chain never says shows the popups.
DEFAULT_SHOWS_POPUPS = True

MISSING_DEFAULT_PROFILE_MESSAGE = f"No `{DEFAULT_PROFILE_KEY}` profile. Every panel inherits from it, so it must exist."
DEFAULT_PROFILE_INHERITS_MESSAGE = f"The `{DEFAULT_PROFILE_KEY}` profile is the root and cannot inherit."
DEFAULT_PROFILE_MEDIA_PLAYER_MESSAGE = (
    f"The `{DEFAULT_PROFILE_KEY}` profile is a template rather than a panel, and `media_player` is never inherited, "
    "so a speaker named here could not reach one. Put it on the panel's own profile."
)
INCOMPLETE_DEFAULT_PROFILE_MESSAGE = (
    f"The `{DEFAULT_PROFILE_KEY}` profile must define all six faces; missing: {{faces}}."
)
UNKNOWN_PARENT_MESSAGE = "Profile `{profile}` inherits `{parent}`, which is not defined."
INHERITANCE_CYCLE_MESSAGE = "Profile `{profile}` inherits itself, by way of `{parent}`."
UNKNOWN_PROFILE_FLOORPLAN_MESSAGE = "Profile `{profile}` opens on floorplan `{floorplan}`, which is not defined."
UNKNOWN_DEFAULT_FACE_MESSAGE = (
    f"Profile `{{profile}}` opens on face `{{face}}`, which is not a cube face; it must be one of {', '.join(CUBE_FACES)}."
)
FACE_WITHOUT_PAGE_MESSAGE = (
    f"The {{face}} face of profile `{{profile}}` is `{CUSTOM_FACE_CONTENT}` but names no `page`."
)
UNSAFE_PAGE_NAME_MESSAGE = (
    "The {face} face of profile `{profile}` names page `{page}`, which is not a plain directory name."
)
INVALID_FACE_OPTIONS_MESSAGE = "The {face} face of profile `{profile}` has options it cannot draw with: {error}"
GO2RTC_WITHOUT_SERVER_MESSAGE = "Camera `{camera}` streams from go2rtc, but no `go2rtc` block says where go2rtc is."
RADAR_WITHOUT_ZONE_MESSAGE = (
    "The {face} face of profile `{profile}` has a radar, but no `weather.zone_entity_id` to centre it on."
)
WEATHER_FACE_WITHOUT_WEATHER_MESSAGE = (
    f"The {{face}} face of profile `{{profile}}` is `{WEATHER_FACE_CONTENT}`, but there is no `weather` block to draw."
)

MISSING_FACE_PAGE_MESSAGE = "No page at %s for the %s face of profile %s; that face falls back to blank."
MISSING_DEMO_CLIP_MESSAGE = "The visualizer demo is on but its clip is not at %s; the demo is turned off."


class Dashboard(BaseModel):
    profiles: dict[str, Profile] = Field(default_factory=dict)

    theme: Theme = Field(default_factory=Theme)
    colors: Colors = Field(default_factory=Colors)
    labels: Labels = Field(default_factory=Labels)
    light: LightDefaults = Field(default_factory=LightDefaults)
    clock: Clock = Field(default_factory=Clock)
    indicators: list[Indicator] = Field(default_factory=list)
    status_indicators: list[StatusIndicator] = Field(default_factory=list)
    notices: list[Notice] = Field(default_factory=list)
    agenda: Agenda = Field(default_factory=Agenda)
    toggles: list[Toggle] = Field(default_factory=list)
    floorplans: dict[str, Floorplan] = Field(default_factory=dict)
    weather: Weather | None = None
    camera: MapCameras | None = None
    go2rtc: Go2rtc | None = None
    fuel: GaugeRow = Field(default_factory=GaugeRow)
    transcript: Transcript | None = None
    thermostat: Thermostat | None = None
    visualizer: Visualizer | None = None
    mcw: Mcw | None = None
    popups: list[Popup] = Field(default_factory=list)
    # Events a panel may fire, through pyscript. Anything else a panel asks for is refused.
    events: list[str] = Field(default_factory=list)

    toggleable_domains: list[str] = Field(default_factory=lambda: list(DEFAULT_TOGGLEABLE_DOMAINS))
    # Counts that drive the agenda's scroll animation, rather than anything rendered directly.
    item_count_entities: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def resolve_palette(cls, data: Any) -> Any:
        """Reads every colour written as a palette name as the colour it names.

        Done on the document before anything else sees it, so every section downstream — and the
        config endpoint — only ever deals in colours.
        """

        if not isinstance(data, dict):
            return data

        palette = Colors.model_validate(data.get(COLORS_SECTION) or {}).model_dump()

        return {
            key: value if key == COLORS_SECTION else resolve_named_colors(value, palette) for key, value in data.items()
        }

    @model_validator(mode="after")
    def resolve_profiles(self) -> Self:
        """Flattens every profile against the chain it inherits, and refuses one that cannot be.

        This runs at load rather than per request, so a cycle is a process that will not start
        rather than a panel that gets a 500, and so everything downstream — the relay's speaker
        allowlist, the entity subscription, the config endpoint — sees complete profiles.
        """

        default = self.profiles.get(DEFAULT_PROFILE_KEY)
        if default is None:
            raise ValueError(MISSING_DEFAULT_PROFILE_MESSAGE)

        if default.inherits is not None:
            raise ValueError(DEFAULT_PROFILE_INHERITS_MESSAGE)

        if default.media_player is not None:
            raise ValueError(DEFAULT_PROFILE_MEDIA_PLAYER_MESSAGE)

        absent = [face for face in CUBE_FACES if face not in default.faces]
        if absent:
            raise ValueError(INCOMPLETE_DEFAULT_PROFILE_MESSAGE.format(faces=", ".join(absent)))

        self.profiles = {key: self._resolved(key) for key in self.profiles}

        for key, profile in self.profiles.items():
            if profile.floorplan is not None and profile.floorplan not in self.floorplans:
                raise ValueError(UNKNOWN_PROFILE_FLOORPLAN_MESSAGE.format(profile=key, floorplan=profile.floorplan))

            if profile.default_face not in CUBE_FACES:
                raise ValueError(UNKNOWN_DEFAULT_FACE_MESSAGE.format(profile=key, face=profile.default_face))

            for name, face in profile.faces.items():
                if face.content == CUSTOM_FACE_CONTENT:
                    if not face.page:
                        raise ValueError(FACE_WITHOUT_PAGE_MESSAGE.format(profile=key, face=name))

                    if not is_safe_page_name(face.page):
                        raise ValueError(UNSAFE_PAGE_NAME_MESSAGE.format(profile=key, face=name, page=face.page))

                if face.content == WEATHER_FACE_CONTENT and self.weather is None:
                    raise ValueError(WEATHER_FACE_WITHOUT_WEATHER_MESSAGE.format(profile=key, face=name))

                options = FACE_OPTIONS.get(face.content)
                if options is None:
                    continue

                try:
                    face.bind(options)
                except ValidationError as error:
                    raise ValueError(INVALID_FACE_OPTIONS_MESSAGE.format(profile=key, face=name, error=error)) from error

                if face.radars and (self.weather is None or self.weather.zone_entity_id is None):
                    raise ValueError(RADAR_WITHOUT_ZONE_MESSAGE.format(profile=key, face=name))

        self._require_go2rtc()

        return self

    @model_validator(mode="after")
    def require_a_camera_to_fall_back_to(self) -> Self:
        if self.camera:
            require_a_map_to_fall_back_to(self.camera, DASHBOARD_CAMERA_OWNER)

        return self

    @model_validator(mode="after")
    def inherit_transcript_marker(self) -> Self:
        """Tells the transcript the visualizer's marker when it names none of its own.

        Both are waiting for the same announcement, so one marker is usually all a config wants
        to write down. Resolved here so the panel is sent one answer rather than working it out.
        """

        if self.transcript and self.transcript.content_marker is None and self.visualizer:
            self.transcript.content_marker = self.visualizer.content_marker

        return self

    def _resolved(self, key: str) -> Profile:
        """One profile with its whole inheritance chain folded in."""

        resolved = Profile()

        for ancestor in self._chain(key):
            if ancestor.floorplan is not None:
                resolved.floorplan = ancestor.floorplan

            if ancestor.default_face is not None:
                resolved.default_face = ancestor.default_face

            if ancestor.face_entity is not None:
                resolved.face_entity = ancestor.face_entity

            if ancestor.popups is not None:
                resolved.popups = ancestor.popups

            # By face name, so a child that names `front` owns that face outright and leaves
            # its siblings alone.
            resolved.faces.update(ancestor.faces)

        if resolved.default_face is None:
            resolved.default_face = DEFAULT_CUBE_FACE

        if resolved.face_entity == NO_FACE_ENTITY:
            resolved.face_entity = None

        if resolved.popups is None:
            resolved.popups = DEFAULT_SHOWS_POPUPS

        own = self.profiles[key]
        resolved.name = own.name or key
        resolved.media_player = own.media_player

        return resolved

    def _chain(self, key: str) -> list[Profile]:
        """The profiles `key` is built from, furthest ancestor first."""

        chain: list[Profile] = []
        seen: set[str] = set()
        current: str | None = key

        while current is not None:
            if current in seen:
                raise ValueError(INHERITANCE_CYCLE_MESSAGE.format(profile=key, parent=current))

            profile = self.profiles.get(current)
            if profile is None:
                raise ValueError(UNKNOWN_PARENT_MESSAGE.format(profile=key, parent=current))

            seen.add(current)
            chain.append(profile)

            current = None if current == DEFAULT_PROFILE_KEY else profile.inherits or DEFAULT_PROFILE_KEY

        chain.reverse()

        return chain

    @property
    def media_players(self) -> frozenset[str]:
        """The speakers panels follow.

        This is the relay's allowlist: an announcement is only fetched on behalf of a speaker
        some profile actually watches, so the endpoint cannot be pointed at anything else.
        """

        return frozenset(profile.media_player for profile in self.profiles.values() if profile.media_player)

    def _require_go2rtc(self) -> None:
        """Refuses a go2rtc camera with nowhere to stream from.

        Otherwise it is a black tile on a wall, found by whoever next walks past it.
        """

        if self.go2rtc is not None:
            return

        cameras: list[Camera] = list(self.camera or [])
        cameras += [
            camera for profile in self.profiles.values() for face in profile.faces.values() for camera in face.cameras
        ]
        cameras += [popup.camera for popup in self.popups]

        for camera in cameras:
            if camera.stream_type == StreamType.GO2RTC:
                raise ValueError(GO2RTC_WITHOUT_SERVER_MESSAGE.format(camera=camera.entity_id))

    @property
    def camera_entities(self) -> frozenset[str]:
        """Every camera a panel may ask for a frame from.

        This is the snapshot endpoint's allowlist. A camera face or a popup puts cameras on a
        panel that the dashboard's own camera card knows nothing about, so it is the union of all
        of them rather than the single camera that card draws.
        """

        entities = {camera.entity_id for camera in self.camera or []}
        entities.update(popup.camera.entity_id for popup in self.popups)

        for profile in self.profiles.values():
            for face in profile.faces.values():
                entities.update(camera.entity_id for camera in face.cameras)

        return frozenset(entities)

    @property
    def radars(self) -> list[Radar]:
        """Every radar some face draws, which is what the radar cache fetches ahead for."""

        return [radar for profile in self.profiles.values() for face in profile.faces.values() for radar in face.radars]

    @property
    def allowed_entities(self) -> frozenset[str]:
        """Every entity the panel subscribes to.

        This is the proxy's allowlist: Home Assistant is asked for these and nothing else, so
        the rest of the state machine never crosses the wire.
        """

        entities: set[str] = set(self.item_count_entities)

        for reading in (*self.indicators, *self.status_indicators):
            entities.add(reading.entity_id)

        for indicator in self.indicators:
            if indicator.bearing:
                entities.add(indicator.bearing.entity_id)

            if indicator.daylight_meter:
                entities.add(indicator.daylight_meter)

        for notice in self.notices:
            entities.update(notice.entities)

        for calendar in self.agenda.calendars:
            entities.add(calendar.entity_id)

        for toggle in self.toggles:
            entities.add(toggle.entity_id)
            if toggle.visible_when:
                entities.add(toggle.visible_when)

        for floorplan in self.floorplans.values():
            entities.update(floorplan.entity_ids)

        for gauge in self.fuel.gauges:
            entities.add(gauge.entity_id)

        for profile in self.profiles.values():
            if profile.media_player:
                entities.add(profile.media_player)

            if profile.face_entity:
                entities.add(profile.face_entity)

        if self.weather:
            entities.add(self.weather.entity_id)
            for reading in (self.weather.high, self.weather.low):
                if reading:
                    entities.add(reading.entity_id)
            if self.weather.summary_entity_id:
                entities.add(self.weather.summary_entity_id)
            if self.weather.sun_entity_id:
                entities.add(self.weather.sun_entity_id)
            if self.weather.zone_entity_id:
                entities.add(self.weather.zone_entity_id)

        entities.update(self.camera_entities)
        entities.update(camera.visible_when for camera in self.camera or [] if camera.visible_when)

        if self.transcript:
            entities.add(self.transcript.entity_id)

        if self.thermostat:
            entities.add(self.thermostat.entity_id)

        if self.mcw:
            entities.update(self.mcw.entity_for(tier) for tier in AlertTier)

        entities.update(popup.entity_id for popup in self.popups)

        for profile in self.profiles.values():
            for face in profile.faces.values():
                entities.update(face.entities)

        return frozenset(entities)

    @property
    def control_entities(self) -> frozenset[str]:
        """Every entity some panel draws as a control.

        Toggles, the thermostat and face controls are explicit, floorplan controls are inferred
        from the groups whose whole purpose is to be tapped. It is one set for the whole house rather than one per
        panel, like every other allowlist here. Membership is necessary but not sufficient: what a
        panel may do to one still depends on its domain.
        """

        entities = {toggle.entity_id for toggle in self.toggles}

        if self.thermostat:
            entities.add(self.thermostat.entity_id)

        for floorplan in self.floorplans.values():
            for group in CONTROLLABLE_FLOORPLAN_GROUPS:
                entities.update(floorplan.groups.get(group, []))

        for profile in self.profiles.values():
            for face in profile.faces.values():
                entities.update(face.controls)

        return frozenset(entities)

    @property
    def toggleable_entities(self) -> frozenset[str]:
        """The controls a panel may switch."""

        return frozenset(entity for entity in self.control_entities if domain_of(entity) in self.toggleable_domains)

    @property
    def settable_entities(self) -> frozenset[str]:
        """The controls a panel may set a value on."""

        return frozenset(entity for entity in self.control_entities if domain_of(entity) in SETTABLE_DOMAINS)

    @property
    def allowed_events(self) -> frozenset[str]:
        """Every event a panel may fire.

        The ones `events` names, and any a section of the config fires itself, so turning that
        section on is all it takes: `mcw` clears its masters with one.
        """

        events = set(self.events)

        if self.mcw:
            events.add(self.mcw.clear_event)

        for profile in self.profiles.values():
            for face in profile.faces.values():
                events.update(face.events)

        return frozenset(events)

    def may_fire(self, event_type: str) -> bool:
        return event_type in self.allowed_events

    def may_toggle(self, entity_id: str) -> bool:
        return entity_id in self.toggleable_entities

    def may_set(self, entity_id: str) -> bool:
        return entity_id in self.settable_entities


def domain_of(entity_id: str) -> str:
    domain, _, _ = entity_id.partition(".")

    return domain


# Floorplan groups whose elements are controls rather than read-outs.
CONTROLLABLE_FLOORPLAN_GROUPS = ("lights", "fans")


def drop_missing_custom_faces(dashboard: Dashboard, resources_path: Path) -> None:
    """Falls a custom face back to a labelled blank when its page is not on disk.

    Faces come from the mounted resources directory, which the process does not own and cannot
    check until it is running. A mistyped page name would otherwise put a white rectangle on a
    wall; a labelled blank says which face went missing, and the log says where it looked.
    """

    for key, profile in dashboard.profiles.items():
        for name, face in profile.faces.items():
            if face.content != CUSTOM_FACE_CONTENT or face.page is None:
                continue

            page = resources_path / FACE_DIRECTORY / face.page / FACE_ENTRYPOINT
            if page.is_file():
                continue

            logger.warning(MISSING_FACE_PAGE_MESSAGE, page, name, key)
            profile.faces[name] = Face(content=BLANK_FACE_CONTENT, label=face.page)


def demo_clip_path(dashboard: Dashboard, resources_path: Path) -> Path | None:
    """Where the visualizer demo's clip is, if the demo is on and the clip is inside resources."""

    visualizer = dashboard.visualizer
    if visualizer is None or not visualizer.demo or visualizer.demo_clip is None:
        return None

    path = resources_path / visualizer.demo_clip
    if resources_path.resolve() not in path.resolve().parents:
        return None

    return path


def drop_missing_demo_clip(dashboard: Dashboard, resources_path: Path) -> None:
    """Turns the visualizer demo off when there is no clip for it to play.

    The clip comes from the mounted resources directory, like a custom face, and a button that
    plays nothing is worse than no button; the log says where it looked.
    """

    visualizer = dashboard.visualizer
    if visualizer is None or not visualizer.demo:
        return

    path = demo_clip_path(dashboard, resources_path)
    if path is not None and path.is_file():
        return

    logger.warning(MISSING_DEMO_CLIP_MESSAGE, resources_path / (visualizer.demo_clip or ""))
    visualizer.demo = False


def load_dashboard(path: Path) -> Dashboard:
    if not path.exists():
        raise FileNotFoundError(f"Dashboard config not found at {path}. Copy config.yaml.dist and edit it.")

    document: dict[str, Any] = yaml.safe_load(path.read_text()) or {}

    return Dashboard.model_validate(document)
