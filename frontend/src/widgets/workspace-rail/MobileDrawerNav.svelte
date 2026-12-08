<script lang="ts">
  import { ADMIN_PATH, CHAT_PATH, SHELF_PATH, STORIES_PATH, type User } from "../../entities/session";
  import { BrandMark } from "../../shared/ui/brand";

  let {
    page,
    active,
    user,
    loggingOut,
    closeButton = $bindable(),
    onChat,
    onStories,
    onOpenSettings,
    onLogout,
    onClose,
  }: {
    page: "chat" | "shelf";
    active: "chat" | "stories" | "shelf";
    user: User | null;
    loggingOut: boolean;
    closeButton?: HTMLButtonElement;
    onChat?: () => void;
    onStories?: () => void;
    onOpenSettings: (trigger: HTMLButtonElement) => void;
    onLogout: () => void;
    onClose: () => void;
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
</script>

<div class="sai-drawer-head">
  <div class="sai-brand"><BrandMark /></div>
  <button class="sai-history-dismiss" type="button" aria-label="Закрыть меню" bind:this={closeButton}
    onclick={onClose}>×</button>
</div>

<nav class="sai-drawer-nav" aria-label="Разделы">
  {#if page === "chat"}
    <button type="button" class="sai-drawer-link" aria-current={active === "chat" ? "page" : undefined}
      onclick={() => { onChat?.(); onClose(); }}>
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M4 10.5 12 4l8 6.5V20a1 1 0 0 1-1 1h-4.5v-5.5h-5V21H5a1 1 0 0 1-1-1v-9.5Z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
      </svg>
      <span>Чат</span>
    </button>
    <button type="button" class="sai-drawer-link" aria-current={active === "stories" ? "page" : undefined}
      disabled={!user} onclick={() => { onStories?.(); onClose(); }}>
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H12v16H6.5A2.5 2.5 0 0 0 4 21V5.5Zm16 0A2.5 2.5 0 0 0 17.5 3H12v16h5.5A2.5 2.5 0 0 1 20 21V5.5Z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
      </svg>
      <span>Мои сказки</span>
    </button>
  {:else}
    <a class="sai-drawer-link" href={CHAT_PATH}>
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M4 10.5 12 4l8 6.5V20a1 1 0 0 1-1 1h-4.5v-5.5h-5V21H5a1 1 0 0 1-1-1v-9.5Z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
      </svg>
      <span>Чат</span>
    </a>
    <a class="sai-drawer-link" href={STORIES_PATH}>
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H12v16H6.5A2.5 2.5 0 0 0 4 21V5.5Zm16 0A2.5 2.5 0 0 0 17.5 3H12v16h5.5A2.5 2.5 0 0 1 20 21V5.5Z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
      </svg>
      <span>Мои сказки</span>
    </a>
  {/if}
  <a class="sai-drawer-link" href={SHELF_PATH} aria-current={active === "shelf" ? "page" : undefined}>
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M6 4h12a1 1 0 0 1 1 1v15l-7-4-7 4V5a1 1 0 0 1 1-1z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
    </svg>
    <span>Полка</span>
  </a>
</nav>

{#if page === "shelf"}
  <div class="sai-drawer-spacer" aria-hidden="true"></div>
{/if}

{#if user}
  <div class="sai-drawer-account" style:--avatar-hue={avatarHue}>
    <div class="sai-drawer-identity">
      <span class="sai-user-avatar" aria-hidden="true">{initials}</span>
      <div class="sai-account-name">
        <strong title={login}>{login}</strong>
        <span>{user.role === "admin" ? "Администратор" : "Пользователь"}</span>
      </div>
    </div>
    <button type="button" class="sai-account-action" aria-haspopup="dialog" aria-controls="saiSettings"
      onclick={event => { onClose(); onOpenSettings(event.currentTarget); }}>
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="2"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>
      Настройки
    </button>
    {#if user.role === "admin"}
      <a class="sai-account-action" href={ADMIN_PATH}>
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 19V5m0 14h16M9 15v-3m4 3V8m4 7V6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
        Панель администратора
      </a>
    {/if}
    <button type="button" class="sai-account-action sai-logout" disabled={loggingOut} onclick={onLogout}>
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M14 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M10 8l-4 4 4 4M6 12h9" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
      Выйти
    </button>
  </div>
{/if}
