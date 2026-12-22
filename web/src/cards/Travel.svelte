<script lang="ts">
  import { faceVisibility } from "../lib/cube.svelte";
  import { flightOf, STAGE_ATTRIBUTE, type Flight } from "../lib/flight";
  import { ha } from "../lib/state.svelte";
  import { PULSE_MS } from "../lib/travel";
  import type { GuestTravel, Labels } from "../lib/types";
  import { wipeIn, wipeOut } from "../lib/wipe";

  /*
   * The flight being tracked, while one is: how it is doing, then what it is, in the same rows as
   * the network under it.
   *
   * The dot beside its status pings while the flight is on time and being watched, and pulses while
   * it is taking off or landing. Both stop while the face is turned away.
   */

  let { travel, labels, cancelledColour }: { travel: GuestTravel; labels: Labels; cancelledColour: string } = $props();

  const visibility = faceVisibility();

  const flight = $derived(
    flightOf(
      ha.isOn(travel.visible_when),
      ha.attribute(travel.visible_when, STAGE_ATTRIBUTE),
      (name) => ha.attribute(travel.entity_id, name),
      labels,
    ),
  );

  /* What was last shown, kept while the section wipes away so it leaves with its words on it. */
  let last = $state<Flight | null>(null);

  $effect(() => {
    if (flight) {
      last = flight;
    }
  });

  const shown = $derived(flight ?? last);
</script>

{#if flight && shown}
  <section class="flight" in:wipeIn out:wipeOut style:--flight-pulse="{PULSE_MS}ms" style:--flight-cancelled={cancelledColour}>
    <h2 class="panel-title">{labels.travel}</h2>

    <dl class="guest-details">
      {#if shown.status}
        <dt>{labels.flight_status}</dt>
        <dd>
          <span
            class="flight__dot flight__dot--{shown.status.tone}"
            class:flight__dot--ping={visibility.showing && shown.status.motion === "ping"}
            class:flight__dot--pulse={visibility.showing && shown.status.motion === "pulse"}
          ></span>{shown.status.label}
        </dd>
      {/if}
      {#each shown.rows as row (row.label)}
        <dt>{row.label}</dt>
        <dd>{row.value}</dd>
      {/each}
    </dl>
  </section>
{/if}

<style>
  /* The column's gap is taken into the section's own padding, so the room it opens and closes is
   * all the room it takes and nothing jumps at either end. */
  .flight {
    flex: 0 0 auto;
    display: flex;
    flex-direction: column;
    align-items: center;
    margin-bottom: calc(var(--panel-gap) * -1);
    padding-bottom: var(--panel-gap);
  }

  .flight .panel-title {
    align-self: stretch;
  }

  .flight .guest-details {
    margin-bottom: 0;
  }

  .flight__dot {
    --flight-tone: var(--flight-good);

    position: relative;
    display: inline-block;
    width: var(--flight-dot-size);
    height: var(--flight-dot-size);
    margin-right: 0.45em;
    border-radius: 50%;
    background: var(--flight-tone);
    vertical-align: 0.08em;
    transition: background-color var(--colour-fade) ease;
  }

  .flight__dot--waiting {
    box-sizing: border-box;
    border: var(--flight-ring-width) solid var(--color-muted);
    background: transparent;
  }

  .flight__dot--late {
    --flight-tone: var(--color-primary);
  }

  .flight__dot--cancelled {
    --flight-tone: var(--flight-cancelled);
  }

  /* Out of the layout, so the ring never moves the words beside it. */
  .flight__dot--ping::after {
    content: "";
    position: absolute;
    inset: 0;
    border: var(--flight-ring-width) solid var(--flight-tone);
    border-radius: 50%;
    opacity: 0;
    animation: flight-ping var(--flight-ping) ease-out infinite;
  }

  .flight__dot--pulse {
    box-shadow: 0 0 var(--travel-pulse-glow) var(--flight-tone);
    animation: flight-pulse var(--flight-pulse) ease-in-out infinite;
  }

  /* The ring is out and gone in the first part of each ping, and the rest is quiet. */
  @keyframes flight-ping {
    0% {
      opacity: var(--flight-ping-opacity);
      transform: scale(1);
    }

    38%,
    100% {
      opacity: 0;
      transform: scale(var(--flight-ping-reach));
    }
  }

  @keyframes flight-pulse {
    50% {
      opacity: var(--travel-pulse-opacity);
    }
  }
</style>
