import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const core = `127.0.0.1:${process.env.ATHAR_PORT ?? 8765}`;

export default defineConfig({
  plugins: [react()],
  // `npm run dev` only: forwards API calls to a running ATHAR Core.
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": {
        target: `http://${core}`,
        ws: true,
        changeOrigin: true,
        headers: { origin: `http://${core}` },
      },
    },
  },
  test: { environment: "jsdom", globals: true },
});
