import { describe, expect, it } from "vitest";

import { shownToggles } from "../toggles";
import type { Toggle } from "../types";

const GATE = "input_boolean.gate";

function toggle(entityId: string, visibleWhen: string | null = null): Toggle {
  return {
    entity_id: entityId,
    label: entityId,
    icon: "mdi:light",
    active_color: null,
    inactive_color: "grey",
    visible_when: visibleWhen,
    hold_seconds: null,
  };
}

describe("shownToggles", () => {
  const always = toggle("switch.always");
  const gated = toggle("switch.gated", GATE);

  it("keeps a chip with no visible_when", () => {
    expect(shownToggles([always], () => false)).toEqual([always]);
  });

  it("keeps a gated chip while its gate is on", () => {
    expect(shownToggles([always, gated], (entityId) => entityId === GATE)).toEqual([always, gated]);
  });

  it("drops a gated chip while its gate is off", () => {
    expect(shownToggles([always, gated], () => false)).toEqual([always]);
  });

  it("shows nothing when every chip is gated off", () => {
    expect(shownToggles([gated], () => false)).toEqual([]);
  });
});
