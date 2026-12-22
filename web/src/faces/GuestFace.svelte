<script lang="ts">
  import AlarmClock from "../cards/AlarmClock.svelte";
  import Clock from "../cards/Clock.svelte";
  import Forecast from "../cards/Forecast.svelte";
  import Indicators from "../cards/Indicators.svelte";
  import LightDial from "../cards/LightDial.svelte";
  import Sliders from "../cards/Sliders.svelte";
  import TemperatureRange from "../cards/TemperatureRange.svelte";
  import Toggles from "../cards/Toggles.svelte";
  import Transcript from "../cards/Transcript.svelte";
  import Travel from "../cards/Travel.svelte";
  import Visualizer from "../cards/Visualizer.svelte";
  import Weather from "../cards/Weather.svelte";
  import WeatherExtremes from "../cards/WeatherExtremes.svelte";
  import WeatherSummary from "../cards/WeatherSummary.svelte";
  import Wifi from "../cards/Wifi.svelte";
  import { faceVisibility } from "../lib/cube.svelte";
  import { flightOf, STAGE_ATTRIBUTE, type Flight } from "../lib/flight";
  import { forecast } from "../lib/forecast.svelte";
  import { DEFAULT_CRITICAL_COLOUR } from "../lib/incidents";
  import { ha } from "../lib/state.svelte";
  import type { DashboardConfig, GuestFaceOptions } from "../lib/types";
  import { strikeOut, VIEW_WIPE_MS, writeIn } from "../lib/wipe";

  /*
   * A guest room's front: what a guest needs and nothing of the household's.
   *
   * It is laid out on the dashboard's grid, so the header, the clock, and the weather are where
   * they are on the dashboard. The left is the clock, how to join the network, and the alarm; the
   * middle is the room, its light large and its bars and chips under it; the right is the weather
   * and its forecast in words, today's range, and the forecast. A guest face shows no notices,
   * agenda, or floorplan: those are the household's.
   *
   * A guest's flight out takes the network's place until it has left. The network stays where it is,
   * unseen, so it keeps its room and the alarm under it does not move.
   *
   * The announcement and its overlay are here as on the dashboard, since this is the face a guest
   * is looking at when the house speaks.
   */

  let { config, options }: { config: DashboardConfig; options: GuestFaceOptions } = $props();

  const visibility = faceVisibility();

  const flight = $derived.by(() => {
    const travel = options.travel;
    if (!travel) {
      return null;
    }

    return flightOf(
      ha.isOn(travel.visible_when),
      ha.attribute(travel.visible_when, STAGE_ATTRIBUTE),
      (name) => ha.attribute(travel.entity_id, name),
      config.labels,
    );
  });

  /* The flight last shown, kept so it wipes away with its words on it. */
  let last = $state<Flight | null>(null);

  $effect(() => {
    if (flight) {
      last = flight;
    }
  });

  const shown = $derived(flight ?? last);

  /* The forecast is fetched per panel, so only while this face is being looked at. */
  $effect(() => {
    if (!visibility.showing || !config.weather) {
      return;
    }

    forecast.start();

    return () => forecast.stop();
  });
</script>

<div class="dashboard guest-face">
  <header class="dashboard__header">
    <Indicators indicators={config.indicators} statusIndicators={config.status_indicators} />
  </header>

  <div class="dashboard__left">
    <Clock clock={config.clock} />
    {#if options.wifi || options.travel}
      <div class="guest-face__swap" style:--view-wipe="{VIEW_WIPE_MS}ms">
        {#if options.wifi}
          <div
            class="guest-face__network"
            class:guest-face__network--away={flight !== null}
            class:guest-face__network--back={flight === null && last !== null}
            aria-hidden={flight !== null}
          >
            <Wifi wifi={options.wifi} labels={config.labels} />
          </div>
        {/if}
        {#if flight && shown}
          <div in:writeIn out:strikeOut>
            <Travel
              flight={shown}
              labels={config.labels}
              cancelledColour={config.mcw?.warning_color ?? DEFAULT_CRITICAL_COLOUR}
            />
          </div>
        {/if}
      </div>
    {/if}
    {#if options.alarm}
      <AlarmClock alarm={options.alarm} labels={config.labels} />
    {/if}
  </div>

  <div class="dashboard__center guest-face__center">
    {#if options.light}
      <LightDial light={options.light} defaultXy={config.light.default_xy} labels={config.labels} />
    {/if}
    {#if options.sliders?.length}
      <Sliders sliders={options.sliders} />
    {/if}
    {#if options.toggles?.length}
      <Toggles toggles={options.toggles} />
    {/if}
  </div>

  <div class="dashboard__right guest-face__right">
    {#if config.weather}
      <div class="dashboard__conditions">
        <Weather weather={config.weather} />
        <WeatherExtremes weather={config.weather} />
      </div>
      <WeatherSummary weather={config.weather} />
      <div class="guest-face__range">
        <TemperatureRange weather={config.weather} days={forecast.days} />
      </div>
      <Forecast weather={config.weather} labels={config.labels} days={forecast.days} hours={forecast.hours} />
    {/if}
  </div>

  {#if config.transcript}
    <Transcript transcript={config.transcript} mediaPlayer={config.profile.media_player} />
  {/if}
</div>

{#if config.visualizer && visibility.showing}
  <Visualizer visualizer={config.visualizer} mediaPlayer={config.profile.media_player} />
{/if}
