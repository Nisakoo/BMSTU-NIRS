<script lang="ts">
  import { onMount, tick } from "svelte";
  import { LENGTH_STEPS, VOICES, presets } from "../model/options";

  let { disabled, waiting, voice, chooseVoice, submit, settings, welcome }: {
    disabled: boolean; waiting: boolean; voice: string; chooseVoice: (id: string) => void;
    submit: (text: string, minutes: number | null) => Promise<boolean>; settings: boolean; welcome: boolean;
  } = $props();
  const topics = Object.keys(presets) as Array<keyof typeof presets>;
  const topicIcons: Record<keyof typeof presets, { color: string; path: string }> = {
    "Про дружбу": { color: "#88dbbf", path: "M3 20v-1a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v1M9 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 1 0 0 7ZM16 4a3 3 0 0 1 0 6m1 4a5 5 0 0 1 4 5v1" },
    "Приключение": { color: "#ffb081", path: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM16.5 7.5l-3 6-6 3 3-6Z" },
    "Перед сном": { color: "#ffda76", path: "M20 14a8.6 8.6 0 0 1-10-11A9.2 9.2 0 1 0 20 14ZM18 3v5m-2.5-2.5h5" },
    "В космосе": { color: "#8ed9ff", path: "M8 13C10 7 15 3 21 3c0 6-4 11-10 13Zm0 0-5-1 3-4 5.5-1m-.5 9 1 5 4-3 1-5.5M7 17l-4 4m13-11a1 1 0 1 0-2 0 1 1 0 0 0 2 0Z" },
    "Про чувства": { color: "#ff98b4", path: "M12 21C10 19 2 14 2 8.7 2 3.3 8.5 1.5 12 6c3.5-4.5 10-2.7 10 2.7C22 14 14 19 12 21Z" },
    "Поучительная": { color: "#c0aaff", path: "M9 17c0-3-4-4-4-8a7 7 0 0 1 14 0c0 4-4 5-4 8ZM10 21h4m-2-4v-6m-2-2 2 2 2-2" },
  };
  let draft = $state("");
  let preset = $state("");
  let step = $state(LENGTH_STEPS.length - 1);
  let menu = $state<"length" | "voice" | null>(null);
  let length = $derived(LENGTH_STEPS[step]);
  let label = $derived(VOICES.find(([id]) => id === voice)?.[1] ?? VOICES[0][1]);
  let expanded = $state(false);
  let measure: HTMLTextAreaElement;
  let prompt: HTMLTextAreaElement;
  let form: HTMLFormElement;
  let controls: HTMLDivElement;
  let lengthButton: HTMLButtonElement;
  let lengthPanel: HTMLDivElement;
  let voiceButton: HTMLButtonElement;
  let voiceMenu: HTMLDivElement;
  $effect(() => { if (disabled || settings) menu = null; });
  let revision = 0;
  function isTouchInput() {
    return window.matchMedia?.("(hover: none) and (pointer: coarse)")?.matches ?? false;
  }
  function edit(value: string, topic = "") {
    revision++;
    draft = value;
    preset = topic;
    menu = null;
  }
  function fit(value: string) {
    measure.value = value;
    const height = measure.scrollHeight;
    expanded = value.includes("\n") || height > measure.clientHeight;
    prompt.style.height = expanded ? height + "px" : "";
  }
  $effect(() => { fit(draft); });
  onMount(() => {
    const refit = () => fit(draft);
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(refit);
    if (observer) observer.observe(measure);
    else window.addEventListener("resize", refit);
    document.fonts?.addEventListener("loadingdone", refit);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", refit);
      document.fonts?.removeEventListener("loadingdone", refit);
    };
  });
  async function send(event: SubmitEvent) {
    event.preventDefault();
    if (disabled || waiting) return;
    if (!draft.trim()) return prompt.focus();
    menu = null;
    const sentDraft = draft;
    const sentPreset = preset;
    edit("");
    const clearedRevision = revision;
    if (isTouchInput()) prompt.blur();
    else prompt.focus({ preventScroll: true });
    const accepted = await submit(sentDraft, length[0]);
    if (!accepted && revision === clearedRevision) edit(sentDraft, sentPreset);
  }
  function keepKeyboard(event: PointerEvent) {
    // A tap on the settings must not dismiss the virtual keyboard and move its target.
    if (event.pointerType === "touch" && document.activeElement === prompt) event.preventDefault();
  }

  async function toggle(value: "length" | "voice") {
    menu = menu === value ? null : value;
    if (!menu) return;
    await tick();
    if (menu !== value) return;
    const panel = value === "voice" ? voiceMenu : lengthPanel;
    const selected = panel.querySelector<HTMLButtonElement>('[aria-selected="true"]');
    if (selected) showOption(panel, selected);
  }

  function showOption(panel: HTMLDivElement, option: HTMLButtonElement) {
    if (!(isTouchInput() && document.activeElement === prompt)) option.focus({ preventScroll: true });
    // Only scroll the menu when a short viewport limits its height.
    if (option.offsetTop < panel.scrollTop) panel.scrollTop = option.offsetTop;
    const bottom = option.offsetTop + option.offsetHeight;
    if (bottom > panel.scrollTop + panel.clientHeight) panel.scrollTop = bottom - panel.clientHeight;
  }

  function closeMenu() {
    const trigger = menu === "length" ? lengthButton : voiceButton;
    menu = null;
    if (document.activeElement !== prompt) trigger.focus({ preventScroll: true });
  }

  function keys(e: KeyboardEvent) {
    if (!menu || e.defaultPrevented) return;
    if (e.key === "Escape") {
      e.preventDefault();
      closeMenu();
      return;
    }
    const panel = menu === "voice" ? voiceMenu : lengthPanel;
    if (!panel.contains(e.target as Node)) return;
    const options = Array.from(panel.querySelectorAll("button"));
    const current = options.indexOf(document.activeElement as HTMLButtonElement);
    let next: number;
    switch (e.key) {
      case "ArrowUp": case "ArrowLeft": next = (current + options.length - 1) % options.length; break;
      case "ArrowDown": case "ArrowRight": next = (current + 1) % options.length; break;
      case "Home": next = 0; break;
      case "End": next = options.length - 1; break;
      default: return;
    }
    e.preventDefault();
    showOption(panel, options[next]);
    if (menu === "length") step = next;
  }

  function outside(e: Event) {
    if (!menu) return;
    const node = e.target as Node;
    const otherTrigger = menu === "voice" ? lengthButton : voiceButton;
    if (!controls.contains(node) || (e.type === "focusin" && node === otherTrigger)) menu = null;
  }
</script>

<svelte:document onclick={outside} onfocusin={outside} onkeydown={keys} />

{#snippet chevron()}
  <svg class="sai-chevron" viewBox="0 0 20 20" fill="none" aria-hidden="true">
    <path d="m5 8 5 5 5-5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  </svg>
{/snippet}

<div class="sai-compose-wrap">
  <div class="sai-chips" role="group" aria-label="Темы историй" hidden={!welcome}>
    {#each topics as name (name)}
      <button class="sai-chip" class:is-selected={preset === name} type="button" aria-pressed={preset === name} {disabled}
        onclick={() => { edit(presets[name], name); prompt.focus({ preventScroll: true }); }}>
        <svg class="sai-chip-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke={topicIcons[name].color}
          stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d={topicIcons[name].path} /></svg>
        <span>{name}</span>
      </button>
    {/each}
  </div>
  <form class="sai-composer" class:is-expanded={expanded} id="saiForm" bind:this={form} onsubmit={send}>
    <textarea class="sai-composer-measure" rows="1" readonly inert bind:this={measure}></textarea>
    <textarea id="saiPrompt" rows="1" placeholder="Идея для сказки" aria-label="Идея для истории"
      {disabled} bind:this={prompt} bind:value={() => draft, edit} onkeydown={e => {
        if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229 || isTouchInput()) return;
        e.preventDefault();
        if (!waiting && !disabled) form.requestSubmit();
      }}></textarea>
    <div class="sai-controls" role="group" aria-label="Параметры сказки" bind:this={controls} onpointerdown={keepKeyboard}>
      <div class="sai-picker-anchor">
        <button class="sai-picker sai-voice-picker" id="saiVoiceButton" type="button" aria-haspopup="listbox"
          aria-expanded={menu === "voice"} aria-controls="saiVoiceMenu" aria-label={`Выбрать голос рассказчика, сейчас ${label}`}
          {disabled} bind:this={voiceButton} onclick={() => toggle("voice")}>
          <svg class="sai-picker-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path d="M3 10v4m4.5-8v12M12 3v18m4.5-13v8M21 10v4" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>
          </svg>
          <span class="sai-picker-value"><span class="sai-option-label">Голос</span><span id="saiVoiceValue">{label}</span></span>
          {@render chevron()}
        </button>
        <div class="sai-choice-panel" id="saiVoiceMenu" role="listbox" aria-label="Голос рассказчика"
          hidden={menu !== "voice"} bind:this={voiceMenu}>
          {#each VOICES as [id, name] (id)}
            <button type="button" role="option" data-voice={id} aria-selected={voice === id} {disabled}
              tabindex={voice === id ? 0 : -1} onclick={() => { chooseVoice(id); closeMenu(); }}>{name}</button>
          {/each}
        </div>
      </div>
      <div class="sai-picker-anchor">
        <button class="sai-picker sai-length-button" id="saiLengthButton" type="button" aria-haspopup="listbox"
          aria-expanded={menu === "length"} aria-controls="saiLengthPanel" aria-label={`Длина истории: ${length[1]}`}
          {disabled} bind:this={lengthButton} onclick={() => toggle("length")}>
          <svg class="sai-picker-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="2"/>
            <path d="M12 7v5l3 2" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          <span class="sai-picker-value"><span class="sai-option-label">Длина</span><span id="saiLengthValue">{length[1]}</span></span>
          {@render chevron()}
        </button>
        <div class="sai-choice-panel" id="saiLengthPanel" role="listbox" aria-label="Время чтения"
          hidden={menu !== "length"} bind:this={lengthPanel}>
          {#each LENGTH_STEPS as [, name], i (name)}
            <button type="button" role="option" aria-selected={step === i} tabindex={step === i ? 0 : -1}
              {disabled} onclick={() => { step = i; closeMenu(); }}>{name}</button>
          {/each}
        </div>
      </div>
    </div>
    <button class="sai-send" type="submit" aria-label="Отправить" disabled={disabled || waiting}>
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 20V4m-7 7 7-7 7 7" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>
    </button>
  </form>
</div>
