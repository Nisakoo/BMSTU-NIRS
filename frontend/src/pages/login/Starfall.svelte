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

<div class="star-hit-area">
  <button class="star-trigger" type="button" aria-label="Запустить звездопад" title="Запустить звездопад" onclick={start}></button>
</div>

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
  .star-hit-area {
    position: absolute;
    inset: 0;
    z-index: 2;
    container-type: size;
    pointer-events: none;
  }

  .star-trigger {
    position: absolute;
    top: max(36px, calc(env(safe-area-inset-top) + 22px));
    left: max(34px, calc(env(safe-area-inset-left) + 20px));
    display: grid;
    place-items: center;
    width: 44px;
    height: 44px;
    padding: 0;
    border: 0;
    border-radius: 50%;
    background: transparent;
    cursor: pointer;
    pointer-events: auto;
    transform: translate(-50%, -50%);
  }

  .star-trigger::before {
    content: "";
    width: 20px;
    height: 23px;
    background: #e6ca8e;
    clip-path: polygon(50% 0, 64% 36%, 100% 50%, 64% 64%, 50% 100%, 36% 64%, 0 50%, 36% 36%);
  }

  .star-trigger:focus-visible::before {
    background: var(--play-yellow);
  }

  @media (min-width: 900px) {
    .star-trigger {
      /* Match the four-pointed star at (99, 102) in the 1280 × 853 night backdrop. */
      --cover-width: max(100cqw, calc(100cqh * 1280 / 853));
      left: max(28px, calc(50% - var(--cover-width) * .42266));
      top: max(28px, calc(100% - var(--cover-width) * .58672));
    }
  }

  @media (hover: hover) and (pointer: fine) {
    .star-trigger:hover::before {
      background: var(--play-yellow);
    }
  }

  .starfall {
    position: fixed;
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
