export function syncViewportHeight(): () => void {
  const viewport = window.visualViewport;
  if (!viewport) return () => {};
  const root = document.documentElement;
  const apply = () => {
    // Pinching changes the visible crop, not the space available for layout.
    if ((viewport.scale ?? 1) !== 1 || !(viewport.height > 0)) return;
    const height = Math.round(viewport.height);
    // Use 100dvh normally. A soft keyboard can shrink just the visual viewport.
    if (height < window.innerHeight) root.style.setProperty("--app-height", `${height}px`);
    else root.style.removeProperty("--app-height");
  };
  apply();
  viewport.addEventListener("resize", apply);
  viewport.addEventListener("scroll", apply);
  return () => {
    viewport.removeEventListener("resize", apply);
    viewport.removeEventListener("scroll", apply);
    root.style.removeProperty("--app-height");
  };
}
