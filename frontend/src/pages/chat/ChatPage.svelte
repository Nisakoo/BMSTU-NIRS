<script lang="ts">
  import { onMount, tick } from "svelte";
  import { SvelteMap } from "svelte/reactivity";
  import { PasswordSettings } from "../../features/password";
  import { syncViewportHeight } from "../../shared/lib/viewport";
  import { Transcript } from "../../widgets/chat-transcript";
  import { StoryReader, estimateReadingMinutes } from "../../widgets/story-reader";
  import type { StoryRef } from "../../entities/dialog";
  import type { createChat } from "./model/chat";
  import { busy } from "./model/state";
  import Composer from "./ui/Composer.svelte";
  import News from "./ui/News.svelte";
  import Sidebar from "./ui/Sidebar.svelte";
  import StoryLibrary from "./ui/StoryLibrary.svelte";

  import "./chat.css";

  let { model: chat }: { model: ReturnType<typeof createChat> } = $props();
  let store = $derived(chat.store);
  let locked = $derived(busy($store));
  let title = $derived($store.dialogs.find(d => d.dialogId === $store.dialogId)?.title || $store.title);
  let dialogId = $derived($store.dialogId);
  let actions = $derived(chat.actions(dialogId ?? ""));
  let sidebar = $state(false);
  let narrow = $state(false);
  let sidebarOpener: HTMLButtonElement | undefined;
  let menuButton: HTMLButtonElement | undefined;
  let drawerCloseButton = $state<HTMLButtonElement>();
  let settings = $state(false);
  let settingsButton: HTMLButtonElement;
  let reportId = $state<number | null>(null);
  let library = $state(new URLSearchParams(window.location.search).get("view") === "stories");
  let reading = $state<{ dialogId: string | null; story: StoryRef } | null>(null);
  let openStory = $derived(reading && reading.dialogId === dialogId ? reading.story : null);
  let openPinnedVersionId = $derived.by(() => {
    if (!openStory) return undefined;
    const item = $store.library.stories.find(s => s.latest.storyId === openStory.storyId);
    return item ? item.pinnedVersionId : undefined;
  });
  let storyTrigger: HTMLButtonElement | undefined;
  const readingTimes = new SvelteMap<string, number>();

  function syncViewUrl(storiesOpen: boolean) {
    try {
      if (window.location.pathname !== "/") return;
      const target = storiesOpen ? "/?view=stories" : "/";
      if (window.location.pathname + window.location.search !== target) {
        window.history.replaceState(null, "", target);
      }
    } catch { /* Ignore restricted history state updates. */ }
  }

  async function loadStory(story: StoryRef) {
    const version = await chat.readStory(story);
    readingTimes.set(version.versionId, estimateReadingMinutes(version.text));
    return version;
  }

  function estimateStory(story: StoryRef) {
    if (!readingTimes.has(story.versionId)) void loadStory(story).catch(() => {});
  }

  function showStory(story: StoryRef, trigger: HTMLButtonElement) {
    reading = { dialogId, story };
    storyTrigger = trigger;
  }
  async function closeStory() {
    reading = null;
    await tick();
    if (storyTrigger?.isConnected) storyTrigger.focus();
  }
  async function removeStory(storyId: string) {
    const deleted = await chat.deleteStory(storyId);
    if (deleted && reading?.story.storyId === storyId) {
      reading = null;
    }
    return deleted;
  }
  function openSettings(trigger: HTMLButtonElement) {
    settingsButton = trigger;
    reportId = null;
    settings = true;
  }
  async function closeSettings() {
    settings = false;
    await tick();
    settingsButton.focus();
  }
  function open(id: string) {
    library = false;
    syncViewUrl(false);
    reportId = null;
    reading = null;
    void chat.open(id);
  }
  function create() {
    library = false;
    syncViewUrl(false);
    reportId = null;
    reading = null;
    void chat.create();
  }
  function showGeneration() {
    if (library) reading = null;
    library = false;
    syncViewUrl(false);
    void closeHistory();
  }
  function openStoriesView() {
    if (!library) reading = null;
    library = true;
    syncViewUrl(true);
    void chat.listStories();
  }
  function showLibrary(trigger: HTMLButtonElement) {
    openStoriesView();
    sidebarOpener = trigger;
    void closeHistory();
  }
  async function showHome(trigger: HTMLButtonElement) {
    if (library) reading = null;
    library = false;
    syncViewUrl(false);
    sidebarOpener = trigger;
    sidebar = true;
    await tick();
    drawerCloseButton?.focus();
  }
  async function openMenu() {
    if (menuButton) sidebarOpener = menuButton;
    sidebar = true;
    await tick();
    drawerCloseButton?.focus();
  }
  async function closeHistory() {
    if (!sidebar) return;
    sidebar = false;
    await tick();
    sidebarOpener?.focus();
  }
  onMount(() => {
    const stopViewport = syncViewportHeight();
    const media = window.matchMedia?.("(width < 821px)");
    const sync = () => {
      narrow = media?.matches ?? false;
      if (!narrow) sidebar = false;
    };
    sync();
    media?.addEventListener("change", sync);
    void chat.start({ openStories: library });
    return () => {
      stopViewport();
      media?.removeEventListener("change", sync);
      chat.destroy();
    };
  });
</script>
<svelte:window onbeforeunload={chat.destroy} />
<div class="sai" class:with-story={openStory !== null} class:with-history={sidebar} aria-label="Сервис генерации историй со Смешариками">
  <Sidebar chat={$store} {locked} open={sidebar} {narrow} {settings} {openSettings} bind:drawerCloseButton {library}
    {showHome} {showLibrary} onChat={() => { if (library) reading = null; library = false; syncViewUrl(false); }} onStories={openStoriesView}
    {create} select={open} remove={chat.remove} reload={chat.list} logout={chat.logout} close={closeHistory} />
  <button class="sai-backdrop" id="saiBackdrop" type="button" aria-label="Закрыть меню" tabindex="-1" hidden={!sidebar} onclick={closeHistory}></button>
  <PasswordSettings variant="chat" open={settings} onclose={closeSettings} changePassword={chat.changePassword} isUnloading={chat.isUnloading} />
  <main class="sai-main" aria-label={library ? "Мои сказки" : "Чат с ИИ"} inert={settings || (narrow && sidebar)}>
    <header class="sai-chat-head">
      <button class="sai-menu-button" id="saiMenuButton" type="button" aria-label="Открыть меню"
        aria-haspopup="dialog" aria-controls="saiSidebar" aria-expanded={sidebar}
        bind:this={menuButton} onclick={openMenu}>
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
        </svg>
      </button>
      <div class="sai-heading">
        <h1 class="sai-title" id="saiTitle" title={library ? "Мои сказки" : title}>{library ? "Мои сказки" : title}</h1>
      </div>
      {#if !library}
        <button class="sai-head-new" id="saiQuickNew" type="button" aria-label="Новая история" title="Новая история"
          disabled={locked || !$store.user} onclick={create}>
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
          </svg>
        </button>
      {/if}
    </header>
    <div class="sai-generation" id="saiGeneration" hidden={library}>
      <News news={$store.news} dismiss={chat.dismissNews} {open} />
      {#key dialogId}
        <Transcript {dialogId} transcriptLoaded={$store.transcriptLoaded} scrollSignal={$store.scrollSignal} messages={$store.messages} submitting={$store.submitting} processing={$store.processing} greeting={$store.greeting} voice={$store.voice} {actions} {reportId} onreport={id => reportId = id} openVersionId={openStory?.versionId} onstory={showStory} {readingTimes} onstoryvisible={estimateStory} />
      {/key}
      <div class="sai-notice" role="status" data-kind={$store.notice?.kind}>{$store.notice?.text ?? ""}</div>
      <Composer disabled={!$store.ready || !$store.user || $store.loggingOut || $store.hydrating || $store.switching || $store.deletingId !== null} waiting={$store.submitting || $store.processing} welcome={$store.greeting} voice={$store.voice} {settings} chooseVoice={chat.chooseVoice} submit={chat.submit} />
    </div>
    <StoryLibrary open={library} state={$store.library} deletingId={$store.deletingStoryId} openVersionId={openStory?.versionId}
      onstory={showStory} ondelete={removeStory} ongeneration={showGeneration} onreload={chat.listStories} />
  </main>
  {#if openStory}
    {#key openStory.storyId}
      <StoryReader story={openStory} minutes={readingTimes.get(openStory.versionId)}
        pinnedVersionId={openPinnedVersionId}
        load={loadStory}
        onpin={chat.pinStory} onunpin={chat.unpinStory}
        onclose={closeStory} />
    {/key}
  {/if}
</div>
