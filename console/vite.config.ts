import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// `pnpm dev` passes /api to an Engine running on this machine. `pnpm build` writes dist/, which the
// Engine serves itself (FACTORY_STATIC).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { "/api": "http://127.0.0.1:8080" } },
});
