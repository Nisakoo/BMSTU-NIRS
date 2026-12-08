import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath, URL } from "node:url";

import { svelte } from "@sveltejs/vite-plugin-svelte";
import { defineConfig } from "vite";

const backendUrl = process.env.BACKEND_URL || "http://127.0.0.1:8000";
const proxy = {
  "/api": {
    target: backendUrl,
    changeOrigin: true,
  },
};

const serviceWorker = {
  name: "smeshariki-service-worker",
  apply: "build",
  generateBundle: {
    order: "post",
    handler(_options, bundle) {
      const revision = createHash("sha256");
      for (const fileName of Object.keys(bundle).sort()) {
        const file = bundle[fileName];
        revision.update(fileName);
        revision.update(file.type === "chunk" ? file.code : file.source);
      }

      const buildHash = revision.digest("hex");
      const offlinePage = readFileSync(new URL("./src/app/pwa/offline.html", import.meta.url), "utf8");
      const worker = readFileSync(new URL("./src/app/pwa/service-worker.js", import.meta.url), "utf8");
      this.emitFile({
        type: "asset",
        fileName: "sw.js",
        source: `// Build ${buildHash}\nconst cacheName = ${JSON.stringify(`smeshariki-static-${buildHash.slice(0, 12)}`)};\nconst offlinePage = ${JSON.stringify(offlinePage)};\n${worker}`,
      });
    },
  },
};

export default defineConfig({
  plugins: [svelte(), serviceWorker],
  root: fileURLToPath(new URL("./src/html/", import.meta.url)),
  resolve: {
    alias: { "/src": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy,
  },
  build: {
    outDir: fileURLToPath(new URL("./dist", import.meta.url)),
    emptyOutDir: true,
    rollupOptions: {
      input: {
        main: fileURLToPath(new URL("./src/html/index.html", import.meta.url)),
        shelf: fileURLToPath(new URL("./src/html/shelf/index.html", import.meta.url)),
        admin: fileURLToPath(new URL("./src/html/admin/index.html", import.meta.url)),
        login: fileURLToPath(new URL("./src/html/login/index.html", import.meta.url)),
      },
    },
  },
});
