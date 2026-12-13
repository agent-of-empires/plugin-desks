/// <reference types="vitest/config" />
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { viteSingleFile } from "vite-plugin-singlefile";

// The host serves one self-contained file (plugin-api.md "Pages"), so every script and style
// is inlined into ../page/desk.html, which stays in the repo: installing the plugin needs no Node.
export default defineConfig({
  plugins: [react(), tailwindcss(), viteSingleFile({ removeViteModuleLoader: true })],
  build: {
    outDir: fileURLToPath(new URL("../page", import.meta.url)),
    // page/ holds only the built page; leave anything else there alone
    emptyOutDir: false,
    rollupOptions: { input: fileURLToPath(new URL("desk.html", import.meta.url)) },
    sourcemap: false,
    // one inlined module: no preload polyfill (it would call fetch, which the sandbox blocks)
    modulePreload: { polyfill: false },
  },
  test: {
    environment: "jsdom",
    globals: true,
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["./src/test-setup.ts"],
  },
});
