import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// During development the UI runs on :5173 and forwards /api calls to the Python token server on :8000.
export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 2000 }, // three.js + LiveKit are big; fine for a local app
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
});
