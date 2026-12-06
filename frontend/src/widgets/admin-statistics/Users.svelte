<script lang="ts">
  import type { AdminStats } from "../../entities/admin";
  import { formatActivity, formatDay, formatInteger } from "../../shared/lib/ru-format";

  let { users, now }: { users: AdminStats["recentUsers"]; now: Date } = $props();
  function initials(name: string) {
    return name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join("").toUpperCase();
  }
</script>

<section class="adm-panel adm-users-panel" id="users" aria-labelledby="usersTitle">
  <div class="adm-panel-heading">
    <h2 id="usersTitle">Последние пользователи</h2>
    <span class="adm-caption">по последней активности</span>
  </div>
  <div class="adm-user-head" aria-hidden="true">
    <span>Пользователь</span><span>Активность</span><span>Диалоги</span><span>Регистрация</span>
  </div>
  <div class="adm-users" id="adminUsers" role="list">
    {#each users as user (user.id)}
      <article class="adm-user-row" role="listitem">
        <div class="adm-user-identity">
          <span class="adm-user-avatar" aria-hidden="true">{initials(user.login)}</span>
          <span class="adm-user-details"><strong>{user.login}</strong><small>{user.role === "admin" ? "администратор" : "пользователь"}</small></span>
        </div>
        <span class="adm-user-cell">
          <span class="adm-user-cell-label">Активность</span>
          <span class="adm-user-cell-value">{user.lastActiveAt ? formatActivity(user.lastActiveAt, now) : "ещё не входил"}</span>
        </span>
        <span class="adm-user-cell">
          <span class="adm-user-cell-label">Диалоги</span>
          <span class="adm-user-cell-value">{formatInteger(user.dialogs)}</span>
        </span>
        <span class="adm-user-cell">
          <span class="adm-user-cell-label">Регистрация</span>
          <span class="adm-user-cell-value">{formatDay(user.registeredAt, now)}</span>
        </span>
      </article>
    {:else}
      <p class="adm-users-empty" role="listitem">Пользователей пока нет</p>
    {/each}
  </div>
</section>
