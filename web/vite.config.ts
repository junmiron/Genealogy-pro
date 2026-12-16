import { defineConfig } from "vitest/config";

/** The SPA talks to the API on the same origin it was served from (SPEC §8: `gpro serve` binds
 * 127.0.0.1:8765 and mounts the built SPA at `/`). During `npm run dev` the proxy keeps the same
 * relative `/api/...` paths, so no code path differs between development and the served build.
 */
export default defineConfig({
  build: { outDir: "dist" },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8765",
        changeOrigin: false,
      },
    },
  },
  test: {
    setupFiles: ["./src/test-setup.ts"],
    // Existing tests render static markup under node; only interaction tests need a DOM.
    environmentMatchGlobs: [["src/**/*.interaction.test.tsx", "jsdom"]],
  },
});
