<script lang="ts">
  import { onDestroy, untrack } from "svelte";
  import { audioUrl, type StoryVersion } from "../../entities/dialog";
  import { createVoiceover, type VoiceRequests } from "./model";
  import VoicePicker from "./VoicePicker.svelte";
  import "./voiceover.css";

  let { story, api }: { story: StoryVersion; api: VoiceRequests } = $props();
  const model = untrack(() => createVoiceover(story, api));
  onDestroy(model.dispose);

  let voice = $derived($model.voice);
  let blob = $derived($model.generated[voice]);
  let has = $derived(story.audioVoices?.includes(voice) || !!blob);
  let audio: HTMLAudioElement;
  let time = $state(0);
  let duration = $state(0);
  let playing = $state(false);
  let playbackError = $state(false);
  let progress = $derived(duration > 0 ? Math.min(100, 100 * time / duration) : 0);

  function readDuration() {
    if (Number.isFinite(audio.duration)) duration = audio.duration;
  }

  async function togglePlayback() {
    if (!audio.paused) return audio.pause();
    playbackError = false;
    const player = audio;
    const source = player.src;
    try {
      if (player.error) player.load();
      await player.play();
    } catch (error) {
      if (player.src === source && !(error instanceof DOMException && error.name === "AbortError")) {
        playbackError = true;
      }
    }
  }

  $effect(() => {
    const url = blob && URL.createObjectURL?.(blob);
    const player = audio;
    playbackError = false;
    if (has) player.src = url || audioUrl(story, voice);
    return () => {
      player.pause();
      player.removeAttribute("src");
      player.load();
      playing = false;
      time = duration = 0;
      if (url) URL.revokeObjectURL(url);
    };
  });

  function generate() {
    return model.generate(voice);
  }

  function download() {
    const selected = voice;
    return model.download(selected, data => {
      const url = URL.createObjectURL?.(data);
      if (!url) return false;
      const link = document.createElement("a");
      link.href = url;
      link.download = `smeshariki-${story.versionId}-${selected}.mp3`;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
      return true;
    });
  }

  function format(seconds: number) {
    const whole = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
  }
</script>

<div class="sai-voice-line" class:has-audio={has} role="group" aria-label="Озвучка сказки">
  <span class="sai-voice-state" role="status">{$model.notice || (playbackError ? "Не удалось воспроизвести. Попробуйте ещё раз." : "")}</span>
  <div class="sai-voice-controls">
    <div class="sai-player" hidden={!has}>
      <audio bind:this={audio} preload="metadata" hidden onplay={() => playing = true} onpause={() => playing = false}
        onloadedmetadata={readDuration} ondurationchange={readDuration} ontimeupdate={() => time = audio.currentTime}
        onended={() => { playing = false; audio.currentTime = time = 0; }}></audio>
      <button type="button" class="sai-player-toggle" aria-label={playing ? "Поставить на паузу" : "Слушать озвучку"}
        onclick={togglePlayback}>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          {#if playing}
            <rect x="5" y="4" width="5" height="16" rx="1.5"/><rect x="14" y="4" width="5" height="16" rx="1.5"/>
          {:else}
            <path d="M7 5.3c0-1.3 1.4-2 2.5-1.3l10 6.7a1.55 1.55 0 0 1 0 2.6l-10 6.7c-1.1.7-2.5 0-2.5-1.3z"/>
          {/if}
        </svg>
      </button>
      <span class="sai-player-time">{format(time)}</span>
      <input type="range" class="sai-player-progress" min="0" max="100" step="0.1" aria-label="Позиция озвучки"
        aria-valuetext={`${format(time)} из ${format(duration)}`} disabled={!duration}
        style:--played={`${progress}%`} value={progress}
        oninput={event => { if (duration > 0) time = audio.currentTime = event.currentTarget.valueAsNumber * duration / 100; }} />
      <span class="sai-player-time">{duration > 0 ? format(duration) : "–:––"}</span>
    </div>
    <VoicePicker {voice} choose={model.select} />
    <button class="sai-voice-button" class:is-download={has} type="button"
      disabled={has ? $model.downloading : $model.generating} onclick={has ? download : generate}
      title={has ? "Скачать MP3" : undefined} aria-label={has ? "Скачать MP3" : undefined}>
      {#if has}
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 3.5v11m-4.5-4 4.5 4.5 4.5-4.5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>
        </svg>
      {:else if $model.generating}
        <svg class="sai-voice-busy" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a9 9 0 1 1-9-9"/></svg>
      {:else}
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M3.5 9h3l5-4.4v14.8l-5-4.4h-3zM15 9a4 4 0 0 1 0 6m3-9a8 8 0 0 1 0 12"/>
        </svg>
      {/if}
      <span>{has ? "Скачать" : "Озвучить"}</span>
    </button>
    <button class="sai-voice-refresh" type="button" title="Озвучить заново" aria-label="Озвучить заново"
      hidden={!has} disabled={$model.generating} onclick={generate}>
      <svg class:sai-voice-busy={$model.generating} viewBox="0 0 24 24" aria-hidden="true">
        <path d="M20 5v5h-5m-11 9v-5h5M19.5 10a7.8 7.8 0 0 0-13-3.5L5 8m-1 6a7.8 7.8 0 0 0 13 3.5l1.5-1.5"/>
      </svg>
    </button>
  </div>
</div>
