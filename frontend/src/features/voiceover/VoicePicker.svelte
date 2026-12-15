<script lang="ts">
  import { tick } from "svelte";
  import { VOICES } from "./options";

  let { voice, choose }: { voice: string; choose: (voice: string) => void } = $props();
  let selected = $derived(VOICES.findIndex(([id]) => id === voice));
  let label = $derived(VOICES[selected][1]);
  let open = $state(false);
  let keyboard = $state(false);
  let root: HTMLDivElement;
  let trigger: HTMLButtonElement;
  let menu: HTMLDivElement;

  async function show(fromKeyboard: boolean) {
    keyboard = fromKeyboard;
    open = true;
    await tick();
    if (open) focusOption(selected);
  }

  function focusOption(index: number) {
    menu.querySelectorAll("button")[index].focus({ preventScroll: true });
  }

  function close() {
    open = false;
    trigger.focus({ preventScroll: true });
  }

  function outside(event: Event) {
    if (open && !root.contains(event.target as Node)) open = false;
  }

  function keys(event: KeyboardEvent, index: number) {
    const count = VOICES.length;
    switch (event.key) {
      case "Escape": close(); break;
      case "Home": focusOption(0); break;
      case "End": focusOption(count - 1); break;
      case "ArrowUp": case "ArrowLeft": focusOption((index + count - 1) % count); break;
      case "ArrowDown": case "ArrowRight": focusOption((index + 1) % count); break;
      default: return;
    }
    event.preventDefault();
    event.stopPropagation();
  }
</script>

<svelte:document onpointerdown={outside} onfocusin={outside} />

<div class="sai-voice-choice" bind:this={root}>
  <button class="sai-voice-picker" type="button" bind:this={trigger}
    aria-label={`Голос рассказчика, сейчас ${label}`} aria-haspopup="listbox"
    aria-expanded={open} aria-controls="saiVoiceMenu"
    onclick={event => open ? close() : show(event.detail === 0)}
    onkeydown={event => {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        void show(true);
      }
    }}>
    <svg class="sai-voice-wave" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M3 10v4m4.5-8v12M12 3v18m4.5-13v8M21 10v4"/>
    </svg>
    {label}
    <svg class="sai-voice-chevron" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 12 5-5 5 5"/></svg>
  </button>
  <div class="sai-voice-menu" id="saiVoiceMenu" bind:this={menu} class:keyboard
    hidden={!open} role="listbox" aria-label="Голос рассказчика">
    {#each VOICES as [id, name], i (id)}
      <button type="button" role="option" data-voice={id} tabindex={i === selected ? 0 : -1}
        aria-selected={i === selected} onkeydown={event => keys(event, i)}
        onclick={() => { choose(id); close(); }}>
        {name}
        {#if i === selected}
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4.5 4.5L19 7"/></svg>
        {/if}
      </button>
    {/each}
  </div>
</div>
