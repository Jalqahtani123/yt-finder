import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";
import { defineConfig } from "vite";

const backend = process.env.SCOUTOS_BACKEND ?? "http://localhost:8088";

const { version } = JSON.parse(readFileSync(new URL("./package.json", import.meta.url), "utf8")) as { version: string };

export default defineConfig({
  define: { __APP_VERSION__: JSON.stringify(version) },
  plugins: [react(), tailwindcss()],
  build: { outDir: "../backend/scoutos/static", emptyOutDir: true, chunkSizeWarningLimit: 700 },
  server: { port: 5173, proxy: { "/api": { target: backend, ws: true } } },
});
