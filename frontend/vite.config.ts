import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// The built files in dist/ are served by the FastAPI backend (one Render web service).
// During development, API calls are passed on to the backend on port 8000.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': new URL('./src', import.meta.url).pathname } },
  server: { proxy: { '/api': 'http://localhost:8000' } },
  test: { environment: 'node' },
});
