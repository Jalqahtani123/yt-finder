import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backend = process.env.SCOUTOS_BACKEND ?? "http://localhost:8088";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { outDir: "../backend/scoutos/static", emptyOutDir: true, chunkSizeWarningLimit: 700 },
  server: { port: 5173, proxy: { "/api": { target: backend, ws: true } } },
});
