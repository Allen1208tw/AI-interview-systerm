import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    plugins: [react()],
    server: {
      allowedHosts: ["ai-interview.local", "localhost", "127.0.0.1"],
      proxy: {
                "/api": {
                    target: env.VITE_API_PROXY_TARGET ?? "http://127.0.0.1:8000",
                    ws: true,
                },
      },
    },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/test/setup.ts"],
      globals: true,
    },
  };
});
