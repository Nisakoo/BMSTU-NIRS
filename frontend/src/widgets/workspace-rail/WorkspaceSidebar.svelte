<script lang="ts">
  import { onMount, tick } from "svelte";
  import type { User } from "../../entities/session";
  import type { DialogHistoryState } from "../../features/dialog-history";
  import { keepDialogFocus } from "../../shared/ui/dialog-focus";
  import WorkspaceRail from "./WorkspaceRail.svelte";
  import "./history.css";

  let {
    state: sidebar, active, locked, settings, menuButton, narrow = $bindable(false), drawerOpen = $bindable(false),
    onChat, onStories, openSettings, create, select, remove, reload, logout,
  }: {
    state: DialogHistoryState & { user: User | null; loggingOut: boolean; dialogId: string | null };
    active: "chat" | "stories" | "shelf";
    locked: boolean;
    settings: boolean;
    menuButton: HTMLButtonElement | undefined;
    narrow?: boolean;
    drawerOpen?: boolean;
    onChat?: () => void;
    onStories?: () => void;
    openSettings: (trigger: HTMLButtonElement) => void;
    create: () => void;
    select: (id: string) => void;
    remove: (id: string) => Promise<void>;
    reload: () => void;
    logout: () => void;
  } = $props();

  let expanded = $state(true);
  let open = $derived(narrow ? drawerOpen : expanded);
  let drawer: HTMLElement;
  let drawerCloseButton = $state<HTMLButtonElement>();

  onMount(() => {
    const media = window.matchMedia?.("(width < 821px)");
    const sync = () => {
      narrow = media?.matches ?? false;
      drawerOpen = false;
    };
    sync();
    media?.addEventListener("change", sync);
    return () => media?.removeEventListener("change", sync);
  });

  $effect(() => {
    if (drawerOpen) drawerCloseButton?.focus();
  });

  async function close() {
    if (!drawerOpen) return;
    drawerOpen = false;
    confirming = null;
    await tick();
    if (!settings) menuButton?.focus();
  }

  let swipeStart: { x: number; y: number } | null = null;

  function onTouchStart(event: TouchEvent) {
    swipeStart = null;
    if (!drawerOpen || event.touches.length !== 1 || (window.visualViewport?.scale ?? 1) !== 1) return;
    swipeStart = { x: event.touches[0].clientX, y: event.touches[0].clientY };
  }

  function onTouchEnd(event: TouchEvent) {
    if (!swipeStart || !drawerOpen || event.touches.length || event.changedTouches.length !== 1) {
      swipeStart = null;
      return;
    }
    const dx = swipeStart.x - event.changedTouches[0].clientX;
    const dy = Math.abs(swipeStart.y - event.changedTouches[0].clientY);
    swipeStart = null;
    if (dx > 56 && dx > dy * 1.3) close();
  }

  function handleKeys(event: KeyboardEvent) {
    if (open && narrow && !settings) keepDialogFocus(event, drawer);
    if (event.key !== "Escape" || event.defaultPrevented || settings) return;
    if (confirming && !sidebar.deletingId) {
      event.preventDefault();
      void cancel();
    } else if (open && narrow) {
      event.preventDefault();
      close();
    }
  }

  let confirming = $state<string | null>(null);
  let rows: HTMLUListElement;
  let newStory: HTMLButtonElement;
  let cancelButton = $state<HTMLButtonElement>();
  async function ask(id: string) {
    confirming = id;
    await tick();
    cancelButton?.focus();
  }
  async function confirmDelete(id: string) {
    const index = sidebar.dialogs.findIndex(dialog => dialog.dialogId === id);
    await remove(id);
    if (confirming !== id) return;
    confirming = null;
    await tick();
    if (!open || settings || document.activeElement !== document.body) return;
    const items = rows.querySelectorAll<HTMLButtonElement>(".sai-history-item");
    (items[index] ?? items[items.length - 1] ?? newStory).focus();
  }

  async function cancel() {
    const id = confirming;
    confirming = null;
    await tick();
    Array.from(rows.querySelectorAll<HTMLButtonElement>(".sai-history-delete")).find(el => el.dataset.id === id)?.focus();
  }
</script>
<svelte:document onkeydown={handleKeys} />
<aside class="sai-sidebar" class:is-open={open} id="saiSidebar" aria-label="Навигация" bind:this={drawer}
  role={narrow ? "dialog" : undefined} aria-modal={narrow && open ? true : undefined}
  inert={settings || (narrow && !open)} ontouchstart={onTouchStart} ontouchend={onTouchEnd} ontouchcancel={() => swipeStart = null}>
  <WorkspaceRail
    {active}
    user={sidebar.user}
    loggingOut={sidebar.loggingOut}
    {settings}
    {narrow}
    historyOpen={open}
    bind:closeButton={drawerCloseButton}
    onClose={close}
    onHome={() => { expanded = true; onChat?.(); void close(); }}
    onStories={() => { onStories?.(); void close(); }}
    onOpenSettings={openSettings}
    onLogout={logout}
  >
    <div class="sai-history-panel" id="saiHistoryPanel">
      <button class="sai-new" id="saiNewStory" type="button" bind:this={newStory}
        disabled={locked || !sidebar.user} onclick={() => { void close(); create(); }}>
        <span aria-hidden="true">+</span> Новая история
      </button>
      <h2 class="sai-history-title">
        {#if narrow}
          История чатов
        {:else}
          <button type="button" aria-expanded={open} aria-controls="saiRecent" onclick={() => expanded = !expanded}>
            История чатов
            <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m6 9 6 6 6-6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </button>
        {/if}
      </h2>
      {#if open && (narrow || active === "stories") && sidebar.notice?.source === "history"}
        <p class="sai-history-error" role="alert">{sidebar.notice.text}</p>
      {/if}
      <nav class="sai-history-wrap" id="saiRecent" hidden={!open} aria-label="Сохранённые истории">
        <ul class="sai-history" id="saiHistory" bind:this={rows}>
          {#each sidebar.dialogs as item (item.dialogId)}
            {@const label = item.title ?? "Без названия"}
            <li class="sai-history-row" class:is-confirming={confirming === item.dialogId}>
              {#if confirming === item.dialogId}
                <span class="sai-history-confirm-text">Удалить историю?</span>
                <button type="button" class="sai-history-confirm-delete" disabled={locked} onclick={() => confirmDelete(item.dialogId)}>Удалить</button>
                <button type="button" class="sai-history-confirm-cancel" disabled={locked} bind:this={cancelButton} onclick={cancel}>Отмена</button>
              {:else}
                <button type="button" class="sai-history-item" title={label} aria-current={item.dialogId === sidebar.dialogId ? "true" : undefined} disabled={locked}
                  onclick={() => { void close(); select(item.dialogId); }}><span>{label}</span></button>
                <button type="button" class="sai-history-delete" data-id={item.dialogId} aria-label={`Удалить историю «${label}»`} title="Удалить историю" disabled={locked} onclick={() => ask(item.dialogId)}></button>
              {/if}
            </li>
          {/each}
        </ul>
        <p class="sai-history-state" id="saiHistoryState">{sidebar.history === "failed" ? "Не удалось загрузить истории" : sidebar.history === "loading" ? "Загрузка…" : sidebar.dialogs.length ? "" : "Здесь появятся ваши истории"}</p>
        <button class="sai-history-retry" id="saiHistoryRetry" type="button" hidden={sidebar.history !== "failed"} onclick={reload}>Повторить</button>
      </nav>
    </div>
  </WorkspaceRail>
</aside>
<button class="sai-backdrop" id="saiBackdrop" type="button" aria-label="Закрыть меню" tabindex="-1"
  hidden={!drawerOpen} onclick={close}></button>
