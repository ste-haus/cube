<script lang="ts">
  import { faceVisibility } from "../lib/cube.svelte";
  import type { Flight } from "../lib/flight";
  import { PULSE_MS } from "../lib/travel";
  import type { Labels } from "../lib/types";

  /*
   * A guest's flight out: how it is doing, then what it is, in the same rows as the network it
   * stands in for.
   *
   * The dot beside its status pings while the flight is on time and being watched, and pulses while
   * it is taking off. Both stop while the face is turned away.
   */

  let { flight, labels, cancelledColour }: { flight: Flight; labels: Labels; cancelledColour: string } = $props();

  const visibility = faceVisibility();
</script>

<section class="flight" style:--flight-pulse="{PULSE_MS}ms" style:--flight-cancelled={cancelledColour}>
  <h2 class="panel-title">{labels.travel}</h2>

  <dl class="guest-details">
    <dt>{labels.flight_status}</dt>
    <dd>
      <span
        class="flight__dot flight__dot--{flight.status.tone}"
        class:flight__dot--ping={visibility.showing && flight.status.motion === "ping"}
        class:flight__dot--pulse={visibility.showing && flight.status.motion === "pulse"}
      ></span>{flight.status.label}
    </dd>
    {#each flight.rows as row (row.label)}
      <dt>{row.label}</dt>
      <dd>{row.value}</dd>
    {/each}
  </dl>
</section>

<style>
  .flight {
    display: flex;
    flex-direction: column;
    align-items: center;
  }

  .flight .panel-title {
    align-self: stretch;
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
