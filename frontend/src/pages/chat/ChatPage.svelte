<script lang="ts">
  import { onMount, tick } from "svelte";
  import { PasswordSettings } from "../../features/password";
  import { Transcript } from "../../widgets/chat-transcript";
  import type { createChat } from "./model/chat";
  import { busy } from "./model/state";
  import Composer from "./ui/Composer.svelte";
  import News from "./ui/News.svelte";
  import Sidebar from "./ui/Sidebar.svelte";

  import "./chat.css";

  let { model: chat }: { model: ReturnType<typeof createChat> } = $props();
  let store = $derived(chat.store);
  let locked = $derived(busy($store));
  let title = $derived($store.dialogs.find(d => d.dialogId === $store.dialogId)?.title || $store.title);
  let dialogId = $derived($store.dialogId);
  let actions = $derived(chat.actions(dialogId ?? ""));
  let sidebar = $state(false);
  let narrow = $state(false);
  let historyButton: HTMLButtonElement;
  let drawerCloseButton = $state<HTMLButtonElement>();
  let settings = $state(false);
  let settingsButton: HTMLButtonElement;
  let reportId = $state<number | null>(null);
  function openSettings(trigger: HTMLButtonElement) {
    settingsButton = trigger;
    reportId = null;
    settings = true;
  }
  async function closeSettings() {
    settings = false;
    await tick();
    settingsButton.focus();
  }
  function open(id: string) {
    reportId = null;
    void chat.open(id);
  }
  async function showHistory() {
    sidebar = true;
    await tick();
    drawerCloseButton?.focus();
  }
  async function closeHistory() {
    if (!sidebar) return;
    sidebar = false;
    await tick();
    historyButton.focus();
  }
  onMount(() => {
    const media = window.matchMedia?.("(width < 821px)");
    const sync = () => {
      narrow = media?.matches ?? false;
      if (!narrow) sidebar = false;
    };
    sync();
    media?.addEventListener("change", sync);
    void chat.start();
    return () => {
      media?.removeEventListener("change", sync);
      chat.destroy();
    };
  });
</script>
<svelte:window onbeforeunload={chat.destroy} />
<div class="sai" aria-label="Сервис генерации историй со Смешариками">
  <Sidebar chat={$store} {locked} open={sidebar} {narrow} {settings} {openSettings} bind:drawerCloseButton create={() => { reportId = null; void chat.create(); }}
    select={open} remove={chat.remove} reload={chat.list} logout={chat.logout} close={closeHistory} />
  <button class="sai-backdrop" id="saiBackdrop" type="button" aria-label="Закрыть список историй" tabindex="-1" hidden={!sidebar} onclick={closeHistory}></button>
  <PasswordSettings variant="chat" open={settings} onclose={closeSettings} changePassword={chat.changePassword} isUnloading={chat.isUnloading} />
  <main class="sai-main" aria-label="Чат с ИИ" inert={settings || (narrow && sidebar)}>
    <header class="sai-chat-head">
      <button class="sai-history-toggle" id="saiHistoryToggle" type="button" aria-label="Мои истории"
        aria-haspopup="dialog" aria-controls="saiSidebar" aria-expanded={sidebar} bind:this={historyButton} onclick={showHistory}></button>
      <div class="sai-heading">
        <h1 class="sai-title" id="saiTitle" {title}>{title}</h1>
      </div>
    </header>
    <News news={$store.news} dismiss={chat.dismissNews} {open} />
    {#key dialogId}
      <Transcript {dialogId} transcriptLoaded={$store.transcriptLoaded} messages={$store.messages} submitting={$store.submitting} processing={$store.processing} greeting={$store.greeting} voice={$store.voice} {actions} {reportId} onreport={id => reportId = id} />
    {/key}
    <div class="sai-notice" role="status" data-kind={$store.notice?.kind}>{$store.notice?.text ?? ""}</div>
    <Composer disabled={!$store.ready || !$store.user || $store.loggingOut || $store.hydrating || $store.switching || $store.deletingId !== null} waiting={$store.submitting || $store.processing} welcome={$store.greeting} voice={$store.voice} {settings} chooseVoice={chat.chooseVoice} submit={chat.submit} />
  </main>
</div>
