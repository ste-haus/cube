import { describe, expect, it } from "vitest";

import { flightOf } from "../flight";
import type { Labels } from "../types";

const LABELS = {
  flight_number: "Flight",
  flight_route: "Route",
  flight_departs: "Departs",
  flight_gate: "Gate",
  flight_lands: "Lands",
  flight_claim: "Claim",
  flight_scheduled: "Scheduled",
  flight_on_time: "On time",
  flight_delayed: "Delayed {minutes} min",
  flight_taking_off: "Taking off",
  flight_awaiting_departure: "Awaiting departure",
  flight_in_the_air: "In the air",
  flight_landing: "Landing",
  flight_landed: "Landed",
  flight_departed: "Departed",
  flight_cancelled: "Cancelled",
} as Labels;

/* No zone, so they read as local time wherever the tests run. */
const PICKUP = {
  flight: "AS3433",
  airline: "Alaska Airlines",
  mode: "arrival",
  calendar_start: "2026-12-22T17:40:00",
  departure_iata: "SEA",
  departure_gate: "C9",
  departure_scheduled: "2026-12-22T17:45:00",
  arrival_iata: "BLI",
  arrival_scheduled: "2026-12-22T18:32:00",
  arrival_baggage: "4",
};

function flight(stage: string, attributes: Record<string, unknown> = PICKUP, tracked = true) {
  return flightOf(tracked, stage, (name) => attributes[name] ?? null, LABELS);
}

function rows(stage: string, attributes?: Record<string, unknown>) {
  return Object.fromEntries((flight(stage, attributes)?.rows ?? []).map((row) => [row.label, row.value]));
}

describe("flightOf", () => {
  it("shows nothing with no flight tracked", () => {
    expect(flight("confirmed", PICKUP, false)).toBeNull();
    expect(flight("confirmed", {})).toBeNull();
  });

  it("keeps a flight the database rejected from a guest", () => {
    expect(flight("unmatched")).toBeNull();
  });

  it("gives a pickup its claim and not its gate", () => {
    expect(rows("confirmed")).toEqual({
      Flight: "Alaska Airlines AS3433",
      Route: "SEA → BLI",
      Departs: "17:45",
      Lands: "18:32",
      Claim: "4",
    });
  });

  it("gives a departure its gate until it has left", () => {
    const leaving = { ...PICKUP, mode: "departure" };

    expect(rows("confirmed", leaving)).toMatchObject({ Gate: "C9" });
    expect(rows("confirmed", leaving)).not.toHaveProperty("Claim");
    expect(rows("departed", leaving)).not.toHaveProperty("Gate");
  });

  it("goes by the calendar before the first match", () => {
    const upcoming = { flight: "AS3433", calendar_start: PICKUP.calendar_start };

    expect(rows("upcoming", upcoming)).toEqual({ Flight: "AS3433", Departs: "17:40" });
    expect(flight("upcoming", upcoming)?.status).toEqual({ label: "Scheduled", tone: "waiting", motion: null });
  });

  it("takes the latest time known, or the scheduled one plus its delay", () => {
    const estimated = { ...PICKUP, departure_delay: 25, departure_estimated: "2026-12-22T18:12:00" };

    expect(rows("delayed", estimated).Departs).toBe("18:12");
    expect(rows("delayed", { ...PICKUP, departure_delay: 25 }).Departs).toBe("18:10");
    expect(rows("tracking", { ...estimated, departure_actual: "2026-12-22T18:14:00" }).Departs).toBe("18:14");
  });

  it("says how late a delayed flight is, from whichever end is late", () => {
    expect(flight("delayed", { ...PICKUP, departure_delay: 25 })?.status?.label).toBe("Delayed 25 min");
    expect(flight("delayed", { ...PICKUP, arrival_delay: 10 })?.status?.label).toBe("Delayed 10 min");
  });

  it("keeps only what a cancelled flight was", () => {
    expect(rows("cancelled")).toEqual({ Flight: "Alaska Airlines AS3433", Route: "SEA → BLI" });
  });

  it("pings while on time, pulses at either end, and is still otherwise", () => {
    expect(flight("confirmed")?.status).toEqual({ label: "On time", tone: "good", motion: "ping" });
    expect(flight("takeoff")?.status?.motion).toBe("pulse");
    expect(flight("landing")?.status?.motion).toBe("pulse");
    expect(flight("tracking")?.status?.motion).toBeNull();
  });

  it("says a flight whose position is lost is in the air", () => {
    expect(flight("position_lost")?.status).toEqual(flight("tracking")?.status);
  });

  it("shows the details without a status for a stage it does not know", () => {
    expect(flight("diverted")?.status).toBeNull();
    expect(rows("diverted")).toHaveProperty("Flight");
  });
});
