<script lang="ts">
  import { Lexer, type Token, type Tokens } from "marked";
  import type { StoryVersion } from "../../../entities/dialog";

  let { version }: { version: StoryVersion } = $props();

  let tokens = $derived.by(() => {
    if (version.format !== "markdown") return null;
    try {
      return Lexer.lex(version.text, { gfm: false });
    } catch {
      return null;
    }
  });
</script>

{#snippet render(items: Token[])}
  {#each items as token}
    {#if token.type === "paragraph"}
      <p>{@render render((token as Tokens.Paragraph).tokens)}</p>
    {:else if token.type === "heading"}
      {@const heading = token as Tokens.Heading}
      <svelte:element this={`h${Math.max(3, Math.min(heading.depth + 1, 6))}`}>{@render render(heading.tokens)}</svelte:element>
    {:else if token.type === "list"}
      {@const list = token as Tokens.List}
      <svelte:element this={list.ordered ? "ol" : "ul"} start={typeof list.start === "number" ? list.start : undefined}>
        {#each list.items as item}
          <li>{@render render(item.tokens)}</li>
        {/each}
      </svelte:element>
    {:else if token.type === "strong"}
      <strong>{@render render((token as Tokens.Strong).tokens)}</strong>
    {:else if token.type === "em"}
      <em>{@render render((token as Tokens.Em).tokens)}</em>
    {:else if token.type === "br"}
      <br />
    {:else if token.type === "text"}
      {@const text = token as Tokens.Text}
      {#if text.tokens}{@render render(text.tokens)}{:else}{text.text}{/if}
    {:else if token.type === "escape"}
      {(token as Tokens.Escape).text}
    {:else if token.type !== "space"}
      <span class="sai-story-source">{token.raw}</span>
    {/if}
  {/each}
{/snippet}

<div class="sai-story-text">
  {#if tokens}{@render render(tokens)}{:else}<div class="sai-story-source">{version.text}</div>{/if}
</div>
