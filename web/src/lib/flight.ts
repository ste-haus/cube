import { strftime } from "./format";
import type { Labels } from "./types";

/*
 * The tracked flight, as the guest face's travel section shows it: where it is in its life, from
 * the `stage` of the sensor that says one is tracked, and its details, from the attributes of the
 * sensor that tracks it. The words are a traveller's rather than the tracking's, so a flight whose
 * position has been lost is still in the air.
 */

export const STAGE_ATTRIBUTE = "stage";

/** The flight on the calendar is not one the flight database knows, so there is nothing to tell a guest. */
const STAGE_UNMATCHED = "unmatched";
const STAGE_UPCOMING = "upcoming";
const STAGE_DELAYED = "delayed";
const STAGE_CANCELLED = "cancelled";
const STAGES_GONE = new Set(["departed", "assumed_departed"]);

const MODE_DEPARTURE = "departure";
const MODE_ARRIVAL = "arrival";

const TIME_FORMAT = "%H:%M";
const MS_PER_MINUTE = 60_000;
const ROUTE_ARROW = " → ";
const MINUTES_PLACEHOLDER = "{minutes}";

/** `waiting` is a hollow dot: nothing is known of the flight yet but the calendar's word. */
export type FlightTone = "waiting" | "good" | "late" | "cancelled";

/** `ping` is a flight being watched, `pulse` one taking off or landing now. */
export type FlightMotion = "ping" | "pulse" | null;

export interface FlightStatus {
  label: string;
  tone: FlightTone;
  motion: FlightMotion;
}

export interface FlightRow {
  label: string;
  value: string;
}

export interface Flight {
  status: FlightStatus | null;
  rows: FlightRow[];
}

type Attribute = (name: string) => unknown;

interface Look {
  label: keyof Labels;
  tone: FlightTone;
  motion: FlightMotion;
}

const LOOKS: Record<string, Look> = {
  [STAGE_UPCOMING]: { label: "flight_scheduled", tone: "waiting", motion: null },
  confirmed: { label: "flight_on_time", tone: "good", motion: "ping" },
  [STAGE_DELAYED]: { label: "flight_delayed", tone: "late", motion: null },
  takeoff: { label: "flight_taking_off", tone: "good", motion: "pulse" },
  not_departed: { label: "flight_awaiting_departure", tone: "late", motion: null },
  tracking: { label: "flight_in_the_air", tone: "good", motion: null },
  position_lost: { label: "flight_in_the_air", tone: "good", motion: null },
  landing: { label: "flight_landing", tone: "good", motion: "pulse" },
  landed: { label: "flight_landed", tone: "good", motion: null },
  assumed_landed: { label: "flight_landed", tone: "good", motion: null },
  departed: { label: "flight_departed", tone: "good", motion: null },
  assumed_departed: { label: "flight_departed", tone: "good", motion: null },
  [STAGE_CANCELLED]: { label: "flight_cancelled", tone: "cancelled", motion: null },
};

function text(value: unknown): string {
  return value === null || value === undefined ? "" : String(value).trim();
}

function moment(value: unknown): Date | null {
  const at = new Date(text(value));

  return Number.isNaN(at.getTime()) ? null : at;
}

function delayOf(attribute: Attribute, leg: string): number {
  const minutes = Number(attribute(`${leg}_delay`));

  return Number.isFinite(minutes) ? minutes : 0;
}

/** When a leg happens: its actual or estimated time, else its scheduled time plus any delay. */
function legTime(attribute: Attribute, leg: string): Date | null {
  const known = moment(attribute(`${leg}_actual`)) ?? moment(attribute(`${leg}_estimated`));
  if (known) {
    return known;
  }

  const scheduled = moment(attribute(`${leg}_scheduled`));

  return scheduled && new Date(scheduled.getTime() + delayOf(attribute, leg) * MS_PER_MINUTE);
}

function clock(at: Date | null): string {
  return at ? strftime(at, TIME_FORMAT) : "";
}

function statusOf(stage: string, attribute: Attribute, labels: Labels): FlightStatus | null {
  const look = LOOKS[stage];
  if (!look) {
    return null;
  }

  const late = delayOf(attribute, MODE_DEPARTURE) || delayOf(attribute, MODE_ARRIVAL);
  const label = labels[look.label].replace(MINUTES_PLACEHOLDER, String(late));

  return { label, tone: look.tone, motion: look.motion };
}

/**
 * The flight to show, or null when there is none, or none worth showing a guest. A row with nothing
 * to say is left out, and a cancelled flight keeps only what it was. The gate is for whoever is
 * leaving, until they have, and the claim for whoever is being picked up.
 */
export function flightOf(tracked: boolean, stage: unknown, attribute: Attribute, labels: Labels): Flight | null {
  const at = text(stage);
  const number = text(attribute("flight"));
  if (!tracked || at === STAGE_UNMATCHED || number === "") {
    return null;
  }

  const origin = text(attribute("departure_iata"));
  const destination = text(attribute("arrival_iata"));
  const mode = attribute("mode");

  const rows: FlightRow[] = [
    { label: labels.flight_number, value: [text(attribute("airline")), number].filter(Boolean).join(" ") },
    { label: labels.flight_route, value: origin && destination ? `${origin}${ROUTE_ARROW}${destination}` : "" },
  ];

  if (at !== STAGE_CANCELLED) {
    const departs = at === STAGE_UPCOMING ? moment(attribute("calendar_start")) : legTime(attribute, MODE_DEPARTURE);
    const gate = mode === MODE_DEPARTURE && !STAGES_GONE.has(at) ? text(attribute("departure_gate")) : "";
    const claim = mode === MODE_ARRIVAL ? text(attribute("arrival_baggage")) : "";

    rows.push(
      { label: labels.flight_departs, value: clock(departs) },
      { label: labels.flight_gate, value: gate },
      { label: labels.flight_lands, value: clock(legTime(attribute, MODE_ARRIVAL)) },
      { label: labels.flight_claim, value: claim },
    );
  }

  return { status: statusOf(at, attribute, labels), rows: rows.filter((row) => row.value !== "") };
}
