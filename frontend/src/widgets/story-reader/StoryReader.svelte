<script lang="ts">
  import { onMount } from "svelte";
  import type { StoryRef, StoryVersion } from "../../entities/dialog";
  import StoryText from "./StoryText.svelte";
  import { estimateReadingMinutes } from "./reading-time";
  import "./story-reader.css";

  let {
    story,
    minutes,
    pinnedVersionId,
    load,
    onpin,
    onunpin,
    onclose,
  }: {
    story: StoryRef;
    minutes: number | undefined;
    pinnedVersionId?: string | null;
    load: (story: StoryRef) => Promise<StoryVersion>;
    onpin: (story: StoryRef) => Promise<void>;
    onunpin: (storyId: string) => Promise<void>;
    onclose: () => void;
  } = $props();

  let dialog: HTMLDialogElement;
  const media = window.matchMedia?.("(min-width: 1100px)");
  let wide = $state(media?.matches ?? false);
  let retryCount = $state(0);
  let loaded = $state<{ versionId: string; version?: StoryVersion; error?: boolean }>();
  let loadedPinnedId = $state<string | null | undefined>(undefined);
  let pinBusy = $state(false);
  let pinError = $state<string | null>(null);

  let version = $derived(loaded?.versionId === story.versionId ? loaded.version : undefined);
  let failed = $derived(loaded?.versionId === story.versionId && loaded.error === true);
  let effectiveMinutes = $derived(minutes ?? (version ? estimateReadingMinutes(version.text) : undefined));
  let currentPinnedId = $derived(pinnedVersionId !== undefined ? pinnedVersionId : loadedPinnedId);
  let isCurrentPinned = $derived(currentPinnedId === story.versionId);

  onMount(() => {
    const sync = () => { wide = media?.matches ?? false; };
    media?.addEventListener("change", sync);
    return () => media?.removeEventListener("change", sync);
  });

  $effect(() => {
    if (wide) dialog.show();
    else dialog.showModal();
    return () => { if (dialog.open) dialog.close(); };
  });

  $effect(() => {
    const versionId = story.versionId;
    void retryCount;
    let current = true;
    loaded = { versionId };
    pinError = null;
    void load(story).then(
      result => {
        if (!current) return;
        loaded = { versionId, version: result };
        loadedPinnedId = result.pinnedVersionId;
      },
      () => {
        if (!current) return;
        loaded = { versionId, error: true };
      },
    );
    return () => { current = false; };
  });

  async function togglePin() {
    if (pinBusy || currentPinnedId === undefined) return;
    pinBusy = true;
    pinError = null;
    try {
      if (isCurrentPinned) {
        await onunpin(story.storyId);
        loadedPinnedId = null;
      } else {
        await onpin(story);
        loadedPinnedId = story.versionId;
      }
    } catch {
      pinError = "Не удалось обновить полку.";
    } finally {
      pinBusy = false;
    }
  }

  function escape(event: KeyboardEvent) {
    if (wide && dialog.contains(document.activeElement) && event.key === "Escape" && !event.defaultPrevented) {
      onclose();
    }
  }
</script>

<svelte:window onkeydown={escape} />
<dialog class="sai-story-reader" id="saiStoryReader" bind:this={dialog} aria-labelledby="saiStoryTitle"
  oncancel={event => { event.preventDefault(); onclose(); }}>
  <div class="sai-story-reader-bar">
    <button type="button" class="sai-story-pin" class:is-active={isCurrentPinned}
      aria-label={isCurrentPinned ? "Убрать с полки" : "На полку"}
      aria-pressed={isCurrentPinned} aria-disabled={pinBusy} disabled={currentPinnedId === undefined} onclick={togglePin}>
      <svg viewBox="0 0 24 24" fill={isCurrentPinned ? "currentColor" : "none"} aria-hidden="true">
        <path d="M6 4h12a1 1 0 0 1 1 1v15l-7-4-7 4V5a1 1 0 0 1 1-1z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
      </svg>
      <span class="sai-story-pin-label">{isCurrentPinned ? "На полке" : "На полку"}</span>
    </button>
    <button type="button" class="sai-story-close" aria-label="Закрыть сказку" onclick={onclose}></button>
  </div>
  {#if pinError}<p class="sai-story-pin-error" role="alert">{pinError}</p>{/if}
  <div class="sai-story-scroll">
    <article class="sai-story-paper">
      <header class="sai-story-cover">
        <h2 id="saiStoryTitle">{version?.title ?? story.title}</h2>
        {#if effectiveMinutes !== undefined}
          <p class="sai-story-cover-details">{effectiveMinutes} мин чтения</p>
        {/if}
      </header>
      <div class="sai-story-content">
        {#if version}
          <StoryText {version} />
        {:else if failed}
          <p role="alert">Не удалось открыть сказку.</p>
          <button class="sai-story-retry" type="button" onclick={() => retryCount++}>Попробовать снова</button>
        {:else}
          <p role="status">Открываем сказку…</p>
        {/if}
      </div>
    </article>
  </div>
</dialog>
