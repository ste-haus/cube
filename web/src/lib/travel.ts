import { strftime } from "./format";
import type { HistoryState, MapCamera, TravelTime } from "./types";

/*
 * A travel time sensor reads below nought while its route is not being kept up to date, so a
 * reading of nought or more is a trip under way and anything else, unknown and unavailable
 * included, is no trip at all.
 */

const MS_PER_SECOND = 1000;
const SECONDS_PER_MINUTE = 60;
const MINUTES_PER_HOUR = 60;
const HOURS_PER_DAY = 24;
const MS_PER_MINUTE = SECONDS_PER_MINUTE * MS_PER_SECOND;
const DEPARTURE_FORMAT = "%H:%M";
export const MINUS_SIGN = "\u2212";
const SECONDS_PER_HOUR = MINUTES_PER_HOUR * SECONDS_PER_MINUTE;
const SECONDS_PER_DAY = HOURS_PER_DAY * SECONDS_PER_HOUR;
// What Home Assistant calls a person who is at home.
const HOME = "home";

export type Urgency = "imminent" | "soon";

export interface ActiveRoute {
  /** What the route is known by, the same however a shared trip's lead changes hands. */
  key: string;
  route: TravelTime;
  minutes: number;
  /** The routes as configured: one, or for a trip people share, one for each of them. */
  members: TravelTime[];
}

export interface Thresholds {
  imminent_minutes: number;
  soon_minutes: number;
}

export interface SlowerThresholds {
  slower_percent: number;
  much_slower_percent: number;
  traffic_slower_minutes: number;
  traffic_slower_percent: number;
  traffic_much_slower_minutes: number;
  traffic_much_slower_percent: number;
}

/**
 * The routes under way, with their minutes rounded: the trips tied to a time to leave first,
 * then the ones that are always there, each in the order the config gives them.
 */
export function activeRoutes(routes: TravelTime[], read: (entityId: string) => string | null): ActiveRoute[] {
  const active = routes.flatMap((route) => {
    const state = read(route.entity_id);
    const minutes = state === null ? NaN : Number(state);

    return Number.isFinite(minutes) && minutes >= 0 ? [{ key: route.entity_id, route, minutes: Math.round(minutes), members: [route] }] : [];
  });

  return [...active.filter(isTrip), ...active.filter((entry) => !isTrip(entry))];
}

function isTrip({ route }: ActiveRoute): boolean {
  return route.departure_entity_id !== null;
}

const EVENT_START_ATTRIBUTE = "start_time";
const NAME_JOINER = " + ";
// What a person or a destination reads as when it says nothing of where they are, or it is.
const NOWHERE = ["", "not_home", "unknown", "unavailable"];

/**
 * What makes two people's trips the same one: the start of the event, where it is, and where they
 * are now. Nothing for a trip missing any of them, which is then nobody else's.
 */
function tripIdentity(
  { route }: ActiveRoute,
  read: (entityId: string) => string | null,
  attribute: (entityId: string, name: string) => unknown,
): string | null {
  const { departure_entity_id, calendar_entity_id, destination_entity_id, person_entity_id } = route;
  if (!departure_entity_id || !calendar_entity_id || !destination_entity_id || !person_entity_id) {
    return null;
  }

  const start = attribute(calendar_entity_id, EVENT_START_ATTRIBUTE);
  const destination = read(destination_entity_id);
  const place = read(person_entity_id);
  const known = [destination, place].every((where) => where !== null && !NOWHERE.includes(where));

  return start && known && departureAt(read(departure_entity_id)) ? JSON.stringify([start, destination, place]) : null;
}

/**
 * The routes with each trip people share, to the same event from the same place, made one in the
 * place of the first of them. It is named for all of them, last to first, and is otherwise the
 * trip of whoever has to leave first.
 */
export function joinShared(
  active: ActiveRoute[],
  read: (entityId: string) => string | null,
  attribute: (entityId: string, name: string) => unknown,
): ActiveRoute[] {
  const trips = new Map<string, ActiveRoute[]>();

  for (const entry of active) {
    const identity = tripIdentity(entry, read, attribute) ?? entry.key;
    trips.set(identity, [...(trips.get(identity) ?? []), entry]);
  }

  return [...trips.values()].map((sharing) => (sharing.length > 1 ? sharedTrip(sharing, read) : sharing[0]));
}

function sharedTrip(sharing: ActiveRoute[], read: (entityId: string) => string | null): ActiveRoute {
  const leaves = ({ route }: ActiveRoute) => Number(read(route.departure_entity_id as string));
  const lead = sharing.reduce((first, entry) => (leaves(entry) < leaves(first) ? entry : first));
  const members = sharing.flatMap((entry) => entry.members);
  const named = [...members].reverse();

  return {
    key: sharing[0].key,
    route: {
      ...lead.route,
      name: named.map(({ name }) => name).join(NAME_JOINER),
      short_name: named.map(({ name, short_name }) => short_name ?? name).join(NAME_JOINER),
    },
    minutes: lead.minutes,
    members,
  };
}

/**
 * The routes without the trips whose time to leave is more than `within` minutes off. A trip with
 * no time to leave stays, as do the routes that are always there; null leaves every route.
 */
export function withinReach(
  active: ActiveRoute[],
  read: (entityId: string) => string | null,
  now: Date,
  within: number | null,
): ActiveRoute[] {
  if (within === null) {
    return active;
  }

  return active.filter(({ route }) => {
    const leave = route.departure_entity_id === null ? null : departureAt(read(route.departure_entity_id));

    return leave === null || minutesLeft(leave, now) <= within;
  });
}

/**
 * The cards a looping carousel lays out at `offset`: the ones showing, with one more either side
 * for a swipe to slide in from, wrapping round the ends of the list.
 */
export function carouselStrip<T>(items: T[], offset: number, showing: number): T[] {
  const count = items.length;

  return Array.from({ length: showing + 2 }, (_, slot) => items[(((offset + slot - 1) % count) + count) % count]);
}

/** When to leave, from a Unix timestamp; nothing for anything else. */
export function departureAt(state: string | null): Date | null {
  const seconds = state === null ? NaN : Number(state);

  return Number.isFinite(seconds) && seconds > 0 ? new Date(seconds * MS_PER_SECOND) : null;
}

// A cleared stamp is the epoch, give or take the timezone it was written in, and means the
// route has not been asked about since its destination last changed.
const NEVER_BEFORE_SECONDS = SECONDS_PER_DAY;

/**
 * A moment from whatever holds one: an `input_datetime`'s `timestamp` attribute, a state that is
 * a Unix timestamp, or a state written as a local date and time the way Home Assistant writes
 * one, `2026-10-01 08:30:00`. A cleared stamp, or anything else, is no moment at all.
 */
export function momentOf(state: string | null, timestamp: unknown = null): Date | null {
  const numeric = typeof timestamp === "number" ? timestamp : state === null ? NaN : Number(state);
  if (Number.isFinite(numeric)) {
    return numeric > NEVER_BEFORE_SECONDS ? new Date(numeric * MS_PER_SECOND) : null;
  }

  const written = localMoment(state);

  return written && written.getTime() > NEVER_BEFORE_SECONDS * MS_PER_SECOND ? written : null;
}

/** A local date and time as Home Assistant writes one, space and all; nothing for anything else. */
export function localMoment(text: string | null): Date | null {
  if (!text) {
    return null;
  }

  const moment = new Date(text.replace(" ", "T"));

  return Number.isNaN(moment.getTime()) ? null : moment;
}

/**
 * How long ago a moment was, in words, the way moment.js's `fromNow` puts it: "4 minutes ago",
 * "1 hour ago", in the largest whole unit that fits.
 */
export function timeAgo(then: Date, now: Date, locale?: string): string {
  const seconds = Math.max(Math.round((now.getTime() - then.getTime()) / MS_PER_SECOND), 0);
  const words = new Intl.RelativeTimeFormat(locale, { numeric: "always" });

  if (seconds < SECONDS_PER_MINUTE) {
    return words.format(-seconds, "second");
  }

  if (seconds < SECONDS_PER_HOUR) {
    return words.format(-Math.floor(seconds / SECONDS_PER_MINUTE), "minute");
  }

  if (seconds < SECONDS_PER_DAY) {
    return words.format(-Math.floor(seconds / SECONDS_PER_HOUR), "hour");
  }

  return words.format(-Math.floor(seconds / SECONDS_PER_DAY), "day");
}

const ROUTE_SEPARATOR = "_to_";
const WORD_SEPARATOR = "_";
const ENTITY_DOMAIN_SEPARATOR = ".";

/**
 * Where a route goes, from its entity's name when it is named `<from>_to_<to>`, the way a route
 * that is always there tends to be: `sensor.travel_time_home_to_lab` goes to "Lab". Anything not
 * named that way says nothing.
 */
export function destinationFromName(entityId: string): string | null {
  const objectId = entityId.slice(entityId.indexOf(ENTITY_DOMAIN_SEPARATOR) + 1);
  const at = objectId.lastIndexOf(ROUTE_SEPARATOR);
  if (at < 0) {
    return null;
  }

  const words = objectId
    .slice(at + ROUTE_SEPARATOR.length)
    .split(WORD_SEPARATOR)
    .filter(Boolean);

  return words.length > 0 ? words.map((word) => word[0].toUpperCase() + word.slice(1)).join(" ") : null;
}

/** The whole minutes traffic adds to a route, or nought when it adds none. */
export function trafficDelay(minutes: number, freeFlow: number | null): number {
  return freeFlow === null ? 0 : Math.max(Math.round(minutes - freeFlow), 0);
}

/** When to leave, on a 24-hour clock. */
export function departureTime(leave: Date): string {
  return strftime(leave, DEPARTURE_FORMAT);
}

/** Any time of day the travel card shows, on the same 24-hour clock as when to leave. */
export const clockTime = departureTime;

function minutesLeft(leave: Date, now: Date): number {
  return (leave.getTime() - now.getTime()) / MS_PER_MINUTE;
}

/**
 * The countdown to the time to leave, in whole minutes below nought, as a launch counts down, or
 * null once the time has come. It rounds away from nought, as a timer does, so it never reads
 * nought while there is still time: half a minute to go is minus one.
 */
export function countdown(leave: Date, now: Date): number | null {
  const left = minutesLeft(leave, now);

  return left > 0 ? -Math.ceil(left) : null;
}

export interface Figure {
  value: string;
  unit: "hours" | "minutes";
}

const MINUTES_PER_HALF_HOUR = MINUTES_PER_HOUR / 2;

/** The figures so many minutes show as, to the minute: `45`, `1` and `15`, or `2`. */
export function durationFigures(minutes: number): Figure[] {
  const hours = Math.floor(minutes / MINUTES_PER_HOUR);
  const rest = minutes % MINUTES_PER_HOUR;
  const figures: Figure[] = [];

  if (hours > 0) {
    figures.push({ value: String(hours), unit: "hours" });
  }
  if (rest > 0 || hours === 0) {
    figures.push({ value: String(rest), unit: "minutes" });
  }

  return figures;
}

/**
 * The figures a countdown of so many minutes shows: to the minute under an hour, and from there
 * up to the half hour, rounded down so it never gives more time than there is.
 */
export function countdownFigures(minutes: number): Figure[] {
  return durationFigures(minutes < MINUTES_PER_HOUR ? minutes : minutes - (minutes % MINUTES_PER_HALF_HOUR));
}

const CLOCK_PAD = 2;

/**
 * The countdown to the time to leave to the second, as a clock reads it, `−11:42`, or `−1:05:09`
 * an hour or more out, or null once the time has come.
 */
export function countdownClock(leave: Date, now: Date): string | null {
  const left = Math.ceil((leave.getTime() - now.getTime()) / MS_PER_SECOND);
  if (left <= 0) {
    return null;
  }

  const hours = Math.floor(left / SECONDS_PER_HOUR);
  const minutes = Math.floor((left % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE);
  const seconds = String(left % SECONDS_PER_MINUTE).padStart(CLOCK_PAD, "0");

  const clock = hours > 0 ? `${hours}:${String(minutes).padStart(CLOCK_PAD, "0")}:${seconds}` : `${minutes}:${seconds}`;

  return `${MINUS_SIGN}${clock}`;
}

/**
 * Whether a trip is still waiting to leave from here: always, unless it names who takes it and
 * they are somewhere other than home, in which case they have left already or are leaving from
 * elsewhere. A person Home Assistant cannot place might still be at the door, so the trip is
 * treated as theirs to leave on: a tracker that drops out never silences a late trip.
 */
export function leavesFromHome(route: TravelTime, read: (entityId: string) => string | null): boolean {
  if (route.person_entity_id === null) {
    return true;
  }

  const where = read(route.person_entity_id);

  return where === null || where === HOME;
}

/** How near the time to leave is: imminent once it is close or gone, soon as it nears. */
export function urgency(leave: Date, now: Date, thresholds: Thresholds): Urgency | null {
  const left = minutesLeft(leave, now);

  if (left < thresholds.imminent_minutes) {
    return "imminent";
  }

  return left < thresholds.soon_minutes ? "soon" : null;
}

const WHOLE_PERCENT = 100;

/**
 * How much slower than usual a route that is always there is running, in the same terms as a trip
 * that is due: soon once it is more than `slower_percent` over its usual minutes, imminent once it
 * is more than `much_slower_percent` over. A route with no usual time to go by is neither.
 */
export function slowness(minutes: number, usual: number | null, thresholds: SlowerThresholds): Urgency | null {
  if (!usable(usual)) {
    return null;
  }

  const over = ((minutes - usual) / usual) * WHOLE_PERCENT;

  if (over > thresholds.much_slower_percent) {
    return "imminent";
  }

  return over > thresholds.slower_percent ? "soon" : null;
}

/**
 * How much traffic is slowing a route down, from what it adds over the route's free-flow minutes:
 * soon once it adds more than both `traffic_slower_minutes` and `traffic_slower_percent`, imminent
 * once more than both of the much-slower pair. Needing both keeps a few minutes on a short route,
 * and a small share of a long one, from counting. A route with no free flow to go by is neither.
 */
export function trafficSlowness(minutes: number, freeFlow: number | null, thresholds: SlowerThresholds): Urgency | null {
  if (!usable(freeFlow)) {
    return null;
  }

  const added = minutes - freeFlow;
  const over = (added / freeFlow) * WHOLE_PERCENT;

  if (added > thresholds.traffic_much_slower_minutes && over > thresholds.traffic_much_slower_percent) {
    return "imminent";
  }

  return added > thresholds.traffic_slower_minutes && over > thresholds.traffic_slower_percent ? "soon" : null;
}

/**
 * How slow a route that is always there is running: against its usual time when it has one, and
 * only when it has none, against what traffic adds. A usual time that says all is well is believed,
 * since it already counts the traffic that is usual at this hour.
 */
export function commuteSlowness(
  minutes: number,
  usual: number | null,
  freeFlow: number | null,
  thresholds: SlowerThresholds,
): Urgency | null {
  return usable(usual) ? slowness(minutes, usual, thresholds) : trafficSlowness(minutes, freeFlow, thresholds);
}

function usable(minutes: number | null): minutes is number {
  return minutes !== null && Number.isFinite(minutes) && minutes > 0;
}

/*
 * How a due trip moves. A soon one breathes as a lit caution does; an imminent one pulses, quicker
 * and deeper, but smoothly, since a hard blink is a master warning's alone. Anything beating with a
 * trip keeps in step with everything else that is by `beatPhase`.
 */
export const BREATHE_MS = 3000;
export const PULSE_MS = 900;

/** How long a beat of each kind takes. */
export const BEAT_MS: Record<Urgency, number> = {
  soon: BREATHE_MS,
  imminent: PULSE_MS,
};

/**
 * A delay that starts a repeating animation part of the way through, so that anything started
 * with one, whenever, is at the same point of its beat as everything else on the page that was:
 * the phase is taken from the page's clock rather than from when the animation began.
 */
export function beatPhase(beatMs: number, now: number = performance.now()): string {
  return `${-(now % beatMs)}ms`;
}

/**
 * How many minutes a route's time moved the last time it did, from its recorded history, oldest
 * first: against the last reading that differed from now, as long as the route was being kept up
 * to date the whole time between. A gap where it read below nought is a different trip, and says
 * nothing about this one. Below nought when it has got quicker.
 */
export function trendOf(history: HistoryState[], minutes: number): number | null {
  for (let at = history.length - 1; at >= 0; at -= 1) {
    const { state } = history[at];
    const reading = state === null ? NaN : Number(state);

    if (!Number.isFinite(reading) || reading < 0) {
      return null;
    }

    const rounded = Math.round(reading);
    if (rounded !== minutes) {
      return minutes - rounded;
    }
  }

  return null;
}

const PLACE_GAP = /\s+/g;
const PLACE_GAP_TO = " ";

/** Whether two places are written the same, give or take case and spacing. */
export function samePlace(one: string | null, other: string | null): boolean {
  const plain = (place: string) => place.trim().replace(PLACE_GAP, PLACE_GAP_TO).toLowerCase();

  return Boolean(one && other) && plain(one as string) === plain(other as string);
}

/*
 * The map a list of them shows, the dashboard's or a departure face's: the first whose
 * `visible_when` is on, else the last, which names none. The config refuses a list that does not end that way, so there is always one to show.
 */
export function shownMap(maps: MapCamera[], isOn: (entityId: string) => boolean): MapCamera {
  return maps.find((map) => map.visible_when !== null && isOn(map.visible_when)) ?? maps[maps.length - 1];
}
