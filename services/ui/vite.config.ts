/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173 },
  build: {
    rollupOptions: {
      // one long-lived vendor chunk: app changes don't bust the cached libraries (a single chunk avoids
      // cross-chunk init cycles that split React from its consumers)
      output: { manualChunks: (id) => (id.includes("node_modules") ? "vendor" : undefined) },
    },
    chunkSizeWarningLimit: 600, // vendor is ~170 kB gzipped (React, motion, Radix, TanStack Query)
  },
  test: { environment: "jsdom", globals: true, setupFiles: ["./tests/setup.ts"], css: false, include: ["tests/**/*.test.{ts,tsx}"] },
});
