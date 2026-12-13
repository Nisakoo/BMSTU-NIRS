<script lang="ts">
  import { BookMotif, bookHash } from "../../shared/ui/book";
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
  let tone = $derived(bookHash(story.storyId) % 5);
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
  <span class="sai-library-cover" data-tone={tone}><BookMotif {tone} /></span>
  <span class="sai-story-pill-label">
    <strong title={story.title}>{story.title}</strong>
    {#if details}<span>{details}</span>{/if}
  </span>
  <span class="sai-story-action">Читать <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m9 6 6 6-6 6" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" /></svg></span>
</button>
