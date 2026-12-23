# Configuration

Two files describe an installation, and neither is tracked by git:

| File | Holds |
|---|---|
| `.env` | how to reach Home Assistant, and where things live |
| `config.yaml` | what the panel shows |

`config.yaml.dist` is the same file with placeholder entities, and is the quickest reference for the shape of any section.

## Environment

Only the first two are required.

| Variable | Default | Meaning |
|---|---|---|
| `CUBE_HA_URL` | — | Base URL of Home Assistant, e.g. `https://ha.example.com` |
| `CUBE_HA_TOKEN` | — | A long-lived access token |
| `TZ` | `Etc/UTC` | The panel's timezone. The agenda's days start at local midnight |
| `CUBE_PROFILE` | `default` | Which profile `/` serves |
| `CUBE_PORT` | `4096` | Port to listen on |
| `CUBE_HOST` | `0.0.0.0` | Address to bind |
| `CUBE_LOG_LEVEL` | `info` | `debug` if you want to watch the connection |
| `CUBE_DASHBOARD_PATH` | `config.yaml` | Where the dashboard definition is |
| `CUBE_RESOURCES_PATH` | `resources` | Where floorplans and icons are |
| `CUBE_CACHE_PATH` | `cache` | Where the radar and its map are kept; the image uses `/cache`. See [the cache](#the-cache) |
| `CUBE_FRONTEND_PATH` | the built bundle | Where the compiled panel is; the image sets its own |
| `CUBE_MAX_PANELS` | `16` | How many panels may stream at once |
| `CUBE_HEARTBEAT_INTERVAL_SECONDS` | `5` | How often to prove the connection is alive |

Rarely touched, but here for completeness:

| Variable | Default | Meaning |
|---|---|---|
| `CUBE_RECONNECT_MIN_SECONDS` | `1` | First wait after losing Home Assistant |
| `CUBE_RECONNECT_MAX_SECONDS` | `60` | Longest wait between attempts |
| `CUBE_RECONNECT_BACKOFF_FACTOR` | `2` | How fast that wait grows |
| `CUBE_REQUEST_TIMEOUT_SECONDS` | `15` | How long to wait for Home Assistant to answer |
| `CUBE_ASSET_CACHE_SECONDS` | `300` | How long a panel may cache a floorplan |
| `CUBE_CAMERA_CACHE_SECONDS` | `5` | How long a panel may cache a camera still |
| `CUBE_CACHE_RETENTION_DAYS` | `60` | How long a cached file is kept after a panel last asked for it |
| `CUBE_RADAR_CACHE_RETENTION_DAYS` | `1` | The same for radar tiles, which are stale within two hours |
| `CUBE_CACHE_SWEEP_INTERVAL_HOURS` | `24` | How often the cache is swept |

The heartbeat is worth knowing about. Many setups put a reverse proxy in front of Home Assistant, and some of those close a websocket they think has gone quiet — sometimes after only a few seconds. cube sends a small keep-alive to stop that happening. If your panel is reconnecting every few seconds, this is the number to lower.

## The cache

A radar's rain, and the style, icons, and lettering of the map beneath it, are fetched by cube rather than by each panel, and kept on disk under `CUBE_CACHE_PATH`. RainViewer limits how much one address may fetch and every panel in a house shares one, so the house asks for each tile once, however many panels show it. Each kind of thing has a directory of its own:

| Directory | Holds |
|---|---|
| `radar/` | RainViewer's list of frames, and each frame's tiles |
| `map/` | The map's style, and VersaTiles' sprite sheets and glyphs |

A new frame's tiles round home are fetched as soon as RainViewer publishes it, so a panel turning to the radar finds them waiting. cube holds itself to 200 requests a minute to RainViewer, well inside what RainViewer allows an address and leaving room for anything else in the house that uses it, so an empty cache fills in about a minute, newest frame first. The map's own vector tiles are not kept; a panel fetches those straight from VersaTiles.

Serving a file marks it as used. When cube starts, and every `CUBE_CACHE_SWEEP_INTERVAL_HOURS` after, anything nobody has asked for in longer than its retention is removed: `CUBE_RADAR_CACHE_RETENTION_DAYS` for the radar, `CUBE_CACHE_RETENTION_DAYS` for everything else. `python -m cube.cache sweep` does the same by hand.

To draw a map of your own, or keep one VersaTiles has stopped serving, put it in `resources/map/`:

```
resources/map/
├── style.json                          # a MapLibre style
├── sprites/basics/sprites.json         # and sprites.png, sprites@2x.json, sprites@2x.png
└── glyphs/noto_sans_regular/0-255.pbf
```

With a `style.json` there, cube draws that and never asks VersaTiles for its own. Sprites and glyphs sit at the paths they have under `https://tiles.versatiles.org/assets/`, which is how the style should name them, or by cube's own `/api/map/`; any you leave out are fetched from VersaTiles and cached as usual. The style is read when cube starts, and once a day after. The cache can be emptied without losing any of it.

In a container, mount a volume at `/cache` so a restart does not begin cold. Without one the cache lives and dies with the container, which works, but fetches everything again after every upgrade.

## The dashboard

Every section below is optional. Leave one out and the panel does not draw it.

### theme

The palette, applied everywhere.

```yaml
theme:
  background: "#111111"
  foreground: "#e1e1e1"   # normal text
  muted: "#999999"        # labels and secondary readings
  dim: "#666666"          # the clock column in the agenda
  faint: "#333333"        # rules, tracks, inactive dots
  spent: "#4a4a4a"        # an event the day has already been past
  accent: "#11fcf7"
```

### colors

The installation's own colours. Every one has a default, shown here, so the section can be left out, or name only the colours that differ.

```yaml
colors:
  primary: "#f205f2"     # ties the panel together
  secondary: "#00bfff"
  day: "#7a8fa0"         # the sky's, for the horizon and the daylight bar
  night: "#2e2a45"
  twilight: "#a0706b"
  sun: "#d0a46c"
  sun_below: "#6d5a50"   # the sun while it is below the horizon
```

The sky's colours are muted on purpose: bright ones read as a picture pasted onto the panel rather than part of it.

Any colour anywhere else in the config may be written as one of these names instead of a value — a calendar's `color`, a gauge band, a state colour — so everything meant to match is changed in one place. Only colour settings are read this way: a key called `color`, one ending in `_color`, or the values under one ending in `_colors`. A calendar *named* "primary" is left alone. The forecast's highs and lows are drawn in `primary` and `secondary` without being told.

One trap: keep your calendar colours clear of `spent`. A calendar coloured a mid-grey will look finished when it is not.

### clock

```yaml
clock:
  date_format: "%A, %B %o, %Y"
  time_format: "%H:%M"
```

Format strings follow the usual `strftime` notation, with one addition: `%o` is the day of the month with its ordinal suffix, so `7th` rather than `07`.

`easter_egg_times` and `easter_egg_text` swap the clock for a phrase at listed times, for anyone who has ever lost an afternoon to a status page. Each entry is matched against the rendered time exactly, so it has to be written the way `time_format` produces it:

```yaml
clock:
  time_format: "%H:%M"
  easter_egg_times: ["13:37"]
  easter_egg_text: leet o'clock
```

Leave them out to disable.

### indicators

The row of readings across the top.

```yaml
indicators:
  - icon: mdi:water-outline
    entity_id: sensor.rain_chance
    precision: 0
    suffix: "%"

  - icon: mdi:weather-windy
    entity_id: weather.home
    attribute: wind_speed
    bearing:
      entity_id: weather.home
      attribute: wind_bearing
    scale:
      default_color: "#999999"
      bands:
        - { at: 36, color: "#ff0000" }
        - { at: 24, color: "#fc8803" }
        - { at: 12, color: "#11fcf7" }
```

| Field | Meaning |
|---|---|
| `entity_id` | Where the reading comes from |
| `attribute` | Read this attribute instead of the state |
| `icon` | The glyph. See [Icons](icons.md) |
| `icon_attribute` | Take the glyph from an attribute, for readings whose icon changes |
| `precision` | Round to this many decimals |
| `suffix` | Appended to the value, e.g. `%` |
| `bearing` | A second reading rendered as a compass point beside the value |
| `scale` | Colours the reading by how large it is |
| `daylight_meter` | A zone. Draws a slim bar under the reading that follows the sun there: filling from the left to solar noon and emptying from the left to sunset, then darkening and clearing the same way through solar midnight to sunrise |

A **threshold scale** colours a number. Bands are matched highest-first, and anything below every band takes `default_color`.

### status_indicators

Readings that appear only when something is off its normal state, and take their colour from the state itself.

```yaml
status_indicators:
  - icon: mdi:alert-outline
    entity_id: sensor.path_condition
    nominal_state: Safe
    state_colors:
      Caution: "#11fcf7"
      Unsafe: "#fc8803"
      Dangerous: "#ff0000"
    pulsing_states: [Unsafe, Dangerous]
```

Nothing is drawn while the entity reads `Safe`. Anything in `pulsing_states` blinks.

### notices

A list of short lines. Each reads its text and glyph from the entity's own attributes, so adding one is a config line rather than a template.

```yaml
notices:
  - entity_id: sensor.notice_holiday
  - entity_id: sensor.notice_bin_day
    pulsing: true
  - entity_id: sensor.notice_commute
    conditional: false
```

| Field | Default | Meaning |
|---|---|---|
| `conditional` | `true` | Show only while the entity is `on` |
| `pulsing` | `false` | Blink, for something time-sensitive |
| `message_attribute` | `message` | Attribute holding the text |
| `icon_attribute` | `icon` | Attribute holding the glyph |
| `icon` | — | A fixed glyph, which wins over the attribute |
| `nominal_state` | — | Makes it state-driven instead of on/off |
| `window` | — | What a tap on the row opens; see below |

Setting `nominal_state` switches the row to the same behaviour as a status indicator: shown whenever the entity is off that state, coloured by `state_colors`, blinking for anything in `pulsing_states`.

The entity supplying a notice needs a `message` attribute. A notice with no message is not drawn, which is the usual reason one is missing.

A notice naming a `window` opens it out of its row when tapped, and the row hides while it is open. A press that moves is the cube's swipe, not a tap. Each kind of window names itself with `type`, and a `type` the panel does not know is refused when the config loads.

| `type` | Fields | Opens |
|---|---|---|
| `incidents` | `entity_id`, a sensor whose `incidents` attribute lists traffic incidents | The departure face's [incident window](panels.md#the-departure-face), in the worst incident's colour |

```yaml
notices:
  - entity_id: sensor.traffic_incident_severity
    message_attribute: note
    icon: mdi:car-brake-alert
    nominal_state: Clear
    state_colors:
      Minor: var(--color-primary)
      Major: var(--color-secondary)
      Critical: "#ff3030"
    window:
      type: incidents
      entity_id: sensor.traffic_incidents
```

A notice's colour is still its own `state_colors`; the window takes its colour from the incidents, as the departure face's band does, so the two agree as long as the sensor ranks them the same way.

### agenda

Today, as a two-sided timeline: one person's calendars down the left, the other's down the right, the time of day between them.

```yaml
agenda:
  empty_text: Nothing today.
  days: 1
  hidden_prefixes: [canceled, cancelled]
  side_labels:
    left: Alex
    right: Sam
  calendars:
    - entity_id: calendar.alex
      name: Alex
      color: secondary
      side: left
    - entity_id: calendar.sam_work
      name: Sam Work
      color: primary
      side: right
    - entity_id: calendar.chores
      name: Chores
      color: "#b0b0b0"
      side: extra
      icon: mdi:broom
      blocklist: "bins|recycling"
```

| Field | Meaning |
|---|---|
| `side` | `left`, `right`, or `extra` |
| `color` | The colour its events wear while they are still to come |
| `icon` | Glyph for an `extra` calendar's events |
| `blocklist` | Regular expression; matching titles are dropped |
| `hidden_prefixes` | Titles opening with any of these never appear at all |

**`extra` calendars leave the timeline.** They belong to the household rather than to either person, so their events appear at the end of the notices list under the calendar's icon, without a time. A chore is closer to a notice than to an appointment.

An event that has finished drops its calendar's colour and turns the `spent` grey, wherever it appears. An event under way shows a progress meter in place of its start time, and its title scrolls rather than being cut off.

Both spellings of *cancelled* are worth listing in `hidden_prefixes`, since a calendar uses whichever its author does.

When the day is long enough that the list outgrows its column, it scrolls. Four fields tune that, and none of them matter until it happens:

| Field | Default | Meaning |
|---|---|---|
| `scroll_threshold_items` | `19` | How many items before scrolling starts |
| `scroll_percent_per_item` | `10` | How far it travels per item past the threshold |
| `scroll_seconds_per_item` | `0.75` | How long a full cycle takes, per item |
| `base_scroll_seconds` | `20` | Cycle length while the list still fits |

The count comes from `item_count_entities`, so a column shared with the notices can account for both.

### floorplans

```yaml
floorplans:
  downstairs:
    image: downstairs
    groups:
      lights: [light.kitchen, light.hall]
      doors: [binary_sensor.front_door]
      motion: [binary_sensor.hall_motion]
```

`image` names an SVG in `resources/floorplans/`. The group an entity is listed under decides how it is drawn. [Floorplans](floorplans.md) covers this properly, including how to prepare a drawing.

Each level can keep room clear above and below it on the dashboard face, its level dots included, with `padding`:

```yaml
floorplans:
  downstairs:
    image: downstairs
    padding: &floorplan_padding
      bottom: 5.7
  upstairs:
    image: upstairs
    padding: *floorplan_padding
```

| Field | Default | Meaning |
|---|---|---|
| `padding.top` | `0` | Room kept clear above the floorplan, in percent of the screen's height |
| `padding.bottom` | `0` | Room kept clear below it, its level dots included |

The level showing decides it, easing to the next level's as it is swiped to, so levels that should line up as they are swiped between want the same; a YAML anchor, as above, keeps them so. The drawing is centred in what is left, so padding one end moves it towards the other by half as much. A thermostat on the bottom hangs over the level dots; a `bottom` of 5.7 lifts them just over it.

A level whose bin sensors report their own states maps them onto the ones the panel draws with `bin_states`, as [bin states](floorplans.md#bin-states) describes.

### weather

```yaml
weather:
  entity_id: weather.home
  sun_entity_id: sun.sun
  high:
    entity_id: sensor.temperature_high
    turning_point_attribute: turning_point
  low:
    entity_id: sensor.temperature_low
    turning_point_attribute: turning_point
  summary_entity_id: sensor.forecast_summary
  zone_entity_id: zone.home
```

`sun_entity_id` decides whether a partly-cloudy sky gets a sun or a moon.

`turning_point_attribute`, on the high and the low, names an attribute holding a mapping of `temperature`, `hours`, and `upcoming`: the next point the temperature turns round, or the last one, tide-table style. The line shows that temperature and its hours — "+3h" counting down to one still to come, "-2h" counting up from one just gone, and no hours at all while the sensor says it is at the turning point, rather than "0h". An empty mapping means there is nothing to show, and the line falls back to the entity's state with no hours.
`summary_max_length`, `summary_min_scale`, and `summary_max_scale` shrink a wordy forecast so it still fits its panel. The scales multiply the panel's own size, so `1.0` means "as configured".

Five more are read only by the [weather face](panels.md#faces):

| Field | Meaning |
|---|---|
| `zone_entity_id` | A zone whose `latitude` and `longitude` place the sun and moon on the horizon. `zone.home` is the usual one; without it the horizon card stays empty |
| `forecast_days` | How far the week ahead runs, seven days unless you say otherwise |
| `forecast_hours` | How far past the hour under way the hourly forecast runs, twelve hours unless you say otherwise |
| `wind_gust_threshold` | The least gust worth giving at the tail of the wind's arrow, in the weather entity's own unit; 15 unless you say otherwise. A gust also has to be stronger than the steady wind to be given |
| `temperature_gradient` | The colors of today's range bar, as `{ at, color }` points blended between. They are in the weather entity's own unit and the default is Fahrenheit, so an installation in Celsius restates the list rather than having it converted |

The forecast is asked of Home Assistant with `weather.get_forecasts`, by the day and by the hour, when a panel turns to the face and every half hour it stays there. A weather entity that forecasts no hours leaves the face with the week alone. Each day is placed by the local date it forecasts, so a provider that stamps its days at midnight UTC still labels its columns with the right weekday.

The range bar runs from the day's low to its high, taken from `low` and `high` above so it agrees with the dashboard, and falls back to the forecast for either one not configured. When the temperature right now is outside that range, the bar stretches to include it rather than pinning the marker to an end.

### camera

```yaml
camera:
  entity_id: camera.street
  title: Traffic
  polling_interval: 60
```

The panel polls stills rather than holding a stream open, which is easier on Home Assistant and avoids showing a half-transferred frame. It polls only while the face the camera is on is the one being looked at, and refreshes the moment the cube turns back to it. `polling_interval` defaults to sixty seconds, and each still is asked for only once the last has arrived, so a slow camera cannot pile requests up behind itself.

A camera can play live video from go2rtc instead, with `stream_type: go2rtc` — see [Camera faces](cameras.md#live-video). This block is the one camera the dashboard itself draws; a whole face can be given over to cameras, and [Camera faces](cameras.md) take the same block per tile.

It can also be a list, to fall back to another camera when the first is no good, written as a departure face's [`map`](panels.md#the-departure-face): each camera but the last names `visible_when`, an entity, and the dashboard shows the first whose entity is `on`, and the last, which names none, otherwise. The load refuses a list that does not end that way. A camera swapped in replaces the one before it, title and all, and the one swapped out stops fetching.

```yaml
camera:
  - entity_id: camera.traffic
    title: Traffic
    visible_when: binary_sensor.map_stack
  - entity_id: camera.traffic_google
    title: Traffic
```

### go2rtc

```yaml
go2rtc:
  url: http://go2rtc.example:1984
```

Where cameras with `stream_type: go2rtc` get their video. Needed only if one does, and the load refuses a go2rtc camera without it. The panel connects to it directly, so it has to be reachable from the tablets and allow their origin — see [Live video](cameras.md#live-video).

### fuel

A row of arc gauges. Despite the name, anything reading nought to a hundred works.

```yaml
fuel:
  unit: "%"
  scale:
    default_color: "#e1e1e1"
    bands:
      - { at: 33, color: primary }
      - { at: 15, color: "#11fcf7" }
  gauges:
    - entity_id: sensor.car_fuel
      name: Car fuel level
```

### toggles

Chips that switch something.

```yaml
toggles:
  - entity_id: group.seasonal_lights
    label: Seasonal lights
    icon: mdi:pine-tree
    visible_when: input_boolean.seasonal
```

| Field | Default | Meaning |
|---|---|---|
| `label` | — | Text on the chip |
| `icon` | — | Its glyph |
| `active_color` | the primary colour | The chip's icon and label while the entity is `on`: a palette name such as `secondary`, or a hex colour |
| `inactive_color` | `#999999` | The icon while it is off, the panel's resting grey unless you say otherwise |
| `visible_when` | — | Hide the chip unless this entity is `on` |
| `hold_seconds` | — | Hold the chip this long to switch it, rather than tapping it |

A colour the panel cannot draw is refused when the config loads, naming the chip, rather than leaving a chip that looks the same on as off. `visible_when` lets a seasonal control disappear out of season. `hold_seconds` is for a control that should not go off from a brush of the hand, a garage door say: the chip fills from the left while it is held, and letting go or sliding off before it is full does nothing.

Either way, a glint crosses the chip from the moment it is switched until Home Assistant reports the change. Tapping it again in the meantime does nothing, so a slow round trip cannot turn into a double toggle.

### thermostat

A thermostat hanging off the edge of the dashboard face, over whatever is under it.

```yaml
thermostat:
  entity_id: climate.home
  side: left
  offset: 0
```

| Field | Default | Meaning |
|---|---|---|
| `entity_id` | — | A `climate` entity with a high and a low setpoint (`target_temp_low` and `target_temp_high`) |
| `side` | `left` | The edge it hangs from: `left`, `right`, or `bottom` |
| `offset` | `0` | How far below the top of the screen's lower third it hangs, in percent of the screen's height; negative moves it up. It is centred on that line unless moved. On the bottom it is centred along the edge instead, and `offset` moves it right, in percent of the screen's width; negative moves it left |

Collapsed, it is an oval most of the way off the screen, showing the temperature with the high above it and the low below. A tap slides it out, keeping the figures where they are, and brings in a column of modes between them and the edge (off, heat, cool and auto, of those the thermostat offers) and a dial round the inside of its far side, with a hash for every degree and a longer one for every fifth. A tap on it again, a press anywhere else, or ten seconds without a touch puts it back. On the right, everything is mirrored. On the bottom, it is turned up off the edge: a wide oval with the low, the temperature and the high in a row, the modes in a row under them, and the dial across the top, cooler to the left. It hangs where the floorplan's level dots are, so give the floorplan levels enough `padding.bottom` (see [floorplans](#floorplans)) to lift them over it.

It is drawn in the mode's colour, a line of it round a wash of it: the primary colour for heat, the secondary for cool, and grey only for off; it keeps its colour while the equipment is idle. In auto it takes the colour of whatever the equipment is doing, and while it idles, of whichever it would do next: heat if the house is nearer the low setpoint, cool if nearer the high. While the equipment is heating or cooling, a flame or a snowflake shows over the figures and air flows off its open side.

The dial sets the setpoint the mode works to, the low while heating and the high while cooling, shown by a mark in the mode's colour level with the temperature. Drag anywhere on the dial and the scale turns under the mark, the way the finger goes (up for cooler and down for warmer at the side, right for cooler and left for warmer at the bottom), between the thermostat's `min_temp` and `max_temp` and never to within its `target_temp_step` of the other setpoint; let go and the scale snaps so the nearest hash meets the mark, and the setpoint is sent. Pull past where it can go and the scale stops, while the setpoint's figure swells the harder it is pulled, springing back once let go. In auto and off there is no one setpoint to set, so the dial is not there. Both setpoints go together, since a thermostat with a range takes neither on its own.

### transcript

A line along the bottom that types itself out, for whatever was last spoken aloud.

```yaml
transcript:
  entity_id: input_text.last_announcement
  syllables_per_second: 4
  content_marker: chime_tts
```

It waits for the speaker named by the panel's profile rather than appearing the moment the text is written, since the text usually lands while the speech is still being rendered. It starts when that speaker starts playing something whose `media_content_id` contains `content_marker`, including when an announcement takes over from music without the speaker going idle; if the text arrives after the announcement has already started, it starts at once. Music starting, or already playing, does not count. `content_marker` falls back to the [`visualizer`](#visualizer)'s when it is left out, so a config with both usually names it once; with neither, anything the speaker starts playing counts. A speaker that has not started within 30 seconds is not coming, and the line is shown whole instead. Without a `media_player` on the profile it starts as soon as the text arrives. Whatever was written before the panel loaded is shown whole rather than typed out again.

`syllables_per_second` is the pace, not the duration: a long announcement and a short one are read at the same speed rather than taking the same time. The default is about the rate of a voice reading aloud. Syllables rather than characters, so a long word takes longer than a short one without taking longer in proportion to how it is spelled; punctuation adds a pause on top where there is any, but nothing depends on there being. It affects only the animation, not what is shown.

Nearly every announcement fits on one line. One that does not wraps once it reaches two thirds of the panel's width, to at most three lines, and anything past that ends in an ellipsis — a line long enough to need a fourth is long enough that a wall is the wrong place to read it. However many lines it runs to, it grows upward over the panel rather than shortening it.

### mcw

Master warning and master caution lights, side by side at the top centre of every face, warning on the left.

```yaml
mcw:
  warning_entity_id: binary_sensor.master_warning
  caution_entity_id: binary_sensor.master_caution
  clear_event: MCW_CLEAR
  hold_seconds: 1
  warning_color: "#ff3030"
  caution_color: "#ffb000"
```

Every key has a default, so `mcw: {}` turns it on. Each master is a Home Assistant binary sensor that is `on` while its tier has an alert nobody has cleared, with an `alerts` attribute listing every active alert in that tier, cleared or not, newest first. Each alert is a mapping of `entity_id`, `message`, `triggered` (an ISO 8601 time) and `cleared`. The panel draws from the masters alone, so a new alert needs no change here.

A master has three looks. While it is `on` it is lit and flashing. While it is off with alerts still listed, it sits dimmed in its place, for asking what they are. With no alerts at all it is not there, and cannot be pressed.

Tapping a master opens its tier's alerts, each with the local time it triggered and the zone; cleared ones are dimmed but stay listed. Tapping anywhere closes the list, and it closes itself if its alerts all go.

Holding a lit master for `hold_seconds` clears it: the panel fires `clear_event` with `event_data: {tier: warning}` or `{tier: caution}`, the way it fires any [event](#what-the-panel-may-fire). Turning `mcw` on is enough to allow `clear_event`; it does not need listing under `events` as well. Home Assistant records the clear, so the master goes dark on every panel at once, when the state stream says it has rather than when the finger lifts.

`warning_color` and `caution_color` may name a colour from [`colors`](#colors). The two captions are `master_warning` and `master_caution` under [`labels`](#labels).

### popups

Cameras that come up over the panel while a binary sensor is `on`, whichever face is showing.

```yaml
popups:
  - entity_id: binary_sensor.porch_activity
    camera:
      entity_id: camera.front_door
      title: Front Door
      stream_type: go2rtc
      stream: front_door
    ratio: 1.7778
```

`camera` is written the way a camera on a [camera face](cameras.md#naming-a-camera) is, bare entity id or block, and plays live the same way. `ratio` is the picture's width over its height, which the window is shaped to; it defaults to 16:9.

When the sensor turns `on`, the camera's window opens out of the middle of the screen over whatever face is up, and folds back into it when the sensor goes off. It is drawn as something to act on now: its band is solid in the `secondary` colour and counts up from when the sensor came on (`+0:42`) rather than showing the time, and its corner brackets pulse in the same colour. A panel that loads while the sensor is already on opens it at once. The cube can still be turned under it by the face map, but not by a swipe, since the window is in the way. A tap on the glass around the window puts it away, and it stays away until the sensor has gone off and come on again; a tap on the picture does nothing, so a hand reaching for the face under it does not dismiss it by accident. One popup is up at a time: if two sensors are on, the first listed shows, and the next comes up once it has gone.

A popup's sensor and camera are allowed through the proxy by being named here. Every panel shows the popups unless its profile sets `popups: false`, which is [inherited](panels.md), so a guest room and anything built on it can be kept out of it at once.

### visualizer

A full-screen overlay while a media player is playing something matching.

```yaml
visualizer:
  content_marker: chime_tts
  style: bars
  reference_color: default
  rotate: true
  demo: false
  demo_clip: sounds/demo.wav
```

`style` picks which of the shipped pages draws the overlay:

- `bars`, the default, is a mirrored row of bars on a flat canvas, covering the panel. It idles on a faint noise for half a second after the sound stops, then fades.
- `ridgeline` is a plane of lines tilted away from the viewer, each standing up in peaks the way flames do along a Rubens tube and trailing a glow as it travels toward the front; at rest the lines carry only static. It is anchored to the bottom of the panel.
- `corona` is a single such line wrapped round into a ring so its ends meet, glowing outward and, more faintly, inward, with the place its ends meet starting somewhere round the ring at random. It sits over the middle of the panel.
- `halo` is a few ribbons wound into a ring, each woven from fine strands like silk, twisting as they go round so they fold into bright creases, with sparks riding along them. The sound swells the ring, opens the ribbons and throws the sparks clear. It starts turned somewhere round at random. It sits over the middle of the panel.

`ridgeline`, `corona` and `halo` are drawn over the panel rather than in place of it, with the announcement's transcript above them; they arrive at once and fade away two seconds after the sound stops.

`reference_color` is the colour each style's palette is worked out from: its lines, glow and sparks keep its hue and step toward dim and toward white from it. `default`, `none` or leaving it out keeps the shipped blue. `primary` and `secondary` take those colours from [`colors`](#colors), and a hex colour such as `"#8a5cf6"` is used as given. Anything else is refused when the config loads.

`rotate` turns the ring styles, `corona` and `halo`, clockwise once a minute from wherever they start. It is on by default; `false` holds them still at their random starting angle. `bars` and `ridgeline` ignore it.

`demo` puts a button on the front page that plays `demo_clip` through the overlay the way an announcement would, for seeing a style without one; it is off by default. `demo_clip` is an audio file in the resources directory, and if it is missing the demo turns itself off with a line in the log. While the demo is on, `?visualizerDemo=bars`, `ridgeline`, `corona` or `halo` on the front page's address picks which style the button plays instead of `style`. Any spoken clip works; on a Mac, `say -o demo.aiff "…" && afconvert -f WAVE -d LEI16@48000 demo.aiff demo.wav` makes one.

The overlay follows the media player named by the panel's profile, so each room reacts to its own speaker. Having the block at all is what turns it on; the page it draws with ships with the panel, so there is nothing to point it at.

Match `content_marker` against a path segment rather than a hostname. A player holds onto the address it was handed, so anything still queued when an instance is renamed carries the old host, and a marker that names one is right until exactly the moment it matters.

The audio is relayed through the panel rather than read from Home Assistant directly. The overlay analyses the sound it is drawing, and a browser will not hand a cross-origin recording to an analyser without a header Home Assistant does not send; serving both from here sidesteps that, and the signed media address stays on this side. The relay only ever fetches what a configured speaker is playing at that moment, so it cannot be pointed at anything else.

### light

What every light the panel can colour shares, the guest face's room light and any light on the floorplan. `default_xy` is the CIE xy point the middle of a colour wheel sets, `[0.469, 0.403]` (the warm white of Home Assistant's `full` light profile) unless you say otherwise.

```yaml
light:
  default_xy: [0.469, 0.403]
```

### labels

Section headings, the horizon's two captions, where the hourly forecast starts, the guest face's network, flight and alarm cards, the departure face's travel card and incident banner, the two master lights, and the tag on a cleared alert, in case yours should not read as they do here.

```yaml
labels:
  notices: Notices
  agenda: Today
  sunrise: Sunrise
  sunset: Sunset
  now: Now
  wifi: Guest WiFi
  wifi_network: SSID
  wifi_password: Password
  flight_status: Status
  flight_number: Flight
  flight_route: Route
  flight_departs: Departs
  flight_gate: Gate
  flight_lands: Lands
  flight_on_time: On time
  flight_delayed: "Delayed {minutes} min"
  flight_taking_off: Taking off
  flight_awaiting_departure: Awaiting departure
  flight_cancelled: Cancelled
  alarm: Alarm Clock
  light_colour: Colour
  light_brightness: Brightness
  master_warning: Master Warning
  master_caution: Master Caution
  alert_cleared: ACK
  travel: Travel
  forecast: Forecast
  travel_idle: No trips
  travel_more: More trips
  travel_drive: Drive
  travel_in_traffic: in traffic
  travel_distance: Distance
  travel_destination: Destination
  travel_checked: Checked
  travel_checked_note: checked
  travel_all_day: All day
  travel_countdown: T
  travel_away: Away
  travel_send: Send to phone
  travel_sent: Sent
  travel_send_failed: Not sent
  leave_by: Leave by
  minutes: min
  hours_short: h
  minutes_short: m
  leave_now: Now
  departed: Gone
  incidents: Active incidents
  incidents_other: and {count} other
  incidents_others: and {count} others
  incidents_unnamed: Unnamed road
  incidents_near: near {road}
  incidents_type_unknown: Incident
  incidents_closed: Closed
  incidents_since: Since
  incidents_until: until
  incidents_range: "{start} to {end}"
  incidents_clears_in: Clears in ~{duration}
  incidents_clears_on: Clears {day}
  incidents_cleared_at: Should have cleared at {time}
  incidents_cleared_on: Should have cleared {day}
  incidents_starts_in: Starts in {duration}
  incidents_starts_on: Starts {day}
  incidents_ongoing: ongoing since {day}
  incidents_hours: hr
  incidents_today: Today
  clock_utc: UTC
  clock_ntp: NTP
  critical_switch_confirm: Are you sure you want to turn off {label}?
  critical_switch_on: "On"
  critical_switch_off: "Off"
  critical_switch_turn_off: Turn off
  critical_switch_cancel: Cancel
  route_tools_title: Travel routes
  route_tools_empty: No routes are currently displayed.
  route_tools_via: "via {count} points"
  route_tools_cached: "Cached {when}"
  route_tools_when: "{day} · {time}"
  route_tools_age: "{age} ago · {weekday} {time}"
  route_tools_today: today
  route_tools_yesterday: yesterday
  route_tools_just_now: just now
  route_tools_day: day
  route_tools_days: days
  route_tools_week: week
  route_tools_weeks: weeks
  route_tools_month: month
  route_tools_months: months
  route_tools_year: year
  route_tools_years: years
  route_tools_confirm_age: "Replace the route from {age} ago?"
  route_tools_confirm_unknown: "Replace this route?"
  route_tools_unknown: Unknown
  route_tools_unknown_destination: Unknown destination
  route_tools_regenerate_route: "Replace the route for {name}"
  route_tools_regenerating: "Replacing the route for {name}"
  route_tools_regenerated: "Route replaced · conditions in ~{minutes} min"
  route_tools_regenerated_untimed: Route replaced
  route_tools_failed: Could not replace the route
  route_tools_confirm: "Replace {day}'s route?"
  route_tools_regenerate: Replace
  route_tools_cancel: Keep
```

### What the panel may switch

```yaml
toggleable_domains: [light, switch, group, input_boolean, cover]
```

A tap is refused unless the entity is one some panel actually draws as a control — a light or a fan on the floorplan, a configured toggle, a control on a [guest face](panels.md#the-guest-face), or a critical switch on a [network face](panels.md#the-network-face) card — **and** its domain is in this list. Everything else is read-only no matter what is sent.

Setting a value rather than switching is held to the same rule, with a fixed set of domains in place of this list: a `light`'s brightness, a `cover`'s position, the time an `input_datetime` holds, and a `climate` entity's mode and setpoints. The allowlist is the whole house's rather than one panel's, so a floorplan light can be dimmed as well as switched, even from a panel whose own floorplan does not draw it.

### What the panel may fire

```yaml
events:
  - DOORBELL_SILENCE
```

A panel fires a Home Assistant event by posting its type and data to `/api/event`, and cube fires it through `pyscript.fire_event`. That needs [pyscript](https://github.com/custom-components/pyscript) and a service of that name taking `event_type` and `event_data`: Home Assistant only fires an event over its websocket for an administrator's token, and this keeps cube's token from needing to be one.

An event is refused unless `events` lists it, or a section of the config fires it itself, as [`mcw`](#mcw) does with its `clear_event`. The data is passed on as sent, so an allowed event should be one whose listeners are safe to hand whatever a panel sends them; which events may be fired is the line cube holds. `events` is empty unless set.

## Applying changes

`config.yaml` is read when cube starts, so restart it after editing:

```bash
docker compose restart
```

Running from source, stop `make run` and start it again.

Floorplan drawings and icons are read per request and need no restart.
