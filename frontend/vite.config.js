import { defineConfig } from "vite";

// En desarrollo (`npm run dev`) /api va a la API local; en el contenedor lo hace nginx.
export default defineConfig({
  server: { proxy: { "/api": "http://localhost:8000", "/docs": "http://localhost:8000" } },
});
