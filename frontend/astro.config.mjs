import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "astro/config";

export default defineConfig({
  build: { format: "directory" },
  vite: {
    plugins: [tailwindcss()],
    server: { proxy: { "/api": "http://localhost:8000" } },
  },
});
