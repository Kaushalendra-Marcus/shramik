import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// FastAPI serves the production build at /static. In development Vite serves
// the app at / and proxies API calls to uvicorn. Vercel builds the same source
// as a standalone site, so it gets base "/" and its own dist directory.
export default defineConfig(({ command }) => {
  const onVercel = Boolean(process.env.VERCEL || process.env.VERCEL_URL);
  return {
    plugins: [react()],
    base: command === "build" && !onVercel ? "/static/" : "/",
    build: {
      outDir: onVercel ? "dist" : "../static",
      emptyOutDir: true,
      assetsDir: "assets",
    },
    server: {
      port: 5173,
      proxy: {
        "/api": "http://127.0.0.1:8000",
      },
    },
  };
});
