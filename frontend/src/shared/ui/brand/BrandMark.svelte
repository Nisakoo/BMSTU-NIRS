<script lang="ts">
  const petals = [0, 45, 90, 135, 180, 225, 270, 315];
</script>

<svg class="mark" aria-hidden="true" viewBox="0 0 40 40" fill="#fffaf0">
  {#each petals as angle}
    <ellipse cx="20" cy="10.2" rx="4.9" ry="9" transform={`rotate(${angle} 20 20)`} />
  {/each}
  <circle cx="20" cy="20" r="7.4" fill="#ffb840" />
  <circle cx="19.6" cy="19.2" r="6.2" fill="#ffda65" />
</svg>
<span class="wordmark">Смешарики <span class="accent">AI</span></span>

<style>
  .mark { flex: none; width: 1.72em; height: 1.72em; transform: rotate(12deg); }
  .wordmark {
    display: inline-flex;
    align-items: baseline;
    gap: .22em;
    font-family: var(--play-font);
    font-weight: 880;
    letter-spacing: -.035em;
    white-space: nowrap;
  }
  .accent { color: var(--brand-accent); }
</style>
