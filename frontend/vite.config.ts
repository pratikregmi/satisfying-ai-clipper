
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Backend address for the dev-server proxy. Override with
// SATISFYINGAI_API_TARGET=http://host:port npm run dev
const apiTarget =
  process.env.SATISFYINGAI_API_TARGET ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
});
