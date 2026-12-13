<script lang="ts">
  let { tone }: { tone: number } = $props();
</script>

<svg class="motif" viewBox="0 0 84 64" fill="none" stroke="currentColor"
  stroke-linecap="round" stroke-linejoin="round" stroke-width="2.4" aria-hidden="true">
  {#if tone === 0}
    <circle cx="42" cy="32" r="17" />
    <path d="M25 32C-4 62 86 24 59 26" transform="rotate(-6 42 32)" />
    <path d="M35 21q4-3 7-2" />
  {:else if tone === 1}
    <path d="M43 13a19 19 0 1 0 17 29A22 22 0 0 1 43 13Z" />
    <path fill="currentColor" stroke="none" d="M55 15q1 9 8 10-7 1-8 10-1-9-8-10 7-1 8-10Z" />
  {:else if tone === 2}
    <path d="m42 12 6 13 15 2-11 10 3 15-13-7-13 7 3-15-11-10 15-2Z" />
    <path d="M42 26v11m-5-5h10" />
  {:else if tone === 3}
    <path d="M42 51C35 45 22 37 22 27c0-11 13-15 20-6 7-9 20-5 20 6 0 10-13 18-20 24Z" />
    <path d="M28 27q0-4 4-5" />
  {:else}
    <circle cx="42" cy="32" r="19" />
    <path d="m52 22-6 14-14 6 6-14ZM42 10v3m0 38v3M20 32h3m38 0h3" />
  {/if}
  <path fill="currentColor" stroke="none" d="M16 9q1 7 6 8-5 1-6 8-1-7-6-8 5-1 6-8Zm54 28q1 8 7 9-6 1-7 9-1-8-7-9 6-1 7-9Z" />
  <g fill="currentColor" stroke="none">
    <circle cx="67" cy="11" r="1.6"/><circle cx="74" cy="26" r="1"/><circle cx="13" cy="49" r="1.5"/>
  </g>
</svg>

<style>
  .motif { width: 100%; height: 100%; display: block; }
</style>
