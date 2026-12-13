<script lang="ts">
  import friends from "../../static/characters/reading-together.webp";
  import mobileFriends from "../../static/characters/reading-together-mobile.webp";
  import lovelas from "../../static/characters/black-lovelas.webp";
  import { CopyMessage } from "../../features/copy-message";
  import type { StoryRef } from "../../entities/dialog";
  import StoryWaiting from "./StoryWaiting.svelte";
  import StoryPill from "./StoryPill.svelte";
  import AnswerActions from "./AnswerActions.svelte";
  import type { ChatMessage, MessageActions } from "./types";

  let { dialogId, transcriptLoaded, scrollSignal = 0, messages, greeting, submitting, processing, voice, actions, reportId, onreport, openVersionId, onstory, readingTimes, onstoryvisible }: {
    dialogId: string | null; transcriptLoaded: boolean; scrollSignal?: number; messages: ChatMessage[]; greeting: boolean; submitting: boolean; processing: boolean; voice: string;
    actions: MessageActions; reportId: number | null; onreport: (id: number | null) => void;
    openVersionId: string | undefined; onstory: (story: StoryRef, trigger: HTMLButtonElement) => void;
    readingTimes: ReadonlyMap<string, number>; onstoryvisible: (story: StoryRef) => void;
  } = $props();

  let last = $derived(messages.at(-1));
  let waiting = $derived(submitting || (processing && (last?.role !== "assistant" || last.complete || !last.content.trim())));
  let log: HTMLDivElement;
  let positioned = false;
  let lastScrollSignal = 0;
  let showScrollDown = $state(false);

  function syncScrollDown() {
    if (!log) return;
    showScrollDown = log.scrollHeight - log.scrollTop - log.clientHeight > 96;
  }

  function scrollToBottom() {
    if (!log) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches ?? false;
    if (!reduced && typeof log.scrollTo === "function") {
      log.scrollTo({ top: log.scrollHeight, behavior: "smooth" });
    } else {
      log.scrollTop = log.scrollHeight;
    }
    showScrollDown = false;
  }

  $effect(() => {
    if (!transcriptLoaded || positioned) return;
    positioned = true;
    if (messages.length) log.scrollTop = log.scrollHeight;
    syncScrollDown();
  });

  $effect(() => {
    if (!scrollSignal || scrollSignal === lastScrollSignal) return;
    lastScrollSignal = scrollSignal;
    if (!log) return;
    log.scrollTop = log.scrollHeight;
    syncScrollDown();
  });

  $effect(() => {
    void messages.length;
    void waiting;
    syncScrollDown();
  });
</script>
<span class="sai-sr-only" role="status">{waiting ? "Смешарики сочиняют историю…" : ""}</span>
<div class="sai-transcript-wrap">
  <div class="sai-messages" id="saiMessages" bind:this={log} onscroll={syncScrollDown} role="log" aria-label="Сообщения истории" aria-live="polite" aria-busy={processing || submitting}>
    {#if greeting && !waiting}
      <div class="sai-krosh">
        <picture class="sai-krosh-pic">
          <source media="(width < 900px)" srcset={mobileFriends} />
          <img src={friends} alt="Крош и Ёжик читают сказку" width="1020" height="680" fetchpriority="high" />
        </picture>
        <div class="sai-krosh-say">
          <h2>Ёлки‑иголки, <span>привет!</span></h2>
          <p>Про что сегодня сочиним сказку?</p>
        </div>
      </div>
    {/if}
    {#each messages.filter(m => m.role === "user" || m.complete || m.content.trim()) as message}
      <div class="sai-row" class:user={message.role === "user"}>
        {#if message.role === "assistant"}<img class="sai-msg-icon" src={lovelas} alt="Чёрный Ловелас" width="36" height="36" />
        {:else}<CopyMessage text={message.content} onerror={() => actions.notify("Не удалось скопировать", "error")} />{/if}
        {#if message.artifact}
          {@const story = message.artifact}
          <div class="sai-story-reply">
            {#if message.content}<div class="sai-bubble">{message.content}</div>{/if}
            {#key story.versionId}
              <StoryPill {story} expanded={openVersionId === story.versionId} minutes={readingTimes.get(story.versionId)}
                onopen={onstory} onvisible={onstoryvisible} />
            {/key}
          </div>
        {:else}
          <div class="sai-bubble" class:sai-bubble-error={message.error}>{message.content}</div>
        {/if}
        {#if message.role === "assistant" && message.complete && (!message.artifact || message.content)}
          <CopyMessage text={message.content} onerror={() => actions.notify("Не удалось скопировать", "error")} />
        {:else if message.role === "assistant"}
          <span class="sai-copy-space" aria-hidden="true"></span>
        {/if}
      </div>
      {#if dialogId && message.role === "assistant" && message.id !== undefined && message.complete}
        <AnswerActions {dialogId} id={message.id} {message} {actions} {voice} open={reportId === message.id} toggle={value => onreport(value ? message.id! : null)} />
      {/if}
    {/each}
    {#if waiting}<StoryWaiting />{/if}
  </div>
  <button class="sai-scroll-down" type="button" aria-label="К последним сообщениям" title="Вниз" hidden={!showScrollDown} onclick={scrollToBottom}>
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M12 5v14m-6-6 6 6 6-6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
    </svg>
  </button>
</div>
