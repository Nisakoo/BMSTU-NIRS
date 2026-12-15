<script lang="ts">
  import { onMount, tick } from "svelte";
  import { SvelteMap } from "svelte/reactivity";
  import type { StoryRef } from "../../entities/dialog";
  import { STORIES_PATH } from "../../entities/session";
  import { PasswordSettings } from "../../features/password";
  import { syncViewportHeight } from "../../shared/lib/viewport";
  import { BookMotif, bookHash } from "../../shared/ui/book";
  import { StoryReader, estimateReadingMinutes } from "../../widgets/story-reader";
  import { WorkspaceSidebar } from "../../widgets/workspace-rail";
  import losyash from "../../static/characters/losyash-books.webp";
  import type { createShelf } from "./model/shelf";
  import "./shelf.css";

  const BOOK_HEIGHTS = [196, 206, 214, 200];

  let { model: shelf }: { model: ReturnType<typeof createShelf> } = $props();
  let store = $derived(shelf.store);
  let settings = $state(false);
  let settingsButton: HTMLButtonElement;
  let drawerOpen = $state(false);
  let narrow = $state(false);
  let menuButton = $state<HTMLButtonElement>();
  let openStory = $state<StoryRef | null>(null);
  let storyTrigger: HTMLButtonElement | undefined;
  let shelfEl = $state<HTMLElement>();
  let perRow = $state(4);
  const readingTimes = new SvelteMap<string, number>();

  let rows = $derived.by(() => {
    const items = $store.stories;
    const grouped: (typeof items)[] = [];
    for (let i = 0; i < items.length; i += perRow) {
      grouped.push(items.slice(i, i + perRow));
    }
    return grouped;
  });

  let openPinnedVersionId = $derived.by(() => {
    if (!openStory) return undefined;
    const item = $store.stories.find(s => s.latest.storyId === openStory!.storyId);
    return item ? item.pinnedVersionId : null;
  });

  async function loadStory(story: StoryRef) {
    const version = await shelf.readStory(story);
    readingTimes.set(version.versionId, estimateReadingMinutes(version.text));
    return version;
  }

  function showStory(story: StoryRef, trigger: HTMLButtonElement) {
    openStory = story;
    storyTrigger = trigger;
  }

  async function closeStory() {
    openStory = null;
    await tick();
    // Removing a bookmark or rotating the screen can replace the original button.
    const target = storyTrigger?.isConnected
      ? storyTrigger
      : shelfEl?.querySelector<HTMLElement>(".sai-book, .sai-library-action");
    target?.focus();
    storyTrigger = undefined;
  }

  function openSettings(trigger: HTMLButtonElement) {
    settingsButton = narrow && menuButton ? menuButton : trigger;
    settings = true;
  }

  async function closeSettings() {
    settings = false;
    await tick();
    settingsButton.focus();
  }

  function focusShelf() {
    (shelfEl?.querySelector<HTMLElement>(".sai-book, .sai-library-action") ?? shelfEl)?.focus();
  }

  onMount(() => {
    const stopViewport = syncViewportHeight();
    let observer: ResizeObserver | undefined;
    const updateCols = (width: number) => {
      if (width > 0) {
        perRow = Math.max(2, Math.min(6, Math.floor((width + 16) / 176)));
      }
    };
    if (shelfEl) {
      updateCols(shelfEl.clientWidth);
      if (typeof ResizeObserver === "function") {
        observer = new ResizeObserver(entries => {
          const width = entries[0]?.contentRect.width ?? 0;
          updateCols(width);
        });
        observer.observe(shelfEl);
      }
    }
    void shelf.start();
    return () => {
      stopViewport();
      observer?.disconnect();
      shelf.destroy();
    };
  });
</script>

<svelte:window onbeforeunload={shelf.destroy} />
<div class="sai" aria-label="Полка любимых сказок">
  {#if !narrow && !settings}
    <button type="button" class="sai-skip" onclick={focusShelf}>К полке</button>
  {/if}
  <WorkspaceSidebar state={$store} active="shelf" locked={$store.deletingId !== null || $store.loggingOut}
    {settings} {openSettings} {menuButton} bind:narrow bind:drawerOpen
    create={() => shelf.openDialog(null)} select={shelf.openDialog} remove={shelf.removeDialog}
    reload={shelf.listDialogs} logout={shelf.logout} />
  <PasswordSettings variant="chat" open={settings} onclose={closeSettings}
    changePassword={shelf.changePassword} isUnloading={shelf.isUnloading} />
  <main class="sai-main is-library sai-shelf-room" aria-label="Полка" inert={settings || drawerOpen}>
    <header class="sai-chat-head">
      <button class="sai-menu-button" id="saiMenuButton" type="button" aria-label="Открыть меню"
        aria-haspopup="dialog" aria-controls="saiSidebar" aria-expanded={drawerOpen}
        bind:this={menuButton} onclick={() => drawerOpen = true}>
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
        </svg>
      </button>
      <div class="sai-heading">
        <h1 class="sai-title" id="saiTitle">Полка</h1>
      </div>
    </header>
    <section class="sai-library sai-shelf" id="saiShelf" tabindex="-1" bind:this={shelfEl}
      aria-labelledby="saiTitle" aria-busy={$store.status === "loading"}>
      {#if rows.length}
        <div class="sai-shelf-case">
          {#each rows as row, rowIndex (rowIndex)}
            <div class="sai-shelf-row">
              <ul class="sai-shelf-books" style:--shelf-cols={perRow}>
                {#each row as item (item.latest.storyId)}
                  {@const pinned = item.pinned ?? item.latest}
                  {@const hash = bookHash(pinned.storyId)}
                  {@const tone = hash % 5}
                  {@const height = BOOK_HEIGHTS[hash % BOOK_HEIGHTS.length]}
                  <li class="sai-book-slot">
                    <button class="sai-book" type="button" data-tone={tone}
                      style:--book-h={`${height}px`}
                      aria-haspopup="dialog"
                      aria-expanded={openStory?.versionId === pinned.versionId}
                      aria-controls={openStory?.versionId === pinned.versionId ? "saiStoryReader" : undefined}
                      onclick={event => showStory(pinned, event.currentTarget)}>
                      <span class="sai-book-motif"><BookMotif {tone} /></span>
                      <span class="sai-book-ribbon" aria-hidden="true"></span>
                      <strong class="sai-book-title" title={pinned.title}>{pinned.title}</strong>
                    </button>
                    <button type="button" class="sai-book-unpin"
                      aria-label={`Убрать «${pinned.title}» с полки`} title="Убрать с полки"
                      disabled={$store.unpinningId !== null}
                      onclick={() => void shelf.unpin(pinned.storyId).catch(() => {})}>
                      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <path d="M7 7l10 10M17 7L7 17" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
                      </svg>
                    </button>
                  </li>
                {/each}
              </ul>
              <div class="sai-shelf-plank" aria-hidden="true"></div>
            </div>
          {/each}
        </div>
      {:else if $store.status === "loaded"}
        <div class="sai-library-status sai-shelf-empty is-empty">
          <h2>Полка пока пуста</h2>
          <p>Открой любимую сказку и нажми «На полку», чтобы легко найти её здесь.</p>
          <a class="sai-library-action" href={STORIES_PATH}>К сказкам</a>
        </div>
      {:else if $store.status === "loading"}
        <div class="sai-library-status" role="status">Загрузка…</div>
      {/if}
      {#if $store.status === "failed"}
        <div class="sai-library-status">
          <p role="alert">Не удалось загрузить полку</p>
          <button type="button" class="sai-library-action" onclick={() => void shelf.load()}>Повторить</button>
        </div>
      {/if}
      {#if $store.status === "loaded" || rows.length}
        <figure class="sai-scene sai-shelf-scene" aria-hidden="true">
          <img src={losyash} alt="" width="576" height="576" loading="lazy" decoding="async" />
          {#if !rows.length}
            <div class="sai-shelf-plank"></div>
          {/if}
        </figure>
      {/if}
    </section>
    <div class="sai-notice" role="status" data-kind={$store.notice?.kind}>{$store.notice?.text ?? ""}</div>
  </main>
  {#if openStory}
    {#key openStory.storyId}
      <StoryReader audio={shelf.audio} story={openStory} minutes={readingTimes.get(openStory.versionId)}
        pinnedVersionId={openPinnedVersionId}
        load={loadStory}
        onpin={shelf.pin} onunpin={shelf.unpin}
        onclose={closeStory} />
    {/key}
  {/if}
</div>
