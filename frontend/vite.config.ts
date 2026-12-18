import { defineConfig } from "vite";
export default defineConfig({
  build: {
    modulePreload: false,
    rollupOptions: {
      output: {
        entryFileNames: "app.js",
        chunkFileNames: "[name].js",
        manualChunks(id) {
          if (id.includes("node_modules") || id.includes("commonjsHelpers"))
            return "watchlist";
          if (id.endsWith("/score.ts")) return "watch-score";
          if (id.endsWith("/Market.tsx")) return "overview";
          if (id.endsWith("/Forecast.tsx")) return "forecast";
          if (id.endsWith("/Jobs.tsx")) return "forecast-jobs";
          if (id.endsWith("/Clusters.tsx")) return "clusters";
          if (id.endsWith("/watchlist.ts")) return "watchlist";
          if (/\/(Detail|Chart|api|ui)\.tsx?$/.test(id)) return "fund-detail";
        },
      },
    },
  },
});
