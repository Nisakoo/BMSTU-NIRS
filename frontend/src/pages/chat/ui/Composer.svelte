<script lang="ts">
  import { onMount, tick } from "svelte";
  import { LENGTH_STEPS, VOICES, presets } from "../model/options";

  let { disabled, waiting, voice, chooseVoice, submit, settings, welcome }: {
    disabled: boolean; waiting: boolean; voice: string; chooseVoice: (id: string) => void;
    submit: (text: string, minutes: number | null) => Promise<boolean>; settings: boolean; welcome: boolean;
  } = $props();
  const topics = Object.keys(presets) as Array<keyof typeof presets>;
  const topicColors: Record<keyof typeof presets, { label: string; border: string }> = {
    "Про дружбу": { label: "#ffe27a", border: "#5b5326" },
    "Приключение": { label: "#8ff0b0", border: "#24563c" },
    "Перед сном": { label: "#ff9fcc", border: "#5a2a46" },
    "В космосе": { label: "#b9a8ff", border: "#3b3474" },
    "Про чувства": { label: "#ffb3d6", border: "#5a2a46" },
    "Поучительная": { label: "#81e6d9", border: "#1f5552" },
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
      <button class="sai-chip" style:--topic={topicColors[name].label} style:--topic-border={topicColors[name].border}
        class:is-selected={preset === name} type="button" aria-pressed={preset === name} {disabled}
        onclick={() => { edit(presets[name], name); prompt.focus({ preventScroll: true }); }}>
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
