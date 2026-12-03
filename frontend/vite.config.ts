import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vitest/config";
import vue from "@vitejs/plugin-vue";
import tailwindcss from "@tailwindcss/vite";
import istanbul from "vite-plugin-istanbul";

export default defineConfig({
  plugins: [
    vue(),
    tailwindcss(),
    ...(process.env.VITE_COVERAGE === "true"
      ? [
          istanbul({
            include: ["src/**/*.ts", "src/**/*.vue"],
            exclude: ["src/**/*.test.ts", "src/test-helpers.ts", "src/components/ui/**"],
            requireEnv: true,
            checkProd: true,
          }),
        ]
      : []),
  ],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: {
    environment: "happy-dom",
    include: ["src/**/*.test.ts"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,vue}"],
      exclude: [
        "src/**/*.test.ts",
        "src/test-helpers.ts",
        "src/lib/types.ts",
        "src/components/ui/**",
      ],
      reporter: ["text", "html", "lcov", "json"],
      thresholds: { statements: 90, branches: 90, functions: 90, lines: 90 },
    },
  },
});
