import { describe, expect, it } from "vitest";

import { flightOf } from "../flight";
import type { Labels } from "../types";

const LABELS = {
  flight_number: "Flight",
  flight_route: "Route",
  flight_departs: "Departs",
  flight_gate: "Gate",
  flight_lands: "Lands",
  flight_on_time: "On time",
  flight_delayed: "Delayed {minutes} min",
  flight_taking_off: "Taking off",
  flight_awaiting_departure: "Awaiting departure",
  flight_cancelled: "Cancelled",
} as Labels;

/* No zone, so they read as local time wherever the tests run. */
const DEPARTURE = {
  flight: "AS3433",
  airline: "Alaska Airlines",
  mode: "departure",
  status: "scheduled",
  departure_iata: "SEA",
  departure_gate: "C9",
  departure_scheduled: "2026-12-22T17:45:00",
  arrival_iata: "BLI",
  arrival_scheduled: "2026-12-22T18:32:00",
};

function flight(stage: string, attributes: Record<string, unknown> = DEPARTURE, tracked = true) {
  return flightOf(tracked, stage, (name) => attributes[name] ?? null, LABELS);
}

function rows(stage: string, attributes?: Record<string, unknown>) {
  return Object.fromEntries((flight(stage, attributes)?.rows ?? []).map((row) => [row.label, row.value]));
}

describe("flightOf", () => {
  it("shows nothing with no flight tracked", () => {
    expect(flight("confirmed", DEPARTURE, false)).toBeNull();
    expect(flight("confirmed", {})).toBeNull();
  });

  it("shows a departure and what is known of it", () => {
    expect(rows("confirmed")).toEqual({
      Flight: "Alaska Airlines AS3433",
      Route: "SEA → BLI",
      Departs: "17:45",
      Gate: "C9",
      Lands: "18:32",
    });
    expect(rows("confirmed", { ...DEPARTURE, departure_gate: null })).not.toHaveProperty("Gate");
  });

  it("never shows a pickup, or a flight before its direction is known", () => {
    expect(flight("confirmed", { ...DEPARTURE, mode: "arrival" })).toBeNull();
    expect(flight("upcoming", { ...DEPARTURE, mode: null })).toBeNull();
  });

  it("shows nothing once the flight has left, even while its stage is still takeoff", () => {
    for (const stage of ["departed", "assumed_departed", "tracking", "unmatched"]) {
      expect(flight(stage)).toBeNull();
    }

    expect(flight("takeoff", { ...DEPARTURE, status: "departed" })).toBeNull();
  });

  it("takes the latest time known, or the scheduled one plus its delay", () => {
    const estimated = { ...DEPARTURE, departure_delay: 25, departure_estimated: "2026-12-22T18:12:00" };

    expect(rows("delayed", estimated).Departs).toBe("18:12");
    expect(rows("delayed", { ...DEPARTURE, departure_delay: 25 }).Departs).toBe("18:10");
    expect(rows("takeoff", { ...estimated, departure_actual: "2026-12-22T18:14:00" }).Departs).toBe("18:14");
  });

  it("says how late a delayed flight is, from whichever end is late", () => {
    expect(flight("delayed", { ...DEPARTURE, departure_delay: 25 })?.status.label).toBe("Delayed 25 min");
    expect(flight("delayed", { ...DEPARTURE, arrival_delay: 10 })?.status.label).toBe("Delayed 10 min");
  });

  it("keeps only what a cancelled flight was", () => {
    expect(rows("cancelled")).toEqual({ Flight: "Alaska Airlines AS3433", Route: "SEA → BLI" });
  });

  it("pings while on time, pulses at takeoff, and is still otherwise", () => {
    expect(flight("confirmed")?.status).toEqual({ label: "On time", tone: "good", motion: "ping" });
    expect(flight("takeoff")?.status.motion).toBe("pulse");
    expect(flight("not_departed")?.status).toEqual({ label: "Awaiting departure", tone: "late", motion: null });
  });
});
