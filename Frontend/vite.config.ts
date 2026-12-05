import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

const proxy = {
  '/upload-url': 'http://127.0.0.1:8000',
  '/upload': 'http://127.0.0.1:8000',
  '/chat': 'http://127.0.0.1:8000',
  '/atlas': 'http://127.0.0.1:8000',
};

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy },
  preview: { proxy },
});
