import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv, type ProxyOptions } from 'vite';

export default defineConfig(({ mode }) => {
  // 시세 서버(#88). 주소와 열쇠는 .env 에 두고, 여기서 열쇠를 붙여 넘긴다. 그래서 화면 코드에는 둘 다 들어가지 않는다
  const { MARKET_SERVER, MARKET_KEY } = loadEnv(mode, '.', 'MARKET_');
  const withKey = (path: string) => {
    const rest = path.replace(/^\/market/, '');
    return MARKET_KEY ? `${rest}${rest.includes('?') ? '&' : '?'}key=${encodeURIComponent(MARKET_KEY)}` : rest;
  };
  const market: Record<string, ProxyOptions> = MARKET_SERVER ? { '/market': { target: MARKET_SERVER, changeOrigin: true, ws: true, rewrite: withKey } } : {};
  return {
    plugins: [react()],
    server: {
      host: '127.0.0.1',
      port: 5180,
      strictPort: true,
      proxy: market,
      // 언어 팀의 예제 전략(alchemy/examples)을 화면에 묶으려고 저장소 폴더까지 읽게 한다
      fs: { allow: ['..'] },
      // 다른 웹사이트가 이 화면을 자기 화면 안에 띄우지 못한다
      headers: { 'Content-Security-Policy': "frame-ancestors 'none'", 'X-Frame-Options': 'DENY' },
    },
    build: { outDir: 'dist', chunkSizeWarningLimit: 900 },
  };
});
