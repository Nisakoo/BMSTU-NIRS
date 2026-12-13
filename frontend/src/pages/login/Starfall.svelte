<script lang="ts">
  import { onDestroy } from 'svelte';

  const origins = [
    [14, 8], [53, 5], [30, 25], [76, 15], [2, 34], [46, 37],
    [63, 24], [11, 57], [35, 12], [83, 44], [18, 19], [55, 53],
    [41, 5], [26, 46], [69, 7], [5, 15],
  ];
  let show = $state(0);
  let stopTimer: number | undefined;

  function start() {
    window.clearTimeout(stopTimer);
    show += 1;
    stopTimer = window.setTimeout(() => show = 0, 2500);
  }

  onDestroy(() => window.clearTimeout(stopTimer));
</script>

<button class="star-trigger" type="button" aria-label="Запустить звездопад" title="Запустить звездопад" onclick={start}>
  <svg viewBox="0 0 88 88" fill="currentColor" aria-hidden="true">
    <path d="M47 10a33 33 0 1 0 26 51A34 34 0 0 1 47 10Z" />
    <path d="M71 14q1 10 9 11-8 1-9 11-1-10-9-11 8-1 9-11ZM60 35q1 6 6 7-5 1-6 7-1-6-6-7 5-1 6-7Z"/>
  </svg>
</button>

{#if show}
  {#key show}
    <div class="starfall" aria-hidden="true">
      {#each origins as [x, y], i}
        <span class="meteor" style:left={x + '%'} style:top={y + '%'} style:--delay={i * 80 + 'ms'}></span>
      {/each}
    </div>
  {/key}
{/if}

<style>
  .star-trigger {
    position: absolute;
    top: max(9%, env(safe-area-inset-top));
    right: 14%;
    width: clamp(54px, 6vw, 100px);
    aspect-ratio: 1;
    padding: 0;
    border: 0;
    border-radius: 50%;
    color: #ffe7a0;
    background: transparent;
    filter: drop-shadow(0 0 18px #ffd77266);
  }

  svg { display: block; width: 100%; }

  @media (width < 900px), (height < 540px) {
    .star-trigger {
      top: max(8px, env(safe-area-inset-top));
      right: max(18px, env(safe-area-inset-right));
      width: 48px;
    }
  }

  @media (hover: hover) and (pointer: fine) {
    .star-trigger:hover { color: #fff6d7; }
  }

  .starfall {
    position: absolute;
    inset: 0;
    overflow: hidden;
    pointer-events: none;
  }

  .meteor {
    position: absolute;
    width: 5px;
    height: 5px;
    border-radius: 50%;
    background: currentColor;
    color: #ffe3a3;
    box-shadow: 0 0 9px currentColor;
    animation: fall 1.1s ease-out var(--delay) both;
  }

  .meteor:nth-child(3n) {
    color: #a4dfff;
  }

  .meteor::after {
    content: "";
    position: absolute;
    inset: 50% 50% auto auto;
    width: clamp(34px, 11vw, 120px);
    height: 2px;
    background: linear-gradient(90deg, transparent, currentColor);
    transform: rotate(33deg);
    transform-origin: right center;
  }

  @keyframes fall {
    0% { opacity: 0; transform: translate3d(0, 0, 0); }
    25% { opacity: .9; }
    60% { opacity: .75; }
    100% { opacity: 0; transform: translate3d(29vw, 18.8vw, 0); }
  }

  @media (prefers-reduced-motion: reduce) {
    .meteor { opacity: .7; animation: none; }
    .meteor::after { display: none; }
  }
</style>
