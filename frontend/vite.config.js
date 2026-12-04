import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// FastAPI serves the production build at /static. In development Vite serves
// the app at / and proxies API calls to uvicorn.
export default defineConfig(({ command }) => ({
  plugins: [react()],
  base: command === "build" ? "/static/" : "/",
  build: {
    outDir: "../static",
    emptyOutDir: true,
    assetsDir: "assets",
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
}));
