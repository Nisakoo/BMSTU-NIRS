<script lang="ts">
  import { onMount, tick } from "svelte";
  import { SvelteMap } from "svelte/reactivity";
  import type { StoryRef } from "../../entities/dialog";
  import { STORIES_PATH } from "../../entities/session";
  import { PasswordSettings } from "../../features/password";
  import { syncViewportHeight } from "../../shared/lib/viewport";
  import { keepDialogFocus } from "../../shared/ui/dialog-focus";
  import { StoryReader, estimateReadingMinutes } from "../../widgets/story-reader";
  import { MobileDrawerNav, WorkspaceRail } from "../../widgets/workspace-rail";
  import readingRoomScene from "../../static/scenes/shelf-reading-room.webp";
  import type { createShelf } from "./model/shelf";
  import "./shelf.css";

  const BOOK_HEIGHTS = [196, 206, 214, 200];

  function bookHash(id: string): number {
    let hash = 0;
    for (let i = 0; i < id.length; i++) hash = (hash * 31 + id.charCodeAt(i)) | 0;
    return Math.abs(hash);
  }

  let { model: shelf }: { model: ReturnType<typeof createShelf> } = $props();
  let store = $derived(shelf.store);
  let settings = $state(false);
  let settingsButton: HTMLButtonElement;
  let sidebar = $state(false);
  let narrow = $state(false);
  let menuButton: HTMLButtonElement | undefined;
  let drawerCloseButton = $state<HTMLButtonElement>();
  let drawer: HTMLElement;
  let swipeStart: { x: number; y: number } | null = null;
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
    if (storyTrigger?.isConnected) storyTrigger.focus();
  }

  function openSettings(trigger: HTMLButtonElement) {
    settingsButton = trigger;
    settings = true;
  }

  async function closeSettings() {
    settings = false;
    await tick();
    settingsButton.focus();
  }

  async function openMenu() {
    sidebar = true;
    await tick();
    drawerCloseButton?.focus();
  }

  async function closeMenu() {
    if (!sidebar) return;
    sidebar = false;
    await tick();
    menuButton?.focus();
  }

  function onTouchStart(event: TouchEvent) {
    if (!narrow || !sidebar || event.touches.length !== 1) return;
    swipeStart = { x: event.touches[0].clientX, y: event.touches[0].clientY };
  }

  function onTouchEnd(event: TouchEvent) {
    if (!swipeStart || !narrow || !sidebar || event.changedTouches.length !== 1) {
      swipeStart = null;
      return;
    }
    const dx = swipeStart.x - event.changedTouches[0].clientX;
    const dy = Math.abs(swipeStart.y - event.changedTouches[0].clientY);
    swipeStart = null;
    if (dx > 56 && dx > dy * 1.3) void closeMenu();
  }

  function handleKeys(event: KeyboardEvent) {
    if (sidebar && narrow && !settings) keepDialogFocus(event, drawer);
    if (event.key === "Escape" && !event.defaultPrevented && !settings && sidebar) {
      event.preventDefault();
      void closeMenu();
    }
  }

  onMount(() => {
    const stopViewport = syncViewportHeight();
    const media = window.matchMedia?.("(width < 821px)");
    const syncMedia = () => {
      narrow = media?.matches ?? false;
      if (!narrow) sidebar = false;
    };
    syncMedia();
    media?.addEventListener("change", syncMedia);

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
      media?.removeEventListener("change", syncMedia);
      observer?.disconnect();
      shelf.destroy();
    };
  });
</script>

<svelte:document onkeydown={handleKeys} />
<svelte:window onbeforeunload={shelf.destroy} />
<div class="sai" class:with-story={openStory !== null} aria-label="Полка любимых сказок">
  <aside class="sai-sidebar" class:is-open={sidebar} id="saiSidebar" aria-label="Навигация" bind:this={drawer}
    role={narrow ? "dialog" : undefined} aria-modal={narrow && sidebar ? true : undefined}
    inert={settings || (narrow && !sidebar)} ontouchstart={onTouchStart} ontouchend={onTouchEnd}>
    <WorkspaceRail
      page="shelf"
      active="shelf"
      user={$store.user}
      loggingOut={$store.loggingOut}
      {settings}
      onOpenSettings={openSettings}
      onLogout={shelf.logout}
    />
    <div class="sai-drawer-panel">
      <MobileDrawerNav
        page="shelf"
        active="shelf"
        user={$store.user}
        loggingOut={$store.loggingOut}
        bind:closeButton={drawerCloseButton}
        onOpenSettings={openSettings}
        onLogout={shelf.logout}
        onClose={closeMenu}
      />
    </div>
  </aside>
  <button class="sai-backdrop" id="saiBackdrop" type="button" aria-label="Закрыть меню" tabindex="-1" hidden={!sidebar} onclick={closeMenu}></button>
  <PasswordSettings variant="chat" open={settings} onclose={closeSettings}
    changePassword={shelf.changePassword} isUnloading={shelf.isUnloading} />
  <main class="sai-main" aria-label="Полка" inert={settings || (narrow && sidebar)}>
    <header class="sai-chat-head">
      <button class="sai-menu-button" id="saiMenuButton" type="button" aria-label="Открыть меню"
        aria-haspopup="dialog" aria-controls="saiSidebar" aria-expanded={sidebar}
        bind:this={menuButton} onclick={openMenu}>
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
        </svg>
      </button>
      <div class="sai-heading">
        <h1 class="sai-title" id="saiTitle">Полка</h1>
      </div>
    </header>
    <section class="sai-library sai-shelf" id="saiShelf" bind:this={shelfEl}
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
                      <span class="sai-book-ribbon" aria-hidden="true"></span>
                      <strong class="sai-book-title">{pinned.title}</strong>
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
        <div class="sai-shelf-empty">
          <div class="sai-shelf-empty-stage" aria-hidden="true">
            <div class="sai-book-ghost"></div>
            <div class="sai-shelf-plank"></div>
          </div>
          <p>Полка пока пуста</p>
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
      <figure class="sai-scene sai-shelf-scene" aria-hidden="true">
        <img src={readingRoomScene} alt="" loading="lazy" decoding="async" />
      </figure>
    </section>
    <div class="sai-notice" role="status" data-kind={$store.notice?.kind}>{$store.notice?.text ?? ""}</div>
  </main>
  {#if openStory}
    {#key openStory.storyId}
      <StoryReader story={openStory} minutes={readingTimes.get(openStory.versionId)}
        pinnedVersionId={openPinnedVersionId}
        load={loadStory}
        onpin={shelf.pin} onunpin={shelf.unpin}
        onclose={closeStory} />
    {/key}
  {/if}
</div>
