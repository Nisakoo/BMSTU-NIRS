<script lang="ts">
  import { tick } from "svelte";
  import type { StoryRef } from "../../../entities/dialog";
  import { BookMotif, bookHash } from "../../../shared/ui/book";
  import { formatStoryDate } from "../../../shared/lib/format-date";
  import yozhik from "../../../static/characters/yozhik-book.webp";
  import "./reading-room.css";
  import type { ChatState } from "../model/state";

  let { open, state: library, deletingId, openVersionId, onstory, ondelete, ongeneration, onreload }: {
    open: boolean;
    state: ChatState["library"];
    deletingId: string | null;
    openVersionId: string | undefined;
    onstory: (story: StoryRef, trigger: HTMLButtonElement) => void;
    ondelete: (storyId: string) => Promise<boolean>;
    ongeneration: () => void;
    onreload: () => void;
  } = $props();

  const normalize = (text: string) => text.toLowerCase().replaceAll("ё", "е").trim();
  let search = $state("");
  let searchField = $state<HTMLInputElement>();
  let query = $derived(normalize(search));
  let matches = $derived(query
    ? library.stories.filter(item => normalize(item.latest.title).includes(query))
    : library.stories);

  let confirming = $state<string | null>(null);
  let grid = $state<HTMLUListElement>();
  let cancelButton = $state<HTMLButtonElement>();

  async function ask(storyId: string) {
    confirming = storyId;
    await tick();
    cancelButton?.focus();
  }

  async function cancel() {
    const id = confirming;
    confirming = null;
    await tick();
    Array.from(grid?.querySelectorAll<HTMLButtonElement>(".sai-story-delete") ?? [])
      .find(el => el.dataset.id === id)?.focus();
  }

  function handleKeys(event: KeyboardEvent) {
    if (open && event.key === "Escape" && !event.defaultPrevented && confirming && deletingId === null) {
      event.preventDefault();
      void cancel();
    }
  }
</script>

<svelte:document onkeydown={handleKeys} />
<section class="sai-library" id="saiLibrary" aria-labelledby="saiTitle" aria-busy={library.status === "loading"} hidden={!open}>
  {#if library.stories.length}
    <label class="sai-library-search">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
        <circle cx="10.5" cy="10.5" r="7" /><path d="m16 16 5 5" />
      </svg>
      <input type="search" placeholder="Найти сказку" aria-label="Поиск по названию" bind:value={search} bind:this={searchField}
        oninput={() => confirming = null} enterkeyhint="search" />
    </label>
    {#if !matches.length}
      <div class="sai-library-status">
        <p role="status">С таким названием сказок нет</p>
        <button type="button" class="sai-library-action" onclick={() => { search = ""; searchField?.focus(); }}>Показать все сказки</button>
      </div>
    {/if}
    <ul class="sai-library-grid" bind:this={grid}>
      {#each matches as item (item.latest.storyId)}
        {@const story = item.latest}
        {@const pinned = item.pinnedVersionId !== null}
        {@const tone = bookHash(story.storyId) % 5}
        {@const date = formatStoryDate(item.updatedAt)}
        <li class="sai-library-card" class:is-confirming={confirming === story.storyId}>
          {#if confirming === story.storyId}
            <p class="sai-story-confirm-text">Удалить?</p>
            <div class="sai-story-confirm-actions">
              <button type="button" class="sai-story-confirm-delete" disabled={deletingId !== null}
                onclick={async () => { if (await ondelete(story.storyId)) confirming = null; }}>Удалить</button>
              <button type="button" class="sai-story-confirm-cancel" disabled={deletingId !== null}
                bind:this={cancelButton} onclick={cancel}>Отмена</button>
            </div>
          {:else}
            <button class="sai-library-story" type="button" aria-haspopup="dialog"
              aria-expanded={openVersionId === story.versionId}
              aria-controls={openVersionId === story.versionId ? "saiStoryReader" : undefined}
              onclick={event => onstory(story, event.currentTarget)}>
              <span class="sai-library-cover" data-tone={tone}><BookMotif {tone} /></span>
              <span class="sai-library-story-title">
                <strong title={story.title}>{story.title}</strong>
                {#if date || pinned}
                  <span class="sai-story-meta">
                    {#if date}<span>{date}</span>{/if}
                    {#if pinned}
                      <span class="sai-story-pinned-mark" aria-label="На полке" title="На полке">
                        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                          <path d="M6 4h12a1 1 0 0 1 1 1v15l-7-4-7 4V5a1 1 0 0 1 1-1z" />
                        </svg>
                      </span>
                    {/if}
                  </span>
                {/if}
              </span>
            </button>
            <button type="button" class="sai-story-card-action sai-story-delete" data-id={story.storyId}
              aria-label={`Удалить сказку «${story.title}»`} title="Удалить сказку"
              disabled={deletingId !== null} onclick={() => ask(story.storyId)}>
              <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"
                  stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
          {/if}
        </li>
      {/each}
    </ul>
  {:else if library.status === "loaded"}
    <div class="sai-library-status is-empty">
      <h2>Сказок пока нет</h2>
      <p>Здесь соберутся все сказки, которые ты сочинишь вместе со Смешариками.</p>
      <button type="button" class="sai-library-action" onclick={ongeneration}>Создать сказку</button>
    </div>
  {:else if library.status === "loading"}
    <div class="sai-library-status" role="status">Загрузка…</div>
  {/if}
  {#if library.status === "failed"}
    <div class="sai-library-status">
      <p role="alert">Не удалось загрузить сказки</p>
      <button type="button" class="sai-library-action" onclick={onreload}>Повторить</button>
    </div>
  {/if}
  {#if library.status === "loaded" || library.stories.length}
    <figure class="sai-scene sai-library-scene" aria-hidden="true">
      <img src={yozhik} alt="" width="1100" height="550" loading="lazy" decoding="async" />
    </figure>
  {/if}
</section>
