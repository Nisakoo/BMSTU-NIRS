export function syncViewportHeight(): () => void {
  const viewport = window.visualViewport;
  if (!viewport) return () => {};
  const root = document.documentElement;
  const apply = () => {
    if (viewport.height > 0) {
      root.style.setProperty("--app-height", `${Math.round(viewport.height)}px`);
    }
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
