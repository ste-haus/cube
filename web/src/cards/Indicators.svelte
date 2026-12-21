<script lang="ts">
  import Icon from "../lib/Icon.svelte";
  import { compassPoint, thresholdColor } from "../lib/format";
  import { daylightAt, sunMeter } from "../lib/sky";
  import { ha } from "../lib/state.svelte";
  import type { Indicator, StatusIndicator } from "../lib/types";

  const PERCENT = 100;
  const LATITUDE_ATTRIBUTE = "latitude";
  const LONGITUDE_ATTRIBUTE = "longitude";

  /* The meter moves a fraction of a percent a minute, so a minute's tick is smooth enough. */
  const TICK_MS = 60 * 1000;

  let {
    indicators,
    statusIndicators,
  }: { indicators: Indicator[]; statusIndicators: StatusIndicator[] } = $props();

  function colorFor(indicator: Indicator, value: string | null): string | null {
    if (!indicator.scale || value === null) {
      return null;
    }

    return thresholdColor(indicator.scale, Number(value));
  }

  /** An entity naming its own icon wins; the configured one is the fallback. */
  function iconFor(indicator: Indicator): string | null {
    if (!indicator.icon_attribute) {
      return indicator.icon;
    }

    return ha.attribute<string>(indicator.entity_id, indicator.icon_attribute) ?? indicator.icon;
  }

  function format(indicator: Indicator, value: string): string {
    if (indicator.precision === null) {
      return value;
    }

    const parsed = Number(value);

    return Number.isFinite(parsed) ? parsed.toFixed(indicator.precision) : value;
  }

  let now = $state(new Date());

  $effect(() => {
    if (!indicators.some((indicator) => indicator.daylight_meter)) {
      return;
    }

    const timer = window.setInterval(() => {
      now = new Date();
    }, TICK_MS);

    return () => window.clearInterval(timer);
  });

  /** How full the daylight meter is and whether it is the night's, or null without a meter or a sun. */
  function meterFor(indicator: Indicator): { fill: number; night: boolean } | null {
    const zone = indicator.daylight_meter;
    const latitude = ha.attribute<number>(zone, LATITUDE_ATTRIBUTE);
    const longitude = ha.attribute<number>(zone, LONGITUDE_ATTRIBUTE);

    if (!zone || latitude === null || longitude === null) {
      return null;
    }

    const daylight = daylightAt(now, latitude, longitude);

    return daylight ? { fill: sunMeter(daylight.progress), night: !daylight.up } : null;
  }

  function bearingFor(indicator: Indicator): string | null {
    const bearing = ha.reading(indicator.bearing);

    return bearing === null ? null : compassPoint(Number(bearing));
  }

  // A status indicator earns its place only while it is off its nominal state.
  const active = $derived(
    statusIndicators.filter((indicator) => {
      const state = ha.state(indicator.entity_id);

      return state !== null && state !== indicator.nominal_state;
    }),
  );
</script>

<div class="indicators">
  {#each active as indicator (indicator.entity_id)}
    {@const state = ha.state(indicator.entity_id)}
    {@const text = indicator.attribute ? ha.reading(indicator) : null}
    <span
      class="indicators__item"
      class:indicators__item--pulsing={state && indicator.pulsing_states.includes(state)}
      style:color={state ? indicator.state_colors[state] : null}
    >
      <Icon name={indicator.icon} />
      {#if text}<span class="indicators__value">{text}</span>{/if}
    </span>
  {/each}

  {#each indicators as indicator (indicator.entity_id + indicator.icon)}
    {@const value = ha.reading(indicator)}
    {#if value !== null}
      {@const bearing = bearingFor(indicator)}
      {@const icon = iconFor(indicator)}
      {@const meter = meterFor(indicator)}
      <span class="indicators__item" style:color={colorFor(indicator, value)}>
        <Icon name={icon} />
        <span class="indicators__value">
          {format(indicator, value)}{indicator.suffix}{#if bearing}&nbsp;{bearing}{/if}
        </span>
        {#if meter}
          <span class="indicators__meter">
            <span
              class="indicators__meter-fill"
              class:indicators__meter-fill--night={meter.night}
              style:width="{meter.fill * PERCENT}%"
            ></span>
          </span>
        {/if}
      </span>
    {/if}
  {/each}
</div>

<style>
  .indicators {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    /* One line, always. Wrapping a reading onto a second row reads as a fault, not a layout. */
    flex-wrap: nowrap;
    gap: 0.85em;
    height: 100%;
    color: var(--color-muted);
    font-size: var(--indicator-size);
    font-weight: var(--weight-light);
    white-space: nowrap;
  }

  .indicators__item {
    position: relative;
    line-height: 1;
    display: inline-flex;
    align-items: center;
    gap: 0.25em;
  }

  /* Laid over the foot of the line box, below the figures' baseline, so a meter never makes the
     row taller and the header's clipping never cuts it off. */
  .indicators__meter {
    position: absolute;
    bottom: var(--indicator-meter-inset);
    left: 0;
    right: 0;
    height: var(--indicator-meter-height);
    border-radius: var(--indicator-meter-height);
    background: var(--indicator-meter-track);
    overflow: hidden;
  }

  .indicators__meter-fill {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
    background: currentColor;
  }

  /* Night darkens the track from the right, so sunset hands over from the day's fill at the left
     and sunrise takes it back. */
  .indicators__meter-fill--night {
    left: auto;
    right: 0;
    background: var(--indicator-meter-night);
  }

  .indicators__item--pulsing {
    animation: pulse 3s linear infinite;
  }

  .indicators__value {
    font-variant-numeric: tabular-nums;
  }
</style>
