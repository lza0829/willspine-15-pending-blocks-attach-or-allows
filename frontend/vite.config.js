import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.WILLSPINE_API || "http://127.0.0.1:13700",
        changeOrigin: true,
      },
    },
  },
  preview: {
    host: true,
    port: 8700,
    proxy: {
      "/api": {
        target: process.env.WILLSPINE_API || "http://127.0.0.1:13700",
        changeOrigin: true,
      },
    },
  },
});
