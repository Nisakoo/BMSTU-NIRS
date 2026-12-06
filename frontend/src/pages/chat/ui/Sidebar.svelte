<script lang="ts">
  import { tick } from "svelte";
  import { keepDialogFocus } from "../../../shared/ui/dialog-focus";
  import { BrandMark } from "../../../shared/ui/brand";
  import type { ChatState } from "../model/state";
  let { chat, locked, open, narrow, openSettings, settings, library, showHome, showLibrary, create, select, remove, reload, logout, close, drawerCloseButton = $bindable() }: {
    chat: ChatState; locked: boolean; open: boolean; narrow: boolean; settings: boolean; drawerCloseButton: HTMLButtonElement | undefined;
    openSettings: (trigger: HTMLButtonElement) => void; create: () => void;
    select: (id: string) => void; remove: (id: string) => Promise<void>;
    reload: () => void; logout: () => void; close: () => void;
    library: boolean; showHome: (trigger: HTMLButtonElement) => void; showLibrary: (trigger: HTMLButtonElement) => void;
  } = $props();
  const avatarHues = [232, 200, 164, 263, 310];
  let login = $derived(chat.user?.login ?? "");
  let initials = $derived.by(() => {
    const parts = login.split(/[_.-]+/).filter(Boolean).slice(0, 2);
    return parts.map(part => part[0]).join("").toUpperCase() || login.slice(0, 1);
  });
  let avatarHue = $derived.by(() => {
    const value = Array.from(login.toLowerCase()).reduce((sum, character) => sum + character.charCodeAt(0), 0);
    return avatarHues[value % avatarHues.length];
  });
  let accountOpen = $state(false);
  let account: HTMLDivElement;
  let accountButton: HTMLButtonElement;

  function dismissOutside(event: Event) {
    if (accountOpen && event.target instanceof Node && !account.contains(event.target)) {
      accountOpen = false;
    }
  }

  let drawer: HTMLElement;
  function handleKeys(event: KeyboardEvent) {
    if (open && narrow && !settings) keepDialogFocus(event, drawer);
    if (event.key !== "Escape" || event.defaultPrevented || settings) return;
    if (accountOpen) {
      event.preventDefault();
      accountOpen = false;
      accountButton.focus();
    } else if (confirming && !chat.deletingId) {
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
<svelte:document onkeydown={handleKeys} onclick={dismissOutside} onfocusin={dismissOutside} />
<aside class="sai-sidebar" class:is-open={open} id="saiSidebar" aria-label="Навигация" bind:this={drawer} role={narrow && open ? "dialog" : undefined}
  aria-modal={narrow && open ? true : undefined} inert={settings}>
  <div class="sai-rail">
    <nav class="sai-workspace-nav" aria-label="Разделы">
      <button class="sai-rail-button" id="saiHome" type="button" aria-controls="saiHistoryPanel saiGeneration" aria-label="Главная"
        aria-haspopup={narrow ? "dialog" : undefined} aria-expanded={open}
        aria-current={!library ? "page" : undefined} onclick={event => showHome(event.currentTarget)}>
        <span class="sai-rail-home" aria-hidden="true"></span>
        <span class="sai-rail-tip" aria-hidden="true">Главная</span>
      </button>
      <button class="sai-rail-button" type="button" aria-controls="saiLibrary" aria-label="Мои истории"
        aria-current={library ? "page" : undefined} disabled={!chat.user} onclick={event => showLibrary(event.currentTarget)}>
        <span class="sai-story-icon sai-rail-book" aria-hidden="true"><span></span></span>
        <span class="sai-rail-tip" aria-hidden="true">Мои истории</span>
      </button>
    </nav>
    <div class="sai-account" bind:this={account} style:--avatar-hue={avatarHue} hidden={!chat.user}>
      <button class="sai-account-trigger" id="saiAccountTrigger" type="button" bind:this={accountButton}
        aria-expanded={accountOpen} aria-controls="saiAccount" aria-label={`Меню аккаунта: ${login}`} title={login}
        onclick={() => accountOpen = !accountOpen}>
        <span class="sai-user-avatar" aria-hidden="true">{initials}</span>
      </button>
      <div class="sai-account-panel" id="saiAccount" role="group" aria-label="Аккаунт" hidden={!accountOpen}>
        <div class="sai-account-identity">
          <span class="sai-user-avatar" aria-hidden="true">{initials}</span>
          <div class="sai-account-name">
            <strong id="saiUserLogin" title={login}>{login}</strong>
            <span>{chat.user?.role === "admin" ? "Администратор" : "Пользователь"}</span>
          </div>
        </div>
        <button class="sai-account-action" id="saiSettingsButton" type="button" aria-haspopup="dialog" aria-controls="saiSettings"
          onclick={() => { accountOpen = false; openSettings(accountButton); }}><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="2"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>Настройки</button>
        <a class="sai-account-action" id="saiAdminLink" href="/admin/" hidden={chat.user?.role !== "admin"}>
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 19V5m0 14h16M9 15v-3m4 3V8m4 7V6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>Панель администратора
        </a>
        <button class="sai-account-action sai-logout" id="saiLogout" type="button" disabled={chat.loggingOut} onclick={logout}><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M14 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M10 8l-4 4 4 4M6 12h9" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>Выйти</button>
      </div>
    </div>
  </div>
  <div class="sai-history-panel" id="saiHistoryPanel">
    <div class="sai-history-head">
      <div class="sai-brand"><BrandMark /></div>
      <button class="sai-history-dismiss" type="button" aria-label="Закрыть меню" bind:this={drawerCloseButton}
        onclick={close}>×</button>
    </div>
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
