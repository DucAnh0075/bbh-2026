import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { viteSingleFile } from "vite-plugin-singlefile";

// Ein Bündel in einer HTML-Datei. `npm run build` schreibt dist/index.html und kopiert sie nach
// ../arbioos-dashboard_1.html (ausgeliefert von voice-agent/app/dashboard unter /dashboard).
const ZIEL = process.env.ARBIO_API || "http://localhost:7860";

export default defineConfig({
  plugins: [react(), viteSingleFile()],
  base: "./",
  build: { outDir: "dist", assetsInlineLimit: 100000000, cssCodeSplit: false, chunkSizeWarningLimit: 5000 },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: ZIEL, changeOrigin: true },
      "/phone": { target: ZIEL, changeOrigin: true },
    },
  },
});
