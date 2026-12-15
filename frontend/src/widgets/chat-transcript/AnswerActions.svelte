<script lang="ts">
  import { untrack } from "svelte";
  import { Ratings, Report } from "../../features/answer-feedback";
  import type { ChatMessage, MessageActions } from "./types";

  let { id, message, actions, open, toggle }: {
    id: number; message: ChatMessage; actions: MessageActions;
    open: boolean; toggle: (value: boolean) => void;
  } = $props();
  let rated = $state(untrack(() => message.feedback != null));
</script>
<div class="sai-feedback" class:is-rated={rated}>
  <Ratings initial={message.feedback ?? null} rate={score => actions.rate(id, score)} notify={actions.notify} onselection={value => rated = value} />
  <Report initial={message.report ?? null} {open} {toggle} send={(reason, comment) => actions.report(id, reason, comment)} notify={actions.notify} />
</div>
