import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  const { CLEARCLAUSE_LOCAL_API_URL } = loadEnv(mode, '.', 'CLEARCLAUSE_LOCAL_');
  const proxy = {
    '^/api/(upload(?:/(?:prepare|complete))?|chat)(\\?|$)': {
      target: CLEARCLAUSE_LOCAL_API_URL || 'http://127.0.0.1:8000',
      rewrite: (path: string) => path.slice('/api'.length),
    },
  };
  return {
    plugins: [react(), tailwindcss()],
    server: { proxy },
    preview: { proxy },
  };
});
