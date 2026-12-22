import { strftime } from "./format";
import type { Labels } from "./types";

/*
 * The tracked flight, as the guest face's travel section shows it: how it is doing, from the `stage`
 * of the sensor that says one is tracked, and its details, from the attributes of the sensor that
 * tracks it. It is only ever a departure that has not left: the tracker learns which way a flight is
 * going from its first match, so before that there is nothing to show either.
 */

export const STAGE_ATTRIBUTE = "stage";

const STAGE_CANCELLED = "cancelled";

const MODE_DEPARTURE = "departure";
const LEG_DEPARTURE = "departure";
const LEG_ARRIVAL = "arrival";

/** Reported gone, which the sensor can say while its stage is still `takeoff`. */
const STATUSES_GONE = new Set(["departed", "assumed_departed"]);

const TIME_FORMAT = "%H:%M";
const MS_PER_MINUTE = 60_000;
const ROUTE_ARROW = " → ";
const MINUTES_PLACEHOLDER = "{minutes}";

export type FlightTone = "good" | "late" | "cancelled";

/** `ping` is a flight being watched, `pulse` one taking off now. */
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
  status: FlightStatus;
  rows: FlightRow[];
}

type Attribute = (name: string) => unknown;

interface Look {
  label: keyof Labels;
  tone: FlightTone;
  motion: FlightMotion;
}

/** The stages of a departure that has not left; any other is not shown. */
const LOOKS: Record<string, Look> = {
  confirmed: { label: "flight_on_time", tone: "good", motion: "ping" },
  delayed: { label: "flight_delayed", tone: "late", motion: null },
  takeoff: { label: "flight_taking_off", tone: "good", motion: "pulse" },
  not_departed: { label: "flight_awaiting_departure", tone: "late", motion: null },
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

function statusOf(look: Look, attribute: Attribute, labels: Labels): FlightStatus {
  const late = delayOf(attribute, LEG_DEPARTURE) || delayOf(attribute, LEG_ARRIVAL);
  const label = labels[look.label].replace(MINUTES_PLACEHOLDER, String(late));

  return { label, tone: look.tone, motion: look.motion };
}

/**
 * The flight to show, or null when there is none, it is a pickup, or it has left. A row with nothing
 * to say is left out, and a cancelled flight keeps only what it was.
 */
export function flightOf(tracked: boolean, stage: unknown, attribute: Attribute, labels: Labels): Flight | null {
  const at = text(stage);
  const look = LOOKS[at];
  const number = text(attribute("flight"));
  const leaving = attribute("mode") === MODE_DEPARTURE && !STATUSES_GONE.has(text(attribute("status")));

  if (!tracked || !look || !leaving || number === "") {
    return null;
  }

  const origin = text(attribute("departure_iata"));
  const destination = text(attribute("arrival_iata"));

  const rows: FlightRow[] = [
    { label: labels.flight_number, value: [text(attribute("airline")), number].filter(Boolean).join(" ") },
    { label: labels.flight_route, value: origin && destination ? `${origin}${ROUTE_ARROW}${destination}` : "" },
  ];

  if (at !== STAGE_CANCELLED) {
    rows.push(
      { label: labels.flight_departs, value: clock(legTime(attribute, LEG_DEPARTURE)) },
      { label: labels.flight_gate, value: text(attribute("departure_gate")) },
      { label: labels.flight_lands, value: clock(legTime(attribute, LEG_ARRIVAL)) },
    );
  }

  return { status: statusOf(look, attribute, labels), rows: rows.filter((row) => row.value !== "") };
}
