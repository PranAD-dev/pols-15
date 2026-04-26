import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  server: {
    port: 5173,
    proxy: {
      // Orchestrator HTTP API — see policy_simulator/orchestrator.py /api endpoints
      '/api/orchestrator': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api\/orchestrator/, ''),
      },
      // Social-media-agent draft sidecar (already running on 8007)
      '/api/social': {
        target: 'http://127.0.0.1:8007',
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api\/social/, ''),
      },
      // Map-agent for embedding the 3D globe and fetching map data
      '/api/map': {
        target: 'http://127.0.0.1:8888',
        changeOrigin: true,
      },
      '/map': {
        target: 'http://127.0.0.1:8888',
        changeOrigin: true,
      },
    },
  },
});
