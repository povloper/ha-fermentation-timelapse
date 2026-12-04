import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({
  plugins: [react()],
  define: { __APP_VERSION__: JSON.stringify(process.env.APP_VERSION || process.env.npm_package_version || '0.1.0') },
  build: { outDir: '../backend/static', emptyOutDir: true },
});
