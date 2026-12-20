import { fileURLToPath } from "node:url";
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const envDir = fileURLToPath(new URL("..", import.meta.url));
  const env = loadEnv(mode, envDir, "");
  const apiUrl = env.VITE_API_BASE_URL?.trim();
  if (
    mode === "production"
    && (!apiUrl || !/^https:\/\//i.test(apiUrl) || /localhost|127\.0\.0\.1/i.test(apiUrl))
  ) {
    throw new Error(
      "Production builds require VITE_API_BASE_URL to be an HTTPS Render URL.",
    );
  }
  return {
    plugins: [react()],
    envDir,
  };
});
