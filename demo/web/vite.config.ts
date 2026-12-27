import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  // 서버 포트는 demo/.env 의 PORT 를 함께 쓴다
  const server = `http://127.0.0.1:${loadEnv(mode, '..', 'PORT').PORT || 8100}`;
  return {
    plugins: [react()],
    server: {
      host: '127.0.0.1',
      port: 5180,
      strictPort: true,
      // changeOrigin 을 켜지 않아야 서버가 "이 컴퓨터에서 연 화면"인지 확인할 수 있다
      proxy: { '/api': server, '/ws': { target: server, ws: true } },
      // 서버의 모든 답과 같다(server/app/main.py 의 NOT_FRAMED). 다른 웹사이트가 이 화면을 자기 화면 안에 띄우지 못한다
      headers: { 'Content-Security-Policy': "frame-ancestors 'none'", 'X-Frame-Options': 'DENY' },
    },
    build: { outDir: 'dist', chunkSizeWarningLimit: 900 },
  };
});
