if (import.meta.env.PROD && "serviceWorker" in navigator) {
  void navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" })
    .catch(() => {
      // The application works online even when the browser denies registration.
    });
}
