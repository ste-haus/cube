import type { Toggle } from "./types";

/** The chips that are showing: those with no `visible_when`, and those whose `visible_when` is on. */
export function shownToggles(toggles: Toggle[], isOn: (entityId: string) => boolean): Toggle[] {
  return toggles.filter((item) => !item.visible_when || isOn(item.visible_when));
}
