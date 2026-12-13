import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// SEER Control's web app. Built into web/dist and served by the controller itself (api/control/main.py),
// so it calls /api on its own address. In dev the controller runs on :8000 (python -m control serve).
export default defineConfig({
  plugins: [react()],
  server: { port: 5180, proxy: { "/api": "http://localhost:8000" } },
});
