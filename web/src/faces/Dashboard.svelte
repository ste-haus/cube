<script lang="ts">
  import Agenda from "../cards/Agenda.svelte";
  import Camera from "../cards/Camera.svelte";
  import Clock from "../cards/Clock.svelte";
  import Floorplan from "../cards/Floorplan.svelte";
  import Gauges from "../cards/Gauges.svelte";
  import Indicators from "../cards/Indicators.svelte";
  import Notices from "../cards/Notices.svelte";
  import Toggles from "../cards/Toggles.svelte";
  import Thermostat from "../cards/Thermostat.svelte";
  import Transcript from "../cards/Transcript.svelte";
  import Visualizer from "../cards/Visualizer.svelte";
  import Weather from "../cards/Weather.svelte";
  import WeatherExtremes from "../cards/WeatherExtremes.svelte";
  import WeatherSummary from "../cards/WeatherSummary.svelte";
  import { agenda } from "../lib/agenda.svelte";
  import { faceVisibility } from "../lib/cube.svelte";
  import { ha } from "../lib/state.svelte";
  import { shownToggles } from "../lib/toggles";
  import { shownMap } from "../lib/travel";
  import type { DashboardConfig } from "../lib/types";

  let { config }: { config: DashboardConfig } = $props();

  const visibility = faceVisibility();
  const toggles = $derived(shownToggles(config.toggles, (entityId) => ha.isOn(entityId)));
  const camera = $derived(config.camera ? shownMap(config.camera, (entityId) => ha.isOn(entityId)) : null);

  /* Calendars are fetched per panel, so a face turned away should not be asking for them. The
   * poll loads once on the way back, which is sooner than the interval would have come round
   * anyway. */
  $effect(() => {
    if (!visibility.showing) {
      return;
    }

    agenda.start();

    return () => agenda.stop();
  });
</script>

<div class="dashboard">
  <header class="dashboard__header">
    <Indicators indicators={config.indicators} statusIndicators={config.status_indicators} />
  </header>

  <div class="dashboard__left" class:dashboard__left--over-map={toggles.length > 0}>
    <Clock clock={config.clock} />
    <Notices notices={config.notices} title={config.labels.notices} calendars={config.agenda.calendars} {config} />
    <Agenda
      agenda={config.agenda}
      title={config.labels.agenda}
      countEntities={config.item_count_entities}
    />
  </div>

  <div class="dashboard__center">
    <Floorplan floorplans={config.floorplans} initial={config.profile.floorplan} defaultXy={config.light.default_xy} labels={config.labels} />
  </div>

  <div class="dashboard__right">
    {#if config.weather}
      <div class="dashboard__conditions">
        <Weather weather={config.weather} />
        <WeatherExtremes weather={config.weather} />
      </div>
      <WeatherSummary weather={config.weather} />
    {/if}
    {#if camera}
      {#key camera.entity_id}
        <Camera {camera} />
      {/key}
    {/if}
    <Gauges row={config.fuel} />
  </div>

  <!-- Out of the column and onto the line the face map sits on, beside the dots. -->
  {#if toggles.length}
    <div class="dashboard__toggles">
      <Toggles {toggles} />
    </div>
  {/if}

  {#if config.thermostat}
    <Thermostat thermostat={config.thermostat} />
  {/if}

  {#if config.transcript}
    <Transcript transcript={config.transcript} mediaPlayer={config.profile.media_player} />
  {/if}
</div>

<!-- The overlay is a picture of a sound, and there is nobody in front of it to see one while
     the cube is turned elsewhere. Gating it here keeps a hidden face from pulling the
     announcement audio down and animating it to a screen that is not being painted. -->
{#if config.visualizer && visibility.showing}
  <Visualizer visualizer={config.visualizer} mediaPlayer={config.profile.media_player} />
{/if}
