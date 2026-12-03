import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiTarget = process.env.P18_API_TARGET || "http://127.0.0.1:8218";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map(
        (path) => [path, apiTarget],
      ),
    ),
  },
});
