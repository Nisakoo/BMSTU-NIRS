<script lang="ts">
  import type { StoryRef } from "../../../entities/dialog";
  import type { ChatState } from "../model/state";

  let { open, state, openVersionId, onstory, ongeneration, onreload }: {
    open: boolean;
    state: ChatState["library"];
    openVersionId: string | undefined;
    onstory: (story: StoryRef, trigger: HTMLButtonElement) => void;
    ongeneration: () => void;
    onreload: () => void;
  } = $props();
</script>

<section class="sai-library" id="saiLibrary" aria-labelledby="saiTitle" aria-busy={state.status === "loading"} hidden={!open}>
  {#if state.stories.length}
    <ul class="sai-library-grid">
      {#each state.stories as story (story.storyId)}
        <li>
          <button class="sai-library-story" type="button" aria-haspopup="dialog"
            aria-expanded={openVersionId === story.versionId}
            aria-controls={openVersionId === story.versionId ? "saiStoryReader" : undefined}
            onclick={event => onstory(story, event.currentTarget)}>
            <span class="sai-story-icon" aria-hidden="true"><span></span></span>
            <span class="sai-library-story-title">
              <strong>{story.title}</strong>
              {#if story.number > 1}<span>Версия {story.number}</span>{/if}
            </span>
            <span class="sai-story-arrow" aria-hidden="true"></span>
          </button>
        </li>
      {/each}
    </ul>
  {:else if state.status === "loaded"}
    <div class="sai-library-status">
      <p>Здесь появятся сказки, которые вы создадите в чате.</p>
      <button type="button" class="sai-library-action" onclick={ongeneration}>Перейти к генерации</button>
    </div>
  {:else if state.status === "loading"}
    <div class="sai-library-status" role="status">Загружаем сказки…</div>
  {/if}
  {#if state.status === "failed"}
    <div class="sai-library-status">
      <p role="alert">Не удалось загрузить сказки.</p>
      <button type="button" class="sai-library-action" onclick={onreload}>Повторить</button>
    </div>
  {/if}
</section>
