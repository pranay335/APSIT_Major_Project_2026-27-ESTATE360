import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    // The only chunk over 500 kB is three.js, which is lazy-loaded by the
    // landing hero alone and never shipped to the dashboard.
    chunkSizeWarningLimit: 600,
  },
  server: {
    host: true,
    port: 5173,
    allowedHosts: [".trycloudflare.com", ".ngrok-free.dev", ".ngrok-free.app"],   // tunnels for sharing the dev server
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
});
