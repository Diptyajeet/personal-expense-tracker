import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// "npm run dev" gives live reload and passes API calls to server.py on port 8000.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": { target: "http://localhost:8000", changeOrigin: true } } },
});
