<script lang="ts">
  import { tick } from "svelte";
  import { keepDialogFocus } from "../../../shared/ui/dialog-focus";
  import { MobileDrawerNav, WorkspaceRail } from "../../../widgets/workspace-rail";
  import type { ChatState } from "../model/state";

  let { chat, locked, open, narrow, openSettings, settings, library, showHome, showLibrary, onChat, onStories, create, select, remove, reload, logout, close, drawerCloseButton = $bindable() }: {
    chat: ChatState; locked: boolean; open: boolean; narrow: boolean; settings: boolean; drawerCloseButton: HTMLButtonElement | undefined;
    openSettings: (trigger: HTMLButtonElement) => void; create: () => void;
    select: (id: string) => void; remove: (id: string) => Promise<void>;
    reload: () => void; logout: () => void; close: () => void;
    library: boolean; showHome: (trigger: HTMLButtonElement) => void; showLibrary: (trigger: HTMLButtonElement) => void;
    onChat: () => void; onStories: () => void;
  } = $props();

  let drawer: HTMLElement;
  let swipeStart: { x: number; y: number } | null = null;

  function onTouchStart(event: TouchEvent) {
    if (!narrow || !open || event.touches.length !== 1) return;
    swipeStart = { x: event.touches[0].clientX, y: event.touches[0].clientY };
  }

  function onTouchEnd(event: TouchEvent) {
    if (!swipeStart || !narrow || !open || event.changedTouches.length !== 1) {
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
    if (confirming && !chat.deletingId) {
      event.preventDefault();
      void cancel();
    } else if (open && (narrow || drawer.contains(document.activeElement))) {
      event.preventDefault();
      close();
    }
  }

  let confirming = $state<string | null>(null);
  let rows: HTMLUListElement;
  let cancelButton = $state<HTMLButtonElement>();
  async function ask(id: string) {
    confirming = id;
    await tick();
    cancelButton?.focus();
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
  inert={settings || (narrow && !open)} ontouchstart={onTouchStart} ontouchend={onTouchEnd}>
  <WorkspaceRail
    page="chat"
    active={library ? "stories" : "chat"}
    user={chat.user}
    loggingOut={chat.loggingOut}
    {settings}
    {narrow}
    historyOpen={open}
    onHome={showHome}
    onStories={showLibrary}
    onOpenSettings={openSettings}
    onLogout={logout}
  />
  <div class="sai-history-panel" id="saiHistoryPanel">
    <MobileDrawerNav
      page="chat"
      active={library ? "stories" : "chat"}
      user={chat.user}
      loggingOut={chat.loggingOut}
      bind:closeButton={drawerCloseButton}
      {onChat}
      {onStories}
      onOpenSettings={openSettings}
      onLogout={logout}
      onClose={close}
    />
    <button class="sai-new" id="saiNewStory" type="button" disabled={locked || !chat.user} onclick={() => { close(); create(); }}><span aria-hidden="true">+</span> Новая история</button>
    <h2 class="sai-history-title">История чатов</h2>
    <nav class="sai-history-wrap" aria-label="Сохранённые истории">
      <ul class="sai-history" id="saiHistory" bind:this={rows}>
        {#each chat.dialogs as item (item.dialogId)}
          {@const label = item.title ?? "Без названия"}
          <li class="sai-history-row" class:is-confirming={confirming === item.dialogId}>
            {#if confirming === item.dialogId}
              <span class="sai-history-confirm-text">Удалить историю?</span>
              <button type="button" class="sai-history-confirm-delete" disabled={locked} onclick={async () => { await remove(item.dialogId); confirming = null; }}>Удалить</button>
              <button type="button" class="sai-history-confirm-cancel" disabled={locked} bind:this={cancelButton} onclick={cancel}>Отмена</button>
            {:else}
              <button type="button" class="sai-history-item" title={label} aria-current={item.dialogId === chat.dialogId ? "true" : undefined} disabled={locked}
                onclick={() => { close(); select(item.dialogId); }}>{label}</button>
              <button type="button" class="sai-history-delete" data-id={item.dialogId} aria-label={`Удалить историю «${label}»`} title="Удалить историю" disabled={locked} onclick={() => ask(item.dialogId)}></button>
            {/if}
          </li>
        {/each}
      </ul>
      <p class="sai-history-state" id="saiHistoryState">{chat.history === "failed" ? "Не удалось загрузить истории" : chat.history === "loading" ? "Загрузка…" : chat.dialogs.length ? "" : "Здесь появятся ваши истории"}</p>
      <button class="sai-history-retry" id="saiHistoryRetry" type="button" hidden={chat.history !== "failed"} onclick={reload}>Повторить</button>
    </nav>
  </div>
</aside>
