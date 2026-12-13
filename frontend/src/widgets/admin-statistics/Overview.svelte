<script lang="ts">
  import type { AdminStats } from "../../entities/admin";
  import { formatInteger } from "../../shared/lib/ru-format";

  let { stats }: { stats: AdminStats } = $props();
  const metrics = [
    { key: "usersTotal", label: "Всего пользователей", icon: "M4 21a8 8 0 0 1 16 0M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z", tone: "blue" },
    { key: "activeUsers", label: "Активные пользователи", hint: "входили за период", icon: "m3 17 7-7 4 4 7-8m-7 0h7v7", tone: "green" },
    { key: "dialogs", label: "Диалоги", icon: "M21 12a9 9 0 0 1-13 8l-5 1 1-5a9 9 0 1 1 17-4Z", tone: "violet" },
    { key: "messages", label: "Сообщения", hint: "пользовательских и AI", icon: "M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H8l-5 4ZM8 8h8m-8 4h5", tone: "pink" },
  ] as const;
</script>

<section id="overview" aria-labelledby="overviewTitle">
  <div class="adm-section-heading">
    <h2 id="overviewTitle">Ключевые показатели</h2>
    <span class="adm-comparison" id="adminComparison">Новых пользователей: {formatInteger(stats.newUsers)}</span>
  </div>
  <div class="adm-metrics" id="adminMetrics">
    {#each metrics as metric (metric.key)}
      <article class="adm-metric adm-metric-{metric.tone}" data-metric={metric.key}>
        <div class="adm-metric-head">
          <span class="adm-metric-label">{metric.label}</span>
          <span class="adm-metric-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d={metric.icon} /></svg></span>
        </div>
        <strong class="adm-metric-value">{formatInteger(stats[metric.key])}</strong>
        {#if "hint" in metric}<span class="adm-metric-hint">{metric.hint}</span>{/if}
      </article>
    {/each}
  </div>
</section>
