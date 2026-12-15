<script module lang="ts">
  const DEFAULT_SIZE = 20;
  const MIN_SIZE = 16;
  const MAX_SIZE = 30;
  let lastSize = DEFAULT_SIZE;
</script>

<script lang="ts">
  import { onMount, tick } from "svelte";
  import type { StoryRef, StoryVersion } from "../../entities/dialog";
  import { Voiceover, type VoiceRequests } from "../../features/voiceover";
  import StoryText from "./StoryText.svelte";
  import { estimateReadingMinutes } from "./reading-time";
  import "./story-reader.css";

  let {
    story,
    audio,
    minutes,
    pinnedVersionId,
    load,
    onpin,
    onunpin,
    onclose,
  }: {
    story: StoryRef;
    audio: VoiceRequests;
    minutes: number | undefined;
    pinnedVersionId?: string | null;
    load: (story: StoryRef) => Promise<StoryVersion>;
    onpin: (story: StoryRef) => Promise<void>;
    onunpin: (storyId: string) => Promise<void>;
    onclose: () => void;
  } = $props();

  let dialog: HTMLDialogElement;
  let scroll: HTMLDivElement;
  let paper: HTMLElement;
  let textSize = $state(lastSize);
  let progress = $state(0);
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

  function updateProgress() {
    const distance = scroll.scrollHeight - scroll.clientHeight;
    progress = distance > 0 ? Math.min(1, Math.max(0, scroll.scrollTop / distance)) : 0;
  }

  onMount(() => {
    dialog.showModal();
    scroll.focus({ preventScroll: true });
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(updateProgress);
    observer?.observe(scroll);
    observer?.observe(paper);
    return () => {
      observer?.disconnect();
      if (dialog.open) dialog.close();
    };
  });

  // Keep the same text in view even inside a long paragraph that wraps differently.
  function visibleLine() {
    if (!scroll.scrollTop) return;
    const box = scroll.getBoundingClientRect();
    const x = box.left + box.width / 2;
    const y = box.top + Math.min(48, box.height / 3);
    const caret = document.caretPositionFromPoint?.(x, y);
    const range = caret ? document.createRange() : document.caretRangeFromPoint?.(x, y);
    if (!range) return;
    if (caret) range.setStart(caret.offsetNode, caret.offset);
    if (!paper.contains(range.startContainer)) return;
    return { range, top: range.getBoundingClientRect().top };
  }

  async function resizeText(size: number) {
    if (size < MIN_SIZE || size > MAX_SIZE || size === textSize) return;
    const line = visibleLine();
    lastSize = textSize = size;
    await tick();
    if (line && scroll) scroll.scrollTop += line.range.getBoundingClientRect().top - line.top;
  }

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
</script>

<dialog class="sai-story-reader" id="saiStoryReader" bind:this={dialog} aria-labelledby="saiStoryTitle"
  aria-modal="true"
  onkeydown={event => { if (event.key === "Escape") event.stopPropagation(); }}
  oncancel={event => { event.preventDefault(); onclose(); }}>
  <div class="sai-story-reader-bar">
    <button type="button" class="sai-story-pin" class:is-active={isCurrentPinned}
      aria-label={isCurrentPinned ? "Убрать с полки" : "На полку"}
      title={isCurrentPinned ? "Убрать с полки" : "На полку"}
      aria-pressed={isCurrentPinned} aria-disabled={pinBusy} disabled={currentPinnedId === undefined} onclick={togglePin}>
      <svg viewBox="0 0 24 24" fill={isCurrentPinned ? "currentColor" : "none"} aria-hidden="true">
        <path d="M6 4h12a1 1 0 0 1 1 1v15l-7-4-7 4V5a1 1 0 0 1 1-1z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
      </svg>
      <span class="sai-story-pin-label">{isCurrentPinned ? "На полке" : "На полку"}</span>
    </button>
    <div class="sai-story-type" role="group" aria-label="Размер шрифта">
      <button type="button" aria-label="Уменьшить шрифт" disabled={textSize === MIN_SIZE}
        onclick={() => resizeText(textSize - 2)}>А−</button>
      <button type="button" class="sai-story-size" title="Вернуть исходный размер" aria-label={`Размер шрифта ${textSize}. Сбросить до ${DEFAULT_SIZE}`}
        onclick={() => resizeText(DEFAULT_SIZE)}>{textSize}</button>
      <button type="button" aria-label="Увеличить шрифт" disabled={textSize === MAX_SIZE}
        onclick={() => resizeText(textSize + 2)}>А+</button>
      <span class="sai-sr-only" aria-live="polite">Размер шрифта {textSize}</span>
    </div>
    <button type="button" class="sai-story-close" aria-label="Закрыть сказку" onclick={onclose}></button>
    <span class="sai-story-progress" style:transform={`scaleX(${progress})`} aria-hidden="true"></span>
  </div>
  {#if pinError}<p class="sai-story-pin-error" role="alert">{pinError}</p>{/if}
  <!-- svelte-ignore a11y_no_noninteractive_tabindex (Keyboard users need to tab back to the scrollable text.) -->
  <div class="sai-story-scroll" bind:this={scroll} onscroll={updateProgress} role="region" aria-label="Текст сказки" tabindex="0">
    <article class="sai-story-paper" bind:this={paper} style:--story-size={`${textSize / 16}rem`}>
      <header class="sai-story-cover">
        <h2 id="saiStoryTitle">{version?.title ?? story.title}</h2>
        <p class="sai-story-cover-details">
          {#if effectiveMinutes !== undefined}
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
              <circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>
            </svg>
            {effectiveMinutes} мин чтения
          {/if}
        </p>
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
  {#if version}
    {#key version.versionId}
      <Voiceover story={version} api={audio} />
    {/key}
  {/if}
</dialog>
