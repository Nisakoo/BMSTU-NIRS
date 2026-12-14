<script lang="ts">
  import type { Snippet } from "svelte";
  import { avatars, avatarKeys, avatarKey, readAvatar, writeAvatar, type Avatar, ADMIN_PATH, CHAT_PATH, SHELF_PATH, STORIES_PATH, type User } from "../../entities/session";
  import { BrandMark } from "../../shared/ui/brand";
  import "./workspace-rail.css";

  let {
    children,
    closeButton = $bindable(),
    onClose,
    active,
    user,
    loggingOut,
    settings,
    narrow,
    historyOpen,
    onHome,
    onStories,
    onOpenSettings,
    onLogout,
  }: {
    children: Snippet;
    closeButton?: HTMLButtonElement;
    onClose: () => void;
    active: "chat" | "stories" | "shelf";
    user: User | null;
    loggingOut: boolean;
    settings: boolean;
    narrow: boolean;
    historyOpen: boolean;
    onHome?: (trigger: HTMLButtonElement) => void;
    onStories?: (trigger: HTMLButtonElement) => void;
    onOpenSettings: (trigger: HTMLButtonElement) => void;
    onLogout: () => void;
  } = $props();

  const avatarHues = [232, 200, 164, 263, 310];
  let login = $derived(user?.login ?? "");
  let initials = $derived.by(() => {
    const parts = login.split(/[_.-]+/).filter(Boolean).slice(0, 2);
    return parts.map(part => part[0]).join("").toUpperCase() || login.slice(0, 1);
  });
  let avatarHue = $derived.by(() => {
    const value = Array.from(login.toLowerCase()).reduce((sum, character) => sum + character.charCodeAt(0), 0);
    return avatarHues[value % avatarHues.length];
  });

  let picker = $state(false);
  let avatar = $derived(readAvatar(user?.id));
  let temporary = $state(false);
  let pickerButton: HTMLButtonElement;
  function selectAvatar(value?: Avatar) {
    if (!user) return;
    temporary = !writeAvatar(user.id, value);
    avatar = value;
  }

  let accountOpen = $state(false);
  let account: HTMLDivElement;
  let accountButton: HTMLButtonElement;

  $effect(() => {
    if (narrow) accountOpen = false;
    if (!narrow && !accountOpen) picker = false;
  });

  function openSettings(trigger: HTMLButtonElement) {
    accountOpen = false;
    picker = false;
    if (narrow) onClose();
    onOpenSettings(narrow ? trigger : accountButton);
  }

  function dismissOutside(event: Event) {
    if (accountOpen && event.target instanceof Node && !account.contains(event.target)) {
      accountOpen = false;
    }
  }

  function handleKeys(event: KeyboardEvent) {
    if (event.key !== "Escape" || event.defaultPrevented || settings) return;
    if (picker && account.contains(event.target as Node)) {
      event.preventDefault();
      picker = false;
      pickerButton.focus();
      return;
    }
    if (accountOpen) {
      event.preventDefault();
      accountOpen = false;
      accountButton.focus();
    }
  }
</script>

<svelte:window onstorage={event => {
  if (user && (event.key === avatarKey(user.id) || event.key === null)) avatar = readAvatar(user.id);
}} onpageshow={event => { if (event.persisted) window.location.reload(); }} />

<svelte:document onkeydown={handleKeys} onclick={dismissOutside} onfocusin={dismissOutside} />
{#snippet portrait(key: Avatar)}
  {@const item = avatars[key]}
  <span class="sai-portrait" aria-hidden="true">
    <img src={item.src} style={item.style} alt="" />
  </span>
{/snippet}
{#snippet home()}
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m3 10 9-7 9 7v9a2 2 0 0 1-2 2h-4v-7H9v7H5a2 2 0 0 1-2-2Z" /></svg>
  Главная
{/snippet}
{#snippet stories()}
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14" /></svg>
  Мои сказки
{/snippet}

<div class="sai-rail">
  <div class="sai-drawer-head">
    <div class="sai-brand"><BrandMark /></div>
    <button class="sai-history-dismiss" type="button" aria-label="Закрыть меню" bind:this={closeButton}
      hidden={!narrow} onclick={onClose}>×</button>
  </div>
  <nav class="sai-workspace-nav" aria-label="Разделы">
    {#if active !== "shelf"}
      <button class="sai-rail-button" id="saiHome" type="button" aria-controls="saiRecent saiGeneration" aria-label="Главная"
        aria-expanded={narrow ? undefined : historyOpen}
        aria-current={active === "chat" ? "page" : undefined} onclick={event => onHome?.(event.currentTarget)}>
        {@render home()}
      </button>
      <button class="sai-rail-button" id="saiStoriesNav" type="button" aria-controls="saiLibrary" aria-label="Мои сказки"
        aria-current={active === "stories" ? "page" : undefined} disabled={!user} onclick={event => onStories?.(event.currentTarget)}>
        {@render stories()}
      </button>
    {:else}
      <a class="sai-rail-button" id="saiHome" href={CHAT_PATH} aria-label="Главная">
        {@render home()}
      </a>
      <a class="sai-rail-button" id="saiStoriesNav" href={STORIES_PATH} aria-label="Мои сказки">
        {@render stories()}
      </a>
    {/if}
    <a class="sai-rail-button" id="saiShelfNav" href={SHELF_PATH} aria-label="Полка"
      aria-current={active === "shelf" ? "page" : undefined}>
      <svg class="sai-rail-shelf" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M6 4h12a1 1 0 0 1 1 1v15l-7-4-7 4V5a1 1 0 0 1 1-1z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
      </svg>
      Полка
    </a>
  </nav>
  {@render children()}
  <div class={narrow ? "sai-drawer-account" : "sai-account"} bind:this={account} style:--avatar-hue={avatarHue} hidden={!user}>
    <button class="sai-account-trigger" id="saiAccountTrigger" type="button" bind:this={accountButton} hidden={narrow}
      aria-expanded={accountOpen} aria-controls="saiAccount" aria-label={`Меню аккаунта: ${login}`} title={login}
      onclick={() => accountOpen = !accountOpen}>
      <span class="sai-user-avatar" aria-hidden="true">{#if avatar}{@render portrait(avatar)}{:else}{initials}{/if}</span>
      <strong class="sai-account-label">{login}</strong>
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="m7 10 5-5 5 5m-10 4 5 5 5-5" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round"/>
      </svg>
    </button>
    <div class:sai-account-panel={!narrow} id="saiAccount" role="group" aria-label="Аккаунт" hidden={!narrow && !accountOpen}>
      <div class={narrow ? "sai-drawer-identity" : "sai-account-identity"}>
        <span class="sai-user-avatar" aria-hidden="true">{#if avatar}{@render portrait(avatar)}{:else}{initials}{/if}</span>
        <div class="sai-account-name">
          <strong id="saiUserLogin" title={login}>{login}</strong>
          <span>{user?.role === "admin" ? "Администратор" : "Пользователь"}</span>
        </div>
      </div>
      <button class="sai-account-action sai-picker-trigger" type="button" bind:this={pickerButton}
        aria-expanded={picker} aria-controls="saiAvatars" onclick={() => picker = !picker}>
        <span aria-hidden="true">{picker ? "▾" : "▸"}</span>Выбрать аватарку
      </button>
      <div id="saiAvatars" hidden={!picker}>
        <div class="sai-picker-grid" role="group" aria-label="Аватарки">
          {#each avatarKeys as key}
            <button type="button" aria-label={avatars[key].name} title={avatars[key].name}
              aria-pressed={avatar === key} onclick={() => selectAvatar(key)}>
              {@render portrait(key)}
            </button>
          {/each}
        </div>
        <button class="sai-reset-avatar" type="button" onclick={() => selectAvatar()}>Вернуть инициалы</button>
        {#if temporary}<small role="status">Выбор сохранён только до обновления страницы.</small>{/if}
      </div>
      <button class="sai-account-action" id="saiSettingsButton" type="button" aria-haspopup="dialog"
        aria-controls="saiSettings" onclick={event => openSettings(event.currentTarget)}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <circle cx="12" cy="12" r="3.2"/><path d="m9 2-1 3-3 1-2 4 2 2-2 2 2 4 3 1 1 3h6l1-3 3-1 2-4-2-2 2-2-2-4-3-1-1-3Z" stroke-linejoin="round"/>
        </svg>Сменить пароль
      </button>
      <a class="sai-account-action" id="saiAdminLink" href={ADMIN_PATH} hidden={user?.role !== "admin"}>
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 19V5m0 14h16M9 15v-3m4 3V8m4 7V6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>Панель администратора
      </a>
      <button class="sai-account-action sai-logout" id="saiLogout" type="button" disabled={loggingOut} onclick={onLogout}><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M14 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M10 8l-4 4 4 4M6 12h9" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>Выйти</button>
    </div>
  </div>
</div>
