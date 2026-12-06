<script lang="ts">
</script>

<span class="mark" aria-hidden="true">
  <span class="flower"></span>
</span>
<span class="wordmark">Смешарики <span class="accent">AI</span></span>

<style>
  .mark {
    display: grid;
    place-items: center;
    flex: none;
    width: 36px;
    height: 36px;
    border-radius: 50%;
    background: #24435d;
  }

  .flower {
    width: 28px;
    height: 28px;
    background:
      radial-gradient(circle at 50% 50%, #ffce3f 0 4.6px, transparent 5.1px),
      radial-gradient(ellipse 6px 7px at 50% 24%, #fff 92%, transparent 100%),
      radial-gradient(ellipse 6.5px 6px at 74% 42%, #fff 92%, transparent 100%),
      radial-gradient(ellipse 6px 6.5px at 65% 73%, #fff 92%, transparent 100%),
      radial-gradient(ellipse 6px 6.5px at 35% 73%, #fff 92%, transparent 100%),
      radial-gradient(ellipse 6.5px 6px at 26% 42%, #fff 92%, transparent 100%);
  }

  .wordmark {
    display: inline-flex;
    align-items: baseline;
    gap: .45em;
    font-family: var(--play-font);
    font-weight: 850;
    letter-spacing: -.022em;
    white-space: nowrap;
  }

  .accent {
    color: var(--brand-accent, #c9d4e1);
    font-size: .72em;
    font-weight: 750;
    letter-spacing: .06em;
  }
</style>
