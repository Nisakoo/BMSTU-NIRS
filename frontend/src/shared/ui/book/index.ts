import "./book.css";

export { default as BookMotif } from "./BookMotif.svelte";

export function bookHash(id: string): number {
  let hash = 0;
  for (let i = 0; i < id.length; i++) hash = (hash * 31 + id.charCodeAt(i)) | 0;
  return Math.abs(hash);
}
