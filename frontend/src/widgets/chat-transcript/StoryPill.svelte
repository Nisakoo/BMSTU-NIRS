<script lang="ts">
  import { onMount } from "svelte";
  import type { StoryRef } from "../../entities/dialog";

  let { story, minutes, expanded, onopen, onvisible }: {
    story: StoryRef;
    minutes: number | undefined;
    expanded: boolean;
    onopen: (story: StoryRef, trigger: HTMLButtonElement) => void;
    onvisible: (story: StoryRef) => void;
  } = $props();
  let button: HTMLButtonElement;
  let details = $derived([
    minutes === undefined ? "" : `${minutes} мин чтения`,
    story.number > 1 ? `Версия ${story.number}` : "",
  ].filter(Boolean).join(" · "));

  onMount(() => {
    if (minutes !== undefined) return;
    if (typeof IntersectionObserver !== "function") {
      onvisible(story);
      return;
    }
    const observer = new IntersectionObserver(entries => {
      if (!entries.some(entry => entry.isIntersecting)) return;
      observer.disconnect();
      onvisible(story);
    });
    observer.observe(button);
    return () => observer.disconnect();
  });
</script>

<button class="sai-story-pill" type="button" aria-haspopup="dialog"
  aria-expanded={expanded} aria-controls={expanded ? "saiStoryReader" : undefined}
  bind:this={button} onclick={event => onopen(story, event.currentTarget)}>
  <span class="sai-story-icon" aria-hidden="true"><span></span></span>
  <span class="sai-story-pill-label">
    <strong>{story.title}</strong>
    {#if details}<span>{details}</span>{/if}
  </span>
  <span class="sai-story-arrow" aria-hidden="true"></span>
</button>
