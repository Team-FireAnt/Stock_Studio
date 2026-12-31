/// <reference types="vitest/config" />
import path from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

const here = path.dirname(fileURLToPath(import.meta.url));
const repository = path.resolve(here, "..");

// 시세 서버가 맡는 주소. 나머지 /api는 서비스 서버로 간다(docs/interfaces.md 3장, 4장).
const MARKET_PATHS =
  "^/api/(market|stocks|ranking|themes|indices|bars|ticks|orderbook|trade-stats|flow|news|disclosures|data)(/|\\?|$)";

export default defineConfig(({ mode }) => {
  // 서버 주소는 개발 서버의 설정에서만 쓴다. 화면 코드에는 들어가지 않는다(FE-RULE-06).
  const env = loadEnv(mode, repository, "");
  const market = env.MARKET_SERVER_URL || undefined;
  const app = env.APP_SERVER_URL || undefined;
  return {
    plugins: [react()],
    resolve: {
      alias: {
        "@": path.join(here, "src"),
        "@alchemy": path.join(repository, "Alchemy/browser"),
      },
    },
    server: {
      host: "localhost",
      port: 5273,
      strictPort: true,
      fs: { allow: [here, path.join(repository, "Alchemy/browser")] },
      proxy: {
        ...(market && {
          [MARKET_PATHS]: { target: market },
          "/ws/market": { target: market, ws: true },
        }),
        ...(app && {
          "/api": { target: app },
          "/ws/user": { target: app, ws: true },
        }),
      },
    },
    build: { target: "safari17", chunkSizeWarningLimit: 700 },
    worker: { format: "es" },
    test: { environment: "node", include: ["src/**/*.test.ts", "src/**/*.test.tsx"] },
  };
});
