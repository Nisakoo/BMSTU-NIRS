<script lang="ts">
  import { onMount } from "svelte";
  import type { StoryRef, StoryVersion } from "../../../entities/dialog";
  import StoryText from "./StoryText.svelte";
  import "./story-reader.css";

  let { story, minutes, load, onclose }: {
    story: StoryRef;
    minutes: number | undefined;
    load: (story: StoryRef) => Promise<StoryVersion>;
    onclose: () => void;
  } = $props();
  let dialog: HTMLDialogElement;
  const media = window.matchMedia?.("(min-width: 1100px)");
  let wide = $state(media?.matches ?? false);
  let pending = $state(true);
  let version = $state<StoryVersion>();
  let details = $derived([
    minutes === undefined ? "" : `${minutes} мин чтения`,
    story.number > 1 ? `Версия ${story.number}` : "",
  ].filter(Boolean).join(" · "));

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
    if (!pending) return;
    let current = true;
    void load(story).then(
      result => { if (current) { version = result; pending = false; } },
      () => { if (current) pending = false; },
    );
    return () => { current = false; };
  });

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
    <div class="sai-story-reader-brand">
      <span class="sai-story-icon" aria-hidden="true"><span></span></span>
      <span>Читалка</span>
    </div>
    <button type="button" class="sai-story-close" aria-label="Закрыть сказку" onclick={onclose}></button>
  </div>
  <div class="sai-story-scroll">
    <article class="sai-story-paper">
      <header class="sai-story-cover">
        <h2 id="saiStoryTitle">{version?.title ?? story.title}</h2>
        {#if details}<p class="sai-story-cover-details">{details}</p>{/if}
      </header>
      <div class="sai-story-content">
        {#if version}
          <StoryText {version} />
        {:else if !pending}
          <p role="alert">Не удалось открыть сказку.</p>
          <button class="sai-story-retry" type="button" onclick={() => pending = true}>Попробовать снова</button>
        {:else}
          <p role="status">Открываем сказку…</p>
        {/if}
      </div>
    </article>
  </div>
</dialog>
