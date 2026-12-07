// Vite config for the water_incident_desk UI (the apx layout, made explicit so the
// UI can be built without the apx CLI: bun install && bunx vite build).
import path from "node:path";
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { tanstackRouter } from "@tanstack/router-plugin/vite";
import { defineConfig } from "vite";

const here = path.dirname(fileURLToPath(import.meta.url));
const ui = path.join(here, "src/water_incident_desk/ui");

export default defineConfig({
  root: ui,
  plugins: [
    tanstackRouter({
      target: "react",
      routesDirectory: path.join(ui, "routes"),
      generatedRouteTree: path.join(ui, "types/routeTree.gen.ts"),
    }),
    react(),
    tailwindcss(),
  ],
  resolve: {
    alias: { "@": ui },
  },
  build: {
    outDir: path.join(here, "src/water_incident_desk/__dist__"),
    emptyOutDir: true,
  },
});
