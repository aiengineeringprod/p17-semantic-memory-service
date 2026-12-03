import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API upstream is configurable so the lab can run against a native API on another port.
const upstream = process.env.P17_API_UPSTREAM || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map((path) => [path, upstream]),
    ),
  },
  preview: {
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map((path) => [path, upstream]),
    ),
  },
});
