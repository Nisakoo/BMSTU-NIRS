<script lang="ts">
  import { onDestroy, onMount } from "svelte";
  import { formatInteger } from "../../shared/lib/ru-format";

  let { newCount }: { newCount: number } = $props();
  const sections = [
    { hash: "#overview", label: "Обзор", icon: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z" },
    { hash: "#activity", label: "Активность", icon: "M2 12h5l3-8 4 16 3-8h5" },
    { hash: "#users", label: "Пользователи", icon: "M3 20v-1a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v1M9 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 1 0 0 7ZM16 4a3 3 0 0 1 0 6m1 4a5 5 0 0 1 4 5v1" },
    { hash: "#reports", label: "Жалобы", icon: "M4 21V4c6-4 10 4 16 0v10c-6 4-10-4-16 0" },
  ];
  const supported = (hash: string) => sections.find(section => section.hash === hash)?.hash ?? "#overview";
  let active = $state("#overview");
  let hold: number | undefined;
  let frame: number | undefined;

  function release() {
    window.clearTimeout(hold);
    hold = undefined;
  }

  function choose(hash: string) {
    active = supported(hash);
    release();
    hold = window.setTimeout(release, 1000);
  }

  function follow() {
    frame = undefined;
    if (hold !== undefined) return;
    const visible = sections.flatMap(({ hash }) => {
      const rect = document.querySelector(hash)?.getBoundingClientRect();
      return rect && rect.height > 0 ? [{ hash, top: rect.top }] : [];
    });
    if (visible.length === 0) return;
    const pageHeight = document.documentElement.scrollHeight;
    const atBottom = pageHeight > window.innerHeight && window.scrollY + window.innerHeight >= pageHeight - 2;
    const passed = visible.filter(section => section.top <= window.innerHeight * 0.35);
    active = (atBottom ? visible.at(-1) : passed.at(-1))?.hash ?? visible[0].hash;
  }

  function schedule() {
    if (hold === undefined && frame === undefined) frame = window.requestAnimationFrame(follow);
  }

  onMount(() => { active = supported(window.location.hash); });
  onDestroy(() => {
    release();
    if (frame !== undefined) window.cancelAnimationFrame(frame);
  });
</script>

<svelte:window onhashchange={() => choose(window.location.hash)} onscroll={schedule} onresize={schedule} onscrollend={release} />
<nav class="adm-nav" aria-label="Разделы панели">
  {#each sections as section (section.hash)}
    <a href={section.hash} data-admin-nav aria-current={active === section.hash ? "location" : undefined} onclick={() => choose(section.hash)}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d={section.icon} /></svg>{section.label}{#if section.hash === "#reports"}<b class="adm-nav-badge" id="adminReportsBadge" hidden={newCount === 0}>{formatInteger(newCount)}</b>{/if}
    </a>
  {/each}
</nav>
